"""Post a short review summary to a Microsoft Teams channel.

Uses a Teams Workflows webhook ("Post to a channel when a webhook request is received"),
which takes an Adaptive Card. Set TEAMS_WEBHOOK_URL to the URL Teams gives you.
"""

from __future__ import annotations

import os
import time
from typing import Callable

import requests

from .http import ApiError, RestClient


class TeamsError(ApiError):
    pass


def build_card(title: str, link: str, facts: dict[str, object], top_comments: list[str]) -> dict:
    body: list[dict] = [
        {"type": "TextBlock", "text": title, "weight": "Bolder", "size": "Medium", "wrap": True},
        {"type": "FactSet", "facts": [{"title": k, "value": str(v)} for k, v in facts.items()]},
    ]
    if top_comments:
        body.append({"type": "TextBlock", "text": "Top comments", "weight": "Bolder", "spacing": "Medium"})
        body.extend({"type": "TextBlock", "text": f"- {c}", "wrap": True} for c in top_comments)
    card: dict = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": body,
    }
    if link:
        card["actions"] = [{"type": "Action.OpenUrl", "title": "Open the review", "url": link}]
    return {
        "type": "message",
        "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "content": card}],
    }


class TeamsNotifier(RestClient):
    service = "Microsoft Teams"
    error = TeamsError

    def __init__(
        self,
        webhook_url: str | None = None,
        session: requests.Session | None = None,
        max_retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ):
        super().__init__(session=session, max_retries=max_retries, sleep=sleep)
        self.webhook_url = webhook_url or os.environ.get("TEAMS_WEBHOOK_URL")
        if not self.webhook_url:
            raise TeamsError("set TEAMS_WEBHOOK_URL to a Teams Workflows webhook URL")

    def _headers(self) -> dict[str, str]:
        return {"Content-Type": "application/json"}

    def send(self, title: str, link: str, facts: dict[str, object], top_comments: list[str]) -> None:
        self._request("POST", self.webhook_url, json=build_card(title, link, facts, top_comments))
