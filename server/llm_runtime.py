from __future__ import annotations

import json
import os
from typing import Any
from urllib import error, request

DEFAULT_SILICONFLOW_BASE_URL = "https://api.siliconflow.cn/v1"
DEFAULT_SILICONFLOW_MODEL = "deepseek-ai/DeepSeek-V3"
DEFAULT_ARK_CHAT_BASE_URL = "https://ark.cn-beijing.volces.com/api/coding/v3"
DEFAULT_ARK_CHAT_MODEL = "doubao-seed-2-0-pro"
RUNTIME_PURPOSE_DIAGNOSIS = "diagnosis"
RUNTIME_PURPOSE_PROFILE = "profile"


def llm_runtime_status(purpose: str = RUNTIME_PURPOSE_DIAGNOSIS) -> dict[str, Any]:
    provider, model_name, api_key, base_url, source = _resolve_runtime_config(purpose=purpose)
    return _public_runtime_status(
        provider=provider,
        model_name=model_name,
        api_key=api_key,
        base_url=base_url,
        source=source,
    )


def _public_runtime_status(
    *,
    provider: str,
    model_name: str,
    api_key: str,
    base_url: str,
    source: str,
) -> dict[str, Any]:
    enabled = bool(provider and model_name and api_key and base_url)
    return {
        "enabled": enabled,
        "provider": provider or None,
        "model": model_name or None,
        "base_url": base_url or None,
        "api_key_present": bool(api_key),
        "api_key_masked": _mask_secret(api_key),
        "config_source": source,
        "mode": "runtime_api" if enabled else "required_llm_not_ready",
    }


def run_structured_diagnosis(
    *,
    question: str,
    student_answer: str,
    target_profile: dict[str, Any] | None,
    matched_profiles: list[dict[str, Any]],
    evidence_pack: dict[str, Any],
    recent_state: dict[str, Any] | None,
) -> dict[str, Any]:
    provider, model_name, api_key, base_url, source = _resolve_runtime_config(purpose=RUNTIME_PURPOSE_DIAGNOSIS)
    runtime = _public_runtime_status(
        provider=provider,
        model_name=model_name,
        api_key=api_key,
        base_url=base_url,
        source=source,
    )
    if not runtime.get("enabled"):
        return {
            "ok": False,
            "llm_used": False,
            "fallback_reason": "llm_runtime_not_configured",
            "diagnosis": None,
            "raw_text": None,
            "runtime": runtime,
        }

    payload = _build_request_payload(
        runtime=runtime,
        question=question,
        student_answer=student_answer,
        target_profile=target_profile or {},
        matched_profiles=matched_profiles,
        evidence_pack=evidence_pack,
        recent_state=recent_state or {},
    )
    try:
        raw_text = _post_json(runtime=runtime, api_key=api_key, payload=payload)
        parsed = _extract_json_object(raw_text)
        diagnosis = _normalize_diagnosis(parsed, evidence_pack)
        if not diagnosis:
            return {
                "ok": False,
                "llm_used": True,
                "fallback_reason": "llm_json_invalid",
                "diagnosis": None,
                "raw_text": raw_text[:4000],
                "runtime": runtime,
            }
        return {
            "ok": True,
            "llm_used": True,
            "fallback_reason": None,
            "diagnosis": diagnosis,
            "raw_text": raw_text[:4000],
            "runtime": runtime,
        }
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")[:800]
        return {
            "ok": False,
            "llm_used": True,
            "fallback_reason": f"http_{exc.code}",
            "diagnosis": None,
            "raw_text": detail,
            "runtime": runtime,
        }
    except error.URLError:
        return {
            "ok": False,
            "llm_used": True,
            "fallback_reason": "llm_network_error",
            "diagnosis": None,
            "raw_text": None,
            "runtime": runtime,
        }
    except Exception as exc:
        return {
            "ok": False,
            "llm_used": True,
            "fallback_reason": "llm_runtime_exception",
            "diagnosis": None,
            "raw_text": f"{type(exc).__name__}: {exc}"[:4000],
            "runtime": runtime,
        }


