import pytest

from fakes import FakeResponse, FakeSession
from pr_review_agent.teams import TeamsError, TeamsNotifier, build_card


def test_card_has_title_facts_comments_and_link():
    payload = build_card("AI review: Add retry", "https://gl/mr/7", {"Comments posted": 2}, ["a.py:3 (high) bug"])
    attachment = payload["attachments"][0]
    assert attachment["contentType"] == "application/vnd.microsoft.card.adaptive"
    card = attachment["content"]
    assert card["body"][0]["text"] == "AI review: Add retry"
    assert card["body"][1]["facts"] == [{"title": "Comments posted", "value": "2"}]
    assert card["body"][-1]["text"] == "- a.py:3 (high) bug"
    assert card["actions"][0]["url"] == "https://gl/mr/7"


def test_card_without_link_or_comments_stays_valid():
    card = build_card("AI review", "", {"Files reviewed": 0}, [])["attachments"][0]["content"]
    assert "actions" not in card and len(card["body"]) == 2


def test_send_posts_to_webhook_and_retries_throttling():
    session = FakeSession([FakeResponse(429), FakeResponse(202)])
    TeamsNotifier("https://teams.example/hook", session=session, sleep=lambda s: None).send("t", "", {}, [])
    assert [c[1] for c in session.calls] == ["https://teams.example/hook"] * 2


def test_missing_webhook_url_fails_early(monkeypatch):
    monkeypatch.delenv("TEAMS_WEBHOOK_URL", raising=False)
    with pytest.raises(TeamsError):
        TeamsNotifier()
