from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


NEGATIVE_CUES = ("不知道", "不会", "不懂", "忘了", "不太懂", "经常混", "不稳")
CONFUSION_CUES = ("混", "区别", "都是", "一样", "都", "变大", "挂一个链表", "继续找下一个", "dijkstra", "邻居交换")
CONCEPT_CUES = ("一定", "比", "慢", "快", "复杂度", "logn", "n^2")
CONFUSION_PATTERNS = (
    (("拥塞控制", "流量控制"), "混淆拥塞控制和流量控制"),
    (("拥塞窗口", "滑动窗口"), "混淆拥塞窗口和滑动窗口"),
    (("接收窗口", "拥塞窗口"), "混淆拥塞窗口和接收窗口"),
    (("开放定址", "链地址"), "混淆开放定址法和链地址法"),
    (("开放定址", "挂一个链表"), "混淆开放定址法和链地址法"),
    (("链地址", "继续找下一个"), "混淆开放定址法和链地址法"),
    (("距离向量", "链路状态"), "混淆距离向量和链路状态"),
    (("tcp", "连接管理", "拥塞控制"), "TCP连接管理和拥塞控制混淆"),
)
CONCEPT_PATTERNS = (
    (("o(nlogn)", "o(n^2)"), "混淆复杂度增长关系"),
    (("logn", "n^2"), "混淆复杂度增长关系"),
)
PREFERENCE_CUES = {
    "例题讲解": ("例题", "题讲", "做题"),
    "图示讲解": ("图", "图示", "画图"),
    "教材页": ("教材", "页"),
}


@dataclass
class DialogueEvidence:
    knowledge_point: str | None
    point_id: str | None
    correctness_label: str
    observed_correct: bool
    weakness_type: str
    misconception: str
    confidence: float
    resource_preference: list[str]
    learning_goal: str | None = None
    learning_pace: str | None = None


def _contains_any(text: str, cues: tuple[str, ...]) -> bool:
    return any(cue.lower() in text.lower() for cue in cues)


def _extract_preferences(text: str) -> list[str]:
    prefs = []
    for label, cues in PREFERENCE_CUES.items():
        if _contains_any(text, cues):
            prefs.append(label)
    return prefs


def _extract_learning_pace(text: str) -> str | None:
    match = re.search(r"每天\s*能?学?\s*([0-9一二两三四五六七八九十]+)\s*小时", text)
    if match:
        return f"每天 {match.group(1)} 小时"
    return None


def _infer_misconception(text: str, weakness_type: str) -> str:
    compact = text.lower().replace(" ", "")
    for cues, label in CONFUSION_PATTERNS:
        if all(cue.lower().replace(" ", "") in compact for cue in cues):
            return label
    for cues, label in CONCEPT_PATTERNS:
        if all(cue.lower().replace(" ", "") in compact for cue in cues):
            return label
    if weakness_type == "confusion_gap":
        return "存在概念混淆"
    if weakness_type == "concept_gap":
        return "存在概念理解偏差"
    return "基础概念未激活"


def _extract_goal(text: str) -> str | None:
    if "目标" in text or "正确率" in text or "两周" in text or "考 408" in text:
        return text[:80]
    return None


def extract_dialogue_evidence(case: dict[str, Any], primary: dict[str, Any] | None) -> DialogueEvidence:
    """Prototype for paper-derived Dialogue-KT style annotation.

    This deliberately stays deterministic for experiment reproducibility. In the
    product version, the same schema can be filled by an LLM with textbook evidence.
    """

    question = str(case.get("question") or "")
    answer = str(case.get("student_answer") or "")
    text = f"{question} {answer}"
    primary = primary or {}

    negative = _contains_any(text, NEGATIVE_CUES)
    has_confusion = _contains_any(answer, CONFUSION_CUES)
    has_concept = _contains_any(answer, CONCEPT_CUES)
    has_good_explanation = len(answer) >= 28 and not negative and not has_confusion and not has_concept

    compact_text = text.lower().replace(" ", "")
    explicit_concept_pattern = any(all(cue.lower().replace(" ", "") in compact_text for cue in cues) for cues, _ in CONCEPT_PATTERNS)
    if has_good_explanation:
        observed_correct = True
        correctness_label = "correct"
        weakness_type = "none"
        misconception = ""
        confidence = 0.86
    else:
        observed_correct = False
        correctness_label = "incorrect" if negative or has_confusion or has_concept else "partial"
        if explicit_concept_pattern:
            weakness_type = "concept_gap"
        elif has_confusion:
            weakness_type = "confusion_gap"
        elif has_concept:
            weakness_type = "concept_gap"
        else:
            weakness_type = str((primary or {}).get("reason_type") or "direct_gap")
        misconception = _infer_misconception(text, weakness_type)
        confidence = 0.82 if primary.get("point_id") else 0.64

    return DialogueEvidence(
        knowledge_point=primary.get("knowledge_point"),
        point_id=primary.get("point_id"),
        correctness_label=correctness_label,
        observed_correct=observed_correct,
        weakness_type=weakness_type,
        misconception=misconception,
        confidence=confidence,
        resource_preference=_extract_preferences(text),
        learning_goal=_extract_goal(text),
        learning_pace=_extract_learning_pace(text),
    )


def build_kt_observation(evidence: DialogueEvidence, evidence_refs: list[str] | None = None) -> dict[str, Any]:
    return {
        "point_id": evidence.point_id,
        "knowledge_point": evidence.knowledge_point,
        "observed_correct": evidence.observed_correct,
        "correctness_label": evidence.correctness_label,
        "weakness_type": evidence.weakness_type,
        "evidence_confidence": evidence.confidence,
        "evidence_refs": evidence_refs or [],
        "source": "paper_module_prototype.dialogue_evidence",
    }


def build_profile_patch(case_id: str, evidence: DialogueEvidence, kt_observation: dict[str, Any]) -> dict[str, Any]:
    updates: list[dict[str, Any]] = []
    if evidence.knowledge_point and not evidence.observed_correct:
        updates.append(
            {
                "field": "weak_points",
                "value": [evidence.knowledge_point],
                "confidence": evidence.confidence,
                "evidence": kt_observation.get("evidence_refs") or [],
                "source": ["Dialogue-KT", "LLM-KT"],
            }
        )
    if evidence.misconception:
        updates.append(
            {
                "field": "misconceptions",
                "value": [evidence.misconception],
                "confidence": evidence.confidence,
                "evidence": kt_observation.get("evidence_refs") or [],
                "source": ["Dialogue-KT"],
            }
        )
    if evidence.resource_preference:
        updates.append(
            {
                "field": "resource_preference",
                "value": evidence.resource_preference,
                "confidence": 0.78,
                "evidence": [case_id],
                "source": ["User Profile with LLMs", "TutorLLM"],
            }
        )
    if evidence.learning_goal:
        updates.append(
            {
                "field": "learning_goal",
                "value": evidence.learning_goal,
                "confidence": 0.74,
                "evidence": [case_id],
                "source": ["Goal-driven PLPP"],
            }
        )
    if evidence.learning_pace:
        updates.append(
            {
                "field": "learning_pace",
                "value": evidence.learning_pace,
                "confidence": 0.8,
                "evidence": [case_id],
                "source": ["User Profile with LLMs"],
            }
        )
    return {
        "case_id": case_id,
        "agent": "LearnerProfileMemoryAgentPrototype",
        "kt_observation": kt_observation,
        "field_updates": updates,
    }
