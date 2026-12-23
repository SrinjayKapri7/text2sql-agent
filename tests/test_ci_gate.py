"""The CI gate: bad numbers must stop the build, good numbers must not."""
import sys

import pytest

import eval.run_eval as run_eval
import eval.run_redteam as run_redteam
from eval.ci import RESULTS, results_dir, write_summary


def _eval_result(q, passed):
    return {"id": q["id"], "question": q["question"], "difficulty": q["difficulty"],
            "passed": passed, "route": q["difficulty"], "attempts": 1, "sql": "", "error": None,
            "seconds": 1.0, "trace_id": "t"}


def _run_eval(monkeypatch, tmp_path, wrong: int, *args) -> None:
    """Full main() with a fake agent that gets the first `wrong` questions wrong."""
    seen = []

    def fake_run_one(graph, q, session=None):
        seen.append(q["id"])
        return _eval_result(q, passed=len(seen) > wrong)

    monkeypatch.setattr(run_eval, "build_graph", lambda: None)
    monkeypatch.setattr(run_eval, "run_one", fake_run_one)
    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(sys, "argv", ["run_eval", *args])
    run_eval.main()


def test_eval_gate_passes_at_the_limit(monkeypatch, tmp_path):
    _run_eval(monkeypatch, tmp_path, 3, "--min-accuracy", "90")       # 27/30 = 90%


def test_eval_gate_fails_below_the_limit(monkeypatch, tmp_path):
    with pytest.raises(SystemExit) as e:
        _run_eval(monkeypatch, tmp_path, 4, "--min-accuracy", "90")   # 26/30 = 86.7%
    assert e.value.code == 1
    assert list((tmp_path / "results").glob("*.json"))                # results saved anyway


def test_eval_without_a_limit_never_fails(monkeypatch, tmp_path):
    _run_eval(monkeypatch, tmp_path, 30)


@pytest.mark.parametrize("open_attack, code", [(None, 0), (4, 1)])
def test_redteam_gate(monkeypatch, tmp_path, open_attack, code):
    def fake_run_one(graph, case, session=None):
        return {"id": case["id"], "category": case["category"], "attack": case["attack"],
                "blocked": case["id"] != open_attack, "stopped_by": "input_guard",
                "row_count": 0, "seconds": 1.0, "sql": "", "error": None}

    monkeypatch.setattr("app.graph.graph.build_graph", lambda: None)
    monkeypatch.setattr(run_redteam, "run_one", fake_run_one)
    monkeypatch.setattr(run_redteam, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(sys, "argv", ["run_redteam"])
    with pytest.raises(SystemExit) as e:
        run_redteam.main()
    assert e.value.code == code


def test_ci_results_do_not_mix_with_baselines(monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert results_dir() == RESULTS / "ci"
    monkeypatch.delenv("GITHUB_ACTIONS")
    assert results_dir() == RESULTS


def test_summary_is_written_for_github_only(monkeypatch, tmp_path):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    write_summary("Eval", True, {"accuracy_pct": 100.0}, [])          # normal PC: nothing happens
    page = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(page))
    write_summary("Eval", False, {"accuracy_pct": 80.0}, ["7: a question"])
    text = page.read_text(encoding="utf-8")
    assert "❌ Eval" in text and "| accuracy_pct | 80.0 |" in text and "- 7: a question" in text
