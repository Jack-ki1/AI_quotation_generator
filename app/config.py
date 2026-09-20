"""Env-driven application settings — type-safe via pydantic-settings."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All tunable behaviour in one validated object.

    Loaded from environment + `.env` (12-factor). Access via `get_settings()` so
    tests can monkeypatch env vars and get a fresh instance.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- Business identity (shown on the PDF) ----
    business_name: str = Field(default="Nexus CCTV & Security Ltd", alias="BUSINESS_NAME")
    business_email: str = Field(default="info@nexuscctv.example.com", alias="BUSINESS_EMAIL")
    business_phone: str = Field(default="+254 700 000 000", alias="BUSINESS_PHONE")

    # ---- Core wiring ----
    database_url: str = Field(default="sqlite:///./quotations.db", alias="DATABASE_URL")
    llm_provider: str = Field(default="openai", alias="LLM_PROVIDER")
    output_dir: str = Field(default="output", alias="OUTPUT_DIR")

    # ---- Pricing ----
    tax_rate: float = Field(default=0.16, alias="TAX_RATE")
    currency: str = Field(default="KES", alias="CURRENCY")

    # LLM request timeout (seconds)
    llm_timeout_seconds: float = Field(default=60.0, alias="LLM_TIMEOUT_SECONDS")

    # Fuzzy-match thresholds (0-100)
    match_threshold: int = Field(default=70, alias="MATCH_THRESHOLD")
    zone_match_threshold: int = Field(default=65, alias="ZONE_MATCH_THRESHOLD")

    # Input guard-rails
    max_message_length: int = Field(default=4000, alias="MAX_MESSAGE_LENGTH")
    max_contact_length: int = Field(default=254, alias="MAX_CONTACT_LENGTH")

    # Security / rate-limit
    rate_limit_per_minute: int = Field(default=20, alias="RATE_LIMIT_PER_MINUTE")
    cors_origins: str = Field(default="*", alias="CORS_ORIGINS")

    # Channels
    supported_channels: tuple[str, ...] = ("whatsapp", "email")

    # App meta
    app_env: str = Field(default="production", alias="APP_ENV")
    debug: bool = Field(default=False, alias="DEBUG")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


# ---------------------------------------------------------------------------
# Backward-compat module-level aliases — so existing imports
# `from app import config; config.TAX_RATE` keep working without edits.
# New code should prefer `get_settings()`.
# ---------------------------------------------------------------------------
_settings = get_settings()

BUSINESS_NAME = _settings.business_name
BUSINESS_EMAIL = _settings.business_email
BUSINESS_PHONE = _settings.business_phone
DATABASE_URL = _settings.database_url
LLM_PROVIDER = _settings.llm_provider
OUTPUT_DIR = _settings.output_dir
TAX_RATE = _settings.tax_rate
CURRENCY = _settings.currency
LLM_TIMEOUT_SECONDS = _settings.llm_timeout_seconds
MATCH_THRESHOLD = _settings.match_threshold
ZONE_MATCH_THRESHOLD = _settings.zone_match_threshold
MAX_MESSAGE_LENGTH = _settings.max_message_length
MAX_CONTACT_LENGTH = _settings.max_contact_length
SUPPORTED_CHANNELS = _settings.supported_channels
RATE_LIMIT_PER_MINUTE = _settings.rate_limit_per_minute
CORS_ORIGINS = _settings.cors_origins
