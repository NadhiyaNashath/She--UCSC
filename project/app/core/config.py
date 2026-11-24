"""Owner D: validated environment settings; no external clients are started here."""

import json
from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_DIR = Path(__file__).resolve().parents[2]
SHARED_DIR = PROJECT_DIR / "app" / "shared"


class Settings(BaseSettings):
    """Load configuration; startup validates the required backend NIC pepper."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_DIR / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    # Stub header authentication must explicitly check app_env == "dev".
    app_env: str = "production"
    app_name: str = "SafeStep"
    default_country: str = Field(default="lk", pattern=r"^[a-z]{2}$")
    default_language: str = Field(default="en", pattern=r"^[a-z]{2}$")
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["http://localhost:5173"])
    log_level: str = "INFO"
    supabase_url: str | None = None
    supabase_key: SecretStr | None = None
    supabase_publishable_key: SecretStr | None = None
    supabase_secret_key: SecretStr | None = None
    signup_rate_limit_per_hour: int = Field(default=5, ge=1)
    nic_hash_pepper: SecretStr | None = None
    database_url: SecretStr | None = None
    countries_dir: Path = SHARED_DIR / "countries"
    locales_dir: Path = SHARED_DIR / "locales"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value):
        if isinstance(value, str):
            # Preserve existing JSON-list configurations while accepting CSV env values.
            value = json.loads(value) if value.lstrip().startswith("[") else value.split(",")
        if isinstance(value, list):
            value = [origin.strip() if isinstance(origin, str) else origin for origin in value]
            value = [origin for origin in value if origin != ""]
            if "*" in value:
                raise ValueError("CORS_ORIGINS must list explicit origins")
        return value

    def get_nic_hash_pepper(self) -> str:
        """No default/fallback pepper, including when signup runs in tests."""
        value = self.nic_hash_pepper.get_secret_value() if self.nic_hash_pepper else ""
        if len(value) < 32:
            raise RuntimeError("NIC_HASH_PEPPER must be configured with at least 32 characters")
        return value

    def validate_startup(self) -> None:
        """Only explicit APP_ENV=test may start without the hashing secret."""
        if self.app_env != "test":
            self.get_nic_hash_pepper()


def get_settings() -> Settings:
    """Read configuration without retaining mutable request state."""
    return Settings()
