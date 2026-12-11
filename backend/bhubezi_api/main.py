"""Application factory: middleware, routers, error handling, start-up."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import DuplicateKeyError, PyMongoError
from starlette.middleware.base import BaseHTTPMiddleware

from . import __version__
from .config import get_settings
from .db import ensure_indexes, get_db, ping
from .media import MediaUnavailable, get_media
from .media_migration import run_if_due as migrate_media_if_due
from .monitoring import init_monitoring
from .routes import auth, comms, feedback, images, network, pings, social, verification
from .security import AuthNotConfigured
from .seed import seed_reference_data
from .testaccounts import count_stale, sweep_if_due

logger = logging.getLogger("bhubezi.api")


async def _startup() -> None:
    settings = get_settings()
    if not settings.database_configured:
        logger.warning("MONGODB_URI is not set - data requests will answer 503 until it is configured")
        return
    if settings.jwt_secret is None:
        logger.error("JWT_SECRET is not set - signing in is disabled until it is configured")
    db = get_db()
    await ensure_indexes(db)
    await seed_reference_data(db)


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        await _startup()
    except PyMongoError as exc:  # a cold database must not stop the process from serving /health
        logger.error("Start-up database step failed: %s", exc)
    yield


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """API responses are never cached or framed; images opt into public caching."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api"):
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Referrer-Policy", "no-referrer")
            response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
            response.headers.setdefault("Cache-Control", "no-store")
        return response


def create_app() -> FastAPI:
    init_monitoring()
    settings = get_settings()
    docs_url = "/api/docs" if settings.docs_enabled else None
    openapi_url = "/api/openapi.json" if settings.docs_enabled else None

    app = FastAPI(
        title="Bhubezi API",
        version=__version__,
        lifespan=lifespan,
        docs_url=docs_url,
        openapi_url=openapi_url,
        redoc_url=None,
        debug=False,
    )

    if settings.cors_origins:
        # The frontend and API share one origin on Vercel, so this is only for local setups.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_credentials=False,  # bearer tokens, not cookies
            allow_methods=["GET", "POST", "PUT", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-Bhubezi-E2E"],
        )
    app.add_middleware(SecurityHeadersMiddleware)

    @app.exception_handler(RequestValidationError)
    async def on_validation_error(_: Request, exc: RequestValidationError):
        parts = []
        for error in exc.errors()[:3]:
            location = ".".join(str(item) for item in error.get("loc", [])[1:]) or "input"
            parts.append(f"{location}: {error.get('msg', 'invalid')}")
        return JSONResponse(status_code=422, content={"detail": "; ".join(parts)})

    @app.exception_handler(DuplicateKeyError)
    async def on_duplicate(_: Request, __: DuplicateKeyError):
        return JSONResponse(status_code=409, content={"detail": "That already exists"})

    @app.exception_handler(AuthNotConfigured)
    async def on_auth_unconfigured(_: Request, __: AuthNotConfigured):
        return JSONResponse(status_code=503, content={"detail": "Sign-in is not configured on the server"})

    @app.exception_handler(PyMongoError)
    async def on_database_error(_: Request, exc: PyMongoError):
        logger.error("Database error: %s", exc)
        return JSONResponse(status_code=503, content={"detail": "The network is busy. Please try again shortly."})

    @app.exception_handler(MediaUnavailable)
    async def on_media_unavailable(_: Request, exc: MediaUnavailable):
        logger.warning("Media store unavailable: %s", exc)
        return JSONResponse(status_code=503, content={"detail": "Photos are unavailable right now. Try again shortly."})

    @app.exception_handler(RuntimeError)
    async def on_runtime_error(_: Request, exc: RuntimeError):
        if "not configured" in str(exc):
            return JSONResponse(status_code=503, content={"detail": "The network is not configured yet. Please try again later."})
        raise exc

    @app.get("/api/health", tags=["health"], include_in_schema=False)
    async def health():
        database_ok = get_settings().database_configured and await ping()
        body = {
            "status": "ok",
            "service": "bhubezi-api",
            "version": __version__,
            "database": "ok" if database_ok else "unavailable",
        }
        if database_ok:
            # Journey accounts past their expiry. prod-check fails when this is above 0.
            try:
                db = get_db()
                await sweep_if_due(db)
                body["stale_test_accounts"] = await count_stale(db)
            except PyMongoError:
                body["stale_test_accounts"] = None
            # Legacy media still in MongoDB (a dry run unless MEDIA_MIGRATION says otherwise).
            migration = await migrate_media_if_due(get_db(), get_media())
            if migration is not None:
                body["media_migration"] = migration
        return body

    for module in (auth, comms, verification, network, pings, social, feedback, images):
        app.include_router(module.router)
    return app


app = create_app()
