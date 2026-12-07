"""Owner D: validated environment settings; no external clients are started here."""

import ipaddress
import json
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_DIR = Path(__file__).resolve().parents[2]
SHARED_DIR = PROJECT_DIR / "app" / "shared"


def _is_local_url(url: str) -> bool:
    """Whether the address is this computer's own."""
    host = urlsplit(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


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
    # New accounts must confirm their email with the code Supabase sends before they
    # can log in. Turn off only for demos without an SMTP provider configured.
    signup_email_confirmation: bool = True
    nic_hash_pepper: SecretStr | None = None
    report_owner_pepper: SecretStr | None = Field(default=None, repr=False)
    database_url: SecretStr | None = None
    groq_api_key: SecretStr | None = Field(default=None, repr=False)
    # Existing documented project model (frontend README + reporting contract).
    groq_translation_model: str = "openai/gpt-oss-20b"
    groq_fallback_model: str | None = Field(default=None, min_length=1, max_length=100)
    groq_max_attempts: int = Field(default=3, ge=1, le=6)
    groq_total_deadline_seconds: float = Field(default=45, gt=0, le=180, allow_inf_nan=False)
    groq_requests_per_minute: int = Field(default=6, ge=1, le=600)
    groq_burst_capacity: int = Field(default=1, ge=1, le=20)
    groq_transcription_timeout_seconds: float = Field(default=20, gt=0, le=120, allow_inf_nan=False)
    groq_translation_timeout_seconds: float = Field(default=15, gt=0, le=30, allow_inf_nan=False)
    # UNVERIFIED GUESSES: review heuristics, not calibrated correctness scores.
    groq_review_avg_logprob: float = Field(default=-0.5, le=0, allow_inf_nan=False)
    groq_review_no_speech_prob: float = Field(default=0.6, ge=0, le=1, allow_inf_nan=False)
    # Enabled by default in running deployments; tests disable it explicitly.
    report_purge_enabled: bool = True
    report_integrity_enabled: bool = True
    report_recurrence_enabled: bool = False  # Enable after migration 025 is installed.
    # Live report pipeline: the report graph (analysis, Integrity's one-round handoff,
    # decision). False runs the analysis job alone, as before the graph was live.
    report_graph_enabled: bool = True
    # Follow-up questions after a report's first analysis (migration 022).
    report_followups_enabled: bool = True
    # Languages the model writes follow-up questions in (comma-separated en, si, ta).
    # Others get the fixed, reviewed questions. In a check on 2026-12-05 the model's
    # Sinhala options were unclear, so only English is on until a fluent speaker
    # reviews the model's Sinhala and Tamil output.
    report_followups_model_languages: str = "en"
    report_analysis_tools_enabled: bool = False
    report_tool_similar_cases_enabled: bool = False
    report_tool_legal_info_enabled: bool = False
    report_tool_support_resources_enabled: bool = False
    report_analysis_tool_max_steps: int = Field(default=3, ge=1, le=3)
    report_analysis_deadline_seconds: float = Field(default=90, gt=0, le=90, allow_inf_nan=False)
    report_analysis_deterministic_lookup_timeout_seconds: float = Field(default=10, gt=0, le=90, allow_inf_nan=False)
    report_guidance_resource_limit: int = Field(default=5, ge=1, le=60)
    report_guidance_legal_passage_limit: int = Field(default=3, ge=1, le=10)
    report_severity_self_consistency_threshold: float = Field(default=0.65, ge=0, le=1, allow_inf_nan=False)
    report_severity_self_consistency_runs: int = Field(default=3, ge=1, le=5)
    report_severity_assessor_timeout_seconds: float = Field(default=60, gt=0, le=90, allow_inf_nan=False)
    # When the Severity Assessor fails: "human_review" fails the analysis, which
    # opens an officer case (the existing behaviour); "classifier_severity" keeps
    # the classifier's own severity and completes without critic or reviser;
    # "second_opinion" uses the second opinion's severity (needs the verifier on)
    # and falls back to human_review without one. Default since 2026-12-06: the fault
    # eval (scripts/run_fault_eval.py) showed human_review completed fewer analyses
    # than a single call when model calls fail.
    report_severity_assessor_failure_policy: Literal[
        "human_review", "classifier_severity", "second_opinion",
    ] = "second_opinion"
    # Verifier: one extra call with the rubric-carrying single-agent prompt. When it
    # disagrees with the classifier's type or the assessor's severity, the report goes to
    # an officer (reason reviewer_disagreement). The assessor's severity is kept unless the
    # verifier's is higher and it names a serious red flag the classifier missed.
    # On by default since 2026-12-05 (held-out v3 run in docs/evidence/benchmark_summary.md).
    report_analysis_verifier_enabled: bool = True
    # The Severity Critic and Reviser (and the assessor's self-consistency samples,
    # which only feed the critic). Off by default since 2026-12-05: over 84 cases it
    # corrected nothing and changed 2 severities from right to wrong.
    report_severity_critic_enabled: bool = False
    # One extra assessor call, with a schema reminder and this temperature, when
    # its reply fails validation. A temperature-0 repeat reproduces the same reply.
    report_severity_schema_retry: bool = False
    report_severity_schema_retry_temperature: float = Field(default=0.3, ge=0, le=1, allow_inf_nan=False)
    transcription_rate_limit_per_window: int = Field(default=10, ge=1, le=100)
    transcription_rate_limit_window_seconds: int = Field(default=600, ge=60, le=3600)
    # Per-user report limits (migration 021). Preparation runs again on every visit to
    # the review screen, so it gets more room than creation. A limiter fault never
    # blocks a report.
    report_prepare_limit_per_hour: int = Field(default=20, ge=1, le=1000)
    report_prepare_limit_per_day: int = Field(default=60, ge=1, le=10000)
    report_create_limit_per_hour: int = Field(default=10, ge=1, le=1000)
    report_create_limit_per_day: int = Field(default=30, ge=1, le=10000)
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

    def get_report_owner_pepper(self) -> str:
        """Private ownership secret; no fallback and no silent reuse of NIC pepper."""
        import hmac

        value = self.report_owner_pepper.get_secret_value() if self.report_owner_pepper else ""
        if len(value) < 32:
            raise RuntimeError("REPORT_OWNER_PEPPER must be configured with at least 32 characters")
        if self.nic_hash_pepper and hmac.compare_digest(
            value.encode(), self.nic_hash_pepper.get_secret_value().encode()
        ):
            raise RuntimeError("REPORT_OWNER_PEPPER must be distinct from NIC_HASH_PEPPER")
        return value

    def missing_service_keys(self) -> list[str]:
        """What the app can start without but not work without. Names only, never values."""
        groups = (
            (("SUPABASE_URL", "SUPABASE_SECRET_KEY"), (self.supabase_url, self.supabase_secret_key),
             "sign-up, reports, saved journeys and the live map will answer 503"),
            (("GROQ_API_KEY",), (self.groq_api_key,),
             "report preparation, analysis and transcription are unavailable"),
        )
        return [f"{' and '.join(n for n, v in zip(names, values, strict=True) if not v)} not set: {effect}"
                for names, values, effect in groups if not all(values)]

    def validate_startup(self) -> None:
        """Only explicit APP_ENV=test may start without the hashing secret."""
        # APP_ENV=dev trusts the X-Dev-Role header in place of a login, so it must
        # never sit in front of a hosted database.
        if self.app_env == "dev" and self.supabase_url and not _is_local_url(self.supabase_url):
            raise RuntimeError("APP_ENV=dev is allowed only with a local SUPABASE_URL; "
                               "use APP_ENV=production with a hosted one")
        if self.app_env != "test":
            self.get_nic_hash_pepper()
            self.get_report_owner_pepper()


def get_settings() -> Settings:
    """Read configuration without retaining mutable request state."""
    return Settings()
