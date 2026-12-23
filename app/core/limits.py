"""Limits that protect the OpenAI bill and the server (OWASP LLM: unbounded consumption).

1. Requests per minute     every /v1 endpoint, per person
2. Questions per minute    questions are the expensive ones, so a lower limit
3. Dollars per day         per person
4. Dollars per day         the whole app: many Google accounts together can't pass this one

"Person" = the Google email or the API key, NOT the app user_id: all visitors share the user_id
'demo', so with user_id one visitor could use up everybody's questions.

Before a question runs we RESERVE its highest expected cost; afterwards we replace that with the
real cost. Without this, 10 questions sent at the same moment would all pass the same check.

Redis down → no questions (fail closed). Memory and cache are optional; the spending limit isn't."""
import hashlib
import logging
import secrets
import time
from dataclasses import dataclass

from fastapi import Depends, HTTPException
from redis import RedisError

from app.core.config import Settings, get_settings
from app.core.cost import CostMeter
from app.core.security import Identity, current_identity
from app.memory.redis_client import get_redis

log = logging.getLogger(__name__)

PREFIX = "t2s:limit"
WINDOW_MS = 60_000
DAY_S = 24 * 60 * 60

MESSAGES = {
    "rate": "You're asking too fast. Please wait a few seconds and try again.",
    "user_budget": "You've used all your questions for today. Please come back tomorrow.",
    "app_budget": "This free demo has a daily budget for all visitors together, and it is used up for today. "
                  "Please come back tomorrow.",
    "unavailable": "The service is busy right now. Please try again in a minute.",
}

# One Lua script = one step for Redis: no other request can get in between check and write.
# Sliding window: really "the last 60 seconds", so no double burst when a new minute starts.
# KEYS: 1 window, [2 person's spend today, 3 app's spend today]
# ARGV: 1 now ms, 2 window ms, 3 max per window, 4 unique id, [5 reserve, 6 person cap, 7 app cap]
ADMIT_LUA = """
local now, window, max = tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3])
if KEYS[2] then
  local reserve = tonumber(ARGV[5])
  if tonumber(redis.call('GET', KEYS[2]) or '0') + reserve > tonumber(ARGV[6]) then
    return {'user_budget', 0}
  end
  if tonumber(redis.call('GET', KEYS[3]) or '0') + reserve > tonumber(ARGV[7]) then
    return {'app_budget', 0}
  end
end
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
if redis.call('ZCARD', KEYS[1]) >= max then
  local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  return {'rate', tonumber(oldest[2]) + window - now}
end
redis.call('ZADD', KEYS[1], now, ARGV[4])
redis.call('PEXPIRE', KEYS[1], window)
for i = 2, #KEYS do
  redis.call('INCRBY', KEYS[i], ARGV[5])
  redis.call('EXPIRE', KEYS[i], 172800)
end
return {'ok', 0}
"""


@dataclass(frozen=True)
class Limits:
    requests_per_minute: int
    questions_per_minute: int
    daily_micro_usd: int


def _micro(usd: float) -> int:
    return round(usd * 1_000_000)


def limits_for(identity: Identity, s: Settings) -> Limits:
    """Owner and scripts (API key, e.g. the load test) get more than a visitor."""
    if identity.email is None or identity.email in s.admin_email_set:
        return Limits(s.trusted_requests_per_minute, s.trusted_questions_per_minute,
                      _micro(s.trusted_daily_usd))
    return Limits(s.requests_per_minute, s.questions_per_minute, _micro(s.user_daily_usd))


def _person(identity: Identity) -> str:
    """Hashed: no email addresses in Redis or in the logs."""
    who = f"email:{identity.email}" if identity.email else f"key:{identity.key_id}"
    return hashlib.sha256(who.encode()).hexdigest()[:24]


def _today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())          # a new day starts at 00:00 UTC


def _refuse(reason: str, retry_after_s: int, person: str) -> HTTPException:
    log.warning("limit: %s (person %s)", reason, person[:8])
    return HTTPException(
        status_code=503 if reason == "unavailable" else 429,
        detail={"code": reason, "message": MESSAGES[reason]},
        headers={"Retry-After": str(retry_after_s)},
    )


def _admit(person: str, keys: list[str], args: list[int]) -> None:
    """Counts this request, or raises 429 / 503."""
    now = int(time.time() * 1000)
    try:
        code, wait_ms = get_redis().eval(
            ADMIT_LUA, len(keys), *keys, now, WINDOW_MS, args[0], secrets.token_hex(8), *args[1:])
    except RedisError:
        log.exception("limits: Redis is unavailable")
        raise _refuse("unavailable", 60, person)
    reason = code.decode()
    if reason == "ok":
        return
    wait_s = -(-int(wait_ms) // 1000) if reason == "rate" else DAY_S - int(time.time()) % DAY_S
    raise _refuse(reason, max(1, wait_s), person)


def limit_requests(identity: Identity = Depends(current_identity),
                   s: Settings = Depends(get_settings)) -> None:
    """For every logged-in endpoint."""
    person = _person(identity)
    _admit(person, [f"{PREFIX}:req:{person}"], [limits_for(identity, s).requests_per_minute])


class Quota:
    """The reserved money for one question. Always call settle() at the end."""

    def __init__(self, keys: list[str], reserved: int) -> None:
        self.meter = CostMeter()
        self._keys, self._reserved, self._settled = keys, reserved, False

    def settle(self, *, finished: bool = True) -> None:
        """Replace the reservation with the real cost.
        Not finished (visitor closed the tab) or unsure → keep at least the reservation."""
        if self._settled:
            return
        self._settled = True
        cost = self.meter.micro_usd
        if not finished or self.meter.uncertain:
            cost = max(cost, self._reserved)
        try:
            pipe = get_redis().pipeline()
            for k in self._keys:
                pipe.incrby(k, cost - self._reserved)
            pipe.execute()
        except RedisError:
            log.warning("limits: real cost not saved, the reservation stays")


def _spend_keys(person: str) -> list[str]:
    day = _today()
    return [f"{PREFIX}:usd:{day}:{person}", f"{PREFIX}:usd:{day}:app"]


def reserve_question(identity: Identity, s: Settings) -> Quota:
    person, limits = _person(identity), limits_for(identity, s)
    spend = _spend_keys(person)
    reserve = _micro(s.question_reserve_usd)
    _admit(person, [f"{PREFIX}:q:{person}", *spend],
           [limits.questions_per_minute, reserve, limits.daily_micro_usd, _micro(s.app_daily_usd)])
    return Quota(spend, reserve)


def credit(identity: Identity, s: Settings) -> dict:
    """Today's credit in dollars: this person's own and the whole app's (the UI shows both).
    used_up = this one is too low for another question, so the next question would be refused."""
    my_cap, app_cap = limits_for(identity, s).daily_micro_usd, _micro(s.app_daily_usd)
    mine, everyone = (int(v or 0) for v in get_redis().mget(_spend_keys(_person(identity))))
    reserve = _micro(s.question_reserve_usd)

    def usd(cap: int, used: int) -> dict:
        return {"left_usd": max(0, cap - used) / 1_000_000, "limit_usd": cap / 1_000_000,
                "used_up": used + reserve > cap}
    return {"you": usd(my_cap, mine), "app": usd(app_cap, everyone)}
