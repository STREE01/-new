from __future__ import annotations

from typing import Any

from .critic_agent import build_critic_summary, build_resource_recommendation
from .practice_agent import build_question_recommendations


def build_retriever_agent_payload(
    kb: Any,
    query: str,
    retrieval_mode: str = "hybrid",
    rerank: bool = False,
    chunk_limit: int = 6,
    profile_limit: int = 4,
) -> dict[str, Any]:
    query = str(query or "").strip()
    chunk_results = kb.search(query, limit=max(1, int(chunk_limit or 6)), retrieval_mode=retrieval_mode, rerank=rerank)
    profile_results = kb.match_profiles(query, limit=max(1, int(profile_limit or 4)), retrieval_mode=retrieval_mode, rerank=rerank)
    mode = str(retrieval_mode or "").strip().lower()
    if mode == "hypergraph":
        subgraph_summary = kb.hypergraph_search(
            query=query,
            limit=max(1, min(int(profile_limit or 4), 8)),
            rerank=rerank,
            expand=True,
        )
    else:
        subgraph_summary = kb._fallback_hypergraph_summary(
            query=query,
            matched_profiles=profile_results,
            evidence=chunk_results,
            fallback_reason="orchestrator_fast_path",
            effective_mode="orchestrator_profile_fallback",
        )
    return {
        "agent": "RetrieverAgent",
        "query": query,
        "retrieval_mode": retrieval_mode,
        "rerank": bool(rerank),
        "chunk_results": chunk_results,
        "profile_results": profile_results,
        "subgraph_summary": subgraph_summary,
        "runtime": {
            "embedding": kb._embedding_runtime_status(),
            "reranker": kb._reranker_runtime_status(),
            "llm": kb._llm_runtime_status(),
            "hypergraph": kb.hypergraph_stats(),
        },
    }


def build_diagnosis_agent_payload(
    kb: Any,
    question: str,
    student_answer: str,
    retrieval_mode: str = "hybrid",
    rerank: bool = False,
    track: bool = True,
) -> dict[str, Any]:
    result = kb.diagnose(
        question=question,
        student_answer=student_answer,
        track=track,
        retrieval_mode=retrieval_mode,
        rerank=rerank,
    )
    result["agent"] = "DiagnosisAgent"
    return result


def build_planner_agent_payload(kb: Any, weak_point: str, limit: int = 1) -> dict[str, Any]:
    result = kb.remedy_path(weak_point=weak_point, limit=limit)
    result["agent"] = "PlannerAgent"
    graph_path = result.get("graph_path") or []
    topo = result.get("topological_order") or []
    result["planner_summary"] = {
        "target_point": weak_point or None,
        "learning_order": [str(item.get("knowledge_point") or item.get("point_id") or "") for item in topo[:6]],
        "shared_prerequisites": [str(item.get("knowledge_point") or "") for item in graph_path[:3]],
        "high_priority_foundations": [
            str(item.get("knowledge_point") or "")
            for item in sorted(graph_path, key=lambda item: float(item.get("pagerank_score") or 0.0), reverse=True)[:3]
        ],
        "same_community_support_points": [
            str(item.get("knowledge_point") or "")
            for item in graph_path
            if str(item.get("community_label") or "").strip()
        ][:3],
        "prerequisite_coverage": result.get("prerequisite_coverage"),
        "prerequisite_coverage_label": result.get("prerequisite_coverage_label"),
        "estimated_step_count": len(result.get("recovery_path") or []),
    }
    return result


def build_evaluator_agent_payload(
    kb: Any,
    primary_weak_point: dict[str, Any] | None,
    matched_profiles: list[dict[str, Any]],
    recovery_plan: list[str],
    followup_question: str,
) -> dict[str, Any]:
    result = kb._evaluate_diagnosis_quality(
        primary_weak_point=primary_weak_point,
        matched_profiles=matched_profiles,
        recovery_plan=recovery_plan,
        followup_question=followup_question,
    )
    result["agent"] = "EvaluatorAgent"
    return result


