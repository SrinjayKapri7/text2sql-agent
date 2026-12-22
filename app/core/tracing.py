"""Langfuse tracing: every question = one trace (a "patient file" of every step).

Privacy rule: personal data is removed BEFORE anything leaves this server.
- result rows are never sent (replaced by "<N rows hidden>")
- every other text goes through the same PII cleaner as the output guardrail
  (Guardrails AI DetectPII / Presidio + Brazilian CPF/phone regex)
- if cleaning fails, the text is hidden completely (fail closed)
No Langfuse keys → tracing is simply off; the agent works the same."""
import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from opentelemetry import trace as otel_trace

from app.core.config import get_settings

log = logging.getLogger(__name__)

HIDDEN_KEYS = {"rows"}          # query results: never traced, only their count
MAX_DEPTH = 12


@lru_cache(maxsize=4096)
def _clean_text(text: str) -> str:
    """Same PII cleaner as the output guardrail. Prompts repeat → cached."""
    from app.graph.output_guard import redact
    try:
        return redact(text)[0]
    except Exception:
        log.warning("PII mask failed; text hidden from the trace")
        return "<hidden: PII check failed>"


def _mask(value: Any, depth: int = 0) -> Any:
    if depth > MAX_DEPTH:
        return "<hidden: too deep>"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return _clean_text(value)
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k in HIDDEN_KEYS and isinstance(v, (list, tuple)):
                out[k] = f"<{len(v)} rows hidden>"
            else:
                out[k] = _mask(v, depth + 1)
        return out
    if isinstance(value, (list, tuple, set)):
        return [_mask(v, depth + 1) for v in value]
    return _clean_text(str(value))  # unknown object → text → cleaned


def mask_pii(*, data: Any, **kwargs: Any) -> Any:
    """Langfuse calls this on every input / output / metadata before export."""
    return _mask(data)


@lru_cache
def get_langfuse():
    """One Langfuse client per process, or None when tracing is off."""
    s = get_settings()
    if not s.tracing_enabled or not (s.langfuse_public_key and s.langfuse_secret_key):
        log.info("Langfuse tracing is off")
        return None
    from langfuse import Langfuse
    return Langfuse(
        public_key=s.langfuse_public_key.get_secret_value(),
        secret_key=s.langfuse_secret_key.get_secret_value(),
        base_url=s.langfuse_base_url,
        environment=s.langfuse_environment,
        mask=mask_pii,
        timeout=10,
    )


def new_trace_id() -> str | None:
    """We choose the trace id up front, so the UI can send 👍/👎 for this exact answer."""
    lf = get_langfuse()
    return lf.create_trace_id() if lf else None


def graph_config(trace_id: str | None, *, user_id: str | None, session_id: str | None = None,
                 tags: list[str] | None = None, name: str = "text2sql") -> dict[str, Any]:
    """LangGraph config that sends this run to Langfuse. {} when tracing is off."""
    if not trace_id or get_langfuse() is None:
        return {}
    from langfuse.langchain import CallbackHandler
    metadata: dict[str, Any] = {"langfuse_user_id": user_id or "anonymous"}
    if session_id:
        metadata["langfuse_session_id"] = session_id      # one chat = one Langfuse session
    if tags:
        metadata["langfuse_tags"] = tags
    return {
        "callbacks": [CallbackHandler(trace_context={"trace_id": trace_id})],
        "run_name": name,
        "metadata": metadata,
    }


@lru_cache
def _encoding(model: str):
    import tiktoken
    return tiktoken.encoding_for_model(model)


def count_tokens(model: str, text: str) -> int | None:
    """Same tokenizer OpenAI bills with. None if it can't be loaded (never breaks an answer)."""
    try:
        return len(_encoding(model).encode(text, disallowed_special=()))
    except Exception:
        log.warning("token count failed", exc_info=True)
        return None


@contextmanager
def embedding_span(model: str, text: str) -> Iterator[Callable[[int], None]]:
    """Show one embedding call (model + tokens → cost) inside the current trace.
    LangChain callbacks don't cover embeddings, so we add this step ourselves.
    Outside a trace (scripts, tests) it does nothing."""
    lf = get_langfuse()
    if lf is None or not otel_trace.get_current_span().is_recording():
        yield lambda dimensions: None
        return
    with lf.start_as_current_observation(name="embed_query", as_type="embedding",
                                         model=model, input=text) as obs:
        def done(dimensions: int) -> None:
            n = count_tokens(model, text)
            obs.update(output={"dimensions": dimensions},          # never the vector itself
                       usage_details={"input": n, "total": n} if n is not None else None)
        yield done


def score(name: str, value: bool | float, *, trace_id: str | None = None,
          session_id: str | None = None, comment: str | None = None) -> None:
    """Attach a result to one answer (trace_id) or to a whole eval run (session_id).
    bool → pass/fail score, number → numeric score. Does nothing when tracing is off."""
    lf = get_langfuse()
    if lf is None or not (trace_id or session_id):
        return
    lf.create_score(name=name, value=float(value), trace_id=trace_id, session_id=session_id,
                    data_type="BOOLEAN" if isinstance(value, bool) else "NUMERIC",
                    comment=comment)


def flush() -> None:
    """Send what is still buffered (end of a script, app shutdown)."""
    lf = get_langfuse()
    if lf is not None:
        try:
            lf.flush()
        except Exception:
            log.warning("Langfuse flush failed", exc_info=True)
