"""Application settings loaded from environment variables via pydantic-settings."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the Branch Availability microservice."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application metadata
    app_name: str = Field(default="branch-availability-service")
    app_version: str = Field(default="1.0.0")
    app_env: str = Field(default="development")
    app_host: str = Field(default="0.0.0.0")
    app_port: int = Field(default=8000, ge=1, le=65535)
    log_level: str = Field(default="INFO")

    # Security & Rate Limiting
    api_keys: str = Field(default="pichincha-dev-key-001,pichincha-partner-key-002")
    rate_limit_requests_per_minute: int = Field(default=60, ge=1)
    rate_limit_window_seconds: int = Field(default=60, ge=1)
    cors_allow_origins: str = Field(default="*")

    # Caching (differentiated TTLs)
    cache_branch_ttl_seconds: int = Field(default=600, ge=0)
    cache_availability_ttl_seconds: int = Field(default=45, ge=0)
    cache_max_entries: int = Field(default=1024, ge=1)

    # Query validation
    max_booking_horizon_days: int = Field(default=90, ge=1, le=365)

    # External provider base URLs
    provider_a_base_url: str = Field(default="http://127.0.0.1:8001")
    provider_b_base_url: str = Field(default="http://127.0.0.1:8002")
    provider_c_base_url: str = Field(default="http://127.0.0.1:8003")

    # Provider resilience
    provider_connect_timeout_seconds: float = Field(default=1.0, gt=0.0)
    provider_read_timeout_seconds: float = Field(default=2.0, gt=0.0)
    provider_retry_max_attempts: int = Field(default=3, ge=1, le=10)
    provider_retry_base_delay_seconds: float = Field(default=0.15, ge=0.0)
    provider_retry_max_delay_seconds: float = Field(default=1.0, ge=0.0)
    provider_cb_failure_threshold: int = Field(default=3, ge=1)
    provider_cb_recovery_timeout_seconds: float = Field(default=30.0, gt=0.0)

    @property
    def api_key_list(self) -> tuple[str, ...]:
        """Return configured API keys as a non-empty stripped tuple."""
        return tuple(key.strip() for key in self.api_keys.split(",") if key.strip())

    @property
    def cors_origins_list(self) -> list[str]:
        """Return configured CORS origins as a list."""
        origins = [
            origin.strip() for origin in self.cors_allow_origins.split(",") if origin.strip()
        ]
        return origins or ["*"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
