"""Whose answer is this? trace_id → user_id, so a user can rate only their own answers."""
import logging

from redis import RedisError

from app.core.config import get_settings
from app.memory.redis_client import get_redis

log = logging.getLogger(__name__)


def _key(trace_id: str) -> str:
    return f"t2s:trace:{trace_id}"


def remember_owner(trace_id: str, user_id: str | None) -> None:
    """Redis down → the answer still works, it just can't be rated."""
    if not user_id:
        return
    try:
        get_redis().set(_key(trace_id), user_id, ex=get_settings().feedback_ttl_s)
    except RedisError:
        log.warning("trace owner not saved (feedback off for this answer)")


def is_owner(trace_id: str, user_id: str | None) -> bool:
    """Raises RedisError if Redis is down (the caller answers 503)."""
    owner = get_redis().get(_key(trace_id))
    return bool(user_id) and owner is not None and owner.decode() == user_id
