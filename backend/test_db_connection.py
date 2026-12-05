import asyncio
import sys
from pathlib import Path

# Add backend directory to sys.path so imports work cleanly
backend_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(backend_dir))

from app.core.database import verify_database_connection, engine
from sqlalchemy import text

async def main():
    print("Testing connection to Neon PostgreSQL...")
    try:
        await verify_database_connection()
        print("SUCCESS: Connected to PostgreSQL and enabled 'vector' extension!")
        
        # Verify vector type support
        async with engine.begin() as conn:
            res = await conn.execute(text("SELECT '[1,2,3]'::vector;"))
            vector_val = res.scalar()
            print(f"SUCCESS: pgvector is active! Sample vector test: {vector_val}")
    except Exception as e:
        print(f"FAILED: Could not connect to database. Error:\n{e}")
    finally:
        await engine.dispose()

if __name__ == "__main__":
    asyncio.run(main())
