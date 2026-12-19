from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import config as config_routes
from app.api.routes import conversions, dashboard, health, invocations, monitoring, skills, tools
from app.config import settings
from app.init_db import init_db
from app.seed import seed_demo_data
from app.worker import start_workers, stop_workers

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting %s v%s", settings.app_name, settings.app_version)
    init_db()
    if settings.seed_demo_data:
        seed_demo_data()
        logger.info("Demo data check complete")
    if settings.background_workers:
        start_workers()
        logger.info("Background workers started")
    yield
    if settings.background_workers:
        await stop_workers()
    logger.info("Application stopped")


app = FastAPI(
    title="ZeroMCP",
    version=settings.app_version,
    description=(
        "ZeroMCP turns agent skills into searchable, measurable, deterministic tools. "
        "Register SKILL.md bundles, search with hybrid BM25 + vector RRF, track every use, "
        "and let the hourly worker compile stable skills into tools."
    ),
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Root health endpoint plus versioned API.
app.include_router(health.router)
for router in (
    skills.router,
    tools.router,
    conversions.router,
    dashboard.router,
    invocations.router,
    monitoring.router,
    config_routes.router,
):
    app.include_router(router, prefix="/api/v1")


@app.get("/api/v1", tags=["meta"])
def api_info() -> dict[str, object]:
    return {
        "name": "ZeroMCP API",
        "version": settings.app_version,
        "docs": "/api/docs",
        "health": "/health",
    }


@app.exception_handler(Exception)
async def unhandled_exception_handler(request, exc):  # pragma: no cover - safety net
    logger.exception("Unhandled API error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


static_dir = Path(settings.static_dir).resolve() if settings.static_dir else None
if static_dir and static_dir.is_dir():
    assets_dir = static_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_frontend(full_path: str):
        if full_path.startswith(("api/", "api", "health", "docs", "openapi")):
            raise HTTPException(status_code=404, detail="Not found")
        if full_path:
            candidate = (static_dir / full_path).resolve()
            try:
                candidate.relative_to(static_dir)
            except ValueError:
                raise HTTPException(status_code=404, detail="Not found")
            if candidate.is_file():
                return FileResponse(candidate)
        index = static_dir / "index.html"
        if index.is_file():
            return FileResponse(index)
        raise HTTPException(status_code=404, detail="Frontend build not found")
else:

    @app.get("/", tags=["meta"])
    def root() -> dict[str, str]:
        return {
            "name": "ZeroMCP",
            "message": "API is running. Open /api/docs for the API reference.",
        }
