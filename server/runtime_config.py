from __future__ import annotations

import os
from pathlib import Path
from typing import Any


TRUE_VALUES = {"1", "true", "yes", "on"}
TARGET_STACK = "React + Vite + FastAPI + PostgreSQL/pgvector + Redis + MinIO + LangGraph（或轻量自编排）"


def env_bool(name: str, default: bool = False) -> bool:
    raw = str(os.environ.get(name, "")).strip().lower()
    if not raw:
        return default
    return raw in TRUE_VALUES


def env_text(name: str) -> str | None:
    raw = str(os.environ.get(name, "")).strip()
    return raw or None


def any_configured(*values: str | None) -> bool:
    return any(str(value or "").strip() for value in values)


def build_runtime_profile(
    *,
    root: Path,
    frontend_root: Path,
    frontend_dist_root: Path,
    web_root: Path,
    runtime_status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    postgres_dsn = env_text("EDUFORGE_POSTGRES_DSN")
    redis_url = env_text("EDUFORGE_REDIS_URL")
    minio_endpoint = env_text("EDUFORGE_MINIO_ENDPOINT")
    minio_bucket = env_text("EDUFORGE_MINIO_BUCKET")
    orchestration_mode = env_text("EDUFORGE_ORCHESTRATION_MODE") or "lightweight_builtin"
    vector_backend = env_text("EDUFORGE_VECTOR_BACKEND") or "local_memory"
    llm_mainline_enabled = env_bool("EDUFORGE_ENABLE_LLM_MAINLINE", default=False)

    scaffold_files = {
        "requirements": (root / "requirements.txt").exists(),
        "stack1_env_example": (root / ".env.stack1.example").exists(),
        "stack1_compose": (root / "docker-compose.stack1.yml").exists(),
    }
    frontend_dist_ready = (frontend_dist_root / "index.html").exists()
    live = dict(runtime_status or {})
    redis_runtime = live.get("redis_runtime") or {}
    postgres_runtime = live.get("postgres_runtime") or {}
    pgvector_runtime = live.get("pgvector_runtime") or {}

    implemented = [
        "React + Vite frontend entry",
        "core React workbench replaces legacy web/app.js runtime ownership",
        "FastAPI backend entry",
        "lightweight built-in agent orchestration",
        "jieba + BM25 sparse retrieval baseline",
        "graph analytics + BKT-style mastery update",
    ]
    scaffolded = [
        "PostgreSQL/pgvector local compose service",
        "Redis local compose service",
        "MinIO local compose service",
        "runtime stack profile reporting",
    ]
    not_yet_integrated = [
        "persistent pgvector-backed retrieval path",
        "Redis-backed production cache/session path",
        "MinIO-backed object storage path",
        "full LangGraph state-machine orchestration",
    ]

    if bool(redis_runtime.get("enabled")):
        implemented.append("Redis optional second-level retrieval cache")
        scaffolded = [item for item in scaffolded if item != "Redis local compose service"]
        not_yet_integrated = [item for item in not_yet_integrated if item != "Redis-backed production cache/session path"]

    pgvector_tables = ((pgvector_runtime.get("tables") or {}) if isinstance(pgvector_runtime, dict) else {}) or {}
    pgvector_synced = any(bool((item or {}).get("synced")) for item in pgvector_tables.values()) if isinstance(pgvector_tables, dict) else False
    if bool(postgres_runtime.get("enabled")):
        implemented.append("PostgreSQL optional runtime connectivity")
        scaffolded = [item for item in scaffolded if item != "PostgreSQL/pgvector local compose service"]
    if bool(pgvector_runtime.get("enabled")) and pgvector_synced:
        implemented.append("pgvector optional persistent vector store")
        not_yet_integrated = [item for item in not_yet_integrated if item != "persistent pgvector-backed retrieval path"]

    return {
        "target_stack": TARGET_STACK,
        "summary": {
            "frontend": "React + Vite",
            "backend": "FastAPI",
            "orchestration_mode": orchestration_mode,
            "vector_backend": vector_backend,
            "storage_mode": "local_files_and_in_memory",
            "frontend_is_pure_html": False,
            "frontend_has_legacy_bridge": False,
            "legacy_web_fallback_available": True,
            "llm_mainline_enabled": llm_mainline_enabled,
            "frontend_dist_ready": frontend_dist_ready,
        },
        "alignment": {
            "implemented": implemented,
            "scaffolded": scaffolded,
            "not_yet_integrated": not_yet_integrated,
        },
        "frontend": {
            "root": str(frontend_root),
            "dist_root": str(frontend_dist_root),
            "legacy_web_root": str(web_root),
            "legacy_bridge_file": str(web_root / "app.js"),
            "legacy_web_role": "static fallback, auth pages, and historical assets only",
            "react_workbench_owns_runtime": True,
            "dist_ready": frontend_dist_ready,
        },
        "backend": {
            "app_entry": str(root / "server" / "app.py"),
            "start_script": str(root / "start.ps1"),
            "default_host": "127.0.0.1",
            "default_port": 8866,
        },
        "infrastructure": {
            "postgres": {
                "configured": any_configured(postgres_dsn),
                "dsn_env": "EDUFORGE_POSTGRES_DSN",
                "expected_role": "metadata + pgvector retrieval store",
            },
            "redis": {
                "configured": any_configured(redis_url),
                "url_env": "EDUFORGE_REDIS_URL",
                "expected_role": "cache + short-lived session/state",
            },
            "minio": {
                "configured": any_configured(minio_endpoint, minio_bucket),
                "endpoint_env": "EDUFORGE_MINIO_ENDPOINT",
                "bucket_env": "EDUFORGE_MINIO_BUCKET",
                "expected_role": "page assets + exported artifacts",
            },
        },
        "retrieval": {
            "default_online_mode": "sparse_or_profile_fallback",
            "hybrid_dense_mode_requires_local_model_dir": True,
            "rerank_requires_local_model_dir": True,
            "llm_mainline_requires_explicit_opt_in": True,
        },
        "runtime_status": live,
        "scaffold_files": scaffold_files,
    }
