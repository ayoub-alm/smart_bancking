"""Application settings, loaded from environment variables (see .env.example)."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "bank-limit-api"
    environment: Literal["dev", "test", "prod"] = "dev"
    demo_mode: bool = True  # enables /demo endpoints (expire-now) used by the acceptance scenarios
    log_level: str = "INFO"

    database_url: str = "postgresql+asyncpg://bank:bank@localhost:5432/bank"
    db_pool_size: int = 10
    db_max_overflow: int = 10

    # Keycloak: the issuer is the *public* URL seen by browsers; JWKS is fetched on the internal network.
    keycloak_issuer: str = "http://localhost:8080/realms/bank"
    keycloak_jwks_url: str = "http://keycloak:8080/realms/bank/protocol/openid-connect/certs"
    keycloak_audience: str = "bank-api"
    jwks_cache_seconds: int = 300

    cors_origins: list[str] = ["http://localhost", "http://localhost:4200"]

    # Simulated bank
    bank_sim_url: str = "http://bank-sim:8000"
    bank_timeout_seconds: float = 3.0
    activation_max_attempts: int = 5
    activation_backoff_base_seconds: float = 2.0

    # Worker
    worker_poll_seconds: float = 1.0
    worker_metrics_port: int = 9100

    # AI agent
    llm_mode: Literal["mock", "gemini", "disabled"] = "mock"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_thinking_level: str = "low"
    llm_timeout_seconds: float = 20.0
    llm_max_tool_rounds: int = 5
    llm_max_output_tokens: int = 4096
    agent_daily_call_limit: int = 50
    agent_history_turns: int = 8
    confirmation_ttl_seconds: int = 600


@lru_cache
def get_settings() -> Settings:
    return Settings()
