"""FastAPI application factory. One runtime (FAISS + BM25 + LLM stages) built at startup."""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from eki.api.errors import register_error_handlers
from eki.api.middleware import register_middleware
from eki.api.rate_limit import SlidingWindowLimiter
from eki.api.routers import auth, health, query, release
from eki.api.settings import ApiSettings
from eki.config import Settings
from eki.release import prompt_version
from eki.runtime import Runtime, build_runtime, load_settings

logger = logging.getLogger("eki.api")


def settings_from_env() -> Settings:
    """Docker path: EKI_CONFIG / EKI_PROVIDERS name the YAMLs, EKI_INDEX_DIR the snapshot."""
    return load_settings(os.environ.get("EKI_CONFIG"), os.environ.get("EKI_PROVIDERS"))


def create_app(
    settings: Settings | None = None,
    *,
    runtime: Runtime | None = None,
    api_settings: ApiSettings | None = None,
) -> FastAPI:
    api = api_settings or ApiSettings()
    jwt_secret = api.resolve_secret()  # raises outside tests when EKI_JWT_SECRET is missing
    if runtime is None and settings is None:
        settings = settings_from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.runtime = runtime if runtime is not None else build_runtime(settings)
        rt: Runtime = app.state.runtime
        app.state.prompt_version = prompt_version()
        logger.info(
            "runtime ready: index=%s llm=%s embeddings=%s mode=%s frontend=%s",
            rt.index.index_version,
            rt.settings.llm_model,
            rt.settings.embedding_model,
            rt.settings.retrieval.mode,
            app.state.frontend_mounted,
        )
        yield

    app = FastAPI(
        title="Enterprise Knowledge Intelligence",
        version="0.1.0",
        docs_url="/docs" if api.docs_enabled else None,
        description=(
            "Sign in with POST /auth/login, paste access_token into Authorize, "
            "then POST /api/query. GET /api/release reports what is served."
        ),
        redoc_url=None,
        # Swagger needs the schema: both follow EKI_API_DOCS (default: hidden in prod).
        openapi_url="/openapi.json" if api.docs_enabled else None,
        lifespan=lifespan,
    )
    app.state.api_settings = api
    app.state.jwt_secret = jwt_secret
    app.state.frontend_mounted = False
    app.state.query_limiter = SlidingWindowLimiter(api.api_rate_limit_per_minute)
    app.state.login_limiter = SlidingWindowLimiter(api.login_rate_limit_per_minute)

    register_error_handlers(app)
    register_middleware(app, max_body_bytes=api.api_max_body_bytes, docs_enabled=api.docs_enabled)
    if api.cors_origin_list:
        from fastapi.middleware.cors import CORSMiddleware

        app.add_middleware(
            CORSMiddleware,
            allow_origins=api.cors_origin_list,
            allow_methods=["GET", "POST"],
            allow_headers=["Authorization", "Content-Type", "X-Trace-Id"],
        )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(query.router)
    app.include_router(release.router)

    if api.frontend_dir.is_dir() and (api.frontend_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=api.frontend_dir, html=True), name="frontend")
        app.state.frontend_mounted = True
    return app


def app_from_env() -> FastAPI:
    """`uvicorn --factory eki.api.app:app_from_env`."""
    return create_app(settings_from_env())
