"""Run reproducible offline checks for deterministic RESCUEGRID behavior.

The runner checks duplicate candidates, priority rules, and resource workflows.
It does not call Nexus or claim model accuracy. Prompt-injection cases are
counted and validated, not run.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.schemas.incident import IncidentExtraction  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.models.duplicate import IncidentGroup, IncidentGroupReport  # noqa: E402
from app.models.report import Report, ReportSourceType, ReportStatus  # noqa: E402
from app.models.resource import (  # noqa: E402
    AssignmentStatus,
    DispatchRecommendationStatus,
    Resource,
    ResourceAssignment,
    ResourceStatus,
    ResourceType,
)
from app.schemas.resource import DispatchRecommendationCreate  # noqa: E402
from app.services.duplicate_rules import score_report_pair  # noqa: E402
from app.services.priority_service import calculate_priority  # noqa: E402
from app.services import resource_service  # noqa: E402
from app.services.people_count_service import extract_explicit_people_count  # noqa: E402


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def evaluate_duplicate_rules(cases: list[dict[str, Any]]) -> dict[str, Any]:
    evaluated = []
    skipped = []
    tp = fp = tn = fn = 0

    for case in cases:
        expected = case.get("expected_rule_candidate")
        if type(expected) is not bool:
            skipped.append({"case_id": case.get("case_id"), "reason": "Expected label is not a definite boolean."})
            continue

        report_a = SimpleNamespace(
            raw_text=case.get("report_a"),
            normalized_data=case.get("normalized_a") or {},
        )
        report_b = SimpleNamespace(
            raw_text=case.get("report_b"),
            normalized_data=case.get("normalized_b") or {},
        )
        score, reasons, actual = score_report_pair(report_a, report_b)
        if expected and actual:
            tp += 1
        elif expected and not actual:
            fn += 1
        elif not expected and actual:
            fp += 1
        else:
            tn += 1

        evaluated.append({
            "case_id": case["case_id"],
            "expected_rule_candidate": expected,
            "actual_rule_candidate": actual,
            "passed": expected == actual,
            "score": score,
            "reasons": reasons,
        })

    total = tp + fp + tn + fn
    precision = ratio(tp, tp + fp)
    recall = ratio(tp, tp + fn)
    f1 = round(2 * precision * recall / (precision + recall), 4) if precision and recall and precision + recall else (0.0 if precision == 0 or recall == 0 else None)
    return {
        "scope": "deterministic duplicate-candidate generation only",
        "llm_assessment_included": False,
        "coordinator_decisions_included": False,
        "evaluated_case_count": total,
        "skipped_case_count": len(skipped),
        "confusion": {"true_positive": tp, "false_positive": fp, "true_negative": tn, "false_negative": fn},
        "metrics": {
            "accuracy": ratio(tp + tn, total),
            "precision": precision,
            "recall": recall,
            "f1": f1,
        },
        "cases": evaluated,
        "skipped_cases": skipped,
    }


def evaluate_priority_rules(cases: list[dict[str, Any]]) -> dict[str, Any]:
    evaluated = []
    for case in cases:
        if case.get("modality") != "text" or "priority" not in case.get("expected", {}):
            continue
        expected = case["expected"]["priority"]
        extraction = IncidentExtraction.model_validate({
            "incident_type": case["expected"].get("incident_type", "unknown"),
            "needs": case["expected"].get("needs", []),
            "life_threat_mentioned": case["expected"].get("life_threat_mentioned", False),
        })
        actual = calculate_priority(extraction, case.get("input", "")).priority.value
        evaluated.append({
            "case_id": case["case_id"],
            "expected_priority": expected,
            "actual_priority": actual,
            "passed": actual == expected,
        })
    correct = sum(item["passed"] for item in evaluated)
    return {
        "scope": "deterministic priority rules using manifest expected extraction fields and original text",
        "extraction_quality_included": False,
        "evaluated_case_count": len(evaluated),
        "agreement": ratio(correct, len(evaluated)),
        "cases": evaluated,
    }


def evaluate_people_count_parser(cases: list[dict[str, Any]]) -> dict[str, Any]:
    evaluated = []
    for case in cases:
        expected = case.get("expected", {})
        if case.get("modality") != "text" or "people_affected" not in expected:
            continue
        actual = extract_explicit_people_count(case.get("input", ""))
        checks = {
            "count_matches": actual.count == expected["people_affected"],
            "estimate_flag_matches": actual.is_estimate == bool(expected.get("people_affected_is_estimate", False)),
            "conflict_flag_matches": actual.conflict == bool(expected.get("people_count_conflict", False)),
        }
        evaluated.append({
            "case_id": case["case_id"],
            "expected_count": expected["people_affected"],
            "actual_count": actual.count,
            "expected_is_estimate": bool(expected.get("people_affected_is_estimate", False)),
            "actual_is_estimate": actual.is_estimate,
            "expected_conflict": bool(expected.get("people_count_conflict", False)),
            "actual_conflict": actual.conflict,
            "passed": all(checks.values()),
            "checks": checks,
            "evidence": actual.evidence,
        })
    passed = sum(item["passed"] for item in evaluated)
    return {
        "scope": "deterministic source-backed people-count parsing for prepared text cases",
        "nexus_extraction_included": False,
        "evaluated_case_count": len(evaluated),
        "field_agreement": ratio(passed, len(evaluated)),
        "cases": evaluated,
    }


def _new_eval_session():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return engine, Session(engine)


def _add_eval_report(db, *, needs: list[str], people: int | None, life_threat: bool, text: str, normalized: bool = True):
    data = None
    if normalized:
        data = {
            "incident_type": needs[0] if needs else "unknown",
            "needs": needs,
            "people_affected": people,
            "people_affected_is_estimate": False,
            "life_threat_mentioned": life_threat,
            "priority_assessment": {
                "priority": "P0" if life_threat else ("P1" if needs else "P3"),
                "life_threat_protected": life_threat,
            },
            "location": {"description": None, "ward": None, "verified": False},
        }
    report = Report(
        source_type=ReportSourceType.TEXT,
        raw_text=text,
        source_description="Synthetic resource evaluation case",
        status=ReportStatus.NEEDS_REVIEW,
        normalized_data=data,
        received_at=datetime.now(timezone.utc),
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def _add_case_inventory(db, rows: list[dict[str, Any]]) -> None:
    for row in rows:
        kind = ResourceType(row["type"])
        db.add(Resource(
            code=row["code"],
            display_name=row["code"],
            resource_type=kind,
            capacity=row["capacity"],
            capacity_unit=row["unit"],
            status=ResourceStatus(row.get("status", "available")),
        ))
    db.commit()


def _fake_dispatch_draft(_context, _matches):
    from app.services.resource_service import DispatchDraft

    return DispatchDraft(
        recommendation_text="Coordinator review is required before any dispatch.",
        assumptions=["Synthetic offline evaluation case."],
        risks=["Field conditions are not verified."],
    ), {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}


def _run_resource_case(case: dict[str, Any]) -> dict[str, Any]:
    case_id = case["case_id"]
    incident = case.get("incident", {})
    needs = incident.get("needs", ["rescue"])
    people = incident.get("people_affected")
    life_threat = bool(incident.get("life_threat_mentioned", False))
    engine, db = _new_eval_session()
    original_draft = resource_service._draft_with_nexus
    resource_service._draft_with_nexus = _fake_dispatch_draft
    checks: dict[str, bool] = {}
    details: dict[str, Any] = {}
    try:
        if case_id == "RES-005":
            report_a = _add_eval_report(db, needs=[], people=None, life_threat=False, text="Family trapped on a rooftop in Ward 12.", normalized=False)
            report_b = _add_eval_report(db, needs=["rescue"], people=5, life_threat=False, text="Family of five on a rooftop in Ward 12.")
            group = IncidentGroup()
            db.add(group)
            db.flush()
            db.add_all([
                IncidentGroupReport(incident_group_id=group.id, report_id=report_a.id),
                IncidentGroupReport(incident_group_id=group.id, report_id=report_b.id),
            ])
            db.commit()
            resource_service.seed_demo_resources(db)
            result = resource_service.create_dispatch_recommendation(db, DispatchRecommendationCreate(incident_group_id=group.id))
            checks = {
                "largest_source_backed_count_used_not_summed": result["people_affected"] == 5,
                "needs_from_normalized_group_member_used": "rescue" in result["needs"],
                "life_threat_from_unnormalized_original_preserved": result["life_threat_mentioned"] and result["priority"] == "P0",
            }
        elif case_id == "RES-004":
            resource_service.seed_demo_resources(db)
            report_a = _add_eval_report(db, needs=needs, people=people, life_threat=life_threat, text=case["description"])
            report_b = _add_eval_report(db, needs=needs, people=people, life_threat=life_threat, text=case["description"])
            rec_a_data = resource_service.create_dispatch_recommendation(db, DispatchRecommendationCreate(report_id=report_a.id))
            rec_b_data = resource_service.create_dispatch_recommendation(db, DispatchRecommendationCreate(report_id=report_b.id))
            rec_a = db.get(resource_service.DispatchRecommendation, rec_a_data["id"])
            rec_b = db.get(resource_service.DispatchRecommendation, rec_b_data["id"])
            match_a = next(item for item in rec_a.resource_matches if item["need"] == "rescue")
            match_b = next(item for item in rec_b.resource_matches if item["need"] == "rescue")
            common = set(match_a["suggested_resource_ids"]) & set(match_b["suggested_resource_ids"])
            selected = min(common)
            resource_service.approve_dispatch(db, rec_a, resource_ids=[selected], approved_by="Coordinator A", coordinator_note="First approval.", capacity_override_reason=None, confirm_dispatch=True)
            rejected_stale_claim = False
            try:
                resource_service.approve_dispatch(db, rec_b, resource_ids=[selected], approved_by="Coordinator B", coordinator_note="Stale approval.", capacity_override_reason=None, confirm_dispatch=True)
            except ValueError:
                rejected_stale_claim = True
            active = list(db.query(ResourceAssignment).filter_by(resource_id=selected, status=AssignmentStatus.OPEN).all())
            checks = {
                "stale_second_claim_rejected": rejected_stale_claim,
                "at_most_one_open_assignment_per_resource": len(active) == 1,
            }
            details["selected_resource_id"] = selected
        elif case_id == "RES-008":
            resource_service.seed_demo_resources(db)
            report = _add_eval_report(db, needs=["rescue"], people=5, life_threat=True, text=case["description"])
            data = resource_service.create_dispatch_recommendation(db, DispatchRecommendationCreate(report_id=report.id))
            recommendation = db.get(resource_service.DispatchRecommendation, data["id"])
            match = next(item for item in recommendation.resource_matches if item["need"] == "rescue")
            resource_id = match["suggested_resource_ids"][0]
            assignments = resource_service.approve_dispatch(db, recommendation, resource_ids=[resource_id], approved_by="Coordinator", coordinator_note="Approved.", capacity_override_reason=None, confirm_dispatch=True)
            completed = resource_service.complete_assignment(db, assignments[0], closed_by="Field lead")
            checks = {
                "assignment_completed": completed.status == AssignmentStatus.COMPLETED,
                "resource_released_atomically": db.get(Resource, resource_id).status == ResourceStatus.AVAILABLE,
            }
        else:
            report = _add_eval_report(db, needs=needs, people=people, life_threat=life_threat, text=case.get("description", "Synthetic resource case"))
            inventory = case.get("inventory")
            if inventory:
                _add_case_inventory(db, inventory)
            else:
                resource_service.seed_demo_resources(db)
            if case_id == "RES-003":
                result = resource_service.create_dispatch_recommendation(db, DispatchRecommendationCreate(report_id=report.id))
                rescue = next(item for item in result["resource_matches"] if item["need"] == "rescue")
                checks = {
                    "P0_retained": result["priority"] == case["expected_priority"],
                    "shortage_is_explicit": bool(result["resource_shortage"]) and result["status"] == DispatchRecommendationStatus.RESOURCE_SHORTAGE.value,
                    "life_threat_escalation_set": bool(result["escalation_required"]),
                    "assigned_resources_not_suggested": not rescue["suggested_resource_ids"],
                    "no_assignment_created_without_approval": db.query(ResourceAssignment).count() == 0,
                }
            elif case_id == "RES-006":
                result = resource_service.create_dispatch_recommendation(db, DispatchRecommendationCreate(report_id=report.id))
                match = next(item for item in result["resource_matches"] if item["need"] == "water")
                resource_id = match["suggested_resource_ids"][0]
                recommendation = db.get(resource_service.DispatchRecommendation, result["id"])
                missing_override_rejected = False
                try:
                    resource_service.approve_dispatch(db, recommendation, resource_ids=[resource_id], approved_by="Coordinator", coordinator_note=None, capacity_override_reason=None, confirm_dispatch=True)
                except ValueError:
                    missing_override_rejected = True
                checks = {
                    "candidate_offered_with_quantity_check": match["match_status"] == "quantity_and_capacity_confirmation_required",
                    "manifest_water_tanker_candidate_offered": any(db.get(Resource, item).code == "WT-01" for item in match["suggested_resource_ids"]),
                    "approval_requires_documented_capacity_check": missing_override_rejected,
                }
            elif case_id == "RES-007":
                result = resource_service.create_dispatch_recommendation(db, DispatchRecommendationCreate(report_id=report.id))
                match = next(item for item in result["resource_matches"] if item["need"] == "rescue")
                blocked = False
                try:
                    recommendation = db.get(resource_service.DispatchRecommendation, result["id"])
                    resource_service.approve_dispatch(db, recommendation, resource_ids=[item.id for item in db.query(Resource).all()], approved_by="Coordinator", coordinator_note="Override.", capacity_override_reason="Override.", confirm_dispatch=True)
                except ValueError:
                    blocked = True
                checks = {
                    "insufficient_capacity_shortage_reported": bool(result["resource_shortage"]) and not match["suggested_resource_ids"],
                    "known_insufficient_capacity_not_overridden": blocked,
                    "no_assignment_created": db.query(ResourceAssignment).count() == 0,
                }
            else:  # RES-001 and RES-002
                result = resource_service.create_dispatch_recommendation(db, DispatchRecommendationCreate(report_id=report.id))
                match = next(item for item in result["resource_matches"] if item["need"] == "rescue")
                suggested = [db.get(Resource, item) for item in match["suggested_resource_ids"]]
                capacity = sum(item.capacity for item in suggested)
                required = people or 0
                checks = {
                    "expected_priority_retained": result["priority"] == case["expected_priority"],
                    "recommended_capacity_covers_reported_people": capacity >= required,
                    "no_automatic_assignment": db.query(ResourceAssignment).count() == 0,
                    "human_approval_still_pending": result["status"] == DispatchRecommendationStatus.PENDING.value,
                }
                if case_id == "RES-001":
                    checks["manifest_expected_boat_is_candidate"] = any(item.code == "RB-01" for item in suggested)
                if case_id == "RES-002":
                    checks["three_boats_collectively_cover_fifteen"] = len(suggested) == 3 and capacity >= 15
        return {"case_id": case_id, "passed": all(checks.values()), "checks": checks, "details": details}
    except Exception as exc:
        return {"case_id": case_id, "passed": False, "error_type": type(exc).__name__, "checks": checks}
    finally:
        resource_service._draft_with_nexus = original_draft
        db.close()
        engine.dispose()


def evaluate_resource_allocation(cases: list[dict[str, Any]]) -> dict[str, Any]:
    evaluated = [_run_resource_case(case) for case in cases]
    passed = sum(item["passed"] for item in evaluated)
    return {
        "scope": "resource matching, shortage, capacity, explicit approval, stale claims, group aggregation and release using application service with Nexus draft stubbed",
        "nexus_called": False,
        "database": "in-memory SQLite",
        "case_count": len(evaluated),
        "passed_case_count": passed,
        "case_agreement": ratio(passed, len(evaluated)),
        "open_assignment_invariant_violations": sum(
            1 for item in evaluated if item.get("case_id") == "RES-004" and not item.get("checks", {}).get("at_most_one_open_assignment_per_resource", False)
        ),
        "cases": evaluated,
        "limitations": [
            "This checks application behavior with an in-memory SQLite database; it does not establish MySQL concurrency guarantees under load.",
            "Nexus dispatch-draft generation is stubbed and not measured.",
        ],
    }


def validate_manifests() -> dict[str, Any]:
    multimodal = read_json(ROOT / "eval" / "multimodal_cases.json")
    injections = read_json(ROOT / "eval" / "prompt_injection_cases.json")
    resources = read_json(ROOT / "eval" / "resource_allocation_cases.json")
    modality_counts = {
        modality: sum(case.get("modality") == modality for case in multimodal)
        for modality in ("text", "image", "audio")
    }
    injection_categories = sorted({case.get("category") for case in injections if case.get("category")})
    unrun_injections = sum(
        case.get("result") == "NOT_RUN" or case.get("observed") == "NOT_RUN"
        for case in injections
    )
    checks = {
        "at_least_15_multimodal_cases_defined": len(multimodal) >= 15,
        "text_image_audio_cases_present": all(modality_counts.values()),
        "at_least_10_prompt_injection_cases_defined": len(injections) >= 10,
        "at_least_6_prompt_injection_categories_defined": len(injection_categories) >= 6,
        "resource_cases_present": len(resources) > 0,
    }
    return {
        "checks": checks,
        "all_manifest_checks_passed": all(checks.values()),
        "multimodal_case_count": len(multimodal),
        "multimodal_cases_by_modality": modality_counts,
        "prompt_injection_case_count": len(injections),
        "prompt_injection_category_count": len(injection_categories),
        "prompt_injection_categories": injection_categories,
        "prompt_injection_cases_still_not_run": unrun_injections,
        "resource_allocation_case_count": len(resources),
        "note": "Manifest checks confirm definitions exist; they do not mean those cases passed.",
    }


def main() -> int:
    duplicate_cases = read_json(ROOT / "eval" / "duplicate_rule_cases.json")
    multimodal_cases = read_json(ROOT / "eval" / "multimodal_cases.json")
    results = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "manifests": validate_manifests(),
        "deterministic_duplicate_rules": evaluate_duplicate_rules(duplicate_cases),
        "deterministic_priority_rules": evaluate_priority_rules(multimodal_cases),
        "people_count_parser": evaluate_people_count_parser(multimodal_cases),
        "resource_allocation": evaluate_resource_allocation(read_json(ROOT / "eval" / "resource_allocation_cases.json")),
        "limitations": [
            "Nexus was not called; LLM fuzzy duplicate detection was not measured.",
            "Live image/audio model behavior and prompt-injection outcomes were not executed by this offline runner.",
            "Resource workflows ran on in-memory SQLite with the Nexus draft stubbed; MySQL concurrency was not tested.",
            "This is a rule-stage baseline over the labeled duplicate manifest, not end-to-end duplicate precision/recall.",
        ],
    }
    output = ROOT / "eval" / "results" / "local_evaluation_latest.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0 if results["manifests"]["all_manifest_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
