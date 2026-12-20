"""Chat memory: the last few turns of ONE user's ONE conversation, so follow-ups make sense.
Key = user_id (from the token) + conversation_id (from the UI) → nobody can read another user's chat.
Only answered turns are stored (question + our validated SQL), never result rows."""
import json
import logging

from redis import RedisError

from app.core.config import get_settings
from app.memory.redis_client import get_redis

log = logging.getLogger(__name__)


def _key(user_id: str, conversation_id: str) -> str:
    return f"t2s:mem:{user_id}:{conversation_id}"


def load_history(user_id: str, conversation_id: str) -> list[dict]:
    """Oldest first. Redis down → empty history (the agent still works, just without memory)."""
    n = get_settings().memory_turns
    try:
        raw = get_redis().lrange(_key(user_id, conversation_id), 0, n - 1)
    except RedisError:
        log.warning("chat memory unavailable (load)")
        return []
    return [json.loads(r) for r in reversed(raw)]


def save_turn(user_id: str, conversation_id: str, question: str, sql: str) -> None:
    s = get_settings()
    key = _key(user_id, conversation_id)
    entry = json.dumps({"question": question[:500], "sql": sql[:2000]})
    try:
        pipe = get_redis().pipeline()
        pipe.lpush(key, entry)                    # newest first
        pipe.ltrim(key, 0, s.memory_turns - 1)    # keep only the last N turns
        pipe.expire(key, s.memory_ttl_s)          # idle conversations disappear
        pipe.execute()
    except RedisError:
        log.warning("chat memory unavailable (save)")
