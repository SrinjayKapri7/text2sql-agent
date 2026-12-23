"""Small helpers for running the eval and red-team in GitHub Actions."""
import os
from pathlib import Path

RESULTS = Path(__file__).parent / "results"


def results_dir() -> Path:
    """CI results go to their own folder, so they never mix with the committed baselines."""
    return RESULTS / "ci" if os.getenv("GITHUB_ACTIONS") == "true" else RESULTS


def write_summary(title: str, ok: bool, summary: dict, failed: list[str]) -> None:
    """Show the numbers on the GitHub run page. Does nothing on a normal PC."""
    path = os.getenv("GITHUB_STEP_SUMMARY")
    if not path:
        return
    lines = [f"### {'✅' if ok else '❌'} {title}", "", "| metric | value |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in summary.items()]
    if failed:
        lines += ["", "**Failed:**", *[f"- {f}" for f in failed]]
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n\n")
