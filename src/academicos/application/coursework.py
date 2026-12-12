"""Assignments, practicals and opt-in due-date reminders."""

from contextlib import closing
from datetime import date
from time import time
from zoneinfo import ZoneInfo

from .plans import _local
from .revisions import calendar_zone
from .syllabus import ACTIVE_SUBJECTS, _verify_subject
from ..storage.database import connect

ACTIVE = ("open","in_progress")


def save_coursework(db, key, subject, kind, title, due, wall, status, detail, reminder):
    _verify_subject(db,subject)
    title=title.strip()
    if not title:
        raise ValueError("Enter a title for the coursework.")
    due=date.fromisoformat(due).isoformat() if due else None
    if reminder is not None and due is None:
        raise ValueError("Choose a deadline before adding a reminder.")
    params=(subject,kind,title,due,wall,str(calendar_zone()),status,detail,reminder)
    if key is None:
        return db.execute("""INSERT INTO coursework(subject,kind,title,due_date,wall_min,zone,
            status,detail,reminder_lead_min) VALUES (?,?,?,?,?,?,?,?,?)""",params).lastrowid
    if db.execute("SELECT 1 FROM resource_link WHERE coursework=? AND subject<>?",
                  (key,subject)).fetchone():
        raise ValueError("Detach supporting materials before moving this coursework to another subject.")
    if db.execute("""UPDATE coursework SET subject=?,kind=?,title=?,due_date=?,wall_min=?,zone=?,
        status=?,detail=?,reminder_lead_min=? WHERE id=? AND archived=0""",
        (*params,key)).rowcount!=1:
        raise ValueError("The coursework is no longer available.")
    return key


def set_coursework_status(db, key, status):
    row = db.execute("SELECT subject FROM coursework WHERE id=? AND archived=0", (key,)).fetchone()
    if row is None:
        raise ValueError("This coursework is no longer available.")
    _verify_subject(db, row["subject"])
    db.execute("UPDATE coursework SET status=? WHERE id=?", (status, key))



def archive_coursework(db,key):
    db.execute("UPDATE coursework SET archived=1 WHERE id=?",(key,))


def due_instant(row):
    if row["due_date"] is None:
        return None
    return _local(date.fromisoformat(row["due_date"]),
                  1440 if row["wall_min"] is None else row["wall_min"],
                  ZoneInfo(row["zone"]))*60


def _coursework_rows(db, semester=None, active_only=False):
    return db.execute("""SELECT w.*,s.name AS subject_name,t.name AS semester_name
        FROM coursework w JOIN subject s ON w.subject=s.id JOIN semester t ON s.semester=t.id
        JOIN academic_year y ON t.academic_year=y.id JOIN course c ON y.course=c.id
        WHERE w.archived=0 AND s.archived=0 AND t.archived=0 AND c.archived=0
        AND (? IS NULL OR t.id=?) AND (?=0 OR w.status IN ('open','in_progress'))
        ORDER BY w.due_date IS NULL,w.due_date,w.wall_min IS NULL,w.wall_min,w.id""",
        (semester,semester,active_only)).fetchall()


def read_coursework(database,semester=None):
    with closing(connect(database)) as db:
        subjects=[tuple(row) for row in db.execute(
            "SELECT s.id,s.name,t.name "+ACTIVE_SUBJECTS+
            " AND (? IS NULL OR t.id=?) ORDER BY t.name,s.name,s.id",(semester,semester)
        )]
        rows=[]
        for row in _coursework_rows(db,semester):
            links=db.execute("""SELECT r.title FROM resource_link l JOIN resource r ON r.id=l.resource
                WHERE l.coursework=? ORDER BY r.title,r.id""",(row["id"],)).fetchall()
            rows.append(dict(row) | {"due_utc":due_instant(row),"materials":[r[0] for r in links]})
        return subjects,rows


def deliver_coursework_reminders(db, now=None):
    now=int(time()) if now is None else now
    next_deadline=None
    due=[]
    for row in _coursework_rows(db,active_only=True):
        lead=row["reminder_lead_min"]
        if lead is None:
            continue
        deadline=due_instant(row)
        scheduled=deadline-lead*60
        key=f"coursework:{row['id']}:{deadline}:{lead}:in-app"
        if db.execute("SELECT 1 FROM reminder_delivery WHERE key=?",(key,)).fetchone():
            continue
        if scheduled>now:
            next_deadline=scheduled if next_deadline is None else min(next_deadline,scheduled)
            continue
        db.execute("INSERT INTO reminder_delivery VALUES (?,?,?)",(key,scheduled,now))
        due.append(row["id"])
    return len(due),next_deadline


def upcoming_coursework(database,semester,limit=8):
    if semester is None:
        return []
    with closing(connect(database)) as db:
        return [dict(row) | {"due_utc":due_instant(row)}
                for row in _coursework_rows(db,semester,active_only=True)[:limit]]
