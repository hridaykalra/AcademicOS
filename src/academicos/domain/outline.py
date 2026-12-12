"""Parse the editable plain-text syllabus outline format."""

from dataclasses import dataclass


@dataclass(frozen=True)
class OutlineRow:
    depth: int
    title: str
    line: int


def parse_outline(text: str) -> tuple[OutlineRow, ...]:
    rows = []
    for number, raw in enumerate(text.expandtabs(2).splitlines(), 1):
        title = raw.strip()
        if not title:
            continue
        indentation = len(raw) - len(raw.lstrip(" "))
        depth, remainder = divmod(indentation, 2)
        if remainder or depth > 2 or depth > (rows[-1].depth + 1 if rows else 0):
            raise ValueError(f"Line {number} needs 0, 2, or 4 spaces and a parent above it.")
        if title.startswith(("- ", "* ")):
            title = title[2:].strip()
        if not title or len(title) > 500:
            raise ValueError(f"Line {number} needs a title of 1 to 500 characters.")
        rows.append(OutlineRow(depth, title, number))
        if len(rows) > 10_000:
            raise ValueError("An outline can contain at most 10,000 rows.")
    if not rows:
        raise ValueError("Enter at least one unit.")
    return tuple(rows)
