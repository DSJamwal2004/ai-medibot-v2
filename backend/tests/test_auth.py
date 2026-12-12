from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import AuditEvent, User
from tests.conftest import register

API = "/api/v1"


def test_register_sets_httponly_cookie_and_me_works(client):
    r = client.post(f"{API}/auth/register", json={"email": "Bob@Example.org", "password": "correct-horse-42",
                                                    "accept_terms": True, "full_name": " Bob "})
    assert r.status_code == 201
    cookie = r.headers["set-cookie"]
    assert "medibot_session=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert r.json()["user"]["email"] == "bob@example.org"
    me = client.get(f"{API}/auth/me")
    assert me.status_code == 200 and me.json()["full_name"] == "Bob" and me.json()["role"] == "user"


def test_register_requires_terms_and_policy(client):
    r = client.post(f"{API}/auth/register", json={"email": "c@example.org", "password": "correct-horse-42", "accept_terms": False})
    assert r.status_code == 400
    r = client.post(f"{API}/auth/register", json={"email": "c@example.org", "password": "short", "accept_terms": True})
    assert r.status_code == 422
    r = client.post(f"{API}/auth/register", json={"email": "not-an-email", "password": "correct-horse-42", "accept_terms": True})
    assert r.status_code == 422


def test_duplicate_email_case_insensitive(client):
    register(client, "dup@example.org")
    r = client.post(f"{API}/auth/register", json={"email": "DUP@example.org", "password": "correct-horse-42", "accept_terms": True})
    assert r.status_code == 409


def test_login_success_failure_and_audit(client):
    register(client, "erin@example.org")
    client.cookies.clear()
    assert client.post(f"{API}/auth/login", json={"email": "erin@example.org", "password": "wrong-pass-1"}).status_code == 401
    assert client.post(f"{API}/auth/login", json={"email": "nobody@example.org", "password": "wrong-pass-1"}).status_code == 401
    r = client.post(f"{API}/auth/login", json={"email": "ERIN@example.org", "password": "correct-horse-42"})
    assert r.status_code == 200
    with SessionLocal() as db:
        actions = [a.action for a in db.scalars(select(AuditEvent).order_by(AuditEvent.id))]
        details = [a.details for a in db.scalars(select(AuditEvent))]
    assert actions.count("auth.login_failed") == 2 and "auth.login" in actions
    assert all("password" not in str(d).lower() or "Invalid email or password" in str(d) for d in details)


def test_login_rate_limited(client):
    register(client, "rate@example.org")
    codes = [client.post(f"{API}/auth/login", json={"email": "rate@example.org", "password": "wrong-pass-1"}).status_code
             for _ in range(10)]
    assert codes[-1] == 429 and 401 in codes


def test_unauthenticated_requests_rejected(client):
    assert client.get(f"{API}/auth/me").status_code == 401
    assert client.get(f"{API}/conversations").status_code == 401
    assert client.post(f"{API}/chat", json={"message": "hi"}).status_code == 401
    assert client.get(f"{API}/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_cookie_auth_requires_csrf_header_for_unsafe_methods(alice):
    del alice.headers["X-Requested-With"]
    assert alice.get(f"{API}/conversations").status_code == 200  # safe method OK
    r = alice.post(f"{API}/chat", json={"message": "hello"})
    assert r.status_code == 403 and "CSRF" in r.json()["detail"]


def test_bearer_token_works_without_cookie(client):
    r = client.post(f"{API}/auth/register", json={"email": "api@example.org", "password": "correct-horse-42", "accept_terms": True})
    token = r.json()["access_token"]
    client.cookies.clear()
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_change_password_revokes_other_sessions(client):
    r = client.post(f"{API}/auth/register", json={"email": "pw@example.org", "password": "correct-horse-42", "accept_terms": True})
    old_token = r.json()["access_token"]
    client.headers["X-Requested-With"] = "medibot"
    bad = client.post(f"{API}/auth/change-password", json={"current_password": "nope-nope-1", "new_password": "another-horse-77"})
    assert bad.status_code == 400
    ok = client.post(f"{API}/auth/change-password", json={"current_password": "correct-horse-42", "new_password": "another-horse-77"})
    assert ok.status_code == 200
    assert client.get(f"{API}/auth/me").status_code == 200  # this device got a fresh cookie
    client.cookies.clear()
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 401


def test_logout_and_logout_all(alice):
    token_resp = alice.post(f"{API}/auth/login", json={"email": "alice@example.org", "password": "correct-horse-42"})
    token = token_resp.json()["access_token"]
    assert alice.post(f"{API}/auth/logout").status_code == 204
    assert alice.get(f"{API}/auth/me").status_code == 401
    # token still valid until logout-all
    assert alice.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert alice.post(f"{API}/auth/logout-all", headers={"Authorization": f"Bearer {token}"}).status_code == 204
    assert alice.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_update_profile(alice):
    r = alice.patch(f"{API}/auth/me", json={"full_name": "Alice A."})
    assert r.status_code == 200 and r.json()["full_name"] == "Alice A."


def test_delete_account_removes_data(alice, fake_llm, corpus):
    alice.post(f"{API}/chat", json={"message": "What are the symptoms of migraine?"})
    assert alice.request("DELETE", f"{API}/auth/me", json={"password": "wrong-pass-1"}).status_code == 400
    assert alice.request("DELETE", f"{API}/auth/me", json={"password": "correct-horse-42"}).status_code == 204
    with SessionLocal() as db:
        assert db.scalar(select(User).where(User.email == "alice@example.org")) is None
        from app.models import Conversation, Message
        assert db.scalars(select(Message)).all() == []
        assert db.scalars(select(Conversation)).all() == []
        assert "user.deleted" in [a.action for a in db.scalars(select(AuditEvent))]
