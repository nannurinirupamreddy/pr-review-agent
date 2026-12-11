"""GitLab REST client with the same interface as GitHubClient, so the graph can review
merge requests without knowing which host it is talking to.

GitLab differences handled here:
- Auth is a PRIVATE-TOKEN header, and the project is addressed by its URL-encoded path.
- An inline comment is a "discussion" with a position that needs the merge request's
  base, start and head commit SHAs, plus the file's old and new path.
- There is no single "review" object, so the summary is posted as a separate note.
"""

from __future__ import annotations

import os
import time
from typing import Callable
from urllib.parse import quote

import requests

from .github_client import format_comment
from .http import ApiError, RestClient
from .models import ReviewComment

BOT_MARKER = "<!-- pr-review-agent -->"  # lets the agent find its own comments later


class GitLabError(ApiError):
    pass


class GitLabClient(RestClient):
    service = "GitLab"
    error = GitLabError

    def __init__(
        self,
        token: str | None = None,
        base_url: str | None = None,
        session: requests.Session | None = None,
        max_retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ):
        super().__init__(session=session, max_retries=max_retries, sleep=sleep)
        self.token = token or os.environ.get("GITLAB_TOKEN")
        base = base_url or os.environ.get("GITLAB_URL") or "https://gitlab.com"
        self.api = base.rstrip("/") + "/api/v4"
        self._diff_refs: dict[tuple[str, int], dict] = {}
        self._old_paths: dict[tuple[str, int], dict[str, str]] = {}

    def _headers(self) -> dict[str, str]:
        return {"PRIVATE-TOKEN": self.token} if self.token else {}

    def _mr_url(self, project: str, iid: int) -> str:
        return f"{self.api}/projects/{quote(project, safe='')}/merge_requests/{iid}"

    def get_pull_request(self, project: str, iid: int) -> dict:
        """Return the merge request in the shape the graph expects (head SHA and a web link)."""
        mr = self._request("GET", self._mr_url(project, iid)).json()
        refs = mr.get("diff_refs") or {}
        if not refs.get("head_sha"):
            raise GitLabError(f"merge request !{iid} has no diff yet; try again in a moment")
        self._diff_refs[(project, iid)] = refs
        return {"head": {"sha": refs["head_sha"]}, "html_url": mr.get("web_url", ""), "title": mr.get("title", "")}

    def list_pr_files(self, project: str, iid: int) -> list[dict]:
        """Return changed files in GitHub's shape: filename, status and patch."""
        files: list[dict] = []
        old_paths: dict[str, str] = {}
        page = 1
        while True:
            batch = self._request(
                "GET", f"{self._mr_url(project, iid)}/diffs", params={"per_page": 100, "page": page}
            ).json()
            for d in batch:
                status = "removed" if d.get("deleted_file") else "added" if d.get("new_file") else "modified"
                files.append({"filename": d["new_path"], "status": status, "patch": d.get("diff") or None})
                old_paths[d["new_path"]] = d.get("old_path") or d["new_path"]
            if len(batch) < 100:
                break
            page += 1
        self._old_paths[(project, iid)] = old_paths
        return files

    def post_review(
        self, project: str, iid: int, commit_id: str, comments: list[ReviewComment], summary: str
    ) -> dict:
        """Open one discussion per inline comment, then add the summary as a note.

        Only comments, never approvals: a human reviewer stays in charge of merging.
        """
        refs = self._diff_refs.get((project, iid))
        if refs is None:
            raise GitLabError("call get_pull_request before post_review")
        old_paths = self._old_paths.get((project, iid), {})
        url = self._mr_url(project, iid)
        posted = 0
        for c in comments:
            position = {
                "position_type": "text",
                "base_sha": refs["base_sha"],
                "start_sha": refs["start_sha"],
                "head_sha": commit_id,
                "old_path": old_paths.get(c.path, c.path),
                "new_path": c.path,
                "new_line": c.line,
            }
            self._request(
                "POST", f"{url}/discussions",
                json={"body": f"{format_comment(c)}\n\n{BOT_MARKER}", "position": position},
            )
            posted += 1
        self._request("POST", f"{url}/notes", json={"body": f"{summary}\n\n{BOT_MARKER}"})
        return {"inline_comments": posted}

    def agent_comment_stats(self, project: str, iid: int) -> dict[str, int]:
        """Count the agent's inline comments on a merge request and how many were resolved.

        A resolved thread is the closest signal GitLab gives that an engineer acted on it.
        """
        total = resolved = 0
        page = 1
        while True:
            batch = self._request(
                "GET", f"{self._mr_url(project, iid)}/discussions", params={"per_page": 100, "page": page}
            ).json()
            for discussion in batch:
                notes = discussion.get("notes") or []
                if not notes or BOT_MARKER not in notes[0].get("body", ""):
                    continue
                if not notes[0].get("resolvable"):
                    continue  # the summary note is not a review comment
                total += 1
                if notes[0].get("resolved"):
                    resolved += 1
            if len(batch) < 100:
                return {"agent_comments": total, "resolved": resolved}
            page += 1
