"""Chat memory: the last few turns of ONE person's ONE conversation, so follow-ups make sense.
Key = person (one Google email or API key, from the token) + conversation_id (from the UI) → nobody
can read another person's chat, even with its id. Not user_id: all visitors share 'demo'.
Only answered turns are stored (question + our validated SQL), never result rows."""
import json
import logging

from redis import RedisError

from app.core.config import get_settings
from app.memory.redis_client import get_redis

log = logging.getLogger(__name__)


def _key(person: str, conversation_id: str) -> str:
    return f"t2s:mem:{person}:{conversation_id}"


def load_history(person: str, conversation_id: str) -> list[dict]:
    """Oldest first. Redis down → empty history (the agent still works, just without memory)."""
    n = get_settings().memory_turns
    try:
        raw = get_redis().lrange(_key(person, conversation_id), 0, n - 1)
    except RedisError:
        log.warning("chat memory unavailable (load)")
        return []
    return [json.loads(r) for r in reversed(raw)]


def save_turn(person: str, conversation_id: str, question: str, sql: str) -> None:
    s = get_settings()
    key = _key(person, conversation_id)
    entry = json.dumps({"question": question[:500], "sql": sql[:2000]})
    try:
        pipe = get_redis().pipeline()
        pipe.lpush(key, entry)                    # newest first
        pipe.ltrim(key, 0, s.memory_turns - 1)    # keep only the last N turns
        pipe.expire(key, s.memory_ttl_s)          # idle conversations disappear
        pipe.execute()
    except RedisError:
        log.warning("chat memory unavailable (save)")
