"""Execution accuracy: every eval question goes through the agent; its result is compared
with the gold SQL's result. We compare VALUES, not SQL text and not column names."""
import argparse
import datetime as dt
import json
import sys
import time
from decimal import Decimal
from pathlib import Path

from app.core.config import get_settings
from app.core.tracing import flush, graph_config, new_trace_id, score
from app.db.pool import run_query
from app.graph.graph import build_graph
from eval.ci import results_dir, write_summary

EVAL_FILE = Path(__file__).parent / "eval_set.json"
RESULTS_DIR = results_dir()
USER_ID = "eval"                     # app user that sees all states (db/10_eval_user.sql)


def _norm_value(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float, Decimal)):
        return round(float(v), 2)    # 4.0864 and ROUND(..., 2) = 4.09 both → 4.09
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat()
    return v


def normalize(rows, ordered: bool) -> list[tuple]:
    # sort values inside each row → column order doesn't matter (state, n) == (n, state)
    out = [tuple(sorted((_norm_value(v) for v in row), key=repr)) for row in rows]
    # row order matters only for "top N" / ordered questions
    return out if ordered else sorted(out, key=repr)


def results_match(gold_rows, agent_rows, ordered: bool) -> bool:
    if len(gold_rows) != len(agent_rows):
        return False
    if not gold_rows:
        return True
    # every gold column must be in the agent's result; extra agent columns are allowed
    agent_cols = [[_norm_value(v) for v in col] for col in zip(*agent_rows)]
    keep: list[int] = []
    for gold_col in zip(*gold_rows):
        g = [_norm_value(v) for v in gold_col]
        for k, a in enumerate(agent_cols):
            same = a == g if ordered else sorted(a, key=repr) == sorted(g, key=repr)
            if k not in keep and same:
                keep.append(k)
                break
        else:
            return False                     # a gold column is missing
    projected = [tuple(row[k] for k in keep) for row in agent_rows]
    return normalize(gold_rows, ordered) == normalize(projected, ordered)


def run_one(graph, q: dict, session: str | None = None) -> dict:
    """One question = one Langfuse trace with a pass/fail score; `session` groups the whole run."""
    _, gold_rows = run_query(q["gold_sql"], user_id=USER_ID)
    trace_id = new_trace_id()
    config = graph_config(trace_id, user_id=USER_ID, session_id=session,
                          tags=["eval", q["difficulty"]], name=f"eval-{q['id']}")
    start = time.perf_counter()
    try:
        out = graph.invoke({"question": q["question"], "user_id": USER_ID}, config=config)
    except Exception as e:           # e.g. OpenAI timeout: count as a fail, keep going
        out = {"error": f"{type(e).__name__}: {e}"}
    error = out.get("error")
    seconds = round(time.perf_counter() - start, 1)
    passed = not error and results_match(gold_rows, out.get("rows", []), q["ordered"])
    score("eval-passed", passed, trace_id=trace_id)
    return {
        "id": q["id"], "question": q["question"], "difficulty": q["difficulty"],
        "passed": passed, "route": out.get("route"), "attempts": out.get("attempts", 0),
        "sql": out.get("sql", ""), "error": error,
        "seconds": seconds, "trace_id": trace_id,
    }


def summarize(results: list[dict]) -> dict:
    def acc(rs):
        return round(100 * sum(r["passed"] for r in rs) / len(rs), 1) if rs else 0.0

    easy = [r for r in results if r["difficulty"] == "easy"]
    hard = [r for r in results if r["difficulty"] == "hard"]
    return {
        "total": len(results),
        "passed": sum(r["passed"] for r in results),
        "accuracy_pct": acc(results),
        "easy_accuracy_pct": acc(easy),
        "hard_accuracy_pct": acc(hard),
        "routed_hard": sum(r["route"] == "hard" for r in results),
        "router_agrees_with_label": sum(
            (r["route"] == "hard") == (r["difficulty"] == "hard") for r in results),
        "questions_with_retry": sum(r["attempts"] > 1 for r in results),
        "avg_seconds": round(sum(r["seconds"] for r in results) / len(results), 1),
    }


def passes_gate(summary: dict, min_accuracy: float) -> bool:
    return summary["accuracy_pct"] >= min_accuracy


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ids", type=int, nargs="*", help="run only these question ids")
    parser.add_argument("--min-accuracy", type=float, default=0.0,
                        help="CI gate: exit with an error if accuracy (%%) is lower than this")
    args = parser.parse_args()

    questions = json.loads(EVAL_FILE.read_text())
    if args.ids:
        questions = [q for q in questions if q["id"] in args.ids]

    session = f"eval-{dt.datetime.now():%Y%m%d-%H%M%S}"      # one run = one Langfuse session
    graph = build_graph()
    results = []
    for q in questions:
        r = run_one(graph, q, session)
        results.append(r)
        print(f"{r['id']:>2} {'PASS' if r['passed'] else 'FAIL'} {r['difficulty']:<4} "
              f"route={r['route']} attempts={r['attempts']} {r['seconds']}s")

    summary = summarize(results)
    s = get_settings()                      # which models produced these numbers
    summary |= {"model": s.openai_model, "model_hard": s.openai_model_hard}
    score("eval-accuracy-pct", summary["accuracy_pct"], session_id=session)
    flush()                                 # a script ends right away: send everything first
    print("\n" + json.dumps(summary, indent=2))
    for r in results:
        if not r["passed"]:
            print(f"\nFAIL {r['id']}: {r['question']}\n  sql:   {r['sql']}\n  error: {r['error']}")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = RESULTS_DIR / f"{dt.datetime.now():%Y%m%d-%H%M}.json"
    out_file.write_text(json.dumps({"summary": summary, "results": results}, indent=2, default=str))
    print(f"\nSaved: {out_file}\nLangfuse session: {session}")

    ok = passes_gate(summary, args.min_accuracy)
    write_summary("Eval (execution accuracy)", ok, summary,
                  [f"{r['id']}: {r['question']}" for r in results if not r["passed"]])
    if not ok:
        print(f"\nGATE FAILED: accuracy {summary['accuracy_pct']}% < {args.min_accuracy}%")
        sys.exit(1)


if __name__ == "__main__":
    main()
