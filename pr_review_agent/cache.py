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


class RunLog:
    """One row per review run, so you can report how much the agent is used and how noisy it is."""

    def __init__(self, path: str | Path = ".pr_review_cache.sqlite3"):
        self.conn = sqlite3.connect(str(path))
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS runs ("
            " id INTEGER PRIMARY KEY, host TEXT NOT NULL, repo TEXT NOT NULL, number INTEGER NOT NULL,"
            " files_reviewed INTEGER NOT NULL, comments_posted INTEGER NOT NULL,"
            " comments_dropped INTEGER NOT NULL, review_seconds REAL NOT NULL, posted INTEGER NOT NULL,"
            " created_at TEXT DEFAULT CURRENT_TIMESTAMP)"
        )

    def record(self, host: str, repo: str, number: int, stats: dict, kept: int, dropped: int, posted: bool) -> None:
        self.conn.execute(
            "INSERT INTO runs (host, repo, number, files_reviewed, comments_posted, comments_dropped,"
            " review_seconds, posted) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (host, repo, number, stats["files_reviewed"], kept, dropped,
             stats["review_seconds"], int(posted)),
        )
        self.conn.commit()

    def summary(self) -> dict:
        row = self.conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT host || repo || number), COALESCE(SUM(files_reviewed), 0),"
            " COALESCE(SUM(comments_posted), 0), COALESCE(SUM(comments_dropped), 0),"
            " COALESCE(AVG(review_seconds), 0) FROM runs"
        ).fetchone()
        return {
            "reviews_run": row[0],
            "merge_requests_reviewed": row[1],
            "files_reviewed": row[2],
            "comments_posted": row[3],
            "comments_dropped_by_guardrails": row[4],
            "avg_review_seconds": round(row[5], 2),
        }

    def close(self) -> None:
        self.conn.close()
