"""Minimal GitHub REST client: read a PR's changed files and post one review."""

from __future__ import annotations

import os
import time
from typing import Callable

import requests

from .http import ApiError, RestClient
from .models import ReviewComment

API = "https://api.github.com"


class GitHubError(ApiError):
    pass


def format_comment(c: ReviewComment) -> str:
    return f"**{c.severity.upper()} · {c.category.replace('_', ' ')}**: {c.message}"


class GitHubClient(RestClient):
    service = "GitHub"
    error = GitHubError

    def __init__(
        self,
        token: str | None = None,
        session: requests.Session | None = None,
        max_retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ):
        super().__init__(session=session, max_retries=max_retries, sleep=sleep)
        self.token = token or os.environ.get("GITHUB_TOKEN")

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def get_pull_request(self, repo: str, number: int) -> dict:
        return self._request("GET", f"{API}/repos/{repo}/pulls/{number}").json()

    def list_pr_files(self, repo: str, number: int) -> list[dict]:
        """Return every changed file (GitHub pages these 100 at a time)."""
        files: list[dict] = []
        page = 1
        while True:
            batch = self._request(
                "GET",
                f"{API}/repos/{repo}/pulls/{number}/files",
                params={"per_page": 100, "page": page},
            ).json()
            files.extend(batch)
            if len(batch) < 100:
                return files
            page += 1

    def post_review(
        self, repo: str, number: int, commit_id: str, comments: list[ReviewComment], summary: str
    ) -> dict:
        body = {
            "commit_id": commit_id,
            "event": "COMMENT",  # never approve or request changes: a human stays in charge
            "body": summary,
            "comments": [
                {"path": c.path, "line": c.line, "side": "RIGHT", "body": format_comment(c)}
                for c in comments
            ],
        }
        return self._request("POST", f"{API}/repos/{repo}/pulls/{number}/reviews", json=body).json()
