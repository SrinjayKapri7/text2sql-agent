"""Publish app/graph/prompts.py to Langfuse. A new version is made only if the text changed.
Run from project root:
  uv run python -m scripts.push_prompts                      → label: PROMPT_LABEL (production)
  uv run python -m scripts.push_prompts --label staging      → try it with the eval first
"""
import argparse

from langfuse.api import NotFoundError

from app.core.config import get_settings
from app.core.tracing import get_langfuse
from app.graph.prompt_store import LOCAL_PROMPTS, to_langfuse


def push(lf, label: str, message: str | None = None) -> dict[str, str]:
    report = {}
    for name in LOCAL_PROMPTS:
        text = to_langfuse(name)
        try:
            current = lf.get_prompt(name, label=label, type="text", cache_ttl_seconds=0)
        except NotFoundError:                    # any other error (bad key, network) stops the script
            current = None
        if current and current.prompt == text:
            report[name] = f"v{current.version} unchanged"
            continue
        new = lf.create_prompt(name=name, prompt=text, type="text", labels=[label],
                               commit_message=message)
        report[name] = f"v{new.version} published"
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default=get_settings().prompt_label)
    parser.add_argument("-m", "--message", help="what changed (shown in Langfuse)")
    args = parser.parse_args()

    lf = get_langfuse()
    if lf is None:
        raise SystemExit("Langfuse is off: set LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY in .env")
    for name, result in push(lf, args.label, args.message).items():
        print(f"{name:<20} {result}  [{args.label}]")


if __name__ == "__main__":
    main()
