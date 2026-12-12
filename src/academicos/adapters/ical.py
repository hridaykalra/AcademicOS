"""RFC 5545 serialization for a one-way calendar export."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


@dataclass(frozen=True)
class CalendarEvent:
    uid: str
    label: str
    start: int | date
    end: int | date | None = None
    location: str = ""


def _text(value):
    return (value.replace("\\","\\\\").replace("\r\n","\n").replace("\r","\n")
            .replace("\n","\\n").replace(",",r"\,").replace(";",r"\;"))


def _fold(line):
    part=bytearray()
    pieces=[]
    for character in line:
        encoded=character.encode("utf-8")
        if len(part)+len(encoded)>75:
            pieces.append(bytes(part))
            part=bytearray(b" ")
        part.extend(encoded)
    pieces.append(bytes(part))
    return b"\r\n".join(pieces)


def _stamp(timestamp):
    return datetime.fromtimestamp(timestamp,timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def render_calendar(events, now):
    lines=["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//AcademicOS//Calendar Export//EN","CALSCALE:GREGORIAN"]
    for event in events:
        lines.extend(["BEGIN:VEVENT","UID:"+_text(event.uid),"DTSTAMP:"+_stamp(now),
                      "SUMMARY:"+_text(event.label)])
        if isinstance(event.start,date):
            end=event.end or (event.start+timedelta(days=1))
            lines.extend(["DTSTART;VALUE=DATE:"+event.start.strftime("%Y%m%d"),
                          "DTEND;VALUE=DATE:"+end.strftime("%Y%m%d")])
        else:
            lines.append("DTSTART:"+_stamp(event.start))
            if event.end is not None:
                lines.append("DTEND:"+_stamp(event.end))
        if event.location:
            lines.append("LOCATION:"+_text(event.location))
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return b"\r\n".join(map(_fold,lines))+b"\r\n"


def write_calendar(destination: Path, content: bytes):
    if destination.suffix.casefold()!=".ics" or destination.is_symlink():
        raise ValueError("Choose a regular calendar destination with an .ics extension.")
    with NamedTemporaryFile(dir=destination.parent,prefix=".calendar-",delete=False) as draft:
        staged=Path(draft.name)
        try:
            draft.write(content)
            draft.flush()
            os.fsync(draft.fileno())
            draft.close()
            os.replace(staged,destination)
        finally:
            staged.unlink(missing_ok=True)
