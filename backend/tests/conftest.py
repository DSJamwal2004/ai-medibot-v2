"""Test configuration: integration tests run against a real PostgreSQL + pgvector database.

Set TEST_DATABASE_URL (default: DATABASE_URL from ../.env with database medibot_test). Schema comes from the
real Alembic migrations; tables are truncated between tests. The LLM is replaced by a scripted fake
(the only mocked component); embeddings use the real model.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re

os.environ["ENVIRONMENT"] = "test"


def _test_database_url() -> str:
    """TEST_DATABASE_URL, or the DATABASE_URL from ../.env with the database renamed to medibot_test."""
    if os.environ.get("TEST_DATABASE_URL"):
        return os.environ["TEST_DATABASE_URL"]
    env_file = Path(__file__).resolve().parents[2] / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("DATABASE_URL="):
                base = line.split("=", 1)[1].strip()
                return base.rsplit("/", 1)[0] + "/medibot_test"
    raise RuntimeError("Set TEST_DATABASE_URL (a dedicated, disposable test database).")


os.environ["DATABASE_URL"] = _test_database_url()
os.environ["LLM_PROVIDER"] = "none"
os.environ["LLM_MODEL"] = ""
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-0123456789"
os.environ["ESCALATION_WEBHOOK_URL"] = ""
os.environ["BOOTSTRAP_ADMIN_EMAIL"] = ""
os.environ["AUTO_MIGRATE"] = "false"
os.environ["EMERGENCY_NUMBER"] = "112 / 911"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.ratelimit import limiter  # noqa: E402
from app.db.migrate import run_migrations  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.services.llm import LLMError, set_llm_client  # noqa: E402
from app.services.prompts import CONDENSE_SYSTEM, SUMMARY_SYSTEM  # noqa: E402

TABLES = "audit_events, escalation_events, escalations, decision_logs, messages, conversations, document_chunks, document_sources, users"

CORPUS = [
    ("Migraine", "What are the symptoms of Migraine?",
     "A migraine is a headache that can cause severe throbbing pain or a pulsing sensation, usually on one side of "
     "the head. It is often accompanied by nausea, vomiting, and extreme sensitivity to light and sound. Migraine "
     "attacks can last for hours to days."),
    ("Type 2 diabetes", "What are the symptoms of type 2 diabetes?",
     "Symptoms of type 2 diabetes include increased thirst, frequent urination, increased hunger, unintended weight "
     "loss, fatigue, blurred vision, slow-healing sores and frequent infections."),
    ("Type 2 diabetes", "How is type 2 diabetes treated?",
     "Type 2 diabetes is managed with healthy eating, regular physical activity and weight management. Some people "
     "also need diabetes medicines such as metformin or insulin therapy, and regular blood sugar monitoring."),
    ("Asthma", "What is asthma?",
     "Asthma is a chronic disease that inflames and narrows the airways of the lungs, causing recurring periods of "
     "wheezing, chest tightness, shortness of breath and coughing, often at night or early morning."),
]


def _seed_corpus():
    from app.services.ingestion import ChunkInput, store_source

    with SessionLocal() as db:
        for i, (title, q, a) in enumerate(CORPUS):
            store_source(db, title=title, source_name="MedlinePlus (NIH/NLM)", kind="medquad",
                         url=f"https://example.org/{i}", chunks=[ChunkInput(content=a, heading=q)],
                         external_id=f"test:{i}")
        db.commit()


@pytest.fixture(scope="session", autouse=True)
def _schema():
    run_migrations()
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean_db():
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    limiter.reset()
    set_llm_client(None)
    yield
    set_llm_client(None)


@pytest.fixture
def corpus():
    _seed_corpus()


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


def register(client: TestClient, email: str = "alice@example.org", password: str = "correct-horse-42") -> TestClient:
    r = client.post("/api/v1/auth/register", json={"email": email, "password": password, "accept_terms": True})
    assert r.status_code == 201, r.text
    client.headers["X-Requested-With"] = "medibot"
    return client


@pytest.fixture
def alice(client):
    return register(client)


@pytest.fixture
def make_client():
    from app.main import app

    clients = []

    def _make(email: str, role: str = "user") -> TestClient:
        c = TestClient(app)
        clients.append(c)
        register(c, email)
        if role != "user":
            with engine.begin() as conn:
                conn.execute(text("UPDATE users SET role=:r WHERE email=:e"), {"r": role, "e": email})
            r = c.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-42"})
            assert r.status_code == 200
        c.headers["X-Requested-With"] = "medibot"
        return c

    yield _make
    for c in clients:
        c.close()


class FakeLLM:
    """Scripted LLM. Records every call so tests can assert what context the model received."""

    name = "fake-llm"

    def __init__(self, answer_fn=None, fail: bool = False):
        self.calls: list[dict] = []
        self.answer_fn = answer_fn
        self.fail = fail

    def complete(self, system, messages, *, json_mode=False, max_tokens=None, timeout=None):
        self.calls.append({"system": system, "messages": messages, "json_mode": json_mode})
        if self.fail:
            raise LLMError("provider returned HTTP 503")
        if system == CONDENSE_SYSTEM:
            latest = messages[-1]["content"].split("Latest message:")[-1].split("\n")[0].strip()
            convo = messages[-1]["content"]
            topic = "diabetes" if "diabetes" in convo.lower() else ""
            return f"{topic} {latest}".strip()
        if system == SUMMARY_SYSTEM:
            return "User asked about diabetes symptoms and treatment."
        user_turn = messages[-1]["content"]
        n_sources = len(re.findall(r"^\[(\d+)\] ", user_turn, re.M))
        if self.answer_fn:
            return json.dumps(self.answer_fn(user_turn, n_sources))
        if n_sources:
            return json.dumps({
                "answer": "According to the knowledge base, this is described in the sources [1]. Unsupported claim [9].",
                "cited_sources": [1, 9], "used_general_knowledge": False, "risk_level": "low",
                "suggest_escalation": False, "is_medical": True,
            })
        return json.dumps({
            "answer": "The knowledge base does not cover this. In general, stay hydrated.",
            "cited_sources": [], "used_general_knowledge": True, "risk_level": "low",
            "suggest_escalation": False, "is_medical": True,
        })

    @property
    def answer_calls(self):
        return [c for c in self.calls if c["system"] not in (CONDENSE_SYSTEM, SUMMARY_SYSTEM)]


@pytest.fixture
def fake_llm():
    llm = FakeLLM()
    set_llm_client(llm)
    return llm
