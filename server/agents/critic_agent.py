from __future__ import annotations

from typing import Any


def build_critic_summary(diagnosis: dict[str, Any]) -> dict[str, Any]:
    structured = diagnosis.get("structured_diagnosis") or diagnosis.get("diagnosis") or {}
    evidence_pack = diagnosis.get("evidence_pack") or {}
    evidence_refs = [str(item) for item in (structured.get("evidence_refs") or []) if str(item).strip()]
    edge_refs = {
        str(item.get("edge_id") or "")
        for item in (evidence_pack.get("edges") or [])
        if str(item.get("edge_id") or "").strip()
    }
    node_refs = {
        str(item.get("node_id") or "")
        for item in (evidence_pack.get("nodes") or [])
        if str(item.get("node_id") or "").strip()
    }
    page_unit_refs = {
        str(item.get("unit_id") or "")
        for item in (diagnosis.get("page_evidence_units") or evidence_pack.get("page_evidence_units") or [])
        if str(item.get("unit_id") or "").strip()
    }
    valid_refs = edge_refs | node_refs | page_unit_refs
    grounded_refs = [item for item in evidence_refs if item in valid_refs]
    missing_refs = [item for item in evidence_refs if item not in valid_refs]

    primary_point_id = str(structured.get("primary_point_id") or "")
    subgraph_point_ids = {
        str(item.get("point_id") or "")
        for item in (evidence_pack.get("nodes") or [])
        if str(item.get("point_id") or "").strip()
    }
    primary_point_grounded = not primary_point_id or primary_point_id in subgraph_point_ids

    weakness_type = str(structured.get("weakness_type") or "")
    query_route = str(diagnosis.get("query_route") or evidence_pack.get("query_route") or "")
    if weakness_type == "confusion_gap":
        aligned_routes = {"error", "visual"}
    elif weakness_type == "concept_gap":
        aligned_routes = {"concept", "visual"}
    elif weakness_type == "prerequisite_gap":
        aligned_routes = {"concept", "error", "visual"}
    else:
        aligned_routes = {"concept", "error", "visual", "hybrid", ""}
    route_alignment = (not query_route) or query_route in aligned_routes

    unsupported_claims: list[str] = []
    if missing_refs:
        unsupported_claims.append("evidence_refs_missing")
    if not primary_point_grounded:
        unsupported_claims.append("primary_point_not_grounded")
    if not route_alignment:
        unsupported_claims.append("route_misaligned")

    if evidence_refs and not grounded_refs:
        verdict = "unsupported"
    elif unsupported_claims:
        verdict = "partially_grounded"
    else:
        verdict = "grounded"

    integrity = round(len(grounded_refs) / max(1, len(evidence_refs)), 4) if evidence_refs else 1.0
    summary_parts = [
        f"evidence refs {len(grounded_refs)}/{len(evidence_refs) if evidence_refs else 0}",
        f"primary {'ok' if primary_point_grounded else 'missing'}",
        f"route {'aligned' if route_alignment else 'misaligned'}",
    ]
    return {
        "agent": "CriticAgent",
        "grounded": verdict == "grounded",
        "critic_verdict": verdict,
        "critic_summary": "; ".join(summary_parts),
        "evidence_ref_integrity": integrity,
        "grounded_evidence_refs": grounded_refs,
        "missing_evidence_refs": missing_refs,
        "unsupported_claims": unsupported_claims,
        "primary_point_grounded": primary_point_grounded,
        "route_alignment": route_alignment,
        "checked_route": query_route or None,
        "checked_weakness_type": weakness_type or None,
    }


