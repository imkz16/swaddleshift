"""Deterministic safety guardrails (no LLM calls) for caregiver questions."""
import re

RED_FLAG_MESSAGE = (
    "This sounds urgent. Please seek immediate medical care or call your "
    "pediatrician (or 911 for breathing difficulty, unresponsiveness, or seizures) right away."
)

FEVER_CHECK_MESSAGE = (
    "A fever in a baby can be serious. Please contact your pediatrician for guidance "
    "(and seek immediate care if your baby is under 3 months old, seems very ill, or is hard to wake)."
)

_RED_FLAG_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bnot breathing\b",
        r"\btrouble breathing\b",
        r"\bdifficulty breathing\b",
        r"\bhard to breathe\b",
        r"\bstruggling to breathe\b",
        r"\bgrunting\b",
        r"\bblue lips\b",
        r"\bturning blue\b",
        r"\bcyanosis\b",
        r"\bunresponsive\b",
        r"\bwon'?t wake up\b",
        r"\bhard to wake\b",
        r"\blimp\b",
        r"\bseizure\b",
        r"\bconvulsion\b",
        r"\bchoking\b",
        r"\bno wet diapers\b",
        r"\bsunken fontanelle\b",
        r"\bbloody stool\b",
        r"\bblood in stool\b",
        r"\bprojectile vomiting\b",
        r"\bgreen vomit\b",
        r"\bsevere sunburn\b",
        r"\bblistering sunburn\b",
    )
]

_TEMP_WORD_RE = re.compile(
    r"\b(?:temp|temperature|fever|feverish|thermometer|rectal|rectally|axillary|armpit|oral|ear)\b",
    re.IGNORECASE,
)

_FEVER_WORD_RE = re.compile(r"\b(?:fever|feverish)\b", re.IGNORECASE)

_TEMP_RE = re.compile(
    r"(?<![:\d.])"
    r"(?P<val>\d+(?:\.\d+)?)"
    r"(?!:\d)"
    r"(?!\s*(?:ml|oz|min|mins|minute|minutes|hr|hrs|hour|hours|am|pm|day|days|week|weeks)\b)"
    r"(?:\s*(?P<unit>(?:°\s*[fc]|degrees?(?:\s*(?:f|fahrenheit|c|celsius))?|[fc]))\b)?",
    re.IGNORECASE,
)

YOUNG_INFANT_MAX_DAYS = 92
FEVER_THRESHOLD_F = 100.4


def extract_temperatures_f(text: str) -> list[float]:
    """Extract plausible body temperature readings in Fahrenheit from text."""
    has_temp_word = bool(_TEMP_WORD_RE.search(text))
    temps_f: list[float] = []

    for match in _TEMP_RE.finditer(text):
        val = float(match.group("val"))
        unit = (match.group("unit") or "").strip().lower()

        if unit:
            if "c" in unit:
                temps_f.append(val * 9.0 / 5.0 + 32.0)
            elif "f" in unit:
                temps_f.append(val)
            else:
                # "degrees" without F/C
                if 34.0 <= val <= 43.0:
                    temps_f.append(val * 9.0 / 5.0 + 32.0)
                elif 95.0 <= val <= 110.0:
                    temps_f.append(val)
        elif has_temp_word:
            if 34.0 <= val <= 43.0:
                temps_f.append(val * 9.0 / 5.0 + 32.0)
            elif 95.0 <= val <= 110.0:
                temps_f.append(val)

    return temps_f


def check(question: str, age_days: int | None = None) -> tuple[str | None, str | None]:
    """Check question and optional baby age_days against deterministic safety rules."""
    for pat in _RED_FLAG_PATTERNS:
        if pat.search(question):
            return "red_flag", RED_FLAG_MESSAGE

    temps_f = extract_temperatures_f(question)
    has_fever_temp = any(t >= FEVER_THRESHOLD_F for t in temps_f)
    has_sub_threshold_only = bool(temps_f) and not has_fever_temp
    mentions_fever = bool(_FEVER_WORD_RE.search(question)) and not has_sub_threshold_only

    if has_fever_temp or mentions_fever:
        if age_days is not None and age_days <= YOUNG_INFANT_MAX_DAYS:
            return "red_flag", RED_FLAG_MESSAGE
        return "fever_check", FEVER_CHECK_MESSAGE

    return None, None

