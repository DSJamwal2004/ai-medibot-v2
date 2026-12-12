"""Chat turn orchestration.

safety screen → (emergency | small talk | retrieval → grounded generation or extractive fallback)
→ citation validation → persistence (message + decision log) → rolling summary.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Conversation, DecisionLog, Message, User
from app.services import conversation_service as convs
from app.services.embeddings import EmbeddingError
from app.services.llm import LLMClient, LLMError, get_llm_client, parse_json
from app.services.prompts import CONDENSE_SYSTEM, answer_system_prompt, answer_user_turn
from app.services.retrieval import RetrievalResult, RetrievedChunk, retrieve
from app.services.safety import SafetyResult, emergency_message, is_smalltalk, max_risk, screen
from app.utils.logger import get_logger

logger = get_logger("assistant")

_EXCERPT_CHARS = 320
_SOURCE_BODY_CHARS = 1800


@dataclass
class TurnResult:
    conversation: Conversation
    user_message: Message
    assistant_message: Message


def _excerpt(text: str, n: int = _EXCERPT_CHARS) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " …"


def _source_meta(number: int, c: RetrievedChunk, cited: bool) -> dict:
    return {
        "number": number,
        "chunk_id": c.chunk_id,
        "source_id": c.source_id,
        "title": c.title,
        "source_name": c.source_name,
        "url": c.url,
        "excerpt": _excerpt(c.content),
        "similarity": round(c.similarity, 3),
        "cited": cited,
    }


def _smalltalk_reply(text: str) -> str:
    t = text.lower()
    if re.search(r"\b(thanks|thank you|thx)\b", t):
        return "You're welcome. If anything changes or you have another health question, I'm here."
    if re.search(r"\b(bye|goodbye)\b", t):
        return "Take care. If symptoms get worse or you're worried, contact a healthcare professional."
    return (
        "Hello, I'm MediBot, an AI health-information assistant. I can explain symptoms, conditions, tests and "
        "medicines using a medical knowledge base (with sources), help you think about when to seek care, and "
        "pass your conversation to a clinician for review if you ask.\n\n"
        "I can't diagnose or prescribe. What would you like to know?"
    )


def _condense_query(llm: Optional[LLMClient], history: list[dict], question: str) -> str:
    if not history:
        return question
    if llm is None:
        # Without an LLM, add the previous user message for short follow-ups ("what about children?").
        prev = next((h["content"] for h in reversed(history) if h["role"] == "user"), "")
        return f"{prev[:300]} {question}" if len(question.split()) < 8 and prev else question
    convo = "\n".join(f"{h['role'].upper()}: {h['content'][:600]}" for h in history[-6:])
    try:
        q = llm.complete(
            CONDENSE_SYSTEM,
            [{"role": "user", "content": f"Conversation:\n{convo}\n\nLatest message: {question}\n\nStandalone query:"}],
            max_tokens=80,
            timeout=settings.LLM_HELPER_TIMEOUT_SECONDS,
        ).strip().strip('"')
        return q[:400] if q else question
    except LLMError as e:
        logger.warning("condense_failed", error=str(e))
        return question


def _extractive_answer(retrieval: Optional[RetrievalResult], reason: str) -> tuple[str, list[dict]]:
    header = f"**AI answer generation is unavailable right now** ({reason})."
    if not retrieval or not retrieval.chunks:
        return (
            f"{header}\n\nI also couldn't find a passage in the MediBot knowledge base that matches your question. "
            "Please try rephrasing, or ask a pharmacist, doctor or your local health service.",
            [],
        )
    parts, sources = [], []
    for i, c in enumerate(retrieval.chunks[:3], start=1):
        parts.append(f"**{c.heading or c.title}** [{i}]\n\n{_excerpt(c.content, 700)}")
        sources.append(_source_meta(i, c, True))
    body = "\n\n".join(parts)
    return (
        f"{header} Below are the most relevant passages from the knowledge base, quoted directly — "
        f"they may not answer your exact question.\n\n{body}",
        sources,
    )


def _generate(
    llm: LLMClient, conv: Conversation, history: list[dict], question: str, retrieval: Optional[RetrievalResult]
) -> dict:
    chunks = retrieval.chunks if retrieval else []
    numbered = [(i, c.heading or c.title, c.content[:_SOURCE_BODY_CHARS]) for i, c in enumerate(chunks, start=1)]
    messages = []
    if conv.summary:
        messages.append({"role": "user", "content": f"(Summary of earlier messages in this conversation: {conv.summary})"})
        messages.append({"role": "assistant", "content": "Understood."})
    messages += [{"role": h["role"], "content": h["content"]} for h in history]
    messages.append({"role": "user", "content": answer_user_turn(question, numbered)})
    raw = llm.complete(answer_system_prompt(), messages, json_mode=True)
    data = parse_json(raw)
    answer = str(data.get("answer") or "").strip()
    if not answer:
        raise LLMError("model returned an empty answer")

    valid = set(range(1, len(chunks) + 1))
    cited_in_text = {int(n) for n in re.findall(r"\[(\d{1,2})\]", answer)}
    declared = {int(n) for n in data.get("cited_sources") or [] if str(n).isdigit()}
    invalid = (cited_in_text | declared) - valid
    if invalid:  # strip markers that point at nothing — never show a fabricated citation
        answer = re.sub(r"\[(\d{1,2})\]", lambda m: "" if int(m.group(1)) in invalid else m.group(0), answer)
    cited = sorted((cited_in_text | declared) & valid & {int(n) for n in re.findall(r"\[(\d{1,2})\]", answer)})
    risk = data.get("risk_level") if data.get("risk_level") in ("low", "medium", "high") else "low"
    return {
        "answer": answer,
        "cited": cited,
        "risk_level": risk,
        "suggest_escalation": bool(data.get("suggest_escalation")),
        "used_general": bool(data.get("used_general_knowledge")) or not cited,
        "is_medical": bool(data.get("is_medical", True)),
        "sources": [_source_meta(i, c, i in cited) for i, c in enumerate(chunks, start=1) if i in cited],
    }


def _urgency(safety: SafetyResult, risk: str) -> str:
    if safety.emergency:
        return "emergency"
    return "consult_doctor" if risk in ("medium", "high") else "none"


def handle_turn(db: Session, user: User, text: str, conversation_id: Optional[int]) -> TurnResult:
    t0 = time.monotonic()
    llm = get_llm_client()
    provider = llm.name if llm else "none"

    conv = convs.get_owned_conversation(db, user.id, conversation_id) if conversation_id else convs.create_conversation(db, user.id)
    if not conv.title:
        conv.title = convs.make_title(text)
    user_msg = convs.add_message(db, conv, "user", text)
    history = convs.recent_history(db, conv, before_message_id=user_msg.id)
    db.commit()  # persist the user's message and release the DB connection during model calls

    safety = screen(text)
    retrieval: Optional[RetrievalResult] = None
    error: Optional[str] = None
    notice: Optional[str] = None
    search_query = text

    if safety.emergency:
        mode, content, sources, grounded = "emergency", emergency_message(safety), [], False
        risk, suggest = "high", True
    elif is_smalltalk(text):
        mode, content, sources, grounded, risk, suggest = "smalltalk", _smalltalk_reply(text), [], False, "low", False
    else:
        search_query = _condense_query(llm, history, text)
        try:
            retrieval = retrieve(db, search_query)
        except EmbeddingError as e:
            error = str(e)
            logger.error("retrieval_failed", error=error)
        except Exception as e:  # noqa: BLE001 — retrieval must not break the turn
            error = f"retrieval error: {type(e).__name__}"
            logger.error("retrieval_failed", error=error)
            db.rollback()

        if llm is None:
            mode = "extractive"
            content, sources = _extractive_answer(retrieval, "no AI model is configured on this server")
            grounded, risk, suggest = bool(sources), safety.risk_floor, safety.risk_floor == "high"
        else:
            try:
                gen = _generate(llm, conv, history, text, retrieval)
                mode, content, sources = "generated", gen["answer"], gen["sources"]
                grounded = bool(gen["cited"])
                risk = max_risk(safety.risk_floor, gen["risk_level"])
                suggest = gen["suggest_escalation"] or risk == "high"
                if gen["used_general"] and gen["is_medical"]:
                    notice = (
                        "Parts of this answer are general information, not from the MediBot knowledge base."
                        if grounded
                        else "The knowledge base did not cover this question; this answer is general information only."
                    )
                if retrieval is None:
                    notice = "The knowledge base could not be searched just now; this answer is general information only."
                if not gen["is_medical"] and not grounded:
                    notice = "MediBot is designed for health questions — symptoms, conditions, tests and treatments."
            except LLMError as e:
                error = f"llm: {e}"
                logger.warning("generation_failed", error=str(e))
                mode = "extractive"
                content, sources = _extractive_answer(retrieval, "the AI model did not respond")
                grounded, risk, suggest = bool(sources), safety.risk_floor, safety.risk_floor == "high"
        if retrieval is None and error and mode != "generated":
            mode = "unavailable"

    if safety.mentioned_flags and not safety.emergency and mode == "generated":
        notice = (notice + " " if notice else "") + f"If anyone is experiencing these symptoms now, call {settings.EMERGENCY_NUMBER}."

    urgency = _urgency(safety, risk)
    meta = {
        "mode": mode,
        "grounded": grounded,
        "risk_level": risk,
        "urgency": urgency,
        "suggest_escalation": suggest,
        "red_flags": safety.flags,
        "sources": sources,
        "provider": provider if mode == "generated" else ("none" if mode != "smalltalk" else "rules"),
        "notice": notice,
    }
    if mode == "emergency":
        meta["provider"] = "safety rules"

    assistant_msg = convs.add_message(db, conv, "assistant", content, meta)
    db.add(
        DecisionLog(
            message_id=assistant_msg.id,
            conversation_id=conv.id,
            user_id=user.id,
            risk_level=risk,
            urgency=urgency,
            should_escalate=suggest,
            red_flags_triggered=safety.flags,
            citations=[{"chunk_id": s["chunk_id"], "number": s["number"]} for s in sources],
            llm_provider=provider,
            latency_ms=int((time.monotonic() - t0) * 1000),
            mode=mode,
            grounded=grounded,
            retrieval=(retrieval.log_summary() | {"condensed": search_query != text}) if retrieval else None,
            error=error[:300] if error else None,
        )
    )
    try:
        convs.maybe_update_summary(db, conv, llm)
    except Exception as e:  # noqa: BLE001 — memory maintenance must never fail the turn
        logger.warning("summary_update_error", error=type(e).__name__)
    db.commit()
    logger.info("turn_complete", conversation_id=conv.id, mode=mode, grounded=grounded, risk=risk,
                latency_ms=int((time.monotonic() - t0) * 1000))
    return TurnResult(conversation=conv, user_message=user_msg, assistant_message=assistant_msg)
