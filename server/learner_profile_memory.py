from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import math
from typing import Any


PROFILE_FIELD_META: dict[str, dict[str, str]] = {
    "weak_points": {"label": "薄弱知识点", "display_type": "multi"},
    "misconceptions": {"label": "误区标签", "display_type": "multi"},
    "weakness_type": {"label": "薄弱类型", "display_type": "multi"},
    "resource_preference": {"label": "资源偏好", "display_type": "multi"},
    "learning_goal": {"label": "学习目标", "display_type": "single"},
    "learning_pace": {"label": "学习节奏", "display_type": "single"},
}
PROFILE_DIMENSION_FIELDS = (
    "weak_points",
    "misconceptions",
    "weakness_type",
    "resource_preference",
    "learning_goal",
    "learning_pace",
)


def build_kt_observation(dialogue_evidence: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": "kt_observation.v1",
        "agent": "KTObservationBuilder",
        "point_id": dialogue_evidence.get("point_id"),
        "knowledge_point": dialogue_evidence.get("knowledge_point"),
        "observed_correct": bool(dialogue_evidence.get("observed_correct")),
        "correctness_label": dialogue_evidence.get("correctness_label"),
        "weakness_type": dialogue_evidence.get("weakness_type"),
        "evidence_confidence": float(dialogue_evidence.get("confidence") or 0.0),
        "evidence_refs": list(dialogue_evidence.get("evidence_refs") or []),
        "source": "llm_dialogue_evidence",
    }


