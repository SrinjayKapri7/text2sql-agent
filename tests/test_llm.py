"""What do we really send to OpenAI? Real ChatOpenAI client, fake OpenAI server (no key, no cost)."""
import json

import httpx
import pytest
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.core import llm
from app.core.cost import CostMeter, EMBEDDINGS_MICRO_USD


class Out(BaseModel):
    sql: str


@pytest.fixture
def sent(monkeypatch):
    """Every request body that would go to OpenAI."""
    requests = []

    def answer(request):
        requests.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 1, "model": "gpt-6-luna-2026-09-22",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": '{"sql": "SELECT 1"}'}}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 600, "total_tokens": 1600,
                      "completion_tokens_details": {"reasoning_tokens": 550}}})

    monkeypatch.setattr(llm, "ChatOpenAI", lambda **kw: ChatOpenAI(
        http_client=httpx.Client(transport=httpx.MockTransport(answer)), **kw))
    return requests


def ask(spec, **config):
    return llm.chat_model(spec, max_tokens=500).with_structured_output(Out).invoke("hi", config=config)


@pytest.mark.parametrize("spec", ["gpt-6-luna:none", "gpt-6-luna"])
def test_direct_answer(sent, spec):
    assert ask(spec).sql == "SELECT 1"
    path, body = sent[0]
    assert path.endswith("/chat/completions") and body["model"] == "gpt-6-luna"
    assert body["reasoning_effort"] == "none" and body["temperature"] == 0
    assert body["max_completion_tokens"] == 500
    assert body["response_format"]["type"] == "json_schema"          # structured output, not tools


def test_thinking_model_gets_no_temperature_and_more_room(sent):
    """OpenAI answers 400 when a thinking GPT-6 model gets a temperature."""
    ask("gpt-6-luna:medium")
    body = sent[0][1]
    assert body["reasoning_effort"] == "medium" and "temperature" not in body
    assert body["max_completion_tokens"] == 500 + llm.THINKING_TOKENS


def test_older_models_still_work(sent):
    """Way back: put the old names in .env, no code change (until OpenAI shuts them down)."""
    ask("gpt-4.1")
    body = sent[0][1]
    assert body["model"] == "gpt-4.1" and body["temperature"] == 0 and "reasoning_effort" not in body


def test_thinking_tokens_are_counted_as_money(sent):
    meter = CostMeter()
    ask("gpt-6-luna:medium", callbacks=[meter])
    assert meter.micro_usd == round(1000 * 0.10 + 600 * 0.50) + EMBEDDINGS_MICRO_USD
