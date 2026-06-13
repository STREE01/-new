from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


EXPERIMENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = EXPERIMENT_DIR.parents[1]
WORKSPACE_ROOT = PROJECT_ROOT.parent

sys.path.insert(0, str(PROJECT_ROOT))

from server.kb import BookKnowledgeBase  # noqa: E402
from paper_modules_prototype import (  # noqa: E402
    build_kt_observation,
    build_profile_patch,
    extract_dialogue_evidence,
)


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


def weakness_type_match(predicted_type: str, expected_type: str) -> bool:
    if predicted_type == expected_type:
        return True
    # The current baseline often collapses content misconceptions into direct gaps.
    # Keep strict score separately by returning False here.
    return False


def build_profile_patch_from_result(case: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    primary = result.get("primary_weak_point") or {}
    diagnosis = result.get("structured_diagnosis") or result.get("diagnosis") or {}
    patch = {
        "case_id": case.get("case_id"),
        "field_updates": [],
        "kt_observation": {
            "point_id": primary.get("point_id"),
            "knowledge_point": primary.get("knowledge_point"),
            "observed_correct": result.get("baseline_observed_correct"),
            "weakness_type": diagnosis.get("weakness_type") or primary.get("reason_type"),
            "evidence_confidence": diagnosis.get("confidence"),
            "evidence_refs": diagnosis.get("evidence_refs") or [],
        },
    }
    if primary.get("knowledge_point"):
        patch["field_updates"].append(
            {
                "field": "weak_points",
                "value": [primary.get("knowledge_point")] if primary.get("knowledge_point") else [],
                "confidence": diagnosis.get("confidence"),
                "source": ["baseline_diagnosis"],
                "evidence": patch["kt_observation"]["evidence_refs"],
            }
        )
    return patch


def evaluate_case(kb: BookKnowledgeBase, case: dict[str, Any], retrieval_mode: str, rerank: bool) -> dict[str, Any]:
    result = kb.diagnose(
        question=str(case.get("question") or ""),
        student_answer=str(case.get("student_answer") or ""),
        track=True,
        retrieval_mode=retrieval_mode,
        rerank=rerank,
    )
    primary = result.get("primary_weak_point") or {}
    diagnosis = result.get("structured_diagnosis") or result.get("diagnosis") or {}
    observed_correct = kb._infer_observation_correct(result, str(case.get("student_answer") or ""))
    result["baseline_observed_correct"] = observed_correct

    expected_keywords = list(case.get("expected_primary_point_keywords") or [case.get("expected_primary_point")])
    expected_type = str(case.get("expected_weakness_type") or "")
    predicted_type = str(primary.get("reason_type") or diagnosis.get("weakness_type") or "")

    scores = {
        "point_hit": point_hit(primary, expected_keywords),
        "correctness_hit": observed_correct == bool(case.get("expected_observed_correct")),
        "weakness_type_hit": weakness_type_match(predicted_type, expected_type),
    }

    evidence_refs = list((diagnosis.get("evidence_refs") or [])[:8])
    paper_evidence = extract_dialogue_evidence(case, primary)
    paper_kt_observation = build_kt_observation(paper_evidence, evidence_refs=evidence_refs)
    paper_profile_patch = build_profile_patch(str(case.get("case_id") or ""), paper_evidence, paper_kt_observation)
    paper_predicted_type = paper_kt_observation.get("weakness_type") or ""
    integrated_kt_observation = result.get("kt_observation") or {}
    integrated_predicted_type = str(integrated_kt_observation.get("weakness_type") or "")
    paper_scores = {
        "point_hit": scores["point_hit"],
        "correctness_hit": bool(paper_kt_observation.get("observed_correct")) == bool(case.get("expected_observed_correct")),
        "weakness_type_hit": (
            True
            if bool(case.get("expected_observed_correct")) and paper_predicted_type in {"none", "", expected_type}
            else weakness_type_match(str(paper_predicted_type), expected_type)
        ),
    }
    integrated_ready = bool(result.get("diagnosis_ready") and integrated_kt_observation)
    if integrated_ready:
        integrated_scores = {
            "point_hit": scores["point_hit"],
            "correctness_hit": bool(integrated_kt_observation.get("observed_correct")) == bool(case.get("expected_observed_correct")),
            "weakness_type_hit": (
                True
                if bool(case.get("expected_observed_correct")) and integrated_predicted_type in {"none", "", expected_type}
                else weakness_type_match(integrated_predicted_type, expected_type)
            ),
        }
    else:
        integrated_scores = {}
    return {
        "case_id": case.get("case_id"),
        "paper_module": case.get("paper_module") or [],
        "expected": {
            "primary_point": case.get("expected_primary_point"),
            "primary_point_keywords": expected_keywords,
            "weakness_type": expected_type,
            "observed_correct": bool(case.get("expected_observed_correct")),
        },
        "predicted": {
            "primary_point": primary.get("knowledge_point"),
            "point_id": primary.get("point_id"),
            "weakness_type": predicted_type,
            "observed_correct": observed_correct,
            "confidence": diagnosis.get("confidence"),
            "effective_mode": result.get("effective_mode"),
            "hypergraph_used": result.get("hypergraph_used"),
            "llm_used": result.get("llm_used"),
        },
        "scores": scores,
        "paper_prototype": {
            "predicted": {
                "primary_point": primary.get("knowledge_point"),
                "point_id": primary.get("point_id"),
                "weakness_type": paper_predicted_type,
                "observed_correct": paper_kt_observation.get("observed_correct"),
                "correctness_label": paper_kt_observation.get("correctness_label"),
                "confidence": paper_kt_observation.get("evidence_confidence"),
            },
            "scores": paper_scores,
            "profile_patch": paper_profile_patch,
        },
        "integrated_memory": {
            "status": "ready" if integrated_ready else "not_ready",
            "fallback_reason": result.get("fallback_reason"),
            "predicted": {
                "primary_point": primary.get("knowledge_point"),
                "point_id": primary.get("point_id"),
                "weakness_type": integrated_predicted_type,
                "observed_correct": integrated_kt_observation.get("observed_correct"),
                "correctness_label": integrated_kt_observation.get("correctness_label"),
                "confidence": integrated_kt_observation.get("evidence_confidence"),
            },
            "scores": integrated_scores,
            "dialogue_evidence": result.get("dialogue_evidence"),
            "kt_observation": integrated_kt_observation,
            "profile_patch": result.get("profile_patch"),
        },
        "profile_patch_baseline": build_profile_patch_from_result(case, result),
        "next_action": result.get("next_action") or [],
        "diagnosis_trace": result.get("diagnosis_trace") or {},
    }


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = ["point_hit", "correctness_hit", "weakness_type_hit"]
    summary = {}
    for metric in metrics:
        total = len(rows)
        hit = sum(1 for row in rows if row["scores"].get(metric))
        summary[metric] = {
            "hit": hit,
            "total": total,
            "accuracy": round(hit / total, 4) if total else 0.0,
        }
    paper_summary = {}
    integrated_summary = {}
    for metric in metrics:
        total = len(rows)
        hit = sum(1 for row in rows if (row.get("paper_prototype") or {}).get("scores", {}).get(metric))
        paper_summary[metric] = {
            "hit": hit,
            "total": total,
            "accuracy": round(hit / total, 4) if total else 0.0,
        }
        integrated_rows = [
            row
            for row in rows
            if (row.get("integrated_memory") or {}).get("status") == "ready"
        ]
        integrated_total = len(integrated_rows)
        integrated_hit = sum(1 for row in integrated_rows if (row.get("integrated_memory") or {}).get("scores", {}).get(metric))
        integrated_summary[metric] = {
            "hit": integrated_hit,
            "total": integrated_total,
            "accuracy": round(integrated_hit / integrated_total, 4) if integrated_total else None,
            "status": "ready" if integrated_total else "not_ready",
        }

    by_module: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: {metric: Counter() for metric in metrics})
    paper_by_module: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: {metric: Counter() for metric in metrics})
    integrated_by_module: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: {metric: Counter() for metric in metrics})
    for row in rows:
        for module in row.get("paper_module") or ["unknown"]:
            for metric in metrics:
                by_module[module][metric]["total"] += 1
                if row["scores"].get(metric):
                    by_module[module][metric]["hit"] += 1
                paper_by_module[module][metric]["total"] += 1
                if (row.get("paper_prototype") or {}).get("scores", {}).get(metric):
                    paper_by_module[module][metric]["hit"] += 1
                if (row.get("integrated_memory") or {}).get("status") == "ready":
                    integrated_by_module[module][metric]["total"] += 1
                    if (row.get("integrated_memory") or {}).get("scores", {}).get(metric):
                        integrated_by_module[module][metric]["hit"] += 1

    module_summary = {}
    for module, counters in sorted(by_module.items()):
        module_summary[module] = {}
        for metric, counter in counters.items():
            total = counter["total"]
            hit = counter["hit"]
            module_summary[module][metric] = round(hit / total, 4) if total else 0.0

    paper_module_summary = {}
    for module, counters in sorted(paper_by_module.items()):
        paper_module_summary[module] = {}
        for metric, counter in counters.items():
            total = counter["total"]
            hit = counter["hit"]
            paper_module_summary[module][metric] = round(hit / total, 4) if total else 0.0
    integrated_module_summary = {}
    for module, counters in sorted(integrated_by_module.items()):
        integrated_module_summary[module] = {}
        for metric, counter in counters.items():
            total = counter["total"]
            hit = counter["hit"]
            integrated_module_summary[module][metric] = round(hit / total, 4) if total else 0.0

    return {
        "case_count": len(rows),
        "baseline_metrics": summary,
        "paper_prototype_metrics": paper_summary,
        "integrated_memory_metrics": integrated_summary,
        "baseline_by_paper_module": module_summary,
        "paper_prototype_by_paper_module": paper_module_summary,
        "integrated_memory_by_paper_module": integrated_module_summary,
    }


