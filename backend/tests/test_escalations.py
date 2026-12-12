from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import AuditEvent

API = "/api/v1"


def _conversation(c):
    return c.post(f"{API}/chat", json={"message": "I have had a cough for three weeks"}).json()["conversation_id"]


def _request(c, cid, **kw):
    body = {"conversation_id": cid, "reason": "Cough not improving", "urgency": "soon", "consent_to_share": True} | kw
    return c.post(f"{API}/escalations", json=body)


def test_full_escalation_lifecycle(make_client):
    alice = make_client("alice@example.org")
    doc = make_client("doctor@example.org", role="clinician")
    cid = _conversation(alice)

    r = _request(alice, cid)
    assert r.status_code == 201
    esc = r.json()
    assert esc["status"] == "requested"
    assert esc["notification_status"] == "not_configured"  # truthful: no notifier configured
    assert _request(alice, cid).status_code == 409  # one open request per conversation

    queue = doc.get(f"{API}/clinician/escalations").json()
    assert [e["id"] for e in queue] == [esc["id"]]
    detail = doc.get(f"{API}/clinician/escalations/{esc['id']}").json()
    assert detail["user_email"] == "alice@example.org"
    assert any("cough" in m["content"].lower() for m in detail["context_snapshot"])

    r = doc.patch(f"{API}/clinician/escalations/{esc['id']}", json={"status": "in_review", "assign_to_me": True,
                                                                     "note": "internal: check history"})
    assert r.status_code == 200 and r.json()["assigned_to_email"] == "doctor@example.org"
    # responded requires a response
    assert doc.patch(f"{API}/clinician/escalations/{esc['id']}", json={"status": "responded"}).status_code == 422
    r = doc.patch(f"{API}/clinician/escalations/{esc['id']}", json={"clinician_response": "Please book a GP visit this week."})
    assert r.json()["status"] == "responded"
    assert doc.patch(f"{API}/clinician/escalations/{esc['id']}", json={"status": "requested"}).status_code in (409, 422)

    mine = alice.get(f"{API}/escalations/{esc['id']}").json()
    assert mine["status"] == "responded" and "GP visit" in mine["clinician_response"]
    assert all(e["note"] is None for e in mine["events"]), "internal notes must not reach the user"
    assert [e["to_status"] for e in mine["events"] if e["event_type"] == "status_changed"] == ["in_review", "responded"]

    with SessionLocal() as db:
        actions = {a.action for a in db.scalars(select(AuditEvent))}
    assert {"escalation.created", "escalation.viewed", "escalation.updated"} <= actions


def test_escalation_access_control(make_client):
    alice = make_client("alice@example.org")
    bob = make_client("bob@example.org")
    cid = _conversation(alice)
    assert _request(alice, cid, consent_to_share=False).status_code == 422
    assert _request(bob, cid).status_code == 404  # cannot escalate someone else's conversation
    esc_id = _request(alice, cid).json()["id"]
    assert bob.get(f"{API}/escalations/{esc_id}").status_code == 404
    assert bob.get(f"{API}/escalations").json() == []
    assert bob.get(f"{API}/clinician/escalations").status_code == 403
    assert bob.patch(f"{API}/clinician/escalations/{esc_id}", json={"status": "closed"}).status_code == 403


def test_user_can_cancel_open_request(make_client):
    alice = make_client("alice@example.org")
    cid = _conversation(alice)
    esc_id = _request(alice, cid).json()["id"]
    r = alice.post(f"{API}/escalations/{esc_id}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert alice.post(f"{API}/escalations/{esc_id}/cancel").status_code == 409
    assert _request(alice, cid).status_code == 201  # a new request is allowed after cancelling


def test_webhook_notification_status(make_client, monkeypatch):
    from app.core.config import settings
    from app.services import escalation_service

    sent = {}

    class Resp:
        status_code = 200

    def fake_post(url, json, timeout):
        sent["payload"] = json
        return Resp()

    monkeypatch.setattr(settings, "ESCALATION_WEBHOOK_URL", "https://hooks.example.org/x")
    monkeypatch.setattr(escalation_service.httpx, "post", fake_post)
    alice = make_client("alice@example.org")
    esc = _request(alice, _conversation(alice)).json()
    assert esc["notification_status"] == "sent"
    assert "cough" not in str(sent["payload"]).lower(), "webhook must not contain health data"
