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
    api_keys: SecretStr  # comma-separated "key:user_id" pairs, e.g. "k1:admin_all,k2:sp_manager"

    openai_api_key: SecretStr
    openai_model: str = "gpt-4o-mini"          # cheap model: router, picker, guard, easy SQL
    openai_model_hard: str = "gpt-4.1"         # stronger model: hard SQL only
    postgres_audit_user: str
    postgres_audit_password: SecretStr
    openai_embedding_model: str = "text-embedding-3-small"

    @property
    def api_key_users(self) -> dict[str, str | None]:
        """key → app user_id. A key without ':user_id' maps to None → RLS shows 0 rows."""
        out: dict[str, str | None] = {}
        for item in self.api_keys.get_secret_value().split(","):
            key, _, user = item.strip().partition(":")
            if key:
                out[key] = user.strip() or None
        return out

    @property
    def api_key_list(self) -> list[str]:
        return list(self.api_key_users)

    def _conninfo(self, user: str, password: SecretStr) -> str:
        return make_conninfo(
            host=self.postgres_host,
            port=self.postgres_port,
            dbname=self.postgres_db,
            user=user,
            password=password.get_secret_value(),
            application_name="text2sql-agent",
        )

    @property
    def ro_conninfo(self) -> str:
        """agent_ro connection string. Contains the password: never log it."""
        return self._conninfo(self.postgres_readonly_user, self.postgres_readonly_password)

    @property
    def audit_conninfo(self) -> str:
        """audit_writer connection string. Contains the password: never log it."""
        return self._conninfo(self.postgres_audit_user, self.postgres_audit_password)


@lru_cache
def get_settings() -> Settings:
    return Settings()