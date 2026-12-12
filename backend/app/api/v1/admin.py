from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import require_roles
from app.db.session import get_db
from app.models import AuditEvent, DocumentChunk, DocumentSource, User
from app.schemas.schemas import (
    AdminUserOut,
    AuditEventOut,
    DocumentListOut,
    DocumentSourceOut,
    KnowledgeStats,
    RoleUpdate,
)
from app.services import audit
from app.services.ingestion import ChunkInput, IngestionError, extract_text, split_text, store_source

router = APIRouter(prefix="/admin", tags=["admin"])
admin_only = require_roles("admin")


@router.get("/knowledge/stats", response_model=KnowledgeStats)
def knowledge_stats(db: Session = Depends(get_db), _: User = Depends(require_roles("admin", "clinician"))):
    by_kind = dict(db.execute(select(DocumentSource.kind, func.count()).group_by(DocumentSource.kind)).all())
    return KnowledgeStats(
        sources=sum(by_kind.values()),
        chunks=db.scalar(select(func.count()).select_from(DocumentChunk)) or 0,
        by_kind=by_kind,
    )


@router.get("/documents", response_model=DocumentListOut)
def list_documents(
    q: Optional[str] = Query(default=None, max_length=100),
    kind: Optional[str] = Query(default=None, max_length=30),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(admin_only),
):
    stmt = select(DocumentSource)
    if q:
        stmt = stmt.where(DocumentSource.title.ilike(f"%{q.replace('%', '').replace('_', '')}%"))
    if kind:
        stmt = stmt.where(DocumentSource.kind == kind)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(DocumentSource.id.desc()).offset(offset).limit(limit)).all()
    return DocumentListOut(total=total, items=[DocumentSourceOut.model_validate(i) for i in items])


@router.post("/documents", response_model=DocumentSourceOut, status_code=201)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(..., min_length=3, max_length=500),
    source_name: str = Form(..., min_length=2, max_length=200),
    url: Optional[str] = Form(default=None, max_length=1000),
    license: Optional[str] = Form(default=None, max_length=200),
    db: Session = Depends(get_db),
    actor: User = Depends(admin_only),
):
    if url and not url.startswith(("https://", "http://")):
        raise HTTPException(status_code=422, detail="URL must start with http:// or https://")
    data = await file.read(settings.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    try:
        text = extract_text(file.filename or "upload", data)
        chunks = [ChunkInput(content=c, heading=title) for c in split_text(text)]
        src = store_source(db, title=title, source_name=source_name, kind="upload", chunks=chunks, url=url,
                           license=license, uploaded_by=actor.id)
    except IngestionError as e:
        raise HTTPException(status_code=422, detail=str(e))
    audit.record(db, "document.uploaded", actor_id=actor.id, resource_type="document", resource_id=src.id,
                 request=request, details={"chunks": src.chunk_count, "bytes": len(data)})
    db.commit()
    db.refresh(src)
    return src


@router.delete("/documents/{source_id}", status_code=204)
def delete_document(source_id: int, request: Request, db: Session = Depends(get_db), actor: User = Depends(admin_only)):
    src = db.get(DocumentSource, source_id)
    if not src:
        raise HTTPException(status_code=404, detail="Document not found")
    db.delete(src)
    audit.record(db, "document.deleted", actor_id=actor.id, resource_type="document", resource_id=source_id,
                 request=request)
    db.commit()
    return Response(status_code=204)


@router.get("/users", response_model=list[AdminUserOut])
def list_users(
    q: Optional[str] = Query(default=None, max_length=100), db: Session = Depends(get_db), _: User = Depends(admin_only)
):
    stmt = select(User)
    if q:
        stmt = stmt.where(User.email.ilike(f"%{q.replace('%', '').replace('_', '')}%"))
    return db.scalars(stmt.order_by(User.id.desc()).limit(200)).all()


@router.patch("/users/{user_id}/role", response_model=AdminUserOut)
def set_role(
    user_id: int, payload: RoleUpdate, request: Request, db: Session = Depends(get_db), actor: User = Depends(admin_only)
):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == actor.id and payload.role != "admin":
        raise HTTPException(status_code=409, detail="You cannot remove your own admin role.")
    before = target.role
    target.role = payload.role
    target.token_version += 1  # force re-login with the new role
    audit.record(db, "user.role_changed", actor_id=actor.id, resource_type="user", resource_id=user_id,
                 request=request, details={"from": before, "to": payload.role})
    db.commit()
    return target


@router.get("/audit", response_model=list[AuditEventOut])
def audit_log(
    action: Optional[str] = Query(default=None, max_length=60),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(admin_only),
):
    stmt = select(AuditEvent)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    return db.scalars(stmt.order_by(AuditEvent.id.desc()).limit(limit)).all()