def build_learning_cycle_workflow(
    kb: Any,
    question: str,
    student_answer: str,
    weak_point: str = "",
    retrieval_mode: str = "hybrid",
    rerank: bool = False,
    track: bool = True,
) -> dict[str, Any]:
    combined_query = " ".join(
        part
        for part in [str(question or "").strip(), str(student_answer or "").strip(), str(weak_point or "").strip()]
        if part
    )
    retriever = build_retriever_agent_payload(
        kb,
        query=combined_query,
        retrieval_mode=retrieval_mode,
        rerank=rerank,
        chunk_limit=6,
        profile_limit=4,
    )
    diagnosis = build_diagnosis_agent_payload(
        kb,
        question=question,
        student_answer=student_answer,
        retrieval_mode=retrieval_mode,
        rerank=rerank,
        track=track,
    )
    target_weak_point = str(weak_point or ((diagnosis.get("primary_weak_point") or {}).get("knowledge_point")) or "").strip()
    if target_weak_point:
        planner = build_planner_agent_payload(kb, target_weak_point, limit=1)
        recommendations = build_question_recommendations(kb, weak_point=target_weak_point, limit=5)
    else:
        planner = {
            "agent": "PlannerAgent",
            "weak_point": target_weak_point,
            "matched_profiles": [],
            "recovery_path": [],
            "message": "No stable weak point available for planning yet.",
            "remedy_mode": "not_available",
        }
        recommendations = {
            "weak_point": None,
            "focus_source": "not_available",
            "focus_points": [],
            "item_count": 0,
            "irt_mode": "bootstrap_1pl_heuristic",
            "zpd_mode": "expected_correct_band",
            "zpd_range": [0.35, 0.75],
            "zpd_candidate_count": 0,
            "zpd_item_count": 0,
            "zpd_coverage_ratio": 0.0,
            "note": "Question recommendation waits for a stable weak point.",
            "items": [],
        }
    evaluator = build_evaluator_agent_payload(
        kb,
        primary_weak_point=diagnosis.get("primary_weak_point"),
        matched_profiles=diagnosis.get("matched_profiles") or [],
        recovery_plan=diagnosis.get("next_action") or [],
        followup_question=str(diagnosis.get("followup_question") or ""),
    )
    critic = diagnosis.get("critic") or build_critic_summary(diagnosis)
    resource_bundle = build_resource_recommendation(
        diagnosis,
        planner_summary=planner.get("planner_summary") or diagnosis.get("planner_summary") or {},
        recommendations=recommendations,
        critic=critic,
    )
    diagnosis["critic"] = critic
    diagnosis["critic_summary"] = critic
    diagnosis["multimodal_learning_resource"] = resource_bundle
    return {
        "agent": "Orchestrator",
        "workflow_version": "openmaic-lite-v1",
        "input": {
            "question": question,
            "student_answer": student_answer,
            "weak_point": weak_point,
            "retrieval_mode": retrieval_mode,
            "rerank": bool(rerank),
            "track": bool(track),
        },
        "activated_agents": [
            "RetrieverAgent",
            "DiagnosisAgent",
            "CriticAgent",
            "LearnerProfileMemoryAgent",
            "PlannerAgent",
            "EvaluatorAgent",
            "ResourceRecommendationAgent",
        ],
        "retriever": retriever,
        "diagnosis": diagnosis,
        "learner_profile_memory": diagnosis.get("learner_profile_memory") or kb.learner_profile_memory(limit=6),
        "planner": planner,
        "critic": critic,
        "evaluator": evaluator,
        "recommendations": recommendations,
        "multimodal_learning_resource": resource_bundle,
        "subgraph_summary": {
            "effective_mode": ((retriever.get("subgraph_summary") or {}).get("effective_mode")),
            "node_count": (((retriever.get("subgraph_summary") or {}).get("subgraph") or {}).get("node_count")),
            "edge_count": (((retriever.get("subgraph_summary") or {}).get("subgraph") or {}).get("edge_count")),
            "focus_point": (((retriever.get("subgraph_summary") or {}).get("subgraph") or {}).get("focus_point_label")),
        },
        "diagnosis_summary": {
            "effective_mode": diagnosis.get("effective_mode"),
            "weakness_type": ((diagnosis.get("structured_diagnosis") or {}).get("weakness_type")),
            "confidence": ((diagnosis.get("structured_diagnosis") or {}).get("confidence")),
            "llm_used": diagnosis.get("llm_used"),
            "critic_verdict": critic.get("critic_verdict"),
        },
        "plan_summary": planner.get("planner_summary") or {},
        "evaluation_summary": evaluator,
        "system_summary": {
            "resolved_weak_point": target_weak_point or None,
            "retrieval_mode_effective": diagnosis.get("effective_mode") or diagnosis.get("retrieval_mode"),
            "diagnosis_mode": diagnosis.get("diagnosis_mode"),
            "query_route": diagnosis.get("query_route"),
            "llm_participation_mode": diagnosis.get("llm_participation_mode"),
            "remedy_mode": planner.get("remedy_mode"),
            "prerequisite_coverage": ((planner.get("planner_summary") or {}).get("prerequisite_coverage")),
            "evaluation_framework": evaluator.get("framework"),
            "recommendation_mode": recommendations.get("irt_mode"),
            "resource_generation_mode": resource_bundle.get("resource_generation_mode"),
            "critic_verdict": critic.get("critic_verdict"),
            "zpd_coverage_ratio": recommendations.get("zpd_coverage_ratio"),
        },
    }
