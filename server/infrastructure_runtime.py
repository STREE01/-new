from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from typing import Any

try:
    import psycopg
except Exception as exc:  # pragma: no cover - optional dependency
    psycopg = None  # type: ignore[assignment]
    PSYCOPG_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"
else:  # pragma: no cover - import side effect only
    PSYCOPG_IMPORT_ERROR = None

try:
    from minio import Minio
except Exception as exc:  # pragma: no cover - optional dependency
    Minio = None  # type: ignore[assignment]
    MINIO_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"
else:  # pragma: no cover - import side effect only
    MINIO_IMPORT_ERROR = None


REDIS_NAMESPACE_DEFAULT = "eduforge408"
REDIS_SEARCH_TTL_SECONDS = 600
REDIS_PROFILE_TTL_SECONDS = 900
PGVECTOR_META_TABLE = "eduforge_vector_meta"
PGVECTOR_TABLES = {
    "chunk": "eduforge_chunk_vectors",
    "profile": "eduforge_profile_vectors",
}


def redis_runtime_status(kb) -> dict[str, Any]:
    return {
        "enabled": bool(kb._redis_ready),
        "url_configured": bool(str(kb._redis_url or "").strip()),
        "backend": kb._redis_backend_name,
        "namespace": kb._redis_namespace,
        "error": kb._redis_init_error,
    }


def minio_runtime_status(kb) -> dict[str, Any]:
    status = {
        "enabled": False,
        "endpoint_configured": bool(str(kb._minio_endpoint or "").strip()),
        "bucket_configured": bool(str(kb._minio_bucket or "").strip()),
        "client_available": Minio is not None,
        "backend": kb._minio_backend_name,
        "bucket_name": kb._minio_bucket or None,
        "secure": bool(kb._minio_secure),
        "bucket_exists": False,
        "error": kb._minio_init_error or MINIO_IMPORT_ERROR,
    }
    if not status["endpoint_configured"] or not status["bucket_configured"] or Minio is None:
        return status
    if ensure_minio_backend(kb):
        status["enabled"] = True
        status["backend"] = kb._minio_backend_name
        status["bucket_exists"] = bool(kb._minio_bucket_exists)
        status["error"] = None
    return status


def ensure_redis_backend(kb) -> bool:
    if kb._redis_ready:
        return True
    if kb._redis_init_attempted:
        return False
    kb._redis_init_attempted = True

    redis_url = str(kb._redis_url or "").strip()
    if not redis_url:
        kb._redis_init_error = "EDUFORGE_REDIS_URL is not configured."
        return False
    try:
        from redis import Redis
    except Exception as exc:  # pragma: no cover - optional dependency
        kb._redis_init_error = f"{type(exc).__name__}: {exc}"
        return False
    try:
        client = Redis.from_url(
            redis_url,
            decode_responses=False,
            socket_connect_timeout=1.0,
            socket_timeout=1.0,
        )
        client.ping()
    except Exception as exc:
        kb._redis_init_error = f"{type(exc).__name__}: {exc}"
        kb._redis_client = None
        kb._redis_ready = False
        return False
    kb._redis_client = client
    kb._redis_backend_name = "redis_py"
    kb._redis_ready = True
    kb._redis_init_error = None
    return True


def redis_get_json(kb, namespace: str, payload: dict[str, Any]) -> Any | None:
    if not ensure_redis_backend(kb):
        return None
    key = _redis_cache_key(kb, namespace, payload)
    try:
        raw = kb._redis_client.get(key)
    except Exception as exc:
        kb._redis_init_error = f"{type(exc).__name__}: {exc}"
        kb._redis_ready = False
        return None
    if not raw:
        return None
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return json.loads(str(raw))
    except Exception:
        return None


def redis_set_json(kb, namespace: str, payload: dict[str, Any], value: Any, ttl_seconds: int) -> bool:
    if not ensure_redis_backend(kb):
        return False
    key = _redis_cache_key(kb, namespace, payload)
    body = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    try:
        kb._redis_client.setex(key, max(int(ttl_seconds or 1), 1), body.encode("utf-8"))
        return True
    except Exception as exc:
        kb._redis_init_error = f"{type(exc).__name__}: {exc}"
        kb._redis_ready = False
        return False


