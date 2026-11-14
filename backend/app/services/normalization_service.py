"""Orchestrate report normalisation and code-based priority assignment."""
from sqlalchemy.orm import Session

from app.models.report import Report, ReportStatus
from app.core.config import settings
from app.schemas.incident import NormalizedIncident
from app.services.nexus_service import normalize_report_text
from app.services.priority_service import calculate_priority, source_mentions_life_threat
from app.services.people_count_service import extract_explicit_people_count


class NormalizationError(RuntimeError):
    pass


def _apply_source_evidence_guards(extraction, raw_text: str) -> None:
    """Drop unsupported facts and recover only explicit, source-backed counts."""
    source = " ".join(raw_text.split()).casefold()

    # Validate every model-supplied excerpt, even when the model omitted the
    # associated numeric field. A quote is useful only if it occurs in source.
    evidence_items = [
        " ".join(item.split())
        for item in extraction.people_affected_evidence
        if item and " ".join(item.split()).casefold() in source
    ]
    extraction.people_affected_evidence = evidence_items

    # Deterministic fallback: recognise explicit phrases such as "family of
    # five" or "20 people" in the original report. No contextual guessing.
    source_count = extract_explicit_people_count(raw_text)
    model_count = extraction.people_affected

    if source_count.conflict:
        extraction.people_affected = None
        extraction.people_affected_is_estimate = False
        extraction.people_affected_evidence = source_count.evidence
        if "people_affected" not in extraction.missing_fields:
            extraction.missing_fields.append("people_affected")
        extraction.uncertainties.append(
            "The source contains conflicting explicit people counts; the affected-person total was left unknown."
        )
    elif source_count.count is not None:
        extraction.people_affected = source_count.count
        extraction.people_affected_is_estimate = source_count.is_estimate
        extraction.people_affected_evidence = source_count.evidence
        if model_count is not None and model_count != source_count.count:
            extraction.uncertainties.append(
                f"The model returned {model_count}, but an explicit source phrase supports "
                f"{source_count.count}; the code used the source-backed count."
            )
        if "people_affected" in extraction.missing_fields:
            extraction.missing_fields.remove("people_affected")
    elif model_count is not None:
        if not evidence_items:
            extraction.people_affected = None
            extraction.people_affected_is_estimate = False
            if "people_affected" not in extraction.missing_fields:
                extraction.missing_fields.append("people_affected")
            extraction.uncertainties.append(
                "A people count was not supported by a verifiable excerpt from the original report; count left unknown."
            )
        else:
            # Retain an LLM-extracted count only when its exact evidence quote
            # exists in the source. The parser did not recognise a count form.
            extraction.people_affected_is_estimate = False
    else:
        extraction.people_affected = None
        extraction.people_affected_is_estimate = False
        if "people_affected" not in extraction.missing_fields:
            extraction.missing_fields.append("people_affected")

    location_evidence = [
        " ".join(item.split()).casefold()
        for item in extraction.location.evidence
        if item and " ".join(item.split()).casefold() in source
    ]
    extraction.location.evidence = location_evidence

    if extraction.location.description or extraction.location.ward:
        if not location_evidence:
            extraction.location.description = None
            extraction.location.ward = None
            if "location" not in extraction.missing_fields:
                extraction.missing_fields.append("location")
            extraction.uncertainties.append(
                "Location extraction lacked a verifiable excerpt from the original report; location left unknown."
            )

    # Never mark a location as verified merely because a model extracted it.
    extraction.location.verified = False

    # Coordinates must appear literally in the source text; otherwise discard them.
    if extraction.location.latitude is not None and extraction.location.longitude is not None:
        lat = str(extraction.location.latitude).casefold()
        lon = str(extraction.location.longitude).casefold()
        if lat not in source or lon not in source:
            extraction.location.latitude = None
            extraction.location.longitude = None
            extraction.uncertainties.append(
                "Coordinates were not explicitly present in the original report and were discarded."
            )
    elif extraction.location.latitude is not None or extraction.location.longitude is not None:
        extraction.location.latitude = None
        extraction.location.longitude = None
        extraction.uncertainties.append(
            "Incomplete coordinates were discarded because both latitude and longitude are required."
        )


def normalize_report(db: Session, report: Report) -> Report:
    if not report.raw_text:
        raise NormalizationError(
            "This report has no extracted text. Image and audio processing will be enabled in a later milestone."
        )

    report.status = ReportStatus.PROCESSING
    db.commit()
    db.refresh(report)

    try:
        extraction, usage = normalize_report_text(
            raw_text=report.raw_text,
            report_id=report.id,
            source_type=report.source_type.value,
            source_description=report.source_description,
        )

        _apply_source_evidence_guards(extraction, report.raw_text)

        # Safety override: original source text can add a life-threat flag, never
        # allow the model to erase this deterministic evidence.
        if source_mentions_life_threat(report.raw_text):
            extraction.life_threat_mentioned = True
            if "life_threat_indicator_found_in_original_text" not in extraction.urgency_indicators:
                extraction.urgency_indicators.append("life_threat_indicator_found_in_original_text")

        priority = calculate_priority(extraction, report.raw_text)
        normalized = NormalizedIncident(
            **extraction.model_dump(),
            source={
                "report_id": report.id,
                "type": report.source_type.value,
                "description": report.source_description,
                "received_at": report.received_at.isoformat(),
            },
            priority_assessment=priority,
        )

        data = normalized.model_dump(mode="json")
        data["_ai_usage"] = usage
        data["_ai_model"] = settings.nexus_text_model
        report.normalized_data = data
        report.status = ReportStatus.NEEDS_REVIEW
        db.commit()
        db.refresh(report)
        return report
    except Exception as exc:
        db.rollback()
        failed_report = db.get(Report, report.id)
        if failed_report is not None:
            failed_report.status = ReportStatus.FAILED
            db.commit()
        if isinstance(exc, NormalizationError):
            raise
        raise NormalizationError(str(exc)) from exc
