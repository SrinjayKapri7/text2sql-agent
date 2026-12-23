from functools import lru_cache

from psycopg.conninfo import make_conninfo
from pydantic import SecretStr, field_validator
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
    openai_model: str = "gpt-6-luna:none"         # guard, router, picker, easy SQL
    openai_model_hard: str = "gpt-6-luna:medium"  # hard SQL: thinks first (app/core/llm.py)
    postgres_audit_user: str
    postgres_audit_password: SecretStr
    openai_embedding_model: str = "text-embedding-3-small"

    # web UI login (Google → Next.js → signed JWT → this API)
    auth_jwt_secret: SecretStr                 # shared with the Next.js server only, 32+ chars
    admin_emails: str = ""                     # comma-separated; first login → admin_all, others → demo
    postgres_auth_user: str = "auth_writer"
    postgres_auth_password: SecretStr

    # Redis: per-user chat memory + semantic cache (scoped by access level)
    redis_url: SecretStr                       # redis://:password@host:6379/0 — password required
    memory_turns: int = 5                      # last N turns used to understand follow-ups
    memory_ttl_s: int = 2 * 60 * 60            # a conversation is forgotten after 2 h idle
    cache_ttl_s: int = 60 * 60                 # cached answers live 1 h (data may change)
    cache_min_similarity: float = 0.95         # cosine similarity needed for a cache hit
    cache_max_entries: int = 200               # per access scope; oldest dropped first
    feedback_ttl_s: int = 24 * 60 * 60         # an answer can be rated 👍/👎 for 24 h

    # Limits (app/core/limits.py). Visitors = everyone who logs in with Google.
    requests_per_minute: int = 60              # any /v1 call, per person
    questions_per_minute: int = 10
    user_daily_usd: float = 0.25               # one visitor, per day
    app_daily_usd: float = 3.00                # everybody together, per day
    trusted_requests_per_minute: int = 300     # ADMIN_EMAILS + API keys (load test)
    trusted_questions_per_minute: int = 120
    trusted_daily_usd: float = 2.00
    question_reserve_usd: float = 0.02         # blocked while a question runs, then the real cost

    # Langfuse tracing (keys empty → tracing off). PII is masked before export.
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: str = "https://cloud.langfuse.com"   # US region: https://us.cloud.langfuse.com
    langfuse_environment: str = "development"               # production on the server
    prompt_label: str = "production"                        # which prompt version to use
    tracing_enabled: bool = True                            # tests set TRACING_ENABLED=false

    @field_validator("auth_jwt_secret")
    @classmethod
    def _secret_long_enough(cls, v: SecretStr) -> SecretStr:
        if len(v.get_secret_value()) < 32:
            raise ValueError("AUTH_JWT_SECRET must be at least 32 characters")
        return v

    @property
    def admin_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}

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

    @property
    def auth_conninfo(self) -> str:
        """auth_writer connection string. Contains the password: never log it."""
        return self._conninfo(self.postgres_auth_user, self.postgres_auth_password)


@lru_cache
def get_settings() -> Settings:
    return Settings()
