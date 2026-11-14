"""Replay the RESCUEGRID 40-report/3-hour scenario without live AI calls."""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.base import Base  # noqa: E402
from app.models.duplicate import (  # noqa: E402
    DuplicateDecision,
    DuplicateReview,
    DuplicateReviewStatus,
    IncidentGroupReport,
)
from app.models.report import Report, ReportSourceType, ReportStatus  # noqa: E402
from app.services import duplicate_service  # noqa: E402
from app.services.duplicate_service import DuplicateLLMAssessment  # noqa: E402


def build_report(index: int, received_at: datetime) -> Report:
    if index == 0:
        text = "Family of five stranded on a rooftop in Ward 12. Immediate rescue needed."
        key = "roof_family_ward_12"
        normalized = {
            "incident_type": "rescue", "needs": ["rescue"], "people_affected": 5,
            "life_threat_mentioned": True,
            "priority_assessment": {"priority": "P0", "life_threat_protected": True},
            "location": {"ward": "Ward 12", "verified": False},
            "evaluation_event_key": key,
        }
    elif index == 1:
        text = "Ward 12 caller: five family members are stranded on their roof; rescue required."
        key = "roof_family_ward_12"
        normalized = {
            "incident_type": "rescue", "needs": ["rescue"], "people_affected": 5,
            "life_threat_mentioned": True,
            "priority_assessment": {"priority": "P0", "life_threat_protected": True},
            "location": {"ward": "Ward 12", "verified": False},
            "evaluation_event_key": key,
        }
    elif index == 2:
        text = "A family of five is stuck on a roof in Ward 12 and needs rescue."
        key = "roof_family_ward_12"
        normalized = {
            "incident_type": "rescue", "needs": ["rescue"], "people_affected": 5,
            "life_threat_mentioned": True,
            "priority_assessment": {"priority": "P0", "life_threat_protected": True},
            "location": {"ward": "Ward 12", "verified": False},
            "evaluation_event_key": key,
        }
    else:
        ward = index + 1
        scenario = (index - 3) % 4
        if scenario == 0:
            text = f"Ward {ward}: floodwater blocks access beside the east bridge; no rescue reported."
            incident_type, needs, priority = "flooding", [], "P2"
        elif scenario == 1:
            text = f"Ward {ward}: around {12 + index} residents at Shelter {ward} need drinking water."
            incident_type, needs, priority = "water", ["water"], "P1"
        elif scenario == 2:
            text = f"Ward {ward}: clinic reports {1 + index % 3} patients needing medical support."
            incident_type, needs, priority = "medical", ["medical"], "P1"
        else:
            text = f"Ward {ward}: community kitchen requests food supplies for {10 + index} residents."
            incident_type, needs, priority = "food", ["food"], "P1"
        normalized = {
            "incident_type": incident_type,
            "needs": needs,
            "people_affected": 12 + index if scenario == 1 else None,
            "people_affected_is_estimate": scenario == 1,
            "life_threat_mentioned": False,
            "priority_assessment": {"priority": priority, "life_threat_protected": False},
            "location": {"ward": f"Ward {ward}", "verified": False},
            "evaluation_event_key": f"unique_case_{index:02d}",
        }
    return Report(
        source_type=ReportSourceType.TEXT,
        raw_text=text,
        source_description="Synthetic 40-report replay",
        status=ReportStatus.NEEDS_REVIEW,
        normalized_data=normalized,
        received_at=received_at,
    )


def fake_assessment(report_a: Report, report_b: Report):
    key_a = (report_a.normalized_data or {}).get("evaluation_event_key")
    key_b = (report_b.normalized_data or {}).get("evaluation_event_key")
    same = key_a == key_b == "roof_family_ward_12"
    evidence = ["Ward 12"] if same else []
    return DuplicateLLMAssessment(
        likely_duplicate=same,
        confidence=0.99 if same else 0.1,
        reasoning="Synthetic oracle fixture for the known shared event." if same else "Synthetic fixture marks these events as separate.",
        evidence=evidence,
    ), {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}


