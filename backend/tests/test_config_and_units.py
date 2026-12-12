import hashlib

import pytest

from app.core.config import Settings
from app.core.security import PasswordPolicyError, create_access_token, decode_access_token, hash_password, validate_password, verify_password
from app.services.ingestion import IngestionError, extract_text, split_text
from app.services.llm import LLMError, parse_json

PROD = dict(
    ENVIRONMENT="production",
    DATABASE_URL="postgresql://u:p@db.example.net/medibot",
    CORS_ORIGINS="https://medibot.example.org",
    SECRET_KEY="x" * 64,
    _env_file=None,
)


def test_production_accepts_strong_config():
    s = Settings(**PROD)
    assert s.DATABASE_URL.startswith("postgresql+psycopg://")
    assert s.cookie_secure is True
    assert s.CORS_ORIGINS == ["https://medibot.example.org"]


@pytest.mark.parametrize("override", [
    {"SECRET_KEY": ""},
    {"SECRET_KEY": "short"},
    {"SECRET_KEY": "change-me-in-production-use-random-32-byte-string"},
    {"CORS_ORIGINS": "http://localhost:3000"},
    {"DATABASE_URL": "postgresql://medibot:medibot@localhost/medibot"},
])
def test_production_rejects_insecure_config(override):
    with pytest.raises(ValueError):
        Settings(**(PROD | override))


def test_leaked_secret_is_rejected_by_hash():
    from app.core import config

    assert len(config._LEAKED_SECRET_SHA256) == 1
    sample = "y" * 64
    assert not config._is_weak_secret(sample)
    config._LEAKED_SECRET_SHA256.add(hashlib.sha256(sample.encode()).hexdigest())
    try:
        assert config._is_weak_secret(sample)
    finally:
        config._LEAKED_SECRET_SHA256.discard(hashlib.sha256(sample.encode()).hexdigest())


def test_llm_requires_model():
    with pytest.raises(ValueError):
        Settings(LLM_PROVIDER="openai_compatible", LLM_MODEL="", _env_file=None)


def test_password_policy_and_hashing():
    for bad in ["short1", "onlyletterslong", "a" * 80 + "1"]:
        with pytest.raises(PasswordPolicyError):
            validate_password(bad)
    with pytest.raises(PasswordPolicyError):
        validate_password("aliceinwonder1", "alice@example.org")
    validate_password("correct-horse-42")
    h = hash_password("correct-horse-42")
    assert verify_password("correct-horse-42", h)
    assert not verify_password("wrong-horse-42", h)
    assert not verify_password("x", "not-a-hash")


def test_token_roundtrip_and_tamper():
    tok = create_access_token(7, 3, "user")
    payload = decode_access_token(tok)
    assert payload["sub"] == "7" and payload["ver"] == 3
    assert decode_access_token(tok[:-2] + "aa") is None


def test_split_text_bounds():
    text = ("Sentence number one is here. " * 200).strip()
    chunks = split_text(text, size=500, overlap=50)
    assert len(chunks) > 5
    assert all(len(c) <= 560 for c in chunks)
    assert split_text("short text") == ["short text"]


def test_extract_text_validation():
    with pytest.raises(IngestionError):
        extract_text("evil.exe", b"MZ....")
    with pytest.raises(IngestionError):
        extract_text("fake.pdf", b"not a pdf at all" * 10)
    with pytest.raises(IngestionError):
        extract_text("tiny.txt", b"too short")
    assert "Hydration" in extract_text("notes.md", ("Hydration matters. " * 10).encode())


def test_parse_json():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Sure! {"a": 2} hope that helps') == {"a": 2}
    with pytest.raises(LLMError):
        parse_json("no json here")
    with pytest.raises(LLMError):
        parse_json("[1, 2]")


def test_llm_timeout_is_not_retried_but_server_errors_are(monkeypatch):
    import httpx

    from app.services import llm

    calls = []

    def timeout_post(*args, **kwargs):
        calls.append(kwargs["timeout"])
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(httpx, "post", timeout_post)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    with pytest.raises(llm.LLMError, match="timed out"):
        llm._post_with_retry("http://x", {}, {}, timeout=7)
    assert calls == [7]

    calls.clear()

    def flaky_post(*args, **kwargs):
        calls.append(1)
        return httpx.Response(503, request=httpx.Request("POST", "http://x"))

    monkeypatch.setattr(httpx, "post", flaky_post)
    with pytest.raises(llm.LLMError, match="503"):
        llm._post_with_retry("http://x", {}, {})
    assert len(calls) == 2
