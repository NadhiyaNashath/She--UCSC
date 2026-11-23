"""Owner D: validated environment settings; no external clients are started here."""

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_DIR = Path(__file__).resolve().parents[2]
SHARED_DIR = PROJECT_DIR / "app" / "shared"


class Settings(BaseSettings):
    """Load environment configuration without requiring credentials for stubs."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_DIR / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    # Stub header authentication must explicitly check app_env == "dev".
    app_env: str = "dev"
    app_name: str = "SafeStep"
    default_country: str = Field(default="lk", pattern=r"^[a-z]{2}$")
    default_language: str = Field(default="en", pattern=r"^[a-z]{2}$")
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    log_level: str = "INFO"
    supabase_url: str | None = None
    supabase_key: SecretStr | None = None
    database_url: SecretStr | None = None
    countries_dir: Path = SHARED_DIR / "countries"
    locales_dir: Path = SHARED_DIR / "locales"


def get_settings() -> Settings:
    """Read configuration without retaining mutable request state."""
    return Settings()
