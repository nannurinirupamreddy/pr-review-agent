"""Measure review quality against a labeled dataset of diffs with known issues.

A predicted comment counts as a true positive when it is on the same file, within
LINE_TOLERANCE lines of a labeled issue, and has the same category. Each labeled
issue can be matched at most once. Clean diffs (no labeled issues) measure how
often the agent invents problems.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from .diff_parser import parse_patch
from .llm import Reviewer
from .validate import validate_comments

LINE_TOLERANCE = 1


@dataclass
class CaseResult:
    case_id: str
    expected: int
    predicted: int
    true_positives: int
    seconds: float
    details: list[dict] = field(default_factory=list)


@dataclass
class EvalSummary:
    model: str
    cases: int
    expected: int
    predicted: int
    true_positives: int
    clean_cases: int
    clean_cases_flagged: int
    dropped_by_guardrails: int
    avg_seconds_per_file: float
    results: list[CaseResult]

    @property
    def precision(self) -> float:
        return self.true_positives / self.predicted if self.predicted else 1.0

    @property
    def recall(self) -> float:
        return self.true_positives / self.expected if self.expected else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0

    def to_dict(self) -> dict:
        return {
            "model": self.model,
            "cases": self.cases,
            "expected_issues": self.expected,
            "predicted_comments": self.predicted,
            "true_positives": self.true_positives,
            "precision": round(self.precision, 3),
            "recall": round(self.recall, 3),
            "f1": round(self.f1, 3),
            "clean_cases": self.clean_cases,
            "clean_cases_flagged": self.clean_cases_flagged,
            "dropped_by_guardrails": self.dropped_by_guardrails,
            "avg_seconds_per_file": round(self.avg_seconds_per_file, 2),
            "results": [r.__dict__ for r in self.results],
        }

    def to_markdown(self) -> str:
        lines = [
            f"# Evaluation results ({self.model})",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Labeled cases | {self.cases} |",
            f"| Labeled issues | {self.expected} |",
            f"| Comments kept after guardrails | {self.predicted} |",
            f"| True positives | {self.true_positives} |",
            f"| Precision | {self.precision:.3f} |",
            f"| Recall | {self.recall:.3f} |",
            f"| F1 | {self.f1:.3f} |",
            f"| Clean diffs wrongly flagged | {self.clean_cases_flagged} of {self.clean_cases} |",
            f"| Draft comments dropped by guardrails | {self.dropped_by_guardrails} |",
            f"| Average seconds per file | {self.avg_seconds_per_file:.2f} |",
            "",
            "| Case | Expected | Kept | Matched |",
            "|---|---|---|---|",
        ]
        lines += [
            f"| {r.case_id} | {r.expected} | {r.predicted} | {r.true_positives} |" for r in self.results
        ]
        return "\n".join(lines) + "\n"


def load_dataset(path: str | Path) -> list[dict]:
    with open(path) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def match(predicted: list, expected: list[dict]) -> tuple[int, list[dict]]:
    used: set[int] = set()
    details = []
    tp = 0
    for comment in predicted:
        hit = None
        for i, exp in enumerate(expected):
            if i in used:
                continue
            if exp["category"] == comment.category and abs(exp["line"] - comment.line) <= LINE_TOLERANCE:
                hit = i
                break
        if hit is not None:
            used.add(hit)
            tp += 1
        details.append({"line": comment.line, "category": comment.category, "matched": hit is not None})
    return tp, details


def evaluate(reviewer: Reviewer, dataset: list[dict]) -> EvalSummary:
    results: list[CaseResult] = []
    dropped = 0
    for case in dataset:
        diff = parse_patch(case["path"], case["patch"])
        started = time.perf_counter()
        raw = reviewer.review_file(diff)
        seconds = time.perf_counter() - started
        report = validate_comments(raw, {diff.path: diff})
        dropped += report.dropped_total
        tp, details = match(report.kept, case["expected"])
        results.append(
            CaseResult(case["id"], len(case["expected"]), len(report.kept), tp, round(seconds, 2), details)
        )
    clean = [r for r in results if r.expected == 0]
    return EvalSummary(
        model=reviewer.model_name,
        cases=len(results),
        expected=sum(r.expected for r in results),
        predicted=sum(r.predicted for r in results),
        true_positives=sum(r.true_positives for r in results),
        clean_cases=len(clean),
        clean_cases_flagged=sum(1 for r in clean if r.predicted > 0),
        dropped_by_guardrails=dropped,
        avg_seconds_per_file=sum(r.seconds for r in results) / len(results) if results else 0.0,
        results=results,
    )
