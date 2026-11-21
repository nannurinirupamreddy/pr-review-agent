"""Command line entry point.

  pr-review review owner/repo 42            # dry run: print comments, post nothing
  pr-review review owner/repo 42 --post     # post the review to GitHub
  pr-review eval                            # score the agent on eval/dataset.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .cache import ReviewCache
from .evaluate import evaluate, load_dataset
from .github_client import GitHubClient
from .graph import run_review
from .llm import GeminiReviewer

ROOT = Path(__file__).resolve().parent.parent


def cmd_review(args: argparse.Namespace) -> int:
    reviewer = GeminiReviewer(model_name=args.model)
    cache = None if args.no_cache else ReviewCache(args.cache)
    state = run_review(
        args.repo,
        args.number,
        GitHubClient(),
        reviewer,
        cache=cache,
        dry_run=not args.post,
        min_severity=args.min_severity,
    )
    report = state["report"]
    for c in report.kept:
        print(f"{c.path}:{c.line} [{c.severity}/{c.category}] {c.message}")
    print(json.dumps({**state["stats"], "kept": len(report.kept), "dropped": report.dropped_total,
                      "posted": state.get("posted", False)}, indent=2))
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    reviewer = GeminiReviewer(model_name=args.model)
    summary = evaluate(reviewer, load_dataset(args.dataset))
    out = Path(args.out)
    out.with_suffix(".json").write_text(json.dumps(summary.to_dict(), indent=2))
    out.with_suffix(".md").write_text(summary.to_markdown())
    print(summary.to_markdown())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pr-review", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="gemini-2.5-flash")
    sub = parser.add_subparsers(dest="command", required=True)

    review = sub.add_parser("review", help="review a pull request")
    review.add_argument("repo", help="owner/name")
    review.add_argument("number", type=int)
    review.add_argument("--post", action="store_true", help="post the review (default is a dry run)")
    review.add_argument("--min-severity", default="low", choices=["low", "medium", "high"])
    review.add_argument("--cache", default=".pr_review_cache.sqlite3")
    review.add_argument("--no-cache", action="store_true")
    review.set_defaults(func=cmd_review)

    ev = sub.add_parser("eval", help="score the agent on the labeled dataset")
    ev.add_argument("--dataset", default=str(ROOT / "eval" / "dataset.jsonl"))
    ev.add_argument("--out", default=str(ROOT / "eval" / "results"))
    ev.set_defaults(func=cmd_eval)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except RuntimeError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
