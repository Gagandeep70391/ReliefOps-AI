"""Deterministic, explainable priority rules. No LLM is used for scoring."""
import re
from typing import Any

from app.schemas.incident import IncidentExtraction, PriorityAssessment, PriorityLevel

# Conservative lexical safety net. A mention of a threat-to-life situation must
# remain flagged even if the model's extraction says otherwise.
LIFE_THREAT_PATTERNS = (
    r"\btrapped\b",
    r"\bstranded\b",
    r"\brooftop\b",
    r"\bon (?:the )?roof\b",
    r"\bdrowning\b",
    r"\bswept away\b",
    r"\bwashed away\b",
    r"\bsubmerged\b",
    r"\bunder water\b",
    r"\bpeople in (?:the )?water\b",
    r"\bunable to evacuate\b",
    r"\blife[- ]threatening\b",
    r"\bneed(?:s|ing)? (?:an? )?urgent rescue\b",
    r"\bmissing (?:person|people|child|children)\b",
)

# Exclude only direct, explicit denials of the same threat terms. Other danger
# evidence in the sentence/report remains visible to LIFE_THREAT_PATTERNS.
NEGATED_LIFE_THREAT_PATTERNS = (
    r"\b(?:no\s+(?:people|persons?|one|children|families)|nobody|no one)\s+"
    r"(?:(?:are|is|were|was)\s+)?(?:(?:reported|known|confirmed|currently)\s+)*"
    r"(?:to\s+be\s+)?(?:trapped|stranded)\b",
    r"\b(?:people|persons?|they|we|he|she|family|families)\s+"
    r"(?:(?:are|is|were|was)\s+)?not\s+(?:trapped|stranded)\b",
)


def source_mentions_life_threat(raw_text: str | None) -> bool:
    if not raw_text:
        return False
    text = raw_text.casefold()
    for pattern in NEGATED_LIFE_THREAT_PATTERNS:
        text = re.sub(pattern, " ", text)
    return any(re.search(pattern, text) for pattern in LIFE_THREAT_PATTERNS)


def calculate_priority(
    extraction: IncidentExtraction | dict[str, Any],
    raw_text: str | None = None,
) -> PriorityAssessment:
    """Apply fixed precedence: P0 life threat, P1 urgent needs, P2 flooding, P3 other."""
    if isinstance(extraction, dict):
        extraction = IncidentExtraction.model_validate(extraction)

    life_threat = extraction.life_threat_mentioned or source_mentions_life_threat(raw_text)
    needs = {need.value for need in extraction.needs}
    urgency = {item.casefold().replace("-", "_").replace(" ", "_") for item in extraction.urgency_indicators}

    if life_threat:
        return PriorityAssessment(
            priority=PriorityLevel.P0,
            rule_id="P0_LIFE_THREAT",
            rationale=(
                "A threat-to-life indicator is present in the extracted report or original source. "
                "This safety rule overrides all lower priorities."
            ),
            life_threat_protected=True,
        )

    if "medical" in needs or any("medical" in item for item in urgency):
        return PriorityAssessment(
            priority=PriorityLevel.P1,
            rule_id="P1_URGENT_MEDICAL",
            rationale="The report indicates a medical assistance requirement.",
            life_threat_protected=False,
        )

    if needs.intersection({"water", "food"}) or any(
        token in item for item in urgency for token in ("water", "food", "essential_supply")
    ):
        return PriorityAssessment(
            priority=PriorityLevel.P1,
            rule_id="P1_ESSENTIAL_SUPPLIES",
            rationale="The report indicates a water or food requirement.",
            life_threat_protected=False,
        )

    if extraction.incident_type.value == "flooding" or any(
        "flood" in item or "blocked_access" in item for item in urgency
    ):
        return PriorityAssessment(
            priority=PriorityLevel.P2,
            rule_id="P2_SIGNIFICANT_FLOODING",
            rationale="The report indicates flooding or an access obstruction without an identified P0/P1 condition.",
            life_threat_protected=False,
        )

    return PriorityAssessment(
        priority=PriorityLevel.P3,
        rule_id="P3_GENERAL_INFORMATION",
        rationale="No configured P0, P1 or P2 condition was identified.",
        life_threat_protected=False,
    )
