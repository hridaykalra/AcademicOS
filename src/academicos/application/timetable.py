"""Weekly timetable, single-date exceptions and attendance."""

from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json
from time import time
from zoneinfo import ZoneInfo

from .revisions import calendar_zone
from .syllabus import _verify_subject
from ..domain.calendar import local_minute
from ..storage.database import connect


@dataclass(frozen=True)
class Meeting:
    rule: int
    original: date
    day: date
    subject: int
    subject_name: str
    title: str
    location: str
    start: int
    end: int
    mark: str | None
    cancelled: bool


def _subject_period(db, subject):
    _verify_subject(db, subject)
    return db.execute("""SELECT t.from_date,t.to_date FROM semester t
        JOIN subject s ON s.semester=t.id WHERE s.id=?""", (subject,)).fetchone()


def save_rule(db, key, subject, title, location, weekday, start, end, first, last):
    period = _subject_period(db, subject)
    first, last = date.fromisoformat(first), date.fromisoformat(last)
    if not date.fromisoformat(period[0]) <= first <= last <= date.fromisoformat(period[1]):
        raise ValueError("Class dates must fit the subject's teaching period.")
    if not title.strip() or not 1 <= weekday <= 7 or not 0 <= start < end <= 1440:
        raise ValueError("Enter a class title, weekday, and valid start and end times.")
    if key is not None:
        previous = db.execute("SELECT * FROM class_rule WHERE id=?", (key,)).fetchone()
        if previous is None:
            raise ValueError("The class rule is no longer available.")
        saved_dates = db.execute("""SELECT original_date FROM attendance WHERE class_rule=?
            UNION SELECT original_date FROM class_exception WHERE class_rule=?""", (key,key))
        for row in saved_dates:
            original = date.fromisoformat(row[0])
            if previous["subject"] != subject or not first <= original <= last or original.isoweekday()!=weekday:
                raise ValueError("This edit would change the identity of an attendance mark or exception.")
    zone = previous["zone"] if key is not None else str(calendar_zone())
    values=(subject,title.strip(),location.strip(),weekday,start,end,first.isoformat(),last.isoformat(),zone)
    if key is None:
        return db.execute("""INSERT INTO class_rule(subject,title,location,weekday,start_min,end_min,
            from_date,to_date,zone) VALUES (?,?,?,?,?,?,?,?,?)""",values).lastrowid
    db.execute("""UPDATE class_rule SET subject=?,title=?,location=?,weekday=?,start_min=?,end_min=?,
        from_date=?,to_date=?,zone=? WHERE id=?""",(*values,key))
    return key


def _occurrence_rule(db, key, original):
    rule=db.execute("""SELECT r.*,s.name AS subject_name FROM class_rule r
        JOIN subject s ON s.id=r.subject WHERE r.id=?""",(key,)).fetchone()
    if rule is None or not rule["from_date"]<=original.isoformat()<=rule["to_date"] or (
            rule["weekday"]!=original.isoweekday()):
        raise ValueError("Choose an occurrence of the weekly class.")
    _verify_subject(db,rule["subject"])
    return rule


def set_exception(db,key,original,kind,replacement=None,start=None,end=None):
    original=date.fromisoformat(original)
    rule=_occurrence_rule(db,key,original)
    if kind=="reset":
        db.execute("DELETE FROM class_exception WHERE class_rule=? AND original_date=?",
                   (key,original.isoformat()))
        return
    if kind=="cancel":
        replacement=start=end=None
    elif kind=="move":
        replacement=date.fromisoformat(replacement).isoformat()
        period=_subject_period(db,rule["subject"])
        if not period[0]<=replacement<=period[1] or not 0<=start<end<=1440:
            raise ValueError("The replacement must fit the teaching period and end after it begins.")
    else:
        raise ValueError("Choose cancel, move, or restore.")
    db.execute("""INSERT INTO class_exception VALUES (?,?,?,?,?,?)
        ON CONFLICT(class_rule,original_date) DO UPDATE SET kind=excluded.kind,
        replacement_date=excluded.replacement_date,start_min=excluded.start_min,end_min=excluded.end_min""",
        (key,original.isoformat(),kind,replacement,start,end))


def _meeting(rule, original, exception, mark=None):
    moved=exception is not None and exception["kind"]=="move"
    day=date.fromisoformat(exception["replacement_date"]) if moved else original
    zone=ZoneInfo(rule["zone"])
    return Meeting(rule["id"],original,day,rule["subject"],rule["subject_name"],
                   rule["title"],rule["location"] or "",
                   local_minute(day,exception["start_min"] if moved else rule["start_min"],zone)*60,
                   local_minute(day,exception["end_min"] if moved else rule["end_min"],zone)*60,
                   mark,exception is not None and exception["kind"]=="cancel")


