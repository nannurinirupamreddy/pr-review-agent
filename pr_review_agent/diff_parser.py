"""Parse GitHub unified-diff patches and number every line of the new file."""

from __future__ import annotations

import re

from .models import FileDiff

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def parse_patch(path: str, patch: str) -> FileDiff:
    """Return a FileDiff with the new-file line numbers of added and context lines."""
    diff = FileDiff(path=path, patch=patch)
    new_line = None
    for raw in patch.splitlines():
        match = HUNK_RE.match(raw)
        if match:
            new_line = int(match.group(3))
            continue
        if new_line is None or raw.startswith("\\"):
            continue  # text before the first hunk, or "\ No newline at end of file"
        if raw.startswith("+"):
            diff.added_lines.add(new_line)
            new_line += 1
        elif raw.startswith("-"):
            continue  # removed lines do not exist in the new file
        else:
            diff.context_lines.add(new_line)
            new_line += 1
    return diff


def annotate_patch(patch: str) -> str:
    """Prefix each new-file line with its line number so the LLM can cite exact lines.

    Removed lines are kept (marked with "-") but get no number, because comments
    can only be attached to lines that exist in the new file.
    """
    out: list[str] = []
    new_line = None
    for raw in patch.splitlines():
        match = HUNK_RE.match(raw)
        if match:
            new_line = int(match.group(3))
            out.append(raw)
            continue
        if new_line is None or raw.startswith("\\"):
            continue
        if raw.startswith("-"):
            out.append(f"{'':>5}  {raw}")
        else:
            out.append(f"{new_line:>5}: {raw}")
            new_line += 1
    return "\n".join(out)