def clear_redis_namespace(kb, namespace: str | None = None) -> dict[str, Any]:
    if not ensure_redis_backend(kb):
        return {
            "ok": False,
            "namespace": namespace or "*",
            "deleted_count": 0,
            "reason": kb._redis_init_error or "redis_not_ready",
        }
    scope = str(namespace or "").strip()
    pattern = (
        f"{kb._redis_namespace}:{scope}:*"
        if scope
        else f"{kb._redis_namespace}:*"
    )
    deleted = 0
    try:
        for key in kb._redis_client.scan_iter(match=pattern, count=200):
            deleted += int(kb._redis_client.delete(key) or 0)
    except Exception as exc:
        kb._redis_init_error = f"{type(exc).__name__}: {exc}"
        kb._redis_ready = False
        return {
            "ok": False,
            "namespace": scope or "*",
            "deleted_count": deleted,
            "reason": kb._redis_init_error,
        }
    return {
        "ok": True,
        "namespace": scope or "*",
        "deleted_count": deleted,
        "reason": None,
    }


def ensure_minio_backend(kb, create_bucket: bool = False) -> bool:
    if kb._minio_ready:
        return True
    if kb._minio_init_attempted and not create_bucket:
        return False
    kb._minio_init_attempted = True
    if Minio is None:
        kb._minio_init_error = MINIO_IMPORT_ERROR or "minio_not_available"
        return False
    endpoint = str(kb._minio_endpoint or "").strip()
    bucket = str(kb._minio_bucket or "").strip()
    access_key = str(kb._minio_access_key or "").strip()
    secret_key = str(kb._minio_secret_key or "").strip()
    if not endpoint or not bucket or not access_key or not secret_key:
        kb._minio_init_error = "MinIO endpoint, bucket, access key, or secret key is not configured."
        return False
    try:
        client = Minio(
            endpoint,
            access_key=access_key,
            secret_key=secret_key,
            secure=bool(kb._minio_secure),
        )
        exists = bool(client.bucket_exists(bucket))
        if not exists and create_bucket:
            client.make_bucket(bucket)
            exists = True
        kb._minio_client = client
        kb._minio_backend_name = "minio_py"
        kb._minio_bucket_exists = exists
        kb._minio_ready = True
        kb._minio_init_error = None
        return True
    except Exception as exc:
        kb._minio_client = None
        kb._minio_ready = False
        kb._minio_bucket_exists = False
        kb._minio_init_error = f"{type(exc).__name__}: {exc}"
        return False


def ensure_minio_bucket(kb) -> dict[str, Any]:
    ready = ensure_minio_backend(kb, create_bucket=True)
    return {
        "ok": bool(ready),
        "bucket_name": kb._minio_bucket or None,
        "bucket_exists": bool(kb._minio_bucket_exists),
        "reason": None if ready else kb._minio_init_error or "minio_not_ready",
    }


def postgres_runtime_status(kb) -> dict[str, Any]:
    status = {
        "enabled": False,
        "dsn_configured": bool(str(kb._postgres_dsn or "").strip()),
        "driver": "psycopg",
        "driver_available": psycopg is not None,
        "error": kb._postgres_init_error or PSYCOPG_IMPORT_ERROR,
    }
    if not status["dsn_configured"] or psycopg is None:
        return status
    try:
        with _postgres_connect(kb) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        kb._postgres_ready = True
        kb._postgres_init_error = None
        status["enabled"] = True
        status["error"] = None
        return status
    except Exception as exc:
        kb._postgres_ready = False
        kb._postgres_init_error = f"{type(exc).__name__}: {exc}"
        status["error"] = kb._postgres_init_error
        return status


def pgvector_runtime_status(kb) -> dict[str, Any]:
    base_status = {
        "enabled": False,
        "vector_backend_mode": kb._vector_backend_mode,
        "dsn_configured": bool(str(kb._postgres_dsn or "").strip()),
        "driver_available": psycopg is not None,
        "vector_extension_installed": False,
        "tables": {
            corpus_type: {
                "table_name": table_name,
                "synced": False,
                "row_count": 0,
                "dimension": None,
                "updated_at": None,
            }
            for corpus_type, table_name in PGVECTOR_TABLES.items()
        },
        "error": kb._pgvector_init_error or PSYCOPG_IMPORT_ERROR,
    }
    if not base_status["dsn_configured"] or psycopg is None:
        return base_status
    try:
        with _postgres_connect(kb) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT EXISTS(SELECT 1 FROM pg_extension WHERE extname = 'vector')")
                extension_ready = bool((cur.fetchone() or [False])[0])
                base_status["vector_extension_installed"] = extension_ready
                if not extension_ready:
                    base_status["error"] = "pgvector extension is not installed."
                    return base_status
                meta_rows = _read_pgvector_meta(cur)
        base_status["enabled"] = True
        base_status["error"] = None
        for row in meta_rows:
            corpus_type = str(row.get("corpus_type") or "")
            if corpus_type not in base_status["tables"]:
                continue
            base_status["tables"][corpus_type] = {
                "table_name": str(row.get("table_name") or base_status["tables"][corpus_type]["table_name"]),
                "synced": True,
                "row_count": int(row.get("row_count") or 0),
                "dimension": int(row.get("dimension") or 0) or None,
                "updated_at": row.get("updated_at"),
            }
        kb._pgvector_init_error = None
        return base_status
    except Exception as exc:
        kb._pgvector_init_error = f"{type(exc).__name__}: {exc}"
        base_status["error"] = kb._pgvector_init_error
        return base_status


