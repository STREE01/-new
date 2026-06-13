from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


EXPERIMENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = EXPERIMENT_DIR.parents[1]
WORKSPACE_ROOT = PROJECT_ROOT.parent

sys.path.insert(0, str(PROJECT_ROOT))

from server.kb import BookKnowledgeBase  # noqa: E402
from server.learner_profile_memory import build_kt_observation, build_profile_patch  # noqa: E402
from server.llm_runtime import run_dialogue_evidence_extraction  # noqa: E402


def load_cases(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def normalize(text: object) -> str:
    return str(text or "").replace(" ", "").lower()


def point_hit(predicted: dict[str, Any] | None, keywords: list[str]) -> bool:
    if not predicted:
        return False
    haystack = normalize(
        " ".join(
            [
                predicted.get("knowledge_point"),
                predicted.get("point_id"),
                predicted.get("subject"),
                predicted.get("chapter"),
            ]
        )
    )
    return any(normalize(keyword) in haystack for keyword in keywords)


def weakness_type_match(predicted_type: str, expected_type: str, expected_correct: bool) -> bool:
    if expected_correct:
        return predicted_type in {"none", "", expected_type}
    return predicted_type == expected_type


def contains_any_value(predicted_values: list[str], expected_values: list[str]) -> bool:
    predicted_norm = [normalize(item) for item in predicted_values]
    return any(normalize(item) in predicted_norm for item in expected_values if str(item).strip())


def extract_patch_values(profile_patch: dict[str, Any] | None, field: str) -> list[str]:
    if not isinstance(profile_patch, dict):
        return []
    values: list[str] = []
    for update in profile_patch.get("field_updates") or []:
        if str(update.get("field") or "") != field:
            continue
        payload = update.get("value")
        if isinstance(payload, list):
            values.extend(str(item) for item in payload if str(item).strip())
        elif payload:
            values.append(str(payload))
    return values


def run_profile_case(kb: BookKnowledgeBase, case: dict[str, Any]) -> dict[str, Any]:
    question = str(case.get("question") or "")
    student_answer = str(case.get("student_answer") or "")
    expected_keywords = list(case.get("expected_primary_point_keywords") or [case.get("expected_primary_point")])
    expected_type = str(case.get("expected_weakness_type") or "")
    expected_correct = bool(case.get("expected_observed_correct"))

    matched_profiles = kb.match_profiles(question + " " + student_answer, limit=3, retrieval_mode="sparse", rerank=False)
    weak_point_candidates = [kb._summarize_weak_point_candidate(profile) for profile in matched_profiles[:3]]
    primary_weak_point = weak_point_candidates[0] if weak_point_candidates else None
    evidence_hits = kb.search(question + " " + student_answer, limit=4, retrieval_mode="sparse", rerank=False)
    evidence_pack = kb._fallback_hypergraph_summary(
        question=question,
        student_answer=student_answer,
        weak_point=(primary_weak_point or {}).get("knowledge_point") or "",
        matched_profiles=matched_profiles,
        evidence=evidence_hits,
        fallback_reason="profile_only_eval",
        effective_mode="profile_only_eval",
    ).get("subgraph") or {}
    structured_diagnosis = {
        "weakness_type": (primary_weak_point or {}).get("reason_type") or "direct_gap",
        "weakness_description": (primary_weak_point or {}).get("reason_summary") or "",
        "primary_point_id": (primary_weak_point or {}).get("point_id"),
        "evidence_refs": [],
    }

    dialogue_result = run_dialogue_evidence_extraction(
        question=question,
        student_answer=student_answer,
        primary_weak_point=primary_weak_point,
        structured_diagnosis=structured_diagnosis,
        evidence_pack=evidence_pack,
        recent_state=kb.mastery_snapshot(limit=8),
        matched_profiles=matched_profiles,
    )

    dialogue_evidence = dialogue_result.get("dialogue_evidence")
    kt_observation = build_kt_observation(dialogue_evidence) if dialogue_result.get("ok") and isinstance(dialogue_evidence, dict) else None
    profile_patch = (
        build_profile_patch(dialogue_evidence=dialogue_evidence, kt_observation=kt_observation)
        if kt_observation and isinstance(dialogue_evidence, dict)
        else None
    )

    expected_patch = case.get("expected_profile_patch") or {}
    predicted_type = str((kt_observation or {}).get("weakness_type") or "")
    predicted_correct = bool((kt_observation or {}).get("observed_correct"))
    misconception_values = extract_patch_values(profile_patch, "misconceptions")
    preference_values = extract_patch_values(profile_patch, "resource_preference")
    pace_values = extract_patch_values(profile_patch, "learning_pace")

    scores = {
        "ready": bool(dialogue_result.get("ok") and isinstance(dialogue_evidence, dict)),
        "point_hit": point_hit(dialogue_evidence if isinstance(dialogue_evidence, dict) else primary_weak_point, expected_keywords),
        "correctness_hit": predicted_correct == expected_correct,
        "weakness_type_hit": weakness_type_match(predicted_type, expected_type, expected_correct),
        "misconception_hit": contains_any_value(misconception_values, list(expected_patch.get("misconceptions") or [])),
        "resource_preference_hit": (
            True
            if not list(expected_patch.get("resource_preference") or [])
            else contains_any_value(preference_values, list(expected_patch.get("resource_preference") or []))
        ),
        "learning_pace_hit": (
            True
            if not expected_patch.get("learning_pace")
            else contains_any_value(pace_values, [str(expected_patch.get("learning_pace") or "")])
        ),
    }

    return {
        "case_id": case.get("case_id"),
        "expected": {
            "primary_point": case.get("expected_primary_point"),
            "primary_point_keywords": expected_keywords,
            "weakness_type": expected_type,
            "observed_correct": expected_correct,
            "profile_patch": expected_patch,
        },
        "predicted": {
            "status": "ready" if scores["ready"] else "not_ready",
            "fallback_reason": dialogue_result.get("fallback_reason"),
            "dialogue_evidence": dialogue_evidence,
            "kt_observation": kt_observation,
            "profile_patch": profile_patch,
        },
        "scores": scores,
    }


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = [
        "ready",
        "point_hit",
        "correctness_hit",
        "weakness_type_hit",
        "misconception_hit",
        "resource_preference_hit",
        "learning_pace_hit",
    ]
    summary: dict[str, Any] = {}
    ready_rows = [row for row in rows if row["scores"].get("ready")]
    for metric in metrics:
        if metric == "ready":
            total = len(rows)
            hit = sum(1 for row in rows if row["scores"].get(metric))
        else:
            total = len(ready_rows)
            hit = sum(1 for row in ready_rows if row["scores"].get(metric))
        summary[metric] = {
            "hit": hit,
            "total": total,
            "accuracy": round(hit / total, 4) if total else None,
        }
    return {"case_count": len(rows), "ready_count": len(ready_rows), "metrics": summary}


def write_markdown(report: dict[str, Any], path: Path) -> None:
    lines = [
        "# Learner Profile Memory LLM-only Evaluation",
        "",
        f"- Generated at: `{report['generated_at']}`",
        f"- Cases: `{report['summary']['case_count']}`",
        f"- Ready: `{report['summary']['ready_count']}`",
        "",
        "## Metrics",
        "",
        "| Metric | Score |",
        "|---|---:|",
    ]
    labels = {
        "ready": "Ready rate",
        "point_hit": "Primary knowledge point hit",
        "correctness_hit": "Observed correctness hit",
        "weakness_type_hit": "Weakness type hit",
        "misconception_hit": "Misconception hit",
        "resource_preference_hit": "Resource preference hit",
        "learning_pace_hit": "Learning pace hit",
    }
    for metric, payload in report["summary"]["metrics"].items():
        if payload["accuracy"] is None:
            score = "not_ready"
        else:
            score = f"{payload['hit']}/{payload['total']} ({payload['accuracy']:.4f})"
        lines.append(f"| {labels.get(metric, metric)} | {score} |")
    lines.extend(["", "## Case Details", ""])
    for row in report["rows"]:
        pred = row["predicted"]
        lines.extend(
            [
                f"### {row['case_id']}",
                "",
                f"- Status: `{pred['status']}`",
                f"- Fallback: `{pred['fallback_reason']}`",
                f"- Weakness type: `{((pred.get('kt_observation') or {}).get('weakness_type'))}`",
                f"- Misconception: `{((pred.get('dialogue_evidence') or {}).get('misconception'))}`",
                "",
            ]
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=EXPERIMENT_DIR / "gold_cases.json")
    parser.add_argument("--output-dir", type=Path, default=EXPERIMENT_DIR / "outputs")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    cases = load_cases(args.cases)
    kb = BookKnowledgeBase(WORKSPACE_ROOT / "data" / "book_kb")
    rows = [run_profile_case(kb, case) for case in cases]
    report = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "config": {"cases": str(args.cases), "mode": "profile_llm_only"},
        "summary": aggregate(rows),
        "rows": rows,
    }
    json_path = args.output_dir / "profile_llm_report.json"
    md_path = args.output_dir / "profile_llm_report.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(report, md_path)
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")


if __name__ == "__main__":
    main()
