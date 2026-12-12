"""Baseline: the schema created by v2.2's `Base.metadata.create_all` (before migrations existed).

Existing v2.2 databases are *stamped* at this revision (see app/db/migrate.py) instead of running it,
so their data is preserved; fresh databases run it and then 0002.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-12
"""
import sqlalchemy as sa
from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer, primary_key=True, index=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True, index=True),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "conversations",
        sa.Column("id", sa.Integer, primary_key=True, index=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(200)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "messages",
        sa.Column("id", sa.Integer, primary_key=True, index=True),
        sa.Column("conversation_id", sa.Integer, sa.ForeignKey("conversations.id"), nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "decision_logs",
        sa.Column("id", sa.Integer, primary_key=True, index=True),
        sa.Column("message_id", sa.Integer, sa.ForeignKey("messages.id"), nullable=False, unique=True),
        sa.Column("conversation_id", sa.Integer, sa.ForeignKey("conversations.id"), nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("symptoms", sa.JSON),
        sa.Column("risk_level", sa.String(20)),
        sa.Column("conditions", sa.JSON),
        sa.Column("advice", sa.Text),
        sa.Column("should_escalate", sa.Boolean),
        sa.Column("urgency", sa.String(30)),
        sa.Column("explanation", sa.Text),
        sa.Column("confidence_score", sa.Float),
        sa.Column("citations", sa.JSON),
        sa.Column("red_flags_triggered", sa.JSON),
        sa.Column("llm_provider", sa.String(50)),
        sa.Column("latency_ms", sa.Integer),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "medical_documents",
        sa.Column("id", sa.Integer, primary_key=True, index=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("source", sa.String(200)),
        sa.Column("source_file", sa.String(500)),
        sa.Column("medical_domain", sa.String(100)),
        sa.Column("chunk_index", sa.Integer),
        sa.Column("authority_level", sa.Integer),
        sa.Column("embedding", sa.JSON),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    for t in ("medical_documents", "decision_logs", "messages", "conversations", "users"):
        op.drop_table(t)
