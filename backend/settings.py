import re
from typing import Literal

from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: Literal["development", "test", "production"] = "development"
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    database_url: SecretStr | None = None
    auth_secret_key: SecretStr | None = None
    sendgrid_api_key: SecretStr | None = None
    sendgrid_from_email: str | None = None
    geoapify_api_key: SecretStr | None = None
    serpapi_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    google_api_key: SecretStr | None = None
    gemini_model: str = "gemini-2.5-flash"
    gemini_itinerary_timeout_seconds: float = Field(default=24.0, ge=5.0, le=60.0)
    gemini_thinking_budget: int | None = Field(default=0, ge=0, le=8192)
    itinerary_cache_ttl_seconds: int = Field(default=1800, ge=60, le=86400)
    exchange_rate_provider: Literal["frankfurter"] | None = None
    exchange_rate_api_url: str = "https://api.frankfurter.dev"
    exchange_rate_cache_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    bus_provider: str | None = None
    bus_api_base_url: str | None = None
    bus_api_key: SecretStr | None = None
    bus_api_timeout_seconds: int = Field(default=8, ge=2, le=30)
    bus_cache_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    bus_affiliate_base_url: str | None = None
    bus_affiliate_id: str | None = None
    serpapi_connect_timeout_seconds: float = Field(default=3.0, ge=0.5, le=15.0)
    serpapi_flight_timeout_seconds: float = Field(default=10.0, ge=2.0, le=30.0)
    serpapi_hotel_timeout_seconds: float = Field(default=10.0, ge=2.0, le=30.0)
    geoapify_connect_timeout_seconds: float = Field(default=2.5, ge=0.5, le=10.0)
    geoapify_read_timeout_seconds: float = Field(default=5.0, ge=1.0, le=20.0)
    search_cache_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    geocoding_cache_ttl_seconds: int = Field(default=86400, ge=60, le=604800)
    pagination_ttl_seconds: int = Field(default=1800, ge=60, le=86400)
    db_pool_size: int = Field(default=10, ge=1, le=50)
    db_max_overflow: int = Field(default=20, ge=0, le=100)
    db_pool_recycle_seconds: int = Field(default=300, ge=30, le=3600)
    db_pool_pre_ping: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @field_validator("api_prefix")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        prefix = value.strip().rstrip("/")
        if not prefix.startswith("/") or prefix == "/":
            raise ValueError("API_PREFIX must be a non-root absolute path.")
        return prefix

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, value: str) -> str:
        origins = [origin.strip() for origin in value.split(",") if origin.strip()]
        if "*" in origins:
            raise ValueError("Wildcard CORS origins are not allowed.")
        return ",".join(origins)

    @field_validator("exchange_rate_api_url")
    @classmethod
    def validate_exchange_rate_api_url(cls, value: str) -> str:
        base_url = value.strip().rstrip("/")
        parsed = urlsplit(base_url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("EXCHANGE_RATE_API_URL must be an HTTPS base URL.")
        return base_url

    @property
    def allowed_origins(self) -> list[str]:
        return [origin for origin in self.cors_origins.split(",") if origin]

    @property
    def allowed_origin_regex(self) -> str:
        return (
            r"^https://ghumakkad-ai-travel-agent-[a-z0-9-]+"
            r"\.vercel\.app$"
        )

    def is_allowed_origin(self, origin: str | None) -> bool:
        if not origin:
            return False

        normalized = origin.rstrip("/")

        # Existing explicitly configured origins remain allowed.
        if normalized in self.allowed_origins:
            return True

        # Only this project's HTTPS Vercel preview deployments are allowed.
        try:
            parsed = urlsplit(normalized)
            hostname = (parsed.hostname or "").lower()

            return (
                parsed.scheme == "https"
                and parsed.username is None
                and parsed.password is None
                and parsed.port in (None, 443)
                and parsed.path == ""
                and not parsed.query
                and not parsed.fragment
                and re.fullmatch(
                    r"ghumakkad-ai-travel-agent-[a-z0-9-]+\.vercel\.app",
                    hostname,
                )
                is not None
            )
        except ValueError:
            return False

    @property
    def database_url_value(self) -> str | None:
        if self.database_url is None:
            return None
        value = self.database_url.get_secret_value().strip()
        return value or None

    @property
    def auth_secret_key_value(self) -> str | None:
        if self.auth_secret_key is None:
            return None
        value = self.auth_secret_key.get_secret_value()
        return value or None

    @property
    def sendgrid_api_key_value(self) -> str | None:
        if self.sendgrid_api_key is None:
            return None
        value = self.sendgrid_api_key.get_secret_value().strip()
        return value or None

    @property
    def geoapify_api_key_value(self) -> str | None:
        if self.geoapify_api_key is None:
            return None
        value = self.geoapify_api_key.get_secret_value().strip()
        return value or None

    @property
    def serpapi_api_key_value(self) -> str | None:
        if self.serpapi_api_key is None:
            return None
        value = self.serpapi_api_key.get_secret_value().strip()
        return value or None

    @property
    def bus_api_key_value(self) -> str | None:
        if self.bus_api_key is None:
            return None
        value = self.bus_api_key.get_secret_value().strip()
        return value or None

    @property
    def has_gemini_credentials(self) -> bool:
        return any(
            credential is not None and bool(credential.get_secret_value())
            for credential in (self.gemini_api_key, self.google_api_key)
        )

    @property
    def gemini_api_key_value(self) -> str | None:
        for credential in (self.gemini_api_key, self.google_api_key):
            if credential is not None:
                value = credential.get_secret_value().strip()
                if value:
                    return value
        return None
