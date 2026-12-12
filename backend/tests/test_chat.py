"""Chat pipeline integration: real DB, real embeddings + retrieval, scripted LLM."""
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import DecisionLog
from app.services.llm import set_llm_client
from tests.conftest import FakeLLM

API = "/api/v1"


def chat(c, message, conversation_id=None):
    r = c.post(f"{API}/chat", json={"message": message, "conversation_id": conversation_id})
    assert r.status_code == 200, r.text
    return r.json()


def test_grounded_answer_with_validated_citations(alice, fake_llm, corpus):
    data = chat(alice, "What are the symptoms of type 2 diabetes?")
    meta = data["message"]["meta"]
    assert meta["mode"] == "generated" and meta["grounded"] is True
    assert "[1]" in data["message"]["content"]
    assert "[9]" not in data["message"]["content"], "citation to a non-existent source must be stripped"
    assert [s["number"] for s in meta["sources"]] == [1]
    src = meta["sources"][0]
    assert src["url"].startswith("https://example.org/") and "diabetes" in src["title"].lower()
    # the model actually received the retrieved passage
    prompt = fake_llm.answer_calls[0]["messages"][-1]["content"]
    assert "increased thirst" in prompt or "metformin" in prompt
    assert data["conversation_title"].startswith("What are the symptoms")


def test_no_relevant_sources_means_no_citations(alice, fake_llm, corpus):
    data = chat(alice, "How do I repair a punctured bicycle tyre?")
    meta = data["message"]["meta"]
    assert meta["sources"] == [] and meta["grounded"] is False
    assert "SOURCES: none found" in fake_llm.answer_calls[0]["messages"][-1]["content"]
    assert "general information" in (meta["notice"] or "")


def test_follow_up_uses_conversation_history(alice, fake_llm, corpus):
    first = chat(alice, "What are the symptoms of type 2 diabetes?")
    cid = first["conversation_id"]
    chat(alice, "How is it treated?", cid)
    second_call = fake_llm.answer_calls[1]["messages"]
    history_text = " ".join(m["content"] for m in second_call[:-1])
    assert "symptoms of type 2 diabetes" in history_text
    condense_calls = [c for c in fake_llm.calls if c not in fake_llm.answer_calls]
    assert condense_calls, "follow-up should be condensed into a standalone retrieval query"
    with SessionLocal() as db:
        log = db.scalars(select(DecisionLog).order_by(DecisionLog.id.desc())).first()
    assert log.retrieval["condensed"] is True
    # retrieval for the condensed query found the treatment passage
    assert "metformin" in second_call[-1]["content"]


def test_conversations_do_not_share_context(alice, fake_llm, corpus):
    a = chat(alice, "What are the symptoms of type 2 diabetes?")
    chat(alice, "Tell me about migraine")  # new conversation
    calls_before = len(fake_llm.answer_calls)
    chat(alice, "What is asthma?", None)
    last = fake_llm.answer_calls[calls_before]["messages"]
    assert all("diabetes" not in m["content"].lower() for m in last[:-1])
    assert a["conversation_id"] != chat(alice, "hi")["conversation_id"]


def test_emergency_short_circuits_without_llm(alice, fake_llm, corpus):
    data = chat(alice, "I have crushing chest pain and my left arm is numb")
    meta = data["message"]["meta"]
    assert meta["mode"] == "emergency" and meta["urgency"] == "emergency"
    assert meta["suggest_escalation"] is True and meta["risk_level"] == "high"
    assert "112 / 911" in data["message"]["content"]
    assert fake_llm.calls == []


def test_smalltalk(alice, fake_llm):
    data = chat(alice, "Hello!")
    assert data["message"]["meta"]["mode"] == "smalltalk"
    assert "can't diagnose" in data["message"]["content"]
    assert fake_llm.calls == []


def test_llm_failure_falls_back_to_extractive(alice, corpus):
    set_llm_client(FakeLLM(fail=True))
    data = chat(alice, "What are the symptoms of migraine?")
    meta = data["message"]["meta"]
    assert meta["mode"] == "extractive"
    assert "unavailable" in data["message"]["content"]
    assert "throbbing" in data["message"]["content"]  # real passage, quoted
    assert meta["sources"] and meta["sources"][0]["cited"] is True
    with SessionLocal() as db:
        assert "503" in db.scalars(select(DecisionLog)).first().error


def test_no_llm_configured_is_reported_honestly(alice, corpus):
    data = chat(alice, "What is asthma?")
    assert data["message"]["meta"]["mode"] == "extractive"
    assert "no AI model is configured" in data["message"]["content"]
    nothing = chat(alice, "How do I repair a punctured bicycle tyre?")
    assert "couldn't find a passage" in nothing["message"]["content"]
    assert nothing["message"]["meta"]["sources"] == []


def test_llm_risk_and_escalation_flags_are_used(alice, corpus):
    set_llm_client(FakeLLM(answer_fn=lambda turn, n: {
        "answer": "This needs a doctor today.", "cited_sources": [], "used_general_knowledge": True,
        "risk_level": "high", "suggest_escalation": True, "is_medical": True}))
    meta = chat(alice, "I've had a fever for a week and feel worse")["message"]["meta"]
    assert meta["risk_level"] == "high" and meta["urgency"] == "consult_doctor" and meta["suggest_escalation"]


def test_safety_floor_overrides_llm_low_risk(alice, corpus):
    set_llm_client(FakeLLM(answer_fn=lambda turn, n: {
        "answer": "ok", "cited_sources": [], "used_general_knowledge": True, "risk_level": "low",
        "suggest_escalation": False, "is_medical": True}))
    meta = chat(alice, "I have blood in my stool")["message"]["meta"]
    assert meta["risk_level"] == "high"


def test_validation_errors(alice):
    assert alice.post(f"{API}/chat", json={"message": "   "}).status_code == 422
    assert alice.post(f"{API}/chat", json={"message": "x" * 5000}).status_code == 422


def test_history_persisted_with_metadata(alice, fake_llm, corpus):
    first = chat(alice, "What are the symptoms of migraine?")
    detail = alice.get(f"{API}/conversations/{first['conversation_id']}").json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][1]["meta"]["sources"]


def test_long_conversation_builds_summary_and_bounds_context(alice, fake_llm, corpus):
    cid = None
    for i in range(9):
        cid = chat(alice, f"Question {i} about type 2 diabetes treatment", cid)["conversation_id"]
    last_call = fake_llm.answer_calls[-1]["messages"]
    # verbatim history is bounded (HISTORY_MAX_MESSAGES=10) + optional summary pair + current turn
    assert len(last_call) <= 13
    from app.models import Conversation
    with SessionLocal() as db:
        conv = db.get(Conversation, cid)
    assert conv.summary and conv.summary_upto_message_id
    assert "Summary of earlier messages" in last_call[0]["content"]


def test_off_topic_answer_carries_scope_notice(alice, corpus):
    set_llm_client(FakeLLM(answer_fn=lambda turn, n: {
        "answer": "The capital of Australia is Canberra.", "cited_sources": [], "used_general_knowledge": True,
        "risk_level": "low", "suggest_escalation": False, "is_medical": False}))
    meta = chat(alice, "What's the capital of Australia?")["message"]["meta"]
    assert meta["mode"] == "generated" and not meta["grounded"] and meta["sources"] == []
    assert "designed for health questions" in meta["notice"]
