from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from typing import Any

try:
    from .llm_runtime import llm_runtime_status as base_llm_runtime_status
except ImportError:  # pragma: no cover - direct script execution fallback
    from llm_runtime import llm_runtime_status as base_llm_runtime_status  # type: ignore[no-redef]


def llm_runtime_status(kb) -> dict[str, Any]:
    return base_llm_runtime_status("diagnosis")


def build_hypergraph_runtime(kb) -> None:
    kb.hyper_nodes = []
    kb.hyper_edges = []
    kb.hyper_nodes_by_id = {}
    kb.hyper_edges_by_id = {}
    kb.hyper_node_ids_by_type = defaultdict(list)
    kb.hyper_edge_ids_by_type = defaultdict(list)
    kb.hyper_adjacent_edge_ids = defaultdict(list)

    error_nodes: dict[str, dict[str, Any]] = {}
    page_nodes: dict[tuple[str, int], dict[str, Any]] = {}
    figure_nodes: dict[str, dict[str, Any]] = {}
    figure_asset_nodes: dict[str, dict[str, Any]] = {}
    formula_asset_nodes: dict[str, dict[str, Any]] = {}

    for profile in kb.point_profiles:
        point_id = str(profile.get("point_id") or "").strip()
        if not point_id:
            continue
        point_label = str(profile.get("knowledge_point") or point_id)
        point_node = {
            "node_id": f"kp::{point_id}",
            "node_type": "KnowledgePoint",
            "point_id": point_id,
            "label": point_label,
            "subject": str(profile.get("subject") or ""),
            "chapter": str(profile.get("chapter") or ""),
            "review_status": str(profile.get("review_status") or "unknown"),
            "content": " ".join(
                [
                    point_label,
                    str(profile.get("diagnostic_summary") or ""),
                    " ".join(profile.get("practice_focus") or []),
                ]
            ).strip(),
        }
        kb._register_hyper_node(point_node)

        for idx, mistake in enumerate(profile.get("common_mistakes") or [], start=1):
            error_id = f"err::{point_id}::{idx}"
            error_nodes[error_id] = {
                "node_id": error_id,
                "node_type": "ErrorPattern",
                "error_pattern_id": error_id,
                "point_id": point_id,
                "label": str(mistake or f"{point_label} 常见错误 {idx}"),
                "subject": str(profile.get("subject") or ""),
                "chapter": str(profile.get("chapter") or ""),
                "content": str(mistake or ""),
            }

    for node in error_nodes.values():
        kb._register_hyper_node(node)

    for chunk in kb.chunks:
        chunk_id = str(chunk.get("chunk_id") or "").strip()
        book_id = str(chunk.get("book_id") or "").strip()
        pdf_page = int(chunk.get("pdf_page") or 0)
        if not chunk_id or not book_id or not pdf_page:
            continue
        kb._register_hyper_node(
            {
                "node_id": f"chunk::{chunk_id}",
                "node_type": "TextChunk",
                "chunk_id": chunk_id,
                "book_id": book_id,
                "pdf_page": pdf_page,
                "label": chunk_id,
                "content": str(chunk.get("text") or ""),
            }
        )

        page_key = (book_id, pdf_page)
        if page_key not in page_nodes:
            book_title = str((kb.books.get(book_id) or {}).get("title") or book_id)
            page_nodes[page_key] = {
                "node_id": f"page::{book_id}::{pdf_page}",
                "node_type": "Page",
                "page_id": f"{book_id}:{pdf_page}",
                "book_id": book_id,
                "pdf_page": pdf_page,
                "label": f"{book_title} 第 {pdf_page} 页",
                "content": f"{book_title} 第 {pdf_page} 页",
            }
        kb._register_hyper_node(page_nodes[page_key])

    for (book_id, pdf_page), blocks in kb.layout_by_page.items():
        page_node_id = f"page::{book_id}::{pdf_page}"
        for idx, block in enumerate(blocks, start=1):
            block_type = str(block.get("type") or "")
            text = str(block.get("text") or "").strip()
            bbox = block.get("bbox")
            if block_type == "text" and len(text) >= 36:
                continue
            if block_type not in {"text", "image", "table", "formula"}:
                continue
            figure_id = f"fig::{book_id}::{pdf_page}::{idx}"
            figure_node = {
                "node_id": figure_id,
                "node_type": "FigureBlock",
                "figure_id": figure_id,
                "book_id": book_id,
                "pdf_page": pdf_page,
                "page_node_id": page_node_id,
                "block_type": block_type or "text",
                "bbox": bbox,
                "label": text[:48] or f"{block_type or 'figure'} {idx}",
                "content": text,
            }
            figure_nodes[figure_id] = figure_node
            kb._register_hyper_node(figure_node)

    for item in kb.figure_assets:
        visual_id = str(item.get("visual_id") or item.get("image_id") or "").strip()
        book_id = str(item.get("book_id") or "").strip()
        pdf_page = int(item.get("pdf_page") or 0)
        if not visual_id or not book_id or not pdf_page:
            continue
        caption = str(item.get("caption") or "").strip()
        section_title = str(item.get("section_title") or "").strip()
        chapter_title = str(item.get("chapter_title") or "").strip()
        figure_asset_nodes[visual_id] = {
            "node_id": f"visual_asset::{visual_id}",
            "node_type": "FigureAsset",
            "visual_id": visual_id,
            "book_id": book_id,
            "pdf_page": pdf_page,
            "page_node_id": f"page::{book_id}::{pdf_page}",
            "label": caption[:72] or visual_id,
            "caption": caption,
            "section_title": section_title,
            "chapter": chapter_title,
            "asset_path": str(item.get("path") or ""),
            "asset_url": kb._asset_url(book_id, str(item.get("path") or "")) if str(item.get("path") or "").strip() else None,
            "bbox": item.get("bbox"),
            "content": " ".join(
                part for part in [caption, section_title, chapter_title, str(item.get("source") or "")] if part
            ).strip(),
        }

    for node in figure_asset_nodes.values():
        kb._register_hyper_node(node)

    for item in kb.formula_assets:
        formula_id = str(item.get("formula_id") or "").strip()
        book_id = str(item.get("book_id") or "").strip()
        pdf_page = int(item.get("pdf_page") or 0)
        if not formula_id or not book_id or not pdf_page:
            continue
        latex = str(item.get("latex") or "").strip()
        caption = str(item.get("caption") or "").strip()
        section_title = str(item.get("section_title") or "").strip()
        chapter_title = str(item.get("chapter_title") or "").strip()
        search_text = kb._formula_asset_search_text(item)
        formula_asset_nodes[formula_id] = {
            "node_id": f"formula_asset::{formula_id}",
            "node_type": "FormulaAsset",
            "formula_id": formula_id,
            "book_id": book_id,
            "pdf_page": pdf_page,
            "page_node_id": f"page::{book_id}::{pdf_page}",
            "label": caption[:72] or latex[:72] or formula_id,
            "caption": caption,
            "latex": latex,
            "section_title": section_title,
            "chapter": chapter_title,
            "bbox": item.get("bbox"),
            "search_text": search_text,
            "content": " ".join(
                part for part in [search_text, str(item.get("source") or "")] if part
            ).strip(),
        }

    for node in formula_asset_nodes.values():
        kb._register_hyper_node(node)

    for item in kb.question_items:
        question_id = str(item.get("question_id") or "").strip()
        if not question_id:
            continue
        options = item.get("options") or {}
        option_text = " ".join(f"{key}:{value}" for key, value in options.items()) if isinstance(options, dict) else ""
        kb._register_hyper_node(
            {
                "node_id": f"question::{question_id}",
                "node_type": "Question",
                "question_id": question_id,
                "subject": str(item.get("subject") or ""),
                "quality_status": str(item.get("question_quality_status") or ""),
                "label": str(item.get("stem") or "")[:48] or question_id,
                "content": " ".join([str(item.get("stem") or ""), option_text]).strip(),
            }
        )

    kb._build_hypergraph_edges(
        figure_nodes=figure_nodes,
        figure_asset_nodes=figure_asset_nodes,
        formula_asset_nodes=formula_asset_nodes,
    )
    kb._persist_hypergraph_artifacts()


