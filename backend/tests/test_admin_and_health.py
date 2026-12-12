from app.db.session import SessionLocal
from app.services.retrieval import retrieve

API = "/api/v1"

DOC = (
    "Heat exhaustion happens when the body overheats. Symptoms include heavy sweating, cold clammy skin, "
    "a fast weak pulse, nausea, muscle cramps, tiredness and dizziness. Move to a cool place, loosen clothing, "
    "sip water and apply cool wet cloths. Seek help if symptoms get worse or last longer than one hour.\n\n"
) * 3


def test_admin_upload_makes_document_retrievable(make_client):
    admin = make_client("admin@example.org", role="admin")
    r = admin.post(
        f"{API}/admin/documents",
        files={"file": ("heat.txt", DOC.encode(), "text/plain")},
        data={"title": "Heat exhaustion", "source_name": "Test Health Service", "url": "https://example.org/heat"},
    )
    assert r.status_code == 201, r.text
    src = r.json()
    assert src["kind"] == "upload" and src["chunk_count"] >= 1
    with SessionLocal() as db:
        res = retrieve(db, "what are the signs of heat exhaustion")
    assert res.chunks and res.chunks[0].source_id == src["id"]

    listing = admin.get(f"{API}/admin/documents", params={"kind": "upload"}).json()
    assert listing["total"] == 1
    stats = admin.get(f"{API}/admin/knowledge/stats").json()
    assert stats["by_kind"] == {"upload": 1}
    assert admin.delete(f"{API}/admin/documents/{src['id']}").status_code == 204
    assert admin.get(f"{API}/admin/documents").json()["total"] == 0
    actions = [a["action"] for a in admin.get(f"{API}/admin/audit").json()]
    assert "document.uploaded" in actions and "document.deleted" in actions


def test_upload_rejects_bad_files(make_client):
    admin = make_client("admin@example.org", role="admin")
    for name, content in [("x.exe", b"MZ" * 100), ("x.pdf", b"not really a pdf" * 20), ("x.txt", b"tiny")]:
        r = admin.post(f"{API}/admin/documents", files={"file": (name, content)},
                       data={"title": "Bad file", "source_name": "Test"})
        assert r.status_code == 422, name


def test_admin_endpoints_require_admin(make_client):
    user = make_client("user@example.org")
    clinician = make_client("clin@example.org", role="clinician")
    for c in (user, clinician):
        assert c.get(f"{API}/admin/users").status_code == 403
        assert c.post(f"{API}/admin/documents", files={"file": ("a.txt", DOC.encode())},
                      data={"title": "x title", "source_name": "y"}).status_code == 403
    assert clinician.get(f"{API}/admin/knowledge/stats").status_code == 200
    assert user.get(f"{API}/admin/knowledge/stats").status_code == 403


def test_role_change_forces_relogin(make_client):
    admin = make_client("admin@example.org", role="admin")
    user = make_client("user@example.org")
    uid = user.get(f"{API}/auth/me").json()["id"]
    assert admin.patch(f"{API}/admin/users/{uid}/role", json={"role": "clinician"}).json()["role"] == "clinician"
    assert user.get(f"{API}/auth/me").status_code == 401
    me = admin.get(f"{API}/auth/me").json()
    assert admin.patch(f"{API}/admin/users/{me['id']}/role", json={"role": "user"}).status_code == 409


def test_health_ready_status(client, corpus):
    assert client.get(f"{API}/health").json()["status"] == "ok"
    ready = client.get(f"{API}/ready")
    assert ready.status_code == 200 and ready.json()["checks"]["schema_version"] == "0002_v23_schema"
    assert ready.json()["checks"]["knowledge_chunks"] == 4
    status = client.get(f"{API}/status").json()
    assert status["ai_generation"] is False and status["provider"] == "none"
    r = client.get(f"{API}/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-request-id"]
