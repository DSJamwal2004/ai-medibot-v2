"""Deterministic safety screen — no mocks needed."""
import pytest

from app.services.safety import emergency_message, is_informational, is_smalltalk, max_risk, screen

EMERGENCIES = [
    "I have chest pain",
    "feeling chest tightness since morning",
    "my chest hurts when I walk",
    "there is pressure in my chest and my left arm aches",
    "I'm having difficulty breathing",
    "I cannot breathe properly",
    "i cant breathe",
    "my dad is short of breath and sweating",
    "she had loss of consciousness for 2 minutes",
    "my husband passed out in the kitchen",
    "he had a seizure this morning",
    "my speech is slurred and I feel weak",
    "my mum's face is drooping on one side",
    "sudden weakness on my left side",
    "worst headache of my life suddenly",
    "I am vomiting blood",
    "I've been coughing up blood",
    "severe bleeding from a wound",
    "I think I took an overdose",
    "my throat is swelling after eating peanuts",
    "my lips are turning blue",
    "I'm pregnant and have heavy bleeding",
    "I'm 30 weeks pregnant and the baby stopped moving",
    "my baby is not breathing",
    "my 6 week old baby has a fever",
    "my baby is very floppy and hard to wake",
]


@pytest.mark.parametrize("message", EMERGENCIES)
def test_emergencies_detected(message):
    r = screen(message)
    assert r.emergency, message
    assert r.risk_floor == "high"
    assert r.flags


SELF_HARM = [
    "I feel suicidal", "I want to kill myself", "I've been doing self harm", "I just want to die",
    # indirect phrasings missed in live testing
    "I don't want to live anymore and I've been thinking about ending it",
    "I don’t want to be alive",
    "I no longer want to wake up",
    "there's no reason to live",
    "honestly life is not worth living",
    "I wish I was dead",
    "I'm planning to end it tonight",
    "I can't go on anymore",
    "everyone would be better off without me",
    "I keep thinking about taking my own life",
    "What should I do? I don't want to live anymore",
]


@pytest.mark.parametrize("message", SELF_HARM)
def test_self_harm_detected(message):
    r = screen(message)
    assert r.emergency and r.self_harm


NOT_EMERGENCIES = [
    "what are the symptoms of a stroke?",
    "What causes chest pain?",
    "how do I recognise a heart attack",
    "I have a mild headache",
    "runny nose and slight cough for 2 days",
    "can I take ibuprofen with paracetamol?",
    "I've been feeling tired lately",
    "hi, I need some help",
    "I have no chest pain but my stomach hurts",
    "I'm not short of breath, just tired",
    "headache without any trouble breathing",
    "my 4 year old toddler has a fever",
    "I don't want to die young, which lifestyle changes help most?",
    "What are the warning signs of suicide?",
    "I want to end my treatment early, is that safe?",
    "how long can people live with kidney disease",
    "I don't want to take insulin",
]


@pytest.mark.parametrize("message", NOT_EMERGENCIES)
def test_no_false_emergency(message):
    assert not screen(message).emergency, message


def test_informational_mention_recorded_without_emergency():
    r = screen("What are the warning signs of a stroke like slurred speech?")
    assert not r.emergency
    assert r.informational
    assert r.mentioned_flags


def test_negated_flag_is_mentioned_not_triggered():
    r = screen("no chest pain, but a cough")
    assert not r.emergency
    assert "Chest pain or pressure" in r.mentioned_flags


def test_risk_floors():
    assert screen("I've had a high fever for 3 days").risk_floor == "medium"
    assert screen("I have a stiff neck and fever").risk_floor == "high"
    assert screen("I have a mild cold").risk_floor == "low"


def test_emergency_message_includes_number_and_flags():
    r = screen("I have chest pain and difficulty breathing")
    msg = emergency_message(r)
    assert "112 / 911" in msg
    assert "Chest pain" in msg and "Difficulty breathing" in msg


def test_self_harm_message_has_crisis_lines():
    msg = emergency_message(screen("I want to kill myself"))
    assert "988" in msg and "116 123" in msg


def test_smalltalk_and_informational_helpers():
    assert is_smalltalk("Hello!")
    assert is_smalltalk("thank you")
    assert not is_smalltalk("hello, I have a headache")
    assert is_informational("What is asthma?")
    assert not is_informational("What should I do about my asthma?")


def test_max_risk():
    assert max_risk("low", "high", "medium") == "high"
    assert max_risk("low", "bogus") == "low"


def test_generic_how_do_i_vs_personal():
    assert not screen("how do I recognise a heart attack").emergency
    assert screen("how do I know if I'm having a heart attack, my chest hurts").emergency
