from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = Field(default="price-api")
    app_env: str = Field(default="development")
    app_host: str = Field(default="0.0.0.0")
    app_port: int = Field(default=8000)
    parser_database_url: str | None = Field(default=None)
    gemini_api_key: str | None = Field(default=None)
    gemini_model: str | None = Field(default="gemini-2.5-flash")
    ai_external_api_url: str | None = Field(default=None)
    ai_external_api_key: str | None = Field(default=None)
    ai_external_model: str | None = Field(default=None)
    ai_external_timeout_seconds: float = Field(default=20.0, ge=3.0, le=120.0)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
