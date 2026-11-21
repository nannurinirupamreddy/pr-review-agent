import pytest
import requests

from pr_review_agent.github_client import GitHubClient, GitHubError
from pr_review_agent.models import ReviewComment


class FakeResponse:
    def __init__(self, status, payload=None):
        self.status_code = status
        self._payload = payload if payload is not None else {}
        self.text = str(self._payload)

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def client(responses):
    return GitHubClient(token="t", session=FakeSession(responses), sleep=lambda s: None)


def test_retries_rate_limit_then_succeeds():
    gh = client([FakeResponse(429), FakeResponse(502), FakeResponse(200, {"head": {"sha": "abc"}})])
    assert gh.get_pull_request("o/r", 1)["head"]["sha"] == "abc"
    assert len(gh.session.calls) == 3


def test_retries_connection_errors_then_gives_up():
    gh = client([requests.ConnectionError("down")] * 4)
    with pytest.raises(GitHubError):
        gh.get_pull_request("o/r", 1)
    assert len(gh.session.calls) == 4


def test_client_errors_are_not_retried():
    gh = client([FakeResponse(404, {"message": "Not Found"})])
    with pytest.raises(GitHubError):
        gh.get_pull_request("o/r", 1)
    assert len(gh.session.calls) == 1


def test_lists_files_across_pages():
    page1 = [{"filename": f"f{i}.py"} for i in range(100)]
    gh = client([FakeResponse(200, page1), FakeResponse(200, [{"filename": "last.py"}])])
    assert len(gh.list_pr_files("o/r", 1)) == 101


def test_post_review_only_comments_never_approves():
    gh = client([FakeResponse(200, {"id": 1})])
    gh.post_review("o/r", 7, "sha1", [ReviewComment("a.py", 3, "bug", "high", "fix")], "summary")
    method, url, kwargs = gh.session.calls[0]
    body = kwargs["json"]
    assert method == "POST" and url.endswith("/pulls/7/reviews")
    assert body["event"] == "COMMENT" and body["commit_id"] == "sha1"
    assert body["comments"][0] == {
        "path": "a.py", "line": 3, "side": "RIGHT", "body": "**HIGH · bug**: fix"
    }
