from pr_review_agent.cache import ReviewCache
from pr_review_agent.graph import run_review, should_skip
from pr_review_agent.llm import FakeReviewer
from pr_review_agent.models import ReviewComment


class FakeGitHub:
    def __init__(self, files):
        self.files = files
        self.posted = []

    def get_pull_request(self, repo, number):
        return {"head": {"sha": "deadbeef"}}

    def list_pr_files(self, repo, number):
        return self.files

    def post_review(self, repo, number, commit_id, comments, summary):
        self.posted.append((commit_id, comments, summary))
        return {"id": 1}


FILES = [
    {"filename": "app/a.py", "status": "modified", "patch": "@@ -1,2 +1,3 @@\n x = 1\n+y = x / 0\n z = 2"},
    {"filename": "package-lock.json", "status": "modified", "patch": "@@ -1 +1 @@\n-a\n+b"},
    {"filename": "logo.png", "status": "added"},
    {"filename": "old.py", "status": "removed", "patch": "@@ -1 +0,0 @@\n-x"},
]

REVIEWER = FakeReviewer({
    "app/a.py": [
        ReviewComment("app/a.py", 2, "bug", "high", "Division by zero."),
        ReviewComment("app/a.py", 40, "bug", "high", "Hallucinated line."),
    ]
})


def test_dry_run_reviews_validates_and_does_not_post():
    gh = FakeGitHub(FILES)
    state = run_review("o/r", 1, gh, REVIEWER, dry_run=True)
    assert list(state["diffs"]) == ["app/a.py"]
    assert set(state["skipped"]) == {"package-lock.json", "logo.png", "old.py"}
    assert [c.line for c in state["report"].kept] == [2]
    assert state["report"].dropped_not_in_diff == 1
    assert gh.posted == [] and state["posted"] is False


def test_post_mode_posts_only_validated_comments():
    gh = FakeGitHub(FILES)
    state = run_review("o/r", 1, gh, REVIEWER, dry_run=False)
    assert state["posted"] is True
    commit_id, comments, summary = gh.posted[0]
    assert commit_id == "deadbeef" and len(comments) == 1
    assert "human reviewer" in summary


def test_nothing_posted_when_no_comments_survive():
    gh = FakeGitHub(FILES)
    run_review("o/r", 1, gh, FakeReviewer({}), dry_run=False)
    assert gh.posted == []


def test_cache_skips_second_llm_call(tmp_path):
    reviewer = FakeReviewer({"app/a.py": []})
    cache = ReviewCache(tmp_path / "c.sqlite3")
    run_review("o/r", 1, FakeGitHub(FILES), reviewer, cache=cache)
    state = run_review("o/r", 1, FakeGitHub(FILES), reviewer, cache=cache)
    assert reviewer.calls == 1
    assert state["stats"]["cache_hits"] == 1 and state["stats"]["llm_calls"] == 0


def test_should_skip_large_and_generated_files():
    assert should_skip("a.py", "x" * 30_000)
    assert should_skip("dist/app.js", "@@")
    assert not should_skip("src/app.py", "@@ -1 +1 @@\n+x")
