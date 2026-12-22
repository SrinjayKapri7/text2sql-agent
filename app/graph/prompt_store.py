"""Prompt versioning: prompts live in Langfuse (v1, v2, ...), prompts.py is the safe local copy.

- get_prompt() returns the version that carries our label (default: production)
- each LLM call passes `config=prompt.config` → the trace shows which version wrote the answer
- Langfuse off, down, or the prompt was edited badly (a {{variable}} is missing) → local copy
Publish a change made in prompts.py:  uv run python -m scripts.push_prompts"""
import logging
import string
import time
from dataclasses import dataclass, field
from typing import Any

from langfuse.api import NotFoundError

from app.core import tracing
from app.core.config import get_settings
from app.graph.prompts import (
    GUARD_PROMPT, PICKER_PROMPT, REWRITE_PROMPT, ROUTER_PROMPT, SYSTEM_PROMPT,
)

log = logging.getLogger(__name__)

LOCAL_PROMPTS = {
    "sql-generator": SYSTEM_PROMPT,
    "table-picker": PICKER_PROMPT,
    "input-guard": GUARD_PROMPT,
    "router": ROUTER_PROMPT,
    "follow-up-rewriter": REWRITE_PROMPT,
}
CACHE_TTL_S = 300          # a new version is picked up within ~5 minutes, no restart
FETCH_TIMEOUT_S = 3
PAUSE_S = 60               # Langfuse unreachable → use local copies this long, then try again

_paused_until = 0.0


@dataclass(frozen=True)
class Prompt:
    text: str
    name: str
    version: int | None = None                              # None = local copy
    config: dict[str, Any] = field(default_factory=dict)    # give this to llm.invoke(config=...)


def variables(name: str) -> set[str]:
    """{schema}, {examples}, ... used by the local prompt."""
    return {v for _, v, _, _ in string.Formatter().parse(LOCAL_PROMPTS[name]) if v}


def to_langfuse(name: str) -> str:
    """Local {schema} → Langfuse {{schema}}."""
    return LOCAL_PROMPTS[name].format(**{v: "{{" + v + "}}" for v in variables(name)})


def _fetch(name: str):
    """The labelled prompt from Langfuse (SDK caches it), or None → use the local copy."""
    global _paused_until
    lf = tracing.get_langfuse()
    if lf is None or time.monotonic() < _paused_until:
        return None
    label = get_settings().prompt_label
    try:
        p = lf.get_prompt(name, label=label, type="text", cache_ttl_seconds=CACHE_TTL_S,
                          fetch_timeout_seconds=FETCH_TIMEOUT_S, max_retries=1)
    except Exception as e:
        _paused_until = time.monotonic() + PAUSE_S
        why = "not published yet" if isinstance(e, NotFoundError) else type(e).__name__
        log.warning("prompt '%s' (%s): %s → local copies for %ss", name, label, why, PAUSE_S)
        return None
    if set(p.variables) != variables(name):
        log.error("prompt '%s' v%s has variables %s, expected %s → local copy",
                  name, p.version, sorted(set(p.variables)), sorted(variables(name)))
        return None
    return p


def get_prompt(name: str, **values: str) -> Prompt:
    p = _fetch(name)
    if p is None:
        return Prompt(LOCAL_PROMPTS[name].format(**values), name)
    return Prompt(p.compile(**values), name, p.version, {"metadata": {"langfuse_prompt": p}})
