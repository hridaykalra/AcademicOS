"""Select dated academic items for an iCalendar export."""

from contextlib import closing
from datetime import date, datetime
import json
from zoneinfo import ZoneInfo

from .coursework import _coursework_rows, due_instant
from .plans import _exams
from .revisions import calendar_zone
from .timetable import class_occurrences
from ..adapters.ical import CalendarEvent
from ..domain.calendar import local_minute
from ..storage.database import connect


def calendar_items(database, semester, first, last, types):
    if first>last or (last-first).days>366:
        raise ValueError("Choose an export date range of up to one year.")
    events=[]
    with closing(connect(database)) as db:
        namespace=json.loads(db.execute(
            "SELECT value_json FROM setting WHERE key='calendar_export_id'"
        ).fetchone()[0])
        def uid(kind,key):
            return f"{namespace}-{kind}-{key}@academicos.local"
        if "classes" in types:
            for meeting in class_occurrences(db,first,last,semester):
                if not meeting.cancelled:
                    events.append(CalendarEvent(
                        uid("class",f"{meeting.rule}-{meeting.original.isoformat()}"),
                        meeting.title,meeting.start,meeting.end if meeting.end>meeting.start else None,
                        meeting.location,
                    ))
        if "exams" in types:
            for row in _exams(db,semester):
                day=date.fromisoformat(row["exam_date"])
                if not first<=day<=last:
                    continue
                start=day if row["wall_min"] is None else local_minute(
                    day,row["wall_min"],ZoneInfo(row["zone"])
                )*60
                events.append(CalendarEvent(uid("exam",row["id"]),row["title"],start))
        if "coursework" in types:
            for row in _coursework_rows(db,semester,active_only=True):
                if not row["due_date"]:
                    continue
                day=date.fromisoformat(row["due_date"])
                if first<=day<=last:
                    events.append(CalendarEvent(uid("coursework",row["id"]),row["title"],
                        day if row["wall_min"] is None else due_instant(row)))
        if "study" in types:
            zone=calendar_zone()
            for row in db.execute("""SELECT b.*,s.name,t.title FROM plan_block b
                JOIN plan_member m ON m.plan_block=b.id JOIN study_plan p ON p.id=m.study_plan
                JOIN subject s ON s.id=b.subject LEFT JOIN topic t ON t.id=b.topic
                WHERE p.state='current' AND p.semester=? AND b.status IN ('scheduled','started')
                AND s.archived=0 ORDER BY b.start_utc,b.id""",(semester,)):
                day=datetime.fromtimestamp(row["start_utc"],zone).date()
                if first<=day<=last:
                    events.append(CalendarEvent(uid("study",row["id"]),
                        "Study · "+(row["title"] or row["name"]),row["start_utc"],row["end_utc"]))
    return events
