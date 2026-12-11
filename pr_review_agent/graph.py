"""The review agent as a LangGraph workflow:

    fetch_pr -> parse_diffs -> review_files -> validate -> [post_review] -> [notify] -> END

post_review runs only when not a dry run and some comment survived the guardrails.
notify (Microsoft Teams) runs on every non-dry run when a notifier is configured.
"""

from __future__ import annotations

import time
from fnmatch import fnmatch
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from .cache import ReviewCache, RunLog
from .diff_parser import parse_patch
from .github_client import GitHubClient
from .llm import Reviewer
from .teams import TeamsNotifier
from .models import FileDiff, ReviewComment
from .validate import ValidationReport, validate_comments

SKIP_PATTERNS = (
    "*.lock", "package-lock.json", "*.min.js", "*.svg", "*.png", "*.jpg",
    "*.ipynb", "dist/*", "build/*", "vendor/*",
)
MAX_PATCH_CHARS = 20_000  # very large patches are skipped rather than truncated mid-hunk


class ReviewState(TypedDict, total=False):
    repo: str
    number: int
    dry_run: bool
    head_sha: str
    web_url: str
    title: str
    files: list[dict]
    diffs: dict[str, FileDiff]
    skipped: list[str]
    raw_comments: list[ReviewComment]
    report: ValidationReport
    posted: bool
    notified: bool
    stats: dict[str, Any]


def should_skip(filename: str, patch: str | None) -> bool:
    if not patch:
        return True  # binary files and renames without changes have no patch
    if len(patch) > MAX_PATCH_CHARS:
        return True
    return any(fnmatch(filename, pattern) for pattern in SKIP_PATTERNS)


def build_graph(
    github: GitHubClient,
    reviewer: Reviewer,
    cache: ReviewCache | None = None,
    min_severity: str = "low",
    max_per_file: int = 5,
    notifier: TeamsNotifier | None = None,
):
    def fetch_pr(state: ReviewState) -> ReviewState:
        pr = github.get_pull_request(state["repo"], state["number"])
        files = github.list_pr_files(state["repo"], state["number"])
        return {
            "head_sha": pr["head"]["sha"],
            "web_url": pr.get("html_url", ""),
            "title": pr.get("title", ""),
            "files": files,
        }

    def parse_diffs(state: ReviewState) -> ReviewState:
        diffs: dict[str, FileDiff] = {}
        skipped: list[str] = []
        for f in state["files"]:
            name, patch = f["filename"], f.get("patch")
            if f.get("status") == "removed" or should_skip(name, patch):
                skipped.append(name)
                continue
            diffs[name] = parse_patch(name, patch)
        return {"diffs": diffs, "skipped": skipped}

    def review_files(state: ReviewState) -> ReviewState:
        started = time.perf_counter()
        comments: list[ReviewComment] = []
        llm_calls = 0
        for diff in state["diffs"].values():
            cached = cache.get(diff, reviewer.model_name) if cache else None
            if cached is not None:
                comments.extend(cached)
                continue
            result = reviewer.review_file(diff)
            llm_calls += 1
            if cache:
                cache.put(diff, reviewer.model_name, result)
            comments.extend(result)
        stats = {
            "files_reviewed": len(state["diffs"]),
            "files_skipped": len(state["skipped"]),
            "llm_calls": llm_calls,
            "cache_hits": len(state["diffs"]) - llm_calls,
            "review_seconds": round(time.perf_counter() - started, 2),
        }
        return {"raw_comments": comments, "stats": stats}

    def validate(state: ReviewState) -> ReviewState:
        report = validate_comments(
            state["raw_comments"], state["diffs"], min_severity=min_severity, max_per_file=max_per_file
        )
        return {"report": report}

    def post_review(state: ReviewState) -> ReviewState:
        report = state["report"]
        summary = (
            f"Automated review: {len(report.kept)} comment(s) on {len(state['diffs'])} file(s). "
            f"{report.dropped_total} draft comment(s) were filtered out by guardrails. "
            "These are suggestions; a human reviewer makes the final call."
        )
        github.post_review(state["repo"], state["number"], state["head_sha"], report.kept, summary)
        return {"posted": True}

    def notify(state: ReviewState) -> ReviewState:
        """Tell the team's channel what the agent found, even when it found nothing."""
        report = state["report"]
        name = state.get("title") or f"{state['repo']} #{state['number']}"
        facts = {
            "Repository": state["repo"],
            "Files reviewed": len(state["diffs"]),
            "Comments posted": len(report.kept) if state.get("posted") else 0,
            "Dropped by guardrails": report.dropped_total,
        }
        top = [f"{c.path}:{c.line} ({c.severity}) {c.message}" for c in report.kept[:3]]
        notifier.send(f"AI review: {name}", state.get("web_url", ""), facts, top)
        return {"notified": True}

    def route_after_validate(state: ReviewState) -> str:
        if state.get("dry_run", True):
            return "done"
        if state["report"].kept:
            return "post"
        return "notify" if notifier else "done"

    def route_after_post(state: ReviewState) -> str:
        return "notify" if notifier else "done"

    graph = StateGraph(ReviewState)
    graph.add_node("fetch_pr", fetch_pr)
    graph.add_node("parse_diffs", parse_diffs)
    graph.add_node("review_files", review_files)
    graph.add_node("validate", validate)
    graph.add_node("post_review", post_review)
    graph.add_node("notify", notify)
    graph.set_entry_point("fetch_pr")
    graph.add_edge("fetch_pr", "parse_diffs")
    graph.add_edge("parse_diffs", "review_files")
    graph.add_edge("review_files", "validate")
    graph.add_conditional_edges(
        "validate", route_after_validate, {"post": "post_review", "notify": "notify", "done": END}
    )
    graph.add_conditional_edges("post_review", route_after_post, {"notify": "notify", "done": END})
    graph.add_edge("notify", END)
    return graph.compile()


def run_review(
    repo: str,
    number: int,
    github: GitHubClient,
    reviewer: Reviewer,
    cache: ReviewCache | None = None,
    dry_run: bool = True,
    run_log: RunLog | None = None,
    host: str = "github",
    **kwargs,
) -> ReviewState:
    app = build_graph(github, reviewer, cache, **kwargs)
    state = app.invoke(
        {"repo": repo, "number": number, "dry_run": dry_run, "posted": False, "notified": False}
    )
    if run_log is not None and not dry_run:
        report = state["report"]
        run_log.record(host, repo, number, state["stats"], len(report.kept), report.dropped_total,
                       state.get("posted", False))
    return state
