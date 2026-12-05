"""Settings for every sopi process, read from SOPI_* environment variables and .env.local.

Defaults match the local deployment profile (docs/11-delivery/local-deployment-profile.md §2.2):
all ports in the 18000-18999 block on 127.0.0.1, and Ollama on 127.0.0.1 (IPv4) because
localhost can resolve to a different Ollama server on this laptop (§2.1).
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SOPI_", env_file=".env.local", extra="ignore")

    env: str = "local"
    log_level: str = "INFO"

    # Network (127.0.0.1 only, security spec §10)
    bind_host: str = "127.0.0.1"
    gateway_port: int = 18080
    admin_port: int = 18081
    mockarm_port: int = 18090

    # Arms
    mockarm_url: str = "http://127.0.0.1:18090"
    vllm_url: str = "http://127.0.0.1:18000"
    ollama_url: str = "http://127.0.0.1:11434"
    default_arm: str = "frontier"
    mid_model: str = "qwen3.5:9b"
    judge_model: str = "llama3.2:latest"
    judge_fallback_model: str = "phi4-mini:latest"
    embed_model: str = "nomic-embed-text:latest"
    arm_timeout_s: float = Field(default=60.0, gt=0)

    # Stateful services (deploy/compose)
    database_url: str = "postgresql+psycopg://sopi:sopi@127.0.0.1:18432/sopi"
    redis_url: str = "redis://127.0.0.1:18379/0"
    kafka_bootstrap: str = "127.0.0.1:18092"
    s3_endpoint: str = "http://127.0.0.1:18333"
    mlflow_url: str = "http://127.0.0.1:18500"
    otel_endpoint: str = "http://127.0.0.1:18317"


@lru_cache
def get_settings() -> Settings:
    return Settings()
