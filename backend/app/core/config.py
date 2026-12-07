"""
Application settings, loaded from environment variables / .env.

Why pydantic-settings instead of raw os.getenv() everywhere:
- one place to see every config value the app depends on
- validation happens at startup, not the first time a route touches a bad value
- easy to override per-environment (dev / test / prod) without touching code
"""

import secrets

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Database ---
    DATABASE_URL: str = "postgresql+psycopg2://aegis@localhost:5432/aegisreview"

    # --- Auth / JWT ---
    SECRET_KEY: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = 15
    MAX_ANALYSIS_BYTES: int = 200_000
    MAX_PROJECT_ARCHIVE_BYTES: int = 25 * 1024 * 1024

    # Optional OpenAI-compatible provider. Code is never sent unless both this
    # is enabled and the caller explicitly opts in for that individual scan.
    AI_ENABLED: bool = False
    AI_API_KEY: str = ""
    AI_BASE_URL: str = "https://api.openai.com/v1"
    AI_MODEL: str = ""
    AI_TIMEOUT_SECONDS: int = 30

    @field_validator("SECRET_KEY")
    @classmethod
    def require_secure_secret_key(cls, value: str) -> str:
        if len(value.encode("utf-8")) < 32 or value.startswith("GENERATE_"):
            raise ValueError("SECRET_KEY must be at least 32 bytes; generate a random value before deployment")
        return value

    # --- CORS ---
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def ai_available(self) -> bool:
        return bool(self.AI_ENABLED and self.AI_API_KEY and self.AI_MODEL)

    # --- App metadata ---
    PROJECT_NAME: str = "AegisReview AI"
    API_V1_PREFIX: str = "/api/v1"


settings = Settings()
