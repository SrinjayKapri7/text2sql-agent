"""Whose answer is this? trace_id → person (one email or API key), so you can rate only your own answers."""
import logging

from redis import RedisError

from app.core.config import get_settings
from app.memory.redis_client import get_redis

log = logging.getLogger(__name__)


def _key(trace_id: str) -> str:
    return f"t2s:trace:{trace_id}"


def remember_owner(trace_id: str, person: str) -> None:
    """Redis down → the answer still works, it just can't be rated."""
    try:
        get_redis().set(_key(trace_id), person, ex=get_settings().feedback_ttl_s)
    except RedisError:
        log.warning("trace owner not saved (feedback off for this answer)")


def is_owner(trace_id: str, person: str) -> bool:
    """Raises RedisError if Redis is down (the caller answers 503)."""
    owner = get_redis().get(_key(trace_id))
    return owner is not None and owner.decode() == person
