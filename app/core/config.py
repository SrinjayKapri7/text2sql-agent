from functools import lru_cache

from psycopg.conninfo import make_conninfo
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All config comes from env vars / .env. Nothing hardcoded."""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    postgres_host: str = "localhost"
    postgres_port: int = 5433
    postgres_db: str
    postgres_readonly_user: str
    postgres_readonly_password: SecretStr
    api_keys: SecretStr  # comma-separated list of valid keys

    openai_api_key: SecretStr
    openai_model: str = "gpt-4o-mini"

    @property
    def api_key_list(self) -> list[str]:
        return [k.strip() for k in self.api_keys.get_secret_value().split(",") if k.strip()]

    @property
    def ro_conninfo(self) -> str:
        """Connection string for agent_ro. Contains the password: never log it."""
        return make_conninfo(
            host=self.postgres_host,
            port=self.postgres_port,
            dbname=self.postgres_db,
            user=self.postgres_readonly_user,
            password=self.postgres_readonly_password.get_secret_value(),
            application_name="text2sql-agent",
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()