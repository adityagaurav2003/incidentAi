from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')

    database_url: str
    auth_enabled: bool = False
    jwt_secret: SecretStr = SecretStr('')
    registration_invite_code: SecretStr = SecretStr('')
    access_token_expire_minutes: int = Field(default=30, ge=1, le=1440)
    demo_mode: bool = True
    openai_api_key: SecretStr = SecretStr('')
    chat_model: str = 'gpt-4.1-mini'
    embedding_model: str = 'text-embedding-3-small'
    rag_top_k: int = Field(default=3, ge=1, le=5)
    relevance_threshold: float = Field(default=0.35, ge=0, le=1)
    max_output_tokens: int = Field(default=1800, ge=200, le=4000)
    llm_timeout_seconds: int = Field(default=30, ge=1, le=60)
    langsmith_tracing: bool = False
    langsmith_api_key: SecretStr = SecretStr('')
    langsmith_project: str = 'IncidentAI'
    web_search_enabled: bool = False
    tavily_api_key: SecretStr = SecretStr('')
    max_investigations_per_day: int = Field(default=5, ge=1, le=5)
    mcp_access_token: SecretStr = SecretStr('')
    auth_requests_per_minute: int = Field(default=20, ge=1, le=100)

    @model_validator(mode='after')
    def authentication_secrets(self):
        if not self.auth_enabled:
            return self
        raw = self.jwt_secret.get_secret_value()
        if len(raw) < 32 or raw.startswith('replace-'):
            raise ValueError('JWT_SECRET must be a random secret of at least 32 characters')
        invite = self.registration_invite_code.get_secret_value()
        if len(invite) < 12 or invite.startswith('replace-'):
            raise ValueError('Set a private invite code of at least 12 characters')
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
