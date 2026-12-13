"""Parse the editable plain-text syllabus outline format."""

from dataclasses import dataclass
import re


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


UNIT_HEADING = re.compile(
    r"^(?:unit|module|chapter)\s*[-–—:]?\s*(?:\d+|[ivxlcdm]+)\b", re.I
)
LIST_MARKER = re.compile(r"^\s*(?:\d+[.)]\s+|[-*]\s+|[•▪●]\s*)")


PROTECTED_PERIOD = re.compile(
    r"(?i)\b(?:[a-z](?:\.[a-z])+|vs|etc|approx|fig|no|dr|mr|mrs|prof)\.|(?<=\d)\.(?=\d)"
)


def split_topic_text(text: str) -> list[str]:
    """Suggest checklist boundaries while preserving common technical punctuation."""
    text = LIST_MARKER.sub("", text, count=1)
    protected = {index for match in PROTECTED_PERIOD.finditer(text)
                 for index in range(match.start(), match.end()) if text[index] == "."}
    topics = []
    brackets = []
    start = 0
    for index, char in enumerate(text):
        if char in "([{":
            brackets.append(char)
        elif brackets and char == {"(": ")", "[": "]", "{": "}"}[brackets[-1]]:
            brackets.pop()
        if not brackets and char in ",;." and index not in protected:
            if char == "," and text[index - 1:index].isdigit() and text[index + 1:index + 2].isdigit():
                continue
            if char == "." and index + 1 < len(text) and not text[index + 1].isspace():
                continue
            title = text[start:index].strip()
            if title:
                topics.append(title)
            start = index + 1
    if tail := text[start:].strip():
        topics.append(tail)
    return topics


def draft_pasted_syllabus(text: str) -> str:
    """Turn unit headings and topic lines into the editor's indentation format."""
    if len(text) > 1_000_000:
        raise ValueError("Paste no more than one million characters at a time.")
    rows = []
    inside_unit = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        heading = LIST_MARKER.sub("", line, count=1)
        if UNIT_HEADING.match(heading):
            rows.append(heading)
            inside_unit = True
        else:
            topics = split_topic_text(line)
            if not topics:
                continue
            if not inside_unit:
                rows.append("Unsorted topics")
                inside_unit = True
            rows.extend("  " + topic for topic in topics)
        if len(rows) > 10_000:
            raise ValueError("Paste at most 10,000 units and topics at a time.")
    return "\n".join(rows)
