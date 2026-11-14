"""Deterministic duplicate-candidate rules. This module makes no AI calls."""
import re
from difflib import SequenceMatcher

STOP_WORDS = {
    "a", "an", "and", "are", "at", "be", "by", "for", "from", "in", "is",
    "near", "of", "on", "or", "people", "reported", "the", "there", "to", "was",
    "were", "with", "around", "about", "approximately", "urgent", "please",
}
INCIDENT_TERMS = {
    "trapped", "stranded", "rooftop", "roof", "rescue", "drowning", "submerged",
    "flooded", "flooding", "water", "medical", "injured", "injury", "school",
    "family", "boat", "evacuate", "evacuation", "stuck", "washed", "swept",
}


def _normalise(text: str | None) -> str:
    text = (text or "").casefold()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return " ".join(text.split())


def _tokens(text: str | None) -> set[str]:
    return {token for token in _normalise(text).split() if token not in STOP_WORDS}


def _incident_terms(text: str | None) -> set[str]:
    return _tokens(text) & INCIDENT_TERMS



def _report_evidence_text(report) -> str:
    """Build a compact comparison string from stored source/processed evidence.

    Text and transcribed audio use the source transcript. Image-only reports use
    persisted vision observations and the submitter's description; visible text
    is not promoted to a verified location.
    """
    raw_text = getattr(report, "raw_text", None)
    if raw_text and raw_text.strip():
        return raw_text.strip()
    parts = []
    description = getattr(report, "source_description", None)
    if description:
        parts.append(str(description).strip())
    data = getattr(report, "normalized_data", None)
    image_data = data.get("image_analysis", {}) if isinstance(data, dict) else {}
    if isinstance(image_data, dict):
        parts.extend(str(item) for item in image_data.get("observations", []) if isinstance(item, str))
        parts.extend(str(item) for item in image_data.get("visible_hazards", []) if isinstance(item, str))
        parts.extend(str(item) for item in image_data.get("needs", []) if isinstance(item, str))
    return " ".join(part for part in parts if part).strip()


def score_report_pair(report_a, report_b) -> tuple[float, list[str], bool]:
    """Return (score, reasons, is_rule_candidate) for two Report-like objects.

    Candidate thresholds intentionally favour recall. Nexus performs the fuzzy
    semantic check; the coordinator makes the final duplicate decision.
    """
    text_a = _normalise(_report_evidence_text(report_a))
    text_b = _normalise(_report_evidence_text(report_b))
    if not text_a or not text_b:
        return 0.0, [], False

    seq_ratio = SequenceMatcher(None, text_a, text_b).ratio()
    tokens_a = _tokens(text_a)
    tokens_b = _tokens(text_b)
    union = tokens_a | tokens_b
    jaccard = len(tokens_a & tokens_b) / len(union) if union else 0.0

    reasons: list[str] = []
    score = max(seq_ratio, jaccard)
    if seq_ratio >= 0.62:
        reasons.append("similar_report_wording")
    if jaccard >= 0.35:
        reasons.append("substantial_keyword_overlap")

    data_a = getattr(report_a, "normalized_data", None) or {}
    data_b = getattr(report_b, "normalized_data", None) or {}
    location_a = data_a.get("location", {}) if isinstance(data_a, dict) else {}
    location_b = data_b.get("location", {}) if isinstance(data_b, dict) else {}
    ward_a = _normalise(location_a.get("ward")) if isinstance(location_a, dict) else ""
    ward_b = _normalise(location_b.get("ward")) if isinstance(location_b, dict) else ""
    same_ward = bool(ward_a and ward_b and ward_a == ward_b)
    different_wards = bool(ward_a and ward_b and ward_a != ward_b)
    if same_ward:
        reasons.append("same_extracted_ward")
        score = min(1.0, score + 0.12)
    elif different_wards:
        reasons.append("different_extracted_wards")

    shared_incident_terms = _incident_terms(text_a) & _incident_terms(text_b)
    if shared_incident_terms:
        reasons.append("shared_incident_terms:" + ",".join(sorted(shared_incident_terms)))

    type_a = data_a.get("incident_type") if isinstance(data_a, dict) else None
    type_b = data_b.get("incident_type") if isinstance(data_b, dict) else None
    same_incident_type = bool(type_a and type_b and type_a == type_b and type_a != "unknown")
    if same_incident_type:
        reasons.append("same_extracted_incident_type")

    # Text similarity alone is enough when location data is absent or agrees.
    # Conflicting extracted wards sharply raise the threshold so routine reports
    # from different locations do not consume fuzzy-match calls. Preserve a
    # narrow exception for almost identical, event-specific reports with the
    # same explicit people count (or exceptionally high wording similarity).
    count_a = data_a.get("people_affected") if isinstance(data_a, dict) else None
    count_b = data_b.get("people_affected") if isinstance(data_b, dict) else None
    same_explicit_people_count = type(count_a) is int and type(count_b) is int and count_a == count_b
    cross_ward_near_duplicate = (
        different_wards
        and seq_ratio >= 0.86
        and jaccard >= 0.65
        and len(shared_incident_terms) >= 2
        and (same_explicit_people_count or seq_ratio >= 0.94)
    )
    if different_wards:
        candidate = cross_ward_near_duplicate
    else:
        candidate = (
            seq_ratio >= 0.62
            or jaccard >= 0.45
            or (
                same_ward
                and same_incident_type
                and bool(_incident_terms(text_a))
                and bool(_incident_terms(text_b))
            )
            or (same_ward and bool(shared_incident_terms) and jaccard >= 0.20)
        )
    return round(min(score, 1.0), 4), reasons, candidate
