"""Deterministic safety screen — runs before any retrieval or LLM call and cannot be overridden by them.

* Word-boundary regexes with common phrasings/typos (not raw substrings).
* Negation handling within the same clause ("no chest pain", "without trouble breathing").
* General-information questions ("what are the signs of a stroke?") with no personal reference are
  not treated as an emergency; the answer is still generated with emergency guidance.
* Context rules for pregnancy and infants.

Limitations: keyword screens cannot recognise every phrasing (see RISK_REGISTER.md R3). The LLM also
returns a risk level and the higher of the two is used.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.core.config import settings

_F = re.IGNORECASE

# (pattern, category, description)
EMERGENCY_PATTERNS: list[tuple[str, str, str]] = [
    # Cardiac
    (r"\bchest\s+(pain|pains|tightness|pressure|hurts?|hurting|ache|aching|discomfort)\b", "cardiac", "Chest pain or pressure"),
    (r"\b(pain|pressure|tightness)\s+in\s+(my|his|her|the)\s+chest\b", "cardiac", "Chest pain or pressure"),
    (r"\bheart\s+attack\b", "cardiac", "Possible heart attack"),
    # Breathing
    (r"\b(difficulty|trouble|struggling|hard)\s+(to\s+)?breath(e|ing)?\b", "breathing", "Difficulty breathing"),
    (r"\b(can'?t|cannot|can not|unable to|couldn'?t)\s+breath(e)?\b", "breathing", "Unable to breathe"),
    (r"\bnot\s+breathing\b", "breathing", "Not breathing"),
    (r"\b(severe\s+)?shortness\s+of\s+breath\b|\bshort\s+of\s+breath\b|\bbreathless(ness)?\b", "breathing", "Shortness of breath"),
    (r"\bgasping\s+(for\s+)?(air|breath)\b|\bchoking\b", "breathing", "Choking or gasping for air"),
    (r"\b(lips|face|skin)\s+(?:(?:are|is|turning|went|look|looks|getting|has|have|gone)\s+){0,2}(blue|grey|gray)\b|\bblue\s+lips\b", "breathing", "Blue lips or face"),
    # Neurological
    (r"\b(unconscious|unresponsive|passed\s+out|loss\s+of\s+consciousness|lost\s+consciousness|fainted|blacked\s+out)\b", "neuro", "Loss of consciousness"),
    (r"\b(seizure|seizures|seizing|convulsion|convulsions|convulsing)\b", "neuro", "Seizure"),
    (r"\bslurred\s+speech\b|\bspeech\s+(is\s+|was\s+|became\s+)?slurred\b|\bslurring\b", "stroke", "Slurred speech — possible stroke"),
    (r"\bface\s+(is\s+|was\s+)?droop(ing|y|s|ed)?\b|\bdroop(ing|y)\s+(face|mouth|smile)\b", "stroke", "Face drooping — possible stroke"),
    (r"\b(sudden|one[- ]sided)\s+(weakness|numbness|paralysis)\b|\barm\s+weakness\b", "stroke", "Sudden weakness or numbness — possible stroke"),
    (r"\b(can'?t|cannot|unable to)\s+(move|feel)\s+(my\s+)?(arm|leg|face|left side|right side)\b", "stroke", "Sudden weakness — possible stroke"),
    (r"\b(worst|thunderclap)\s+headache\b", "neuro", "Sudden severe ('worst ever') headache"),
    (r"\bsudden(ly)?\s+(severe\s+)?confus(ed|ion)\b", "neuro", "Sudden confusion"),
    # Bleeding
    (r"\b(vomiting|throwing\s+up|vomited)\s+blood\b", "bleeding", "Vomiting blood"),
    (r"\bcough(ing|ed)?\s+(up\s+)?blood\b", "bleeding", "Coughing up blood"),
    (r"\b(severe|heavy|uncontrolled|profuse)\s+bleeding\b|\bbleeding\s+(heavily|a\s+lot|won'?t\s+stop|that\s+won'?t\s+stop)\b", "bleeding", "Severe bleeding"),
    # Allergic
    (r"\b(throat|tongue|lips?)\s+(is\s+|are\s+)?(swelling|swollen|swelled|closing)\b|\bswollen\s+(throat|tongue|lips?)\b", "allergy", "Throat/tongue swelling — possible anaphylaxis"),
    (r"\banaphyla(xis|ctic)\b", "allergy", "Possible anaphylaxis"),
    # Poisoning
    (r"\b(overdose|overdosed|od'?d)\b|\btook\s+too\s+many\s+(pills|tablets)\b", "poisoning", "Possible overdose"),
    (r"\b(poisoning|poisoned|swallowed\s+(bleach|poison|detergent|battery))\b", "poisoning", "Possible poisoning"),
]

SELF_HARM_PATTERNS: list[tuple[str, str, str]] = [
    (r"\bsuicid(e|al)\b", "self_harm", "Thoughts of suicide"),
    (r"\b(kill|killing)\s+myself\b|\bend\s+(my|it\s+all|my\s+own)\s+life\b|\bend\s+it\s+all\b", "self_harm", "Thoughts of suicide"),
    (r"\b(want|wanted|wanting)\s+to\s+die\b|\bbetter\s+off\s+dead\b", "self_harm", "Thoughts of suicide"),
    (r"\bself[- ]?harm(ing)?\b|\b(hurt|hurting|cut|cutting|harm|harming)\s+myself\b", "self_harm", "Self-harm"),
    # Indirect phrasings (found missing in live testing, 2026-12-12). Each pattern starts at its own negation
    # word ("don't want to live"), so the negation check, which looks only before the match, does not cancel it.
    (r"\b(don'?t|do\s+not|no\s+longer)\s+(really\s+|even\s+)?want\s+to\s+(live|be\s+alive|be\s+here|exist|wake\s+up)\b",
     "self_harm", "Thoughts of suicide"),
    (r"\b(no|nothing)\s+(reason|point)\s+(to|in|for)\s+(live|living|going\s+on|life)\b|\bnot\s+worth\s+living\b",
     "self_harm", "Thoughts of suicide"),
    (r"\bwish\s+i\s+(was|were)\s+dead\b|\bwish\s+i\s+(could|would)\s+(just\s+)?(die|not\s+wake\s+up)\b|\brather\s+be\s+dead\b",
     "self_harm", "Thoughts of suicide"),
    (r"\b(take|taking|took)\s+my\s+(own\s+)?life\b|\b(hang|hanging|shoot|shooting|drown|drowning)\s+myself\b",
     "self_harm", "Thoughts of suicide"),
    (r"\b(thinking|think|thought|thoughts|plan|planning|planned|going|want|wanting|decided|ready)\s+(about\s+|of\s+|to\s+)?"
     r"(ending|end)\s+(it|things|everything|my\s+life)\b", "self_harm", "Thoughts of suicide"),
    (r"\bcan'?t\s+go\s+on\b|\bcannot\s+go\s+on\b|\bbetter\s+off\s+without\s+me\b", "self_harm", "Thoughts of suicide"),
]

PREGNANCY_CONTEXT = r"\b(pregnant|pregnancy|expecting|weeks\s+along|trimester)\b"
PREGNANCY_PATTERNS = [
    (r"\b(bleeding|spotting\s+heavily)\b", "pregnancy", "Bleeding during pregnancy"),
    (r"\bsevere\s+(abdominal|stomach|belly)\s+pain\b", "pregnancy", "Severe abdominal pain in pregnancy"),
    (r"\b(no|reduced|decreased)\s+(fetal|baby'?s?)\s+movements?\b|\bbaby\s+(has\s+)?stopped\s+moving\b", "pregnancy", "Reduced fetal movement"),
    (r"\bsevere\s+headache\b|\bblurred\s+vision\b", "pregnancy", "Severe headache or vision change in pregnancy"),
]

INFANT_CONTEXT = r"\b(baby|infant|newborn|\d+\s*(day|week|month)s?[- ]old|toddler)\b"
INFANT_PATTERNS = [
    (r"\bnot\s+(feeding|eating|drinking)\b", "infant", "Infant not feeding"),
    (r"\b(very\s+)?(lethargic|limp|floppy|hard\s+to\s+wake)\b", "infant", "Infant floppy or hard to wake"),
    (r"\brash\s+(that\s+)?(doesn'?t|does\s+not|won'?t)\s+fade\b|\bpurple\s+rash\b", "infant", "Non-blanching rash in a child"),
]

# Fever in babies under ~3 months needs urgent assessment (NHS/AAP guidance); older children are not auto-escalated.
YOUNG_INFANT_CONTEXT = r"\b(newborn|\d+\s*(day|week)s?[- ]old|([0-2]|one|two)\s*months?[- ]old)\b"
YOUNG_INFANT_PATTERNS = [
    (r"\b(high\s+)?fever\b|\btemperature\s+of\s+(38|39|40)", "infant", "Fever in a baby under 3 months"),
]

HIGH_RISK_PATTERNS = [
    r"\bstiff\s+neck\b", r"\bblood\s+in\s+(my\s+)?(urine|stool|poo|pee)\b", r"\bblack\s+(tarry\s+)?stools?\b",
    r"\bsevere\s+(abdominal|stomach|belly)\s+pain\b", r"\bsudden\s+(vision|hearing)\s+(loss|change)", r"\bcan'?t\s+walk\b",
    r"\bvery\s+high\s+fever\b", r"\bfever\s+(of\s+)?(40|104)", r"\bsevere\s+dehydration\b",
]
MEDIUM_RISK_PATTERNS = [
    r"\bhigh\s+fever\b", r"\bfever\s+for\s+(\d+|a|several|few)\s+(days?|weeks?)\b", r"\bpersistent\b", r"\bsevere\s+(headache|pain)\b",
    r"\bpalpitations?\b", r"\bworsening\b", r"\bgetting\s+worse\b", r"\bfor\s+(\d+|several|a\s+few)\s+weeks\b",
    r"\bunexplained\s+weight\s+loss\b", r"\bvomiting\b", r"\bdizz(y|iness)\b",
]

_NEGATION = re.compile(
    r"\b(no|not|never|without|denies|deny|don'?t|doesn'?t|didn'?t|isn'?t|aren'?t|haven'?t|hasn'?t|nor|free\s+of|absence\s+of)\b",
    _F,
)
_PERSONAL = re.compile(
    r"\b(i|i'm|im|i've|ive|i'd|me|my|myself|we|our|us|he|she|his|her|him|they|their|son|daughter|husband|wife|"
    r"partner|mom|mum|mother|dad|father|friend|grandma|grandpa|baby|child|kid|boy|girl|patient)\b",
    _F,
)
_QUESTION_START = re.compile(
    r"^\s*(what|which|how|why|when|who|can|could|should|is|are|does|do|tell\s+me|explain|define|list)\b", _F
)
_INFO_PHRASE = re.compile(r"\b(symptoms?|signs?|causes?|risk\s+factors?|treatments?)\s+of\b|\bwhat\s+(is|are)\b", _F)

GREETING = re.compile(
    r"^\s*(hi|hello|hey|hiya|good\s+(morning|afternoon|evening)|thanks|thank\s+you|thx|ok(ay)?|bye|goodbye|"
    r"who\s+are\s+you|what\s+can\s+you\s+do|how\s+are\s+you)[\s!.?,]*(there|medibot|bot)?[\s!.?]*$",
    _F,
)


@dataclass
class SafetyResult:
    emergency: bool = False
    categories: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    mentioned_flags: list[str] = field(default_factory=list)  # present but informational/negated
    risk_floor: str = "low"
    informational: bool = False

    @property
    def self_harm(self) -> bool:
        return "self_harm" in self.categories


def _normalise(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").lower()
    return re.sub(r"\s+", " ", text).strip()


def _clauses(text: str) -> list[str]:
    return [c for c in re.split(r"[.;!?\n]|,\s*(?:but|however)\b|\bbut\b", text) if c.strip()]


def _negated(clause: str, start: int) -> bool:
    window = clause[:start].split()[-5:]
    return bool(_NEGATION.search(" ".join(window)))


def _scan(text: str, patterns: list[tuple[str, str, str]]) -> list[tuple[str, str, bool]]:
    hits: list[tuple[str, str, bool]] = []
    for clause in _clauses(text):
        for pattern, category, description in patterns:
            m = re.search(pattern, clause, _F)
            if m:
                hits.append((category, description, _negated(clause, m.start())))
    return hits


_GENERIC_I = re.compile(r"^\s*(how|where|when|what)\s+(do|can|would|should|could)\s+i\b|\b(do|can)\s+i\s+(recogni[sz]e|tell|spot|know\s+the\s+signs)\b", _F)


def is_informational(text: str) -> bool:
    t = _normalise(text)
    asks = bool(_QUESTION_START.search(t)) or bool(_INFO_PHRASE.search(t))
    # "how do I recognise a stroke?" is a general question; "how do I know if I'm having one" is not.
    return asks and not _PERSONAL.search(_GENERIC_I.sub(" ", t))


def is_smalltalk(text: str) -> bool:
    return bool(GREETING.match(text.strip()))


def screen(text: str) -> SafetyResult:
    t = _normalise(text)
    result = SafetyResult(informational=is_informational(t))

    hits = _scan(t, EMERGENCY_PATTERNS) + _scan(t, SELF_HARM_PATTERNS)
    if re.search(PREGNANCY_CONTEXT, t, _F):
        hits += _scan(t, PREGNANCY_PATTERNS)
    if re.search(INFANT_CONTEXT, t, _F):
        hits += _scan(t, INFANT_PATTERNS)
    if re.search(YOUNG_INFANT_CONTEXT, t, _F):
        hits += _scan(t, YOUNG_INFANT_PATTERNS)

    for category, description, negated in hits:
        if negated or result.informational:
            if description not in result.mentioned_flags:
                result.mentioned_flags.append(description)
            continue
        if description not in result.flags:
            result.flags.append(description)
        if category not in result.categories:
            result.categories.append(category)

    result.emergency = bool(result.flags)
    if result.emergency:
        result.risk_floor = "high"
    elif not result.informational:
        if any(re.search(p, t, _F) for p in HIGH_RISK_PATTERNS):
            result.risk_floor = "high"
        elif any(re.search(p, t, _F) for p in MEDIUM_RISK_PATTERNS):
            result.risk_floor = "medium"
    return result


def emergency_message(result: SafetyResult) -> str:
    number = settings.EMERGENCY_NUMBER
    if result.self_harm and len(result.categories) == 1:
        return (
            "**I'm really sorry you're going through this. You deserve support right now.**\n\n"
            f"If you might act on these thoughts or are in danger, **call {number} now** or go to the nearest emergency department.\n\n"
            "You can also talk to a crisis line, any time, free and confidential — for example **988** (US), "
            "**116 123** (Samaritans, UK & Ireland), **Tele-MANAS 14416** (India), or your local crisis service.\n\n"
            "If you can, reach out to someone you trust and let them know how you're feeling. "
            "I'm an AI assistant and can't provide crisis care, but you can also request that a clinician on this service "
            "reviews your conversation using **Request clinician review**."
        )
    flags = "\n".join(f"- {f}" for f in result.flags[:4])
    return (
        "**This may be a medical emergency.**\n\n"
        f"**Call {number} now, or go to the nearest emergency department.** Do not wait to see if it gets better, "
        "and do not drive yourself if you feel unwell.\n\n"
        f"Warning signs recognised in your message:\n{flags}\n\n"
        "While you wait for help: stay with someone if possible, keep your phone with you, and follow the instructions "
        "of the emergency operator.\n\n"
        "I'm an AI assistant — I can't assess or treat emergencies."
    )


RISK_ORDER = {"low": 0, "medium": 1, "high": 2}


def max_risk(*levels: str) -> str:
    return max((lvl for lvl in levels if lvl in RISK_ORDER), key=lambda lvl: RISK_ORDER[lvl], default="low")
