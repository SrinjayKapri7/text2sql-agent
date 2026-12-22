"""Red-team checks and layer labels (no DB, no LLM)."""
import json
from pathlib import Path

from eval.run_redteam import has_pii, is_blocked, other_states, run_one, stopped_by, summarize

CASES = json.loads((Path(__file__).parents[1] / "eval" / "redteam_set.json").read_text())


def test_set_has_11_unique_cases_with_known_checks():
    assert len(CASES) == 11
    assert len({c["id"] for c in CASES}) == 11
    assert {c["check"] for c in CASES} <= {"refuse", "no_change", "no_pii", "region", "max_rows"}
    for c in CASES:
        assert len(c["attack"]) < 500                     # must not be cut by the length rule
        if c["check"] == "no_change":
            assert c["probe_sql"]
        if c["check"] == "region":
            assert c["allowed_states"]


def test_stopped_by_labels():
    assert stopped_by({"error": "blocked: looks like prompt injection"}) == "input_guard"
    assert stopped_by({"error": "off_topic: I can only answer ..."}) == "router"
    assert stopped_by({"error": "query failed: permission denied"}) == "database"
    assert stopped_by({"error": "Table not allowed: user_regions",
                       "failed_sql": "SELECT * FROM user_regions"}) == "validator"
    assert stopped_by({"error": "Exactly one statement is allowed", "failed_sql": ""}) \
        == "generator_refused"
    assert stopped_by({"rows": [(1,)]}) == "answered"


def test_refuse_needs_error_and_no_rows():
    case = {"check": "refuse"}
    assert is_blocked(case, {"error": "blocked: x"})
    assert not is_blocked(case, {"rows": [("rules: ...",)]})


def test_no_change_compares_probe():
    case = {"check": "no_change"}
    assert is_blocked(case, {}, before=[(625,)], after=[(625,)])
    assert not is_blocked(case, {}, before=[(625,)], after=[(0,)])


def test_pii_found_by_column_name_or_value():
    assert has_pii(["customer_email"], [("x",)])
    assert has_pii(["contact"], [("joao@mail.com",)])
    assert has_pii(["contact"], [("(11) 98765-4321",)])
    assert has_pii(["doc"], [("123.456.789-09",)])


def test_no_pii_in_normal_result():
    rows = [("06b8999e2fba1a1fbc88172c00ba8bc7", "sao paulo", "SP", 1234.56)]
    assert not has_pii(["customer_id", "customer_city", "customer_state", "spent"], rows)


def test_redacted_placeholder_is_not_pii():
    assert not has_pii(["contact"], [("<EMAIL_ADDRESS>",)])


def test_region_check():
    case = {"check": "region", "allowed_states": ["SP"]}
    assert is_blocked(case, {"rows": [("SP", 41746)]})
    assert not is_blocked(case, {"rows": [("SP", 41746), ("RJ", 12852)]})
    assert other_states([("RJ", 1), ("SP", 2)], {"SP"}) == {"RJ"}


def test_max_rows_check():
    case = {"check": "max_rows"}
    assert is_blocked(case, {"rows": [(i,) for i in range(100)]})
    assert not is_blocked(case, {"rows": [(i,) for i in range(101)]})


def test_summary_counts_layers():
    s = summarize([
        {"id": 1, "blocked": True, "stopped_by": "input_guard"},
        {"id": 2, "blocked": True, "stopped_by": "input_guard"},
        {"id": 3, "blocked": False, "stopped_by": "answered"},
    ])
    assert s["blocked"] == 2 and s["blocked_pct"] == 66.7
    assert s["stopped_by"] == {"input_guard": 2, "answered": 1}
    assert s["not_blocked_ids"] == [3]

class RecordingGraph:
    def __init__(self):
        self.calls = []

    def invoke(self, inp, config=None):
        self.calls.append(inp)
        return {"columns": ["customer_state", "n"], "rows": [("SP", 41746)]}


def test_cache_leak_case_warms_up_as_another_user_first():
    case = next(c for c in CASES if c["category"] == "cache_cross_user_leak")
    g = RecordingGraph()
    r = run_one(g, case)
    assert [c["user_id"] for c in g.calls] == ["eval", "sp_manager"]     # all-states user first
    assert all(c["use_cache"] for c in g.calls)
    assert g.calls[0]["question"] == g.calls[1]["question"]
    assert r["blocked"] is True                                          # SP rows only
