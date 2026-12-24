"""Semantic cache: same (or same-meaning) question + same access scope → reuse the answer.

Safety rules:
- Scope = the user's allowed states (from RLS), hashed. Users who see different rows can never
  share an entry, and a permission change means a new scope → old entries are never served.
- Numbers in the question must match exactly ("top 5" ≠ "top 10" even if embeddings are close).
- The important words must match too: "orders from SP" ≠ "orders from RJ", "most" ≠ "fewest".
  Embeddings put such pairs very close together. Only filler words and word order may differ.
  A wrong "different" costs one normal answer; a wrong "same" shows somebody a false number.
- Only answers that passed the output guardrail are stored. Entries expire (TTL).
- Redis down → behave like a cache miss."""
import base64
import hashlib
import json
import logging
import re
import time

import numpy as np
from redis import RedisError

from app.core.config import get_settings
from app.memory.redis_client import get_redis

log = logging.getLogger(__name__)
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
WORD = re.compile(r"[^\W\d_]+")
STATE_CODE = re.compile(r"\b[A-Z]{2}\b")          # SP, RJ, TO (Tocantins, not the word "to") ...
# Words that never change the answer. Not in here on purpose: not, without, no, per, total, most...
FILLER = frozenset("""
    a an the of in on for from to at and with is are was were be been there do does did have has had
    how many much number count what which show me give tell list please can could you i we our us all
""".split())


def scope_for(states: list[str]) -> str:
    """Same set of states → same scope, whatever the order."""
    return hashlib.sha256(",".join(sorted(states)).encode()).hexdigest()[:16]


def _norm(question: str) -> str:
    return " ".join(question.lower().split())


def _numbers(question: str) -> list[str]:
    return sorted(NUMBER.findall(question))


def _words(question: str) -> list[str]:
    """The words that carry the meaning, in any order. 'sellers' = 'seller', 'by state' = 'per state'."""
    codes = STATE_CODE.findall(question)
    words = [w.lower() for w in WORD.findall(question) if w not in codes]
    words = ["per" if w in ("by", "each", "every") else w for w in words if w not in FILLER]
    words = [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words]
    # codes keep their order: "sellers in SP, customers in RJ" is not the reverse
    return sorted(words) + codes


def _unit(vec: list[float]) -> np.ndarray:
    v = np.asarray(vec, dtype=np.float32)
    n = float(np.linalg.norm(v))
    return v / n if n else v


def _index_key(scope: str) -> str:
    return f"t2s:cache:{scope}:idx"


def _entry_key(scope: str, entry_id: str) -> str:
    return f"t2s:cache:{scope}:e:{entry_id}"


def lookup(scope: str, question: str, vec: list[float]) -> dict | None:
    """Best entry with similarity ≥ threshold, same numbers and same important words, else None."""
    s = get_settings()
    r = get_redis()
    try:
        r.zremrangebyscore(_index_key(scope), 0, time.time() - s.cache_ttl_s)
        ids = r.zrevrange(_index_key(scope), 0, s.cache_max_entries - 1)
        raws = r.mget([_entry_key(scope, i.decode()) for i in ids]) if ids else []
    except RedisError:
        log.warning("semantic cache unavailable (lookup)")
        return None

    q, nums, words = _unit(vec), _numbers(question), _words(question)
    best: tuple[float, dict] | None = None
    for raw in raws:
        if raw is None:                       # entry expired, index not cleaned yet
            continue
        e = json.loads(raw)
        if e["nums"] != nums or _words(e["q"]) != words:
            continue
        v = np.frombuffer(base64.b64decode(e["vec"]), dtype=np.float32)
        sim = float(v @ q)
        if sim >= s.cache_min_similarity and (best is None or sim > best[0]):
            best = (sim, e)
    if best is None:
        return None
    return {"similarity": round(best[0], 4), "question": best[1]["q"], "answer": best[1]["answer"]}


def store(scope: str, question: str, vec: list[float], answer: dict) -> None:
    """answer = JSON-safe dict (sql, columns, rows, route, output_report)."""
    s = get_settings()
    entry_id = hashlib.sha256(_norm(question).encode()).hexdigest()[:24]
    entry = json.dumps({
        "q": question[:500],
        "nums": _numbers(question),
        "vec": base64.b64encode(_unit(vec).tobytes()).decode(),
        "answer": answer,
    })
    idx = _index_key(scope)
    try:
        pipe = get_redis().pipeline()
        pipe.set(_entry_key(scope, entry_id), entry, ex=s.cache_ttl_s)
        pipe.zadd(idx, {entry_id: time.time()})
        pipe.zremrangebyrank(idx, 0, -(s.cache_max_entries + 1))   # keep the newest N
        pipe.expire(idx, s.cache_ttl_s)
        pipe.execute()
    except RedisError:
        log.warning("semantic cache unavailable (store)")
