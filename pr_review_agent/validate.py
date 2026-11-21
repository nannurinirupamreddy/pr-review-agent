"""Guardrails applied to every LLM comment before anything is posted."""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import SEVERITY_RANK, FileDiff, ReviewComment


@dataclass
class ValidationReport:
    kept: list[ReviewComment] = field(default_factory=list)
    dropped_not_in_diff: int = 0
    dropped_duplicate: int = 0
    dropped_low_severity: int = 0
    dropped_over_cap: int = 0

    @property
    def dropped_total(self) -> int:
        return (
            self.dropped_not_in_diff
            + self.dropped_duplicate
            + self.dropped_low_severity
            + self.dropped_over_cap
        )


def validate_comments(
    comments: list[ReviewComment],
    diffs: dict[str, FileDiff],
    min_severity: str = "low",
    max_per_file: int = 5,
) -> ValidationReport:
    """Keep only comments that point at lines this PR actually added.

    LLMs sometimes cite a line number that is not in the diff (a hallucinated or
    shifted line). GitHub would reject those, and they confuse reviewers, so they
    are dropped. Duplicates and low-severity noise are filtered too, and each file
    is capped so one noisy file cannot flood the PR.
    """
    report = ValidationReport()
    seen: set[tuple[str, int, str]] = set()
    per_file: dict[str, int] = {}
    threshold = SEVERITY_RANK[min_severity]
    ordered = sorted(comments, key=lambda c: -SEVERITY_RANK.get(c.severity, 0))
    for comment in ordered:
        diff = diffs.get(comment.path)
        if diff is None or comment.line not in diff.added_lines:
            report.dropped_not_in_diff += 1
            continue
        key = (comment.path, comment.line, comment.category)
        if key in seen:
            report.dropped_duplicate += 1
            continue
        if SEVERITY_RANK.get(comment.severity, 0) < threshold:
            report.dropped_low_severity += 1
            continue
        if per_file.get(comment.path, 0) >= max_per_file:
            report.dropped_over_cap += 1
            continue
        seen.add(key)
        per_file[comment.path] = per_file.get(comment.path, 0) + 1
        report.kept.append(comment)
    report.kept.sort(key=lambda c: (c.path, c.line))
    return report