def main() -> int:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = Session(engine)
    original_assess = duplicate_service._assess_with_nexus
    duplicate_service._assess_with_nexus = fake_assessment
    started = time.perf_counter()
    calls = []
    window = timedelta(hours=3)
    span = timedelta(hours=2, minutes=59)
    first_received = datetime.now(timezone.utc) - span
    try:
        for index in range(40):
            received_at = first_received + span * (index / 39)
            report = build_report(index, received_at)
            db.add(report)
            db.commit()
            db.refresh(report)
            outcome = duplicate_service.find_duplicate_candidates(db, report, lookback_hours=3)
            calls.append({
                "report_id": report.id,
                "rule_candidates": outcome["rule_candidates"],
                "new_reviews": outcome["new_reviews_created"],
            })

        pending = list(db.scalars(
            select(DuplicateReview).where(DuplicateReview.status == DuplicateReviewStatus.PENDING)
        ).all())
        for review in pending:
            duplicate_service.decide_duplicate_review(
                db,
                review,
                decision=DuplicateDecision.CONFIRM_DUPLICATE,
                reviewed_by="synthetic-coordinator",
                coordinator_note="Confirmed in offline scenario replay.",
            )

        groups = list(db.scalars(select(IncidentGroupReport)).all())
        group_sizes: dict[int, int] = {}
        for link in groups:
            group_sizes[link.incident_group_id] = group_sizes.get(link.incident_group_id, 0) + 1
        all_reports = list(db.scalars(select(Report).order_by(Report.received_at)).all())
        latest = max(report.received_at for report in all_reports)
        earliest = min(report.received_at for report in all_reports)
        elapsed = round(time.perf_counter() - started, 4)
        confirmed_reviews = list(db.scalars(
            select(DuplicateReview).where(DuplicateReview.status == DuplicateReviewStatus.CONFIRMED_DUPLICATE)
        ).all())
        life_threat_reports = [
            report for report in all_reports
            if (report.normalized_data or {}).get("life_threat_mentioned")
        ]
        rooftop_group_size = max(group_sizes.values(), default=0)
        duration_seconds = (latest - earliest).total_seconds()
        checks = {
            "exactly_40_reports_ingested": len(all_reports) == 40,
            "all_reports_within_3_hour_window": duration_seconds <= window.total_seconds(),
            "three_rooftop_source_reports_preserved": len(life_threat_reports) == 3,
            "shared_rooftop_reports_coordinator_confirmed": rooftop_group_size == 3,
            "pairwise_duplicate_reviews_confirmed": len(confirmed_reviews) == 3,
            "all_reports_retain_p0_life_threat": all(
                (report.normalized_data or {}).get("priority_assessment", {}).get("priority") == "P0"
                for report in life_threat_reports
            ),
        }
        result: dict[str, Any] = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "scenario": "40 synthetic reports received across a three-hour window",
            "nexus_called": False,
            "duplicate_assessment": "deterministic fixture oracle; not Nexus model quality",
            "coordinator_decisions": "synthetic confirmations through the actual duplicate decision service",
            "report_count": len(all_reports),
            "simulated_window_seconds": round(duration_seconds, 2),
            "local_replay_runtime_seconds": elapsed,
            "candidate_comparisons": sum(item["rule_candidates"] for item in calls),
            "new_duplicate_reviews": sum(item["new_reviews"] for item in calls),
            "confirmed_duplicate_pair_count": len(confirmed_reviews),
            "canonical_incident_group_sizes": sorted(group_sizes.values()),
            "checks": checks,
            "passed": all(checks.values()),
            "limitations": [
                "All inputs and normalized fields are synthetic and pre-populated; Nexus extraction is not part of this replay.",
                "Duplicate LLM assessments use a known-label test oracle; precision/recall for Nexus are not measured.",
                "The run is sequential on in-memory SQLite; it is not a throughput benchmark or MySQL concurrency test.",
            ],
        }
        output = ROOT / "eval" / "results" / "workload_40_reports_latest.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, indent=2))
        return 0 if result["passed"] else 1
    finally:
        duplicate_service._assess_with_nexus = original_assess
        db.close()
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
