from pr_review_agent.diff_parser import parse_patch
from pr_review_agent.models import ReviewComment
from pr_review_agent.validate import validate_comments

DIFF = parse_patch("a.py", "@@ -1,3 +1,4 @@\n x = 1\n+y = 2\n+z = 3\n w = 4")


def c(line, category="bug", severity="medium", path="a.py"):
    return ReviewComment(path, line, category, severity, "msg")


def test_drops_comments_on_lines_not_added():
    report = validate_comments([c(1), c(2), c(99), c(2, path="other.py")], {"a.py": DIFF})
    assert [x.line for x in report.kept] == [2]
    assert report.dropped_not_in_diff == 3


def test_drops_duplicates_and_low_severity():
    report = validate_comments(
        [c(2), c(2), c(3, severity="low")], {"a.py": DIFF}, min_severity="medium"
    )
    assert len(report.kept) == 1
    assert report.dropped_duplicate == 1
    assert report.dropped_low_severity == 1


def test_caps_comments_per_file_keeping_highest_severity():
    comments = [c(2, "bug", "low"), c(3, "security", "high"), c(2, "performance", "medium")]
    report = validate_comments(comments, {"a.py": DIFF}, max_per_file=2)
    assert {x.severity for x in report.kept} == {"high", "medium"}
    assert report.dropped_over_cap == 1
