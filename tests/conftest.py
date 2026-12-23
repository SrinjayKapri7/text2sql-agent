"""Runs before every test file: tests never send traces to Langfuse."""
import os
import secrets

import pytest

os.environ["TRACING_ENABLED"] = "false"


@pytest.fixture(autouse=True)
def own_limits(monkeypatch):
    """Every test starts with empty counters and never touches today's real spending."""
    from app.core import limits
    prefix = f"t2s:test:{secrets.token_hex(6)}"
    monkeypatch.setattr(limits, "PREFIX", prefix)
    yield prefix
    from redis import RedisError

    from app.memory.redis_client import get_redis
    try:
        keys = list(get_redis().scan_iter(f"{prefix}:*"))
        if keys:
            get_redis().delete(*keys)
    except RedisError:
        pass
