"""Application settings loaded from the environment / `.env`."""

from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed view over the environment used by the pipeline."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_env: str = "dev"

    # Database (engine wiring comes later)
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/urban_tandoor"

    # Embeddings
    embedding_provider: Literal["openai", "gemini", "fake"] = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536
    openai_api_key: str = ""
    gemini_api_key: str = ""

    # Ingestion
    data_dir: str = "./data"
    chunk_size: int = Field(default=800, gt=0)
    chunk_overlap: int = Field(default=120, ge=0)

    # Admin
    admin_token: str = "change-me"
    admin_job_max_history: int = 100
    owner_password: str = Field(default="", repr=False)

    # Groq (AI concierge — key stays server-side)
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_timeout_s: float = 30.0
    # get_settings() is lru_cached; tests flipping this flag must call
    # get_settings.cache_clear() before and after changing the environment.
    concierge_flows_enabled: bool = False

    @field_validator("database_url")
    @classmethod
    def normalize_async_database_url(cls, value: str) -> str:
        if value.startswith("postgres://"):
            value = value.replace("postgres://", "postgresql+asyncpg://", 1)
        elif value.startswith("postgresql://"):
            value = value.replace("postgresql://", "postgresql+asyncpg://", 1)

        parts = urlsplit(value)
        params = [(key, val) for key, val in parse_qsl(parts.query, keep_blank_values=True)]
        normalized_params = []
        for key, val in params:
            if key == "sslmode":
                normalized_params.append(("ssl", val))
            elif key != "channel_binding":
                normalized_params.append((key, val))

        query = urlencode(normalized_params)
        return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


@lru_cache
def get_settings() -> Settings:
    """Return a process-wide cached `Settings` instance."""
    return Settings()
