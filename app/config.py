from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # LLM
    llm_api_key: str = ""
    llm_base_url: str = "https://integrate.api.nvidia.com/v1"
    llm_model: str = "nvidia/nemotron-3-ultra-550b-a55b"
    llm_timeout_seconds: int = 120
    llm_max_tokens: int = 6144  # reasoning models spend tokens thinking first
    review_max_diff_chars: int = 60000
    review_prompt_version: str = "v2"
    review_min_confidence: float = 0.0  # tune with `python -m evals.rescore`
    review_min_severity: str = "low"  # one of: critical, high, medium, low

    # Infra
    database_url: str = "postgresql+pg8000://reviewer:reviewer@localhost:5432/reviewer"
    redis_url: str = "redis://localhost:6379/0"

    # GitHub App
    github_app_id: str = ""
    github_webhook_secret: str = ""
    github_private_key_path: str = "./secrets/github-app.pem"
    # Optional: the PEM text itself (for hosts without secret files)
    github_private_key: str = ""

    app_env: str = "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()
