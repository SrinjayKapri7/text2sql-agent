"""Router: classify the question (easy / hard / off_topic) and pick the model for SQL generation."""
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.llm import chat_model
from app.graph.prompt_store import get_prompt

Route = Literal["easy", "hard", "off_topic"]

OFF_TOPIC_MESSAGE = (
    "off_topic: I can only answer questions about the shop data "
    "(orders, customers, products, sellers, payments, reviews)."
)


class RouteDecision(BaseModel):
    route: Route = Field(description="easy, hard or off_topic")
    reason: str = Field(description="Short reason")


@lru_cache
def _router_llm():
    return chat_model(get_settings().openai_model, max_tokens=500).with_structured_output(RouteDecision)


def classify(question: str) -> RouteDecision:
    prompt = get_prompt("router")
    return _router_llm().invoke(
        [("system", prompt.text), ("human", f"<question>{question}</question>")],
        config=prompt.config,
    )


def model_for(route: str) -> str:
    """hard → the model that thinks first; everything else → the direct one."""
    s = get_settings()
    return s.openai_model_hard if route == "hard" else s.openai_model
