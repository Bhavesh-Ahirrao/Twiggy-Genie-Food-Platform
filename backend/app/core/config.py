"""Application configuration loaded exclusively from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Typed environment settings with zero hardcoded secrets."""

    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_env: str = "development"
    app_name: str = "Twiggy Genie"
    debug: bool = False
    log_level: str = "INFO"

    # Database (Neon PostgreSQL in production; SQLite only for lightweight tests)
    database_url: str = Field(
        default="sqlite:///./twiggy_genie_dev.db",
        description="SQLAlchemy connection string",
    )

    # Security & JWT (must be provided via environment variable)
    jwt_secret_key: str = Field(
        ...,
        min_length=32,
        description="Cryptographic signing key for JWT bearer tokens (>= 32 chars).",
    )
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    jwt_eval_token_expire_minutes: int = 180
    jwt_issuer: str = "twiggy-genie"

    # Optional separate pepper for hashed confirmation / MCP tokens
    mcp_token_pepper: str = Field(
        default="",
        description="Optional separate HMAC pepper for opaque token hashing.",
    )

    # CORS
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # MCP Server (Streamable HTTP mounted strictly at /mcp)
    mcp_server_name: str = "twiggy-genie-mcp"
    mcp_allowed_hosts: str = "localhost,127.0.0.1,localhost:8000,127.0.0.1:8000,testserver"
    mcp_dns_rebinding_protection: bool = False

    # Dataset paths (relative to project root by default)
    dataset_dir: Path = PROJECT_ROOT / "data" / "raw" / "twiggy_genie_v1"
    import_report_path: Path = PROJECT_ROOT / "data" / "processed" / "import_report.json"

    # Business Guardrails
    high_value_order_threshold_inr: int = 2000
    default_delivery_speed_kmph: float = 24.0
    default_fixed_handover_mins: int = 5
    order_simulator_enabled: bool = True
    order_simulator_step_seconds: int = 15

    # LLM settings (provider-agnostic: gemini | openai_compatible)
    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    openai_compat_api_key: str = ""
    openai_compat_base_url: str = "https://api.groq.com/openai/v1"
    openai_compat_model: str = "llama-3.3-70b-versatile"
    llm_max_tool_rounds: int = 12
    llm_temperature: float = 0.2
    llm_request_timeout_seconds: int = 30
    llm_input_cost_per_1m_usd: float = 0.15
    llm_output_cost_per_1m_usd: float = 0.60

    # Internal MCP endpoint used by Genie's real Streamable HTTP MCP client
    mcp_internal_url: str = "http://127.0.0.1:8000/mcp"

    # Weather & smart recommendations (Open-Meteo requires no API key)
    weather_provider: str = "open_meteo"  # open_meteo | disabled
    weather_timeout_seconds: float = 3.0
    weather_cache_ttl_seconds: int = 900

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_postgres_url(cls, value: str) -> str:
        """Normalize legacy postgres:// URLs for SQLAlchemy + psycopg v3."""
        if not isinstance(value, str):
            return value
        url = value.strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        if url.startswith("postgresql://") and "+psycopg" not in url:
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        return url

    @field_validator("jwt_secret_key")
    @classmethod
    def reject_placeholder_secret(cls, value: str) -> str:
        lowered = value.lower()
        if "replace-with" in lowered or "changeme" in lowered:
            raise ValueError(
                "JWT_SECRET_KEY contains a placeholder value. "
                "Generate a secure random secret in your .env file."
            )
        return value

    @model_validator(mode="after")
    def validate_production_requirements(self) -> "Settings":
        """Fail fast on startup if unsafe or incomplete settings are used in production."""
        if not self.is_production:
            return self

        if self.debug:
            raise ValueError("DEBUG must be false when APP_ENV=production.")

        if self.database_url.startswith("sqlite"):
            raise ValueError(
                "SQLite is not permitted when APP_ENV=production. "
                "Configure DATABASE_URL with Neon PostgreSQL (postgresql+psycopg://...)."
            )

        if not self.mcp_token_pepper or len(self.mcp_token_pepper) < 32 or "replace-with" in self.mcp_token_pepper.lower():
            raise ValueError(
                "MCP_TOKEN_PEPPER must be a strong secret (>= 32 chars) when APP_ENV=production."
            )

        origins = self.cors_origin_list
        if not origins or "*" in origins:
            raise ValueError(
                "CORS_ORIGINS must specify explicit allowed origins (no '*') when APP_ENV=production."
            )

        if self.llm_provider.strip().lower() == "gemini":
            if not self.gemini_api_key or "replace-with" in self.gemini_api_key.lower():
                raise ValueError(
                    "GEMINI_API_KEY must be configured when APP_ENV=production and LLM_PROVIDER=gemini."
                )

        return self

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def effective_token_pepper(self) -> str:
        return self.mcp_token_pepper or self.jwt_secret_key

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
