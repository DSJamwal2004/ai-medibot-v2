from __future__ import annotations

from fastapi import APIRouter, Response
from sqlalchemy import text

from app.core.config import settings
from app.db.session import engine
from app.services import embeddings

router = APIRouter(tags=["health"])


@router.get("/health")
def liveness():
    """Liveness: the process is up. Does not touch dependencies."""
    return {"status": "ok", "version": settings.VERSION}


@router.get("/ready")
def readiness(response: Response):
    """Readiness: database reachable and schema migrated. Also reports AI configuration honestly."""
    checks: dict = {}
    ok = True
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            chunks = conn.execute(text("SELECT count(*) FROM document_chunks")).scalar()
        checks["database"] = "ok"
        checks["schema_version"] = version
        checks["knowledge_chunks"] = chunks
    except Exception as e:  # noqa: BLE001
        ok = False
        checks["database"] = f"error: {type(e).__name__}"
    checks["embedding_model_loaded"] = embeddings.is_loaded()
    response.status_code = 200 if ok else 503
    return {"status": "ready" if ok else "not_ready", "checks": checks}


@router.get("/status")
def public_status():
    """What the UI needs to describe the assistant truthfully."""
    return {
        "version": settings.VERSION,
        "ai_generation": settings.LLM_PROVIDER != "none",
        "provider": settings.llm_label,
        "emergency_number": settings.EMERGENCY_NUMBER,
        "escalation_notifications": bool(settings.ESCALATION_WEBHOOK_URL),
    }
