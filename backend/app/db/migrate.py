"""Run database migrations, safely adopting pre-migration (v2.2) databases.

Usage:  python -m app.db.migrate
"""
from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from app.db.session import engine
from app.utils.logger import get_logger

logger = get_logger("migrate")

BACKEND_DIR = Path(__file__).resolve().parents[2]
_LOCK_KEY = 72_430_101  # arbitrary constant for pg_advisory_lock (one migrator at a time)


def _alembic_config(connection) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.attributes["connection"] = connection
    return cfg


def run_migrations() -> None:
    with engine.connect() as conn:
        conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": _LOCK_KEY})
        try:
            insp = inspect(conn)
            cfg = _alembic_config(conn)
            if insp.has_table("users") and not insp.has_table("alembic_version"):
                logger.warning("legacy_schema_detected_stamping_baseline")
                command.stamp(cfg, "0001_baseline")
            command.upgrade(cfg, "head")
            conn.commit()
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _LOCK_KEY})
            conn.commit()
    logger.info("migrations_complete")


if __name__ == "__main__":
    from app.utils.logger import configure_logging

    configure_logging()
    run_migrations()
