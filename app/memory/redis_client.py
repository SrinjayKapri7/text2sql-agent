"""One Redis connection for memory + cache. Short timeouts: Redis is an optimisation, never a blocker."""
from functools import lru_cache

import redis

from app.core.config import get_settings


@lru_cache
def get_redis() -> redis.Redis:
    return redis.Redis.from_url(
        get_settings().redis_url.get_secret_value(),
        socket_timeout=1.0,
        socket_connect_timeout=1.0,
        health_check_interval=30,
    )
