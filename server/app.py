from __future__ import annotations

from pathlib import Path
from mimetypes import guess_type
from urllib.parse import unquote

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

try:
    from .kb import BookKnowledgeBase
    from .runtime_config import build_runtime_profile
except ImportError:  # pragma: no cover - direct script execution fallback
    from kb import BookKnowledgeBase
    from runtime_config import build_runtime_profile


ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
BOOK_KB_ROOT = WORKSPACE / "data" / "book_kb"
WEB_ROOT = ROOT / "web"
FRONTEND_ROOT = ROOT / "frontend"
FRONTEND_DIST_ROOT = FRONTEND_ROOT / "dist"
KB = BookKnowledgeBase(BOOK_KB_ROOT)


def runtime_profile_payload() -> dict:
    runtime_status = KB.runtime_stack_status()
    return build_runtime_profile(
        root=ROOT,
        frontend_root=FRONTEND_ROOT,
        frontend_dist_root=FRONTEND_DIST_ROOT,
        web_root=WEB_ROOT,
        runtime_status=runtime_status,
    )


class DiagnoseRequest(BaseModel):
    question: str = ""
    student_answer: str = ""
    track: bool = True
    retrieval_mode: str = "sparse"
    rerank: bool = False


def parse_bool(value: object, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off", ""}:
        return False
    return default


def parse_int(value: object, default: int, minimum: int = 1, maximum: int | None = None) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    parsed = max(minimum, parsed)
    if maximum is not None:
        parsed = min(parsed, maximum)
    return parsed


def resolve_relative_file(root: Path, relative_path: str) -> Path | None:
    if not root.exists():
        return None
    safe_root = root.resolve()
    candidate = (safe_root / relative_path).resolve()
    if candidate != safe_root and safe_root not in candidate.parents:
        return None
    if not candidate.exists() or not candidate.is_file():
        return None
    return candidate


def resolve_book_asset(relative_path: str) -> Path | None:
    relative = Path(unquote(relative_path))
    parts = relative.parts
    if len(parts) < 2:
        return None
    book_id = parts[0]
    book = KB.books.get(book_id)
    if not book:
        return None
    book_root = Path(book["dir"]).resolve()
    asset_path = (book_root / Path(*parts[1:])).resolve()
    if asset_path != book_root and book_root not in asset_path.parents:
        return None
    if not asset_path.exists() or not asset_path.is_file():
        return None
    return asset_path


def frontend_index_path() -> Path:
    return WEB_ROOT / "index.html"


def react_index_path() -> Path:
    return FRONTEND_DIST_ROOT / "index.html"


def typed_file_response(path: Path) -> FileResponse:
    media_type = guess_type(path.name)[0]
    if path.suffix == ".js":
        media_type = "text/javascript"
    elif path.suffix == ".mjs":
        media_type = "text/javascript"
    elif path.suffix == ".css":
        media_type = "text/css"
    elif path.suffix == ".svg":
        media_type = "image/svg+xml"
    elif path.suffix == ".html":
        media_type = "text/html"
    return FileResponse(path, media_type=media_type)


def serve_static_path(path: str) -> FileResponse:
    normalized = path.lstrip("/")

    if not normalized:
        return typed_file_response(frontend_index_path())

    if normalized.startswith("assets/"):
        dist_asset = resolve_relative_file(FRONTEND_DIST_ROOT, normalized)
        if dist_asset:
            return typed_file_response(dist_asset)
        book_asset = resolve_book_asset(normalized[len("assets/") :])
        if book_asset:
            return typed_file_response(book_asset)
        web_asset = resolve_relative_file(WEB_ROOT, normalized)
        if web_asset:
            return typed_file_response(web_asset)
        raise HTTPException(status_code=404, detail="Asset not found")

    dist_file = resolve_relative_file(FRONTEND_DIST_ROOT, normalized)
    if dist_file:
        return typed_file_response(dist_file)

    web_file = resolve_relative_file(WEB_ROOT, normalized)
    if web_file:
        return typed_file_response(web_file)

    if normalized == "app" or normalized.startswith("app/"):
        if react_index_path().exists():
            return typed_file_response(react_index_path())
        raise HTTPException(status_code=404, detail="React app is not built")

    raise HTTPException(status_code=404, detail="File not found")


app = FastAPI(
    title="EduForge408",
    summary="408 personalized learning agent backend",
    version="1.0.0",
)


@app.get("/api/stats")
def stats() -> dict:
    payload = KB.stats()
    payload["runtime_profile"] = runtime_profile_payload()
    return payload


@app.get("/api/runtime-profile")
def runtime_profile() -> dict:
    return runtime_profile_payload()


@app.get("/api/runtime-stack-status")
def runtime_stack_status() -> dict:
    return KB.runtime_stack_status()


@app.post("/api/runtime-cache/clear")
def clear_runtime_cache(namespace: str = "") -> dict:
    return KB.clear_runtime_caches(namespace=str(namespace or "").strip() or None)


@app.post("/api/vector-store/sync")
def sync_vector_store(
    corpus_type: str = "all",
    rebuild: bool = False,
) -> dict:
    return KB.sync_vector_store(
        corpus_type=str(corpus_type or "all"),
        rebuild=parse_bool(rebuild, default=False),
    )


@app.post("/api/object-store/ensure-bucket")
def ensure_object_store_bucket() -> dict:
    return KB.ensure_object_store_bucket()


@app.get("/api/search")
def search(
    q: str = "",
    limit: int = Query(default=8, ge=1, le=100),
    retrieval_mode: str = "sparse",
    rerank: bool = False,
) -> dict:
    effective_limit = parse_int(limit, default=8, minimum=1, maximum=100)
    effective_rerank = parse_bool(rerank, default=False)
    results = KB.search(q, limit=effective_limit, retrieval_mode=retrieval_mode, rerank=effective_rerank)
    effective_mode = results[0].get("retrieval_mode") if results else retrieval_mode
    fallback_reason = results[0].get("fallback_reason") if results else None
    return {
        "query": q,
        "retrieval_mode": retrieval_mode,
        "rerank": effective_rerank,
        "result_type": "node",
        "effective_mode": effective_mode,
        "fallback_reason": fallback_reason,
        "results": results,
    }


@app.post("/api/diagnose")
def diagnose(request: DiagnoseRequest) -> dict:
    result = KB.diagnose(
        question=request.question,
        student_answer=request.student_answer,
        track=parse_bool(request.track, default=True),
        retrieval_mode=request.retrieval_mode,
        rerank=parse_bool(request.rerank, default=False),
    )
    if not result.get("diagnosis_ready", True):
        raise HTTPException(
            status_code=503,
            detail={
                "message": "LLM diagnosis mainline is not ready",
                "effective_mode": result.get("effective_mode"),
                "fallback_reason": result.get("fallback_reason"),
                "llm_required": True,
                "diagnosis_ready": False,
            },
        )
    return result


@app.get("/api/mastery")
def mastery(limit: int = Query(default=8, ge=1, le=100)) -> dict:
    return KB.mastery_snapshot(limit=parse_int(limit, default=8, minimum=1, maximum=100))


@app.get("/api/learner-profile-memory")
def learner_profile_memory(limit: int = Query(default=6, ge=1, le=50)) -> dict:
    return KB.learner_profile_memory(limit=parse_int(limit, default=6, minimum=1, maximum=50))


@app.post("/api/mastery/reset")
def reset_mastery() -> dict:
    return KB.clear_mastery_history()


@app.get("/api/knowledge-map")
def knowledge_map(limit: int = Query(default=10, ge=1, le=100)) -> dict:
    return KB.knowledge_map(limit=parse_int(limit, default=10, minimum=1, maximum=100))


@app.get("/api/book-graph-status")
def book_graph_status() -> dict:
    return KB.book_graph_status()


@app.get("/api/knowledge-graph/visualization")
def knowledge_graph_visualization(limit: int = Query(default=650, ge=50, le=1200)) -> dict:
    return KB.knowledge_graph_visualization(limit=parse_int(limit, default=650, minimum=50, maximum=1200))


@app.get("/api/remedy")
def remedy(
    weak_point: str = "",
    limit: int = Query(default=1, ge=1, le=20),
) -> dict:
    return KB.remedy_path(weak_point=weak_point, limit=parse_int(limit, default=1, minimum=1, maximum=20))


@app.get("/api/question-pool")
def question_pool(limit: int = Query(default=20, ge=1, le=100)) -> dict:
    return KB.question_pool(limit=parse_int(limit, default=20, minimum=1, maximum=100))


@app.get("/api/recommend-questions")
def recommend_questions(
    weak_point: str = "",
    limit: int = Query(default=8, ge=1, le=50),
) -> dict:
    return KB.recommend_questions(weak_point=weak_point, limit=parse_int(limit, default=8, minimum=1, maximum=50))


@app.get("/api/agent-workflow")
def agent_workflow(
    question: str = "",
    student_answer: str = "",
    weak_point: str = "",
    retrieval_mode: str = "hybrid",
    rerank: bool = False,
    track: bool = False,
) -> dict:
    return KB.orchestrate_learning_cycle(
        question=question,
        student_answer=student_answer,
        weak_point=weak_point,
        retrieval_mode=retrieval_mode,
        rerank=parse_bool(rerank, default=False),
        track=parse_bool(track, default=False),
    )


@app.get("/api/hypergraph/stats")
def hypergraph_stats() -> dict:
    return KB.hypergraph_stats()


@app.get("/api/hypergraph/search")
def hypergraph_search(
    q: str = "",
    limit: int = Query(default=8, ge=1, le=50),
    rerank: bool = False,
    expand: bool = True,
) -> dict:
    return KB.hypergraph_search(
        query=q,
        limit=parse_int(limit, default=8, minimum=1, maximum=50),
        rerank=parse_bool(rerank, default=False),
        expand=parse_bool(expand, default=True),
    )


@app.get("/api/hypergraph/subgraph")
def hypergraph_subgraph(
    question: str = "",
    student_answer: str = "",
    weak_point: str = "",
    rerank: bool = True,
) -> dict:
    return KB.hypergraph_subgraph(
        question=question,
        student_answer=student_answer,
        weak_point=weak_point,
        rerank=parse_bool(rerank, default=True),
    )


@app.get("/")
def root() -> FileResponse:
    return typed_file_response(frontend_index_path())


@app.get("/legacy.html")
def legacy_frontend() -> FileResponse:
    return typed_file_response(WEB_ROOT / "index.html")


@app.get("/app")
def react_frontend() -> FileResponse:
    if not react_index_path().exists():
        raise HTTPException(status_code=404, detail="React app is not built")
    return typed_file_response(react_index_path())


@app.get("/{full_path:path}")
def frontend(full_path: str) -> FileResponse:
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found")
    return serve_static_path(full_path)


def main() -> None:
    print("EduForge408 running at http://127.0.0.1:8866")
    print(f"Loaded KB root: {BOOK_KB_ROOT}")
    print(KB.stats())
    print(runtime_profile_payload()["summary"])
    uvicorn.run(app, host="127.0.0.1", port=8866, log_level="info")


if __name__ == "__main__":
    main()
