from __future__ import annotations

import json
import os
from typing import Any
from urllib import error, request

import numpy as np


DEFAULT_ARK_EMBEDDING_BASE_URL = "https://ark.cn-beijing.volces.com/api/coding/v3"
DEFAULT_ARK_EMBEDDING_MODEL = "doubao-embedding-vision"
DEFAULT_ARK_EMBEDDING_BATCH_SIZE = 32


def embedding_runtime_status(kb) -> dict[str, Any]:
    provider, model_name, api_key, base_url, source = _resolve_embedding_config(kb)
    return {
        "enabled": bool(kb._embedding_backend_ready),
        "backend": kb._embedding_backend_name,
        "model_path": str(kb._embedding_model_path) if kb._embedding_model_path else None,
        "provider": provider or None,
        "model": model_name or None,
        "base_url": base_url or None,
        "config_source": source,
        "api_key_present": bool(api_key),
        "error": kb._embedding_init_error,
    }


def ensure_embedding_backend(kb) -> bool:
    if kb._embedding_backend_ready:
        return True
    if kb._embedding_init_attempted:
        return False
    kb._embedding_init_attempted = True

    provider, model_name, api_key, base_url, source = _resolve_embedding_config(kb)
    if provider == "ark" and model_name and api_key and base_url:
        kb._embedding_backend = {
            "provider": provider,
            "model": model_name,
            "api_key": api_key,
            "base_url": base_url,
            "source": source,
        }
        kb._embedding_backend_name = "ark_http_embeddings"
        kb._embedding_backend_ready = True
        return True

    model_path = kb._embedding_model_path
    if not model_path:
        kb._embedding_init_error = "No remote Ark embedding config or local BGE embedding model path configured."
        return False
    try:
        from sentence_transformers import SentenceTransformer

        kb._embedding_backend = SentenceTransformer(str(model_path), device="cpu")
        kb._embedding_backend_name = "sentence_transformers"
        kb._embedding_backend_ready = True
        return True
    except Exception as exc:
        kb._embedding_init_error = f"{type(exc).__name__}: {exc}"
        kb._embedding_backend_ready = False
        kb._embedding_backend = None
        return False


def encode_texts(kb, texts: list[str]) -> np.ndarray | None:
    if not texts or not ensure_embedding_backend(kb):
        return None
    try:
        if kb._embedding_backend_name == "ark_http_embeddings":
            vectors = _ark_embed(
                api_key=str(kb._embedding_backend.get("api_key") or ""),
                base_url=str(kb._embedding_backend.get("base_url") or ""),
                model=str(kb._embedding_backend.get("model") or ""),
                texts=texts,
            )
            matrix = np.asarray(vectors, dtype=np.float32)
        else:
            embeddings = kb._embedding_backend.encode(
                texts,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
            if embeddings is None:
                return None
            matrix = np.asarray(embeddings, dtype=np.float32)
        if matrix.ndim == 1:
            matrix = matrix.reshape(1, -1)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        norms = np.maximum(norms, 1e-12)
        return matrix / norms
    except Exception as exc:
        kb._embedding_init_error = f"{type(exc).__name__}: {exc}"
        return None


def _resolve_embedding_config(kb) -> tuple[str, str, str, str, str]:
    model_name = (
        str(os.environ.get("EDUFORGE_ARK_EMBEDDING_MODEL", "")).strip()
        or str(os.environ.get("ARK_EMBEDDING_MODEL", "")).strip()
        or str(os.environ.get("DOUBAO_EMBEDDING_MODEL", "")).strip()
        or DEFAULT_ARK_EMBEDDING_MODEL
    )
    api_key = (
        str(os.environ.get("EDUFORGE_ARK_EMBEDDING_API_KEY", "")).strip()
        or str(os.environ.get("ARK_API_KEY", "")).strip()
        or str(os.environ.get("DOUBAO_API_KEY", "")).strip()
        or str(os.environ.get("VOLCES_API_KEY", "")).strip()
    )
    base_url = (
        str(os.environ.get("EDUFORGE_ARK_EMBEDDING_BASE_URL", "")).strip()
        or str(os.environ.get("ARK_EMBEDDING_BASE_URL", "")).strip()
        or str(os.environ.get("DOUBAO_EMBEDDING_BASE_URL", "")).strip()
        or DEFAULT_ARK_EMBEDDING_BASE_URL
    )
    if api_key:
        return "ark", model_name, api_key, base_url, "eduforge_ark_env"
    return "", "", "", "", "missing"


def _ark_embed(*, api_key: str, base_url: str, model: str, texts: list[str]) -> list[list[float]]:
    url = f"{base_url.rstrip('/')}/embeddings"
    vectors: list[list[float]] = []
    for start in range(0, len(texts), DEFAULT_ARK_EMBEDDING_BATCH_SIZE):
        batch = texts[start : start + DEFAULT_ARK_EMBEDDING_BATCH_SIZE]
        body = json.dumps({"model": model, "input": batch}, ensure_ascii=False).encode("utf-8")
        req = request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        with request.urlopen(req, timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8"))
        data = payload.get("data") or []
        batch_vectors = [item.get("embedding") for item in data if isinstance(item, dict) and item.get("embedding") is not None]
        if len(batch_vectors) != len(batch):
            raise ValueError(f"Ark embedding count mismatch: expected {len(batch)}, got {len(batch_vectors)}")
        vectors.extend(batch_vectors)
    return vectors
