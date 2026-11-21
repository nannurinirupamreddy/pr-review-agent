"""Minimal GitHub REST client: read a PR's changed files and post one review."""

from __future__ import annotations

import os
import time
from typing import Callable

import requests

from .models import ReviewComment

API = "https://api.github.com"
RETRY_STATUS = {429, 500, 502, 503, 504}


class GitHubError(RuntimeError):
    pass


class GitHubClient:
    def __init__(
        self,
        token: str | None = None,
        session: requests.Session | None = None,
        max_retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.token = token or os.environ.get("GITHUB_TOKEN")
        self.session = session or requests.Session()
        self.max_retries = max_retries
        self.sleep = sleep

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _request(self, method: str, url: str, **kwargs) -> requests.Response:
        """Send a request, retrying rate limits and server errors with exponential backoff."""
        for attempt in range(self.max_retries + 1):
            try:
                response = self.session.request(
                    method, url, headers=self._headers(), timeout=30, **kwargs
                )
            except requests.ConnectionError as err:
                if attempt == self.max_retries:
                    raise GitHubError(f"Could not reach GitHub: {err}") from err
            else:
                if response.status_code not in RETRY_STATUS:
                    if response.status_code >= 400:
                        raise GitHubError(f"{method} {url} -> {response.status_code}: {response.text[:200]}")
                    return response
                if attempt == self.max_retries:
                    raise GitHubError(f"{method} {url} kept failing with {response.status_code}")
            self.sleep(2**attempt)
        raise GitHubError("unreachable")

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
                {
                    "path": c.path,
                    "line": c.line,
                    "side": "RIGHT",
                    "body": f"**{c.severity.upper()} · {c.category.replace('_', ' ')}**: {c.message}",
                }
                for c in comments
            ],
        }
        return self._request("POST", f"{API}/repos/{repo}/pulls/{number}/reviews", json=body).json()
