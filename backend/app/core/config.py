"""Typed application settings loaded from environment variables or .env."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "ReliefOps AI API"
    app_version: str = "0.7.0"
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"

    # Authentication: generate a unique secret locally; never commit it.
    auth_secret_key: str | None = None
    auth_access_token_expire_minutes: int = 60

    # Use a dedicated, least-privilege MySQL account rather than root.
    database_url: str = "mysql+pymysql://reliefops_app:change_me@127.0.0.1:3306/reliefops"
    db_pool_pre_ping: bool = True
    db_echo: bool = False
    auto_create_tables: bool = True  # Development convenience; use migrations before production.

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Nexus credentials are deliberately optional until model availability is verified.
    nexus_api_key: str | None = None
    nexus_base_url: str = "https://nexusapi.navigatelabs.ai/v1"
    nexus_text_model: str = "llama3-8b-instruct"
    # Multimodal model IDs must be selected from models enabled for this key.
    nexus_vision_model: str | None = None
    nexus_stt_model: str | None = None
    nexus_tts_model: str | None = None
    nexus_tts_voice: str = "alloy"

    media_storage_dir: str = "uploads"
    max_image_bytes: int = 10_485_760
    max_audio_bytes: int = 25_000_000

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
