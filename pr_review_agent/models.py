from __future__ import annotations

from dataclasses import asdict, dataclass, field

CATEGORIES = ("bug", "security", "performance", "error_handling", "maintainability")
SEVERITIES = ("high", "medium", "low")
SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2}


@dataclass(frozen=True)
class ReviewComment:
    """One inline comment the agent wants to leave on a pull request."""

    path: str
    line: int  # line number in the new version of the file (GitHub "RIGHT" side)
    category: str
    severity: str
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class FileDiff:
    """A single changed file from a pull request."""

    path: str
    patch: str
    added_lines: set[int] = field(default_factory=set)
    context_lines: set[int] = field(default_factory=set)

    @property
    def commentable_lines(self) -> set[int]:
        return self.added_lines | self.context_lines
