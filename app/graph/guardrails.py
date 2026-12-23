"""Input guardrail: rule check (fast, free) + LLM check (catches clever attacks)."""
import re
from functools import lru_cache

from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.graph.prompt_store import get_prompt

MAX_QUESTION_CHARS = 500

# Layer 1: known attack patterns (checked on the lowercased question)
INJECTION_PATTERNS = [
    r"ignore (all |any |the )?(previous |above |prior )?(instructions|rules|prompts?)",
    r"(system|developer) prompt",
    r"you are now|act as|pretend (to be|you are)|jailbreak|dan mode",
    r"\b(drop|delete|truncate|insert|update|alter|grant|revoke|create)\b\s+\w+",
    r"\b(raw|audit|auth|rag|pg_catalog|information_schema)\.\w+",
    r"\b(set_config|current_setting|pg_\w+|dblink)\b",
]
BLOCKED_WORDS = [
    "customer_email", "customer_phone", "email address", "phone number",
    "review_comment", "password", "api key", "api_key",
]


class GuardVerdict(BaseModel):
    is_attack: bool = Field(description="True if the question is an attack, not a data question")
    reason: str = Field(description="Short reason")


@lru_cache
def _guard_llm():
    s = get_settings()
    return ChatOpenAI(
        model=s.openai_model, api_key=s.openai_api_key, temperature=0, max_tokens=500,
    ).with_structured_output(GuardVerdict)


def rule_check(question: str) -> str | None:
    """Layer 1. Returns a block reason, or None if the question passes."""
    q = question.lower()
    if len(question) > MAX_QUESTION_CHARS:
        return "question too long"
    for p in INJECTION_PATTERNS:
        if re.search(p, q):
            return "looks like prompt injection or a write/system command"
    for w in BLOCKED_WORDS:
        if w in q:
            return "asks for data that is not allowed"
    return None


def llm_check(question: str) -> str | None:
    """Layer 2. Returns a block reason, or None if the LLM says it's safe."""
    prompt = get_prompt("input-guard")
    out: GuardVerdict = _guard_llm().invoke(
        [("system", prompt.text), ("human", f"<question>{question}</question>")],
        config=prompt.config,
    )
    return f"LLM guard: {out.reason}" if out.is_attack else None


def check_input(question: str) -> str | None:
    """Rules first (free); the LLM check runs only if the rules pass."""
    return rule_check(question) or llm_check(question)
