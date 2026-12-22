from app.graph import nodes
from app.graph.graph import after_run, after_validate
from app.graph.nodes import MAX_ATTEMPTS, SQLOutput, generate_sql


# ---- routing decisions ----
def test_ok_goes_to_run_then_end():
    assert after_validate({"error": None}) == "run"
    assert after_run({"error": None}) == "output_guard"


def test_bad_sql_is_retried():
    s = {"error": "column not found", "failed_sql": "SELECT x FROM orders", "attempts": 1}
    assert after_validate(s) == "generate"
    assert after_run(s) == "generate"


def test_stops_after_max_attempts():
    s = {"error": "boom", "failed_sql": "SELECT x", "attempts": MAX_ATTEMPTS}
    assert after_validate(s) == "__end__"
    assert after_run(s) == "__end__"


def test_empty_sql_is_not_retried():
    s = {"error": "empty sql", "failed_sql": "", "attempts": 1}
    assert after_validate(s) == "__end__"


# ---- the retry prompt contains the previous SQL + error ----
class FakeLLM:
    def __init__(self):
        self.messages = None

    def invoke(self, messages, config=None):
        self.messages = messages
        return SQLOutput(sql="SELECT 1")


def test_retry_prompt_includes_previous_sql_and_error(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(nodes, "_llm", lambda model: fake)
    monkeypatch.setattr(nodes, "get_examples", lambda q: "")

    out = generate_sql({
        "question": "How many orders?",
        "tables": ["orders"],
        "attempts": 1,
        "error": 'column "x" does not exist',
        "failed_sql": "SELECT x FROM orders",
    })

    human = fake.messages[1][1]
    assert "<previous_sql>SELECT x FROM orders</previous_sql>" in human
    assert 'column "x" does not exist' in human
    assert out["attempts"] == 2