def build_profile_patch(
    *,
    dialogue_evidence: dict[str, Any],
    kt_observation: dict[str, Any],
    event_id: int | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    evidence_refs = list(kt_observation.get("evidence_refs") or [])
    updates: list[dict[str, Any]] = []
    confidence = float(dialogue_evidence.get("confidence") or 0.0)

    if dialogue_evidence.get("knowledge_point") and not dialogue_evidence.get("observed_correct"):
        updates.append(
            {
                "field": "weak_points",
                "value": [dialogue_evidence.get("knowledge_point")],
                "confidence": confidence,
                "evidence": evidence_refs,
                "source": ["Dialogue-KT", "LLM-KT"],
                "updated_at": now,
            }
        )
    if dialogue_evidence.get("misconception"):
        updates.append(
            {
                "field": "misconceptions",
                "value": [dialogue_evidence.get("misconception")],
                "confidence": confidence,
                "evidence": evidence_refs,
                "source": ["Dialogue-KT"],
                "updated_at": now,
            }
        )
    if kt_observation.get("weakness_type") and kt_observation.get("weakness_type") != "none":
        updates.append(
            {
                "field": "weakness_type",
                "value": [kt_observation.get("weakness_type")],
                "confidence": confidence,
                "evidence": evidence_refs,
                "source": ["Dialogue-KT", "LLM-KT"],
                "updated_at": now,
            }
        )
    if dialogue_evidence.get("resource_preference"):
        updates.append(
            {
                "field": "resource_preference",
                "value": list(dialogue_evidence.get("resource_preference") or []),
                "confidence": 0.78,
                "evidence": evidence_refs,
                "source": ["User Profile with LLMs", "TutorLLM"],
                "updated_at": now,
            }
        )
    if dialogue_evidence.get("learning_goal"):
        updates.append(
            {
                "field": "learning_goal",
                "value": dialogue_evidence.get("learning_goal"),
                "confidence": 0.74,
                "evidence": evidence_refs,
                "source": ["Goal-driven PLPP"],
                "updated_at": now,
            }
        )
    if dialogue_evidence.get("learning_pace"):
        updates.append(
            {
                "field": "learning_pace",
                "value": dialogue_evidence.get("learning_pace"),
                "confidence": 0.8,
                "evidence": evidence_refs,
                "source": ["User Profile with LLMs"],
                "updated_at": now,
            }
        )

    return {
        "schema": "profile_patch.v1",
        "agent": "LearnerProfileMemoryAgent",
        "mode": "llm_only",
        "event_id": event_id,
        "created_at": now,
        "kt_observation": deepcopy(kt_observation),
        "field_updates": updates,
    }


def empty_dialogue_evidence_status(reason: str, raw_text: str | None = None) -> dict[str, Any]:
    return {
        "schema": "dialogue_evidence.v1",
        "agent": "DialogueEvidenceExtractor",
        "mode": "llm_only",
        "status": "not_ready",
        "fallback_reason": reason,
        "raw_text": raw_text,
    }


def _parse_timestamp(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _decay_weight(updated_at: Any, half_life_days: float) -> float:
    parsed = _parse_timestamp(updated_at)
    if parsed is None:
        return 1.0
    now = datetime.now(parsed.tzinfo or timezone.utc)
    age_days = max((now - parsed).total_seconds() / 86400.0, 0.0)
    effective_half_life = max(float(half_life_days or 7.0), 0.5)
    return math.exp(-0.693 * age_days / effective_half_life)


def _field_meta(field: str) -> dict[str, str]:
    return PROFILE_FIELD_META.get(field, {"label": field, "display_type": "multi"})


def _list_values(value: Any) -> list[str]:
    if isinstance(value, list):
        raw_values = value
    elif value is None:
        raw_values = []
    else:
        raw_values = [value]
    cleaned: list[str] = []
    for item in raw_values:
        text = str(item or "").strip()
        if text:
            cleaned.append(text)
    return cleaned


def _append_multi_value(
    bucket: dict[str, dict[str, Any]],
    *,
    value: str,
    confidence: float,
    decay: float,
    updated_at: str | None,
    evidence_refs: list[str],
    source_refs: list[str],
) -> None:
    row = bucket.setdefault(
        value,
        {
            "value": value,
            "count": 0,
            "score": 0.0,
            "confidence_weighted_sum": 0.0,
            "decay_sum": 0.0,
            "latest_at": None,
            "evidence_refs": [],
            "source_refs": [],
        },
    )
    row["count"] += 1
    row["score"] += max(confidence, 0.05) * decay
    row["confidence_weighted_sum"] += confidence * decay
    row["decay_sum"] += decay
    row["latest_at"] = updated_at or row["latest_at"]
    for ref in evidence_refs:
        if ref not in row["evidence_refs"]:
            row["evidence_refs"].append(ref)
    for ref in source_refs:
        if ref not in row["source_refs"]:
            row["source_refs"].append(ref)


def _finalize_multi_dimension(field: str, bucket: dict[str, dict[str, Any]], limit: int) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    latest_at = None
    for item in bucket.values():
        latest_at = item.get("latest_at") or latest_at
        decay_sum = float(item.get("decay_sum") or 0.0)
        confidence = float(item.get("confidence_weighted_sum") or 0.0) / decay_sum if decay_sum > 0 else 0.0
        items.append(
            {
                "value": item.get("value"),
                "count": int(item.get("count") or 0),
                "score": round(float(item.get("score") or 0.0), 4),
                "confidence": round(confidence, 4),
                "last_updated": item.get("latest_at"),
                "evidence_refs": list(item.get("evidence_refs") or [])[:6],
                "source_refs": list(item.get("source_refs") or [])[:6],
            }
        )
    items.sort(
        key=lambda item: (
            float(item.get("score") or 0.0),
            float(item.get("confidence") or 0.0),
            int(item.get("count") or 0),
        ),
        reverse=True,
    )
    meta = _field_meta(field)
    top_items = items[:limit]
    return {
        "field": field,
        "label": meta["label"],
        "display_type": meta["display_type"],
        "item_count": len(items),
        "items": top_items,
        "value": top_items[0]["value"] if top_items else None,
        "confidence": top_items[0]["confidence"] if top_items else 0.0,
        "last_updated": latest_at,
    }


def _finalize_single_dimension(field: str, candidates: list[dict[str, Any]]) -> dict[str, Any]:
    ordered = sorted(
        candidates,
        key=lambda item: (
            float(item.get("score") or 0.0),
            str(item.get("last_updated") or ""),
        ),
        reverse=True,
    )
    best = ordered[0] if ordered else {}
    meta = _field_meta(field)
    return {
        "field": field,
        "label": meta["label"],
        "display_type": meta["display_type"],
        "item_count": len(ordered),
        "items": ordered[:1],
        "value": best.get("value"),
        "confidence": round(float(best.get("confidence") or 0.0), 4),
        "last_updated": best.get("last_updated"),
        "evidence_refs": list(best.get("evidence_refs") or [])[:6],
        "source_refs": list(best.get("source_refs") or [])[:6],
    }


def summarize_profile_memory(
    patches: list[dict[str, Any]],
    limit: int = 6,
    half_life_days: float = 7.0,
) -> dict[str, Any]:
    field_counts: dict[str, int] = {}
    multi_fields: dict[str, dict[str, dict[str, Any]]] = {
        "weak_points": {},
        "misconceptions": {},
        "weakness_type": {},
        "resource_preference": {},
    }
    single_fields: dict[str, list[dict[str, Any]]] = {
        "learning_goal": [],
        "learning_pace": [],
    }
    latest_patch_at = None

    for patch in patches:
        latest_patch_at = patch.get("created_at") or latest_patch_at
        for update in patch.get("field_updates") or []:
            field = str(update.get("field") or "unknown")
            field_counts[field] = field_counts.get(field, 0) + 1
            updated_at = str(update.get("updated_at") or patch.get("created_at") or "").strip() or None
            confidence = float(update.get("confidence") or 0.0)
            decay = _decay_weight(updated_at, half_life_days=half_life_days)
            evidence_refs = [str(item) for item in (update.get("evidence") or []) if str(item).strip()]
            source_refs = [str(item) for item in (update.get("source") or []) if str(item).strip()]
            values = _list_values(update.get("value"))
            if field in multi_fields:
                for value in values:
                    _append_multi_value(
                        multi_fields[field],
                        value=value,
                        confidence=confidence,
                        decay=decay,
                        updated_at=updated_at,
                        evidence_refs=evidence_refs,
                        source_refs=source_refs,
                    )
                continue
            if field in single_fields:
                value = values[0] if values else str(update.get("value") or "").strip()
                if not value:
                    continue
                single_fields[field].append(
                    {
                        "value": value,
                        "score": round(max(confidence, 0.05) * decay, 4),
                        "confidence": round(confidence, 4),
                        "last_updated": updated_at,
                        "evidence_refs": evidence_refs,
                        "source_refs": source_refs,
                    }
                )

    merged_profile = {
        field: _finalize_multi_dimension(field, bucket, limit=limit)
        for field, bucket in multi_fields.items()
    }
    for field, candidates in single_fields.items():
        merged_profile[field] = _finalize_single_dimension(field, candidates)

    six_dimensions = [merged_profile[field] for field in PROFILE_DIMENSION_FIELDS]
    top_weak_points = merged_profile["weak_points"]["items"][:limit]
    top_misconceptions = merged_profile["misconceptions"]["items"][:limit]
    resource_preferences = merged_profile["resource_preference"]["items"][:limit]
    top_weakness_types = merged_profile["weakness_type"]["items"][:limit]

    return {
        "schema": "learner_profile_memory_summary.v2",
        "agent": "LearnerProfileMemoryAgent",
        "mode": "llm_only",
        "patch_count": len(patches),
        "field_counts": field_counts,
        "half_life_days": round(float(half_life_days or 0.0), 2),
        "latest_patch_at": latest_patch_at,
        "dimension_count": len(PROFILE_DIMENSION_FIELDS),
        "merged_profile": merged_profile,
        "six_dimensions": six_dimensions,
        "snapshot": {
            "focus_weak_point": merged_profile["weak_points"]["value"],
            "dominant_weakness_type": merged_profile["weakness_type"]["value"],
            "preferred_resource": merged_profile["resource_preference"]["value"],
            "current_goal": merged_profile["learning_goal"]["value"],
            "learning_pace": merged_profile["learning_pace"]["value"],
        },
        "top_weak_points": top_weak_points,
        "top_misconceptions": top_misconceptions,
        "top_weakness_types": top_weakness_types,
        "resource_preferences": resource_preferences,
    }
