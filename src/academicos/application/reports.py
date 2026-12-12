"""Read a consistent report snapshot from the academic profile."""

from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
from statistics import median
from time import time

from .revisions import calendar_zone
from .timetable import attendance_totals, class_occurrences
from ..domain.calendar import local_minute
from ..engines.analytics import coverage_changes, revision_consistency, split_focus
from ..storage.database import connect


def report_options(database):
    with closing(connect(database)) as db:
        periods=[tuple(row) for row in db.execute("""SELECT id,name FROM semester
            ORDER BY from_date DESC,id DESC""")]
        subjects=[tuple(row) for row in db.execute("""SELECT id,name,semester FROM subject
            ORDER BY name,id""")]
    return periods,subjects


def _focus(db,low,high,first,last,semester,subject,zone):
    focus_days=defaultdict(int)
    focus_subjects=defaultdict(int)
    focus_topics=defaultdict(int)
    sessions={}
    rows=db.execute("""SELECT a.id,a.start_utc AS session_start,a.end_utc AS session_end,
        s.name AS subject_name,t.title AS topic_name,a.topic,a.subject,
        o.recall,f.start_utc,f.end_utc,f.focused_seconds,
        (SELECT count(*) FROM interruption i WHERE i.study_session=a.id) AS interruptions
        FROM study_session a JOIN subject s ON s.id=a.subject
        LEFT JOIN topic t ON t.id=a.topic LEFT JOIN outcome o ON o.study_session=a.id
        LEFT JOIN focus_segment f ON f.study_session=a.id
        WHERE a.state='finished' AND a.start_utc<? AND a.end_utc>=?
        AND (? IS NULL OR s.semester=?) AND (? IS NULL OR a.subject=?)
        ORDER BY a.start_utc DESC,a.id DESC,f.start_utc""",
        (high,low,semester,semester,subject,subject))
    for row in rows:
        session=sessions.get(row["id"])
        if session is None:
            session=dict(row)|{"focus":0,"all_focus":0,"days":set()}
            sessions[row["id"]]=session
        if row["start_utc"] is None or row["end_utc"] is None:
            continue
        session["all_focus"]+=row["focused_seconds"]
        for day,seconds in split_focus(row["start_utc"],row["end_utc"],row["focused_seconds"],zone):
            if first<=day<=last:
                session["focus"]+=seconds
                session["days"].add(day)
                focus_days[day]+=seconds
                focus_subjects[(row["subject"],row["subject_name"])]+=seconds
                focus_topics[(row["subject"],row["subject_name"],row["topic"],row["topic_name"])]+=seconds
    ended=[session for session in sessions.values() if low<=session["session_end"]<high]
    return {
        "days":dict(focus_days),"subjects":dict(focus_subjects),"topics":dict(focus_topics),
        "sessions":list(sessions.values()),"completed":len(ended),
        "elapsed":sum(s["session_end"]-s["session_start"] for s in ended),
        "unfocused":sum(max(0,s["session_end"]-s["session_start"]-s["all_focus"]) for s in ended),
        "median_elapsed":median(s["session_end"]-s["session_start"] for s in ended) if ended else None,
        "interruptions":sum(s["interruptions"] for s in ended),
    }


def _outcomes(db,low,high,semester,subject):
    rows=db.execute("""SELECT e.topic,e.at_utc,e.coverage FROM topic_event e
        JOIN topic t ON t.id=e.topic JOIN unit u ON u.id=t.unit JOIN subject s ON s.id=u.subject
        WHERE e.coverage IS NOT NULL AND e.at_utc<? AND (? IS NULL OR s.semester=?)
        AND (? IS NULL OR s.id=?) ORDER BY e.at_utc,e.id""",(high,semester,semester,subject,subject))
    return coverage_changes(rows,low)


def _revision(db,first,last,today,zone,semester,subject):
    cycles=db.execute("""WITH graded AS (
        SELECT a.id, lead(a.end_utc) OVER (
            PARTITION BY a.topic ORDER BY a.end_utc,a.id
        ) AS next_end FROM study_session a JOIN outcome o ON o.study_session=a.id
        JOIN subject s ON s.id=a.subject
        WHERE a.topic IS NOT NULL AND a.state='finished' AND o.recall IS NOT NULL
        AND (? IS NULL OR s.semester=?) AND (? IS NULL OR a.subject=?)
    )
    SELECT r.effective_due_date,g.next_end FROM revision_decision r JOIN graded g
        ON r.source_key='session:'||g.id WHERE r.active=1 AND r.effective_due_date BETWEEN ? AND ?""",
        (semester,semester,subject,subject,first.isoformat(),last.isoformat()))
    return revision_consistency(((date.fromisoformat(due),
        datetime.fromtimestamp(end,zone).date() if end is not None else None)
        for due,end in cycles),first,last,today)


def _adherence(db,low,high,now,semester,subject):
    rows=db.execute("""SELECT b.id,b.status,b.end_utc-b.start_utc AS planned,
        coalesce((SELECT sum(f.focused_seconds) FROM study_session a
          JOIN focus_segment f ON f.study_session=a.id
          WHERE a.plan_block=b.id AND a.state='finished'),0) AS focused
        FROM plan_block b JOIN subject s ON s.id=b.subject
        WHERE b.end_utc>=? AND b.end_utc<? AND b.end_utc<=?
        AND b.status IN ('fulfilled','partial','missed','skipped','scheduled')
        AND (? IS NULL OR s.semester=?) AND (? IS NULL OR b.subject=?)
        AND (b.status<>'scheduled' OR EXISTS (
            SELECT 1 FROM plan_member m JOIN study_plan p ON p.id=m.study_plan
            WHERE m.plan_block=b.id AND p.state='current'
        ))""",(low,high,now,semester,semester,subject,subject))
    totals={status:[0,0,0] for status in ("fulfilled","partial","missed","skipped")}
    for row in rows:
        bucket=totals["missed" if row["status"]=="scheduled" else row["status"]]
        bucket[0]+=1
        bucket[1]+=row["planned"]
        bucket[2]+=row["focused"]
    return totals


def read_report(database,first,last,semester=None,subject=None,now=None):
    if first>last or (last-first).days>366:
        raise ValueError("Choose a report date range of up to one year.")
    now=int(time()) if now is None else now
    zone=calendar_zone()
    today=datetime.fromtimestamp(now,zone).date()
    low=local_minute(first,0,zone)*60
    high=local_minute(last+timedelta(days=1),0,zone)*60
    with closing(connect(database)) as db:
        db.execute("BEGIN")
        focus=_focus(db,low,high,first,last,semester,subject,zone)
        coverage=_outcomes(db,low,high,semester,subject)
        reviews=_revision(db,first,last,today,zone,semester,subject)
        attempts=_adherence(db,low,high,now,semester,subject)
        meetings=class_occurrences(db,first,last,semester,include_archived=True,lookup_marks=True)
        attendance=attendance_totals((m for m in meetings if subject is None or m.subject==subject),now)
        names={row["id"]:row["name"] for row in db.execute("SELECT id,name FROM subject")}
    return {"focus":focus,"coverage":coverage,"reviews":reviews,"attempts":attempts,
            "attendance":[(names[key],counts) for key,counts in sorted(attendance.items())]}
