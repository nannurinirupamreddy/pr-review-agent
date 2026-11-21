import json
from pathlib import Path

from pr_review_agent.evaluate import evaluate, load_dataset
from pr_review_agent.llm import FakeReviewer
from pr_review_agent.models import ReviewComment

DATASET = Path(__file__).resolve().parent.parent / "eval" / "dataset.jsonl"


def oracle(dataset):
    by_path = {}
    for case in dataset:
        by_path[case["path"]] = [
            ReviewComment(case["path"], e["line"], e["category"], "high", "x") for e in case["expected"]
        ]
    return FakeReviewer(by_path)


def test_dataset_is_well_formed():
    data = load_dataset(DATASET)
    assert len(data) >= 15
    assert len({c["id"] for c in data}) == len(data)
    assert any(not c["expected"] for c in data), "needs clean diffs to measure false alarms"


def test_perfect_reviewer_scores_one():
    data = load_dataset(DATASET)
    summary = evaluate(oracle(data), data)
    assert summary.precision == summary.recall == summary.f1 == 1.0
    assert summary.clean_cases_flagged == 0


def test_silent_reviewer_has_zero_recall():
    data = load_dataset(DATASET)
    summary = evaluate(FakeReviewer({}), data)
    assert summary.recall == 0.0 and summary.predicted == 0


def test_wrong_category_and_far_line_do_not_match():
    data = [{"id": "c", "path": "a.py", "patch": "@@ -1,1 +1,4 @@\n x\n+a\n+b\n+c",
             "expected": [{"line": 2, "category": "bug"}]}]
    reviewer = FakeReviewer({"a.py": [
        ReviewComment("a.py", 2, "security", "high", "wrong category"),
        ReviewComment("a.py", 4, "bug", "high", "too far away"),
    ]})
    summary = evaluate(reviewer, data)
    assert summary.true_positives == 0 and summary.predicted == 2
    md = summary.to_markdown()
    assert "Precision | 0.000" in md
    json.dumps(summary.to_dict())
