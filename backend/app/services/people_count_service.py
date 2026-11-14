"""Deterministic people-count extraction from explicit source wording.

This is a narrow evidence-backed fallback for cases where an LLM supplies a
valid quote but omits or misreads the numeric field. It does not estimate from
context and does not ask an LLM to calculate counts.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


_SMALL_NUMBERS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}
_TENS = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}
_WORDS = "|".join(_SMALL_NUMBERS)
_TENS_WORDS = "|".join(_TENS)
_NUMBER_TOKEN = (
    rf"(?:\d{{1,6}}|(?:{_WORDS})|"
    rf"(?:{_TENS_WORDS})(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?)"
)

# Prefer explicit total-group phrases over generic "N people" phrases. This
# avoids mistaking a subgroup (e.g. children) for the total when both are cited.
_PATTERNS = (
    (2, re.compile(rf"\b(?:family|group|household)\s+of\s+(?P<count>{_NUMBER_TOKEN})\b", re.I)),
    (2, re.compile(rf"\b(?P<count>{_NUMBER_TOKEN})[- ]member\s+(?:family|group|household)\b", re.I)),
    (1, re.compile(rf"\b(?P<count>{_NUMBER_TOKEN})\s+(?:people|persons?|individuals|occupants|victims)\b", re.I)),
)
_APPROXIMATION_PREFIX = re.compile(
    r"\b(?:about|around|approximately|approx\.?|roughly|estimated|an estimated)\s*$",
    re.I,
)


@dataclass(frozen=True)
class PeopleCountResult:
    count: int | None
    evidence: list[str]
    is_estimate: bool = False
    conflict: bool = False


def _number_to_int(token: str) -> int | None:
    normalized = token.casefold().replace("-", " ").strip()
    if normalized.isdigit():
        value = int(normalized)
        return value if value <= 1_000_000 else None
    if normalized in _SMALL_NUMBERS:
        return _SMALL_NUMBERS[normalized]
    parts = normalized.split()
    if len(parts) == 1 and parts[0] in _TENS:
        return _TENS[parts[0]]
    if len(parts) == 2 and parts[0] in _TENS and parts[1] in _SMALL_NUMBERS:
        unit = _SMALL_NUMBERS[parts[1]]
        if 1 <= unit <= 9:
            return _TENS[parts[0]] + unit
    return None


def extract_explicit_people_count(source_text: str) -> PeopleCountResult:
    """Extract a single explicit total count; leave conflicting counts unknown."""
    candidates: list[tuple[int, int, str, bool]] = []
    for priority, pattern in _PATTERNS:
        for match in pattern.finditer(source_text or ""):
            count = _number_to_int(match.group("count"))
            if count is None:
                continue
            prefix = source_text[max(0, match.start() - 32):match.start()]
            is_estimate = bool(_APPROXIMATION_PREFIX.search(prefix))
            candidates.append((priority, count, match.group(0), is_estimate))

    if not candidates:
        return PeopleCountResult(count=None, evidence=[])

    best_priority = max(item[0] for item in candidates)
    best = [item for item in candidates if item[0] == best_priority]
    distinct_counts = {item[1] for item in best}
    if len(distinct_counts) != 1:
        evidence = list(dict.fromkeys(item[2] for item in best))[:10]
        return PeopleCountResult(count=None, evidence=evidence, conflict=True)

    count = next(iter(distinct_counts))
    evidence = list(dict.fromkeys(item[2] for item in best if item[1] == count))[:10]
    return PeopleCountResult(
        count=count,
        evidence=evidence,
        is_estimate=any(item[3] for item in best if item[1] == count),
    )