def mark_attendance(db,key,original,mark,now=None):
    original=date.fromisoformat(original)
    rule=_occurrence_rule(db,key,original)
    exception=db.execute("SELECT * FROM class_exception WHERE class_rule=? AND original_date=?",
                         (key,original.isoformat())).fetchone()
    meeting=_meeting(rule,original,exception)
    now=int(time()) if now is None else now
    if mark is not None and (meeting.cancelled or meeting.end>now):
        raise ValueError("Attendance is available after an uncancelled class ends.")
    if mark is None:
        db.execute("DELETE FROM attendance WHERE class_rule=? AND original_date=?",
                   (key,original.isoformat()))
    else:
        db.execute("""INSERT INTO attendance VALUES (?,?,?,?)
            ON CONFLICT(class_rule,original_date) DO UPDATE SET mark=excluded.mark,
            updated_utc=excluded.updated_utc""",(key,original.isoformat(),mark,now))


def set_threshold(db,subject,percent):
    _verify_subject(db,subject)
    if percent is not None and not 0<=percent<=100:
        raise ValueError("Enter an attendance threshold from 0 to 100.")
    db.execute("UPDATE subject SET attendance_threshold=? WHERE id=?",(percent,subject))


def _rules(db,semester,include_archived=False):
    return db.execute("""SELECT r.*,s.name AS subject_name,t.name AS period_name
        FROM class_rule r JOIN subject s ON s.id=r.subject JOIN semester t ON t.id=s.semester
        JOIN academic_year y ON y.id=t.academic_year JOIN course c ON c.id=y.course
        WHERE (? OR (s.archived=0 AND t.archived=0 AND c.archived=0))
        AND (? IS NULL OR t.id=?) ORDER BY r.weekday,r.start_min,r.id""",
        (include_archived,semester,semester)).fetchall()


def class_occurrences(db,first,last,semester=None,*,include_archived=False,lookup_marks=False):
    if first>last:
        return []
    # An original date outside this view may have moved into it.
    exceptions={}
    for row in db.execute("""SELECT * FROM class_exception WHERE original_date BETWEEN ? AND ?
        OR replacement_date BETWEEN ? AND ?""",(first.isoformat(),last.isoformat(),
                                               first.isoformat(),last.isoformat())):
        exceptions.setdefault(row["class_rule"],{})[date.fromisoformat(row["original_date"])]=row
    marks={(row["class_rule"],row["original_date"]):row["mark"]
           for row in db.execute("""SELECT a.* FROM attendance a
                LEFT JOIN class_exception e ON e.class_rule=a.class_rule AND e.original_date=a.original_date
                WHERE a.original_date BETWEEN ? AND ? OR e.replacement_date BETWEEN ? AND ?""",
                (first.isoformat(),last.isoformat(),first.isoformat(),last.isoformat()))} if lookup_marks else {}
    output=[]
    for rule in _rules(db,semester,include_archived):
        replacements=exceptions.get(rule["id"],{})
        begin=max(first,date.fromisoformat(rule["from_date"]))
        end=min(last,date.fromisoformat(rule["to_date"]))
        original=begin+timedelta(days=(rule["weekday"]-begin.isoweekday())%7)
        originals=set(replacements)
        while original<=end:
            originals.add(original)
            original+=timedelta(days=7)
        for original in originals:
            meeting=_meeting(rule,original,replacements.get(original),
                             marks.get((rule["id"],original.isoformat())))
            if first<=meeting.day<=last:
                output.append(meeting)
    return sorted(output,key=lambda m:(m.start,m.rule,m.original))


def attendance_totals(meetings,now):
    result={}
    for meeting in meetings:
        if meeting.cancelled or meeting.end>now:
            continue
        counts=result.setdefault(meeting.subject,dict.fromkeys(("present","absent","excused","unknown"),0))
        counts[meeting.mark or "unknown"]+=1
    return result


def read_timetable(database,first,last,now=None):
    now=int(time()) if now is None else now
    with closing(connect(database)) as db:
        row=db.execute("SELECT value_json FROM setting WHERE key='active_semester'").fetchone()
        semester=json.loads(row[0]) if row else None
        if semester is None:
            return None,[],[],[],{}
        subjects=[dict(row) for row in db.execute("""SELECT s.id,s.name,s.attendance_threshold,
            t.from_date,t.to_date FROM subject s JOIN semester t ON t.id=s.semester
            WHERE t.id=? AND s.archived=0 ORDER BY s.name,s.id""",(semester,))]
        window=class_occurrences(db,first,last,semester,lookup_marks=True)
        if not subjects:
            return semester,subjects,[],window,{}
        term_start=date.fromisoformat(subjects[0]["from_date"])
        today=datetime.fromtimestamp(now,calendar_zone()).date()
        all_meetings=class_occurrences(db,term_start,today,semester,lookup_marks=True)
        rules=[dict(row) for row in _rules(db,semester)]
        return semester,subjects,rules,window,attendance_totals(all_meetings,now)
