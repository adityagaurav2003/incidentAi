from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')

    database_url: str
    openai_api_key: SecretStr = SecretStr('')
    chat_model: str = 'gpt-4.1-mini'
    # Web search restricted to official domains needs a model that supports domain filters.
    search_model: str = 'gpt-4.1'
    embedding_model: str = 'text-embedding-3-small'
    rag_top_k: int = Field(default=3, ge=1, le=5)
    relevance_threshold: float = Field(default=0.35, ge=0, le=1)
    # Past investigations share log formatting with any new incident, so they need a higher bar
    # (measured: related history 0.60-0.81, unrelated history 0.37-0.50). Runbooks need it too when
    # the logs match no known error category (an unrelated Kafka incident scored 0.47 on the RabbitMQ runbook).
    history_relevance_threshold: float = Field(default=0.55, ge=0, le=1)
    max_output_tokens: int = Field(default=2500, ge=200, le=8000)
    llm_timeout_seconds: int = Field(default=60, ge=1, le=120)
    langsmith_tracing: bool = True
    langsmith_api_key: SecretStr = SecretStr('')
    langsmith_project: str = 'IncidentAI'
    langsmith_endpoint: str = 'https://api.smith.langchain.com'
    langsmith_workspace_id: str = ''
    web_search_enabled: bool = True
    # In-flight investigations older than this are treated as orphaned (worker gone) and failed.
    investigation_stale_after_minutes: int = Field(default=10, ge=2, le=120)


@lru_cache
def get_settings() -> Settings:
    return Settings()