def sync_pgvector_corpus(kb, corpus_type: str, rebuild: bool = False) -> dict[str, Any]:
    corpus_type = str(corpus_type or "").strip().lower()
    if corpus_type not in PGVECTOR_TABLES:
        return {
            "ok": False,
            "corpus_type": corpus_type,
            "reason": "unsupported_corpus_type",
        }
    if psycopg is None:
        kb._pgvector_init_error = PSYCOPG_IMPORT_ERROR or "psycopg_not_available"
        return {
            "ok": False,
            "corpus_type": corpus_type,
            "reason": kb._pgvector_init_error,
        }
    if not ensure_postgres_backend(kb):
        return {
            "ok": False,
            "corpus_type": corpus_type,
            "reason": kb._postgres_init_error or "postgres_not_ready",
        }
    if not kb._ensure_embedding_backend():
        return {
            "ok": False,
            "corpus_type": corpus_type,
            "reason": kb._embedding_init_error or "embedding_backend_not_ready",
        }

    matrix, records = _pgvector_corpus_payload(kb, corpus_type)
    if matrix is None or matrix.size == 0 or not records:
        return {
            "ok": False,
            "corpus_type": corpus_type,
            "reason": "empty_corpus_or_embeddings",
        }
    dimension = int(matrix.shape[1])
    table_name = PGVECTOR_TABLES[corpus_type]

    try:
        with _postgres_connect(kb) as conn:
            with conn.cursor() as cur:
                cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
                _ensure_pgvector_meta_table(cur)
                existing_meta = _read_pgvector_meta(cur, corpus_type=corpus_type)
                existing_dimension = int((existing_meta[0] or {}).get("dimension") or 0) if existing_meta else 0
                should_rebuild = bool(rebuild or (existing_dimension and existing_dimension != dimension))
                if should_rebuild:
                    cur.execute(f"DROP TABLE IF EXISTS {table_name}")
                cur.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS {table_name} (
                        doc_index INTEGER PRIMARY KEY,
                        doc_key TEXT NOT NULL UNIQUE,
                        label TEXT,
                        content TEXT NOT NULL,
                        embedding vector({dimension}) NOT NULL,
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cur.execute(f"TRUNCATE TABLE {table_name}")
                rows = [
                    (
                        int(record["doc_index"]),
                        str(record["doc_key"]),
                        str(record["label"] or ""),
                        str(record["content"] or ""),
                        _vector_literal(matrix[record["doc_index"]]),
                    )
                    for record in records
                ]
                cur.executemany(
                    f"""
                    INSERT INTO {table_name} (doc_index, doc_key, label, content, embedding, updated_at)
                    VALUES (%s, %s, %s, %s, %s::vector, NOW())
                    """,
                    rows,
                )
                cur.execute(
                    f"""
                    INSERT INTO {PGVECTOR_META_TABLE} (corpus_type, table_name, dimension, row_count, updated_at)
                    VALUES (%s, %s, %s, %s, NOW())
                    ON CONFLICT (corpus_type) DO UPDATE
                    SET table_name = EXCLUDED.table_name,
                        dimension = EXCLUDED.dimension,
                        row_count = EXCLUDED.row_count,
                        updated_at = EXCLUDED.updated_at
                    """,
                    (corpus_type, table_name, dimension, len(rows)),
                )
        kb._pgvector_init_error = None
        kb._clear_process_response_caches()
        return {
            "ok": True,
            "corpus_type": corpus_type,
            "table_name": table_name,
            "row_count": len(records),
            "dimension": dimension,
            "rebuild": bool(rebuild),
            "synced_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "vector_store_runtime": pgvector_runtime_status(kb),
        }
    except Exception as exc:
        kb._pgvector_init_error = f"{type(exc).__name__}: {exc}"
        return {
            "ok": False,
            "corpus_type": corpus_type,
            "table_name": table_name,
            "reason": kb._pgvector_init_error,
        }


def pgvector_search(kb, corpus_type: str, query_vector, limit: int) -> list[tuple[int, float]] | None:
    corpus_type = str(corpus_type or "").strip().lower()
    if corpus_type not in PGVECTOR_TABLES or not str(kb._postgres_dsn or "").strip() or psycopg is None:
        return None
    table_name = PGVECTOR_TABLES[corpus_type]
    vector_literal = _vector_literal(query_vector)
    try:
        with _postgres_connect(kb) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT doc_index, 1 - (embedding <=> %s::vector) AS score
                    FROM {table_name}
                    ORDER BY embedding <=> %s::vector
                    LIMIT %s
                    """,
                    (vector_literal, vector_literal, max(int(limit or 1), 1)),
                )
                rows = cur.fetchall()
        kb._pgvector_init_error = None
        return [(int(row[0]), float(row[1])) for row in rows]
    except Exception as exc:
        kb._pgvector_init_error = f"{type(exc).__name__}: {exc}"
        return None


def ensure_postgres_backend(kb) -> bool:
    if kb._postgres_ready:
        return True
    if kb._postgres_init_attempted:
        return False
    kb._postgres_init_attempted = True
    if not str(kb._postgres_dsn or "").strip():
        kb._postgres_init_error = "EDUFORGE_POSTGRES_DSN is not configured."
        return False
    if psycopg is None:
        kb._postgres_init_error = PSYCOPG_IMPORT_ERROR or "psycopg_not_available"
        return False
    try:
        with _postgres_connect(kb) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        kb._postgres_ready = True
        kb._postgres_init_error = None
        return True
    except Exception as exc:
        kb._postgres_ready = False
        kb._postgres_init_error = f"{type(exc).__name__}: {exc}"
        return False


def _postgres_connect(kb):
    return psycopg.connect(str(kb._postgres_dsn or ""), autocommit=True)


def _redis_cache_key(kb, namespace: str, payload: dict[str, Any]) -> str:
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    return f"{kb._redis_namespace}:{namespace}:{digest}"


def _ensure_pgvector_meta_table(cur) -> None:
    cur.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {PGVECTOR_META_TABLE} (
            corpus_type TEXT PRIMARY KEY,
            table_name TEXT NOT NULL,
            dimension INTEGER NOT NULL,
            row_count INTEGER NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )


def _read_pgvector_meta(cur, corpus_type: str | None = None) -> list[dict[str, Any]]:
    cur.execute(f"SELECT to_regclass('{PGVECTOR_META_TABLE}')")
    exists = (cur.fetchone() or [None])[0]
    if not exists:
        return []
    if corpus_type:
        cur.execute(
            f"""
            SELECT corpus_type, table_name, dimension, row_count, updated_at
            FROM {PGVECTOR_META_TABLE}
            WHERE corpus_type = %s
            """,
            (corpus_type,),
        )
    else:
        cur.execute(
            f"""
            SELECT corpus_type, table_name, dimension, row_count, updated_at
            FROM {PGVECTOR_META_TABLE}
            ORDER BY corpus_type
            """
        )
    rows = []
    for corpus, table_name, dimension, row_count, updated_at in cur.fetchall():
        rows.append(
            {
                "corpus_type": corpus,
                "table_name": table_name,
                "dimension": dimension,
                "row_count": row_count,
                "updated_at": updated_at.isoformat() if hasattr(updated_at, "isoformat") else updated_at,
            }
        )
    return rows


def _pgvector_corpus_payload(kb, corpus_type: str):
    if corpus_type == "chunk":
        matrix = kb._chunk_dense_embeddings()
        records = [
            {
                "doc_index": idx,
                "doc_key": str((kb.chunks[idx] or {}).get("chunk_id") or idx),
                "label": str((kb.chunks[idx] or {}).get("chunk_id") or ""),
                "content": str(kb._chunk_corpus_texts[idx] or ""),
            }
            for idx in range(len(kb.chunks))
        ]
        return matrix, records
    matrix = kb._profile_dense_embeddings()
    records = [
        {
            "doc_index": idx,
            "doc_key": str((kb.point_profiles[idx] or {}).get("point_id") or idx),
            "label": str((kb.point_profiles[idx] or {}).get("knowledge_point") or ""),
            "content": str(kb._profile_corpus_texts[idx] or ""),
        }
        for idx in range(len(kb.point_profiles))
    ]
    return matrix, records


def _vector_literal(vector_like) -> str:
    return "[" + ",".join(f"{float(value):.8f}" for value in vector_like) + "]"