def run_dialogue_evidence_extraction(
    *,
    question: str,
    student_answer: str,
    primary_weak_point: dict[str, Any] | None,
    structured_diagnosis: dict[str, Any] | None,
    evidence_pack: dict[str, Any],
    recent_state: dict[str, Any] | None,
    matched_profiles: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    provider, model_name, api_key, base_url, source = _resolve_runtime_config(purpose=RUNTIME_PURPOSE_PROFILE)
    runtime = _public_runtime_status(
        provider=provider,
        model_name=model_name,
        api_key=api_key,
        base_url=base_url,
        source=source,
    )
    if not runtime.get("enabled"):
        return {
            "ok": False,
            "llm_used": False,
            "fallback_reason": "llm_runtime_not_configured",
            "dialogue_evidence": None,
            "raw_text": None,
            "runtime": runtime,
        }

    payload = _build_dialogue_evidence_payload(
        runtime=runtime,
        question=question,
        student_answer=student_answer,
        primary_weak_point=primary_weak_point or {},
        structured_diagnosis=structured_diagnosis or {},
        evidence_pack=evidence_pack or {},
        recent_state=recent_state or {},
        matched_profiles=matched_profiles or [],
    )
    try:
        raw_text = _post_json(runtime=runtime, api_key=api_key, payload=payload)
        parsed = _extract_json_object(raw_text)
        evidence = _normalize_dialogue_evidence(
            parsed,
            primary_weak_point or {},
            structured_diagnosis or {},
            evidence_pack or {},
            matched_profiles or [],
        )
        if not evidence:
            return {
                "ok": False,
                "llm_used": True,
                "fallback_reason": "dialogue_evidence_json_invalid",
                "dialogue_evidence": None,
                "raw_text": raw_text[:4000],
                "runtime": runtime,
            }
        return {
            "ok": True,
            "llm_used": True,
            "fallback_reason": None,
            "dialogue_evidence": evidence,
            "raw_text": raw_text[:4000],
            "runtime": runtime,
        }
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")[:800]
        return {
            "ok": False,
            "llm_used": True,
            "fallback_reason": f"http_{exc.code}",
            "dialogue_evidence": None,
            "raw_text": detail,
            "runtime": runtime,
        }
    except error.URLError:
        return {
            "ok": False,
            "llm_used": True,
            "fallback_reason": "llm_network_error",
            "dialogue_evidence": None,
            "raw_text": None,
            "runtime": runtime,
        }
    except Exception as exc:
        return {
            "ok": False,
            "llm_used": True,
            "fallback_reason": "llm_runtime_exception",
            "dialogue_evidence": None,
            "raw_text": f"{type(exc).__name__}: {exc}"[:4000],
            "runtime": runtime,
        }


def _resolve_runtime_config(*, purpose: str) -> tuple[str, str, str, str, str]:
    scoped_prefix = "EDUFORGE_PROFILE_LLM_" if purpose == RUNTIME_PURPOSE_PROFILE else "EDUFORGE_DIAGNOSIS_LLM_"
    scoped_provider = str(os.environ.get(f"{scoped_prefix}PROVIDER", "")).strip()
    scoped_model = str(os.environ.get(f"{scoped_prefix}MODEL", "")).strip()
    scoped_key = str(os.environ.get(f"{scoped_prefix}API_KEY", "")).strip()
    scoped_base = str(os.environ.get(f"{scoped_prefix}BASE_URL", "")).strip()
    if scoped_provider and scoped_model and scoped_key and scoped_base:
        return scoped_provider, scoped_model, scoped_key, scoped_base, f"{purpose}_scoped_env"

    eduforge_provider = str(os.environ.get("EDUFORGE_LLM_PROVIDER", "")).strip()
    eduforge_model = str(os.environ.get("EDUFORGE_LLM_MODEL", "")).strip()
    eduforge_key = str(os.environ.get("EDUFORGE_LLM_API_KEY", "")).strip()
    eduforge_base = str(os.environ.get("EDUFORGE_LLM_BASE_URL", "")).strip()
    if eduforge_provider and eduforge_model and eduforge_key and eduforge_base:
        return eduforge_provider, eduforge_model, eduforge_key, eduforge_base, "eduforge_env"

    ark_key = (
        str(os.environ.get("ARK_API_KEY", "")).strip()
        or str(os.environ.get("DOUBAO_API_KEY", "")).strip()
        or str(os.environ.get("VOLCES_API_KEY", "")).strip()
    )
    if ark_key:
        ark_base = (
            str(os.environ.get("ARK_BASE_URL", "")).strip()
            or str(os.environ.get("DOUBAO_BASE_URL", "")).strip()
            or str(os.environ.get("VOLCES_BASE_URL", "")).strip()
            or DEFAULT_ARK_CHAT_BASE_URL
        )
        ark_model = (
            str(os.environ.get("ARK_MODEL", "")).strip()
            or str(os.environ.get("DOUBAO_MODEL", "")).strip()
            or str(os.environ.get("VOLCES_MODEL", "")).strip()
            or str(os.environ.get("EDUFORGE_LLM_MODEL", "")).strip()
            or DEFAULT_ARK_CHAT_MODEL
        )
        return "ark", ark_model, ark_key, ark_base, "ark_env"

    siliconflow_key = str(os.environ.get("SILICONFLOW_API_KEY", "")).strip()
    if siliconflow_key:
        siliconflow_base = str(os.environ.get("SILICONFLOW_BASE_URL", "")).strip() or DEFAULT_SILICONFLOW_BASE_URL
        siliconflow_model = str(os.environ.get("SILICONFLOW_MODEL", "")).strip() or DEFAULT_SILICONFLOW_MODEL
        return "siliconflow", siliconflow_model, siliconflow_key, siliconflow_base, "siliconflow_env"

    openai_key = str(os.environ.get("OPENAI_API_KEY", "")).strip()
    openai_base = str(os.environ.get("OPENAI_BASE_URL", "")).strip()
    openai_model = (
        str(os.environ.get("OPENAI_MODEL", "")).strip()
        or str(os.environ.get("EDUFORGE_LLM_MODEL", "")).strip()
    )
    if openai_key and openai_base and openai_model:
        return "openai", openai_model, openai_key, openai_base, "openai_env"

    return "", "", "", "", "missing"


def _post_json(*, runtime: dict[str, Any], api_key: str, payload: dict[str, Any]) -> str:
    endpoint = str(runtime.get("base_url") or "").rstrip("/")
    if endpoint.endswith("/chat/completions"):
        url = endpoint
    else:
        url = f"{endpoint}/chat/completions"
    req = request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    provider = str(runtime.get("provider") or "").lower()
    timeout = 90 if provider in {"ark", "xfyun-maas"} else 30
    with request.urlopen(req, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8"))
    choices = data.get("choices") or []
    message = (choices[0] or {}).get("message") or {}
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        text_parts = []
        for item in content:
            if isinstance(item, dict):
                text_parts.append(str(item.get("text") or item.get("content") or ""))
            elif isinstance(item, str):
                text_parts.append(item)
        return "\n".join(part for part in text_parts if part)
    return json.dumps(data, ensure_ascii=False)


def _build_request_payload(
    *,
    runtime: dict[str, Any],
    question: str,
    student_answer: str,
    target_profile: dict[str, Any],
    matched_profiles: list[dict[str, Any]],
    evidence_pack: dict[str, Any],
    recent_state: dict[str, Any],
) -> dict[str, Any]:
    system_prompt = (
        "你是 EduForge408 的诊断智能体。"
        "你必须基于给定证据子图、知识点画像和学生状态做严格 JSON 输出。"
        "不要输出 JSON 之外的任何文字。"
    )
    user_payload = {
        "question": question,
        "student_answer": student_answer,
        "target_profile": _profile_summary(target_profile),
        "matched_profiles": [_profile_summary(item) for item in matched_profiles[:3]],
        "evidence_pack": _evidence_summary(evidence_pack),
        "recent_student_state": {
            "top_weak_points": (recent_state.get("top_weak_points") or [])[:3],
            "recent_diagnoses": (recent_state.get("recent_diagnoses") or [])[:3],
        },
        "output_schema": {
            "weakness_type": "prerequisite_gap|confusion_gap|concept_gap|direct_gap|surface_error",
            "weakness_description": "string",
            "primary_point_id": "string|null",
            "secondary_point_ids": ["string"],
            "error_pattern_id": "string|null",
            "followup_question": "string",
            "confidence": 0.0,
            "reasoning": "string",
            "evidence_refs": ["edge_id_or_node_id"],
        },
    }
    return {
        "model": runtime.get("model"),
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
    }


def _profile_summary(profile: dict[str, Any]) -> dict[str, Any]:
    return {
        "point_id": profile.get("point_id"),
        "knowledge_point": profile.get("knowledge_point"),
        "subject": profile.get("subject"),
        "chapter": profile.get("chapter"),
        "diagnostic_summary": profile.get("diagnostic_summary"),
        "recommended_prerequisites": (profile.get("recommended_prerequisites") or [])[:3],
        "likely_confused_with": (profile.get("likely_confused_with") or [])[:3],
        "common_mistakes": (profile.get("common_mistakes") or [])[:3],
        "profile_confidence": profile.get("profile_confidence"),
    }


def _build_dialogue_evidence_payload(
    *,
    runtime: dict[str, Any],
    question: str,
    student_answer: str,
    primary_weak_point: dict[str, Any],
    structured_diagnosis: dict[str, Any],
    evidence_pack: dict[str, Any],
    recent_state: dict[str, Any],
    matched_profiles: list[dict[str, Any]],
) -> dict[str, Any]:
    provider = str(runtime.get("provider") or "").lower()
    model_name = str(runtime.get("model") or "").lower()
    is_xfyun_profile = provider == "xfyun-maas" or "xspark" in model_name
    system_prompt = (
        "你是 EduForge408 的 Dialogue-KT 学习画像证据抽取智能体。"
        "你必须只基于学生回答、候选知识点、教材证据和诊断上下文输出严格 JSON。"
        "你是信息抽取器，不是学习建议生成器。"
        "不要输出 JSON 之外的任何文字。"
    )
    user_payload = {
        "task": "从开放式学生回答中抽取用于知识追踪和学习画像更新的对话证据。",
        "global_constraints": [
            "所有 string 字段必须输出自然中文，不要输出乱码、问号占位符、拼音、英文改写或编造的新术语。",
            "知识点名称、章节、学科优先复用输入里已有的中文原词，不要改写。",
            "knowledge_point 和 point_id 必须优先从 candidate_profiles、primary_weak_point 或 evidence_pack.nodes 里选择；不要编造不存在的知识点。",
            "如果多个候选都相关，优先选择能直接解释学生错误的最细粒度知识点，而不是章节级或总论级知识点。",
            "learning_goal 和 learning_pace 只允许抽取学生原始表达或可直接压缩转述的信息；没有明确信号就返回 null，不要生成建议句。",
            "misconception 必须描述学生具体混淆/误解了什么；如果没有明确误解且只是不会，可写“当前知识点未能作答”。",
            "resource_preference 只在学生明确表达偏好时填写；不要因为系统想推荐什么就把四个选项全部填满。",
            "misconception 优先输出短标签，不要输出长句解释；除非确有必要，不要包含分号、逗号后的补充说明。",
        ],
        "decision_rules": [
            "先判断学生回答是否正确，再判断知识点，最后判断 weakness_type。",
            "选择知识点时看 question 与 student_answer 的错误焦点；primary_weak_point 只是候选，不是最终答案。",
            "当候选中同时出现宽泛知识点和更具体知识点，且更具体知识点覆盖题目核心术语时，输出更具体的 point_id。",
            "不要照抄 primary_weak_point 或 structured_diagnosis 的 weakness_type；必须根据 student_answer 重新判断。",
            "如果 correctness_label 为 correct 且 observed_correct 为 true，weakness_type 必须为 none，misconception 为空字符串。",
            "学生明确说不知道、忘了、不会，且没有表达错误概念时，标为 direct_gap，不要标为 unknown 或 prerequisite_gap。",
            "学生把两个概念、方法、窗口、算法、协议机制互相说反或混用时，标为 confusion_gap。",
            "学生说“分不清A和B”“A和B区别不懂”“混淆A和B”“A和B总是搞混”，即使没有完整错误定义，也标为 confusion_gap。",
            "学生虽然出现两个名词，但错误核心是其中一个概念的定义、作用层次、触发条件或工作机制理解错误时，标为 concept_gap。",
            "学生对单一概念的定义、增长关系、边界条件或核心原理理解错误时，标为 concept_gap。",
            "只有当错误来自更底层先修知识缺失时才标为 prerequisite_gap。",
            "只有轻微笔误、计算失误、表述瑕疵且核心思路正确时才标为 surface_error。",
            "correctness_label 取 correct/partial/incorrect/unknown；学生说不知道属于 incorrect。",
        ],
        "profile_field_rules": {
            "misconception": [
                "优先输出可复用的短标签，形式尽量像知识标签而不是解释句。",
                "当 weakness_type=confusion_gap 且两个概念明确时，优先写成“混淆A和B”或“A和B混淆”。",
                "当 weakness_type=concept_gap 且是复杂度/定义/原理误解时，优先写成“混淆复杂度增长关系”或“误解XXX定义/原理”。",
                "当 weakness_type=direct_gap 且学生明确表示不知道、忘了、不会时，优先写成“基础概念未激活”或“当前知识点未能作答”，不要扩展成长句。",
                "misconception 最好控制在 6-18 个汉字，不要复述完整题干。",
            ],
            "resource_preference": {
                "example_explanation": "学生提到喜欢例题、举例讲、通过题目讲解。",
                "visual_explanation": "学生提到喜欢图示、画图、示意图、可视化说明。",
                "textbook_page": "学生提到看教材页、课本原文、原书内容。",
                "step_by_step": "学生提到分步骤、一步一步、按过程拆解。",
            },
            "learning_pace": [
                "如果对话里出现“每天2小时”“每天能学2小时”“两周后复习”之类节奏/时间约束，优先原词抽取。",
                "不要把节奏字段改写成泛泛的“适中”“较快”之类标签，除非原话就是这种表达。",
            ],
            "learning_goal": [
                "如果问题或回答里有明确目标，如“准备408”“两周后复习运输层”“正确率提到80%”，应抽取为目标。",
                "如果只有求助或偏好，没有明确目标，就返回 null。",
            ],
        },
        "weakness_type_taxonomy": {
            "none": "回答正确，没有可记录误区。",
            "direct_gap": "当前知识点不会、忘记、缺少直接作答能力，但没有把两个知识点混淆。",
            "confusion_gap": "把两个或多个相近概念/方法/机制互换、混用或说反。",
            "concept_gap": "对概念含义、复杂度关系、条件、原理存在本质性误解。",
            "prerequisite_gap": "错误主要来自更前置知识缺失，而不是当前知识点本身或相近概念混淆。",
            "surface_error": "核心掌握基本正确，只是术语、符号、计算或表述层面的轻微错误。",
        },
        "classification_examples": [
            {
                "student_answer": "开放定址法是在原位置挂链表，链地址法是在表里继续找空位。",
                "correctness_label": "incorrect",
                "observed_correct": False,
                "weakness_type": "confusion_gap",
                "misconception": "混淆开放定址法和链地址法",
            },
            {
                "student_answer": "不知道，三次握手我忘了。",
                "correctness_label": "incorrect",
                "observed_correct": False,
                "weakness_type": "direct_gap",
                "misconception": "基础概念未激活",
            },
            {
                "student_answer": "O(nlogn) 一定比 O(n^2) 慢，因为 logn 比 n 大。",
                "correctness_label": "incorrect",
                "observed_correct": False,
                "weakness_type": "concept_gap",
                "misconception": "混淆复杂度增长关系",
            },
            {
                "student_answer": "先序第一个是根，在中序里划分左右子树，再递归。",
                "correctness_label": "correct",
                "observed_correct": True,
                "weakness_type": "none",
                "misconception": "",
            },
            {
                "question": "我准备考408，数据结构还可以，计网比较弱，喜欢例题讲解，每天能学2小时。先帮我看TCP拥塞控制。",
                "student_answer": "我不太懂拥塞窗口和接收窗口的区别，最好用图和例题讲。",
                "correctness_label": "incorrect",
                "observed_correct": False,
                "weakness_type": "confusion_gap",
                "misconception": "混淆拥塞窗口和接收窗口",
                "resource_preference": ["example_explanation", "visual_explanation"],
                "learning_goal": "准备408，先补TCP拥塞控制",
                "learning_pace": "每天能学2小时",
            },
            {
                "student_answer": "运输层里 TCP 连接管理和拥塞控制经常混。",
                "correctness_label": "incorrect",
                "observed_correct": False,
                "weakness_type": "confusion_gap",
                "misconception": "TCP连接管理和拥塞控制混淆",
            },
        ],
        "question": question,
        "student_answer": student_answer,
        "primary_weak_point": {
            "point_id": primary_weak_point.get("point_id"),
            "knowledge_point": primary_weak_point.get("knowledge_point"),
            "subject": primary_weak_point.get("subject"),
            "chapter": primary_weak_point.get("chapter"),
            "reason_type": primary_weak_point.get("reason_type"),
            "reason_summary": primary_weak_point.get("reason_summary"),
        },
        "candidate_profiles": [_profile_summary(item) for item in matched_profiles[:8]],
        "structured_diagnosis": {
            "weakness_type": structured_diagnosis.get("weakness_type"),
            "weakness_description": structured_diagnosis.get("weakness_description"),
            "primary_point_id": structured_diagnosis.get("primary_point_id"),
            "evidence_refs": (structured_diagnosis.get("evidence_refs") or [])[:8],
        },
        "evidence_pack": _evidence_summary(evidence_pack),
        "recent_student_state": {
            "top_weak_points": (recent_state.get("top_weak_points") or [])[:3],
            "recent_diagnoses": (recent_state.get("recent_diagnoses") or [])[:3],
        },
        "output_schema": {
            "knowledge_point": "string|null",
            "point_id": "string|null",
            "correctness_label": "correct|partial|incorrect|unknown",
            "observed_correct": "boolean",
            "weakness_type": "none|prerequisite_gap|confusion_gap|concept_gap|direct_gap|surface_error",
            "misconception": "string",
            "confidence": "0.0-1.0",
            "resource_preference": ["example_explanation|visual_explanation|textbook_page|step_by_step"],
            "learning_goal": "string|null",
            "learning_pace": "string|null",
            "evidence_refs": ["edge_id_or_node_id"],
        },
    }
    if is_xfyun_profile:
        user_payload["provider_notes"] = [
            "这是中文教育场景抽取任务，优先保证中文字段准确、简洁、可复用。",
            "如果无法确认某个画像字段，就返回 null 或空数组，不要为了凑完整而猜测。",
            "只在确有证据时输出 evidence_refs；没有可对齐证据可返回空数组。",
        ]
    return {
        "model": runtime.get("model"),
        "temperature": 0.0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
    }


def _evidence_summary(evidence_pack: dict[str, Any]) -> dict[str, Any]:
    return {
        "focus_point_label": evidence_pack.get("focus_point_label"),
        "node_count": evidence_pack.get("node_count"),
        "edge_count": evidence_pack.get("edge_count"),
        "nodes": [
            {
                "node_id": item.get("node_id"),
                "node_type": item.get("node_type"),
                "label": item.get("label"),
                "point_id": item.get("point_id"),
                "pdf_page": item.get("pdf_page"),
                "book_id": item.get("book_id"),
            }
            for item in (evidence_pack.get("nodes") or [])[:8]
        ],
        "edges": [
            {
                "edge_id": item.get("edge_id"),
                "edge_type": item.get("edge_type"),
                "label": item.get("label"),
                "score": item.get("score"),
                "node_ids": (item.get("node_ids") or [])[:6],
            }
            for item in (evidence_pack.get("edges") or [])[:6]
        ],
        "page_evidence": [
            {
                "book_title": item.get("book_title"),
                "pdf_page": item.get("pdf_page"),
                "source_label": item.get("source_label"),
            }
            for item in (evidence_pack.get("page_evidence") or [])[:3]
        ],
        "visual_supports": [
            {
                "node_id": item.get("node_id"),
                "label": item.get("label"),
                "block_type": item.get("block_type"),
            }
            for item in (evidence_pack.get("visual_supports") or [])[:3]
        ],
    }


def _extract_json_object(text: str) -> dict[str, Any] | None:
    raw = str(text or "").strip()
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start >= 0 and end > start:
            try:
                parsed = json.loads(raw[start : end + 1])
                return parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                return None
    return None


def _normalize_diagnosis(payload: dict[str, Any] | None, evidence_pack: dict[str, Any]) -> dict[str, Any] | None:
    if not payload:
        return None
    allowed = {"prerequisite_gap", "confusion_gap", "concept_gap", "direct_gap", "surface_error"}
    weakness_type = str(payload.get("weakness_type") or "").strip()
    if weakness_type not in allowed:
        return None
    evidence_refs = [str(item) for item in (payload.get("evidence_refs") or []) if str(item).strip()]
    valid_refs = {
        str(item.get("edge_id") or "")
        for item in (evidence_pack.get("edges") or [])
        if str(item.get("edge_id") or "").strip()
    }
    valid_refs.update(
        str(item.get("node_id") or "")
        for item in (evidence_pack.get("nodes") or [])
        if str(item.get("node_id") or "").strip()
    )
    grounded_refs = [item for item in evidence_refs if item in valid_refs][:8]
    confidence = max(0.0, min(1.0, float(payload.get("confidence") or 0.0)))
    return {
        "weakness_type": weakness_type,
        "weakness_description": str(payload.get("weakness_description") or "").strip(),
        "primary_point_id": _nullable_text(payload.get("primary_point_id")),
        "secondary_point_ids": [str(item) for item in (payload.get("secondary_point_ids") or []) if str(item).strip()][:3],
        "error_pattern_id": _nullable_text(payload.get("error_pattern_id")),
        "followup_question": str(payload.get("followup_question") or "").strip(),
        "confidence": round(confidence, 4),
        "reasoning": str(payload.get("reasoning") or "").strip(),
        "evidence_refs": grounded_refs,
    }


def _normalize_dialogue_evidence(
    payload: dict[str, Any] | None,
    primary_weak_point: dict[str, Any],
    structured_diagnosis: dict[str, Any],
    evidence_pack: dict[str, Any],
    matched_profiles: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    if not payload:
        return None
    correctness_allowed = {"correct", "partial", "incorrect", "unknown"}
    weakness_allowed = {"none", "prerequisite_gap", "confusion_gap", "concept_gap", "direct_gap", "surface_error"}
    correctness_label = str(payload.get("correctness_label") or "").strip()
    weakness_type = str(payload.get("weakness_type") or "").strip()
    if correctness_label not in correctness_allowed or weakness_type not in weakness_allowed:
        return None
    observed_correct = payload.get("observed_correct")
    if not isinstance(observed_correct, bool):
        return None
    evidence_refs = [str(item) for item in (payload.get("evidence_refs") or []) if str(item).strip()]
    valid_refs = {
        str(item.get("edge_id") or "")
        for item in (evidence_pack.get("edges") or [])
        if str(item.get("edge_id") or "").strip()
    }
    valid_refs.update(
        str(item.get("node_id") or "")
        for item in (evidence_pack.get("nodes") or [])
        if str(item.get("node_id") or "").strip()
    )
    grounded_refs = [item for item in evidence_refs if item in valid_refs][:8]
    try:
        confidence = max(0.0, min(1.0, float(payload.get("confidence") or 0.0)))
    except (TypeError, ValueError):
        return None
    candidate_profiles = list(matched_profiles or [])
    point_lookup = _dialogue_point_lookup(primary_weak_point, evidence_pack, candidate_profiles)
    requested_point_id = _nullable_text(payload.get("point_id")) or _nullable_text(structured_diagnosis.get("primary_point_id")) or _nullable_text(primary_weak_point.get("point_id"))
    requested_knowledge_point = _nullable_text(payload.get("knowledge_point")) or _nullable_text(primary_weak_point.get("knowledge_point"))
    point_id, knowledge_point, subject, chapter = _resolve_dialogue_point(
        requested_point_id=requested_point_id,
        requested_knowledge_point=requested_knowledge_point,
        primary_weak_point=primary_weak_point,
        point_lookup=point_lookup,
    )
    return {
        "schema": "dialogue_evidence.v1",
        "agent": "DialogueEvidenceExtractor",
        "mode": "llm_only",
        "knowledge_point": knowledge_point,
        "point_id": point_id,
        "subject": subject,
        "chapter": chapter,
        "correctness_label": correctness_label,
        "observed_correct": observed_correct,
        "weakness_type": weakness_type,
        "misconception": str(payload.get("misconception") or "").strip(),
        "confidence": round(confidence, 4),
        "resource_preference": [
            str(item)
            for item in (payload.get("resource_preference") or [])
            if str(item).strip()
        ][:6],
        "learning_goal": _nullable_text(payload.get("learning_goal")),
        "learning_pace": _nullable_text(payload.get("learning_pace")),
        "evidence_refs": grounded_refs,
    }


def _dialogue_point_lookup(
    primary_weak_point: dict[str, Any],
    evidence_pack: dict[str, Any],
    matched_profiles: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    for item in matched_profiles:
        point_id = _nullable_text(item.get("point_id"))
        if point_id:
            lookup[point_id] = {
                "point_id": point_id,
                "knowledge_point": _nullable_text(item.get("knowledge_point")),
                "subject": item.get("subject"),
                "chapter": item.get("chapter"),
            }
    for node in evidence_pack.get("nodes") or []:
        point_id = _nullable_text(node.get("point_id"))
        if point_id and point_id not in lookup:
            lookup[point_id] = {
                "point_id": point_id,
                "knowledge_point": _nullable_text(node.get("label")),
                "subject": None,
                "chapter": None,
            }
    primary_id = _nullable_text(primary_weak_point.get("point_id"))
    if primary_id and primary_id not in lookup:
        lookup[primary_id] = {
            "point_id": primary_id,
            "knowledge_point": _nullable_text(primary_weak_point.get("knowledge_point")),
            "subject": primary_weak_point.get("subject"),
            "chapter": primary_weak_point.get("chapter"),
        }
    return lookup


def _resolve_dialogue_point(
    *,
    requested_point_id: str | None,
    requested_knowledge_point: str | None,
    primary_weak_point: dict[str, Any],
    point_lookup: dict[str, dict[str, Any]],
) -> tuple[str | None, str | None, Any, Any]:
    if requested_point_id and requested_point_id in point_lookup:
        point = point_lookup[requested_point_id]
        return (
            point.get("point_id"),
            point.get("knowledge_point") or requested_knowledge_point,
            point.get("subject") or primary_weak_point.get("subject"),
            point.get("chapter") or primary_weak_point.get("chapter"),
        )
    requested_name = _compact_text(requested_knowledge_point)
    for point in point_lookup.values():
        if requested_name and _compact_text(point.get("knowledge_point")) == requested_name:
            return (
                point.get("point_id"),
                point.get("knowledge_point") or requested_knowledge_point,
                point.get("subject") or primary_weak_point.get("subject"),
                point.get("chapter") or primary_weak_point.get("chapter"),
            )
    return (
        _nullable_text(primary_weak_point.get("point_id")),
        _nullable_text(primary_weak_point.get("knowledge_point")),
        primary_weak_point.get("subject"),
        primary_weak_point.get("chapter"),
    )


def _compact_text(value: object) -> str:
    return str(value or "").replace(" ", "").replace("_", "").replace("/", "").lower()


def _nullable_text(value: object) -> str | None:
    text = str(value or "").strip()
    return text or None


def _mask_secret(secret: str) -> str | None:
    raw = str(secret or "").strip()
    if not raw:
        return None
    if len(raw) <= 8:
        return "*" * len(raw)
    return f"{raw[:4]}***{raw[-4:]}"

