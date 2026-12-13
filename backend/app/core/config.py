from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
from pathlib import Path

# Locate the .env file in the backend directory
BASE_DIR = Path(__file__).resolve().parent.parent.parent
ENV_FILE = BASE_DIR / ".env"

class Settings(BaseSettings):
    """
    Application Settings loaded from environment variables or .env file.
    Using Pydantic v2 BaseSettings ensures strict type safety and fail-fast validation.
    """
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # Project metadata
    PROJECT_NAME: str = "IncidentIQ"
    VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"
    APP_PORT: int = 8000
    ALLOWED_ORIGINS: str = "*"
    AUTO_SEED_ON_STARTUP: bool = True
    ADMIN_PASSCODE: str = Field(
        default="",
        description="Optional admin passcode required via X-Admin-Key header for delete/upload routes",
    )

    # AI & LLM Settings
    GEMINI_API_KEY: str = Field(default="", description="Google Gemini API Key")
    GEMINI_MODEL: str = "gemini-2.5-flash"
    MISTRAL_API_KEY: str = Field(default="", description="Mistral API Key for RAG Voice Assistant")
    MISTRAL_MODEL: str = "mistral-small-latest"
    EMBEDDING_MODEL: str = "gemini-embedding-001"
    EMBEDDING_DIMENSIONS: int = 768

    # Database Settings
    DATABASE_URL: str = Field(
        ...,
        description="Async PostgreSQL connection URL (e.g. postgresql+asyncpg://...)"
    )

settings = Settings()
