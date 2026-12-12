"""User data isolation and conversation management."""
API = "/api/v1"


def _chat(c, msg, cid=None):
    r = c.post(f"{API}/chat", json={"message": msg, "conversation_id": cid})
    assert r.status_code == 200, r.text
    return r.json()["conversation_id"]


def test_users_cannot_access_each_others_conversations(make_client):
    alice = make_client("alice@example.org")
    mallory = make_client("mallory@example.org")
    cid = _chat(alice, "Hello")
    assert mallory.get(f"{API}/conversations/{cid}").status_code == 404
    assert mallory.patch(f"{API}/conversations/{cid}", json={"title": "pwned"}).status_code == 404
    assert mallory.delete(f"{API}/conversations/{cid}").status_code == 404
    assert mallory.post(f"{API}/chat", json={"message": "hi", "conversation_id": cid}).status_code == 404
    assert mallory.get(f"{API}/conversations").json() == []
    assert len(alice.get(f"{API}/conversations/{cid}").json()["messages"]) == 2


def test_rename_search_and_delete(alice):
    cid = _chat(alice, "Hello")
    r = alice.patch(f"{API}/conversations/{cid}", json={"title": "Sleep questions"})
    assert r.status_code == 200 and r.json()["title"] == "Sleep questions"
    assert [c["id"] for c in alice.get(f"{API}/conversations", params={"q": "sleep"}).json()] == [cid]
    assert alice.get(f"{API}/conversations", params={"q": "zzz"}).json() == []
    assert alice.delete(f"{API}/conversations/{cid}").status_code == 204
    assert alice.get(f"{API}/conversations/{cid}").status_code == 404


def test_conversation_list_ordered_by_recent_activity(alice):
    first = _chat(alice, "Hello")
    second = _chat(alice, "Hi there")
    _chat(alice, "thanks", first)
    ids = [c["id"] for c in alice.get(f"{API}/conversations").json()]
    assert ids == [first, second]
