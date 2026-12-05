import asyncio
import logging
import re
from google import genai
from google.genai import types
from google.genai.errors import ServerError, ClientError

from app.core.config import settings

logger = logging.getLogger(__name__)


def get_genai_client() -> genai.Client:
    """
    Returns an initialized Google GenAI client configured for v1beta API.
    """
    return genai.Client(
        api_key=settings.GEMINI_API_KEY,
        http_options=types.HttpOptions(api_version="v1beta"),
    )


def _extract_retry_delay(exc: Exception, default_delay: float) -> float:
    """Safely extract retry delay in seconds from a Gemini 429 ClientError."""
    raw = getattr(exc, "retry_delay", None)
    if raw is not None:
        if hasattr(raw, "total_seconds"):
            return max(1.0, min(float(raw.total_seconds()), 65.0))
        try:
            return max(1.0, min(float(raw), 65.0))
        except (TypeError, ValueError):
            pass
    match = re.search(r"retry in ([0-9]+(?:\.[0-9]+)?)s", str(exc), re.IGNORECASE)
    if match:
        return max(1.0, min(float(match.group(1)), 65.0))
    return default_delay


async def generate_content_with_retry(client: genai.Client, max_retries: int = 4, **kwargs):
    """
    Executes generate_content with async exponential backoff.
    Handles transient 503/5xx ServerError, network blips, and per-minute 429 rate limits.
    """
    delay = 2.0
    for attempt in range(1, max_retries + 1):
        try:
            return await client.aio.models.generate_content(**kwargs)
        except ClientError as e:
            if getattr(e, "code", None) == 429:
                err_text = str(e)
                # Daily free-tier exhaustion won't recover within seconds; fail fast with context.
                if "PerDay" in err_text or "GenerateRequestsPerDay" in err_text:
                    logger.error(f"Gemini daily quota exhausted: {e}")
                    raise
                if attempt == max_retries:
                    logger.error(f"Gemini API rate-limited after {max_retries} attempts: {e}")
                    raise
                retry_delay = _extract_retry_delay(e, delay)
                logger.warning(
                    f"Gemini rate-limit (429) on attempt {attempt}/{max_retries}. "
                    f"Retrying in {retry_delay:.1f}s..."
                )
                await asyncio.sleep(retry_delay)
                delay *= 1.5
                continue
            raise
        except (ServerError, ConnectionError, TimeoutError) as e:
            if attempt == max_retries:
                logger.error(f"Gemini API request failed after {max_retries} attempts: {e}")
                raise
            logger.warning(
                f"Gemini temporary error on attempt {attempt}/{max_retries}: {e}. "
                f"Retrying in {delay:.1f}s..."
            )
            await asyncio.sleep(delay)
            delay *= 1.5
