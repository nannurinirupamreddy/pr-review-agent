from pr_review_agent.cache import ReviewCache
from pr_review_agent.diff_parser import parse_patch
from pr_review_agent.models import ReviewComment


def test_round_trip_and_hit_miss_counts(tmp_path):
    cache = ReviewCache(tmp_path / "c.sqlite3")
    diff = parse_patch("a.py", "@@ -1,1 +1,2 @@\n x\n+y")
    assert cache.get(diff, "m") is None
    comments = [ReviewComment("a.py", 2, "bug", "high", "fix it")]
    cache.put(diff, "m", comments)
    assert cache.get(diff, "m") == comments
    assert cache.get(diff, "other-model") is None
    assert (cache.hits, cache.misses) == (1, 2)


def test_changed_patch_misses(tmp_path):
    cache = ReviewCache(tmp_path / "c.sqlite3")
    cache.put(parse_patch("a.py", "@@ -1,1 +1,2 @@\n x\n+y"), "m", [])
    assert cache.get(parse_patch("a.py", "@@ -1,1 +1,2 @@\n x\n+z"), "m") is None
