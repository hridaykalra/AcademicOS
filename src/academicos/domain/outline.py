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


BRACKET_CLOSE = {"(": ")", "[": "]", "{": "}"}

PROTECTED_PERIOD = re.compile(
    r"(?i)\b(?:[a-z](?:\.[a-z])+|vs|etc|approx|fig|no|dr|mr|mrs|prof)\.|(?<=\d)\.(?=\d)"
)


# Protect familiar dotted tokens without requiring spaces between list entries.
TECHNICAL_TERM = re.compile(
    r"(?i)(?:https?://|www\.)[^\s,;()\[\]{}<>]+[\w/]|"
    r"(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|edu|gov|io|pdf|docx|py|csv|json|txt)\b"
)
GROUPED_NUMBER = re.compile(r"(?<![\w,])\d{1,3}(?:,\d{3})+(?!\d)")
QUOTED_PHRASE = re.compile(r"""“[^”\n]+”|"[^"\n]+"|‘[^’\n]+’|(?<!\w)'[^'\n]+'(?!\w)""")


def split_topic_text(text: str) -> list[str]:
    """Split a syllabus list, keeping punctuation inside terms and examples intact."""
    text = LIST_MARKER.sub("", text, count=1)
    if not any(separator in text for separator in ",;."):
        title = text.strip()
        return [title] if title else []
    protected = set()
    for pattern in (PROTECTED_PERIOD, TECHNICAL_TERM, GROUPED_NUMBER, QUOTED_PHRASE):
        for match in pattern.finditer(text):
            protected.update(range(match.start(), match.end()))

    # Only matched brackets group a phrase. A missing closing bracket in a paste
    # should not swallow every remaining separator on the line.
    stack = []
    spans = []
    for index, char in enumerate(text):
        if index in protected:
            continue
        if char in "([{":
            stack.append((char, index))
        elif stack and char == BRACKET_CLOSE[stack[-1][0]]:
            _, opening = stack.pop()
            spans.append((opening, index))

    # Record each outer span once, including matched pairs inside an unclosed pair.
    end = -1
    for opening, closing in sorted(spans):
        if opening > end:
            protected.update(range(opening, closing + 1))
            end = closing

    topics = []
    start = 0
    for index, char in enumerate(text):
        if char in ",;." and index not in protected:
            title = text[start:index].strip()
            if title:
                topics.append(title)
            start = index + 1
    if tail := text[start:].strip():
        topics.append(tail)
    return topics


def topic_title_count(title: str) -> int:
    """Count the study topics represented by a saved leaf entry."""
    return len(split_topic_text(title))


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
