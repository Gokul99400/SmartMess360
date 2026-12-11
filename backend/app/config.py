"""Application configuration loaded from environment variables and .env."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve SmartMess360/.env regardless of working directory (root or backend/).
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Typed runtime settings for Smart Mess 360."""

    app_name: str = "Smart Mess 360 API"
    app_version: str = "1.0.0"

    database_url: str = Field(..., alias="DATABASE_URL")
    jwt_secret: str = Field(..., alias="JWT_SECRET")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_expire_minutes: int = Field(default=480, alias="JWT_EXPIRE_MINUTES")
    barcode_pepper: str = Field(..., alias="BARCODE_PEPPER")
    frontend_url: str = Field(default="http://localhost:5500", alias="FRONTEND_URL")

    # Day-scholar payment provider configuration (mock sandbox by default)
    payment_provider: str = Field(default="mock", alias="PAYMENT_PROVIDER")
    payment_key_id: str = Field(default="rzp_test_smartmess_key", alias="PAYMENT_KEY_ID")
    payment_key_secret: str = Field(
        default="rzp_test_smartmess_secret",
        alias="PAYMENT_KEY_SECRET",
    )
    webhook_secret: str = Field(
        default="smartmess_local_webhook_secret",
        alias="WEBHOOK_SECRET",
    )

    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    @property
    def cors_origins(self) -> list[str]:
        """Return deduplicated list of allowed CORS origins."""
        defaults = ["http://localhost:5500", "http://127.0.0.1:5500"]
        configured = [self.frontend_url.rstrip("/")] if self.frontend_url else []
        origins: list[str] = []
        for origin in [*defaults, *configured]:
            if origin and origin not in origins:
                origins.append(origin)
        return origins


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()


settings = get_settings()
