"""LLM reviewers. GeminiReviewer calls the Gemini API; FakeReviewer is for tests and demos."""

from __future__ import annotations

import json
import os
import time
from typing import Callable, Protocol

from .diff_parser import annotate_patch
from .models import CATEGORIES, SEVERITIES, FileDiff, ReviewComment
from .prompts import SYSTEM_PROMPT, USER_TEMPLATE


class Reviewer(Protocol):
    model_name: str

    def review_file(self, diff: FileDiff) -> list[ReviewComment]: ...


def parse_llm_output(path: str, text: str) -> list[ReviewComment]:
    """Turn the model's JSON into ReviewComments, skipping malformed items instead of failing."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text.split("\n", 1)[1] if "\n" in text else ""
    try:
        data = json.loads(text) if text else []
    except json.JSONDecodeError:
        return []
    if isinstance(data, dict):
        data = data.get("comments", [])
    comments: list[ReviewComment] = []
    for item in data if isinstance(data, list) else []:
        try:
            line = int(item["line"])
            category = str(item["category"]).strip().lower()
            severity = str(item.get("severity", "medium")).strip().lower()
            message = str(item["message"]).strip()
        except (KeyError, TypeError, ValueError):
            continue
        if category not in CATEGORIES or not message:
            continue
        if severity not in SEVERITIES:
            severity = "medium"
        comments.append(ReviewComment(path, line, category, severity, message))
    return comments


class GeminiReviewer:
    """Reviews one file per call with Gemini, asking for JSON output at temperature 0."""

    def __init__(
        self,
        model_name: str = "gemini-2.5-flash",
        api_key: str | None = None,
        max_retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ):
        from google import genai  # imported lazily so tests do not need the SDK configured

        key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise RuntimeError("Set GEMINI_API_KEY to use the Gemini reviewer.")
        self.client = genai.Client(api_key=key)
        self.model_name = model_name
        self.max_retries = max_retries
        self.sleep = sleep

    def review_file(self, diff: FileDiff) -> list[ReviewComment]:
        from google.genai import types

        prompt = USER_TEMPLATE.format(path=diff.path, annotated_patch=annotate_patch(diff.patch))
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0,
            response_mime_type="application/json",
        )
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = self.client.models.generate_content(
                    model=self.model_name, contents=prompt, config=config
                )
                return parse_llm_output(diff.path, response.text or "")
            except Exception as err:  # network errors, rate limits, server errors
                last_error = err
                if attempt < self.max_retries:
                    self.sleep(2**attempt)
        raise RuntimeError(f"Gemini review failed for {diff.path}") from last_error


class FakeReviewer:
    """Returns canned comments keyed by file path. Used in tests and offline demos."""

    model_name = "fake"

    def __init__(self, by_path: dict[str, list[ReviewComment]] | None = None):
        self.by_path = by_path or {}
        self.calls = 0

    def review_file(self, diff: FileDiff) -> list[ReviewComment]:
        self.calls += 1
        return list(self.by_path.get(diff.path, []))
