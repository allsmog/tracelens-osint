"""Runtime configuration for TraceLens.

Settings are resolved from (in order of precedence): explicit constructor
arguments, environment variables, an optional ``.env`` file, then defaults.
Every environment variable is prefixed with ``TRACELENS_`` except the Anthropic
API key, which also honours the conventional ``ANTHROPIC_API_KEY``.
"""

from __future__ import annotations

from pathlib import Path

import platformdirs
from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_NAME = "tracelens"

#: Default model for the AI verification layer. The most capable Claude model.
DEFAULT_AI_MODEL = "claude-opus-4-8"


def _default_cache_dir() -> Path:
    return Path(platformdirs.user_cache_dir(APP_NAME))


def _default_data_dir() -> Path:
    return Path(platformdirs.user_data_dir(APP_NAME))


class Settings(BaseSettings):
    """Process-wide configuration.

    Construct with :meth:`load` (which reads the environment) or directly for
    tests. Instances are immutable-ish value objects; create a fresh one rather
    than mutating shared state.
    """

    model_config = SettingsConfigDict(
        env_prefix="TRACELENS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    # --- HTTP / scanning -------------------------------------------------
    user_agent: str = "TraceLens/1.1 (+https://github.com/allsmog/tracelens-osint)"
    timeout_seconds: float = Field(default=12.0, gt=0)
    connect_timeout_seconds: float = Field(default=6.0, gt=0)
    concurrency: int = Field(default=20, ge=1, le=200)
    max_retries: int = Field(default=1, ge=0, le=10)
    retry_backoff_seconds: float = Field(default=0.5, ge=0)
    rate_limit_per_host: float = Field(
        default=4.0, ge=0, description="Max requests per second per host (0 disables)."
    )
    follow_redirects: bool = True
    verify_ssl: bool = True
    proxy: str | None = None

    # --- caching ---------------------------------------------------------
    cache_enabled: bool = True
    cache_ttl_seconds: int = Field(default=86_400, ge=0)
    cache_dir: Path = Field(default_factory=_default_cache_dir)

    # --- storage ---------------------------------------------------------
    data_dir: Path = Field(default_factory=_default_data_dir)

    # --- evidence --------------------------------------------------------
    capture_evidence: bool = True
    capture_screenshots: bool = False
    max_content_bytes: int = Field(default=2_000_000, ge=1024)

    # --- AI verification -------------------------------------------------
    anthropic_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("ANTHROPIC_API_KEY", "TRACELENS_ANTHROPIC_API_KEY"),
    )
    ai_model: str = DEFAULT_AI_MODEL
    ai_effort: str = Field(default="high")
    ai_max_tokens: int = Field(default=8000, ge=256)

    # --- API service -----------------------------------------------------
    api_keys: tuple[str, ...] = Field(
        default=(),
        description="Comma-separated API keys accepted by the hosted API service.",
    )
    api_rate_limit_per_minute: int = Field(
        default=120, ge=0, description="Per-key request budget per minute (0 disables)."
    )

    @field_validator("api_keys", mode="before")
    @classmethod
    def _split_api_keys(cls, value: object) -> object:
        if isinstance(value, str):
            return tuple(item.strip() for item in value.split(",") if item.strip())
        return value

    @field_validator("ai_effort")
    @classmethod
    def _validate_effort(cls, value: str) -> str:
        allowed = {"low", "medium", "high", "xhigh", "max"}
        if value not in allowed:
            raise ValueError(f"ai_effort must be one of {sorted(allowed)}, got {value!r}")
        return value

    # --- derived ---------------------------------------------------------
    @property
    def ai_available(self) -> bool:
        """Whether an Anthropic-backed verifier can be constructed."""
        return bool(self.anthropic_api_key)

    @property
    def evidence_dir(self) -> Path:
        return self.data_dir / "evidence"

    @property
    def cases_db_path(self) -> Path:
        return self.data_dir / "cases.db"

    @property
    def audit_log_path(self) -> Path:
        return self.data_dir / "audit.log"

    def ensure_dirs(self) -> None:
        """Create the cache, data, and evidence directories if missing."""
        for path in (self.cache_dir, self.data_dir, self.evidence_dir):
            path.mkdir(parents=True, exist_ok=True)

    @classmethod
    def load(cls, **overrides: object) -> Settings:
        """Load settings from the environment, applying ``overrides`` last."""
        return cls(**overrides)  # type: ignore[arg-type]


_cached: Settings | None = None


def get_settings() -> Settings:
    """Return a process-wide cached :class:`Settings` instance."""
    global _cached
    if _cached is None:
        _cached = Settings.load()
    return _cached


def reset_settings_cache() -> None:
    """Clear the cached settings (primarily for tests)."""
    global _cached
    _cached = None
