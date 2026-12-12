"""v2.3 schema: roles & sessions, cascades & indexes, conversation memory, pgvector knowledge base,
escalations and audit log. Removes the legacy `medical_documents` table, whose seed content carried
fabricated source attributions (see PROJECT_AUDIT.md C5).

Revision ID: 0002_v23_schema
Revises: 0001_baseline
Create Date: 2026-12-12
"""
import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision = "0002_v23_schema"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

EMBEDDING_DIM = 384


def _replace_fk(table: str, column: str, ref_table: str, ondelete: str) -> None:
    bind = op.get_bind()
    for fk in sa.inspect(bind).get_foreign_keys(table):
        if fk["constrained_columns"] == [column]:
            op.drop_constraint(fk["name"], table, type_="foreignkey")
    op.create_foreign_key(f"fk_{table}_{column}", table, ref_table, [column], ["id"], ondelete=ondelete)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # ── users ────────────────────────────────────────────────────────────────
    op.add_column("users", sa.Column("full_name", sa.String(120)))
    op.add_column("users", sa.Column("role", sa.String(20), nullable=False, server_default="user"))
    op.add_column("users", sa.Column("token_version", sa.Integer, nullable=False, server_default="0"))
    op.add_column("users", sa.Column("consent_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("last_login_at", sa.DateTime(timezone=True)))
    op.execute("UPDATE users SET is_active = true WHERE is_active IS NULL")
    op.alter_column("users", "is_active", nullable=False, server_default=sa.text("true"))
    op.create_check_constraint("ck_users_role", "users", "role IN ('user','clinician','admin')")

    # ── conversations ────────────────────────────────────────────────────────
    op.add_column("conversations", sa.Column("summary", sa.Text))
    op.add_column("conversations", sa.Column("summary_upto_message_id", sa.Integer))
    _replace_fk("conversations", "user_id", "users", "CASCADE")
    op.create_index("ix_conversations_user_updated", "conversations", ["user_id", "updated_at"])

    # ── messages ─────────────────────────────────────────────────────────────
    op.add_column("messages", sa.Column("meta", sa.JSON))
    _replace_fk("messages", "conversation_id", "conversations", "CASCADE")
    _replace_fk("messages", "user_id", "users", "CASCADE")
    op.execute("DELETE FROM messages WHERE role NOT IN ('user','assistant')")
    op.create_check_constraint("ck_messages_role", "messages", "role IN ('user','assistant')")
    op.create_index("ix_messages_conversation_id_id", "messages", ["conversation_id", "id"])

    # ── decision_logs (legacy pipeline columns are kept, nullable, for old rows) ─
    op.add_column("decision_logs", sa.Column("mode", sa.String(30)))
    op.add_column("decision_logs", sa.Column("grounded", sa.Boolean))
    op.add_column("decision_logs", sa.Column("retrieval", sa.JSON))
    op.add_column("decision_logs", sa.Column("error", sa.String(300)))
    op.alter_column("decision_logs", "llm_provider", type_=sa.String(80))
    op.alter_column("decision_logs", "should_escalate", server_default=sa.text("false"))
    _replace_fk("decision_logs", "message_id", "messages", "CASCADE")
    _replace_fk("decision_logs", "conversation_id", "conversations", "CASCADE")
    _replace_fk("decision_logs", "user_id", "users", "CASCADE")
    op.create_index("ix_decision_logs_conversation_id", "decision_logs", ["conversation_id"])

    # ── knowledge base ───────────────────────────────────────────────────────
    op.drop_table("medical_documents")
    op.create_table(
        "document_sources",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("external_id", sa.String(300), unique=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("source_name", sa.String(200), nullable=False),
        sa.Column("url", sa.String(1000)),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("license", sa.String(200)),
        sa.Column("uploaded_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("chunk_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "source_id", sa.Integer, sa.ForeignKey("document_sources.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("chunk_index", sa.Integer, nullable=False, server_default="0"),
        sa.Column("heading", sa.String(500)),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("embedding", Vector(EMBEDDING_DIM), nullable=False),
        sa.Column(
            "tsv",
            postgresql.TSVECTOR,
            sa.Computed("to_tsvector('english', coalesce(heading,'') || ' ' || content)", persisted=True),
        ),
        sa.Column("meta", sa.JSON),
    )
    op.create_index("ix_document_chunks_source_id", "document_chunks", ["source_id"])
    op.create_index(
        "ix_document_chunks_embedding_hnsw",
        "document_chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index("ix_document_chunks_tsv", "document_chunks", ["tsv"], postgresql_using="gin")

    # ── escalations ──────────────────────────────────────────────────────────
    op.create_table(
        "escalations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", sa.Integer, sa.ForeignKey("conversations.id", ondelete="SET NULL")),
        sa.Column("status", sa.String(20), nullable=False, server_default="requested"),
        sa.Column("urgency", sa.String(20), nullable=False, server_default="routine"),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("contact_preference", sa.String(200)),
        sa.Column("context_snapshot", sa.JSON),
        sa.Column("assigned_to", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("clinician_response", sa.Text),
        sa.Column("notification_status", sa.String(20), nullable=False, server_default="not_configured"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('requested','in_review','responded','closed','cancelled')", name="ck_escalations_status"
        ),
        sa.CheckConstraint("urgency IN ('routine','soon','urgent')", name="ck_escalations_urgency"),
    )
    op.create_index("ix_escalations_user_id", "escalations", ["user_id"])
    op.create_index("ix_escalations_conversation_id", "escalations", ["conversation_id"])
    op.create_index("ix_escalations_status_created", "escalations", ["status", "created_at"])
    op.create_table(
        "escalation_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "escalation_id", sa.Integer, sa.ForeignKey("escalations.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("actor_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("actor_role", sa.String(20)),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("from_status", sa.String(20)),
        sa.Column("to_status", sa.String(20)),
        sa.Column("note", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_escalation_events_escalation_id", "escalation_events", ["escalation_id"])

    # ── audit ────────────────────────────────────────────────────────────────
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("actor_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("resource_type", sa.String(40)),
        sa.Column("resource_id", sa.String(60)),
        sa.Column("ip_hash", sa.String(64)),
        sa.Column("request_id", sa.String(40)),
        sa.Column("details", sa.JSON),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_audit_events_actor_id", "audit_events", ["actor_id"])
    op.create_index("ix_audit_events_action", "audit_events", ["action"])
    op.create_index("ix_audit_events_created_at", "audit_events", ["created_at"])


def downgrade() -> None:
    raise NotImplementedError(
        "0002 is not reversible automatically (it drops the legacy medical_documents table). "
        "Restore from the backup taken before upgrading."
    )
