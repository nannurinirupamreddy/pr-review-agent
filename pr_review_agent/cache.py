"""SQLite cache so an unchanged file diff is never sent to the LLM twice."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from .models import FileDiff, ReviewComment
from .prompts import PROMPT_VERSION


class ReviewCache:
    def __init__(self, path: str | Path = ".pr_review_cache.sqlite3"):
        self.conn = sqlite3.connect(str(path))
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS reviews ("
            " key TEXT PRIMARY KEY, comments TEXT NOT NULL,"
            " created_at TEXT DEFAULT CURRENT_TIMESTAMP)"
        )
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(diff: FileDiff, model_name: str) -> str:
        raw = "\x00".join([PROMPT_VERSION, model_name, diff.path, diff.patch])
        return hashlib.sha256(raw.encode()).hexdigest()

    def get(self, diff: FileDiff, model_name: str) -> list[ReviewComment] | None:
        row = self.conn.execute(
            "SELECT comments FROM reviews WHERE key = ?", (self.key(diff, model_name),)
        ).fetchone()
        if row is None:
            self.misses += 1
            return None
        self.hits += 1
        return [ReviewComment(**item) for item in json.loads(row[0])]

    def put(self, diff: FileDiff, model_name: str, comments: list[ReviewComment]) -> None:
        payload = json.dumps([c.to_dict() for c in comments])
        self.conn.execute(
            "INSERT OR REPLACE INTO reviews (key, comments) VALUES (?, ?)",
            (self.key(diff, model_name), payload),
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
