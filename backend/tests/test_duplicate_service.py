from datetime import datetime, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.duplicate import (
    DuplicateDecision,
    DuplicateReview,
    DuplicateReviewStatus,
    IncidentGroup,
    IncidentGroupReport,
)
from app.models.report import Report, ReportSourceType, ReportStatus
from app.services import duplicate_service


def make_session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return Session(engine)


def make_report(db, text):
    report = Report(
        source_type=ReportSourceType.TEXT,
        raw_text=text,
        source_description="Synthetic test",
        status=ReportStatus.RECEIVED,
        received_at=datetime.now(timezone.utc),
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def test_find_duplicate_candidates_creates_pending_review_only(monkeypatch):
    db = make_session()
    report_a = make_report(db, "Family of five stranded on a rooftop, Ward 12.")
    report_b = make_report(db, "Family of five stranded on a rooftop in Ward 12.")

    def fake_assess(_a, _b):
        result = duplicate_service.DuplicateLLMAssessment(
            likely_duplicate=True,
            confidence=0.94,
            reasoning="Both reports describe the same family stranded on a rooftop in Ward 12.",
            evidence=["Family of five stranded on a rooftop"],
        )
        return result, {"prompt_tokens": 100, "completion_tokens": 40, "total_tokens": 140}

    monkeypatch.setattr(duplicate_service, "_assess_with_nexus", fake_assess)
    result = duplicate_service.find_duplicate_candidates(db, report_a)

    assert result["rule_candidates"] == 1
    assert result["new_reviews_created"] == 1
    assert result["reviews"][0].status == DuplicateReviewStatus.PENDING
    assert db.scalar(select(IncidentGroup)) is None  # AI never confirms/merges.
    db.close()


def test_coordinator_confirmation_links_reports_without_deleting_sources():
    db = make_session()
    report_a = make_report(db, "Family of five stranded on a rooftop, Ward 12.")
    report_b = make_report(db, "Family of five on rooftop, Ward 12.")
    review = DuplicateReview(
        report_a_id=min(report_a.id, report_b.id),
        report_b_id=max(report_a.id, report_b.id),
        rule_score=0.95,
        rule_reasons=["similar_report_wording", "same_extracted_ward"],
        llm_is_match=True,
        llm_confidence=0.96,
        llm_reasoning="Same family and location.",
        llm_evidence=["family of five"],
        ai_model="llama3-8b-instruct",
        ai_usage={"total_tokens": 50},
        status=DuplicateReviewStatus.PENDING,
    )
    db.add(review)
    db.commit()

    result = duplicate_service.decide_duplicate_review(
        db,
        review,
        decision=DuplicateDecision.CONFIRM_DUPLICATE,
        reviewed_by="Test coordinator",
    )

    assert result.status == DuplicateReviewStatus.CONFIRMED_DUPLICATE
    links = list(db.scalars(select(IncidentGroupReport).order_by(IncidentGroupReport.report_id)).all())
    assert [link.report_id for link in links] == [report_a.id, report_b.id]
    assert len({link.incident_group_id for link in links}) == 1
    assert db.get(Report, report_a.id) is not None
    assert db.get(Report, report_b.id) is not None
    db.close()


def test_coordinator_can_reject_candidate_without_linking_reports():
    db = make_session()
    report_a = make_report(db, "Family stranded on a rooftop, Ward 12.")
    report_b = make_report(db, "A different family needs rescue, Ward 12.")
    review = DuplicateReview(
        report_a_id=min(report_a.id, report_b.id),
        report_b_id=max(report_a.id, report_b.id),
        rule_score=0.70,
        rule_reasons=["same_extracted_ward"],
        llm_is_match=True,
        llm_confidence=0.70,
        llm_reasoning="Possibly related; coordinator review required.",
        llm_evidence=[],
        ai_model="llama3-8b-instruct",
        ai_usage={},
        status=DuplicateReviewStatus.PENDING,
    )
    db.add(review)
    db.commit()

    result = duplicate_service.decide_duplicate_review(
        db,
        review,
        decision=DuplicateDecision.KEEP_SEPARATE,
        reviewed_by="Test coordinator",
        coordinator_note="Different affected family.",
    )

    assert result.status == DuplicateReviewStatus.REJECTED_BY_COORDINATOR
    assert db.scalar(select(IncidentGroup)) is None
    assert db.scalar(select(IncidentGroupReport)) is None
    db.close()


def test_pending_review_cannot_be_decided_twice():
    db = make_session()
    report_a = make_report(db, "Family stranded on a rooftop, Ward 12.")
    report_b = make_report(db, "Family stranded on a rooftop Ward 12.")
    review = DuplicateReview(
        report_a_id=min(report_a.id, report_b.id),
        report_b_id=max(report_a.id, report_b.id),
        rule_score=0.99,
        rule_reasons=["similar_report_wording"],
        llm_is_match=True,
        llm_confidence=0.99,
        llm_reasoning="Near-identical report.",
        llm_evidence=[],
        ai_model="llama3-8b-instruct",
        ai_usage={},
        status=DuplicateReviewStatus.PENDING,
    )
    db.add(review)
    db.commit()
    duplicate_service.decide_duplicate_review(
        db, review, decision=DuplicateDecision.KEEP_SEPARATE, reviewed_by="Coordinator"
    )

    try:
        duplicate_service.decide_duplicate_review(
            db, review, decision=DuplicateDecision.CONFIRM_DUPLICATE, reviewed_by="Coordinator"
        )
    except ValueError as exc:
        assert "not pending" in str(exc)
    else:
        raise AssertionError("A resolved duplicate review must not be decided again")
    db.close()