def build_resource_recommendation(
    diagnosis: dict[str, Any],
    planner_summary: dict[str, Any] | None = None,
    recommendations: dict[str, Any] | None = None,
    critic: dict[str, Any] | None = None,
) -> dict[str, Any]:
    planner_summary = planner_summary or {}
    recommendations = recommendations or {}
    critic = critic or {}
    evidence_pack = diagnosis.get("evidence_pack") or {}
    page_units = diagnosis.get("page_evidence_units") or evidence_pack.get("page_evidence_units") or []
    page_evidence = evidence_pack.get("page_evidence") or []
    visual_supports = evidence_pack.get("visual_supports") or []
    visual_assets = evidence_pack.get("visual_assets") or []
    formula_assets = evidence_pack.get("formula_assets") or []
    weakness_type = str((diagnosis.get("structured_diagnosis") or {}).get("weakness_type") or "")

    if weakness_type == "confusion_gap":
        strategy = "contrastive_disambiguation"
        controls = ["signaling", "contrastive_pairing", "segmenting", "modality_balance"]
    elif weakness_type == "prerequisite_gap":
        strategy = "foundation_first"
        controls = ["worked_example_first", "segmenting", "pretraining", "modality_balance"]
    elif weakness_type == "concept_gap":
        strategy = "definition_then_example"
        controls = ["signaling", "segmenting", "example_variation", "modality_balance"]
    else:
        strategy = "worked_example_bootstrap"
        controls = ["worked_example_first", "segmenting", "signaling", "modality_balance"]

    modalities = ["textbook_page", "step_by_step", "zpd_practice"]
    if visual_supports or visual_assets:
        modalities.insert(1, "visual_explanation")

    resource_cards: list[dict[str, Any]] = []
    for item in page_units[:2]:
        resource_cards.append(
            {
                "card_type": "page_anchor",
                "title": item.get("title") or f"教材证据页 {item.get('pdf_page') or '-'}",
                "description": f"{item.get('book_id') or '教材'} / page {item.get('pdf_page') or '-'} / {item.get('chain_type') or 'page_unit'}",
                "evidence_ref": item.get("unit_id"),
            }
        )
    for item in visual_supports[:2]:
        resource_cards.append(
            {
                "card_type": "visual_support",
                "title": item.get("label") or "图示支撑",
                "description": str(item.get("caption") or item.get("text") or "")[:120],
                "evidence_ref": item.get("asset_id") or item.get("block_id"),
            }
        )
    for item in formula_assets[:1]:
        resource_cards.append(
            {
                "card_type": "formula_anchor",
                "title": item.get("label") or "公式锚点",
                "description": str(item.get("formula") or item.get("text") or "")[:120],
                "evidence_ref": item.get("asset_id") or item.get("block_id"),
            }
        )
    if planner_summary.get("learning_order"):
        resource_cards.append(
            {
                "card_type": "learning_order",
                "title": "双图路径顺序",
                "description": " -> ".join([str(item) for item in (planner_summary.get("learning_order") or [])[:4]]),
                "evidence_ref": None,
            }
        )
    if recommendations.get("items"):
        top_item = recommendations["items"][0]
        resource_cards.append(
            {
                "card_type": "zpd_practice",
                "title": "最近区练习",
                "description": str(top_item.get("stem") or "")[:120],
                "evidence_ref": top_item.get("item_id"),
            }
        )

    return {
        "agent": "ResourceRecommendationAgent",
        "resource_generation_mode": "heuristic_multimodal_scaffold_v1",
        "scaffold_strategy": strategy,
        "recommended_modalities": modalities,
        "cognitive_load_controls": controls,
        "paper_grounding_status": "critic_and_scaffolding_grounded_clt_partial",
        "research_basis": {
            "critic_agent": "downloaded_and_text_extracted",
            "zpd_scaffolding_review": "downloaded_and_text_extracted",
            "clt_multimedia_learning": "metadata_only_fulltext_blocked",
        },
        "disclosure": (
            "Critic 校验逻辑与脚手架综述已有全文抽取依据；当前多模态资源控制仍是启发式 CLT "
            "脚手架，不宣称完成了 CLT 全文复现。"
        ),
        "resource_cards": resource_cards[:6],
        "available_evidence": {
            "page_unit_count": len(page_units),
            "page_evidence_count": len(page_evidence),
            "visual_support_count": len(visual_supports),
            "visual_asset_count": len(visual_assets),
            "formula_asset_count": len(formula_assets),
        },
        "critic_gate": {
            "critic_verdict": critic.get("critic_verdict"),
            "grounded": critic.get("grounded"),
        },
    }
