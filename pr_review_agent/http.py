"""Shared HTTP plumbing: one request method that retries rate limits and server errors."""

from __future__ import annotations

import time
from typing import Callable

import requests

RETRY_STATUS = {429, 500, 502, 503, 504}


class ApiError(RuntimeError):
    pass


class RestClient:
    service = "the API"
    error = ApiError

    def __init__(
        self,
        session: requests.Session | None = None,
        max_retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.session = session or requests.Session()
        self.max_retries = max_retries
        self.sleep = sleep

    def _headers(self) -> dict[str, str]:
        return {}

    def _request(self, method: str, url: str, **kwargs) -> requests.Response:
        """Send a request, retrying rate limits and server errors with exponential backoff.

        Client errors (4xx other than 429) fail at once: retrying a bad token or a
        missing merge request only wastes time.
        """
        for attempt in range(self.max_retries + 1):
            try:
                response = self.session.request(
                    method, url, headers=self._headers(), timeout=30, **kwargs
                )
            except requests.ConnectionError as err:
                if attempt == self.max_retries:
                    raise self.error(f"Could not reach {self.service}: {err}") from err
            else:
                if response.status_code not in RETRY_STATUS:
                    if response.status_code >= 400:
                        raise self.error(
                            f"{method} {url} -> {response.status_code}: {response.text[:200]}"
                        )
                    return response
                if attempt == self.max_retries:
                    raise self.error(f"{method} {url} kept failing with {response.status_code}")
            self.sleep(2**attempt)
        raise self.error("unreachable")
