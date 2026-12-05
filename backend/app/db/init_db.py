import asyncio
import logging
from sqlalchemy import text
from app.core.database import engine, Base
import app.db.models  # Ensures all models are registered with Base.metadata

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def init_database():
    """
    Initializes database extensions (when PostgreSQL) and creates all application tables.
    """
    logger.info(f"Connecting to {engine.dialect.name} database to initialize schema...")
    async with engine.begin() as conn:
        # 1. Enable pgvector when running on PostgreSQL
        if engine.dialect.name == "postgresql":
            logger.info("Ensuring 'vector' extension is enabled...")
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))

        # 2. Create tables
        logger.info("Creating all database tables...")
        await conn.run_sync(Base.metadata.create_all)

    logger.info("Database schema initialized successfully!")

if __name__ == "__main__":
    asyncio.run(init_database())
