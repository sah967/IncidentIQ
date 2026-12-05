import asyncio
import sys
from pathlib import Path

# Add backend directory to sys.path
backend_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(backend_dir))

from app.core.database import AsyncSessionLocal
from app.rag.hybrid_retriever import hybrid_retriever

async def test_search():
    async with AsyncSessionLocal() as session:
        queries = [
            "Database connections are maxing out and queries are stalling",
            "OOM_HEAP_LIMIT_EXCEEDED crash exit code 137"
        ]

        for q in queries:
            print(f"\n=======================================================")
            print(f"SEARCH QUERY: '{q}'")
            print(f"=======================================================")
            results = await hybrid_retriever.search(db=session, query=q, top_k=2)
            
            for idx, r in enumerate(results, start=1):
                print(f"Rank #{idx}:")
                print(f"  Title:         {r.title}")
                print(f"  Service:       {r.service_name}")
                print(f"  RRF Score:     {r.rrf_score}")
                print(f"  Semantic Rank: {r.semantic_rank}")
                print(f"  Keyword Rank:  {r.keyword_rank}")
                print(f"  Snippet:       {r.content[:120]}...\n")

if __name__ == "__main__":
    asyncio.run(test_search())