def hypergraph_stats(kb) -> dict[str, Any]:
    return deepcopy(kb._hypergraph_runtime)


def fuse_hypergraph_node_candidates(kb, ranked_nodes: list[dict[str, Any]], route_meta: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    per_type_limit = getattr(kb, "HYPER_MODALITY_PER_TYPE_LIMIT", 16)
    weights = route_meta.get("modality_weights") or {}
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in ranked_nodes:
        by_type[str(item.get("node_type") or "Unknown")].append(item)

    fused: list[dict[str, Any]] = []
    for node_type, items in by_type.items():
        for rank, item in enumerate(items[:per_type_limit], start=1):
            payload = dict(item)
            route_weight = float(weights.get(node_type, 0.5))
            payload["route_weight"] = round(route_weight, 4)
            base_score = float(item.get("score") or 0.0)
            payload["fused_score"] = round(base_score * route_weight + route_weight * (1.0 / (60 + rank)), 6)
            fused.append(payload)

    return rank_route_nodes(kb, fused, route_meta, limit)


def _route_default_weights(route: str) -> dict[str, float]:
    weights = {
        "KnowledgePoint": 1.0,
        "Question": 0.85,
        "TextChunk": 0.95,
        "FigureBlock": 0.45,
        "FigureAsset": 0.6,
        "FormulaAsset": 0.5,
        "ErrorPattern": 0.35,
    }
    if route == "visual":
        weights.update(
            {
                "FigureAsset": 3.0,
                "FigureBlock": 1.0,
                "KnowledgePoint": 0.9,
                "TextChunk": 0.5,
                "Question": 0.25,
                "FormulaAsset": 0.25,
                "ErrorPattern": 0.2,
            }
        )
    elif route == "formula":
        weights.update({"FormulaAsset": 1.35, "TextChunk": 0.8, "Question": 0.55, "FigureAsset": 0.45})
    elif route == "error":
        weights.update(
            {
                "KnowledgePoint": 2.4,
                "ErrorPattern": 1.9,
                "Question": 0.75,
                "TextChunk": 0.55,
                "FigureAsset": 0.2,
                "FigureBlock": 0.2,
                "FormulaAsset": 0.25,
            }
        )
    elif route == "question":
        weights.update({"Question": 1.25, "KnowledgePoint": 0.95, "TextChunk": 0.8, "FigureAsset": 0.5, "FormulaAsset": 0.5})
    return weights


def _apply_preference_bias(weights: dict[str, float], preference_bias: str | None, route: str) -> dict[str, float]:
    updated = dict(weights)
    bias = str(preference_bias or "").strip().lower()
    if bias == "visual":
        updated["FigureAsset"] = max(float(updated.get("FigureAsset", 0.0)), 3.0 if route == "visual" else 1.2)
        updated["FigureBlock"] = max(float(updated.get("FigureBlock", 0.0)), 1.0 if route == "visual" else 0.6)
    elif bias == "concept":
        updated["KnowledgePoint"] = max(float(updated.get("KnowledgePoint", 0.0)), 1.2)
        updated["TextChunk"] = max(float(updated.get("TextChunk", 0.0)), 1.1)
    elif bias == "error":
        updated["ErrorPattern"] = max(float(updated.get("ErrorPattern", 0.0)), 1.9 if route == "error" else 0.85)
        updated["Question"] = max(float(updated.get("Question", 0.0)), 0.85)
    return updated


def route_hypergraph_query(
    kb,
    query: str,
    route_override: str | None = None,
    preference_bias: str | None = None,
    route_reason: str | None = None,
) -> dict[str, Any]:
    text = str(query or "").strip()
    lowered = text.lower()
    route = "concept"
    weights = _route_default_weights(route)

    if any(token in text for token in ["图", "图示", "流程图", "结构图", "示意图", "图片", "图解", "画出", "示意", "拓扑", "时序图"]) or any(
        token in lowered for token in ["figure", "image", "diagram", "visual"]
    ):
        route = "visual"
        weights = _route_default_weights(route)
    elif any(token in text for token in ["公式", "定理", "复杂度", "推导", "证明", "时延", "带宽", "RTT", "CRC", "ASL"]) or any(
        token in lowered for token in ["o(", "t(", "f(", "log", "sum", "rtt", "crc", "asl"]
    ):
        route = "formula"
        weights = _route_default_weights(route)
    elif any(token in text for token in ["错因", "为什么错", "易错", "混淆", "误区", "不会", "不懂", "薄弱", "先修", "答错", "错在哪里", "诊断", "补救"]):
        route = "error"
        weights = _route_default_weights(route)
    elif any(token in text for token in ["题", "选择题", "真题", "例题", "做题"]):
        route = "question"
        weights = _route_default_weights(route)

    inferred_route = route
    override = str(route_override or "").strip().lower()
    route_source = "query_inferred"
    if override in {"concept", "visual", "formula", "error", "question"}:
        route = override
        weights = _route_default_weights(route)
        route_source = "controller_override" if override != inferred_route else "controller_aligned"
    weights = _apply_preference_bias(weights, preference_bias=preference_bias, route=route)

    return {
        "route": route,
        "inferred_route": inferred_route,
        "requested_route": override or None,
        "route_source": route_source,
        "route_reason": route_reason or None,
        "preference_bias": preference_bias or None,
        "modality_weights": weights,
    }


def route_node_type_order(route: str) -> list[str]:
    if route == "visual":
        return ["FigureAsset", "KnowledgePoint", "Page", "FigureBlock", "TextChunk", "Question", "FormulaAsset", "ErrorPattern"]
    if route == "error":
        return ["KnowledgePoint", "ErrorPattern", "Question", "TextChunk", "FigureAsset", "FormulaAsset", "FigureBlock", "Page"]
    if route == "formula":
        return ["FormulaAsset", "KnowledgePoint", "TextChunk", "Question", "FigureAsset", "FigureBlock", "ErrorPattern", "Page"]
    if route == "question":
        return ["Question", "KnowledgePoint", "TextChunk", "FormulaAsset", "FigureAsset", "FigureBlock", "ErrorPattern", "Page"]
    return ["KnowledgePoint", "TextChunk", "Question", "FormulaAsset", "FigureAsset", "FigureBlock", "ErrorPattern", "Page"]


def route_node_priority(node_type: str, route: str) -> int:
    order = route_node_type_order(route)
    return order.index(node_type) if node_type in order else len(order) + 1


def _node_score(item: dict[str, Any]) -> float:
    return float(item.get("fused_score") or item.get("score") or 0.0)


def rank_route_nodes(kb, ranked_nodes: list[dict[str, Any]], route_meta: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    route = str(route_meta.get("route") or "concept")
    per_type_limit = getattr(kb, "HYPER_MODALITY_PER_TYPE_LIMIT", 16)
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in ranked_nodes:
        by_type[str(item.get("node_type") or "Unknown")].append(item)
    for items in by_type.values():
        items.sort(key=lambda item: (_node_score(item), float(item.get("score") or 0.0)), reverse=True)

    type_order = route_node_type_order(route)
    for node_type in sorted(by_type):
        if node_type not in type_order:
            type_order.append(node_type)

    mixed: list[dict[str, Any]] = []
    seen: set[str] = set()
    counts: dict[str, int] = defaultdict(int)
    while len(mixed) < limit:
        progressed = False
        for node_type in type_order:
            if len(mixed) >= limit:
                break
            if counts[node_type] >= per_type_limit:
                continue
            bucket = by_type.get(node_type) or []
            while bucket:
                item = bucket.pop(0)
                node_id = str(item.get("node_id") or "")
                if not node_id or node_id in seen:
                    continue
                mixed.append(item)
                seen.add(node_id)
                counts[node_type] += 1
                progressed = True
                break
        if not progressed:
            break
    return mixed[:limit]


def preferred_route_edge_types(route: str) -> list[str]:
    if route == "visual":
        return ["VisualDepicts", "VisualSupports", "Explains", "Requires", "FormulaDefines", "Confuses"]
    if route == "error":
        return ["Confuses", "Requires", "Explains", "DiagnosedAs", "FormulaDefines", "VisualDepicts", "VisualSupports"]
    if route == "formula":
        return ["FormulaDefines", "Explains", "VisualDepicts", "Requires", "Confuses", "VisualSupports"]
    if route == "question":
        return ["Explains", "Requires", "Confuses", "FormulaDefines", "VisualDepicts", "VisualSupports"]
    return ["Explains", "Requires", "FormulaDefines", "VisualDepicts", "Confuses", "VisualSupports"]


def route_edge_priority(edge_type: str, route: str) -> int:
    order = preferred_route_edge_types(route)
    return order.index(edge_type) if edge_type in order else len(order) + 1


def route_edge_type_caps(route: str, limit: int) -> dict[str, int]:
    if route == "visual":
        return {
            "VisualDepicts": min(5, max(3, limit // 3)),
            "VisualSupports": 2,
            "Explains": 3,
            "Requires": 1,
            "FormulaDefines": 1,
        }
    if route == "error":
        return {
            "Confuses": min(4, max(2, limit // 4)),
            "Requires": min(4, max(2, limit // 4)),
            "Explains": 3,
            "DiagnosedAs": 1,
        }
    if route == "formula":
        return {
            "FormulaDefines": min(5, max(3, limit // 3)),
            "Explains": 3,
            "VisualDepicts": 1,
            "Requires": 1,
        }
    if route == "question":
        return {
            "Explains": min(6, max(4, limit // 2)),
            "Requires": 2,
            "Confuses": 1,
            "FormulaDefines": 1,
            "VisualDepicts": 1,
        }
    return {
        "Explains": min(6, max(4, limit // 2)),
        "Requires": 2,
        "FormulaDefines": 1,
        "VisualDepicts": 1,
        "Confuses": 1,
    }


def rank_route_edges(kb, edges: list[dict[str, Any]], route_meta: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    route = str(route_meta.get("route") or "concept")
    deduped: dict[str, dict[str, Any]] = {}
    for item in edges:
        edge_id = str(item.get("edge_id") or "")
        if edge_id and edge_id not in deduped:
            deduped[edge_id] = item

    sorted_edges = sorted(
        deduped.values(),
        key=lambda item: (
            route_edge_priority(str(item.get("edge_type") or ""), route),
            -float(item.get("score") or 0.0),
            str(item.get("edge_id") or ""),
        ),
    )
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in sorted_edges:
        by_type[str(item.get("edge_type") or "")].append(item)

    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    caps = route_edge_type_caps(route, limit)

    def add_item(item: dict[str, Any]) -> None:
        edge_id = str(item.get("edge_id") or "")
        if not edge_id or edge_id in seen or len(selected) >= limit:
            return
        selected.append(item)
        seen.add(edge_id)

    for edge_type in preferred_route_edge_types(route):
        cap = caps.get(edge_type, 1)
        for item in by_type.get(edge_type, [])[:cap]:
            add_item(item)
            if len(selected) >= limit:
                return selected

    for item in sorted_edges:
        add_item(item)
        if len(selected) >= limit:
            break
    return selected


def build_route_fusion_summary(
    kb,
    ranked_nodes: list[dict[str, Any]],
    ranked_edges: list[dict[str, Any]],
    route_meta: dict[str, Any],
    page_units: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    route = str(route_meta.get("route") or "concept")
    node_type_counts: dict[str, int] = defaultdict(int)
    edge_type_counts: dict[str, int] = defaultdict(int)
    for item in ranked_nodes:
        node_type_counts[str(item.get("node_type") or "Unknown")] += 1
    for item in ranked_edges:
        edge_type_counts[str(item.get("edge_type") or "Unknown")] += 1

    preferred_nodes = route_node_type_order(route)[:3]
    preferred_edges = preferred_route_edge_types(route)[:3]
    return {
        "route": route,
        "preferred_node_types": preferred_nodes,
        "preferred_edge_types": preferred_edges,
        "node_type_counts": dict(sorted(node_type_counts.items())),
        "edge_type_counts": dict(sorted(edge_type_counts.items())),
        "route_node_hit": any(node_type_counts.get(node_type, 0) > 0 for node_type in preferred_nodes),
        "route_edge_hit": any(edge_type_counts.get(edge_type, 0) > 0 for edge_type in preferred_edges),
        "fusion_mode": "page_evidence_unit_retrieval" if page_units else "route_quota_hyperedge_chain",
        "page_unit_count": len(page_units or []),
        "top_page_units": [
            {
                "unit_id": unit.get("unit_id"),
                "chain_type": unit.get("chain_type"),
                "page_scope": unit.get("page_scope"),
                "book_id": unit.get("book_id"),
                "pdf_page": unit.get("pdf_page"),
                "unit_score": unit.get("unit_score"),
                "edge_types": unit.get("edge_types"),
                "node_types": unit.get("node_types"),
                "point_ids": unit.get("point_ids"),
            }
            for unit in (page_units or [])[:3]
        ],
    }


def _node_page_key(kb, node_id: str) -> tuple[str, int] | None:
    node = kb.hyper_nodes_by_id.get(str(node_id)) or {}
    book_id = str(node.get("book_id") or "")
    pdf_page = int(node.get("pdf_page") or 0)
    if book_id and pdf_page:
        return (book_id, pdf_page)
    if str(node.get("node_type") or "") == "Page":
        return (book_id, pdf_page) if book_id and pdf_page else None
    return None


def _edge_page_keys(kb, edge: dict[str, Any]) -> list[tuple[str, int]]:
    pages: list[tuple[str, int]] = []
    seen: set[tuple[str, int]] = set()
    for node_id in edge.get("node_ids") or []:
        page_key = _node_page_key(kb, str(node_id))
        if page_key and page_key not in seen:
            pages.append(page_key)
            seen.add(page_key)
    if not pages:
        for point_id in _edge_point_ids(kb, edge)[:2]:
            for page in (kb.point_profiles_by_id.get(point_id) or {}).get("evidence_pages") or []:
                book_id = str(page.get("book_id") or "")
                pdf_page = int(page.get("pdf_page") or 0)
                page_key = (book_id, pdf_page)
                if book_id and pdf_page and page_key not in seen:
                    pages.append(page_key)
                    seen.add(page_key)
                    break
    return pages


def _edge_direct_page_keys(kb, edge: dict[str, Any]) -> set[tuple[str, int]]:
    pages: set[tuple[str, int]] = set()
    for node_id in edge.get("node_ids") or []:
        page_key = _node_page_key(kb, str(node_id))
        if page_key:
            pages.add(page_key)
    return pages


def _edge_point_ids(kb, edge: dict[str, Any]) -> list[str]:
    point_ids: list[str] = []
    seen: set[str] = set()
    for node_id in edge.get("node_ids") or []:
        point_id = str((kb.hyper_nodes_by_id.get(str(node_id)) or {}).get("point_id") or "")
        if point_id and point_id not in seen:
            point_ids.append(point_id)
            seen.add(point_id)
    return point_ids


def _edge_node_types(kb, edge: dict[str, Any]) -> set[str]:
    return {
        str((kb.hyper_nodes_by_id.get(str(node_id)) or {}).get("node_type") or "")
        for node_id in edge.get("node_ids") or []
        if str((kb.hyper_nodes_by_id.get(str(node_id)) or {}).get("node_type") or "")
    }


def page_unit_route_bonus(unit: dict[str, Any], route: str) -> float:
    edge_types = set(unit.get("edge_types") or [])
    node_types = set(unit.get("node_types") or [])
    if route == "visual":
        return (
            (0.45 if "VisualDepicts" in edge_types else 0.0)
            + (0.2 if "VisualSupports" in edge_types else 0.0)
            + (0.2 if "FigureAsset" in node_types else 0.0)
            + (0.1 if "Explains" in edge_types else 0.0)
        )
    if route == "error":
        return (
            (0.35 if "Confuses" in edge_types else 0.0)
            + (0.3 if "Requires" in edge_types else 0.0)
            + (0.2 if "ErrorPattern" in node_types else 0.0)
            + (0.1 if "Explains" in edge_types else 0.0)
        )
    if route == "formula":
        return (
            (0.45 if "FormulaDefines" in edge_types else 0.0)
            + (0.2 if "FormulaAsset" in node_types else 0.0)
            + (0.1 if "Explains" in edge_types else 0.0)
        )
    return (
        (0.3 if "Explains" in edge_types else 0.0)
        + (0.15 if "Requires" in edge_types else 0.0)
        + (0.1 if "TextChunk" in node_types else 0.0)
    )


def page_unit_chain_type(unit: dict[str, Any], route: str) -> str:
    edge_types = set(unit.get("edge_types") or [])
    node_types = set(unit.get("node_types") or [])
    if route == "visual" or "VisualDepicts" in edge_types:
        return "page_visual_evidence_unit"
    if route == "error" or {"Confuses", "Requires"} & edge_types:
        return "page_diagnosis_evidence_unit"
    if route == "formula" or "FormulaDefines" in edge_types:
        return "page_formula_evidence_unit"
    if len({"FigureAsset", "FormulaAsset", "Question", "TextChunk"} & node_types) >= 2:
        return "page_multimodal_evidence_unit"
    return "page_concept_evidence_unit"


def aggregate_page_evidence_units(kb, ranked_edges: list[dict[str, Any]], route_meta: dict[str, Any], limit: int = 6) -> list[dict[str, Any]]:
    route = str(route_meta.get("route") or "concept")
    units: dict[str, dict[str, Any]] = {}

    for edge in ranked_edges:
        edge_id = str(edge.get("edge_id") or "")
        if not edge_id:
            continue
        page_keys = _edge_page_keys(kb, edge)
        point_ids = _edge_point_ids(kb, edge)
        if not page_keys:
            page_keys = [("unpaged", 0)]
        if not point_ids:
            point_ids = ["unmapped"]
        if page_keys[0][0] != "unpaged":
            point_ids = ["page_scope"]

        node_types = _edge_node_types(kb, edge)
        edge_type = str(edge.get("edge_type") or "")
        direct_page_keys = _edge_direct_page_keys(kb, edge)
        for page_key in page_keys[:2]:
            for point_id in point_ids[:1]:
                unit_id = f"page_unit::{page_key[0]}::{page_key[1]}::{point_id}"
                unit = units.setdefault(
                    unit_id,
                    {
                        "unit_id": unit_id,
                        "book_id": None if page_key[0] == "unpaged" else page_key[0],
                        "pdf_page": None if page_key[1] == 0 else page_key[1],
                        "page_scope": "graph_only" if page_key[0] == "unpaged" else ("textbook_page" if page_key in direct_page_keys else "profile_page"),
                        "point_ids": [],
                        "edge_ids": [],
                        "edge_types": [],
                        "node_types": [],
                        "edges": [],
                        "base_score": 0.0,
                        "max_edge_score": 0.0,
                    },
                )
                if point_id != "unmapped" and point_id not in unit["point_ids"]:
                    unit["point_ids"].append(point_id)
                if edge_id not in unit["edge_ids"]:
                    unit["edge_ids"].append(edge_id)
                    unit["edges"].append(edge)
                    unit["base_score"] += float(edge.get("score") or 0.0)
                    unit["max_edge_score"] = max(float(unit.get("max_edge_score") or 0.0), float(edge.get("score") or 0.0))
                if edge_type and edge_type not in unit["edge_types"]:
                    unit["edge_types"].append(edge_type)
                for node_type in sorted(node_types):
                    if node_type not in unit["node_types"]:
                        unit["node_types"].append(node_type)

    for unit in units.values():
        multimodal_count = len({"TextChunk", "Question", "FigureAsset", "FigureBlock", "FormulaAsset", "ErrorPattern"} & set(unit["node_types"]))
        relation_count = len(unit["edge_types"])
        edge_count_bonus = min(len(unit["edge_ids"]), 6) * 0.08
        unit["route_bonus"] = round(page_unit_route_bonus(unit, route), 6)
        unit["multimodal_coverage_score"] = round(min(multimodal_count / 4.0, 1.0), 6)
        unit["relation_coverage_score"] = round(min(relation_count / 4.0, 1.0), 6)
        unit["unit_score"] = round(
            float(unit["max_edge_score"])
            + 0.25 * float(unit["multimodal_coverage_score"])
            + 0.18 * float(unit["relation_coverage_score"])
            + float(unit["route_bonus"])
            + edge_count_bonus,
            6,
        )
        unit["chain_type"] = page_unit_chain_type(unit, route)
        unit["evidence_summary"] = {
            "edge_count": len(unit["edge_ids"]),
            "edge_types": unit["edge_types"][:8],
            "node_types": unit["node_types"][:10],
            "point_ids": unit["point_ids"][:6],
        }

    return sorted(
        units.values(),
        key=lambda item: (
            -float(item.get("unit_score") or 0.0),
            -float(item.get("route_bonus") or 0.0),
            str(item.get("unit_id") or ""),
        ),
    )[:limit]


def select_edges_from_page_units(kb, page_units: list[dict[str, Any]], route_meta: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    per_unit_cap = 4
    for unit in page_units:
        unit_edges = rank_route_edges(kb, unit.get("edges") or [], route_meta, per_unit_cap)
        for edge in unit_edges:
            edge_id = str(edge.get("edge_id") or "")
            if not edge_id or edge_id in seen:
                continue
            selected.append(edge)
            seen.add(edge_id)
            if len(selected) >= limit:
                return rank_route_edges(kb, selected, route_meta, limit)

    return rank_route_edges(kb, selected, route_meta, limit)


def infer_constraint_tags(kb, edges: list[dict[str, Any]]) -> dict[str, list[Any]]:
    pages: set[tuple[str, int]] = set()
    chapters: set[str] = set()
    point_ids: set[str] = set()
    for edge in edges:
        for node_id in edge.get("node_ids") or []:
            node = kb.hyper_nodes_by_id.get(str(node_id)) or {}
            book_id = str(node.get("book_id") or "")
            pdf_page = int(node.get("pdf_page") or 0)
            if book_id and pdf_page:
                pages.add((book_id, pdf_page))
            chapter = str(node.get("chapter") or "")
            if chapter:
                chapters.add(chapter)
            point_id = str(node.get("point_id") or "")
            if point_id:
                point_ids.add(point_id)
    return {
        "page_refs": [{"book_id": book_id, "pdf_page": pdf_page} for book_id, pdf_page in sorted(pages)[:4]],
        "chapters": sorted(chapters)[:4],
        "point_ids": sorted(point_ids)[:6],
    }


def build_chain_modules(edge_type_set: set[str], node_type_set: set[str]) -> list[str]:
    modules: list[str] = []
    if {"FigureAsset", "FigureBlock"} & node_type_set or {"VisualDepicts", "VisualSupports"} & edge_type_set:
        modules.append("visual_descriptor")
    if "FormulaAsset" in node_type_set or "FormulaDefines" in edge_type_set:
        modules.append("formula_symbolic")
    if "ErrorPattern" in node_type_set or {"Confuses", "Requires"} & edge_type_set:
        modules.append("diagnosis_relation")
    if "Page" in node_type_set or "TextChunk" in node_type_set:
        modules.append("page_text_grounding")
    if "KnowledgePoint" in node_type_set:
        modules.append("knowledge_state")
    return modules


def summarize_evidence_chain(kb, edges: list[dict[str, Any]], route_meta: dict[str, Any]) -> dict[str, Any]:
    route = str(route_meta.get("route") or "concept")
    edge_types = [str(item.get("edge_type") or "") for item in edges if str(item.get("edge_type") or "")]
    edge_type_set = set(edge_types)
    node_type_set: set[str] = set()
    for edge in edges:
        for node_id in edge.get("node_ids") or []:
            node_type = str((kb.hyper_nodes_by_id.get(str(node_id)) or {}).get("node_type") or "")
            if node_type:
                node_type_set.add(node_type)

    chain_type = "generic_hypergraph_chain"
    if route == "visual" and "VisualDepicts" in edge_type_set:
        chain_type = "visual_grounded_chain"
    elif route == "error" and {"Confuses", "Requires"} & edge_type_set:
        chain_type = "diagnosis_remedy_chain"
    elif route == "formula" and "FormulaDefines" in edge_type_set:
        chain_type = "formula_grounded_chain"
    elif route == "concept" and "Explains" in edge_type_set:
        chain_type = "concept_explains_chain"
    elif "VisualDepicts" in edge_type_set and ("Explains" in edge_type_set or "VisualSupports" in edge_type_set):
        chain_type = "visual_grounded_chain"
    elif {"Confuses", "Requires"} & edge_type_set and ("Explains" in edge_type_set or "ErrorPattern" in node_type_set):
        chain_type = "diagnosis_remedy_chain"
    elif "FormulaDefines" in edge_type_set and ("Explains" in edge_type_set or "KnowledgePoint" in node_type_set):
        chain_type = "formula_grounded_chain"
    elif len({"FigureAsset", "FormulaAsset", "Question", "TextChunk"} & node_type_set) >= 2:
        chain_type = "multimodal_support_chain"

    expected_edges = set(preferred_route_edge_types(route)[:2])
    expected_hit = bool(edge_type_set & expected_edges)
    multimodal_count = len({"FigureAsset", "FormulaAsset", "Question", "TextChunk", "FigureBlock"} & node_type_set)
    relation_count = len(edge_type_set)
    score = 0.35 if expected_hit else 0.15
    score += min(multimodal_count, 3) * 0.15
    score += 0.20 if "KnowledgePoint" in node_type_set else 0.0
    score += min(relation_count, 3) * 0.05

    return {
        "chain_type": chain_type,
        "chain_coherence_score": round(min(score, 1.0), 4),
        "edge_type_sequence": edge_types[:8],
        "node_type_coverage": sorted(node_type_set),
        "route_expected_edge_hit": expected_hit,
        "fusion_modules": build_chain_modules(edge_type_set, node_type_set),
        "constraint_tags": infer_constraint_tags(kb, edges),
    }


def supplement_route_candidates(kb, query: str, ranked_nodes: list[dict[str, Any]], route_meta: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    route = str(route_meta.get("route") or "concept")
    extra_types: set[str] = set()
    if route == "visual":
        extra_types = {"FigureAsset", "KnowledgePoint"}
    elif route == "error":
        extra_types = {"KnowledgePoint", "ErrorPattern"}
    if not extra_types:
        return ranked_nodes

    seen = {str(item.get("node_id") or "") for item in ranked_nodes}
    extras = kb._search_hypergraph_nodes(query, limit=max(24, limit // 2), node_types=extra_types)
    merged = list(ranked_nodes)
    for item in extras:
        node_id = str(item.get("node_id") or "")
        if not node_id or node_id in seen:
            continue
        merged.append(item)
        seen.add(node_id)
    merged = add_route_bridge_nodes(kb, merged, route_meta)
    return fuse_hypergraph_node_candidates(kb, merged, route_meta, limit)


def _candidate_from_node(kb, node_id: str, score: float, route_weight: float, reason: str) -> dict[str, Any] | None:
    node = kb.hyper_nodes_by_id.get(node_id) or {}
    node_type = str(node.get("node_type") or "")
    if not node_type:
        return None
    return {
        "node_id": node.get("node_id"),
        "node_type": node_type,
        "label": node.get("label"),
        "score": round(score, 6),
        "fused_score": round(score * route_weight, 6),
        "route_weight": round(route_weight, 4),
        "book_id": node.get("book_id"),
        "pdf_page": node.get("pdf_page"),
        "point_id": node.get("point_id"),
        "question_id": node.get("question_id"),
        "asset_url": node.get("asset_url"),
        "latex": node.get("latex"),
        "caption": node.get("caption"),
        "bridge_reason": reason,
    }


def add_route_bridge_nodes(kb, ranked_nodes: list[dict[str, Any]], route_meta: dict[str, Any]) -> list[dict[str, Any]]:
    route = str(route_meta.get("route") or "concept")
    if route not in {"visual", "error"}:
        return ranked_nodes

    weights = route_meta.get("modality_weights") or {}
    seen = {str(item.get("node_id") or "") for item in ranked_nodes}
    bridged = list(ranked_nodes)

    def add_node(node_id: str, score: float, reason: str) -> None:
        if not node_id or node_id in seen or node_id not in kb.hyper_nodes_by_id:
            return
        node_type = str((kb.hyper_nodes_by_id.get(node_id) or {}).get("node_type") or "")
        route_weight = float(weights.get(node_type, 1.0))
        candidate = _candidate_from_node(kb, node_id, score, route_weight, reason)
        if candidate:
            bridged.append(candidate)
            seen.add(node_id)

    for item in ranked_nodes[:24]:
        node_id = str(item.get("node_id") or "")
        node = kb.hyper_nodes_by_id.get(node_id) or {}
        node_type = str(node.get("node_type") or item.get("node_type") or "")
        score = max(0.1, float(item.get("score") or item.get("fused_score") or 0.1) * 0.92)
        if route == "error":
            if node_type == "ErrorPattern":
                point_id = str(node.get("point_id") or item.get("point_id") or "")
                add_node(f"kp::{point_id}", score, "error_pattern_point_bridge")
            if node_type == "KnowledgePoint":
                for edge_id in kb.hyper_adjacent_edge_ids.get(node_id, []):
                    edge = kb.hyper_edges_by_id.get(edge_id) or {}
                    if str(edge.get("edge_type") or "") not in {"Confuses", "Requires"}:
                        continue
                    for other_node_id in edge.get("node_ids") or []:
                        other_node = kb.hyper_nodes_by_id.get(str(other_node_id)) or {}
                        if str(other_node.get("node_type") or "") in {"KnowledgePoint", "ErrorPattern"}:
                            add_node(str(other_node_id), score * 0.9, "error_relation_bridge")
        elif route == "visual":
            if node_type == "FigureAsset":
                for edge_id in kb.hyper_adjacent_edge_ids.get(node_id, []):
                    edge = kb.hyper_edges_by_id.get(edge_id) or {}
                    if str(edge.get("edge_type") or "") != "VisualDepicts":
                        continue
                    for other_node_id in edge.get("node_ids") or []:
                        other_node = kb.hyper_nodes_by_id.get(str(other_node_id)) or {}
                        if str(other_node.get("node_type") or "") in {"KnowledgePoint", "Page"}:
                            add_node(str(other_node_id), score * 0.9, "visual_depicts_bridge")

    return bridged


def inject_route_edges(
    kb,
    edge_candidates: dict[str, dict[str, Any]],
    ranked_node_map: dict[str, dict[str, Any]],
    route_meta: dict[str, Any],
    limit: int = 24,
) -> None:
    route = str(route_meta.get("route") or "concept")
    preferred_types: set[str] = set()
    seed_node_types: set[str] = set()
    if route == "visual":
        preferred_types = {"VisualDepicts"}
        seed_node_types = {"FigureAsset", "KnowledgePoint"}
    elif route == "error":
        preferred_types = {"Confuses", "Requires"}
        seed_node_types = {"KnowledgePoint", "ErrorPattern"}
    if not preferred_types:
        return

    ranked_node_ids = set(ranked_node_map)
    seed_node_ids = [
        node_id
        for node_id, item in ranked_node_map.items()
        if str(item.get("node_type") or "") in seed_node_types
    ]
    injected_edges: list[dict[str, Any]] = []
    seen = set(edge_candidates)

    def maybe_add(edge_id: str) -> None:
        if edge_id in seen or edge_id not in kb.hyper_edges_by_id:
            return
        edge = kb.hyper_edges_by_id.get(edge_id) or {}
        if str(edge.get("edge_type") or "") not in preferred_types:
            return
        scored = kb._score_hyper_edge(
            edge,
            ranked_node_map,
            query_route=route,
        )
        injected_edges.append(scored)
        seen.add(edge_id)

    for node_id in seed_node_ids:
        for edge_id in kb.hyper_adjacent_edge_ids.get(node_id, []):
            maybe_add(edge_id)
            if len(injected_edges) >= limit:
                break
        if len(injected_edges) >= limit:
            break

    if len(injected_edges) < limit:
        for edge_type in preferred_route_edge_types(route):
            if edge_type not in preferred_types:
                continue
            for edge_id in kb.hyper_edge_ids_by_type.get(edge_type, []):
                edge = kb.hyper_edges_by_id.get(edge_id) or {}
                node_ids = [str(item) for item in (edge.get("node_ids") or []) if str(item).strip()]
                if ranked_node_ids and not any(node_id in ranked_node_ids for node_id in node_ids):
                    continue
                maybe_add(edge_id)
                if len(injected_edges) >= limit:
                    break
            if len(injected_edges) >= limit:
                break

    for item in rank_route_edges(kb, injected_edges, route_meta, limit):
        edge_id = str(item.get("edge_id") or "")
        if edge_id:
            edge_candidates[edge_id] = item


def hypergraph_search(
    kb,
    query: str,
    limit: int = 8,
    rerank: bool = False,
    expand: bool = True,
    route_controller: dict[str, Any] | None = None,
) -> dict[str, Any]:
    branch_limit = getattr(kb, "HYPER_NODE_BRANCH_LIMIT", 80) if hasattr(kb, "HYPER_NODE_BRANCH_LIMIT") else 80
    controller = route_controller or {}
    route_meta = route_hypergraph_query(
        kb,
        query,
        route_override=controller.get("target_route"),
        preference_bias=controller.get("preference_bias"),
        route_reason=controller.get("route_reason"),
    )
    ranked_nodes = kb._search_hypergraph_nodes(query, limit=branch_limit)
    ranked_nodes = fuse_hypergraph_node_candidates(kb, ranked_nodes, route_meta, branch_limit)
    ranked_nodes = supplement_route_candidates(kb, query, ranked_nodes, route_meta, branch_limit)
    ranked_node_map = {str(item.get("node_id") or ""): item for item in ranked_nodes}

    edge_candidates: dict[str, dict[str, Any]] = {}
    edge_branch_limit = getattr(kb, "HYPER_EDGE_BRANCH_LIMIT", 40) if hasattr(kb, "HYPER_EDGE_BRANCH_LIMIT") else 40
    for node in ranked_nodes[:branch_limit]:
        node_id = str(node.get("node_id") or "")
        for edge_id in kb.hyper_adjacent_edge_ids.get(node_id, []):
            if edge_id in kb.hyper_edges_by_id and edge_id not in edge_candidates:
                edge_candidates[edge_id] = kb._score_hyper_edge(
                    kb.hyper_edges_by_id[edge_id],
                    ranked_node_map,
                    query_route=str(route_meta.get("route") or "concept"),
                )
    inject_route_edges(kb, edge_candidates, ranked_node_map, route_meta)

    route = str(route_meta.get("route") or "concept")
    ranked_edges = rank_route_edges(kb, list(edge_candidates.values()), route_meta, edge_branch_limit)
    effective_mode = "hypergraph_rrf"
    fallback_reason = None

    if rerank and kb._reranker_runtime_status().get("enabled"):
        ranked_edges = kb._rerank_payloads(
            query,
            ranked_edges,
            lambda item: " ".join(
                [
                    str(item.get("label") or ""),
                    " ".join(
                        str((kb.hyper_nodes_by_id.get(node_id) or {}).get("label") or "")
                        for node_id in (item.get("node_ids") or [])
                    ),
                ]
            ),
            min(limit, 8),
        )
        ranked_edges = rank_route_edges(kb, ranked_edges, route_meta, edge_branch_limit)
        effective_mode = "hypergraph_rerank"
    elif rerank and llm_runtime_status(kb).get("enabled"):
        effective_mode = "hypergraph_llm_judge"
    elif rerank:
        fallback_reason = "reranker_and_llm_unavailable"

    if expand:
        ranked_edges = kb._expand_hypergraph_edges(ranked_edges, query_route=route)
        ranked_edges = rank_route_edges(kb, ranked_edges, route_meta, getattr(kb, "HYPER_MAX_EDGES", 12))

    page_units = aggregate_page_evidence_units(
        kb,
        ranked_edges,
        route_meta,
        limit=6,
    )
    page_unit_edges = select_edges_from_page_units(
        kb,
        page_units,
        route_meta,
        getattr(kb, "HYPER_MAX_EDGES", 12),
    )
    if page_unit_edges:
        ranked_edges = page_unit_edges

    evidence_pack = kb._build_evidence_pack(
        ranked_edges,
        question=query,
        query_route=route,
    )
    evidence_chain = summarize_evidence_chain(kb, evidence_pack.get("edges") or ranked_edges, route_meta)
    route_fusion = build_route_fusion_summary(kb, ranked_nodes, evidence_pack.get("edges") or ranked_edges, route_meta, page_units)
    evidence_pack["evidence_chain"] = evidence_chain
    evidence_pack["route_fusion"] = route_fusion
    evidence_pack["page_evidence_units"] = [
        {key: value for key, value in unit.items() if key != "edges"}
        for unit in page_units
    ]

    return {
        "query": query,
        "query_route": route_meta.get("route"),
        "inferred_route": route_meta.get("inferred_route"),
        "requested_route": route_meta.get("requested_route"),
        "route_source": route_meta.get("route_source"),
        "route_reason": route_meta.get("route_reason"),
        "preference_bias": route_meta.get("preference_bias"),
        "modality_weights": route_meta.get("modality_weights"),
        "effective_mode": effective_mode,
        "fallback_reason": fallback_reason,
        "node_candidates": ranked_nodes[:limit],
        "edge_candidates": ranked_edges[:limit],
        "subgraph": evidence_pack,
        "evidence_chain": evidence_chain,
        "route_fusion": route_fusion,
        "page_evidence_units": evidence_pack["page_evidence_units"],
        "used_real_hypergraph": bool(ranked_edges or (evidence_pack.get("edges") or [])),
    }


def hypergraph_subgraph(
    kb,
    question: str,
    student_answer: str = "",
    weak_point: str = "",
    rerank: bool = True,
    route_controller: dict[str, Any] | None = None,
) -> dict[str, Any]:
    query = " ".join(
        part
        for part in [str(question or "").strip(), str(student_answer or "").strip(), str(weak_point or "").strip()]
        if part
    )
    focus_profiles = kb.match_profiles(" ".join(part for part in [weak_point, question, student_answer] if part), limit=3, retrieval_mode="hybrid", rerank=False)
    focus_point_ids = {
        str(item.get("point_id") or "")
        for item in focus_profiles
        if str(item.get("point_id") or "").strip()
    }

    result = hypergraph_search(
        kb,
        query=query,
        limit=8,
        rerank=rerank,
        expand=True,
        route_controller=route_controller,
    )
    route_meta = {
        "route": str(result.get("query_route") or "concept"),
        "modality_weights": result.get("modality_weights") or {},
    }
    edge_candidates = [
        kb._score_hyper_edge(
            kb.hyper_edges_by_id.get(str(item.get("edge_id") or ""), {}),
            {},
            focus_point_ids=focus_point_ids,
            query_route=str(route_meta.get("route") or "concept"),
        )
        for item in result.get("edge_candidates") or []
        if str(item.get("edge_id") or "") in kb.hyper_edges_by_id
    ]
    edge_candidates = rank_route_edges(kb, edge_candidates, route_meta, getattr(kb, "HYPER_EDGE_BRANCH_LIMIT", 40))
    expanded_edges = kb._expand_hypergraph_edges(
        edge_candidates,
        focus_point_ids=focus_point_ids,
        query_route=str(route_meta.get("route") or "concept"),
    )
    expanded_edges = rank_route_edges(kb, expanded_edges, route_meta, getattr(kb, "HYPER_MAX_EDGES", 12))
    page_units = aggregate_page_evidence_units(
        kb,
        expanded_edges,
        route_meta,
        limit=6,
    )
    page_unit_edges = select_edges_from_page_units(
        kb,
        page_units,
        route_meta,
        getattr(kb, "HYPER_MAX_EDGES", 12),
    )
    if page_unit_edges:
        expanded_edges = page_unit_edges

    evidence_pack = kb._build_evidence_pack(
        expanded_edges,
        question=question,
        student_answer=student_answer,
        query_route=str(route_meta.get("route") or "concept"),
    )
    evidence_chain = summarize_evidence_chain(kb, evidence_pack.get("edges") or expanded_edges, route_meta)
    route_fusion = build_route_fusion_summary(kb, result.get("node_candidates") or [], evidence_pack.get("edges") or expanded_edges, route_meta, page_units)
    evidence_pack["evidence_chain"] = evidence_chain
    evidence_pack["route_fusion"] = route_fusion
    evidence_pack["page_evidence_units"] = [
        {key: value for key, value in unit.items() if key != "edges"}
        for unit in page_units
    ]
    result["subgraph"] = evidence_pack
    result["evidence_chain"] = evidence_chain
    result["route_fusion"] = route_fusion
    result["page_evidence_units"] = evidence_pack["page_evidence_units"]
    result["focus_profiles"] = focus_profiles
    result["used_real_hypergraph"] = bool(expanded_edges or (evidence_pack.get("edges") or []))
    return result


def first_error_pattern_node_id(kb, point_id: str) -> str | None:
    prefix = f"err::{point_id}::"
    for node_id in kb.hyper_node_ids_by_type.get("ErrorPattern", []):
        if node_id.startswith(prefix):
            return node_id
    return None
