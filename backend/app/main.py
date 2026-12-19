from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select, text

from app.api.v1.endpoints import assistant, incidents, runbooks, streams
from app.core import database
from app.core.config import settings
from app.db.models.incident import Incident
from app.db.models.runbook import Runbook
from app.db.seed_runbooks import seed as seed_runbooks_data
from app.db.seed_telemetry import seed_canonical_scenario

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BACKEND_DIR / "static"


async def _seed_if_empty() -> None:
    """Sync missing runbooks and populate sample telemetry on a fresh database."""
    async for session in database.get_async_session():
        try:
            inc_count = (await session.execute(select(func.count(Incident.id)))).scalar_one()
        except Exception as exc:
            logger.warning("Skipping startup seed check: %s", exc)
            return
        break

    # Safe incremental sync: seed_runbooks_data skips any titles already present
    await seed_runbooks_data()
    if inc_count == 0:
        await seed_canonical_scenario()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await database.init_db()
    logger.info("Database initialized")
    if settings.AUTO_SEED_ON_STARTUP:
        await _seed_if_empty()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="IncidentIQ API",
        version="0.1.0",
        description="FastAPI backend for IncidentIQ – create incidents, run investigations, and stream progress via SSE.",
        lifespan=lifespan,
    )

    origins = [o.strip() for o in settings.ALLOWED_ORIGINS.split(",") if o.strip()] or ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=(origins != ["*"]),
        allow_methods=["*"],
        allow_headers=["*"],
    )

    health = APIRouter()

    @health.get("/health", tags=["health"])
    async def health_check():
        try:
            async for session in database.get_async_session():
                await session.execute(text("SELECT 1"))
                break
            return {"status": "ok", "database": "ok"}
        except Exception as exc:
            logger.warning("Health check DB ping failed: %s", exc)
            return JSONResponse(
                status_code=503,
                content={"status": "error", "database": "unavailable"},
            )

    app.include_router(health)
    app.include_router(incidents.router)
    app.include_router(streams.router)
    app.include_router(assistant.router)
    app.include_router(runbooks.router)

    # Serve built React SPA when packaged in single-container Docker (`backend/static`)
    if STATIC_DIR.is_dir():
        assets_dir = STATIC_DIR / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="static-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path.startswith(("incidents/", "assistant/", "runbooks/")) or full_path in (
                "incidents",
                "assistant",
                "health",
            ):
                raise HTTPException(status_code=404, detail="Not found")
            candidate = (STATIC_DIR / full_path).resolve()
            if full_path and candidate.is_file() and candidate.is_relative_to(STATIC_DIR.resolve()):
                return FileResponse(candidate)
            return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()
