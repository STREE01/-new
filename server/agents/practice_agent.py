from __future__ import annotations

import math
from typing import Any


DEFAULT_BKT_INIT = 0.35
ZPD_LOWER = 0.35
ZPD_UPPER = 0.75


def _mean(values: list[float], default: float) -> float:
    if not values:
        return default
    return sum(values) / len(values)


def build_question_recommendations(kb: Any, weak_point: str = "", limit: int = 8) -> dict[str, Any]:
    snapshot = kb.mastery_snapshot(limit=32)
    top_weak_points = list(snapshot.get("top_weak_points") or [])
    mastery_by_point_id = {
        str(item.get("point_id") or ""): float(item.get("mastery_probability") or DEFAULT_BKT_INIT)
        for item in top_weak_points
        if str(item.get("point_id") or "").strip()
    }
    weak_point = str(weak_point or "").strip()
    focus_point_ids: list[str] = []
    focus_source = "mastery_snapshot"

    if weak_point:
        exact_profile = kb._exact_profile_match(weak_point)
        if exact_profile and exact_profile.get("point_id"):
            focus_point_ids = [str(exact_profile.get("point_id"))]
            focus_source = "exact_point_match"
        else:
            matched_profiles = kb.match_profiles(weak_point, limit=3)
            focus_point_ids = [
                str(item.get("point_id") or "")
                for item in matched_profiles
                if str(item.get("point_id") or "").strip()
            ]
            if focus_point_ids:
                focus_source = "profile_match"

    if not focus_point_ids:
        focus_point_ids = [
            str(item.get("point_id") or "")
            for item in top_weak_points[:3]
            if str(item.get("point_id") or "").strip()
        ]

    focus_point_ids = [point_id for point_id in focus_point_ids if point_id in kb.point_profiles_by_id]
    focus_set = set(focus_point_ids)
    mastered_point_ids = {
        point_id
        for point_id, mastery in mastery_by_point_id.items()
        if mastery >= 0.9
    }

    prereq_set: set[str] = set()
    confusion_set: set[str] = set()
    community_set: set[str] = set()
    community_labels = {kb._community_labels.get(point_id) for point_id in focus_set if kb._community_labels.get(point_id)}
    for point_id in focus_set:
        prereq_set.update(kb._prerequisite_closure(point_id))
        profile = kb.point_profiles_by_id.get(point_id) or {}
        for item in profile.get("likely_confused_with") or []:
            confusion_id = str(item.get("point_id") or "")
            if confusion_id:
                confusion_set.add(confusion_id)
        for item in profile.get("often_confused_from") or []:
            confusion_id = str(item.get("point_id") or "")
            if confusion_id:
                confusion_set.add(confusion_id)
    for point_id, label in kb._community_labels.items():
        if label in community_labels:
            community_set.add(point_id)

    theta_base = _mean([mastery_by_point_id.get(point_id, DEFAULT_BKT_INIT) for point_id in focus_set], DEFAULT_BKT_INIT)
    bounded_mastery = max(0.05, min(0.95, theta_base))
    theta = math.log(bounded_mastery / (1.0 - bounded_mastery))

    ranked_items: list[dict[str, Any]] = []
    for item in kb._iter_recommendable_question_items():
        point_ids = [
            str(ref.get("point_id") or "")
            for ref in (item.get("knowledge_point_refs") or [])
            if str(ref.get("point_id") or "").strip()
        ]
        if point_ids and all(point_id in mastered_point_ids for point_id in point_ids):
            continue

        target_overlap = len([point_id for point_id in point_ids if point_id in focus_set])
        prereq_overlap = len([point_id for point_id in point_ids if point_id in prereq_set])
        confusion_overlap = len([point_id for point_id in point_ids if point_id in confusion_set])
        community_overlap = len([point_id for point_id in point_ids if point_id in community_set])
        if focus_set and target_overlap == 0 and prereq_overlap == 0 and confusion_overlap == 0 and community_overlap == 0:
            continue

        difficulty = kb._question_item_difficulty(item)
        mapped_masteries = [mastery_by_point_id.get(point_id, DEFAULT_BKT_INIT) for point_id in point_ids] or [DEFAULT_BKT_INIT]
        mastery_gap = _mean([1.0 - mastery for mastery in mapped_masteries], 1.0 - DEFAULT_BKT_INIT)
        expected_correct = kb._sigmoid(theta - difficulty)
        info_gain = expected_correct * (1.0 - expected_correct)
        zpd_fit, zpd_label, zpd_distance = kb._zpd_label(expected_correct, lower=ZPD_LOWER, upper=ZPD_UPPER)
        pagerank_signal = _mean([kb._pagerank_scores.get(point_id, 0.0) for point_id in point_ids], 0.0)
        quality_weight = float(item.get("question_quality_weight") or 0.0)
        recommendation_score = (
            2.8 * target_overlap
            + 1.4 * prereq_overlap
            + 1.1 * confusion_overlap
            + 0.8 * community_overlap
            + 1.6 * mastery_gap
            + 1.2 * info_gain
            + 0.5 * pagerank_signal
            + 0.35 * quality_weight
            + (0.6 if zpd_fit else max(0.0, 0.25 - zpd_distance))
        )
        ranked_items.append(
            {
                "item_id": item.get("question_id"),
                "subject": item.get("subject"),
                "question_type": item.get("question_type"),
                "stem": item.get("stem"),
                "options": item.get("options") or {},
                "correct_answer": item.get("answer"),
                "knowledge_points": point_ids,
                "mapping_confidence": round(float(item.get("mapping_confidence") or 0.0), 4),
                "quality_status": str(item.get("question_quality_status") or ""),
                "quality_weight": round(quality_weight, 4),
                "initial_difficulty": round(difficulty, 4),
                "recommendation_score": round(recommendation_score, 4),
                "irt": {
                    "theta_estimate": round(theta, 4),
                    "difficulty": round(difficulty, 4),
                    "expected_correct": round(expected_correct, 4),
                    "information_gain": round(info_gain, 4),
                    "mode": "bootstrap_1pl_heuristic",
                },
                "zpd_fit": zpd_fit,
                "zpd_label": zpd_label,
                "zpd_distance": round(zpd_distance, 4),
                "zpd_range": [ZPD_LOWER, ZPD_UPPER],
                "recommendation_reason": {
                    "target_overlap": target_overlap,
                    "prerequisite_overlap": prereq_overlap,
                    "confusion_overlap": confusion_overlap,
                    "community_overlap": community_overlap,
                    "mastery_gap": round(mastery_gap, 4),
                    "pagerank_signal": round(pagerank_signal, 6),
                },
            }
        )

    ranked_items.sort(
        key=lambda item: (
            bool(item.get("zpd_fit")),
            -float(item.get("zpd_distance") or 0.0),
            float(item.get("recommendation_score") or 0.0),
            float(item.get("mapping_confidence") or 0.0),
        ),
        reverse=True,
    )
    selected_items = ranked_items[: max(1, int(limit or 8))]
    zpd_candidates = [item for item in ranked_items if item.get("zpd_fit")]
    focus_points = [
        {
            "point_id": point_id,
            "knowledge_point": (kb.point_profiles_by_id.get(point_id) or {}).get("knowledge_point"),
            "mastery_probability": round(float(mastery_by_point_id.get(point_id, DEFAULT_BKT_INIT)), 4),
            "pagerank_score": round(float(kb._pagerank_scores.get(point_id, 0.0)), 6),
            "community_label": kb._community_labels.get(point_id),
        }
        for point_id in focus_point_ids[:3]
    ]
    return {
        "weak_point": weak_point or None,
        "focus_source": focus_source,
        "focus_points": focus_points,
        "item_count": min(len(ranked_items), len(selected_items)),
        "irt_mode": "bootstrap_1pl_heuristic",
        "zpd_mode": "expected_correct_band",
        "zpd_range": [ZPD_LOWER, ZPD_UPPER],
        "zpd_candidate_count": len(zpd_candidates),
        "zpd_item_count": len([item for item in selected_items if item.get("zpd_fit")]),
        "zpd_coverage_ratio": round(
            len([item for item in selected_items if item.get("zpd_fit")]) / max(1, len(selected_items)),
            4,
        ),
        "note": "当前使用 BKT 掌握度、PageRank、先修/混淆图谱、静态题目难度和 ZPD 通过率区间做快速推荐；真实 1-PL 参数仍需学生作答日志估计。",
        "items": selected_items,
    }
