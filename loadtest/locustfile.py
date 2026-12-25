"""Load test for the live API. Needs an API key from the server's .env (first part of API_KEYS).

  export T2S_API_KEY=...
  uvx locust@2.48.0 -f loadtest/locustfile.py --host https://<SITE_HOST> --headless -u 10 -r 1 -t 5m -s 90

Real people ask a mix: some questions again and again (→ cache), many only once (→ full agent).
-s 90 lets the last answers finish, so their cost is counted.
At the end it prints latency (p50/p95) for cached and full answers, the cache-hit rate, and the
real cost, read from the app's own meter (/v1/usage). Uses real OpenAI money: about one cent or
less per 10 questions."""
import itertools
import os
import random

import requests
from locust import HttpUser, between, events, task

HEADERS = {"X-API-Key": os.environ["T2S_API_KEY"]}

POPULAR = [
    "How many orders were delivered?",
    "Which 5 states have the most sellers?",
    "What is the average review score?",
    "What is the total revenue per year?",
    "How many payments were made with each payment type?",
]
# All 27 states: enough new questions for the whole test. With 12, they ran out after 4 minutes and
# every later question came from the cache, so the cache-hit rate looked better than it is.
STATES = ["AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE",
          "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO"]
TEMPLATES = [
    "How many orders were placed by customers from {state} in {year}?",                        # easy
    "What was the total revenue from customers in {state} in {year}?",                         # hard
    "What was the average review score of orders from {state} in {year}?",
    "Which 3 product categories sold the most items to customers in {state} in {year}?",
]
# every combination once, in random order → each one is a new question for the cache
_combos = [t.format(state=s, year=y) for t, s, y in itertools.product(TEMPLATES, STATES, [2017, 2018])]
random.shuffle(_combos)
unique_questions = itertools.cycle(_combos)

answers = {"full": 0, "cached": 0}
start_left: float | None = None


def _left(host: str) -> float:
    r = requests.get(f"{host}/v1/usage", headers=HEADERS, timeout=15)
    r.raise_for_status()
    return r.json()["you"]["left_usd"]


@events.test_start.add_listener
def _start(environment, **_):
    global start_left
    start_left = _left(environment.host)
    print(f"credit left before the test: ${start_left:.3f}")


@events.test_stop.add_listener
def _stop(environment, **_):
    total = sum(answers.values())
    if not total:
        return
    spent = (start_left or 0) - _left(environment.host)
    stats = environment.stats
    print("\n=== numbers for the README ===")
    for kind in ("full", "cached"):
        e = stats.get(f"answer ({kind})", "POST")
        if e.num_requests:
            print(f"{kind:7} {e.num_requests:4} answers   p50 {e.get_response_time_percentile(0.5) / 1000:.1f} s"
                  f"   p95 {e.get_response_time_percentile(0.95) / 1000:.1f} s")
    print(f"cache hits {100 * answers['cached'] / total:.0f}%   errors {stats.total.num_failures}"
          f"   questions per minute {60 * total / max(1, stats.total.last_request_timestamp - stats.total.start_time):.0f}")
    print(f"cost ${spent:.4f} = ${spent / total:.5f} per question")


class Analyst(HttpUser):
    wait_time = between(5, 15)          # a person reads the answer before asking the next one

    @task(3)
    def popular(self):
        self.ask(random.choice(POPULAR))

    @task(7)
    def something_new(self):
        self.ask(next(unique_questions))

    def ask(self, question: str) -> None:
        with self.client.post("/v1/query", json={"question": question}, headers=HEADERS,
                              name="answer (failed)", timeout=120, catch_response=True) as r:
            if r.status_code != 200:
                r.failure(f"HTTP {r.status_code}: {r.text[:100]}")
                return
            body = r.json()
            if body["status"] != "ok":
                r.failure(f"{body['status']}: {question}")
                return
            kind = "cached" if body["cached"] else "full"
            answers[kind] += 1
            r.request_meta["name"] = f"answer ({kind})"
            r.success()
