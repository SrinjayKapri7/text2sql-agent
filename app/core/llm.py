"""The one place where chat models are created.

A model in .env is written as  name:effort , for example
  gpt-6-luna:none     answer directly        → safety check, router, table picker, easy SQL
  gpt-6-luna:medium   think first, then answer → hard SQL
Older models have no effort: just the name (gpt-4.1)."""
from langchain_openai import ChatOpenAI

from app.core.config import get_settings

TIMEOUT_S = 60                 # a stuck call must not block a visitor for minutes
THINKING_TOKENS = 8000         # thinking is billed as output, so it needs its own room (and a cap)


def chat_model(spec: str, *, max_tokens: int) -> ChatOpenAI:
    """max_tokens = the longest answer we accept: it caps the price of one call."""
    name, _, effort = spec.partition(":")
    if not effort and name.startswith("gpt-6"):
        effort = "none"        # OpenAI's own default is 'medium': slower, and it refuses temperature
    options: dict = {"model": name, "max_tokens": max_tokens}
    if effort:
        options["reasoning_effort"] = effort
    if effort in ("", "none"):
        options["temperature"] = 0                  # same question → same SQL
    else:
        options["max_tokens"] = max_tokens + THINKING_TOKENS      # temperature is not allowed here
    return ChatOpenAI(api_key=get_settings().openai_api_key, timeout=TIMEOUT_S, max_retries=2,
                      **options)
