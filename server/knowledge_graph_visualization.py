from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any


GRAPH_NODE_FILE = "408_kg_nodes.jsonl"
GRAPH_REPORT_FILE = "408_kg_report.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _iter_jsonl(path: Path):
    if not path.exists():
        return
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def _count_jsonl(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open("r", encoding="utf-8") as f:
        return sum(1 for line in f if line.strip())


def _book_title_from_id(book_id: str) -> str:
    return str(book_id or "").replace("_", " ")


def _walk_book_ids(value: Any) -> set[str]:
    book_ids: set[str] = set()
    if isinstance(value, dict):
        book_id = str(value.get("book_id") or "").strip()
        if book_id:
            book_ids.add(book_id)
        for child in value.values():
            book_ids.update(_walk_book_ids(child))
    elif isinstance(value, list):
        for child in value:
            book_ids.update(_walk_book_ids(child))
    return book_ids


def _graph_artifacts(root: Path, graph_dirs: list[Path]) -> list[dict[str, Any]]:
    candidates = [root, *graph_dirs]
    artifacts: list[dict[str, Any]] = []
    seen: set[Path] = set()
    for graph_dir in candidates:
        resolved = graph_dir.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        nodes_path = graph_dir / GRAPH_NODE_FILE
        report_path = graph_dir / GRAPH_REPORT_FILE
        if not nodes_path.exists() and not report_path.exists():
            continue
        report = _read_json(report_path)
        artifacts.append(
            {
                "dir": str(graph_dir),
                "nodes_jsonl": str(nodes_path) if nodes_path.exists() else None,
                "report_json": str(report_path) if report_path.exists() else None,
                "generated_at": report.get("generated_at"),
                "node_counts": (report.get("summary") or {}).get("node_counts") or {},
                "edge_counts": (report.get("summary") or {}).get("edge_counts") or {},
            }
        )
    return artifacts


def _full_graph_book_ids(root: Path, graph_dirs: list[Path]) -> set[str]:
    book_ids: set[str] = set()
    for artifact in _graph_artifacts(root, graph_dirs):
        nodes_path = artifact.get("nodes_jsonl")
        if not nodes_path:
            continue
        for node in _iter_jsonl(Path(nodes_path)):
            book_ids.update(_walk_book_ids(node))
    return book_ids


def build_book_graph_status(root: Path, books: dict[str, dict[str, Any]], graph_dirs: list[Path]) -> dict[str, Any]:
    full_graph_book_ids = _full_graph_book_ids(root, graph_dirs)
    rows: list[dict[str, Any]] = []

    for book_dir in sorted(path for path in root.iterdir() if path.is_dir() and path.name != "reports"):
        index_path = book_dir / "kb_index.json"
        manifest_path = book_dir / "manifest.json"
        index = _read_json(index_path)
        manifest = _read_json(manifest_path)
        book_id = str(index.get("book_id") or manifest.get("book_id") or book_dir.name)
        book_meta = books.get(book_id) or {}
        title = (
            index.get("title")
            or manifest.get("title")
            or book_meta.get("title")
            or _book_title_from_id(book_id)
        )

        counts = {
            "chunks": _count_jsonl(book_dir / str(index.get("chunks_jsonl") or "chunks.jsonl")),
            "layout_blocks": _count_jsonl(book_dir / str(index.get("layout_blocks_jsonl") or "layout_blocks.jsonl")),
            "page_index": _count_jsonl(book_dir / str(index.get("page_index_jsonl") or "page_index.jsonl")),
            "visual_index": _count_jsonl(book_dir / str(index.get("visual_index_jsonl") or "visual_index.jsonl")),
            "images": _count_jsonl(book_dir / str(index.get("images_jsonl") or "images.jsonl")),
            "point_profiles": _count_jsonl(book_dir / str(index.get("point_profiles_jsonl") or "point_profiles.jsonl")),
            "questions": _count_jsonl(book_dir / str(index.get("questions_jsonl") or "questions.jsonl")),
        }
        kb_ready = bool(index_path.exists() and manifest_path.exists() and counts["chunks"] and counts["page_index"])

        if book_id in full_graph_book_ids:
            kg_status = "full_graph"
            coverage_label = "已进入完整知识图谱"
        elif counts["point_profiles"]:
            kg_status = "profile_graph"
            coverage_label = "已有知识点画像，未汇入完整图谱"
        elif kb_ready:
            kg_status = "kb_only"
            coverage_label = "书籍 KB 已完成，知识图谱待生成"
        else:
            kg_status = "missing_kb"
            coverage_label = "书籍 KB 尚未完整"

        rows.append(
            {
                "book_id": book_id,
                "title": title,
                "dir": book_dir.name,
                "kb_ready": kb_ready,
                "kg_status": kg_status,
                "coverage_label": coverage_label,
                "in_full_graph": book_id in full_graph_book_ids,
                "counts": counts,
                "last_write_time": book_dir.stat().st_mtime,
            }
        )

    status_counts = Counter(row["kg_status"] for row in rows)
    return {
        "schema": "book_graph_status.v1",
        "summary": {
            "book_count": len(rows),
            "kb_ready_count": sum(1 for row in rows if row["kb_ready"]),
            "full_graph_book_count": status_counts.get("full_graph", 0),
            "profile_graph_book_count": status_counts.get("profile_graph", 0),
            "kb_only_book_count": status_counts.get("kb_only", 0),
            "missing_kb_book_count": status_counts.get("missing_kb", 0),
            "all_books_have_kb": bool(rows) and all(row["kb_ready"] for row in rows),
            "all_books_have_full_graph": bool(rows) and all(row["kg_status"] == "full_graph" for row in rows),
        },
        "books": rows,
        "full_graph_book_ids": sorted(full_graph_book_ids),
        "graph_artifacts": _graph_artifacts(root, graph_dirs),
    }


def _profile_book_ids(profile: dict[str, Any]) -> list[str]:
    book_ids: list[str] = []
    seen: set[str] = set()
    for page in profile.get("evidence_pages") or profile.get("source_pages") or []:
        book_id = str(page.get("book_id") or "").strip()
        if book_id and book_id not in seen:
            seen.add(book_id)
            book_ids.append(book_id)
    return book_ids


def build_knowledge_graph_visualization(
    root: Path,
    books: dict[str, dict[str, Any]],
    point_profiles: list[dict[str, Any]],
    point_profiles_by_id: dict[str, dict[str, Any]],
    graph_dirs: list[Path],
    limit: int = 650,
) -> dict[str, Any]:
    coverage = build_book_graph_status(root=root, books=books, graph_dirs=graph_dirs)
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    edge_seen: set[tuple[str, str, str]] = set()
    node_degree: Counter[str] = Counter()

    def add_node(node_id: str, node_type: str, label: str, **extra: Any) -> None:
        if not node_id or node_id in nodes:
            return
        nodes[node_id] = {"id": node_id, "name": label, "label": label, "node_type": node_type, **extra}

    def add_edge(source: str, target: str, edge_type: str, label: str, weight: float = 1.0) -> None:
        if not source or not target or source == target:
            return
        key = (source, target, edge_type)
        if key in edge_seen:
            return
        edge_seen.add(key)
        edges.append({"source": source, "target": target, "edge_type": edge_type, "label": label, "value": weight})
        node_degree[source] += 1
        node_degree[target] += 1

    for book in coverage["books"]:
        add_node(
            f"book::{book['book_id']}",
            "book",
            book["title"],
            book_id=book["book_id"],
            kg_status=book["kg_status"],
            coverage_label=book["coverage_label"],
            value=max(1, int(book["counts"]["chunks"])),
        )

    for profile in point_profiles:
        point_id = str(profile.get("point_id") or "").strip()
        if not point_id:
            continue
        subject = str(profile.get("subject") or "未分类")
        chapter = str(profile.get("chapter") or "未分章")
        chapter_node_id = f"chapter::{subject}::{chapter}"
        point_node_id = f"point::{point_id}"
        add_node(chapter_node_id, "chapter", chapter, subject=subject)
        add_node(
            point_node_id,
            "knowledge_point",
            str(profile.get("knowledge_point") or point_id),
            point_id=point_id,
            subject=subject,
            chapter=chapter,
            review_status=profile.get("review_status"),
            risk_levels=profile.get("risk_levels") or {},
            diagnostic_summary=profile.get("diagnostic_summary") or "",
            evidence_page_count=len(profile.get("evidence_pages") or profile.get("source_pages") or []),
            value=1 + len(profile.get("evidence_pages") or profile.get("source_pages") or []),
        )
        add_edge(chapter_node_id, point_node_id, "chapter_has_point", "章节包含", 1.0)
        for book_id in _profile_book_ids(profile):
            book_node_id = f"book::{book_id}"
            if book_node_id in nodes:
                add_edge(book_node_id, chapter_node_id, "book_has_chapter_evidence", "书籍证据", 1.0)

    for profile in point_profiles:
        source_point_id = str(profile.get("point_id") or "").strip()
        source_node_id = f"point::{source_point_id}"
        if source_node_id not in nodes:
            continue
        for prereq in profile.get("recommended_prerequisites") or []:
            prereq_id = str(prereq.get("point_id") or "").strip()
            target_node_id = f"point::{prereq_id}"
            if prereq_id in point_profiles_by_id and target_node_id in nodes:
                add_edge(
                    target_node_id,
                    source_node_id,
                    "point_requires_point",
                    "先修",
                    float(prereq.get("prerequisite_score") or prereq.get("score") or 1.0),
                )
        for confusion in profile.get("likely_confused_with") or []:
            target_id = str(confusion.get("point_id") or "").strip()
            target_node_id = f"point::{target_id}"
            if target_id in point_profiles_by_id and target_node_id in nodes:
                add_edge(
                    source_node_id,
                    target_node_id,
                    "point_confusable_with",
                    "易混",
                    float(confusion.get("tendency_score") or confusion.get("score") or 1.0),
                )

    for node_id, degree in node_degree.items():
        if node_id in nodes:
            nodes[node_id]["degree"] = int(degree)

    ordered_nodes = sorted(
        nodes.values(),
        key=lambda item: (
            {"book": 0, "chapter": 1, "knowledge_point": 2}.get(str(item.get("node_type")), 9),
            -int(item.get("degree") or 0),
            str(item.get("label") or ""),
        ),
    )
    if len(ordered_nodes) > limit:
        keep_ids = {node["id"] for node in ordered_nodes[:limit]}
        ordered_nodes = [node for node in ordered_nodes if node["id"] in keep_ids]
        edges = [edge for edge in edges if edge["source"] in keep_ids and edge["target"] in keep_ids]

    node_counts = Counter(str(node.get("node_type") or "unknown") for node in ordered_nodes)
    edge_counts = Counter(str(edge.get("edge_type") or "unknown") for edge in edges)
    return {
        "schema": "knowledge_graph_visualization.v1",
        "summary": {
            "node_count": len(ordered_nodes),
            "edge_count": len(edges),
            "node_type_counts": dict(node_counts),
            "edge_type_counts": dict(edge_counts),
            "all_books_have_kb": coverage["summary"]["all_books_have_kb"],
            "all_books_have_full_graph": coverage["summary"]["all_books_have_full_graph"],
        },
        "categories": [
            {"name": "book", "label": "书籍", "node_count": node_counts.get("book", 0)},
            {"name": "chapter", "label": "章节", "node_count": node_counts.get("chapter", 0)},
            {"name": "knowledge_point", "label": "知识点", "node_count": node_counts.get("knowledge_point", 0)},
        ],
        "nodes": ordered_nodes,
        "edges": edges,
        "coverage": coverage,
    }
