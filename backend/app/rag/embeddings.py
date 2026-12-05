import asyncio
from typing import List
from google import genai
from google.genai import types

from app.core.config import settings

class EmbeddingService:
    """
    Asynchronous embedding service using Google Gemini's native async API (client.aio).
    Configured to output 768 dimensions to optimize pgvector indexing speed and memory.
    """
    def __init__(self):
        self.client = genai.Client(
            api_key=settings.GEMINI_API_KEY,
            http_options=types.HttpOptions(api_version="v1beta")
        )
        self.model_name = settings.EMBEDDING_MODEL
        self.dimensions = settings.EMBEDDING_DIMENSIONS

    async def get_embedding(self, text: str) -> List[float]:
        """
        Generate a single 768-dimensional embedding vector asynchronously.
        """
        clean_text = text.strip().replace("\n", " ")
        response = await self.client.aio.models.embed_content(
            model=self.model_name,
            contents=clean_text,
            config=types.EmbedContentConfig(output_dimensionality=self.dimensions)
        )
        return list(response.embeddings[0].values)

    async def get_embeddings_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for multiple texts concurrently.
        """
        tasks = [self.get_embedding(t) for t in texts]
        return await asyncio.gather(*tasks)

embedding_service = EmbeddingService()
