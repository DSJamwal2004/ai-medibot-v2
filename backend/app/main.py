"""AI MediBot API — FastAPI application entry point."""
from __future__ import annotations

import threading
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings
from app.core.request_context import request_id_var
from app.utils.logger import configure_logging, get_logger

configure_logging()
logger = get_logger("app")


def _bootstrap_admin() -> None:
    if not (settings.BOOTSTRAP_ADMIN_EMAIL and settings.BOOTSTRAP_ADMIN_PASSWORD):
        return
    from app.db.session import SessionLocal
    from app.scripts.create_user import upsert_user

    with SessionLocal() as db:
        upsert_user(db, settings.BOOTSTRAP_ADMIN_EMAIL, settings.BOOTSTRAP_ADMIN_PASSWORD, "admin", only_if_missing=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("startup", version=settings.VERSION, env=settings.ENVIRONMENT, llm=settings.LLM_PROVIDER)
    if settings.AUTO_MIGRATE:
        from app.db.migrate import run_migrations

        run_migrations()
    _bootstrap_admin()
    if settings.ENVIRONMENT != "test":
        from app.services.embeddings import warm_up

        # Load the embedding model in the background so the first chat request is not slow.
        threading.Thread(target=lambda: _safe(warm_up), daemon=True).start()
    yield
    logger.info("shutdown")


def _safe(fn):
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        logger.error("warm_up_failed", error=type(e).__name__)


app = FastAPI(
    title="AI MediBot API",
    version=settings.VERSION,
    description="Retrieval-grounded health-information assistant. Not a medical device.",
    lifespan=lifespan,
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None,
    openapi_url=None if settings.is_production else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization", "X-Requested-With"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    rid = rid[:40]
    token = request_id_var.set(rid)
    structlog.contextvars.bind_contextvars(request_id=rid)
    try:
        response = await call_next(request)
    finally:
        structlog.contextvars.clear_contextvars()
        request_id_var.reset(token)
    response.headers["X-Request-ID"] = rid
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    if settings.is_production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    errors = [
        {"field": ".".join(str(p) for p in e["loc"] if p != "body"), "message": e["msg"].removeprefix("Value error, ")}
        for e in exc.errors()
    ]
    first = errors[0] if errors else {"field": "", "message": "Invalid request"}
    detail = f"{first['field']}: {first['message']}" if first["field"] else first["message"]
    return JSONResponse({"detail": detail, "errors": errors}, status_code=422)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    logger.exception("unhandled_error", path=request.url.path, error=type(exc).__name__)
    return JSONResponse(
        {"detail": "Something went wrong on our side. Please try again.", "request_id": request_id_var.get()},
        status_code=500,
    )


from app.api.v1 import admin, auth, chat, conversations, escalations, health  # noqa: E402

for module in (health, auth, chat, conversations, escalations, admin):
    app.include_router(module.router, prefix=settings.API_V1_STR)


@app.get("/", include_in_schema=False)
def root():
    return {"name": "AI MediBot API", "version": settings.VERSION, "health": f"{settings.API_V1_STR}/health"}