def write_markdown(report: dict[str, Any], path: Path) -> None:
    lines = [
        "# Learner Profile Memory Baseline Experiment",
        "",
        f"- Generated at: `{report['generated_at']}`",
        f"- Cases: `{report['summary']['case_count']}`",
        f"- Retrieval mode: `{report['config']['retrieval_mode']}`",
        f"- Rerank: `{report['config']['rerank']}`",
        "",
        "## Metrics",
        "",
        "| Metric | Baseline | Paper-derived prototype | Integrated memory |",
        "|---|---:|---:|---:|",
    ]
    metric_labels = {
        "point_hit": "Primary knowledge point hit",
        "correctness_hit": "Observed correctness hit",
        "weakness_type_hit": "Weakness type hit",
    }
    def metric_cell(payload: dict[str, Any]) -> str:
        if payload.get("status") == "not_ready" or payload.get("accuracy") is None:
            return "not_ready"
        return f"{payload['hit']}/{payload['total']} ({payload['accuracy']:.4f})"

    for metric, payload in report["summary"]["baseline_metrics"].items():
        paper_payload = report["summary"]["paper_prototype_metrics"][metric]
        integrated_payload = report["summary"]["integrated_memory_metrics"][metric]
        lines.append(
            f"| {metric_labels.get(metric, metric)} | {payload['hit']}/{payload['total']} ({payload['accuracy']:.4f}) | {paper_payload['hit']}/{paper_payload['total']} ({paper_payload['accuracy']:.4f}) | {metric_cell(integrated_payload)} |"
        )
    lines.extend(["", "## By Paper Module: Baseline", "", "| Module | Point | Correctness | Weakness Type |", "|---|---:|---:|---:|"])
    for module, payload in report["summary"]["baseline_by_paper_module"].items():
        lines.append(
            f"| {module} | {payload.get('point_hit', 0):.4f} | {payload.get('correctness_hit', 0):.4f} | {payload.get('weakness_type_hit', 0):.4f} |"
        )
    lines.extend(["", "## By Paper Module: Paper-Derived Prototype", "", "| Module | Point | Correctness | Weakness Type |", "|---|---:|---:|---:|"])
    for module, payload in report["summary"]["paper_prototype_by_paper_module"].items():
        lines.append(
            f"| {module} | {payload.get('point_hit', 0):.4f} | {payload.get('correctness_hit', 0):.4f} | {payload.get('weakness_type_hit', 0):.4f} |"
        )
    lines.extend(["", "## By Paper Module: Integrated Memory", "", "| Module | Point | Correctness | Weakness Type |", "|---|---:|---:|---:|"])
    for module, payload in report["summary"]["integrated_memory_by_paper_module"].items():
        lines.append(
            f"| {module} | {payload.get('point_hit', 0):.4f} | {payload.get('correctness_hit', 0):.4f} | {payload.get('weakness_type_hit', 0):.4f} |"
        )
    lines.extend(["", "## Case Details", ""])
    for row in report["rows"]:
        scores = row["scores"]
        pred = row["predicted"]
        paper_pred = row["paper_prototype"]["predicted"]
        integrated_pred = row["integrated_memory"]["predicted"]
        integrated_status = row["integrated_memory"].get("status")
        exp = row["expected"]
        lines.extend(
            [
                f"### {row['case_id']}",
                "",
                f"- Expected point: `{exp['primary_point']}`",
                f"- Predicted point: `{pred['primary_point']}`",
                f"- Expected correctness: `{exp['observed_correct']}`; predicted: `{pred['observed_correct']}`",
                f"- Expected weakness type: `{exp['weakness_type']}`; predicted: `{pred['weakness_type']}`",
                f"- Scores: point=`{scores['point_hit']}`, correctness=`{scores['correctness_hit']}`, weakness_type=`{scores['weakness_type_hit']}`",
                f"- Paper prototype: correctness=`{paper_pred['observed_correct']}`, weakness_type=`{paper_pred['weakness_type']}`, label=`{paper_pred['correctness_label']}`",
                f"- Integrated memory: status=`{integrated_status}`, correctness=`{integrated_pred['observed_correct']}`, weakness_type=`{integrated_pred['weakness_type']}`, label=`{integrated_pred['correctness_label']}`",
                f"- Mode: `{pred['effective_mode']}`, hypergraph_used=`{pred['hypergraph_used']}`, llm_used=`{pred['llm_used']}`",
                "",
            ]
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=EXPERIMENT_DIR / "gold_cases.json")
    parser.add_argument("--output-dir", type=Path, default=EXPERIMENT_DIR / "outputs")
    parser.add_argument("--retrieval-mode", default="hybrid", choices=["sparse", "hybrid"])
    parser.add_argument("--rerank", action="store_true")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    cases = load_cases(args.cases)
    kb = BookKnowledgeBase(WORKSPACE_ROOT / "data" / "book_kb")
    rows = [evaluate_case(kb, case, args.retrieval_mode, args.rerank) for case in cases]
    report = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "config": {
            "cases": str(args.cases),
            "retrieval_mode": args.retrieval_mode,
            "rerank": bool(args.rerank),
            "integrated_memory_policy": "llm_only_no_rule_fallback",
        },
        "summary": aggregate(rows),
        "rows": rows,
    }
    json_path = args.output_dir / "baseline_report.json"
    md_path = args.output_dir / "baseline_report.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(report, md_path)
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")


if __name__ == "__main__":
    main()
