import os

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from starlette.middleware.base import RequestResponseEndpoint

from app.api.auth import router as auth_router
from app.api.conversations import router as conversations_router
from app.api.qa import router as qa_router
from app.db.session import session_factory

app = FastAPI(title="Knowledge Agent API")
web_origin = os.getenv("WEB_ORIGIN")
if web_origin:
    app.add_middleware(CORSMiddleware, allow_origins=[web_origin], allow_credentials=True,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"],
                       allow_headers=["Content-Type", "X-CSRF-Token"])
app.include_router(auth_router)
app.include_router(conversations_router)
app.include_router(qa_router)


@app.middleware("http")
async def disable_api_caching(request: Request, call_next: RequestResponseEndpoint) -> Response:
    response = await call_next(request)
    if request.url.path == "/api" or request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.get("/health/live")
def liveness() -> dict[str, str]:
    return {"status": "alive"}


@app.get("/health/ready")
def readiness() -> dict[str, str]:
    try:
        with session_factory()().connection() as connection:
            connection.execute(text("SELECT 1"))
        from app.api.qa import get_models, get_qdrant
        get_qdrant().get_collections()
        get_models()
        with httpx.Client(timeout=2, trust_env=False, follow_redirects=False) as client:
            for name in ("LLM_BASE_URL", "EMBEDDING_BASE_URL"):
                response = client.get(os.environ[name])
                if (response.status_code >= 500 and response.status_code != 501) or response.is_redirect:
                    raise RuntimeError(f"{name} unavailable")
    except Exception:
        raise HTTPException(503, "dependencies unavailable") from None
    return {"status": "ready"}
