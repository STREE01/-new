from __future__ import annotations

import json
import heapq
import math
import os
import re
from collections import Counter, defaultdict, deque
from copy import deepcopy
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Any

import jieba
import numpy as np

try:
    from .agents import (
        build_critic_summary,
        build_diagnosis_agent_payload,
        build_evaluator_agent_payload,
        build_learning_cycle_workflow,
        build_planner_agent_payload,
        build_question_recommendations,
        build_resource_recommendation,
        build_retriever_agent_payload,
    )
    from .embedding_runtime import encode_texts as runtime_encode_texts
    from .embedding_runtime import embedding_runtime_status
    from .embedding_runtime import ensure_embedding_backend
    from .hypergraph_runtime import (
        build_hypergraph_runtime,
        first_error_pattern_node_id,
        hypergraph_search,
        hypergraph_stats,
        hypergraph_subgraph,
        llm_runtime_status,
    )
    from .infrastructure_runtime import (
        REDIS_PROFILE_TTL_SECONDS,
        REDIS_SEARCH_TTL_SECONDS,
        clear_redis_namespace,
        ensure_minio_bucket,
        minio_runtime_status,
        pgvector_runtime_status,
        pgvector_search,
        postgres_runtime_status,
        redis_get_json,
        redis_runtime_status,
        redis_set_json,
        sync_pgvector_corpus,
    )
    from .learner_profile_memory import (
        build_kt_observation,
        build_profile_patch,
        empty_dialogue_evidence_status,
        summarize_profile_memory,
    )
    from .knowledge_graph_visualization import (
        build_book_graph_status,
        build_knowledge_graph_visualization,
    )
    from .llm_runtime import run_dialogue_evidence_extraction, run_structured_diagnosis
except ImportError:  # pragma: no cover - direct script execution fallback
    from agents import (  # type: ignore[no-redef]
        build_critic_summary,
        build_diagnosis_agent_payload,
        build_evaluator_agent_payload,
        build_learning_cycle_workflow,
        build_planner_agent_payload,
        build_question_recommendations,
        build_resource_recommendation,
        build_retriever_agent_payload,
    )
    from embedding_runtime import encode_texts as runtime_encode_texts  # type: ignore[no-redef]
    from embedding_runtime import embedding_runtime_status  # type: ignore[no-redef]
    from embedding_runtime import ensure_embedding_backend  # type: ignore[no-redef]
    from hypergraph_runtime import (  # type: ignore[no-redef]
        build_hypergraph_runtime,
        first_error_pattern_node_id,
        hypergraph_search,
        hypergraph_stats,
        hypergraph_subgraph,
        llm_runtime_status,
    )
    from infrastructure_runtime import (  # type: ignore[no-redef]
        REDIS_PROFILE_TTL_SECONDS,
        REDIS_SEARCH_TTL_SECONDS,
        clear_redis_namespace,
        ensure_minio_bucket,
        minio_runtime_status,
        pgvector_runtime_status,
        pgvector_search,
        postgres_runtime_status,
        redis_get_json,
        redis_runtime_status,
        redis_set_json,
        sync_pgvector_corpus,
    )
    from learner_profile_memory import (  # type: ignore[no-redef]
        build_kt_observation,
        build_profile_patch,
        empty_dialogue_evidence_status,
        summarize_profile_memory,
    )
    from knowledge_graph_visualization import (  # type: ignore[no-redef]
        build_book_graph_status,
        build_knowledge_graph_visualization,
    )
    from llm_runtime import run_dialogue_evidence_extraction, run_structured_diagnosis  # type: ignore[no-redef]


TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")
ASCII_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
CHINESE_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
BM25_K1 = 1.5
BM25_B = 0.75
RRF_K = 60
HYBRID_BRANCH_LIMIT = 50
HYBRID_FUSION_LIMIT = 100
FINAL_RERANK_LIMIT = 8
HYPER_NODE_BRANCH_LIMIT = 80
HYPER_EDGE_BRANCH_LIMIT = 40
HYPER_FINAL_EDGE_LIMIT = 8
HYPER_MAX_NODES = 16
HYPER_MAX_EDGES = 12
HYPER_MODALITY_PER_TYPE_LIMIT = 16
BKT_STRONG_UPDATE_CONFIDENCE = 0.65
BKT_DEFAULTS = {
    "p_init": 0.35,
    "p_learn": 0.18,
    "p_slip": 0.1,
    "p_guess": 0.2,
}
HALF_LIFE_DAYS = 7.0
TRUE_VALUES = {"1", "true", "yes", "on"}


def tokenize(text: str) -> list[str]:
    text = str(text or "").strip()
    if not text:
        return []

    tokens: list[str] = []
    for piece in list(jieba.cut(text, cut_all=False)):
        piece = piece.strip().lower()
        if not piece:
            continue
        ascii_tokens = ASCII_TOKEN_RE.findall(piece)
        if ascii_tokens:
            tokens.extend(token.lower() for token in ascii_tokens if token)
            piece = ASCII_TOKEN_RE.sub(" ", piece).strip()
        if not piece:
            continue
        if CHINESE_CHAR_RE.search(piece):
            normalized = re.sub(r"\s+", "", piece)
            if normalized:
                tokens.append(normalized)
        else:
            tokens.extend(token.lower() for token in TOKEN_RE.findall(piece))
    return tokens


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


