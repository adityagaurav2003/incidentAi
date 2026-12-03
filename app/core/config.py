from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')

    database_url: str
    openai_api_key: SecretStr = SecretStr('')
    chat_model: str = 'gpt-4.1-mini'
    embedding_model: str = 'text-embedding-3-small'
    rag_top_k: int = Field(default=3, ge=1, le=5)
    relevance_threshold: float = Field(default=0.35, ge=0, le=1)
    max_output_tokens: int = Field(default=1200, ge=200, le=4000)
    llm_timeout_seconds: int = Field(default=30, ge=1, le=60)
    langsmith_tracing: bool = True
    langsmith_api_key: SecretStr = SecretStr('')
    langsmith_project: str = 'IncidentAI'
    langsmith_endpoint: str = 'https://api.smith.langchain.com'
    langsmith_workspace_id: str = ''
    web_search_enabled: bool = True
    max_investigations_per_day: int = Field(default=5, ge=1, le=5)


@lru_cache
def get_settings() -> Settings:
    return Settings()
