"""What did this answer cost? A LangChain callback adds up the tokens of every LLM call.
Money is counted in micro-dollars (1,000,000 = $1): whole numbers, so Redis can add them exactly."""
import logging
import threading
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from openai import APIError

log = logging.getLogger(__name__)

# $ per 1M tokens (input, output) = micro-dollars per token. Checked Dec 23, 2026.
# Cached input is cheaper at OpenAI; we count the full price, so we never count too little.
PRICES: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-6-luna": (0.10, 0.50),
}
UNKNOWN_PRICE = (10.00, 50.00)      # model not in the table → count it as expensive, never as free
EMBEDDINGS_MICRO_USD = 3            # question ≤ 500 characters: always less than this


def price_of(model: str) -> tuple[float, float]:
    """'gpt-4.1-2025-04-14' → the price of 'gpt-4.1' (but 'gpt-4.1-mini' is another model)."""
    model = model.partition(":")[0]                  # 'gpt-6-luna:medium' (our .env style) → name only
    for name, price in PRICES.items():
        if model == name or model.startswith(f"{name}-20"):
            return price
    log.warning("no price for model %r: counted as the most expensive one", model)
    return UNKNOWN_PRICE


class CostMeter(BaseCallbackHandler):
    """One per question. Nodes can run in other threads → lock."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._micro_usd = 0.0
        self.uncertain = False       # OpenAI may have billed a call whose tokens we never saw

    @property
    def micro_usd(self) -> int:
        with self._lock:
            return round(self._micro_usd) + EMBEDDINGS_MICRO_USD

    def on_llm_end(self, response: Any, **kwargs: Any) -> None:
        for generations in response.generations:
            message = getattr(generations[0], "message", None)
            usage = getattr(message, "usage_metadata", None)
            if not usage:
                self.uncertain = True
                continue
            price_in, price_out = price_of(message.response_metadata.get("model_name", ""))
            with self._lock:
                self._micro_usd += (usage["input_tokens"] * price_in
                                    + usage["output_tokens"] * price_out)

    def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        # APIError = OpenAI refused or was unreachable: nothing to pay.
        # Anything else (e.g. the answer was cut at max_tokens) was billed.
        if not isinstance(error, APIError):
            self.uncertain = True
