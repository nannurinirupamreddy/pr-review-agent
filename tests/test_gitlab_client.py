import pytest

from fakes import FakeResponse, FakeSession
from pr_review_agent.gitlab_client import BOT_MARKER, GitLabClient, GitLabError
from pr_review_agent.models import ReviewComment

MR = {
    "web_url": "https://gitlab.com/acme/tools/-/merge_requests/7",
    "title": "Add retry",
    "diff_refs": {"base_sha": "base1", "start_sha": "start1", "head_sha": "head1"},
}


def client(responses):
    return GitLabClient(token="glpat", base_url="https://gitlab.example.com/",
                        session=FakeSession(responses), sleep=lambda s: None)


def test_reads_merge_request_with_token_and_encoded_project_path():
    gl = client([FakeResponse(200, MR)])
    pr = gl.get_pull_request("acme/tools", 7)
    method, url, kwargs = gl.session.calls[0]
    assert url == "https://gitlab.example.com/api/v4/projects/acme%2Ftools/merge_requests/7"
    assert kwargs["headers"] == {"PRIVATE-TOKEN": "glpat"}
    assert pr == {"head": {"sha": "head1"}, "html_url": MR["web_url"], "title": "Add retry"}


def test_merge_request_without_diff_yet_is_a_clear_error():
    gl = client([FakeResponse(200, {"diff_refs": None})])
    with pytest.raises(GitLabError, match="no diff yet"):
        gl.get_pull_request("acme/tools", 7)


def test_diffs_are_mapped_to_github_shape_across_pages():
    page1 = [{"new_path": f"f{i}.py", "old_path": f"f{i}.py", "diff": "@@ -1 +1 @@\n+x"} for i in range(100)]
    page2 = [
        {"new_path": "gone.py", "old_path": "gone.py", "deleted_file": True, "diff": "@@ -1 +0,0 @@\n-x"},
        {"new_path": "new.py", "old_path": "new.py", "new_file": True, "diff": "@@ -0,0 +1 @@\n+x"},
        {"new_path": "img.png", "old_path": "img.png", "diff": ""},
    ]
    gl = client([FakeResponse(200, page1), FakeResponse(200, page2)])
    files = gl.list_pr_files("acme/tools", 7)
    assert len(files) == 103
    assert files[100] == {"filename": "gone.py", "status": "removed", "patch": "@@ -1 +0,0 @@\n-x"}
    assert files[101]["status"] == "added" and files[0]["status"] == "modified"
    assert files[102]["patch"] is None  # binary files have no diff, so the graph skips them


def test_post_review_opens_positioned_discussions_then_a_summary_note():
    renamed = [{"new_path": "src/new_name.py", "old_path": "src/old_name.py", "diff": "@@ -1 +1,2 @@\n x\n+y"}]
    gl = client([FakeResponse(200, MR), FakeResponse(200, renamed),
                 FakeResponse(201, {}), FakeResponse(201, {})])
    gl.get_pull_request("acme/tools", 7)
    gl.list_pr_files("acme/tools", 7)
    result = gl.post_review("acme/tools", 7, "head1",
                            [ReviewComment("src/new_name.py", 2, "bug", "high", "Off by one.")], "2 files")
    (_, disc_url, disc), (_, note_url, note) = gl.session.calls[2:]
    assert disc_url.endswith("/merge_requests/7/discussions")
    assert disc["json"]["position"] == {
        "position_type": "text", "base_sha": "base1", "start_sha": "start1", "head_sha": "head1",
        "old_path": "src/old_name.py", "new_path": "src/new_name.py", "new_line": 2,
    }
    assert disc["json"]["body"].startswith("**HIGH · bug**: Off by one.")
    assert note_url.endswith("/merge_requests/7/notes") and BOT_MARKER in note["json"]["body"]
    assert result == {"inline_comments": 1}
    assert not any("approve" in url for _, url, _ in gl.session.calls)


def test_post_review_requires_the_merge_request_first():
    with pytest.raises(GitLabError):
        client([]).post_review("acme/tools", 7, "head1", [], "summary")


def test_retries_server_errors_like_the_github_client():
    gl = client([FakeResponse(503), FakeResponse(429), FakeResponse(200, MR)])
    assert gl.get_pull_request("acme/tools", 7)["head"]["sha"] == "head1"
    assert len(gl.session.calls) == 3


def test_counts_only_the_agents_resolvable_comments():
    def thread(body, resolvable=True, resolved=False):
        return {"notes": [{"body": body, "resolvable": resolvable, "resolved": resolved}]}

    discussions = [
        thread(f"fix this\n\n{BOT_MARKER}", resolved=True),
        thread(f"and this\n\n{BOT_MARKER}", resolved=False),
        thread(f"summary\n\n{BOT_MARKER}", resolvable=False),
        thread("a human comment", resolved=True),
    ]
    gl = client([FakeResponse(200, discussions)])
    assert gl.agent_comment_stats("acme/tools", 7) == {"agent_comments": 2, "resolved": 1}
