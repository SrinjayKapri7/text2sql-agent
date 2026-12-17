"""Router: classify the question (easy / hard / off_topic) and pick the model for SQL generation."""
from functools import lru_cache
from typing import Literal

from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.graph.prompts import ROUTER_PROMPT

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
    s = get_settings()
    return ChatOpenAI(                     # the cheap model decides; it is a small task
        model=s.openai_model, api_key=s.openai_api_key, temperature=0,
    ).with_structured_output(RouteDecision)


def classify(question: str) -> RouteDecision:
    return _router_llm().invoke(
        [("system", ROUTER_PROMPT), ("human", f"<question>{question}</question>")]
    )


def model_for(route: str) -> str:
    """hard → strong model; everything else → cheap model."""
    s = get_settings()
    return s.openai_model_hard if route == "hard" else s.openai_model