class BookKnowledgeBase:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.books: dict[str, dict[str, Any]] = {}
        self.chunks: list[dict[str, Any]] = []
        self.layout_by_page: dict[tuple[str, int], list[dict[str, Any]]] = {}
        self.point_profiles: list[dict[str, Any]] = []
        self.point_profiles_by_id: dict[str, dict[str, Any]] = {}
        self.point_profile_ids_by_name: dict[str, str] = {}
        self.doc_freq: Counter[str] = Counter()
        self.profile_doc_freq: Counter[str] = Counter()
        self._chunk_tokens: list[Counter[str]] = []
        self._profile_tokens: list[Counter[str]] = []
        self._chunk_postings: dict[str, list[int]] = {}
        self._profile_postings: dict[str, list[int]] = {}
        self._chunk_idf: dict[str, float] = {}
        self._profile_idf: dict[str, float] = {}
        self._chunk_lengths: list[int] = []
        self._profile_lengths: list[int] = []
        self._avg_chunk_length = 0.0
        self._avg_profile_length = 0.0
        self._chunk_text_lowers: list[str] = []
        self._profile_point_name_lowers: list[str] = []
        self._chunk_corpus_texts: list[str] = []
        self._profile_corpus_texts: list[str] = []
        self.question_items: list[dict[str, Any]] = []
        self.question_items_by_id: dict[str, dict[str, Any]] = {}
        self.figure_assets: list[dict[str, Any]] = []
        self.formula_assets: list[dict[str, Any]] = []
        self._chunk_text_by_key: dict[tuple[str, str], str] = {}
        self._chunk_texts_by_page: dict[tuple[str, int], list[str]] = {}
        self._page_bbox_by_page: dict[tuple[str, int], list[float] | None] = {}
        self._layout_text_blocks_by_page: dict[tuple[str, int], list[dict[str, Any]]] = {}
        self._diagnosis_history: deque[dict[str, Any]] = deque(maxlen=200)
        self._profile_patch_history: deque[dict[str, Any]] = deque(maxlen=300)
        self._workspace = self.root.parent
        self._runtime_workspace = Path(__file__).resolve().parents[1]
        self._profile_memory_dir = self._runtime_workspace / "data" / "learner_profile_memory"
        self._graph_dirs = [
            self._workspace / "knowledge_graph",
            self._workspace / "knowledge_graph_augmented",
        ]
        self._profile_patches_path = self._profile_memory_dir / "profile_patches.json"
        self._diagnosis_events_path = self._profile_memory_dir / "diagnosis_events.json"
        self._learner_profile_summary_path = self._profile_memory_dir / "learner_profile_summary.json"
        self._mastery_snapshot_path = self._profile_memory_dir / "mastery_snapshot.json"
        self._learner_knowledge_graph_path = self._profile_memory_dir / "learner_knowledge_graph.json"
        self._hypergraph_dir = self._runtime_workspace / "data" / "hypergraph"
        self._hypergraph_nodes_path = self._hypergraph_dir / "hypergraph_nodes.jsonl"
        self._hypergraph_edges_path = self._hypergraph_dir / "hypergraph_edges.jsonl"
        self._hypergraph_report_path = self._hypergraph_dir / "hypergraph_runtime_report.json"
        self.hyper_nodes: list[dict[str, Any]] = []
        self.hyper_edges: list[dict[str, Any]] = []
        self.hyper_nodes_by_id: dict[str, dict[str, Any]] = {}
        self.hyper_edges_by_id: dict[str, dict[str, Any]] = {}
        self.hyper_node_ids_by_type: dict[str, list[str]] = defaultdict(list)
        self.hyper_edge_ids_by_type: dict[str, list[str]] = defaultdict(list)
        self.hyper_adjacent_edge_ids: dict[str, list[str]] = defaultdict(list)
        self._hypergraph_runtime_built = False
        self._hypergraph_runtime: dict[str, Any] = {
            "enabled": False,
            "node_count": 0,
            "edge_count": 0,
            "node_type_counts": {},
            "edge_type_counts": {},
            "artifact_paths": {
                "nodes_jsonl": str(self._hypergraph_nodes_path),
                "edges_jsonl": str(self._hypergraph_edges_path),
                "report_json": str(self._hypergraph_report_path),
            },
            "last_build_at": None,
        }
        self._prereq_children: dict[str, list[tuple[str, float]]] = {}
        self._prereq_parents: dict[str, list[tuple[str, float]]] = {}
        self._pagerank_scores: dict[str, float] = {}
        self._community_labels: dict[str, str] = {}
        self._embedding_model_path = self._resolve_optional_model_path(
            env_names=("EDUFORGE_BGE_M3_MODEL_DIR", "BGE_M3_MODEL_DIR"),
            local_candidates=("models/bge-m3", "models/BAAI/bge-m3"),
        )
        self._reranker_model_path = self._resolve_optional_model_path(
            env_names=("EDUFORGE_BGE_RERANKER_MODEL_DIR", "BGE_RERANKER_MODEL_DIR"),
            local_candidates=("models/bge-reranker-v2-m3", "models/BAAI/bge-reranker-v2-m3"),
        )
        self._embedding_backend: Any = None
        self._embedding_backend_name: str | None = None
        self._embedding_backend_ready = False
        self._embedding_init_attempted = False
        self._embedding_init_error: str | None = None
        self._vector_backend_mode = str(os.environ.get("EDUFORGE_VECTOR_BACKEND", "local_memory") or "").strip().lower() or "local_memory"
        self._postgres_dsn = str(os.environ.get("EDUFORGE_POSTGRES_DSN", "") or "").strip()
        self._postgres_ready = False
        self._postgres_init_attempted = False
        self._postgres_init_error: str | None = None
        self._pgvector_init_error: str | None = None
        self._redis_url = str(os.environ.get("EDUFORGE_REDIS_URL", "") or "").strip()
        self._redis_namespace = str(os.environ.get("EDUFORGE_REDIS_NAMESPACE", "eduforge408") or "").strip() or "eduforge408"
        self._redis_client: Any = None
        self._redis_backend_name: str | None = None
        self._redis_ready = False
        self._redis_init_attempted = False
        self._redis_init_error: str | None = None
        self._minio_endpoint = str(os.environ.get("EDUFORGE_MINIO_ENDPOINT", "") or "").strip()
        self._minio_access_key = str(os.environ.get("EDUFORGE_MINIO_ACCESS_KEY", "") or "").strip()
        self._minio_secret_key = str(os.environ.get("EDUFORGE_MINIO_SECRET_KEY", "") or "").strip()
        self._minio_bucket = str(os.environ.get("EDUFORGE_MINIO_BUCKET", "") or "").strip()
        self._minio_secure = str(os.environ.get("EDUFORGE_MINIO_SECURE", "false") or "").strip().lower() in TRUE_VALUES
        self._minio_client: Any = None
        self._minio_backend_name: str | None = None
        self._minio_ready = False
        self._minio_init_attempted = False
        self._minio_init_error: str | None = None
        self._minio_bucket_exists = False
        self._reranker_backend: Any = None
        self._reranker_backend_name: str | None = None
        self._reranker_ready = False
        self._reranker_init_attempted = False
        self._reranker_init_error: str | None = None
        self._chunk_dense_matrix: np.ndarray | None = None
        self._profile_dense_matrix: np.ndarray | None = None
        self._diagnosis_lock = Lock()
        self._hypergraph_lock = Lock()
        self._diagnosis_event_seq = 0
        self._load()
        self._load_persisted_profile_memory_state()

    def _load(self) -> None:
        if not self.root.exists():
            return

        workspace = self._workspace
        profile_path = workspace / "knowledge_graph" / "408_point_profiles.jsonl"
        question_seed_path = self.root / "408_questions_seed.jsonl"
        for item in read_jsonl(question_seed_path):
            question_id = str(item.get("question_id") or "").strip()
            if not question_id:
                continue
            self.question_items.append(item)
            self.question_items_by_id[question_id] = item
        for profile in read_jsonl(profile_path):
            self._register_point_profile(profile)

        for book_dir in sorted(p for p in self.root.iterdir() if p.is_dir()):
            index_path = book_dir / "kb_index.json"
            manifest_path = book_dir / "manifest.json"
            if not index_path.exists() or not manifest_path.exists():
                continue

            index = json.loads(index_path.read_text(encoding="utf-8"))
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            book_id = index["book_id"]
            self.books[book_id] = {
                "book_id": book_id,
                "dir": str(book_dir),
                "index": index,
                "page_count": manifest.get("page_count"),
                "title": index.get("title") or manifest.get("title") or self._title_from_book_id(book_id),
            }

            for chunk in read_jsonl(book_dir / index.get("chunks_jsonl", "chunks.jsonl")):
                chunk["_book_dir"] = str(book_dir)
                self.chunks.append(chunk)

            layout_file = index.get("layout_blocks_jsonl")
            if layout_file:
                for block in read_jsonl(book_dir / layout_file):
                    key = (block["book_id"], int(block["pdf_page"]))
                    self.layout_by_page.setdefault(key, []).append(block)

            point_profiles_file = index.get("point_profiles_jsonl", "point_profiles.jsonl")
            point_profiles_path = book_dir / point_profiles_file
            if point_profiles_path.exists():
                for profile in read_jsonl(point_profiles_path):
                    self._register_point_profile(profile)

            figure_index_file = index.get("figure_index_jsonl", "figure_index.jsonl")
            figure_index_path = book_dir / figure_index_file
            if not figure_index_path.exists():
                fallback_visual_index = index.get("visual_index_jsonl", "visual_index.jsonl")
                visual_index_path = book_dir / fallback_visual_index
                if visual_index_path.exists():
                    figure_index_path = visual_index_path
            if figure_index_path.exists():
                for item in read_jsonl(figure_index_path):
                    item["_book_dir"] = str(book_dir)
                    if not item.get("path") and item.get("image_path"):
                        item["path"] = item.get("image_path")
                    if not item.get("image_id") and item.get("visual_id"):
                        item["image_id"] = item.get("visual_id")
                    self.figure_assets.append(item)

            formula_index_file = index.get("formula_index_jsonl", "formula_index.jsonl")
            formula_index_path = book_dir / formula_index_file
            if formula_index_path.exists():
                for item in read_jsonl(formula_index_path):
                    item["_book_dir"] = str(book_dir)
                    self.formula_assets.append(item)

        for chunk in self.chunks:
            text = str(chunk.get("text", ""))
            counts = Counter(tokenize(text))
            self._chunk_tokens.append(counts)
            self._chunk_lengths.append(sum(counts.values()))
            self._chunk_text_lowers.append(text.lower())
            self._chunk_corpus_texts.append(text)
            book_id = str(chunk.get("book_id") or "")
            chunk_id = str(chunk.get("chunk_id") or "")
            if book_id and chunk_id:
                self._chunk_text_by_key[(book_id, chunk_id)] = text.strip()
            if book_id and int(chunk.get("pdf_page") or 0):
                self._chunk_texts_by_page.setdefault((book_id, int(chunk.get("pdf_page") or 0)), []).append(text.strip())
            chunk_idx = len(self._chunk_tokens) - 1
            for token in counts:
                self.doc_freq[token] += 1
                self._chunk_postings.setdefault(token, []).append(chunk_idx)

        total_docs = max(len(self.chunks), 1)
        self._chunk_idf = {
            token: math.log((total_docs + 1) / (freq + 1)) + 1
            for token, freq in self.doc_freq.items()
        }
        total_profiles = max(len(self.point_profiles), 1)
        self._profile_idf = {
            token: math.log((total_profiles + 1) / (freq + 1)) + 1
            for token, freq in self.profile_doc_freq.items()
        }
        self._avg_chunk_length = sum(self._chunk_lengths) / max(len(self._chunk_lengths), 1)
        self._avg_profile_length = sum(self._profile_lengths) / max(len(self._profile_lengths), 1)
        self._page_bbox_by_page = {
            page_key: self._compute_page_canvas_bbox(blocks)
            for page_key, blocks in self.layout_by_page.items()
        }
        self._layout_text_blocks_by_page = {
            page_key: self._prepare_layout_text_blocks(blocks)
            for page_key, blocks in self.layout_by_page.items()
        }
        self._build_graph_indexes()
        self._build_graph_analytics()

    def _register_point_profile(self, profile: dict[str, Any]) -> None:
        point_id = str(profile.get("point_id") or "").strip()
        if not point_id or point_id in self.point_profiles_by_id:
            return
        self.point_profiles.append(profile)
        self.point_profiles_by_id[point_id] = profile
        point_name_norm = self._normalize_text(str(profile.get("knowledge_point") or ""))
        if point_name_norm and point_name_norm not in self.point_profile_ids_by_name:
            self.point_profile_ids_by_name[point_name_norm] = point_id
        profile_text = " ".join(
            [
                str(profile.get("knowledge_point") or ""),
                str(profile.get("subject") or ""),
                str(profile.get("chapter") or ""),
                " ".join(item.get("knowledge_point", "") for item in (profile.get("recommended_prerequisites") or [])),
                " ".join(item.get("knowledge_point", "") for item in (profile.get("likely_confused_with") or [])),
                " ".join(item.get("knowledge_point", "") for item in (profile.get("often_confused_from") or [])),
                " ".join(profile.get("common_mistakes") or []),
                " ".join(profile.get("practice_focus") or []),
                str(profile.get("diagnostic_summary") or ""),
            ]
        )
        counts = Counter(tokenize(profile_text))
        self._profile_tokens.append(counts)
        self._profile_lengths.append(sum(counts.values()))
        self._profile_point_name_lowers.append(str(profile.get("knowledge_point") or "").lower())
        self._profile_corpus_texts.append(profile_text)
        profile_idx = len(self._profile_tokens) - 1
        for token in counts:
            self._profile_postings.setdefault(token, []).append(profile_idx)
            self.profile_doc_freq[token] += 1

    def _read_json_file(self, path: Path, default: Any) -> Any:
        if not path.exists():
            return deepcopy(default)
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return deepcopy(default)

    def _write_json_file(self, path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _build_learner_knowledge_graph(self, snapshot: dict[str, Any], focus_limit: int = 12) -> dict[str, Any]:
        knowledge_map = self._build_knowledge_map(snapshot=snapshot, focus_limit=focus_limit)
        nodes = [
            {
                "point_id": item.get("id"),
                "knowledge_point": item.get("label"),
                "subject": item.get("subject"),
                "chapter": item.get("chapter"),
                "status": item.get("status"),
                "mastery_prob": round(float(item.get("mastery_probability") or BKT_DEFAULTS["p_init"]), 4),
                "mastery_probability": round(float(item.get("mastery_probability") or BKT_DEFAULTS["p_init"]), 4),
                "last_updated": item.get("last_updated"),
                "weakness_type": item.get("weakness_type"),
                "weakness_score": round(float(item.get("weakness_score") or 0.0), 4),
                "hit_count": int(item.get("hit_count") or 0),
            }
            for item in (knowledge_map.get("nodes") or [])
        ]
        return {
            "schema": "learner_knowledge_graph.v1",
            "agent": "PlannerAgent",
            "dynamic_layer": "bkt_overlay",
            "node_count": len(nodes),
            "edge_count": len(knowledge_map.get("edges") or []),
            "focus_count": int((knowledge_map.get("stats") or {}).get("focus_count") or 0),
            "recommended_learning_order": knowledge_map.get("recommended_learning_order") or [],
            "nodes": nodes,
            "edges": knowledge_map.get("edges") or [],
        }

    def _persist_profile_memory_state(self) -> None:
        patches = list(self._profile_patch_history)
        events = list(self._diagnosis_history)
        summary = summarize_profile_memory(
            patches,
            limit=8,
            half_life_days=HALF_LIFE_DAYS,
        )
        snapshot = self._build_mastery_snapshot(limit=max(len(self.point_profiles), 32))
        learner_graph = self._build_learner_knowledge_graph(
            snapshot=snapshot,
            focus_limit=max(12, min(len(self.point_profiles) or 12, 32)),
        )
        self._write_json_file(self._profile_patches_path, patches)
        self._write_json_file(self._diagnosis_events_path, events)
        self._write_json_file(self._learner_profile_summary_path, summary)
        self._write_json_file(self._mastery_snapshot_path, snapshot)
        self._write_json_file(self._learner_knowledge_graph_path, learner_graph)

    def _load_persisted_profile_memory_state(self) -> None:
        patches = self._read_json_file(self._profile_patches_path, [])
        events = self._read_json_file(self._diagnosis_events_path, [])
        if not isinstance(patches, list):
            patches = []
        if not isinstance(events, list):
            events = []
        with self._diagnosis_lock:
            self._profile_patch_history = deque(
                [item for item in patches if isinstance(item, dict)],
                maxlen=self._profile_patch_history.maxlen or 300,
            )
            self._diagnosis_history = deque(
                [item for item in events if isinstance(item, dict)],
                maxlen=self._diagnosis_history.maxlen or 200,
            )
            self._diagnosis_event_seq = max(
                (
                    int(item.get("event_id") or 0)
                    for item in self._diagnosis_history
                    if isinstance(item, dict)
                ),
                default=0,
            )

    @staticmethod
    def _safe_edge_weight(score: Any) -> float:
        try:
            value = float(score or 0.0)
        except (TypeError, ValueError):
            value = 0.0
        return max(value, 0.05)

    def _resolve_optional_model_path(self, env_names: tuple[str, ...], local_candidates: tuple[str, ...]) -> Path | None:
        for env_name in env_names:
            raw = str(os.environ.get(env_name, "")).strip()
            if not raw:
                continue
            candidate = Path(raw)
            if candidate.exists():
                return candidate
        workspace = self.root.parent
        for rel in local_candidates:
            candidate = workspace / rel
            if candidate.exists():
                return candidate
        return None

    def _embedding_runtime_status(self) -> dict[str, Any]:
        return embedding_runtime_status(self)

    def _reranker_runtime_status(self) -> dict[str, Any]:
        return {
            "enabled": bool(self._reranker_ready),
            "backend": self._reranker_backend_name,
            "model_path": str(self._reranker_model_path) if self._reranker_model_path else None,
            "error": self._reranker_init_error,
        }

    def _redis_runtime_status(self) -> dict[str, Any]:
        return redis_runtime_status(self)

    def _minio_runtime_status(self) -> dict[str, Any]:
        return minio_runtime_status(self)

    def _postgres_runtime_status(self) -> dict[str, Any]:
        return postgres_runtime_status(self)

    def _pgvector_runtime_status(self) -> dict[str, Any]:
        return pgvector_runtime_status(self)

    def _clear_process_response_caches(self) -> None:
        self._search_cached.cache_clear()
        self._search_hybrid_cached.cache_clear()
        self._match_profiles_cached.cache_clear()
        self._match_profiles_hybrid_cached.cache_clear()
        self._concept_evidence_pages_cached.cache_clear()
        self._diagnose_cached.cache_clear()
        self._diagnose_hybrid_cached.cache_clear()
        self._remedy_path_cached.cache_clear()

    def _clear_dynamic_response_caches(self) -> None:
        self._diagnose_cached.cache_clear()
        self._diagnose_hybrid_cached.cache_clear()
        self._remedy_path_cached.cache_clear()

    def clear_runtime_caches(self, namespace: str | None = None) -> dict[str, Any]:
        self._clear_process_response_caches()
        redis_result = clear_redis_namespace(self, namespace=namespace)
        return {
            "process_cache_cleared": True,
            "redis_cache": redis_result,
        }

    def _process_cache_stats(self) -> dict[str, Any]:
        return {
            "search_sparse": self._search_cached.cache_info()._asdict(),
            "search_hybrid": self._search_hybrid_cached.cache_info()._asdict(),
            "profile_sparse": self._match_profiles_cached.cache_info()._asdict(),
            "profile_hybrid": self._match_profiles_hybrid_cached.cache_info()._asdict(),
            "diagnose_sparse": self._diagnose_cached.cache_info()._asdict(),
            "diagnose_hybrid": self._diagnose_hybrid_cached.cache_info()._asdict(),
            "remedy": self._remedy_path_cached.cache_info()._asdict(),
            "concept_evidence": self._concept_evidence_pages_cached.cache_info()._asdict(),
        }

    def runtime_stack_status(self) -> dict[str, Any]:
        return {
            "embedding_runtime": self._embedding_runtime_status(),
            "reranker_runtime": self._reranker_runtime_status(),
            "redis_runtime": self._redis_runtime_status(),
            "minio_runtime": self._minio_runtime_status(),
            "postgres_runtime": self._postgres_runtime_status(),
            "pgvector_runtime": self._pgvector_runtime_status(),
            "llm_runtime": self._llm_runtime_status(),
            "hypergraph_runtime": self.hypergraph_stats(),
            "process_cache_stats": self._process_cache_stats(),
        }

    def sync_vector_store(self, corpus_type: str = "all", rebuild: bool = False) -> dict[str, Any]:
        target = str(corpus_type or "all").strip().lower() or "all"
        corpus_types = ["chunk", "profile"] if target == "all" else [target]
        results = [sync_pgvector_corpus(self, item, rebuild=rebuild) for item in corpus_types]
        return {
            "requested_corpus_type": target,
            "rebuild": bool(rebuild),
            "results": results,
            "all_ok": all(bool(item.get("ok")) for item in results),
        }

    def ensure_object_store_bucket(self) -> dict[str, Any]:
        return ensure_minio_bucket(self)

    def _ensure_embedding_backend(self) -> bool:
        return ensure_embedding_backend(self)

    def _ensure_reranker_backend(self) -> bool:
        if self._reranker_ready:
            return True
        if self._reranker_init_attempted:
            return False
        self._reranker_init_attempted = True
        model_path = self._reranker_model_path
        if not model_path:
            self._reranker_init_error = "No local BGE reranker model path configured."
            return False
        try:
            from sentence_transformers import CrossEncoder

            self._reranker_backend = CrossEncoder(str(model_path), device="cpu")
            self._reranker_backend_name = "sentence_transformers_cross_encoder"
            self._reranker_ready = True
            return True
        except Exception as exc:
            self._reranker_init_error = f"{type(exc).__name__}: {exc}"
            self._reranker_ready = False
            self._reranker_backend = None
            return False

    def _build_graph_indexes(self) -> None:
        self._prereq_children = {}
        self._prereq_parents = {}
        for profile in self.point_profiles:
            target_id = str(profile.get("point_id") or "")
            if not target_id:
                continue
            self._prereq_parents.setdefault(target_id, [])
            self._prereq_children.setdefault(target_id, [])
            for prereq in profile.get("recommended_prerequisites") or []:
                source_id = str(prereq.get("point_id") or "")
                if not source_id or source_id not in self.point_profiles_by_id:
                    continue
                weight = self._safe_edge_weight(prereq.get("prerequisite_score"))
                self._prereq_parents[target_id].append((source_id, weight))
                self._prereq_children.setdefault(source_id, []).append((target_id, weight))

    def _encode_texts(self, texts: list[str]) -> np.ndarray | None:
        return runtime_encode_texts(self, texts)

    def _chunk_dense_embeddings(self) -> np.ndarray | None:
        if self._chunk_dense_matrix is None:
            self._chunk_dense_matrix = self._encode_texts(self._chunk_corpus_texts)
        return self._chunk_dense_matrix

    def _profile_dense_embeddings(self) -> np.ndarray | None:
        if self._profile_dense_matrix is None:
            self._profile_dense_matrix = self._encode_texts(self._profile_corpus_texts)
        return self._profile_dense_matrix

    def _dense_ranked_indexes(
        self,
        query: str,
        corpus_type: str,
        limit: int,
    ) -> list[tuple[int, float]]:
        query = str(query or "").strip()
        if not query:
            return []
        query_matrix = self._encode_texts([query])
        if query_matrix is None or query_matrix.size == 0:
            return []
        if self._vector_backend_mode in {"pgvector", "postgres_pgvector"}:
            pgvector_ranked = pgvector_search(self, corpus_type=corpus_type, query_vector=query_matrix[0], limit=limit)
            if pgvector_ranked is not None:
                return pgvector_ranked
        if corpus_type == "chunk":
            corpus_matrix = self._chunk_dense_embeddings()
        else:
            corpus_matrix = self._profile_dense_embeddings()
        if corpus_matrix is None or corpus_matrix.size == 0:
            return []
        scores = corpus_matrix @ query_matrix[0]
        if scores.ndim != 1 or scores.size == 0:
            return []
        top_k = min(max(limit, 1), int(scores.shape[0]))
        candidate_idx = np.argpartition(-scores, top_k - 1)[:top_k]
        ordered_idx = candidate_idx[np.argsort(-scores[candidate_idx])]
        return [(int(idx), float(scores[idx])) for idx in ordered_idx]

    @staticmethod
    def _rank_lookup(scored_indexes: list[tuple[int, float]]) -> dict[int, tuple[int, float]]:
        return {doc_idx: (rank, score) for rank, (doc_idx, score) in enumerate(scored_indexes, start=1)}

    @staticmethod
    def _id_rank_lookup(scored_indexes: list[tuple[int, float]], id_getter) -> dict[str, int]:
        rank_by_id: dict[str, int] = {}
        for rank, (doc_idx, _) in enumerate(scored_indexes, start=1):
            doc_id = str(id_getter(doc_idx) or "").strip()
            if doc_id:
                rank_by_id[doc_id] = rank
        return rank_by_id

    def _rerank_payloads(
        self,
        query: str,
        candidates: list[dict[str, Any]],
        text_getter,
        final_limit: int,
    ) -> list[dict[str, Any]]:
        if not candidates:
            return []
        if not self._ensure_reranker_backend():
            return candidates[:final_limit]
        pairs = [(query, str(text_getter(item) or "")) for item in candidates]
        try:
            scores = self._reranker_backend.predict(pairs)
        except Exception as exc:
            self._reranker_init_error = f"{type(exc).__name__}: {exc}"
            return candidates[:final_limit]
        reranked: list[tuple[float, dict[str, Any]]] = []
        for item, score in zip(candidates, scores):
            enriched = dict(item)
            enriched["rerank_score"] = round(float(score), 6)
            reranked.append((float(score), enriched))
        reranked.sort(key=lambda pair: pair[0], reverse=True)
        return [item for _, item in reranked[:final_limit]]

    def _sparse_chunk_results(self, query: str, limit: int) -> list[dict[str, Any]]:
        query_tokens = tokenize(query)
        if not query_tokens:
            return []
        query_counts = Counter(query_tokens)
        candidate_indexes: set[int] = set()
        for token in query_counts:
            candidate_indexes.update(self._chunk_postings.get(token, ()))
        if not candidate_indexes:
            return []
        scored: list[tuple[float, dict[str, Any]]] = []
        query_lower = query.lower()
        for chunk_idx in candidate_indexes:
            chunk = self.chunks[chunk_idx]
            chunk_counts = self._chunk_tokens[chunk_idx]
            sparse_score = self._bm25_score(
                query_counts,
                chunk_counts,
                self._chunk_idf,
                self._chunk_lengths[chunk_idx],
                self._avg_chunk_length,
            )
            lexical_bonus = 5.0 if query_lower and query_lower in self._chunk_text_lowers[chunk_idx] else 0.0
            score = sparse_score + lexical_bonus
            if score > 0:
                payload = self._present_chunk(chunk, score)
                payload["retrieval_branch"] = "sparse"
                payload["sparse_score"] = round(score, 6)
                scored.append((score, payload))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [payload for _, payload in scored[:limit]]

    def _hybrid_chunk_results(self, query: str, limit: int, rerank: bool = False) -> list[dict[str, Any]]:
        sparse = self._sparse_chunk_results(query, limit=max(limit, HYBRID_BRANCH_LIMIT))
        dense_ranked = self._dense_ranked_indexes(query, corpus_type="chunk", limit=HYBRID_BRANCH_LIMIT)
        if not dense_ranked:
            fallback = sparse[:limit]
            for item in fallback:
                item["retrieval_mode"] = "sparse_fallback"
                item["fallback_reason"] = "dense_model_unavailable"
            return fallback
        sparse_lookup = {str(item.get("chunk_id")): (rank, item) for rank, item in enumerate(sparse, start=1)}
        fused: dict[str, dict[str, Any]] = {}
        dense_lookup = self._rank_lookup(dense_ranked)
        dense_rank_by_chunk_id = self._id_rank_lookup(dense_ranked, lambda idx: self.chunks[idx].get("chunk_id"))
        dense_meta_by_chunk_id: dict[str, tuple[int, float]] = {}
        for idx, dense_score in dense_ranked:
            chunk = self.chunks[idx]
            payload = self._present_chunk(chunk, dense_score)
            chunk_id = str(payload.get("chunk_id"))
            sparse_meta = sparse_lookup.get(chunk_id)
            sparse_rank = sparse_meta[0] if sparse_meta else None
            dense_rank = dense_lookup[idx][0]
            dense_meta_by_chunk_id[chunk_id] = (dense_rank, dense_score)
            fused_score = self._rrf_fuse(sparse_rank, dense_rank)
            payload["dense_score"] = round(dense_score, 6)
            payload["dense_rank"] = dense_rank
            payload["sparse_rank"] = sparse_rank
            payload["rrf_score"] = round(fused_score, 6)
            payload["retrieval_branch"] = "dense"
            fused[chunk_id] = payload
        for chunk_id, (sparse_rank, payload) in sparse_lookup.items():
            current = fused.get(chunk_id, dict(payload))
            dense_rank, dense_score = dense_meta_by_chunk_id.get(chunk_id, (None, None))
            current["sparse_score"] = round(float(payload.get("score") or 0.0), 6)
            current["sparse_rank"] = sparse_rank
            if dense_score is not None:
                current["dense_score"] = round(float(dense_score), 6)
            if dense_rank is not None:
                current["dense_rank"] = dense_rank
            current["rrf_score"] = round(self._rrf_fuse(sparse_rank, dense_rank), 6)
            current["retrieval_branch"] = "hybrid" if dense_rank is not None else "sparse"
            fused[chunk_id] = current
        ranked = sorted(fused.values(), key=lambda item: float(item.get("rrf_score") or 0.0), reverse=True)[:HYBRID_FUSION_LIMIT]
        for item in ranked:
            item["retrieval_mode"] = "hybrid_rrf"
        if rerank:
            ranked = self._rerank_payloads(query, ranked, lambda item: item.get("text"), min(limit, FINAL_RERANK_LIMIT))
            for item in ranked:
                item["retrieval_mode"] = "hybrid_rerank"
            return ranked[:limit]
        return ranked[:limit]

    def _sparse_profile_results(self, query: str, limit: int) -> list[dict[str, Any]]:
        query_tokens = tokenize(query)
        if not query_tokens or not self.point_profiles:
            return []
        query_counts = Counter(query_tokens)
        query_token_norms = {self._normalize_text(token) for token in query_tokens if self._normalize_text(token)}
        query_norm = self._normalize_text(query)
        candidate_indexes: set[int] = set()
        for token in query_counts:
            candidate_indexes.update(self._profile_postings.get(token, ()))
        if not candidate_indexes:
            return []
        scored: list[tuple[float, dict[str, Any]]] = []
        query_lower = query.lower()
        for profile_idx in candidate_indexes:
            profile = self.point_profiles[profile_idx]
            token_counts = self._profile_tokens[profile_idx]
            score = self._bm25_score(
                query_counts,
                token_counts,
                self._profile_idf,
                self._profile_lengths[profile_idx],
                self._avg_profile_length,
            )
            point_name = self._profile_point_name_lowers[profile_idx]
            if point_name and point_name in query_lower:
                score += 6.0
            point_name_raw = str(profile.get("knowledge_point") or "")
            point_name_norm = self._normalize_text(point_name_raw)
            if point_name_norm and point_name_norm in query_norm:
                score += min(18.0, 2.0 * len(point_name_norm))
            point_name_tokens = {
                self._normalize_text(token)
                for token in tokenize(point_name_raw)
                if self._normalize_text(token)
            }
            if point_name_tokens:
                matched_token_count = sum(1 for token in point_name_tokens if token in query_token_norms)
                if matched_token_count:
                    score += 0.9 * matched_token_count
            if score > 0:
                payload = self._present_profile(profile, score)
                payload["retrieval_branch"] = "sparse"
                payload["sparse_score"] = round(score, 6)
                scored.append((score, payload))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [payload for _, payload in scored[:limit]]

    def _hybrid_profile_results(self, query: str, limit: int, rerank: bool = False) -> list[dict[str, Any]]:
        sparse = self._sparse_profile_results(query, limit=max(limit, HYBRID_BRANCH_LIMIT))
        dense_ranked = self._dense_ranked_indexes(query, corpus_type="profile", limit=HYBRID_BRANCH_LIMIT)
        if not dense_ranked:
            fallback = sparse[:limit]
            for item in fallback:
                item["retrieval_mode"] = "sparse_fallback"
                item["fallback_reason"] = "dense_model_unavailable"
            return fallback
        sparse_lookup = {str(item.get("point_id")): (rank, item) for rank, item in enumerate(sparse, start=1)}
        dense_lookup = self._rank_lookup(dense_ranked)
        dense_rank_by_point_id = self._id_rank_lookup(dense_ranked, lambda idx: self.point_profiles[idx].get("point_id"))
        fused: dict[str, dict[str, Any]] = {}
        dense_meta_by_point_id: dict[str, tuple[int, float]] = {}
        for idx, dense_score in dense_ranked:
            profile = self.point_profiles[idx]
            payload = self._present_profile(profile, dense_score)
            point_id = str(payload.get("point_id"))
            sparse_meta = sparse_lookup.get(point_id)
            sparse_rank = sparse_meta[0] if sparse_meta else None
            dense_rank = dense_lookup[idx][0]
            dense_meta_by_point_id[point_id] = (dense_rank, dense_score)
            payload["dense_score"] = round(dense_score, 6)
            payload["dense_rank"] = dense_rank
            payload["sparse_rank"] = sparse_rank
            payload["rrf_score"] = round(self._rrf_fuse(sparse_rank, dense_rank), 6)
            payload["retrieval_branch"] = "dense"
            fused[point_id] = payload
        for point_id, (sparse_rank, payload) in sparse_lookup.items():
            current = fused.get(point_id, dict(payload))
            dense_rank, dense_score = dense_meta_by_point_id.get(point_id, (None, None))
            current["sparse_score"] = round(float(payload.get("score") or 0.0), 6)
            current["sparse_rank"] = sparse_rank
            if dense_score is not None:
                current["dense_score"] = round(float(dense_score), 6)
            if dense_rank is not None:
                current["dense_rank"] = dense_rank
            current["rrf_score"] = round(self._rrf_fuse(sparse_rank, dense_rank), 6)
            current["retrieval_branch"] = "hybrid" if dense_rank is not None else "sparse"
            fused[point_id] = current
        ranked = sorted(fused.values(), key=lambda item: float(item.get("rrf_score") or 0.0), reverse=True)[:HYBRID_FUSION_LIMIT]
        for item in ranked:
            item["retrieval_mode"] = "hybrid_rrf"
        if rerank:
            ranked = self._rerank_payloads(
                query,
                ranked,
                lambda item: " ".join(
                    [
                        str(item.get("knowledge_point") or ""),
                        str(item.get("chapter") or ""),
                        str(item.get("diagnostic_summary") or ""),
                    ]
                ),
                min(limit, FINAL_RERANK_LIMIT),
            )
            for item in ranked:
                item["retrieval_mode"] = "hybrid_rerank"
            return ranked[:limit]
        return ranked[:limit]

    def _build_graph_analytics(self) -> None:
        point_ids = [str(profile.get("point_id") or "") for profile in self.point_profiles if profile.get("point_id")]
        if not point_ids:
            self._pagerank_scores = {}
            self._community_labels = {}
            return

        node_count = len(point_ids)
        base = (1.0 - 0.85) / node_count
        ranks = {point_id: 1.0 / node_count for point_id in point_ids}
        outgoing_weight_sums = {
            point_id: sum(weight for _, weight in self._prereq_children.get(point_id, []))
            for point_id in point_ids
        }
        for _ in range(25):
            next_ranks = {point_id: base for point_id in point_ids}
            dangling = sum(ranks[point_id] for point_id in point_ids if outgoing_weight_sums.get(point_id, 0.0) <= 0.0)
            dangling_share = 0.85 * dangling / node_count
            for point_id in point_ids:
                next_ranks[point_id] += dangling_share
            for source_id in point_ids:
                outgoing = self._prereq_children.get(source_id, [])
                total_weight = outgoing_weight_sums.get(source_id, 0.0)
                if total_weight <= 0.0:
                    continue
                for target_id, weight in outgoing:
                    next_ranks[target_id] += 0.85 * ranks[source_id] * (weight / total_weight)
            ranks = next_ranks
        rank_sum = sum(ranks.values()) or 1.0
        self._pagerank_scores = {point_id: round(score / rank_sum, 6) for point_id, score in ranks.items()}

        labels = {point_id: point_id for point_id in point_ids}
        undirected_neighbors: dict[str, Counter[str]] = {point_id: Counter() for point_id in point_ids}
        for target_id, parents in self._prereq_parents.items():
            for source_id, weight in parents:
                undirected_neighbors[target_id][source_id] += weight
                undirected_neighbors[source_id][target_id] += weight
        for _ in range(12):
            changed = False
            for point_id in point_ids:
                neighbor_weights = undirected_neighbors.get(point_id) or Counter()
                if not neighbor_weights:
                    continue
                score_by_label: Counter[str] = Counter()
                for neighbor_id, weight in neighbor_weights.items():
                    score_by_label[labels.get(neighbor_id, neighbor_id)] += weight
                best_label, _ = max(score_by_label.items(), key=lambda item: (item[1], item[0]))
                if best_label != labels[point_id]:
                    labels[point_id] = best_label
                    changed = True
            if not changed:
                break
        self._community_labels = labels

    def _llm_runtime_status(self) -> dict[str, Any]:
        return {
            "diagnosis": llm_runtime_status("diagnosis"),
            "profile": llm_runtime_status("profile"),
        }

    def _llm_mainline_enabled(self) -> bool:
        explicit_enabled = str(os.environ.get("EDUFORGE_ENABLE_LLM_MAINLINE", "")).strip().lower() in TRUE_VALUES
        diagnosis_runtime = (self._llm_runtime_status() or {}).get("diagnosis") or {}
        return explicit_enabled and bool(diagnosis_runtime.get("enabled"))

    def _build_hypergraph_runtime(self) -> None:
        build_hypergraph_runtime(self)
        self._hypergraph_runtime_built = True

    def _load_hypergraph_runtime_from_disk(self) -> bool:
        if not (self._hypergraph_nodes_path.exists() and self._hypergraph_edges_path.exists()):
            return False
        try:
            nodes = read_jsonl(self._hypergraph_nodes_path)
            edges = read_jsonl(self._hypergraph_edges_path)
        except Exception:
            return False
        if not nodes or not edges:
            return False

        self.hyper_nodes = []
        self.hyper_edges = []
        self.hyper_nodes_by_id = {}
        self.hyper_edges_by_id = {}
        self.hyper_node_ids_by_type = defaultdict(list)
        self.hyper_edge_ids_by_type = defaultdict(list)
        self.hyper_adjacent_edge_ids = defaultdict(list)

        for node in nodes:
            self._register_hyper_node(node)
        for edge in edges:
            self._register_hyper_edge(edge)

        runtime_report: dict[str, Any] = {}
        if self._hypergraph_report_path.exists():
            try:
                runtime_report = json.loads(self._hypergraph_report_path.read_text(encoding="utf-8"))
            except Exception:
                runtime_report = {}

        self._hypergraph_runtime = {
            **self._hypergraph_runtime,
            **runtime_report,
            "enabled": bool(self.hyper_nodes and self.hyper_edges),
            "node_count": len(self.hyper_nodes),
            "edge_count": len(self.hyper_edges),
            "node_type_counts": {
                node_type: len(node_ids) for node_type, node_ids in self.hyper_node_ids_by_type.items()
            },
            "edge_type_counts": {
                edge_type: len(edge_ids) for edge_type, edge_ids in self.hyper_edge_ids_by_type.items()
            },
            "artifact_paths": {
                "nodes_jsonl": str(self._hypergraph_nodes_path),
                "edges_jsonl": str(self._hypergraph_edges_path),
                "report_json": str(self._hypergraph_report_path),
            },
            "llm_runtime": self._llm_runtime_status(),
        }
        self._hypergraph_runtime_built = True
        return True

    def _ensure_hypergraph_runtime(self, force: bool = False) -> None:
        if self._hypergraph_runtime_built and not force:
            return
        with self._hypergraph_lock:
            if self._hypergraph_runtime_built and not force:
                return
            if not force and self._load_hypergraph_runtime_from_disk():
                return
            self._build_hypergraph_runtime()

    def _register_hyper_node(self, node: dict[str, Any]) -> None:
        node_id = str(node.get("node_id") or "").strip()
        node_type = str(node.get("node_type") or "").strip()
        if not node_id or not node_type:
            return
        if node_id in self.hyper_nodes_by_id:
            return
        payload = dict(node)
        self.hyper_nodes.append(payload)
        self.hyper_nodes_by_id[node_id] = payload
        self.hyper_node_ids_by_type[node_type].append(node_id)

    def _register_hyper_edge(self, edge: dict[str, Any]) -> None:
        edge_id = str(edge.get("edge_id") or "").strip()
        edge_type = str(edge.get("edge_type") or "").strip()
        node_ids = [str(item) for item in (edge.get("node_ids") or []) if str(item).strip()]
        if not edge_id or not edge_type or not node_ids:
            return
        if edge_id in self.hyper_edges_by_id:
            return
        payload = dict(edge)
        payload["node_ids"] = node_ids
        self.hyper_edges.append(payload)
        self.hyper_edges_by_id[edge_id] = payload
        self.hyper_edge_ids_by_type[edge_type].append(edge_id)
        for node_id in node_ids:
            self.hyper_adjacent_edge_ids[node_id].append(edge_id)

    def _build_hypergraph_edges(
        self,
        figure_nodes: dict[str, dict[str, Any]],
        figure_asset_nodes: dict[str, dict[str, Any]] | None = None,
        formula_asset_nodes: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        figure_asset_nodes = figure_asset_nodes or {}
        formula_asset_nodes = formula_asset_nodes or {}
        for profile in self.point_profiles:
            point_id = str(profile.get("point_id") or "").strip()
            if not point_id:
                continue
            point_node_id = f"kp::{point_id}"
            for prereq in profile.get("recommended_prerequisites") or []:
                prereq_id = str(prereq.get("point_id") or "").strip()
                if not prereq_id:
                    continue
                self._register_hyper_edge(
                    {
                        "edge_id": f"requires::{prereq_id}::{point_id}",
                        "edge_type": "Requires",
                        "node_ids": [f"kp::{prereq_id}", point_node_id],
                        "label": f"{prereq.get('knowledge_point') or prereq_id} -> {profile.get('knowledge_point') or point_id}",
                        "evidence_strength": round(float(prereq.get("prerequisite_score") or 0.0), 4),
                        "source_fields": ["recommended_prerequisites"],
                        "build_mode": "profile_prerequisite",
                        "review_status": str(profile.get("review_status") or "unknown"),
                    }
                )
            for confusion in profile.get("likely_confused_with") or []:
                other_id = str(confusion.get("point_id") or "").strip()
                if not other_id:
                    continue
                error_node_id = self._first_error_pattern_node_id(point_id)
                node_ids = [point_node_id, f"kp::{other_id}"]
                if error_node_id:
                    node_ids.append(error_node_id)
                self._register_hyper_edge(
                    {
                        "edge_id": f"confuses::{point_id}::{other_id}",
                        "edge_type": "Confuses",
                        "node_ids": node_ids,
                        "label": f"{profile.get('knowledge_point') or point_id} vs {confusion.get('knowledge_point') or other_id}",
                        "evidence_strength": round(float(confusion.get("tendency_score") or 0.0), 4),
                        "source_fields": ["likely_confused_with", "common_mistakes"],
                        "build_mode": "profile_confusion",
                        "review_status": str(profile.get("review_status") or "unknown"),
                    }
                )

        for item in self.question_items:
            question_id = str(item.get("question_id") or "").strip()
            if not question_id:
                continue
            question_node_id = f"question::{question_id}"
            refs = item.get("knowledge_point_refs") or []
            for ref in refs[:3]:
                point_id = str(ref.get("point_id") or "").strip()
                if not point_id:
                    continue
                point_profile = self.point_profiles_by_id.get(point_id) or {}
                evidence_pages = point_profile.get("evidence_pages") or []
                primary_page = evidence_pages[0] if evidence_pages else {}
                book_id = str(primary_page.get("book_id") or "")
                pdf_page = int(primary_page.get("pdf_page") or 0)
                chunk_ids = primary_page.get("chunk_ids") or []
                chunk_node_id = f"chunk::{chunk_ids[0]}" if chunk_ids else None
                page_node_id = f"page::{book_id}::{pdf_page}" if book_id and pdf_page else None
                node_ids = [question_node_id, f"kp::{point_id}"]
                if chunk_node_id and chunk_node_id in self.hyper_nodes_by_id:
                    node_ids.append(chunk_node_id)
                if page_node_id and page_node_id in self.hyper_nodes_by_id:
                    node_ids.append(page_node_id)
                self._register_hyper_edge(
                    {
                        "edge_id": f"explains::{question_id}::{point_id}",
                        "edge_type": "Explains",
                        "node_ids": node_ids,
                        "label": f"{question_id} explains {point_profile.get('knowledge_point') or point_id}",
                        "evidence_strength": round(float(ref.get("score") or ref.get("mapping_score") or 0.0), 4),
                        "source_fields": ["knowledge_point_refs", "evidence_pages"],
                        "build_mode": "question_mapping",
                        "review_status": str(point_profile.get("review_status") or "unknown"),
                    }
                )

        for figure_node in figure_nodes.values():
            point_candidates = self.match_profiles(
                " ".join(
                    [
                        str(figure_node.get("content") or ""),
                        str(figure_node.get("label") or ""),
                        str(figure_node.get("book_id") or ""),
                    ]
                ),
                limit=2,
                retrieval_mode="sparse",
                rerank=False,
            )
            for candidate in point_candidates[:1]:
                point_id = str(candidate.get("point_id") or "").strip()
                if not point_id:
                    continue
                self._register_hyper_edge(
                    {
                        "edge_id": f"visual::{figure_node.get('figure_id')}::{point_id}",
                        "edge_type": "VisualSupports",
                        "node_ids": [
                            figure_node["node_id"],
                            f"page::{figure_node.get('book_id')}::{figure_node.get('pdf_page')}",
                            f"kp::{point_id}",
                        ],
                        "label": f"{figure_node.get('label') or figure_node.get('figure_id')} supports {candidate.get('knowledge_point') or point_id}",
                        "evidence_strength": round(float(candidate.get("score") or 0.0) / 20.0, 4),
                        "source_fields": ["layout_blocks", "profile_match"],
                        "build_mode": "visual_profile_match",
                        "review_status": str(candidate.get("review_status") or "unknown"),
                    }
                )

        for figure_asset in figure_asset_nodes.values():
            point_candidates = self.match_profiles(
                " ".join(
                    [
                        str(figure_asset.get("caption") or ""),
                        str(figure_asset.get("section_title") or ""),
                        str(figure_asset.get("chapter") or ""),
                        str(figure_asset.get("book_id") or ""),
                    ]
                ),
                limit=2,
                retrieval_mode="sparse",
                rerank=False,
            )
            for candidate in point_candidates[:1]:
                point_id = str(candidate.get("point_id") or "").strip()
                if not point_id:
                    continue
                node_ids = [
                    figure_asset["node_id"],
                    f"page::{figure_asset.get('book_id')}::{figure_asset.get('pdf_page')}",
                    f"kp::{point_id}",
                ]
                block_ref = str(figure_asset.get("visual_id") or "")
                if block_ref:
                    figure_block_node_id = f"fig::{figure_asset.get('book_id')}::{figure_asset.get('pdf_page')}::{block_ref}"
                    if figure_block_node_id in self.hyper_nodes_by_id:
                        node_ids.append(figure_block_node_id)
                self._register_hyper_edge(
                    {
                        "edge_id": f"visual_asset::{figure_asset.get('visual_id')}::{point_id}",
                        "edge_type": "VisualDepicts",
                        "node_ids": node_ids,
                        "label": f"{figure_asset.get('label') or figure_asset.get('visual_id')} depicts {candidate.get('knowledge_point') or point_id}",
                        "evidence_strength": round(min(1.0, max(0.1, float(candidate.get('score') or 0.0) / 18.0)), 4),
                        "source_fields": ["figure_index", "caption", "section_title"],
                        "build_mode": "figure_asset_profile_match",
                        "review_status": str(candidate.get("review_status") or "unknown"),
                    }
                )

        for formula_asset in formula_asset_nodes.values():
            point_candidates = self.match_profiles(
                " ".join(
                    [
                        str(formula_asset.get("latex") or ""),
                        str(formula_asset.get("caption") or ""),
                        str(formula_asset.get("section_title") or ""),
                        str(formula_asset.get("chapter") or ""),
                    ]
                ),
                limit=2,
                retrieval_mode="sparse",
                rerank=False,
            )
            for candidate in point_candidates[:1]:
                point_id = str(candidate.get("point_id") or "").strip()
                if not point_id:
                    continue
                related_chunk_node_id = None
                for page in (self.point_profiles_by_id.get(point_id) or {}).get("evidence_pages") or []:
                    if str(page.get("book_id") or "") == str(formula_asset.get("book_id") or "") and int(page.get("pdf_page") or 0) == int(formula_asset.get("pdf_page") or 0):
                        chunk_ids = page.get("chunk_ids") or []
                        if chunk_ids:
                            probe = f"chunk::{chunk_ids[0]}"
                            if probe in self.hyper_nodes_by_id:
                                related_chunk_node_id = probe
                        break
                node_ids = [
                    formula_asset["node_id"],
                    f"page::{formula_asset.get('book_id')}::{formula_asset.get('pdf_page')}",
                    f"kp::{point_id}",
                ]
                if related_chunk_node_id:
                    node_ids.append(related_chunk_node_id)
                self._register_hyper_edge(
                    {
                        "edge_id": f"formula::{formula_asset.get('formula_id')}::{point_id}",
                        "edge_type": "FormulaDefines",
                        "node_ids": node_ids,
                        "label": f"{formula_asset.get('label') or formula_asset.get('formula_id')} defines {candidate.get('knowledge_point') or point_id}",
                        "evidence_strength": round(min(1.0, max(0.1, float(candidate.get('score') or 0.0) / 18.0)), 4),
                        "source_fields": ["formula_index", "latex", "section_title"],
                        "build_mode": "formula_asset_profile_match",
                        "review_status": str(candidate.get("review_status") or "unknown"),
                    }
                )

    def _persist_hypergraph_artifacts(self) -> None:
        write_jsonl(self._hypergraph_nodes_path, self.hyper_nodes)
        write_jsonl(self._hypergraph_edges_path, self.hyper_edges)
        node_type_counts = {node_type: len(node_ids) for node_type, node_ids in self.hyper_node_ids_by_type.items()}
        edge_type_counts = {edge_type: len(edge_ids) for edge_type, edge_ids in self.hyper_edge_ids_by_type.items()}
        self._hypergraph_runtime = {
            **self._hypergraph_runtime,
            "enabled": bool(self.hyper_nodes and self.hyper_edges),
            "node_count": len(self.hyper_nodes),
            "edge_count": len(self.hyper_edges),
            "node_type_counts": node_type_counts,
            "edge_type_counts": edge_type_counts,
            "last_build_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "llm_runtime": self._llm_runtime_status(),
        }
        self._hypergraph_dir.mkdir(parents=True, exist_ok=True)
        self._hypergraph_report_path.write_text(
            json.dumps(self._hypergraph_runtime, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _first_error_pattern_node_id(self, point_id: str) -> str | None:
        return first_error_pattern_node_id(self, point_id)

    @staticmethod
    def _bm25_score(
        query_counts: Counter[str],
        doc_counts: Counter[str],
        idf_map: dict[str, float],
        doc_length: int,
        avg_doc_length: float,
    ) -> float:
        if not query_counts or not doc_counts:
            return 0.0
        avgdl = avg_doc_length or 1.0
        dl = max(doc_length, 1)
        score = 0.0
        for token, qtf in query_counts.items():
            tf = doc_counts.get(token, 0)
            if tf <= 0:
                continue
            idf = idf_map.get(token, 0.0)
            denom = tf + BM25_K1 * (1.0 - BM25_B + BM25_B * dl / avgdl)
            score += qtf * idf * (tf * (BM25_K1 + 1.0) / max(denom, 1e-9))
        return score

    @staticmethod
    def _rrf_fuse(rank_sparse: int | None, rank_dense: int | None) -> float:
        score = 0.0
        if rank_sparse is not None:
            score += 1.0 / (RRF_K + rank_sparse)
        if rank_dense is not None:
            score += 1.0 / (RRF_K + rank_dense)
        return score

    @staticmethod
    def _event_decay(created_at: str | None) -> float:
        if not created_at:
            return 1.0
        try:
            event_time = datetime.fromisoformat(created_at)
        except ValueError:
            return 1.0
        now = datetime.now(event_time.tzinfo or timezone.utc)
        days_ago = max((now - event_time).total_seconds() / 86400.0, 0.0)
        return math.exp(-0.693 * days_ago / HALF_LIFE_DAYS)

    @staticmethod
    def _bkt_update(prior: float, observed_correct: bool) -> float:
        p_init = BKT_DEFAULTS["p_init"]
        p_learn = BKT_DEFAULTS["p_learn"]
        p_slip = BKT_DEFAULTS["p_slip"]
        p_guess = BKT_DEFAULTS["p_guess"]
        prior = min(max(prior if prior >= 0.0 else p_init, 0.001), 0.999)
        if observed_correct:
            numer = prior * (1.0 - p_slip)
            denom = numer + (1.0 - prior) * p_guess
        else:
            numer = prior * p_slip
            denom = numer + (1.0 - prior) * (1.0 - p_guess)
        posterior = numer / max(denom, 1e-9)
        return posterior + (1.0 - posterior) * p_learn

    def _infer_observation_correct(self, diagnosis: dict[str, Any], student_answer: str) -> bool:
        answer = str(student_answer or "").strip().lower()
        if not answer:
            return False
        if any(word in answer for word in ["不知道", "不会", "不懂", "忘了"]):
            return False
        primary = diagnosis.get("primary_weak_point") or {}
        reason_type = str(primary.get("reason_type") or "")
        confidence_level = str(primary.get("confidence_level") or "")
        if reason_type in {"prerequisite_gap", "concept_gap", "confusion_gap"}:
            return False
        if confidence_level in {"weak", "page_only"}:
            return False
        return len(answer) >= 18

    def _prerequisite_closure(self, target_point_id: str) -> set[str]:
        visited: set[str] = set()
        queue = deque([target_point_id])
        while queue:
            current = queue.popleft()
            for parent_id, _ in self._prereq_parents.get(current, []):
                if parent_id in visited:
                    continue
                visited.add(parent_id)
                queue.append(parent_id)
        return visited

    def _mastery_map_from_snapshot(self, snapshot: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
        source = snapshot or self._build_mastery_snapshot(limit=max(len(self.point_profiles), 64))
        return {
            str(item.get("point_id") or ""): item
            for item in (source.get("top_weak_points") or [])
            if str(item.get("point_id") or "").strip()
        }

    def _point_mastery_probability(
        self,
        point_id: str,
        snapshot: dict[str, Any] | None = None,
        mastery_map: dict[str, dict[str, Any]] | None = None,
    ) -> float:
        point_key = str(point_id or "").strip()
        if not point_key:
            return BKT_DEFAULTS["p_init"]
        resolved_mastery_map = mastery_map or self._mastery_map_from_snapshot(snapshot=snapshot)
        payload = resolved_mastery_map.get(point_key) or {}
        return float(payload.get("mastery_probability") or payload.get("mastery_prob") or BKT_DEFAULTS["p_init"])

    def _learning_priority_score(
        self,
        point_id: str,
        snapshot: dict[str, Any] | None = None,
        mastery_map: dict[str, dict[str, Any]] | None = None,
    ) -> float:
        mastery = self._point_mastery_probability(point_id, snapshot=snapshot, mastery_map=mastery_map)
        weakness_type = str((mastery_map or self._mastery_map_from_snapshot(snapshot=snapshot)).get(point_id, {}).get("weakness_type") or "")
        weakness_boost = {
            "prerequisite_gap": 0.14,
            "confusion_gap": 0.11,
            "concept_gap": 0.09,
            "direct_gap": 0.08,
            "evidence_gap": 0.04,
        }.get(weakness_type, 0.0)
        pagerank_boost = min(float(self._pagerank_scores.get(point_id, 0.0)), 0.12)
        return round(max(0.0, 1.0 - mastery) + weakness_boost + pagerank_boost, 6)

    def _prerequisite_coverage_score(
        self,
        target_point_id: str,
        snapshot: dict[str, Any] | None = None,
        mastery_map: dict[str, dict[str, Any]] | None = None,
    ) -> float:
        closure = self._prerequisite_closure(target_point_id)
        if not closure:
            return 1.0
        resolved_mastery_map = mastery_map or self._mastery_map_from_snapshot(snapshot=snapshot)
        values = [
            self._point_mastery_probability(point_id, snapshot=snapshot, mastery_map=resolved_mastery_map)
            for point_id in closure
        ]
        return round(sum(values) / max(len(values), 1), 4)

    @staticmethod
    def _prerequisite_coverage_label(score: float) -> str:
        value = float(score or 0.0)
        if value >= 0.8:
            return "strong"
        if value >= 0.55:
            return "partial"
        return "weak"

    def _topological_learning_order(
        self,
        target_point_id: str,
        snapshot: dict[str, Any] | None = None,
        mastery_map: dict[str, dict[str, Any]] | None = None,
    ) -> list[str]:
        resolved_snapshot = snapshot or self._build_mastery_snapshot(limit=max(len(self.point_profiles), 64))
        resolved_mastery_map = mastery_map or self._mastery_map_from_snapshot(snapshot=resolved_snapshot)
        closure = self._prerequisite_closure(target_point_id)
        relevant = closure | {target_point_id}
        indegree = {point_id: 0 for point_id in relevant}
        adjacency: dict[str, list[str]] = {point_id: [] for point_id in relevant}
        for point_id in relevant:
            for parent_id, _ in self._prereq_parents.get(point_id, []):
                if parent_id not in relevant:
                    continue
                adjacency[parent_id].append(point_id)
                indegree[point_id] += 1
        queue = sorted(
            (point_id for point_id, degree in indegree.items() if degree == 0),
            key=lambda point_id: (
                -self._learning_priority_score(point_id, snapshot=resolved_snapshot, mastery_map=resolved_mastery_map),
                -float(self._pagerank_scores.get(point_id, 0.0)),
                point_id,
            ),
        )
        ordered: list[str] = []
        while queue:
            current = queue.pop(0)
            ordered.append(current)
            for child_id in adjacency.get(current, []):
                indegree[child_id] -= 1
                if indegree[child_id] == 0:
                    queue.append(child_id)
                    queue.sort(
                        key=lambda point_id: (
                            -self._learning_priority_score(point_id, snapshot=resolved_snapshot, mastery_map=resolved_mastery_map),
                            -float(self._pagerank_scores.get(point_id, 0.0)),
                            point_id,
                        )
                    )
        if target_point_id not in ordered:
            ordered.append(target_point_id)
        return ordered

    def _shortest_remedy_path(
        self,
        target_point_id: str,
        mastered_point_ids: set[str] | None = None,
        snapshot: dict[str, Any] | None = None,
        mastery_map: dict[str, dict[str, Any]] | None = None,
    ) -> list[str]:
        resolved_snapshot = snapshot or self._build_mastery_snapshot(limit=max(len(self.point_profiles), 64))
        resolved_mastery_map = mastery_map or self._mastery_map_from_snapshot(snapshot=resolved_snapshot)
        mastered = set(mastered_point_ids or set())
        if target_point_id in mastered:
            return [target_point_id]
        heap: list[tuple[float, str, list[str]]] = [(0.0, target_point_id, [target_point_id])]
        best_cost = {target_point_id: 0.0}
        while heap:
            cost, current, path = heapq.heappop(heap)
            if current in mastered:
                return list(reversed(path))
            if cost > best_cost.get(current, float("inf")):
                continue
            parents = self._prereq_parents.get(current, [])
            if not parents:
                return list(reversed(path))
            for parent_id, weight in parents:
                mastery_prob = self._point_mastery_probability(parent_id, snapshot=resolved_snapshot, mastery_map=resolved_mastery_map)
                edge_priority = max(self._safe_edge_weight(weight) * max(1.0 - mastery_prob, 0.05), 0.05)
                next_cost = cost + 1.0 / edge_priority
                if next_cost >= best_cost.get(parent_id, float("inf")):
                    continue
                best_cost[parent_id] = next_cost
                heapq.heappush(heap, (next_cost, parent_id, path + [parent_id]))
        return [target_point_id]

    @classmethod
    def _prepare_layout_text_blocks(cls, blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        prepared: list[dict[str, Any]] = []
        for block in blocks:
            if block.get("type") != "text":
                continue
            text = str(block.get("text") or "")
            normalized_text = cls._normalize_text(text)
            if not normalized_text:
                continue
            prepared.append(
                {
                    "block_id": block.get("block_id"),
                    "type": block.get("type"),
                    "bbox": block.get("bbox"),
                    "text": text,
                    "normalized_text": normalized_text,
                    "normalized_tokens": tuple(
                        token_norm
                        for token_norm in (cls._normalize_text(token) for token in tokenize(text))
                        if token_norm
                    ),
                }
            )
        return prepared

    @staticmethod
    def _compute_page_canvas_bbox(blocks: list[dict[str, Any]]) -> list[float] | None:
        coords: list[list[float]] = []
        for block in blocks:
            bbox = block.get("bbox") or []
            if len(bbox) == 4:
                coords.append([float(v) for v in bbox])
        if not coords:
            return None
        max_x = max(item[2] for item in coords)
        max_y = max(item[3] for item in coords)
        if max_x <= 0 or max_y <= 0:
            return None
        return [0.0, 0.0, round(max_x, 2), round(max_y, 2)]

    @staticmethod
    def _title_from_book_id(book_id: str) -> str:
        titles = {
            "computer_network_xiexiren_7": "计算机网络 谢希仁 第7版",
            "data_structure_lidongmei_c_3": "数据结构 C语言版 第3版 李冬梅",
        }
        return titles.get(book_id, book_id)

    @staticmethod
    def _asset_url(book_id: str, relative_path: str) -> str | None:
        rel = str(relative_path or "").strip()
        if not rel:
            return None
        return f"/assets/{book_id}/{Path(rel).as_posix()}"

    @staticmethod
    def _risk_level_rank(level: str) -> int:
        return {"low": 1, "medium": 2, "high": 3}.get(str(level or "").lower(), 0)

    @staticmethod
    def _review_status_label(review_status: str) -> str:
        mapping = {
            "needs_human_or_llm_review": "待复核",
            "reviewed": "已复核",
            "unknown": "状态未知",
        }
        return mapping.get(str(review_status or "unknown"), str(review_status or "unknown"))

    def _present_page_evidence(self, page: dict[str, Any]) -> dict[str, Any]:
        book_id = str(page.get("book_id") or "")
        page_image = str(page.get("page_image") or "")
        book = self.books.get(book_id, {})
        return {
            "book_id": book_id,
            "book_title": book.get("title", book_id),
            "pdf_page": page.get("pdf_page"),
            "page_image": page_image,
            "page_image_url": self._asset_url(book_id, page_image) if book_id and page_image else None,
            "chunk_ids": page.get("chunk_ids") or [],
            "source_label": "知识点画像证据页",
            "highlight_blocks": [],
        }

    def _search_results_to_pages(self, results: list[dict[str, Any]], limit: int = 6) -> list[dict[str, Any]]:
        pages: list[dict[str, Any]] = []
        seen: set[tuple[str, int]] = set()
        for item in results:
            book_id = str(item.get("book_id") or "")
            pdf_page = int(item.get("pdf_page") or 0)
            key = (book_id, pdf_page)
            if not book_id or not pdf_page or key in seen:
                continue
            seen.add(key)
            chunk_id = str(item.get("chunk_id") or "")
            pages.append(
                {
                    "book_id": book_id,
                    "book_title": item.get("book_title") or book_id,
                    "pdf_page": pdf_page,
                    "page_image": item.get("page_image") or "",
                    "page_image_url": item.get("page_image"),
                    "chunk_ids": [chunk_id] if chunk_id else [],
                    "source_label": "教材检索命中页",
                    "highlight_blocks": [],
                }
            )
            if len(pages) >= limit:
                break
        return pages

    def _collect_profile_evidence_pages(self, profiles: list[dict[str, Any]], limit: int = 6) -> list[dict[str, Any]]:
        pages: list[dict[str, Any]] = []
        seen: set[tuple[str, int]] = set()
        for profile in profiles:
            for page in profile.get("evidence_pages") or []:
                book_id = str(page.get("book_id") or "")
                pdf_page = int(page.get("pdf_page") or 0)
                key = (book_id, pdf_page)
                if not book_id or not pdf_page or key in seen:
                    continue
                seen.add(key)
                pages.append(page)
                if len(pages) >= limit:
                    return pages
        return pages

    def _profile_confidence(self, profile: dict[str, Any]) -> dict[str, Any]:
        question_evidence = profile.get("question_evidence") or {}
        mapped_question_count = int(question_evidence.get("mapped_question_count") or 0)
        ready_question_count = int(question_evidence.get("ready_question_count") or 0)
        question_quality_signal = round(float(question_evidence.get("question_quality_signal") or 0.0), 4)
        evidence_level = str((profile.get("risk_levels") or {}).get("evidence") or "unknown")
        review_status = str(profile.get("review_status") or "unknown")
        unresolved_count = len(profile.get("unresolved_prerequisites") or [])

        level = "reference"
        if evidence_level == "low" or question_quality_signal < 0.25 or mapped_question_count < 2:
            level = "weak"

        label = "参考结论" if level == "reference" else "页证据优先"
        description = (
            "已有一定结构化画像，可用于诊断参考，但仍建议和教材页证据一起核对。"
            if level == "reference"
            else "当前画像证据偏弱，先以教材页证据和追问验证为准。"
        )

        notes: list[str] = []
        if review_status == "needs_human_or_llm_review":
            notes.append("知识点画像仍待复核，先修关系和易混关系先按参考使用。")
        if evidence_level == "high":
            notes.append("教材页证据较充足，可以直接拿来做回看与追问。")
        elif evidence_level == "medium":
            notes.append("教材页证据已具备，适合支撑教学诊断参考。")
        else:
            notes.append("教材页证据覆盖偏弱，暂时不宜过度依赖结构化关系。")
        if question_quality_signal < 0.35:
            notes.append("题目质量信号偏弱，题目映射出的先修/易混关系后续仍可能波动。")
        elif question_quality_signal < 0.6:
            notes.append("题目质量信号中等，适合做诊断参考。")
        else:
            notes.append("题目质量信号较好，题目侧支持相对稳定。")
        if unresolved_count:
            notes.append(f"仍有 {unresolved_count} 个前置概念只落在概念层，尚未稳定映射到具体知识点。")

        return {
            "level": level,
            "label": label,
            "description": description,
            "review_status": review_status,
            "review_status_label": self._review_status_label(review_status),
            "mapped_question_count": mapped_question_count,
            "ready_question_count": ready_question_count,
            "question_quality_signal": question_quality_signal,
            "evidence_level": evidence_level,
            "notes": notes,
        }

    @staticmethod
    def _default_confidence_summary() -> dict[str, Any]:
        return {
            "level": "page_only",
            "label": "仅页证据",
            "description": "还没有命中稳定知识点画像，先按教材页证据定位概念范围。",
            "review_status": "unknown",
            "review_status_label": "状态未知",
            "mapped_question_count": 0,
            "ready_question_count": 0,
            "question_quality_signal": 0.0,
            "evidence_level": "unknown",
            "notes": [
                "当前先不强行给出知识点关系结论，优先回看教材证据页。",
                "等命中更具体的知识点或补充更多题目证据后，再生成结构化诊断。",
            ],
        }

    @staticmethod
    def _normalize_text(text: str) -> str:
        return re.sub(r"\s+", "", str(text or "")).lower()

    def _match_chunk_to_layout_blocks(
        self,
        book_id: str,
        pdf_page: int,
        chunk_texts: list[str],
        focus_terms: list[str] | None = None,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        if not chunk_texts:
            return []
        return deepcopy(
            self._match_chunk_to_layout_blocks_cached(
                book_id,
                int(pdf_page),
                tuple(str(text) for text in chunk_texts if text),
                tuple(str(term) for term in (focus_terms or []) if str(term or "").strip()),
                int(limit),
            )
        )

    def _page_canvas_bbox(self, book_id: str, pdf_page: int) -> list[float] | None:
        bbox = self._page_bbox_by_page.get((book_id, pdf_page))
        return list(bbox) if bbox else None

    @staticmethod
    def _normalize_bbox(bbox: list[float] | None, page_bbox: list[float] | None) -> dict[str, float] | None:
        if not bbox or len(bbox) != 4 or not page_bbox or len(page_bbox) != 4:
            return None
        _, _, page_w, page_h = page_bbox
        if page_w <= 0 or page_h <= 0:
            return None
        x1, y1, x2, y2 = [float(v) for v in bbox]
        return {
            "left": round(max(0.0, min(1.0, x1 / page_w)), 4),
            "top": round(max(0.0, min(1.0, y1 / page_h)), 4),
            "width": round(max(0.0, min(1.0, (x2 - x1) / page_w)), 4),
            "height": round(max(0.0, min(1.0, (y2 - y1) / page_h)), 4),
        }

    def _page_chunk_texts(self, book_id: str, chunk_ids: list[str]) -> list[str]:
        if not chunk_ids:
            return []
        texts: list[str] = []
        for chunk_id in chunk_ids:
            text = self._chunk_text_by_key.get((book_id, str(chunk_id)))
            if text:
                texts.append(text)
        return texts

    @staticmethod
    def _latex_to_search_terms(latex: str) -> list[str]:
        text = str(latex or "").strip()
        if not text:
            return []
        terms: list[str] = []
        for matched in re.findall(r"\\text\{([^}]*)\}", text):
            cleaned = str(matched).strip()
            if cleaned:
                terms.append(cleaned)
        normalized = re.sub(r"\\[A-Za-z]+", " ", text)
        normalized = re.sub(r"[\{\}\[\]\(\)_\^\=\+\-\*/\\,.:;|]", " ", normalized)
        for token in re.findall(r"[A-Za-z]+(?:[A-Za-z0-9]+)?|[\u4e00-\u9fff]+", normalized):
            cleaned = token.strip()
            if cleaned and len(cleaned) >= 1:
                terms.append(cleaned)
        deduped: list[str] = []
        seen: set[str] = set()
        for term in terms:
            norm = re.sub(r"\s+", "", term).lower()
            if not norm or norm in seen:
                continue
            seen.add(norm)
            deduped.append(term)
        return deduped[:24]

    def _page_context_text(self, book_id: str, pdf_page: int, max_items: int = 2, max_chars: int = 260) -> str:
        texts = [str(item or "").strip() for item in self._chunk_texts_by_page.get((book_id, int(pdf_page)), []) if str(item or "").strip()]
        if not texts:
            return ""
        merged = " ".join(texts[: max(1, int(max_items or 2))]).strip()
        return merged[: max(40, int(max_chars or 260))]

    def _formula_asset_search_text(self, formula_asset: dict[str, Any]) -> str:
        book_id = str(formula_asset.get("book_id") or "").strip()
        pdf_page = int(formula_asset.get("pdf_page") or 0)
        latex = str(formula_asset.get("latex") or "").strip()
        caption = str(formula_asset.get("caption") or "").strip()
        section_title = str(formula_asset.get("section_title") or "").strip()
        chapter_title = str(formula_asset.get("chapter_title") or formula_asset.get("chapter") or "").strip()
        local_page_context = self._page_context_text(book_id, pdf_page, max_items=2, max_chars=260) if book_id and pdf_page else ""
        formula_terms = " ".join(self._latex_to_search_terms(latex))
        return " ".join(
            part
            for part in [caption, section_title, chapter_title, formula_terms, latex, local_page_context]
            if part
        ).strip()

    def _concept_evidence_pages(
        self,
        concept_label: str,
        subject: str | None = None,
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        return deepcopy(
            self._concept_evidence_pages_cached(
                str(concept_label or ""),
                str(subject or ""),
                int(limit),
            )
        )

    @lru_cache(maxsize=512)
    def _concept_evidence_pages_cached(
        self,
        concept_label: str,
        subject: str,
        limit: int,
    ) -> list[dict[str, Any]]:
        concept_label = str(concept_label or "").strip()
        concept_norm = self._normalize_text(concept_label)
        if not concept_norm:
            return []

        query_parts = [concept_label]
        if subject:
            query_parts.append(subject)
        evidence = self.search(" ".join(part for part in query_parts if part), limit=max(limit * 6, 12))
        if subject:
            filtered = [
                item
                for item in evidence
                if str(item.get("book_title") or "").find(subject) >= 0 or str(item.get("book_id") or "").find(subject) >= 0
            ]
            if filtered:
                evidence = filtered

        ranked_hits: list[tuple[float, dict[str, Any]]] = []
        for item in evidence:
            text = str(item.get("text") or "")
            text_norm = self._normalize_text(text)
            if concept_norm not in text_norm:
                continue

            exact_count = text_norm.count(concept_norm)
            penalty = 0.0
            if "目录" in text or "CONTENTS" in text:
                penalty += 6.0
            if "习题" in text:
                penalty += 3.0
            ranked_hits.append((exact_count * 10 + float(item.get("score") or 0.0) - penalty, item))

        # If the concept cannot be grounded by an explicit textbook mention,
        # keep the uncertainty visible instead of forcing a weak page match.
        if not ranked_hits:
            return []

        ranked_hits.sort(key=lambda item: item[0], reverse=True)
        exact_hits = [item for _, item in ranked_hits]
        pages = self._search_results_to_pages(exact_hits, limit=max(limit * 3, limit))
        for page in pages:
            page["source_label"] = f"概念前置证据页：{concept_label}"
            page["highlight_query"] = concept_label
            page["concept_label"] = concept_label
        pages = pages[:limit]
        return self._attach_page_highlights(pages)

    def _attach_page_highlights(self, pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        enriched: list[dict[str, Any]] = []
        for page in pages:
            book_id = str(page.get("book_id") or "")
            pdf_page = int(page.get("pdf_page") or 0)
            chunk_ids = [str(item) for item in (page.get("chunk_ids") or []) if item]
            chunk_texts = self._page_chunk_texts(book_id, chunk_ids)
            highlight_query = str(page.get("highlight_query") or "").strip()
            highlight_blocks = self._match_chunk_to_layout_blocks(
                book_id,
                pdf_page,
                chunk_texts,
                focus_terms=[highlight_query] if highlight_query else None,
                limit=5,
            )
            page_bbox = self._page_canvas_bbox(book_id, pdf_page)
            highlight_overlays = []
            for idx, block in enumerate(highlight_blocks, start=1):
                overlay_bbox = self._normalize_bbox(block.get("bbox"), page_bbox)
                if not overlay_bbox:
                    continue
                highlight_overlays.append(
                    {
                        "overlay_id": f"{block.get('block_id') or 'overlay'}_{idx}",
                        "block_id": block.get("block_id"),
                        "match_score": block.get("match_score"),
                        "label": f"{idx}",
                        **overlay_bbox,
                    }
                )
            enriched.append(
                {
                    **page,
                    "highlight_blocks": highlight_blocks,
                    "highlight_block_count": len(highlight_blocks),
                    "highlight_mode": "layout_text_overlap" if highlight_blocks else "page_only",
                    "page_bbox": page_bbox,
                    "highlight_overlays": highlight_overlays,
                }
            )
        return enriched

    @lru_cache(maxsize=2048)
    def _match_chunk_to_layout_blocks_cached(
        self,
        book_id: str,
        pdf_page: int,
        chunk_texts: tuple[str, ...],
        focus_terms: tuple[str, ...],
        limit: int,
    ) -> tuple[dict[str, Any], ...]:
        page_blocks = self._layout_text_blocks_by_page.get((book_id, pdf_page), [])
        if not page_blocks or not chunk_texts:
            return ()

        normalized_chunks = [self._normalize_text(text) for text in chunk_texts if text]
        if not normalized_chunks:
            return ()
        normalized_focus_terms = [self._normalize_text(term) for term in focus_terms if str(term or "").strip()]

        scored: list[tuple[float, dict[str, Any]]] = []
        for block in page_blocks:
            block_text = block["text"]
            block_norm = block["normalized_text"]
            block_tokens = block["normalized_tokens"]

            best_score = 0.0
            for chunk_norm in normalized_chunks:
                if not chunk_norm:
                    continue
                if block_norm in chunk_norm:
                    overlap = min(len(block_norm), len(chunk_norm))
                elif chunk_norm in block_norm:
                    overlap = len(chunk_norm)
                else:
                    overlap = 0
                    for token_norm in block_tokens:
                        if token_norm and token_norm in chunk_norm:
                            overlap += len(token_norm)

                score = overlap / max(len(block_norm), 1)
                if score > best_score:
                    best_score = score

            focus_hit = any(term and term in block_norm for term in normalized_focus_terms)
            if best_score >= 0.2 or focus_hit:
                scored.append(
                    (
                        best_score + (1.0 if focus_hit else 0.0),
                        {
                            "block_id": block.get("block_id"),
                            "type": block.get("type"),
                            "bbox": block.get("bbox"),
                            "text": block_text[:180],
                            "match_score": round(best_score, 4),
                            "focus_hit": focus_hit,
                        },
                    )
                )

        scored.sort(key=lambda item: item[0], reverse=True)
        return tuple(item for _, item in scored[:limit])

    def _enrich_concept_prerequisites(
        self,
        concepts: list[dict[str, Any]],
        subject: str | None = None,
        limit: int = 2,
    ) -> list[dict[str, Any]]:
        enriched: list[dict[str, Any]] = []
        for concept in concepts:
            concept_label = str(concept.get("concept_label") or "").strip()
            evidence_pages = self._concept_evidence_pages(concept_label, subject=subject, limit=limit) if concept_label else []
            enriched.append(
                {
                    **concept,
                    "evidence_pages": evidence_pages,
                    "evidence_page_count": len(evidence_pages),
                }
            )
        return enriched

    @staticmethod
    def _mastery_confidence_weight(level: str) -> float:
        return {
            "reference": 1.0,
            "weak": 0.7,
            "page_only": 0.45,
        }.get(str(level or "").lower(), 0.85)

    @staticmethod
    def _mastery_reason_weight(reason_type: str) -> float:
        return {
            "prerequisite_gap": 1.12,
            "confusion_gap": 1.08,
            "direct_gap": 1.0,
            "concept_gap": 0.95,
            "evidence_gap": 0.78,
        }.get(str(reason_type or "").lower(), 0.9)

    def _mastery_event_weight(self, point: dict[str, Any]) -> float:
        score = float(point.get("score") or 0.0)
        base = 1.0 + min(score / 40.0, 1.5)
        confidence_weight = self._mastery_confidence_weight(str(point.get("confidence_level") or ""))
        reason_weight = self._mastery_reason_weight(str(point.get("reason_type") or ""))
        return round(base * confidence_weight * reason_weight, 4)

    def _build_mastery_snapshot(self, limit: int = 8) -> dict[str, Any]:
        history = list(self._diagnosis_history)
        point_buckets: dict[str, dict[str, Any]] = {}
        subject_distribution: Counter[str] = Counter()
        reason_distribution: Counter[str] = Counter()
        recent_diagnoses: list[dict[str, Any]] = []
        bkt_mastery: dict[str, float] = {}

        for event in reversed(history):
            point = event.get("primary_weak_point") or {}
            question = str(event.get("question") or "")
            decay = self._event_decay(str(event.get("created_at") or ""))
            if len(recent_diagnoses) < 5:
                recent_diagnoses.append(
                    {
                        "event_id": event.get("event_id"),
                        "created_at": event.get("created_at"),
                        "question": question,
                        "knowledge_point": point.get("knowledge_point"),
                        "reason_label": point.get("reason_label"),
                    }
                )

            point_id = str(point.get("point_id") or "").strip()
            if not point_id:
                continue

            subject = str(point.get("subject") or "").strip() or "unknown"
            reason_label = str(point.get("reason_label") or point.get("reason_type") or "unknown")
            subject_distribution[subject] += 1
            reason_distribution[reason_label] += 1
            bkt_mastery[point_id] = self._bkt_update(
                bkt_mastery.get(point_id, -1.0),
                bool(event.get("observed_correct")),
            )

            bucket = point_buckets.setdefault(
                point_id,
                {
                    "point_id": point_id,
                    "knowledge_point": point.get("knowledge_point"),
                    "subject": point.get("subject"),
                    "chapter": point.get("chapter"),
                    "weighted_score": 0.0,
                    "hit_count": 0,
                    "reason_labels": Counter(),
                    "reason_types": Counter(),
                    "confidence_levels": Counter(),
                    "recommended_prerequisite": point.get("recommended_prerequisite"),
                    "confusion_target": point.get("confusion_target"),
                    "latest_reason_summary": point.get("reason_summary"),
                    "latest_action_hint": point.get("action_hint"),
                    "latest_question": question,
                    "last_seen_at": event.get("created_at"),
                    "review_status": point.get("review_status"),
                    "decayed_score": 0.0,
                    "mastery_probability": BKT_DEFAULTS["p_init"],
                    "latest_weakness_type": point.get("reason_type"),
                },
            )
            bucket["weighted_score"] += self._mastery_event_weight(point)
            bucket["decayed_score"] += self._mastery_event_weight(point) * decay
            bucket["hit_count"] += 1
            bucket["reason_labels"][reason_label] += 1
            bucket["reason_types"][str(point.get("reason_type") or "direct_gap")] += 1
            bucket["confidence_levels"][str(point.get("confidence_level") or "unknown")] += 1
            bucket["recommended_prerequisite"] = point.get("recommended_prerequisite") or bucket["recommended_prerequisite"]
            bucket["confusion_target"] = point.get("confusion_target") or bucket["confusion_target"]
            bucket["latest_reason_summary"] = point.get("reason_summary") or bucket["latest_reason_summary"]
            bucket["latest_action_hint"] = point.get("action_hint") or bucket["latest_action_hint"]
            bucket["latest_question"] = question or bucket["latest_question"]
            bucket["last_seen_at"] = event.get("created_at") or bucket["last_seen_at"]
            bucket["mastery_probability"] = round(bkt_mastery.get(point_id, BKT_DEFAULTS["p_init"]), 4)
            bucket["latest_weakness_type"] = point.get("reason_type") or bucket["latest_weakness_type"]

        top_weak_points: list[dict[str, Any]] = []
        for bucket in point_buckets.values():
            dominant_reason_label = bucket["reason_labels"].most_common(1)[0][0] if bucket["reason_labels"] else "unknown"
            dominant_reason_type = bucket["reason_types"].most_common(1)[0][0] if bucket["reason_types"] else "direct_gap"
            dominant_confidence_level = (
                bucket["confidence_levels"].most_common(1)[0][0] if bucket["confidence_levels"] else "unknown"
            )
            top_weak_points.append(
                {
                    "point_id": bucket["point_id"],
                    "knowledge_point": bucket["knowledge_point"],
                    "subject": bucket["subject"],
                    "chapter": bucket["chapter"],
                    "weighted_score": round(float(bucket["weighted_score"]), 4),
                    "decayed_score": round(float(bucket["decayed_score"]), 4),
                    "hit_count": int(bucket["hit_count"]),
                    "mastery_probability": round(float(bucket["mastery_probability"]), 4),
                    "mastery_prob": round(float(bucket["mastery_probability"]), 4),
                    "weakness_type": dominant_reason_type,
                    "dominant_reason_label": dominant_reason_label,
                    "dominant_confidence_level": dominant_confidence_level,
                    "recommended_prerequisite": bucket["recommended_prerequisite"],
                    "confusion_target": bucket["confusion_target"],
                    "latest_reason_summary": bucket["latest_reason_summary"],
                    "latest_action_hint": bucket["latest_action_hint"],
                    "latest_question": bucket["latest_question"],
                    "last_seen_at": bucket["last_seen_at"],
                    "last_updated": bucket["last_seen_at"],
                    "review_status": bucket["review_status"],
                }
            )

        top_weak_points.sort(
            key=lambda item: (float(item["decayed_score"]), -float(item["mastery_probability"]), int(item["hit_count"])),
            reverse=True,
        )
        message = "继续做题后，这里会逐渐收敛出你反复薄弱的知识点。"
        if top_weak_points:
            message = f"最近 {len(history)} 次诊断里，最需要优先补的是 “{top_weak_points[0]['knowledge_point']}”。"
        elif history:
            message = "已经记录诊断，但还没有稳定命中可汇总的知识点画像。"

        return {
            "tracked_event_count": len(history),
            "distinct_weak_point_count": len(point_buckets),
            "subject_distribution": dict(subject_distribution),
            "reason_distribution": dict(reason_distribution),
            "bkt_parameters": dict(BKT_DEFAULTS),
            "half_life_days": HALF_LIFE_DAYS,
            "top_weak_points": top_weak_points[:limit],
            "recent_diagnoses": recent_diagnoses,
            "message": message,
        }

    def mastery_snapshot(self, limit: int = 8) -> dict[str, Any]:
        with self._diagnosis_lock:
            return deepcopy(self._build_mastery_snapshot(limit=limit))

    def knowledge_map(self, limit: int = 10) -> dict[str, Any]:
        focus_limit = max(1, int(limit or 10))
        with self._diagnosis_lock:
            snapshot = deepcopy(self._build_mastery_snapshot(limit=max(8, focus_limit)))
        return self._build_knowledge_map(snapshot=snapshot, focus_limit=focus_limit)

    def book_graph_status(self) -> dict[str, Any]:
        return build_book_graph_status(root=self.root, books=self.books, graph_dirs=self._graph_dirs)

    def knowledge_graph_visualization(self, limit: int = 650) -> dict[str, Any]:
        return build_knowledge_graph_visualization(
            root=self.root,
            books=self.books,
            point_profiles=self.point_profiles,
            point_profiles_by_id=self.point_profiles_by_id,
            graph_dirs=self._graph_dirs,
            limit=max(50, min(int(limit or 650), 1200)),
        )

    def clear_mastery_history(self, limit: int = 8) -> dict[str, Any]:
        with self._diagnosis_lock:
            self._diagnosis_history.clear()
            self._profile_patch_history.clear()
            self._diagnosis_event_seq = 0
            self._clear_dynamic_response_caches()
            self._persist_profile_memory_state()
            return deepcopy(self._build_mastery_snapshot(limit=limit))

    def _record_mastery_event(
        self,
        question: str,
        student_answer: str,
        diagnosis: dict[str, Any],
        limit: int = 8,
    ) -> dict[str, Any]:
        with self._diagnosis_lock:
            self._diagnosis_event_seq += 1
            kt_observation = diagnosis.get("kt_observation") or {}
            observed_correct = (
                bool(kt_observation.get("observed_correct"))
                if "observed_correct" in kt_observation
                else self._infer_observation_correct(diagnosis, student_answer)
            )
            profile_patch = deepcopy(diagnosis.get("profile_patch") or {})
            if profile_patch:
                profile_patch["event_id"] = self._diagnosis_event_seq
            primary_weak_point = deepcopy(diagnosis.get("primary_weak_point") or {})
            if kt_observation.get("weakness_type") and kt_observation.get("weakness_type") != "none":
                reason_type = str(kt_observation.get("weakness_type") or "")
                reason_label, action_hint = self._weakness_type_meta(reason_type)
                primary_weak_point["reason_type"] = reason_type
                primary_weak_point["reason_label"] = reason_label
                primary_weak_point["action_hint"] = action_hint
                if diagnosis.get("dialogue_evidence", {}).get("misconception"):
                    primary_weak_point["reason_summary"] = diagnosis["dialogue_evidence"]["misconception"]
            self._diagnosis_history.append(
                {
                    "event_id": self._diagnosis_event_seq,
                    "created_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
                    "question": question,
                    "student_answer": student_answer,
                    "diagnosis_mode": diagnosis.get("diagnosis_mode"),
                    "possible_weakness": diagnosis.get("possible_weakness"),
                    "observed_correct": observed_correct,
                    "kt_observation": kt_observation,
                    "dialogue_evidence": diagnosis.get("dialogue_evidence"),
                    "primary_weak_point": primary_weak_point,
                    "weak_point_candidates": (diagnosis.get("weak_point_candidates") or [])[:3],
                    "next_action": (diagnosis.get("next_action") or [])[:4],
                }
            )
            if profile_patch:
                self._profile_patch_history.append(profile_patch)
            self._clear_dynamic_response_caches()
            self._persist_profile_memory_state()
            return deepcopy(self._build_mastery_snapshot(limit=limit))

    def learner_profile_memory(self, limit: int = 6) -> dict[str, Any]:
        with self._diagnosis_lock:
            summary = summarize_profile_memory(
                list(self._profile_patch_history),
                limit=limit,
                half_life_days=HALF_LIFE_DAYS,
            )
        summary["storage"] = {
            "patches_json": str(self._profile_patches_path),
            "summary_json": str(self._learner_profile_summary_path),
            "mastery_json": str(self._mastery_snapshot_path),
            "knowledge_graph_json": str(self._learner_knowledge_graph_path),
        }
        return summary

    def _build_route_controller(
        self,
        profile_summary: dict[str, Any] | None = None,
        primary_weak_point: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        summary = profile_summary or self.learner_profile_memory(limit=6)
        snapshot = summary.get("snapshot") or {}
        preferred_resource = str(snapshot.get("preferred_resource") or "").strip()
        dominant_weakness_type = str(snapshot.get("dominant_weakness_type") or "").strip()
        if primary_weak_point and str(primary_weak_point.get("reason_type") or "").strip():
            dominant_weakness_type = str(primary_weak_point.get("reason_type") or "").strip()

        target_route = "concept"
        route_reason = "default_concept_route"
        if dominant_weakness_type == "confusion_gap":
            target_route = "error"
            route_reason = "profile_weakness_type_confusion_gap"
        elif dominant_weakness_type == "prerequisite_gap":
            target_route = "error"
            route_reason = "profile_weakness_type_prerequisite_gap"
        elif dominant_weakness_type == "concept_gap":
            target_route = "concept"
            route_reason = "profile_weakness_type_concept_gap"

        preference_bias = None
        if preferred_resource == "visual_explanation":
            preference_bias = "visual"
        elif preferred_resource == "textbook_page":
            preference_bias = "concept"
        elif preferred_resource == "step_by_step":
            preference_bias = "error"

        return {
            "weakness_type": dominant_weakness_type or None,
            "resource_preference": preferred_resource or None,
            "learning_goal": snapshot.get("current_goal"),
            "learning_pace": snapshot.get("learning_pace"),
            "target_route": target_route,
            "route_reason": route_reason,
            "preference_bias": preference_bias,
        }

    def stats(self) -> dict[str, Any]:
        snapshot = self.mastery_snapshot(limit=5)
        return {
            "book_count": len(self.books),
            "chunk_count": len(self.chunks),
            "layout_page_count": len(self.layout_by_page),
            "point_profile_count": len(self.point_profiles),
            "question_item_count": len(self.question_items),
            "chunk_posting_token_count": len(self._chunk_postings),
            "profile_posting_token_count": len(self._profile_postings),
            "avg_chunk_length": round(self._avg_chunk_length, 2),
            "avg_profile_length": round(self._avg_profile_length, 2),
            "pagerank_node_count": len(self._pagerank_scores),
            "community_count": len(set(self._community_labels.values())),
            **self.runtime_stack_status(),
            "tracked_diagnosis_event_count": snapshot.get("tracked_event_count", 0),
            "distinct_weak_point_count": snapshot.get("distinct_weak_point_count", 0),
            "books": list(self.books.values()),
        }

    def _build_knowledge_map(self, snapshot: dict[str, Any], focus_limit: int = 10) -> dict[str, Any]:
        if not self.point_profiles:
            return {
                "overview": {
                    "message": "当前还没有可用于绘图的知识点画像。",
                    "tracked_event_count": snapshot.get("tracked_event_count", 0),
                    "distinct_weak_point_count": snapshot.get("distinct_weak_point_count", 0),
                    "focus_point_label": None,
                    "weakest_subject": None,
                    "subject_distribution": snapshot.get("subject_distribution", {}),
                    "reason_distribution": snapshot.get("reason_distribution", {}),
                },
                "stats": {"node_count": 0, "edge_count": 0, "focus_count": 0, "related_count": 0, "recent_count": 0},
                "subjects": [],
                "chapters": [],
                "nodes": [],
                "edges": [],
                "selected_node_id": None,
                "top_weak_points": [],
            }

        top_weak_points = list(snapshot.get("top_weak_points") or [])[:focus_limit]
        focus_point_ids = [
            point_id
            for point_id in (str(item.get("point_id") or "") for item in top_weak_points)
            if point_id and point_id in self.point_profiles_by_id
        ]
        focus_set = set(focus_point_ids)
        focus_by_id = {
            point_id: item
            for item in top_weak_points
            if (point_id := str(item.get("point_id") or "")) and point_id in self.point_profiles_by_id
        }
        max_weighted_score = max(
            (float(item.get("decayed_score") or item.get("weighted_score") or 0.0) for item in top_weak_points),
            default=0.0,
        ) or 1.0

        recent_point_ids: set[str] = set()
        for item in snapshot.get("recent_diagnoses") or []:
            knowledge_point = str(item.get("knowledge_point") or "")
            point_id = self.point_profile_ids_by_name.get(self._normalize_text(knowledge_point))
            if point_id and point_id in self.point_profiles_by_id:
                recent_point_ids.add(point_id)

        related_point_ids: set[str] = set()
        for point_id in focus_point_ids:
            profile = self.point_profiles_by_id.get(point_id) or {}
            for prereq in profile.get("recommended_prerequisites") or []:
                prereq_id = str(prereq.get("point_id") or "")
                if prereq_id and prereq_id in self.point_profiles_by_id:
                    related_point_ids.add(prereq_id)
            for confusion in profile.get("likely_confused_with") or []:
                confusion_id = str(confusion.get("point_id") or "")
                if confusion_id and confusion_id in self.point_profiles_by_id:
                    related_point_ids.add(confusion_id)
            for confusion in profile.get("often_confused_from") or []:
                confusion_id = str(confusion.get("point_id") or "")
                if confusion_id and confusion_id in self.point_profiles_by_id:
                    related_point_ids.add(confusion_id)
        related_point_ids -= focus_set
        spotlight_ids = focus_set | related_point_ids | recent_point_ids

        edges: list[dict[str, Any]] = []
        edge_seen: set[tuple[str, str, str]] = set()
        node_degree: Counter[str] = Counter()
        for profile in self.point_profiles:
            target_id = str(profile.get("point_id") or "")
            if not target_id:
                continue
            for prereq in profile.get("recommended_prerequisites") or []:
                source_id = str(prereq.get("point_id") or "")
                if not source_id or source_id not in self.point_profiles_by_id:
                    continue
                key = ("prerequisite", source_id, target_id)
                if key in edge_seen:
                    continue
                edge_seen.add(key)
                edges.append(
                    {
                        "source": source_id,
                        "target": target_id,
                        "type": "prerequisite",
                        "label": "先修",
                        "weight": round(float(prereq.get("prerequisite_score") or 0.0), 4),
                        "shortest_path_hint": target_id in focus_set,
                        "active": source_id in spotlight_ids or target_id in spotlight_ids,
                        "focus_link": source_id in focus_set or target_id in focus_set,
                    }
                )
                node_degree[source_id] += 1
                node_degree[target_id] += 1
            for confusion in profile.get("likely_confused_with") or []:
                target_confusion_id = str(confusion.get("point_id") or "")
                if not target_confusion_id or target_confusion_id not in self.point_profiles_by_id:
                    continue
                key = ("confusion", target_id, target_confusion_id)
                if key in edge_seen:
                    continue
                edge_seen.add(key)
                edges.append(
                    {
                        "source": target_id,
                        "target": target_confusion_id,
                        "type": "confusion",
                        "label": "易混",
                        "weight": round(float(confusion.get("tendency_score") or 0.0), 4),
                        "active": target_id in spotlight_ids or target_confusion_id in spotlight_ids,
                        "focus_link": target_id in focus_set or target_confusion_id in focus_set,
                    }
                )
                node_degree[target_id] += 1
                node_degree[target_confusion_id] += 1
            for confusion in profile.get("often_confused_from") or []:
                source_confusion_id = str(confusion.get("point_id") or "")
                if not source_confusion_id or source_confusion_id not in self.point_profiles_by_id:
                    continue
                key = ("confusion", source_confusion_id, target_id)
                if key in edge_seen:
                    continue
                edge_seen.add(key)
                edges.append(
                    {
                        "source": source_confusion_id,
                        "target": target_id,
                        "type": "confusion",
                        "label": "易混",
                        "weight": round(float(confusion.get("tendency_score") or 0.0), 4),
                        "active": source_confusion_id in spotlight_ids or target_id in spotlight_ids,
                        "focus_link": source_confusion_id in focus_set or target_id in focus_set,
                    }
                )
                node_degree[source_confusion_id] += 1
                node_degree[target_id] += 1

        subject_buckets: dict[str, dict[str, Any]] = {}
        chapter_buckets: dict[tuple[str, int, str], dict[str, Any]] = {}
        nodes: list[dict[str, Any]] = []
        for profile in self.point_profiles:
            point_id = str(profile.get("point_id") or "")
            if not point_id:
                continue

            subject = str(profile.get("subject") or "未分类")
            chapter = str(profile.get("chapter") or "未分章")
            chapter_sequence = int(profile.get("chapter_sequence") or 0)
            review_status = str(profile.get("review_status") or "unknown")
            weak_meta = focus_by_id.get(point_id, {})
            question_evidence = profile.get("question_evidence") or {}

            status = "idle"
            if point_id in focus_set:
                status = "focus"
            elif point_id in related_point_ids:
                status = "related"
            elif point_id in recent_point_ids:
                status = "recent"

            recommended_prerequisites = [
                {
                    "point_id": item.get("point_id"),
                    "knowledge_point": item.get("knowledge_point"),
                    "score": round(float(item.get("prerequisite_score") or 0.0), 4),
                }
                for item in (profile.get("recommended_prerequisites") or [])[:3]
            ]
            likely_confused_with = [
                {
                    "point_id": item.get("point_id"),
                    "knowledge_point": item.get("knowledge_point"),
                    "score": round(float(item.get("tendency_score") or 0.0), 4),
                }
                for item in (profile.get("likely_confused_with") or [])[:3]
            ]
            often_confused_from = [
                {
                    "point_id": item.get("point_id"),
                    "knowledge_point": item.get("knowledge_point"),
                    "score": round(float(item.get("tendency_score") or 0.0), 4),
                }
                for item in (profile.get("often_confused_from") or [])[:3]
            ]

            node_record = {
                "id": point_id,
                "label": profile.get("knowledge_point"),
                "subject": subject,
                "chapter": chapter,
                "chapter_key": f"{subject}::{chapter}",
                "chapter_sequence": chapter_sequence,
                "status": status,
                "degree": int(node_degree.get(point_id, 0)),
                "weighted_score": round(float(weak_meta.get("weighted_score") or 0.0), 4),
                "decayed_score": round(float(weak_meta.get("decayed_score") or weak_meta.get("weighted_score") or 0.0), 4),
                "weakness_score": round(
                    min(1.0, float(weak_meta.get("decayed_score") or weak_meta.get("weighted_score") or 0.0) / max_weighted_score),
                    4,
                )
                if focus_set
                else 0.0,
                "hit_count": int(weak_meta.get("hit_count") or 0),
                "mastery_probability": round(float(weak_meta.get("mastery_probability") or 0.0), 4),
                "mastery_prob": round(float(weak_meta.get("mastery_probability") or 0.0), 4),
                "weakness_type": weak_meta.get("weakness_type"),
                "mastery_reason_label": weak_meta.get("dominant_reason_label"),
                "mastery_confidence_level": weak_meta.get("dominant_confidence_level"),
                "latest_reason_summary": weak_meta.get("latest_reason_summary"),
                "latest_action_hint": weak_meta.get("latest_action_hint"),
                "latest_question": weak_meta.get("latest_question"),
                "last_updated": weak_meta.get("last_updated"),
                "recommended_prerequisite": weak_meta.get("recommended_prerequisite"),
                "confusion_target": weak_meta.get("confusion_target"),
                "pagerank_score": round(float(self._pagerank_scores.get(point_id, 0.0)), 6),
                "community_label": self._community_labels.get(point_id),
                "review_status": review_status,
                "review_status_label": self._review_status_label(review_status),
                "question_quality_signal": round(float(question_evidence.get("question_quality_signal") or 0.0), 4),
                "mapped_question_count": int(question_evidence.get("mapped_question_count") or 0),
                "ready_question_count": int(question_evidence.get("ready_question_count") or 0),
                "risk_levels": profile.get("risk_levels") or {},
                "recommended_prerequisites": recommended_prerequisites,
                "likely_confused_with": likely_confused_with,
                "often_confused_from": often_confused_from,
                "practice_focus": (profile.get("practice_focus") or [])[:3],
                "diagnostic_summary": profile.get("diagnostic_summary", ""),
                "evidence_pages": [self._present_page_evidence(page) for page in (profile.get("evidence_pages") or [])[:2]],
            }
            nodes.append(node_record)

            subject_bucket = subject_buckets.setdefault(
                subject,
                {"name": subject, "node_count": 0, "focus_count": 0, "related_count": 0, "recent_count": 0},
            )
            subject_bucket["node_count"] += 1
            if status in {"focus", "related", "recent"}:
                subject_bucket[f"{status}_count"] += 1

            chapter_key = (subject, chapter_sequence, chapter)
            chapter_bucket = chapter_buckets.setdefault(
                chapter_key,
                {
                    "subject": subject,
                    "chapter": chapter,
                    "chapter_sequence": chapter_sequence,
                    "node_count": 0,
                    "focus_count": 0,
                    "related_count": 0,
                    "recent_count": 0,
                },
            )
            chapter_bucket["node_count"] += 1
            if status in {"focus", "related", "recent"}:
                chapter_bucket[f"{status}_count"] += 1

        nodes.sort(
            key=lambda item: (
                item["subject"],
                int(item["chapter_sequence"]),
                {"focus": 0, "related": 1, "recent": 2, "idle": 3}.get(item["status"], 9),
                -int(item["degree"]),
                str(item["label"] or ""),
            )
        )

        subjects = sorted(
            subject_buckets.values(),
            key=lambda item: (-int(item["focus_count"]), -int(item["node_count"]), item["name"]),
        )
        chapters = sorted(
            chapter_buckets.values(),
            key=lambda item: (item["subject"], int(item["chapter_sequence"]), item["chapter"]),
        )

        weakest_subject = None
        subject_distribution = snapshot.get("subject_distribution") or {}
        if subject_distribution:
            weakest_subject = max(subject_distribution.items(), key=lambda item: item[1])[0]
        focus_point_label = None
        if focus_point_ids:
            focus_point_label = self.point_profiles_by_id.get(focus_point_ids[0], {}).get("knowledge_point")

        if focus_point_label:
            message = f"当前最需要优先补的是“{focus_point_label}”，图上已经展开它的先修链路和易混关系。"
        elif snapshot.get("tracked_event_count", 0):
            message = "已经有诊断记录，但还没有稳定聚焦到单个薄弱点，先从图上点开相关章节继续看。"
        else:
            message = "先做几道诊断题，图上会逐渐点亮你真正薄弱的知识链路。"
        recommended_learning_order: list[dict[str, Any]] = []
        if focus_point_ids:
            recommended_learning_order = [
                {
                    "point_id": point_id,
                    "knowledge_point": (self.point_profiles_by_id.get(point_id) or {}).get("knowledge_point"),
                    "pagerank_score": round(float(self._pagerank_scores.get(point_id, 0.0)), 6),
                    "community_label": self._community_labels.get(point_id),
                }
                for point_id in self._topological_learning_order(focus_point_ids[0])
            ]

        return {
            "overview": {
                "message": message,
                "tracked_event_count": snapshot.get("tracked_event_count", 0),
                "distinct_weak_point_count": snapshot.get("distinct_weak_point_count", 0),
                "focus_point_label": focus_point_label,
                "weakest_subject": weakest_subject,
                "subject_distribution": subject_distribution,
                "reason_distribution": snapshot.get("reason_distribution") or {},
                "half_life_days": snapshot.get("half_life_days"),
            },
            "stats": {
                "node_count": len(nodes),
                "edge_count": len(edges),
                "focus_count": len(focus_set),
                "related_count": len(related_point_ids),
                "recent_count": len(recent_point_ids),
            },
            "graph_algorithms": {
                "pagerank": {"computed": bool(self._pagerank_scores), "node_count": len(self._pagerank_scores)},
                "community_detection": {
                    "computed": bool(self._community_labels),
                    "community_count": len(set(self._community_labels.values())),
                },
                "topological_order": {"computed": bool(recommended_learning_order), "path_length": len(recommended_learning_order)},
            },
            "subjects": subjects,
            "chapters": chapters,
            "nodes": nodes,
            "edges": edges,
            "selected_node_id": focus_point_ids[0] if focus_point_ids else None,
            "top_weak_points": top_weak_points,
            "recommended_learning_order": recommended_learning_order,
        }

    def search(self, query: str, limit: int = 8, retrieval_mode: str = "sparse", rerank: bool = False) -> list[dict[str, Any]]:
        query = str(query or "")
        effective_limit = int(limit)
        mode = str(retrieval_mode or "sparse").lower()
        cache_payload = {
            "query": query,
            "limit": effective_limit,
            "retrieval_mode": mode,
            "rerank": bool(rerank),
            "cache_version": 2,
        }
        cached = redis_get_json(self, "search", cache_payload)
        if isinstance(cached, list):
            return cached
        if mode == "hybrid":
            result = deepcopy(self._search_hybrid_cached(query, effective_limit, bool(rerank)))
        else:
            result = deepcopy(self._search_cached(query, effective_limit))
        redis_set_json(self, "search", cache_payload, result, REDIS_SEARCH_TTL_SECONDS)
        return result

    @lru_cache(maxsize=512)
    def _search_cached(self, query: str, limit: int) -> list[dict[str, Any]]:
        results = self._sparse_chunk_results(query, limit)
        for item in results:
            item["retrieval_mode"] = "sparse"
        return results

    @lru_cache(maxsize=256)
    def _search_hybrid_cached(self, query: str, limit: int, rerank: bool) -> list[dict[str, Any]]:
        return self._hybrid_chunk_results(query=query, limit=limit, rerank=rerank)

    def _present_chunk(self, chunk: dict[str, Any], score: float) -> dict[str, Any]:
        book_id = chunk["book_id"]
        pdf_page = int(chunk["pdf_page"])
        book = self.books.get(book_id, {})
        layout_blocks = self.layout_by_page.get((book_id, pdf_page), [])[:12]
        book_dir = Path(chunk["_book_dir"])
        page_image = chunk.get("page_image")
        page_image_url = None
        if page_image:
            page_image_url = f"/assets/{book_id}/{Path(page_image).as_posix()}"

        return {
            "score": round(score, 4),
            "chunk_id": chunk["chunk_id"],
            "book_id": book_id,
            "book_title": book.get("title", book_id),
            "pdf_page": pdf_page,
            "text": chunk.get("text", ""),
            "page_image": page_image_url,
            "source_dir": str(book_dir),
            "layout_blocks": [
                {
                    "block_id": block["block_id"],
                    "type": block["type"],
                    "text": block.get("text", "")[:160],
                    "bbox": block.get("bbox"),
                }
                for block in layout_blocks
            ],
        }

    def match_profiles(
        self,
        query: str,
        limit: int = 3,
        retrieval_mode: str = "sparse",
        rerank: bool = False,
    ) -> list[dict[str, Any]]:
        query = str(query or "")
        effective_limit = int(limit)
        mode = str(retrieval_mode or "sparse").lower()
        cache_payload = {
            "query": query,
            "limit": effective_limit,
            "retrieval_mode": mode,
            "rerank": bool(rerank),
            "cache_version": 2,
        }
        cached = redis_get_json(self, "profile_match", cache_payload)
        if isinstance(cached, list):
            return cached
        if mode == "hybrid":
            result = deepcopy(self._match_profiles_hybrid_cached(query, effective_limit, bool(rerank)))
        else:
            result = deepcopy(self._match_profiles_cached(query, effective_limit))
        redis_set_json(self, "profile_match", cache_payload, result, REDIS_PROFILE_TTL_SECONDS)
        return result

    @lru_cache(maxsize=512)
    def _match_profiles_cached(self, query: str, limit: int) -> list[dict[str, Any]]:
        results = self._sparse_profile_results(query, limit)
        for item in results:
            item["retrieval_mode"] = "sparse"
        return results

    @lru_cache(maxsize=256)
    def _match_profiles_hybrid_cached(self, query: str, limit: int, rerank: bool) -> list[dict[str, Any]]:
        return self._hybrid_profile_results(query=query, limit=limit, rerank=rerank)

    @staticmethod
    def _weakness_type_meta(reason_type: str) -> tuple[str, str]:
        mapping = {
            "concept_gap": ("概念前置未落稳", "需要先补概念层理解"),
            "prerequisite_gap": ("先修链路薄弱", "先补前置点再回到当前题"),
            "confusion_gap": ("相邻知识点易混", "重点做区分练习"),
            "evidence_gap": ("证据还不够稳", "先按教材页核对后再下结论"),
            "direct_gap": ("当前知识点待强化", "直接围绕这个点补定义与题型"),
        }
        return mapping.get(reason_type, ("候选薄弱点", "先结合教材页继续核对"))

    def _summarize_weak_point_candidate(self, profile: dict[str, Any]) -> dict[str, Any]:
        confidence = profile.get("profile_confidence") or self._default_confidence_summary()
        risk_levels = profile.get("risk_levels") or {}
        unresolved = (profile.get("unresolved_prerequisites") or [])[:1]
        prereq = ((profile.get("recommended_prerequisites") or [])[:1] or [{}])[0]
        confusion = ((profile.get("likely_confused_with") or [])[:1] or [{}])[0]

        reason_type = "direct_gap"
        reason_summary = "当前回答与这个知识点最相关，建议直接围绕定义、边界和典型题型补强。"
        if unresolved:
            concept_label = unresolved[0].get("concept_label") or "前置概念"
            reason_type = "concept_gap"
            reason_summary = f"这个点的前置概念“{concept_label}”还没有稳定落到具体知识点。"
        elif risk_levels.get("prerequisite") == "high" and prereq.get("knowledge_point"):
            reason_type = "prerequisite_gap"
            reason_summary = f"更像是先修链路没站稳，建议先补“{prereq.get('knowledge_point')}”。"
        elif risk_levels.get("confusion") == "high" and confusion.get("knowledge_point"):
            reason_type = "confusion_gap"
            reason_summary = f"更像是和“{confusion.get('knowledge_point')}”混淆在了一起。"
        elif confidence.get("level") in {"weak", "page_only"} or risk_levels.get("evidence") == "low":
            reason_type = "evidence_gap"
            reason_summary = "已经命中候选知识点，但当前证据还偏弱，建议先按教材证据页核对。"

        reason_label, action_hint = self._weakness_type_meta(reason_type)
        return {
            "point_id": profile.get("point_id"),
            "knowledge_point": profile.get("knowledge_point"),
            "subject": profile.get("subject"),
            "chapter": profile.get("chapter"),
            "score": profile.get("score"),
            "reason_type": reason_type,
            "reason_label": reason_label,
            "reason_summary": reason_summary,
            "action_hint": action_hint,
            "confidence_level": confidence.get("level"),
            "confidence_label": confidence.get("label"),
            "risk_levels": risk_levels,
            "recommended_prerequisite": prereq.get("knowledge_point"),
            "confusion_target": confusion.get("knowledge_point"),
            "review_status": profile.get("review_status"),
        }

    def _candidate_from_point_id(
        self,
        point_id: str,
        matched_profiles: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        target = str(point_id or "").strip()
        if not target:
            return None
        for profile in matched_profiles:
            if str(profile.get("point_id") or "") == target:
                return self._summarize_weak_point_candidate(profile)
        profile = self.point_profiles_by_id.get(target)
        if profile:
            return self._summarize_weak_point_candidate(self._present_profile(profile, score=0.0))
        return None

    def _evaluate_diagnosis_quality(
        self,
        primary_weak_point: dict[str, Any] | None,
        matched_profiles: list[dict[str, Any]],
        recovery_plan: list[str],
        followup_question: str,
    ) -> dict[str, Any]:
        point = primary_weak_point or {}
        top_profile = matched_profiles[0] if matched_profiles else {}
        reason_type = str(point.get("reason_type") or "")
        risk_levels = top_profile.get("risk_levels") or {}
        accuracy = 0.55
        if reason_type == "prerequisite_gap" and risk_levels.get("prerequisite") == "high":
            accuracy = 0.9
        elif reason_type == "confusion_gap" and risk_levels.get("confusion") == "high":
            accuracy = 0.9
        elif reason_type == "concept_gap" and (top_profile.get("unresolved_prerequisites") or []):
            accuracy = 0.88
        elif reason_type in {"direct_gap", "evidence_gap"}:
            accuracy = 0.72

        actionability = 0.45
        if recovery_plan:
            actionability = 0.7
        if len(recovery_plan) >= 3:
            actionability = 0.84
        if any("建议学习顺序" in step or "先补前置点" in step for step in recovery_plan):
            actionability = min(0.95, actionability + 0.08)

        followup_quality = 0.5
        if "为什么" in followup_question or "区分" in followup_question or "作用" in followup_question:
            followup_quality = 0.82
        elif len(followup_question) >= 12:
            followup_quality = 0.72

        overall = round((accuracy + actionability + followup_quality) / 3.0, 4)
        return {
            "framework": "CIDDP-lite",
            "accuracy": round(accuracy, 4),
            "actionability": round(actionability, 4),
            "followup_quality": round(followup_quality, 4),
            "overall": overall,
            "overall_label": "high" if overall >= 0.8 else "medium" if overall >= 0.65 else "needs_review",
            "notes": [
                "准确性优先检查薄弱类型是否与知识图谱风险方向一致。",
                "可操作性优先检查补救步骤是否具体且可执行。",
                "追问质量优先检查追问是否能区分概念不会、先修缺口或混淆错误。",
            ],
        }

    def _present_profile(self, profile: dict[str, Any], score: float) -> dict[str, Any]:
        evidence_pages = [self._present_page_evidence(page) for page in (profile.get("evidence_pages") or [])]
        question_evidence = profile.get("question_evidence") or {}
        profile_confidence = self._profile_confidence(profile)
        unresolved_prerequisites = self._enrich_concept_prerequisites(
            (profile.get("unresolved_prerequisites") or [])[:2],
            subject=str(profile.get("subject") or ""),
            limit=2,
        )
        return {
            "score": round(score, 4),
            "point_id": profile.get("point_id"),
            "knowledge_point": profile.get("knowledge_point"),
            "subject": profile.get("subject"),
            "chapter": profile.get("chapter"),
            "review_status": profile.get("review_status", "unknown"),
            "question_evidence": {
                "mapped_question_count": int(question_evidence.get("mapped_question_count") or 0),
                "primary_question_count": int(question_evidence.get("primary_question_count") or 0),
                "ready_question_count": int(question_evidence.get("ready_question_count") or 0),
                "question_quality_signal": round(float(question_evidence.get("question_quality_signal") or 0.0), 4),
            },
            "risk_scores": profile.get("risk_scores", {}),
            "risk_levels": profile.get("risk_levels", {}),
            "recommended_prerequisites": (profile.get("recommended_prerequisites") or [])[:3],
            "unresolved_prerequisites": unresolved_prerequisites,
            "likely_confused_with": (profile.get("likely_confused_with") or [])[:3],
            "often_confused_from": (profile.get("often_confused_from") or [])[:3],
            "practice_focus": (profile.get("practice_focus") or [])[:3],
            "diagnostic_summary": profile.get("diagnostic_summary", ""),
            "profile_confidence": profile_confidence,
            "evidence_pages": evidence_pages[:3],
        }

    def _exact_profile_match(self, query: str) -> dict[str, Any] | None:
        point_id = self.point_profile_ids_by_name.get(self._normalize_text(query))
        if not point_id:
            return None
        profile = self.point_profiles_by_id.get(point_id)
        if not profile:
            return None
        return self._present_profile(profile, score=100.0)

    def hypergraph_stats(self) -> dict[str, Any]:
        if not self._hypergraph_runtime_built:
            self._ensure_hypergraph_runtime()
        return hypergraph_stats(self)

    def _search_hypergraph_nodes(
        self,
        query: str,
        limit: int = HYPER_NODE_BRANCH_LIMIT,
        node_types: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        query_tokens = tokenize(query)
        if not query_tokens:
            return []
        query_counts = Counter(query_tokens)
        ranked: list[tuple[float, dict[str, Any]]] = []
        query_norm = self._normalize_text(query)
        allowed_types = set(node_types or set())
        for node in self.hyper_nodes:
            node_type = str(node.get("node_type") or "")
            if allowed_types and node_type not in allowed_types:
                continue
            content = str(node.get("search_text") or node.get("content") or "")
            label = str(node.get("label") or "")
            text = " ".join([label, content]).strip()
            doc_counts = Counter(tokenize(text))
            sparse_score = self._bm25_score(query_counts, doc_counts, self._chunk_idf, sum(doc_counts.values()), self._avg_chunk_length or 1.0)
            lexical_bonus = 3.5 if query_norm and query_norm in self._normalize_text(text) else 0.0
            modality_bonus = 0.0
            if node_type == "FigureAsset":
                modality_bonus = 1.0
            elif node_type == "FormulaAsset":
                modality_bonus = 2.1
            elif node_type == "FigureBlock":
                modality_bonus = 0.4
            elif node_type == "ErrorPattern":
                modality_bonus = 0.8
            formula_symbol_bonus = 0.0
            if node_type == "FormulaAsset":
                query_text = str(query or "")
                if any(token in query_text for token in ["公式", "定理", "复杂度", "时延", "利用率", "带宽", "RTT", "CRC", "ASL", "loc", "O(", "T(", "f("]):
                    formula_symbol_bonus = 1.8
            score = sparse_score + lexical_bonus + modality_bonus + formula_symbol_bonus
            if score <= 0:
                continue
            payload = {
                "node_id": node.get("node_id"),
                "node_type": node_type,
                "label": label,
                "score": round(score, 6),
                "book_id": node.get("book_id"),
                "pdf_page": node.get("pdf_page"),
                "point_id": node.get("point_id"),
                "question_id": node.get("question_id"),
                "asset_url": node.get("asset_url"),
                "latex": node.get("latex"),
                "caption": node.get("caption"),
            }
            ranked.append((score, payload))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [item for _, item in ranked[:limit]]

    def _score_hyper_edge(
        self,
        edge: dict[str, Any],
        ranked_nodes: dict[str, dict[str, Any]],
        focus_point_ids: set[str] | None = None,
        query_route: str = "concept",
    ) -> dict[str, Any]:
        focus_points = set(focus_point_ids or set())
        node_ids = [str(item) for item in (edge.get("node_ids") or []) if str(item).strip()]
        hit_scores = [float((ranked_nodes.get(node_id) or {}).get("score") or 0.0) for node_id in node_ids]
        query_match = max(hit_scores, default=0.0)
        modality_types = {str((self.hyper_nodes_by_id.get(node_id) or {}).get("node_type") or "") for node_id in node_ids}
        modality_coverage = min(len(modality_types) / 4.0, 1.0)
        relation_confidence = min(float(edge.get("evidence_strength") or 0.0), 1.0)
        student_relevance = 0.0
        if focus_points:
            edge_point_ids = {
                str((self.hyper_nodes_by_id.get(node_id) or {}).get("point_id") or "")
                for node_id in node_ids
                if str((self.hyper_nodes_by_id.get(node_id) or {}).get("point_id") or "")
            }
            if edge_point_ids & focus_points:
                student_relevance = 1.0
            elif any(self._community_labels.get(point_id) in {self._community_labels.get(fp) for fp in focus_points if self._community_labels.get(fp)} for point_id in edge_point_ids):
                student_relevance = 0.5
        graph_consistency = 0.0
        edge_type = str(edge.get("edge_type") or "")
        if edge_type == "Requires":
            graph_consistency = 0.9
        elif edge_type == "Confuses":
            graph_consistency = 0.8
        elif edge_type == "VisualSupports":
            graph_consistency = 0.75
        elif edge_type == "VisualDepicts":
            graph_consistency = 0.86
        elif edge_type == "FormulaDefines":
            graph_consistency = 0.88
        elif edge_type == "Explains":
            graph_consistency = 0.7
        if "FigureAsset" in modality_types:
            modality_coverage = min(1.0, modality_coverage + 0.2)
        if "FormulaAsset" in modality_types:
            modality_coverage = min(1.0, modality_coverage + 0.25)
        route_alignment = 0.0
        if query_route == "concept" and edge_type in {"Explains", "Requires"}:
            route_alignment = 0.14
        elif query_route == "question" and edge_type == "Explains":
            route_alignment = 0.18
        elif query_route == "visual" and edge_type == "VisualDepicts":
            route_alignment = 0.42
        elif query_route == "visual" and edge_type == "VisualSupports":
            route_alignment = 0.12
        elif query_route == "formula" and edge_type == "FormulaDefines":
            route_alignment = 0.22
        elif query_route == "error" and edge_type in {"Confuses", "Requires"}:
            route_alignment = 0.36
        elif query_route == "error" and edge_type == "Explains":
            route_alignment = 0.1
        coherence_bonus = 0.0
        if edge_type in {"Explains", "VisualDepicts", "FormulaDefines", "Requires"}:
            coherence_bonus = 0.08
        if edge_type == "Confuses":
            coherence_bonus = 0.06
        fusion_bonus = 0.0
        if edge_type in {"VisualDepicts", "FormulaDefines", "Explains"} and "KnowledgePoint" in modality_types:
            fusion_bonus += 0.08
        if edge_type in {"Confuses", "Requires"} and "KnowledgePoint" in modality_types:
            fusion_bonus += 0.08
        if query_route == "visual" and "FigureAsset" in modality_types and "KnowledgePoint" in modality_types:
            fusion_bonus += 0.14
        if query_route == "error" and edge_type in {"Confuses", "Requires"}:
            fusion_bonus += 0.12
        score = (
            0.35 * query_match
            + 0.15 * modality_coverage
            + 0.20 * relation_confidence
            + 0.15 * student_relevance
            + 0.15 * graph_consistency
            + route_alignment
            + coherence_bonus
            + fusion_bonus
        )
        return {
            "edge_id": edge.get("edge_id"),
            "edge_type": edge_type,
            "label": edge.get("label"),
            "score": round(score, 6),
            "query_match_score": round(query_match, 6),
            "modality_coverage_score": round(modality_coverage, 6),
            "relation_confidence_score": round(relation_confidence, 6),
            "student_relevance_score": round(student_relevance, 6),
            "graph_consistency_score": round(graph_consistency, 6),
            "route_alignment_score": round(route_alignment, 6),
            "coherence_bonus_score": round(coherence_bonus, 6),
            "fusion_bonus_score": round(fusion_bonus, 6),
            "node_ids": node_ids,
            "build_mode": edge.get("build_mode"),
            "review_status": edge.get("review_status"),
            "source_fields": edge.get("source_fields") or [],
            "evidence_strength": edge.get("evidence_strength"),
        }

    def _expand_hypergraph_edges(
        self,
        ranked_edges: list[dict[str, Any]],
        focus_point_ids: set[str] | None = None,
        query_route: str = "concept",
    ) -> list[dict[str, Any]]:
        expanded = list(ranked_edges[:HYPER_FINAL_EDGE_LIMIT])
        seen_edge_ids = {str(item.get("edge_id") or "") for item in expanded}
        for edge in list(expanded):
            node_ids = [str(item) for item in (edge.get("node_ids") or []) if str(item).strip()]
            for node_id in node_ids:
                node = self.hyper_nodes_by_id.get(node_id) or {}
                node_type = str(node.get("node_type") or "")
                if node_type == "KnowledgePoint":
                    point_id = str(node.get("point_id") or "")
                    for prereq_id, _ in self._prereq_parents.get(point_id, [])[:1]:
                        extra_edge_id = f"requires::{prereq_id}::{point_id}"
                        if extra_edge_id in self.hyper_edges_by_id and extra_edge_id not in seen_edge_ids:
                            expanded.append(
                                self._score_hyper_edge(
                                    self.hyper_edges_by_id[extra_edge_id],
                                    {},
                                    focus_point_ids=focus_point_ids,
                                    query_route=query_route,
                                )
                            )
                            seen_edge_ids.add(extra_edge_id)
                    for confusion in (self.point_profiles_by_id.get(point_id) or {}).get("likely_confused_with") or []:
                        other_id = str(confusion.get("point_id") or "").strip()
                        extra_edge_id = f"confuses::{point_id}::{other_id}"
                        if other_id and extra_edge_id in self.hyper_edges_by_id and extra_edge_id not in seen_edge_ids:
                            expanded.append(
                                self._score_hyper_edge(
                                    self.hyper_edges_by_id[extra_edge_id],
                                    {},
                                    focus_point_ids=focus_point_ids,
                                    query_route=query_route,
                                )
                            )
                            seen_edge_ids.add(extra_edge_id)
                            break
                if node_type in {"FigureBlock", "FigureAsset", "FormulaAsset"}:
                    for extra_edge_id in self.hyper_adjacent_edge_ids.get(node_id, [])[:1]:
                        if extra_edge_id not in seen_edge_ids and extra_edge_id in self.hyper_edges_by_id:
                            expanded.append(
                                self._score_hyper_edge(
                                    self.hyper_edges_by_id[extra_edge_id],
                                    {},
                                    focus_point_ids=focus_point_ids,
                                    query_route=query_route,
                                )
                            )
                            seen_edge_ids.add(extra_edge_id)
        expanded.sort(key=lambda item: float(item.get("score") or 0.0), reverse=True)
        return expanded[:HYPER_MAX_EDGES]

    def _build_evidence_pack(
        self,
        ranked_edges: list[dict[str, Any]],
        question: str = "",
        student_answer: str = "",
        query_route: str = "concept",
    ) -> dict[str, Any]:
        node_ids: list[str] = []
        for edge in ranked_edges:
            for node_id in edge.get("node_ids") or []:
                if node_id not in node_ids:
                    node_ids.append(node_id)
        if query_route == "visual":
            priority = {"FigureAsset": 0, "KnowledgePoint": 1, "Page": 2, "TextChunk": 3}
            node_ids.sort(key=lambda node_id: priority.get(str((self.hyper_nodes_by_id.get(node_id) or {}).get("node_type") or ""), 9))
        elif query_route == "error":
            priority = {"KnowledgePoint": 0, "ErrorPattern": 1, "Question": 2, "TextChunk": 3}
            node_ids.sort(key=lambda node_id: priority.get(str((self.hyper_nodes_by_id.get(node_id) or {}).get("node_type") or ""), 9))
        node_ids = node_ids[:HYPER_MAX_NODES]
        nodes = [deepcopy(self.hyper_nodes_by_id.get(node_id) or {}) for node_id in node_ids]
        pages: list[dict[str, Any]] = []
        for node in nodes:
            if str(node.get("node_type") or "") == "Page":
                book_id = str(node.get("book_id") or "")
                pdf_page = int(node.get("pdf_page") or 0)
                if book_id and pdf_page:
                    pages.append(
                        {
                            "book_id": book_id,
                            "book_title": self.books.get(book_id, {}).get("title", book_id),
                            "pdf_page": pdf_page,
                            "page_image": "",
                            "page_image_url": None,
                            "chunk_ids": [],
                            "source_label": "Hypergraph Page Evidence",
                            "highlight_blocks": [],
                        }
                    )
        pages = self._attach_page_highlights(self._search_results_to_pages(self.search(" ".join(part for part in [question, student_answer] if part), limit=4), limit=4)) if not pages else self._attach_page_highlights(pages[:4])
        focus_points = [node for node in nodes if str(node.get("node_type") or "") == "KnowledgePoint"][:3]
        figure_nodes = [node for node in nodes if str(node.get("node_type") or "") == "FigureBlock"][:3]
        figure_assets = [node for node in nodes if str(node.get("node_type") or "") == "FigureAsset"][:4]
        formula_assets = [node for node in nodes if str(node.get("node_type") or "") == "FormulaAsset"][:4]
        return {
            "focus_point_label": (focus_points[0] or {}).get("label") if focus_points else None,
            "node_count": len(nodes),
            "edge_count": len(ranked_edges),
            "query_route": query_route,
            "nodes": nodes,
            "edges": ranked_edges[:HYPER_MAX_EDGES],
            "page_evidence": pages,
            "visual_supports": figure_nodes,
            "visual_assets": figure_assets,
            "formula_assets": formula_assets,
            "question": question or None,
            "student_answer": student_answer or None,
        }

    def _fallback_hypergraph_summary(
        self,
        *,
        query: str = "",
        question: str = "",
        student_answer: str = "",
        weak_point: str = "",
        matched_profiles: list[dict[str, Any]] | None = None,
        evidence: list[dict[str, Any]] | None = None,
        route_controller: dict[str, Any] | None = None,
        fallback_reason: str = "hypergraph_runtime_deferred",
        effective_mode: str = "profile_evidence_fallback",
    ) -> dict[str, Any]:
        resolved_query = " ".join(
            part
            for part in [
                str(query or "").strip(),
                str(question or "").strip(),
                str(student_answer or "").strip(),
                str(weak_point or "").strip(),
            ]
            if part
        ).strip()
        profile_hits = list(matched_profiles or [])
        if not profile_hits and resolved_query:
            profile_hits = self.match_profiles(resolved_query, limit=3, retrieval_mode="sparse", rerank=False)
        evidence_hits = list(evidence or [])
        if not evidence_hits and resolved_query:
            evidence_hits = self.search(resolved_query, limit=4, retrieval_mode="sparse", rerank=False)

        node_candidates = []
        nodes = []
        for profile in profile_hits[:3]:
            point_id = str(profile.get("point_id") or "").strip()
            label = str(profile.get("knowledge_point") or point_id or "未命名知识点")
            if not point_id:
                continue
            candidate = {
                "node_id": f"kp::{point_id}",
                "node_type": "KnowledgePoint",
                "label": label,
                "point_id": point_id,
                "score": round(float(profile.get("score") or 0.0), 6),
                "book_id": None,
                "pdf_page": None,
                "question_id": None,
            }
            node_candidates.append(candidate)
            nodes.append(
                {
                    "node_id": candidate["node_id"],
                    "node_type": "KnowledgePoint",
                    "label": label,
                    "point_id": point_id,
                    "subject": profile.get("subject"),
                    "chapter": profile.get("chapter"),
                    "review_status": profile.get("review_status"),
                    "content": str(profile.get("diagnostic_summary") or ""),
                }
            )

        controller = route_controller or {}
        query_route = str(controller.get("target_route") or "concept")
        page_evidence = self._attach_page_highlights(self._search_results_to_pages(evidence_hits, limit=4)) if evidence_hits else []
        page_evidence_units = [
            {
                "unit_id": f"fallback_page_unit::{page.get('book_id') or 'book'}::{page.get('pdf_page') or index + 1}",
                "chain_type": "fallback_page_evidence_unit",
                "page_scope": "textbook_page",
                "book_id": page.get("book_id"),
                "pdf_page": page.get("pdf_page"),
                "unit_score": round(0.36 + (0.08 if page.get("highlight_blocks") else 0.0), 4),
                "edge_types": [],
                "node_types": ["KnowledgePoint", "Page"] if nodes else ["Page"],
                "point_ids": [item.get("point_id") for item in nodes[:1] if item.get("point_id")],
            }
            for index, page in enumerate(page_evidence[:4])
        ]
        route_fusion = {
            "route": query_route,
            "preferred_node_types": ["KnowledgePoint", "TextChunk"],
            "preferred_edge_types": [],
            "node_type_counts": {"KnowledgePoint": len(nodes)},
            "edge_type_counts": {},
            "route_node_hit": bool(nodes),
            "route_edge_hit": False,
            "fusion_mode": "profile_evidence_fallback",
            "page_unit_count": len(page_evidence_units),
            "top_page_units": page_evidence_units[:3],
        }
        evidence_chain = {
            "chain_type": "fallback_page_chain" if page_evidence else "fallback_profile_chain",
            "chain_coherence_score": 0.42 if page_evidence else 0.24,
            "edge_type_sequence": [],
            "node_type_coverage": ["KnowledgePoint", "Page"] if page_evidence and nodes else (["Page"] if page_evidence else ["KnowledgePoint"]),
            "route_expected_edge_hit": False,
            "fusion_modules": ["knowledge_state", "page_text_grounding"] if page_evidence else ["knowledge_state"],
            "constraint_tags": {
                "page_refs": [
                    {"book_id": page.get("book_id"), "pdf_page": page.get("pdf_page")}
                    for page in page_evidence[:4]
                    if page.get("book_id") and page.get("pdf_page")
                ],
                "chapters": sorted({str(item.get("chapter") or "") for item in profile_hits[:3] if str(item.get("chapter") or "").strip()})[:4],
                "point_ids": [str(item.get("point_id") or "") for item in profile_hits[:3] if str(item.get("point_id") or "").strip()],
            },
        }
        subgraph = {
            "focus_point_label": (nodes[0] or {}).get("label") if nodes else (weak_point or None),
            "node_count": len(nodes),
            "edge_count": 0,
            "query_route": query_route,
            "nodes": nodes,
            "edges": [],
            "page_evidence": page_evidence,
            "page_evidence_units": page_evidence_units,
            "route_fusion": route_fusion,
            "evidence_chain": evidence_chain,
            "visual_supports": [],
            "question": question or None,
            "student_answer": student_answer or None,
        }
        return {
            "query": resolved_query,
            "query_route": query_route,
            "inferred_route": query_route,
            "requested_route": query_route,
            "route_source": "fallback_controller_hint" if controller else "fallback_default",
            "route_reason": controller.get("route_reason"),
            "preference_bias": controller.get("preference_bias"),
            "effective_mode": effective_mode,
            "fallback_reason": fallback_reason,
            "node_candidates": node_candidates,
            "edge_candidates": [],
            "subgraph": subgraph,
            "evidence_chain": evidence_chain,
            "route_fusion": route_fusion,
            "page_evidence_units": page_evidence_units,
            "focus_profiles": profile_hits[:3],
            "used_real_hypergraph": False,
        }

    def hypergraph_search(
        self,
        query: str,
        limit: int = 8,
        rerank: bool = False,
        expand: bool = True,
        route_controller: dict[str, Any] | None = None,
        force_build: bool = False,
    ) -> dict[str, Any]:
        if force_build:
            self._ensure_hypergraph_runtime()
            return hypergraph_search(self, query=query, limit=limit, rerank=rerank, expand=expand, route_controller=route_controller)
        if not self._hypergraph_runtime_built:
            self._ensure_hypergraph_runtime()
        return hypergraph_search(self, query=query, limit=limit, rerank=rerank, expand=expand, route_controller=route_controller)

    def hypergraph_subgraph(
        self,
        question: str,
        student_answer: str = "",
        weak_point: str = "",
        rerank: bool = True,
        route_controller: dict[str, Any] | None = None,
        force_build: bool = False,
    ) -> dict[str, Any]:
        if force_build:
            self._ensure_hypergraph_runtime()
            return hypergraph_subgraph(
                self,
                question=question,
                student_answer=student_answer,
                weak_point=weak_point,
                rerank=rerank,
                route_controller=route_controller,
            )
        if not self._hypergraph_runtime_built:
            self._ensure_hypergraph_runtime()
        return hypergraph_subgraph(
            self,
            question=question,
            student_answer=student_answer,
            weak_point=weak_point,
            rerank=rerank,
            route_controller=route_controller,
        )

    def diagnose(
        self,
        question: str,
        student_answer: str,
        track: bool = True,
        retrieval_mode: str = "sparse",
        rerank: bool = False,
    ) -> dict[str, Any]:
        mode = str(retrieval_mode or "sparse").lower()
        if mode == "hybrid":
            result = deepcopy(self._diagnose_hybrid_cached(str(question or ""), str(student_answer or ""), bool(rerank)))
        else:
            result = deepcopy(self._diagnose_cached(str(question or ""), str(student_answer or "")))
        if track and result.get("diagnosis_ready", True):
            result["mastery_snapshot"] = self._record_mastery_event(
                str(question or ""),
                str(student_answer or ""),
                result,
            )
            result["learner_profile_memory"] = self.learner_profile_memory(limit=6)
        else:
            result["mastery_snapshot"] = self.mastery_snapshot()
            result["learner_profile_memory"] = self.learner_profile_memory(limit=6)
        return result

    @lru_cache(maxsize=256)
    def _diagnose_cached(self, question: str, student_answer: str) -> dict[str, Any]:
        evidence = self.search(question + " " + student_answer, limit=3, retrieval_mode="sparse", rerank=False)
        matched_profiles = self.match_profiles(question + " " + student_answer, limit=8, retrieval_mode="sparse", rerank=False)
        return self._diagnose_from_evidence(question, student_answer, evidence, matched_profiles, "sparse")

    @lru_cache(maxsize=128)
    def _diagnose_hybrid_cached(self, question: str, student_answer: str, rerank: bool) -> dict[str, Any]:
        evidence = self.search(question + " " + student_answer, limit=8, retrieval_mode="hybrid", rerank=rerank)
        matched_profiles = self.match_profiles(
            question + " " + student_answer,
            limit=8,
            retrieval_mode="hybrid",
            rerank=rerank,
        )
        return self._diagnose_from_evidence(question, student_answer, evidence[:3], matched_profiles[:8], "hybrid_rerank" if rerank else "hybrid")

    def _diagnose_from_evidence(
        self,
        question: str,
        student_answer: str,
        evidence: list[dict[str, Any]],
        matched_profiles: list[dict[str, Any]],
        retrieval_mode: str,
    ) -> dict[str, Any]:
        combined = " ".join(item["text"] for item in evidence)
        lower_answer = student_answer.lower()

        top_profile = matched_profiles[0] if matched_profiles else None
        confidence_summary = (top_profile or {}).get("profile_confidence") or self._default_confidence_summary()
        profile_is_actionable = bool(top_profile and confidence_summary.get("level") != "weak")
        if any(word in lower_answer for word in ["不知道", "不会", "不懂", "忘了"]):
            weakness = "基础概念未激活，需要先回到定义和例子。"
            followup = "你能先用一句话说出这个概念解决的核心问题是什么吗？"
        elif len(student_answer.strip()) < 12:
            weakness = "回答过短，可能停留在记忆层，尚未形成可解释理解。"
            followup = "请补充一个例子，说明这个概念在题目中如何出现。"
        elif profile_is_actionable and (top_profile.get("risk_levels") or {}).get("confusion") == "high":
            confusion_target = ((top_profile.get("often_confused_from") or [])[:1] or [{}])[0].get("knowledge_point")
            weakness = (
                f"当前更像是高混淆型薄弱点，可能把“{top_profile.get('knowledge_point')}”"
                f"和“{confusion_target or '相邻知识点'}”混在了一起。"
            )
            followup = f"请你先区分“{top_profile.get('knowledge_point')}”和“{confusion_target or '相关知识点'}”最关键的一条差异。"
        elif profile_is_actionable and (top_profile.get("risk_levels") or {}).get("prerequisite") == "high":
            prereq = ((top_profile.get("recommended_prerequisites") or [])[:1] or [{}])[0].get("knowledge_point")
            weakness = f"更像是前置知识没有站稳，当前知识点依赖“{prereq or '前置基础'}”但迁移没有完成。"
            followup = f"如果先不答这道题，你能先解释“{prereq or '前置知识'}”在这里起什么作用吗？"
        elif any(word in combined for word in ["滑动窗口", "确认", "发送窗口"]):
            weakness = "可能混淆协议机制中的状态、窗口移动条件和确认反馈。"
            followup = "如果确认号到达但窗口右边界不能移动，可能是哪一个条件没有满足？"
        elif any(word in combined for word in ["二叉树", "树", "遍历"]):
            weakness = "可能混淆逻辑结构、存储结构和遍历过程。"
            followup = "你能区分这道题问的是树的逻辑关系，还是存储表示吗？"
        else:
            weakness = "需要通过追问确认是概念缺失、迁移失败还是粗心错误。"
            followup = "你认为这道题最关键的知识点是哪一个？为什么？"

        recovery_plan: list[str] = []
        if top_profile:
            if confidence_summary.get("level") == "weak":
                recovery_plan.append("当前画像证据偏弱，先按教材证据页逐页回看，再验证候选薄弱点。")
            prereq = ((top_profile.get("recommended_prerequisites") or [])[:1] or [{}])[0].get("knowledge_point")
            confusion_target = ((top_profile.get("likely_confused_with") or [])[:1] or [{}])[0].get("knowledge_point")
            concept_target = ((top_profile.get("unresolved_prerequisites") or [])[:1] or [{}])[0].get("concept_label")
            recovery_plan.extend(top_profile.get("practice_focus") or [])
            if concept_target:
                recovery_plan.insert(0, f"先补概念层前置：{concept_target}")
            if prereq:
                insert_at = 1 if concept_target else 0
                recovery_plan.insert(insert_at, f"先补前置点：{prereq}")
            if confusion_target:
                insert_at = 0
                if concept_target:
                    insert_at += 1
                if prereq:
                    insert_at += 1
                recovery_plan.insert(insert_at, f"重点区分：{top_profile.get('knowledge_point')} vs {confusion_target}")
        if not recovery_plan:
            recovery_plan = [
                "先阅读教材证据页，确认题目对应的是哪个概念范围。",
                "回答追问，补出定义、边界和一个反例。",
                "再做一道同知识点变式题，验证理解是否稳定。",
            ]

        evidence_pages = self._collect_profile_evidence_pages(matched_profiles, limit=6)
        concept_evidence_pages: list[dict[str, Any]] = []
        if top_profile:
            top_concepts = (top_profile.get("unresolved_prerequisites") or [])[:1]
            for concept in top_concepts:
                concept_evidence_pages.extend(concept.get("evidence_pages") or [])
        diagnosis_mode = "profile_reference" if top_profile else "evidence_fallback"
        if top_profile and confidence_summary.get("level") == "weak":
            diagnosis_mode = "weak_profile_reference"
        if not evidence_pages:
            evidence_pages = self._search_results_to_pages(evidence, limit=6)
        if concept_evidence_pages:
            evidence_pages.extend(concept_evidence_pages[:2])
        deduped_pages: list[dict[str, Any]] = []
        seen_page_keys: set[tuple[str, int]] = set()
        for page in evidence_pages:
            key = (str(page.get("book_id") or ""), int(page.get("pdf_page") or 0))
            if key in seen_page_keys:
                continue
            seen_page_keys.add(key)
            deduped_pages.append(page)
        evidence_pages = deduped_pages[:6]
        evidence_pages = self._attach_page_highlights(evidence_pages)
        weak_point_candidates = [self._summarize_weak_point_candidate(profile) for profile in matched_profiles[:3]]
        primary_weak_point = weak_point_candidates[0] if weak_point_candidates else None
        if primary_weak_point:
            candidate_name = str(primary_weak_point.get("knowledge_point") or "").strip()
            if candidate_name and all(not str(item).startswith("先确认候选薄弱点：") for item in recovery_plan):
                recovery_plan.insert(0, f"先确认候选薄弱点：{candidate_name}")
            candidate_point_id = str(primary_weak_point.get("point_id") or "")
            if candidate_point_id in self.point_profiles_by_id:
                learning_order = self._topological_learning_order(candidate_point_id)
                if len(learning_order) > 1:
                    order_labels = [
                        str((self.point_profiles_by_id.get(point_id) or {}).get("knowledge_point") or point_id)
                        for point_id in learning_order[:4]
                    ]
                    recovery_plan.append(f"建议学习顺序：{' -> '.join(order_labels)}")


        learner_profile_summary = self.learner_profile_memory(limit=6)
        route_controller = self._build_route_controller(
            profile_summary=learner_profile_summary,
            primary_weak_point=primary_weak_point,
        )
        mastery_snapshot = self.mastery_snapshot(limit=32)
        mastery_map = self._mastery_map_from_snapshot(snapshot=mastery_snapshot)
        llm_runtime = self._llm_runtime_status()
        diagnosis_runtime = (llm_runtime or {}).get("diagnosis") or {}
        use_llm_mainline = self._llm_mainline_enabled()
        if use_llm_mainline:
            hypergraph_result = self.hypergraph_subgraph(
                question=question,
                student_answer=student_answer,
                weak_point=(primary_weak_point or {}).get("knowledge_point") or "",
                rerank=True,
                route_controller=route_controller,
                force_build=True,
            )
        else:
            fallback_reason = "llm_mainline_disabled_for_latency" if diagnosis_runtime.get("enabled") else "llm_runtime_not_configured"
            hypergraph_result = self._fallback_hypergraph_summary(
                question=question,
                student_answer=student_answer,
                weak_point=(primary_weak_point or {}).get("knowledge_point") or "",
                matched_profiles=matched_profiles,
                evidence=evidence,
                route_controller=route_controller,
                fallback_reason=fallback_reason,
                effective_mode="profile_structured_fallback",
            )
        evidence_pack = hypergraph_result.get("subgraph") or {}
        evidence_pack["query_route"] = hypergraph_result.get("query_route") or evidence_pack.get("query_route")
        evidence_pack["route_fusion"] = hypergraph_result.get("route_fusion") or evidence_pack.get("route_fusion") or {}
        evidence_pack["evidence_chain"] = hypergraph_result.get("evidence_chain") or evidence_pack.get("evidence_chain") or {}
        evidence_pack["page_evidence_units"] = hypergraph_result.get("page_evidence_units") or evidence_pack.get("page_evidence_units") or []
        query_route = hypergraph_result.get("query_route") or evidence_pack.get("query_route")
        route_source = hypergraph_result.get("route_source")
        requested_route = hypergraph_result.get("requested_route")
        inferred_route = hypergraph_result.get("inferred_route")
        route_fusion = evidence_pack.get("route_fusion") or {}
        evidence_chain = evidence_pack.get("evidence_chain") or {}
        page_evidence_units = evidence_pack.get("page_evidence_units") or []
        llm_result = (
            run_structured_diagnosis(
                question=question,
                student_answer=student_answer,
                target_profile=top_profile,
                matched_profiles=matched_profiles,
                evidence_pack=evidence_pack,
                recent_state=mastery_snapshot,
            )
            if use_llm_mainline
            else {
                "ok": False,
                "llm_used": False,
                "fallback_reason": "llm_mainline_disabled_for_latency" if diagnosis_runtime.get("enabled") else "llm_runtime_not_configured",
                "diagnosis": None,
                "raw_text": None,
            }
        )
        llm_used = bool(llm_result.get("llm_used"))
        structured_confidence = round(
            min(
                0.98,
                max(
                    0.2,
                    float((matched_profiles[0] if matched_profiles else {}).get("score") or 0.0) / 25.0,
                ),
            ),
            4,
        )
        primary_point_id = str((primary_weak_point or {}).get("point_id") or "")
        subgraph_point_ids = {
            str(node.get("point_id") or "")
            for node in (evidence_pack.get("nodes") or [])
            if str(node.get("point_id") or "")
        }
        evidence_refs = [str(item.get("edge_id") or "") for item in (evidence_pack.get("edges") or [])[:8]]
        hypergraph_used = bool(
            hypergraph_result.get("used_real_hypergraph")
            or evidence_pack.get("edge_count")
            or evidence_pack.get("node_count")
        )
        fallback_reason = hypergraph_result.get("fallback_reason")
        effective_mode = str(hypergraph_result.get("effective_mode") or retrieval_mode)
        structured_diagnosis = {
            "weakness_type": (primary_weak_point or {}).get("reason_type") or "direct_gap",
            "weakness_description": (primary_weak_point or {}).get("reason_summary") or weakness,
            "primary_point_id": primary_point_id or None,
            "secondary_point_ids": [
                str(item.get("point_id") or "")
                for item in weak_point_candidates[1:3]
                if str(item.get("point_id") or "").strip()
            ],
            "error_pattern_id": self._first_error_pattern_node_id(primary_point_id) if primary_point_id else None,
            "followup_question": followup,
            "confidence": structured_confidence,
            "reasoning": (primary_weak_point or {}).get("action_hint") or "基于检索证据、知识点画像与先修关系综合判断。",
            "evidence_refs": evidence_refs,
        }
        if llm_result.get("ok") and isinstance(llm_result.get("diagnosis"), dict):
            structured_diagnosis = dict(llm_result["diagnosis"])
            structured_confidence = round(float(structured_diagnosis.get("confidence") or structured_confidence), 4)
            grounded_primary = str(structured_diagnosis.get("primary_point_id") or "")
            if grounded_primary:
                primary_point_id = grounded_primary
            effective_mode = "hypergraph_llm_diagnosis"
            diagnosis_ready = True
        elif use_llm_mainline and diagnosis_runtime.get("enabled"):
            fallback_reason = llm_result.get("fallback_reason") or fallback_reason
            effective_mode = "hypergraph_llm_error"
            diagnosis_ready = False
        else:
            fallback_reason = llm_result.get("fallback_reason") or fallback_reason
            effective_mode = str(hypergraph_result.get("effective_mode") or "profile_structured_fallback")
            diagnosis_ready = True
        if use_llm_mainline and primary_point_id and subgraph_point_ids and primary_point_id not in subgraph_point_ids:
            fallback_reason = fallback_reason or "primary_point_not_grounded_in_subgraph"
            effective_mode = "llm_suspected"
            diagnosis_ready = bool(use_llm_mainline and diagnosis_runtime.get("enabled"))
        if not (structured_diagnosis.get("evidence_refs") or []):
            structured_diagnosis["evidence_refs"] = evidence_refs
        if not str(structured_diagnosis.get("weakness_type") or "").strip():
            structured_diagnosis["weakness_type"] = (primary_weak_point or {}).get("reason_type") or "direct_gap"
        if not str(structured_diagnosis.get("weakness_description") or "").strip():
            structured_diagnosis["weakness_description"] = (primary_weak_point or {}).get("reason_summary") or weakness
        if not str(structured_diagnosis.get("followup_question") or "").strip():
            structured_diagnosis["followup_question"] = followup
        if not structured_diagnosis.get("primary_point_id") and primary_point_id:
            structured_diagnosis["primary_point_id"] = primary_point_id
        dialogue_result = run_dialogue_evidence_extraction(
            question=question,
            student_answer=student_answer,
            primary_weak_point=primary_weak_point,
            structured_diagnosis=structured_diagnosis,
            evidence_pack=evidence_pack,
            recent_state=mastery_snapshot,
            matched_profiles=matched_profiles,
        )
        dialogue_evidence = dialogue_result.get("dialogue_evidence")
        kt_observation: dict[str, Any] | None = None
        profile_patch: dict[str, Any] | None = None
        dialogue_ready = bool(dialogue_result.get("ok") and isinstance(dialogue_evidence, dict))
        profile_patch_ready = False
        profile_patch_fallback_reason: str | None = None
        if dialogue_ready:
            dialogue_point_id = str((dialogue_evidence or {}).get("point_id") or "")
            llm_point_candidate = self._candidate_from_point_id(dialogue_point_id, matched_profiles)
            if llm_point_candidate:
                primary_weak_point = llm_point_candidate
                primary_point_id = dialogue_point_id
                structured_diagnosis["primary_point_id"] = dialogue_point_id
            kt_observation = build_kt_observation(dialogue_evidence)
            profile_patch = build_profile_patch(
                dialogue_evidence=dialogue_evidence,
                kt_observation=kt_observation,
            )
            profile_patch_ready = bool(profile_patch)
            if kt_observation.get("weakness_type") and kt_observation.get("weakness_type") != "none":
                structured_diagnosis["weakness_type"] = kt_observation["weakness_type"]
                structured_diagnosis["weakness_description"] = dialogue_evidence.get("misconception") or structured_diagnosis.get("weakness_description")
                structured_diagnosis["confidence"] = max(
                    float(structured_diagnosis.get("confidence") or 0.0),
                    float(kt_observation.get("evidence_confidence") or 0.0),
                )
        else:
            dialogue_evidence = empty_dialogue_evidence_status(
                str(dialogue_result.get("fallback_reason") or "dialogue_evidence_llm_not_ready"),
                raw_text=dialogue_result.get("raw_text"),
            )
            profile_patch_fallback_reason = str(dialogue_result.get("fallback_reason") or "dialogue_evidence_llm_not_ready")
            if use_llm_mainline:
                fallback_reason = dialogue_result.get("fallback_reason") or fallback_reason
                effective_mode = "dialogue_evidence_llm_required"
                diagnosis_ready = False
            else:
                profile_patch_fallback_reason = str(dialogue_result.get("fallback_reason") or "profile_patch_requires_profile_llm")
        llm_participation_mode = (
            "diagnosis_and_profile_llm"
            if llm_used and dialogue_ready
            else "diagnosis_llm_only"
            if llm_used
            else "profile_llm_only"
            if dialogue_ready
            else "structured_fallback"
        )
        planner_summary = {
            "target_point": (primary_weak_point or {}).get("knowledge_point"),
            "learning_order": recovery_plan[:4],
            "shared_prerequisites": [],
            "high_priority_foundations": [],
            "prerequisite_coverage": None,
            "prerequisite_coverage_label": None,
            "estimated_step_count": len(recovery_plan[:4]),
        }
        if primary_point_id and primary_point_id in self.point_profiles_by_id:
            topo_order = self._topological_learning_order(
                primary_point_id,
                snapshot=mastery_snapshot,
                mastery_map=mastery_map,
            )
            coverage = self._prerequisite_coverage_score(
                primary_point_id,
                snapshot=mastery_snapshot,
                mastery_map=mastery_map,
            )
            topo_labels = [
                str((self.point_profiles_by_id.get(point_id) or {}).get("knowledge_point") or point_id)
                for point_id in topo_order[:6]
                if str((self.point_profiles_by_id.get(point_id) or {}).get("knowledge_point") or point_id).strip()
            ]
            planner_summary["learning_order"] = topo_labels or recovery_plan[:4]
            planner_summary["shared_prerequisites"] = topo_labels[:3]
            planner_summary["high_priority_foundations"] = [
                str((self.point_profiles_by_id.get(point_id) or {}).get("knowledge_point") or point_id)
                for point_id in sorted(
                    topo_order[:-1],
                    key=lambda point_id: self._learning_priority_score(point_id, snapshot=mastery_snapshot, mastery_map=mastery_map),
                    reverse=True,
                )[:3]
            ]
            planner_summary["prerequisite_coverage"] = coverage
            planner_summary["prerequisite_coverage_label"] = self._prerequisite_coverage_label(coverage)
            planner_summary["estimated_step_count"] = len(topo_order)
        critic_summary = self.critic_agent(
            {
                "structured_diagnosis": structured_diagnosis,
                "diagnosis": structured_diagnosis,
                "evidence_pack": evidence_pack,
                "page_evidence_units": page_evidence_units,
                "query_route": query_route,
            }
        )
        if llm_used and critic_summary.get("critic_verdict") == "unsupported":
            fallback_reason = fallback_reason or "critic_rejected_unsupported_diagnosis"
            effective_mode = "critic_rejected"
            diagnosis_ready = False
        resource_bundle = self.resource_recommendation_agent(
            {
                "structured_diagnosis": structured_diagnosis,
                "evidence_pack": evidence_pack,
                "page_evidence_units": page_evidence_units,
            },
            planner_summary=planner_summary,
            recommendations={},
            critic=critic_summary,
        )
        diagnosis_quality = self._evaluate_diagnosis_quality(
            primary_weak_point=primary_weak_point,
            matched_profiles=matched_profiles,
            recovery_plan=recovery_plan[:4],
            followup_question=followup,
        )
        diagnosis_trace = {
            "retrieval_mode_requested": retrieval_mode,
            "retrieval_mode_effective": effective_mode,
            "hypergraph_used": hypergraph_used,
            "llm_used": llm_used,
            "fallback_reason": fallback_reason,
            "llm_mainline_enabled": use_llm_mainline,
            "query_route": query_route,
            "route_source": route_source,
            "requested_route": requested_route,
            "inferred_route": inferred_route,
            "llm_participation_mode": llm_participation_mode,
            "matched_profile_ids": [str(item.get("point_id") or "") for item in matched_profiles],
            "edge_ids": [str(item.get("edge_id") or "") for item in (evidence_pack.get("edges") or [])],
            "page_count": len(evidence_pack.get("page_evidence") or []),
            "llm_raw_excerpt": llm_result.get("raw_text"),
            "dialogue_evidence_llm_used": dialogue_result.get("llm_used"),
            "dialogue_evidence_fallback_reason": dialogue_result.get("fallback_reason"),
            "dialogue_evidence_raw_excerpt": dialogue_result.get("raw_text"),
            "critic_verdict": critic_summary.get("critic_verdict"),
            "critic_grounded": critic_summary.get("grounded"),
        }
        status = "ready" if diagnosis_ready else "llm_required_not_ready"
        if critic_summary.get("critic_verdict") == "unsupported":
            status = "critic_rejected"
        return {
            "question": question,
            "student_answer": student_answer,
            "status": status,
            "possible_weakness": weakness,
            "followup_question": followup,
            "diagnosis_mode": diagnosis_mode,
            "retrieval_mode": retrieval_mode,
            "effective_mode": effective_mode,
            "hypergraph_used": hypergraph_used,
            "llm_used": llm_used,
            "llm_participation_mode": llm_participation_mode,
            "diagnosis_ready": diagnosis_ready,
            "fallback_reason": fallback_reason,
            "confidence_summary": confidence_summary,
            "primary_weak_point": primary_weak_point,
            "weak_point_candidates": weak_point_candidates,
            "matched_profiles": matched_profiles,
            "next_action": recovery_plan[:4],
            "diagnosis": structured_diagnosis,
            "structured_diagnosis": structured_diagnosis,
            "dialogue_evidence": dialogue_evidence,
            "dialogue_evidence_ready": dialogue_ready,
            "kt_observation": kt_observation,
            "profile_patch": profile_patch,
            "profile_patch_ready": profile_patch_ready,
            "profile_patch_fallback_reason": profile_patch_fallback_reason,
            "learner_profile_memory": learner_profile_summary,
            "llm_required": bool(use_llm_mainline),
            "diagnosis_quality": diagnosis_quality,
            "evidence": evidence,
            "evidence_pages": evidence_pages,
            "evidence_pack": evidence_pack,
            "route_controller": route_controller,
            "query_route": query_route,
            "route_source": route_source,
            "requested_route": requested_route,
            "inferred_route": inferred_route,
            "route_fusion": route_fusion,
            "evidence_chain": evidence_chain,
            "page_evidence_units": page_evidence_units,
            "planner_summary": planner_summary,
            "critic": critic_summary,
            "critic_summary": critic_summary,
            "multimodal_learning_resource": resource_bundle,
            "evaluation_summary": diagnosis_quality,
            "diagnosis_trace": diagnosis_trace,
        }

    def remedy_path(self, weak_point: str, limit: int = 1) -> dict[str, Any]:
        return deepcopy(self._remedy_path_cached(str(weak_point or ""), int(limit)))

    @staticmethod
    def _question_item_difficulty(item: dict[str, Any]) -> float:
        quality_status = str(item.get("question_quality_status") or "")
        if quality_status == "usable_but_fragile":
            return 0.25
        if quality_status == "ready":
            return -0.1
        return 0.0

    def _iter_recommendable_question_items(self):
        for item in self.question_items:
            if str(item.get("question_type") or "") != "single_choice":
                continue
            if not str(item.get("answer") or "").strip():
                continue
            if str(item.get("question_quality_handling") or "") == "exclude":
                continue
            options = item.get("options") or {}
            if not isinstance(options, dict) or len(options) < 4:
                continue
            yield item

    @staticmethod
    def _sigmoid(value: float) -> float:
        return 1.0 / (1.0 + math.exp(-value))

    @staticmethod
    def _zpd_label(expected_correct: float, lower: float = 0.35, upper: float = 0.75) -> tuple[bool, str, float]:
        score = float(expected_correct or 0.0)
        if score < lower:
            return False, "too_hard", round(lower - score, 4)
        if score > upper:
            return False, "too_easy", round(score - upper, 4)
        center = (lower + upper) / 2.0
        return True, "within_zpd", round(abs(score - center), 4)

    def critic_agent(self, diagnosis: dict[str, Any]) -> dict[str, Any]:
        return build_critic_summary(diagnosis)

    def resource_recommendation_agent(
        self,
        diagnosis: dict[str, Any],
        planner_summary: dict[str, Any] | None = None,
        recommendations: dict[str, Any] | None = None,
        critic: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return build_resource_recommendation(
            diagnosis,
            planner_summary=planner_summary,
            recommendations=recommendations,
            critic=critic,
        )

    def recommend_questions(self, weak_point: str = "", limit: int = 8) -> dict[str, Any]:
        return build_question_recommendations(self, weak_point=weak_point, limit=limit)

    def retriever_agent(
        self,
        query: str,
        retrieval_mode: str = "hybrid",
        rerank: bool = False,
        chunk_limit: int = 6,
        profile_limit: int = 4,
    ) -> dict[str, Any]:
        return build_retriever_agent_payload(
            self,
            query=query,
            retrieval_mode=retrieval_mode,
            rerank=rerank,
            chunk_limit=chunk_limit,
            profile_limit=profile_limit,
        )

    def diagnosis_agent(
        self,
        question: str,
        student_answer: str,
        retrieval_mode: str = "hybrid",
        rerank: bool = False,
        track: bool = True,
    ) -> dict[str, Any]:
        return build_diagnosis_agent_payload(
            self,
            question=question,
            student_answer=student_answer,
            retrieval_mode=retrieval_mode,
            rerank=rerank,
            track=track,
        )

    def planner_agent(self, weak_point: str, limit: int = 1) -> dict[str, Any]:
        return build_planner_agent_payload(self, weak_point=weak_point, limit=limit)

    def evaluator_agent(
        self,
        primary_weak_point: dict[str, Any] | None,
        matched_profiles: list[dict[str, Any]],
        recovery_plan: list[str],
        followup_question: str,
    ) -> dict[str, Any]:
        return build_evaluator_agent_payload(
            self,
            primary_weak_point=primary_weak_point,
            matched_profiles=matched_profiles,
            recovery_plan=recovery_plan,
            followup_question=followup_question,
        )

    def orchestrate_learning_cycle(
        self,
        question: str,
        student_answer: str,
        weak_point: str = "",
        retrieval_mode: str = "hybrid",
        rerank: bool = False,
        track: bool = True,
    ) -> dict[str, Any]:
        return build_learning_cycle_workflow(
            self,
            question=question,
            student_answer=student_answer,
            weak_point=weak_point,
            retrieval_mode=retrieval_mode,
            rerank=rerank,
            track=track,
        )
    def question_pool(self, limit: int = 20, mastered_point_ids: set[str] | None = None) -> dict[str, Any]:
        mastered = set(mastered_point_ids or set())
        items: list[dict[str, Any]] = []
        for item in self._iter_recommendable_question_items():
            options = item.get("options") or {}
            kp_refs = item.get("knowledge_point_refs") or []
            point_ids = [str(ref.get("point_id") or "") for ref in kp_refs if ref.get("point_id")]
            if point_ids and all(point_id in mastered for point_id in point_ids):
                continue
            quality_status = str(item.get("question_quality_status") or "")
            initial_b = self._question_item_difficulty(item)
            items.append(
                {
                    "item_id": item.get("question_id"),
                    "subject": item.get("subject"),
                    "question_type": item.get("question_type"),
                    "stem": item.get("stem"),
                    "options": options,
                    "correct_answer": item.get("answer"),
                    "knowledge_points": point_ids,
                    "mapping_confidence": round(float(item.get("mapping_confidence") or 0.0), 4),
                    "quality_status": quality_status,
                    "quality_weight": round(float(item.get("question_quality_weight") or 0.0), 4),
                    "initial_difficulty": round(initial_b, 4),
                }
            )
            if len(items) >= limit:
                break
        return {
            "item_count": len(items),
            "irt_mode": "bootstrap_static_pool",
            "note": "当前为 IRT/CAT 预热题池；真实 1-PL 难度参数仍需学生作答日志估计。",
            "items": items,
        }

    @lru_cache(maxsize=256)
    def _remedy_path_cached(self, weak_point: str, limit: int) -> dict[str, Any]:
        exact_profile = self._exact_profile_match(weak_point)
        matched_profiles = [exact_profile] if exact_profile else self.match_profiles(weak_point, limit=max(1, limit))
        search_evidence = [] if exact_profile else self.search(weak_point, limit=4)
        if not matched_profiles:
            fallback_pages = self._attach_page_highlights(self._search_results_to_pages(search_evidence, limit=6))
            return {
                "weak_point": weak_point,
                "matched_profiles": [],
                "recovery_path": [
                    {
                        "step_type": "evidence",
                        "title": "先回看教材证据页",
                        "reason": "当前还没有命中稳定知识点画像，先用教材页证据定位概念范围。",
                        "evidence": [],
                    },
                    {
                        "step_type": "clarify",
                        "title": "用自己的话复述定义、边界和一个反例",
                        "reason": "先把概念边界讲清楚，再决定是否需要细分到更具体的知识点。",
                        "evidence": [],
                    },
                    {
                        "step_type": "practice",
                        "title": "再做一道同章基础题验证理解",
                        "reason": "如果基础题仍不稳，再补充更具体的知识点名称继续生成结构化路径。",
                        "evidence": [],
                    },
                ],
                "confidence_summary": self._default_confidence_summary(),
                "evidence_pages": fallback_pages,
                "message": "未找到稳定知识点画像，已退回教材证据模式。",
                "remedy_mode": "evidence_fallback",
            }

        profile = matched_profiles[0]
        confidence_summary = profile.get("profile_confidence") or self._default_confidence_summary()
        profile_point_id = str(profile.get("point_id") or "")
        snapshot = self.mastery_snapshot(limit=32)
        mastery_map = self._mastery_map_from_snapshot(snapshot=snapshot)
        mastered_point_ids = {
            str(item.get("point_id") or "")
            for item in snapshot.get("top_weak_points", [])
            if float(item.get("mastery_probability") or 0.0) >= 0.9
        }
        recovery_path: list[dict[str, Any]] = []
        for concept in profile.get("unresolved_prerequisites") or []:
            recovery_path.append(
                {
                    "step_type": "concept",
                    "title": f"先补概念层前置：{concept.get('concept_label')}",
                    "reason": "这个前置点目前只稳定到了概念层，先把概念边界补清，再决定映射到哪个具体知识点。",
                    "evidence": [page.get("pdf_page") for page in (concept.get("evidence_pages") or [])],
                    "evidence_pages": concept.get("evidence_pages") or [],
                }
            )
        for prereq in profile.get("recommended_prerequisites") or []:
            recovery_path.append(
                {
                    "step_type": "prerequisite",
                    "title": f"先补前置：{prereq.get('knowledge_point')}",
                    "reason": f"该前置点的先修得分为 {prereq.get('prerequisite_score')}，且与当前弱点存在明确桥接证据。",
                    "evidence": prereq.get("sample_question_ids") or [],
                }
            )
        for confusion in profile.get("likely_confused_with") or []:
            recovery_path.append(
                {
                    "step_type": "disambiguation",
                    "title": f"重点区分：{profile.get('knowledge_point')} vs {confusion.get('knowledge_point')}",
                    "reason": f"方向化混淆倾向分数为 {confusion.get('tendency_score')}，说明这两个点在题目中容易连带出现。",
                    "evidence": confusion.get("sample_question_ids") or [],
                }
            )
        for item in profile.get("practice_focus") or []:
            recovery_path.append(
                {
                    "step_type": "practice",
                    "title": item,
                    "reason": profile.get("diagnostic_summary", ""),
                    "evidence": [],
                }
            )
        shortest_path_ids = self._shortest_remedy_path(
            profile_point_id,
            mastered_point_ids=mastered_point_ids,
            snapshot=snapshot,
            mastery_map=mastery_map,
        )
        shortest_path_steps = [
            {
                "step_type": "graph_path",
                "title": f"图谱补救路径：{(self.point_profiles_by_id.get(point_id) or {}).get('knowledge_point')}",
                "reason": "根据先修边权重计算得到的低代价补救路径节点。",
                "evidence": [],
            }
            for point_id in shortest_path_ids
            if point_id in self.point_profiles_by_id
        ]
        if shortest_path_steps:
            recovery_path = shortest_path_steps + recovery_path

        if confidence_summary.get("level") == "weak":
            recovery_path.insert(
                0,
                {
                    "step_type": "evidence",
                    "title": "先按教材证据页核对这个薄弱点",
                    "reason": "当前知识点画像仍待复核，先用教材页证据确认概念范围，再采纳结构化关系。",
                    "evidence": [],
                },
            )

        evidence_pages = list(profile.get("evidence_pages") or self._search_results_to_pages(search_evidence, limit=6))
        for concept in (profile.get("unresolved_prerequisites") or [])[:1]:
            evidence_pages.extend(concept.get("evidence_pages") or [])
        deduped_pages: list[dict[str, Any]] = []
        seen_page_keys: set[tuple[str, int]] = set()
        for page in evidence_pages:
            key = (str(page.get("book_id") or ""), int(page.get("pdf_page") or 0))
            if key in seen_page_keys:
                continue
            seen_page_keys.add(key)
            deduped_pages.append(page)
        evidence_pages = deduped_pages[:6]
        evidence_pages = self._attach_page_highlights(evidence_pages)
        message = f"已基于“{profile.get('knowledge_point')}”生成补救路径。"
        if confidence_summary.get("level") == "weak":
            message = f"已基于“{profile.get('knowledge_point')}”生成补救路径，但当前仍建议优先核对教材证据页。"
        prerequisite_coverage = None
        prerequisite_coverage_label = None
        if profile_point_id in self.point_profiles_by_id:
            prerequisite_coverage = self._prerequisite_coverage_score(
                profile_point_id,
                snapshot=snapshot,
                mastery_map=mastery_map,
            )
            prerequisite_coverage_label = self._prerequisite_coverage_label(prerequisite_coverage)

        return {
            "weak_point": weak_point,
            "matched_profiles": matched_profiles,
            "recovery_path": recovery_path[:6],
            "confidence_summary": confidence_summary,
            "evidence_pages": evidence_pages,
            "message": message,
            "remedy_mode": "profile_reference" if confidence_summary.get("level") != "weak" else "weak_profile_reference",
            "graph_path": [
                {
                    "point_id": point_id,
                    "knowledge_point": (self.point_profiles_by_id.get(point_id) or {}).get("knowledge_point"),
                    "mastery_probability": round(self._point_mastery_probability(point_id, snapshot=snapshot, mastery_map=mastery_map), 4),
                    "mastery_prob": round(self._point_mastery_probability(point_id, snapshot=snapshot, mastery_map=mastery_map), 4),
                    "weakness_type": (mastery_map.get(point_id) or {}).get("weakness_type"),
                    "last_updated": (mastery_map.get(point_id) or {}).get("last_updated"),
                    "pagerank_score": round(float(self._pagerank_scores.get(point_id, 0.0)), 6),
                    "community_label": self._community_labels.get(point_id),
                }
                for point_id in shortest_path_ids
                if point_id in self.point_profiles_by_id
            ],
            "topological_order": [
                {
                    "point_id": point_id,
                    "knowledge_point": (self.point_profiles_by_id.get(point_id) or {}).get("knowledge_point"),
                    "mastery_probability": round(self._point_mastery_probability(point_id, snapshot=snapshot, mastery_map=mastery_map), 4),
                    "mastery_prob": round(self._point_mastery_probability(point_id, snapshot=snapshot, mastery_map=mastery_map), 4),
                    "weakness_type": (mastery_map.get(point_id) or {}).get("weakness_type"),
                    "last_updated": (mastery_map.get(point_id) or {}).get("last_updated"),
                }
                for point_id in self._topological_learning_order(profile_point_id, snapshot=snapshot, mastery_map=mastery_map)
                if point_id in self.point_profiles_by_id
            ]
            if profile_point_id in self.point_profiles_by_id
            else [],
            "prerequisite_coverage": prerequisite_coverage,
            "prerequisite_coverage_label": prerequisite_coverage_label,
        }


