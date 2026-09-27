"""
Application settings, loaded from environment variables / .env.

Why pydantic-settings instead of raw os.getenv() everywhere:
- one place to see every config value the app depends on
- validation happens at startup, not the first time a route touches a bad value
- easy to override per-environment (dev / test / prod) without touching code
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # --- Database ---
    DATABASE_URL: str = "postgresql+psycopg2://aegis:aegis@localhost:5432/aegisreview"

    # --- Auth / JWT ---
    SECRET_KEY: str = "dev-secret-change-me"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # --- CORS ---
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    # --- App metadata ---
    PROJECT_NAME: str = "AegisReview AI"
    API_V1_PREFIX: str = "/api/v1"


settings = Settings()
