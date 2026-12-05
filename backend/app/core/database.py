# import socket
# # Ensure Python prefers IPv4 over unreachable IPv6 on Windows dual-stack networks
# _orig_getaddrinfo = socket.getaddrinfo
# def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
#     if family == 0 or family == socket.AF_UNSPEC:
#         family = socket.AF_INET
#     return _orig_getaddrinfo(host, port, family, type, proto, flags)
# socket.getaddrinfo = _ipv4_getaddrinfo

from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    async_sessionmaker,
    AsyncSession,
    AsyncEngine
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import text
import logging

from app.core.config import settings

logger = logging.getLogger(__name__)

def normalize_database_url(url: str) -> str:
    """Ensure PostgreSQL URLs from Render/Neon use the asyncpg driver cleanly."""
    normalized = url.strip()
    if normalized.startswith("postgres://"):
        normalized = "postgresql+asyncpg://" + normalized[len("postgres://"):]
    elif normalized.startswith("postgresql://"):
        normalized = "postgresql+asyncpg://" + normalized[len("postgresql://"):]
    if normalized.startswith("postgresql+asyncpg://") and "sslmode=" in normalized:
        normalized = normalized.replace("sslmode=", "ssl=")
    return normalized


DB_URL = normalize_database_url(settings.DATABASE_URL)

# Connection arguments for asyncpg / aiosqlite
# Note: For Neon/PgBouncer poolers, setting statement_cache_size=0 prevents prepared statement collisions
is_sqlite = DB_URL.startswith("sqlite")
connect_args = {}
if not is_sqlite and "pooler" in DB_URL:
    connect_args["statement_cache_size"] = 0

engine_kwargs = {
    "echo": (settings.ENVIRONMENT == "development" and settings.LOG_LEVEL == "DEBUG"),
    "future": True,
    "connect_args": connect_args,
}
if not is_sqlite:
    engine_kwargs["pool_pre_ping"] = True
    engine_kwargs["pool_recycle"] = 300

# Create the asynchronous SQLAlchemy engine
engine: AsyncEngine = create_async_engine(
    DB_URL,
    **engine_kwargs,
)

# Async session factory
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False
)

# Base class for all SQLAlchemy database models (SQLAlchemy 2.0 style)
class Base(DeclarativeBase):
    pass

# FastAPI Dependency for injecting DB sessions into API routes
async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()

# Create DB tables on startup
async def init_db() -> None:
    """Create all tables defined in the SQLAlchemy models.
    This is called on FastAPI startup. Uses the async engine
    and runs the metadata creation in a sync context via ``run_sync``.
    """
    import app.db.models  # noqa: F401 - ensure all models are registered
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

# Helper to verify database connectivity and enable pgvector
async def verify_database_connection() -> bool:
    """
    Pings the database and enables the pgvector extension when running on PostgreSQL.
    """
    try:
        async with engine.begin() as conn:
            if engine.dialect.name == "postgresql":
                result = await conn.execute(text("SELECT version();"))
                pg_version = result.scalar()
                logger.info(f"Connected to PostgreSQL: {pg_version}")

                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
                logger.info("Verified pgvector extension is enabled.")
            else:
                await conn.execute(text("SELECT 1;"))
                logger.info(f"Connected to {engine.dialect.name} database.")
        return True
    except Exception as e:
        logger.error(f"Database connection error: {e}")
        raise
