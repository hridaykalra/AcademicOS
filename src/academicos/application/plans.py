"""Build and apply local planning proposals against a consistent SQLite snapshot."""

from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json
from math import ceil
from statistics import median
from time import time as clock
from zoneinfo import ZoneInfo

from .revisions import calendar_zone
from .syllabus import _verify_subject, active_leaf_subject
from ..domain.calendar import local_minute as _local
from ..engines.planner import PlanningCancelled, Work, allocate, subtract, union
from ..storage.database import connect


@dataclass(frozen=True)
class Preview:
    semester: int
    revision: int
    as_of: int
    horizon: date
    allocations: tuple
    remaining: tuple
    conflicts: tuple
    retained: tuple


def _date(minute, zone):
    return datetime.fromtimestamp(minute * 60, zone).date()


def save_exam(db, exam, subject, title, day, wall, selected):
    _verify_subject(db, subject)
    day = date.fromisoformat(day).isoformat()
    title = title.strip()
    if not title:
        raise ValueError("Enter an exam title.")
    if selected is not None:
        selected = tuple(dict.fromkeys(selected))
        if not selected:
            raise ValueError("Choose at least one leaf for a selected scope.")
        for topic in selected:
            if active_leaf_subject(db, topic) != subject:
                raise ValueError("Exam scope must belong to the selected subject.")
    params = (subject, title, day, wall, str(calendar_zone()),
              "whole" if selected is None else "selected")
    if exam is None:
        exam = db.execute("""INSERT INTO exam(subject,title,exam_date,wall_min,zone,scope_mode)
            VALUES (?,?,?,?,?,?)""", params).lastrowid
    else:
        if db.execute("""UPDATE exam SET subject=?,title=?,exam_date=?,wall_min=?,zone=?,
            scope_mode=? WHERE id=? AND archived=0""", (*params, exam)).rowcount != 1:
            raise ValueError("The exam is no longer available.")
        db.execute("DELETE FROM exam_topic WHERE exam=?", (exam,))
    if selected is not None:
        db.executemany("INSERT INTO exam_topic VALUES (?,?)", [(exam, topic) for topic in selected])
    return exam


def archive_exam(db, exam):
    db.execute("UPDATE exam SET archived=1 WHERE id=?", (exam,))


def save_availability(db, semester, key, weekday, day, begin, end, kind):
    if not 0 <= begin < end <= 1440:
        raise ValueError("The availability end must follow its start.")
    if kind == "weekly":
        values = (semester, weekday, begin, end)
        if key is None:
            db.execute("INSERT INTO availability(semester,weekday,start_min,end_min) VALUES (?,?,?,?)",
                       values)
        else:
            db.execute("UPDATE availability SET semester=?,weekday=?,start_min=?,end_min=? WHERE id=?",
                       (*values, key))
    else:
        values = (semester, date.fromisoformat(day).isoformat(), begin, end, kind)
        if key is None:
            db.execute("""INSERT INTO calendar_exception(semester,local_date,start_min,end_min,kind)
                VALUES (?,?,?,?,?)""", values)
        else:
            db.execute("""UPDATE calendar_exception SET semester=?,local_date=?,start_min=?,end_min=?,
                kind=? WHERE id=?""", (*values, key))


def remove_availability(db, key, kind):
    table = "availability" if kind == "weekly" else "calendar_exception"
    db.execute(f"DELETE FROM {table} WHERE id=?", (key,))


def _windows(db, semester, first, last, start, zone):
    weekly = db.execute("SELECT * FROM availability WHERE semester=?", (semester,)).fetchall()
    exception = db.execute("""SELECT * FROM calendar_exception WHERE semester=?
        AND local_date BETWEEN ? AND ?""", (semester, first.isoformat(), last.isoformat())).fetchall()
    free, busy = [], []
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        for row in weekly:
            if row["weekday"] == day.isoweekday():
                free.append((_local(day, row["start_min"], zone), _local(day, row["end_min"], zone)))
    for row in exception:
        day = date.fromisoformat(row["local_date"])
        window = (_local(day, row["start_min"], zone), _local(day, row["end_min"], zone))
        (free if row["kind"] == "add_free" else busy).append(window)
    return subtract(union((max(a, start), b) for a, b in free), busy)


def _exams(db, semester):
    return db.execute("""SELECT e.*,s.name AS subject_name FROM exam e JOIN subject s
        ON e.subject=s.id WHERE s.semester=? AND s.archived=0 AND e.archived=0
        ORDER BY e.exam_date,e.wall_min,e.id""", (semester,)).fetchall()


def _active_leaves(db, semester):
    return db.execute("""SELECT t.*, u.position AS unit_position,s.id AS subject,
        coalesce((SELECT coverage FROM topic_event v WHERE v.topic=t.id AND v.coverage IS NOT NULL
            ORDER BY v.at_utc DESC,v.id DESC LIMIT 1),'pending') AS coverage,
        r.due_date,r.last_evidence_utc,r.reason
        FROM topic t JOIN unit u ON u.id=t.unit JOIN subject s ON s.id=u.subject
        LEFT JOIN revision_schedule r ON r.topic=t.id
        WHERE s.semester=? AND s.archived=0 AND u.archived=0 AND t.archived=0
        AND NOT EXISTS (SELECT 1 FROM topic x WHERE x.parent_topic=t.id AND x.archived=0)
        AND NOT EXISTS (SELECT 1 FROM topic p WHERE p.id=t.parent_topic AND p.archived=1)
        ORDER BY u.position,t.position,t.id""", (semester,)).fetchall()


def _work(db, semester, exams, today, as_of, horizon, zone):
    scopes = {}
    for row in db.execute("""SELECT x.exam,x.topic FROM exam_topic x JOIN exam e ON e.id=x.exam
        JOIN subject s ON s.id=e.subject WHERE s.semester=?""", (semester,)):
        scopes.setdefault(row["exam"], set()).add(row["topic"])
    histories = db.execute("""SELECT a.topic,a.subject,a.end_utc,
        coalesce(sum(f.focused_seconds),0) AS focused FROM study_session a
        JOIN subject s ON a.subject=s.id LEFT JOIN focus_segment f ON f.study_session=a.id
        WHERE s.semester=? AND a.state='finished' AND a.purpose='learn' AND a.topic IS NOT NULL
        GROUP BY a.id ORDER BY a.end_utc DESC,a.id DESC""", (semester,)).fetchall()
    study = {}
    for row in histories:
        study.setdefault(row["topic"], []).append(row)
    reopens = {row[0]: row[1] for row in db.execute("""SELECT e.topic,max(e.at_utc)
        FROM topic_event e JOIN topic t ON e.topic=t.id JOIN unit u ON t.unit=u.id
        JOIN subject s ON s.id=u.subject WHERE s.semester=? AND e.coverage='pending'
        GROUP BY e.topic""", (semester,))}
    leaves = _active_leaves(db, semester)
    typical = {}
    for topic in sorted(leaves, key=lambda t: study[t["id"]][0]["end_utc"]
                        if t["id"] in study else 0, reverse=True):
        if topic["coverage"] == "covered" and topic["id"] in study:
            totals = typical.setdefault(topic["subject"], [])
            if len(totals) < 10:
                totals.append(sum(row["focused"] for row in study[topic["id"]]) / 60)
    friction = {row[0]: row[1] for row in db.execute("""SELECT b.topic,count(*) FROM plan_block b
        JOIN subject s ON b.subject=s.id WHERE s.semester=?
        AND b.status IN ('missed','skipped') AND b.start_utc>=? GROUP BY b.topic""",
        (semester, as_of - 14 * 86400))}
    candidates = []
    issues = []
    for exam in exams:
        if exam["scope_mode"] == "selected" and not any(
            t["id"] in scopes.get(exam["id"], set()) and t["subject"] == exam["subject"]
            for t in leaves
        ):
            issues.append(f"{exam['title']} has no active topics in its selected scope.")
    for index, row in enumerate(leaves):
        subject, topic = row["subject"], row["id"]
        matches, blocked = [], []
        for exam in exams:
            if exam["subject"] != subject:
                continue
            day = date.fromisoformat(exam["exam_date"])
            exam_zone = ZoneInfo(exam["zone"])
            cutoff = _local(day, exam["wall_min"] or 0, exam_zone)
            if exam["wall_min"] is None:
                blocked.append((cutoff, _local(day + timedelta(days=1), 0, exam_zone)))
            if cutoff * 60 > as_of and (
                    exam["scope_mode"] == "whole" or topic in scopes.get(exam["id"], ())):
                matches.append((cutoff, exam["id"]))
        cutoff, exam_id = min(matches) if matches else (None, None)
        difficulty = row["difficulty"] or 1
        common = dict(topic=topic, subject=subject, title=row["title"], order=index,
                      cutoff=cutoff, exam=exam_id, importance=row["importance"] or 2,
                      difficulty=difficulty, excluded=tuple(blocked))
        if row["coverage"] != "covered":
            totals = typical.get(subject, [])
            baseline = median(totals) if len(totals) >= 3 else 45
            estimate = row["estimate_min"] or ceil(baseline * (1, 1.25, 1.5)[difficulty - 1] / 5) * 5
            minutes = sum(item["focused"] for item in study.get(topic, ())
                          if item["end_utc"] >= reopens.get(topic, 0)) // 60
            candidates.append(Work(**common, purpose="learn", demand=max(10, estimate - minutes),
                                   attention=friction.get(topic, 0) >= 2))
        if row["due_date"]:
            due = date.fromisoformat(row["due_date"])
            if cutoff is not None and row["reason"] != "Requested review":
                last = datetime.fromtimestamp(row["last_evidence_utc"], zone).date()
                due = min(due, max(last + timedelta(days=1), _date(cutoff, zone) - timedelta(days=1)))
            if due <= horizon:
                again = row["reason"].startswith("Latest recall: Again")
                candidates.append(Work(**common, purpose="review",
                    demand=15 if difficulty == 3 or again else 10, eligible=_local(due, 0, zone),
                    attention=again or friction.get(topic, 0) >= 2 or row["reason"] == "Requested review",
                    overdue=due < today))
    return candidates, issues


def make_preview(database, semester, preferred=25, now=None, *, cancelled=None):
    if cancelled is not None and cancelled():
        raise PlanningCancelled("Plan preview cancelled.")
    now = int(clock()) if now is None else now
    if not 10 <= preferred <= 90 or preferred % 5:
        raise ValueError("Choose a session length of 10–90 minutes in steps of five.")
    with closing(connect(database)) as db:
        db.execute("BEGIN")
        sem = db.execute("""SELECT t.* FROM semester t JOIN academic_year y ON y.id=t.academic_year
            JOIN course c ON c.id=y.course WHERE t.id=? AND t.archived=0 AND c.archived=0""",
            (semester,)).fetchone()
        if sem is None:
            raise ValueError("Choose an active teaching period in Workspace.")
        revision = db.execute("SELECT data_revision FROM profile_state").fetchone()[0]
        zone = calendar_zone()
        today = datetime.fromtimestamp(now, zone).date()
        first = max(today, date.fromisoformat(sem["from_date"]))
        last = min(today + timedelta(days=13), date.fromisoformat(sem["to_date"]))
        start = now // 60 + 1
        free = _windows(db, semester, first, last, start, zone) if first <= last else []
        exams = _exams(db, semester)
        busy = []
        other_exams = db.execute("""SELECT e.* FROM exam e JOIN subject s ON s.id=e.subject
            JOIN semester t ON s.semester=t.id JOIN academic_year y ON y.id=t.academic_year
            JOIN course c ON c.id=y.course WHERE e.archived=0 AND s.archived=0 AND t.archived=0
            AND c.archived=0 AND e.wall_min IS NOT NULL""")
        for exam in other_exams:
            cutoff = _local(date.fromisoformat(exam["exam_date"]), exam["wall_min"],
                            ZoneInfo(exam["zone"]))
            busy.append((cutoff, cutoff + 120))
        from .timetable import class_occurrences
        busy.extend((meeting.start // 60, meeting.end // 60)
                    for meeting in class_occurrences(db, first - timedelta(days=1), last + timedelta(days=1))
                    if not meeting.cancelled)
        free = subtract(free, busy)
        candidates, issues = _work(db, semester, exams, today, now, last, zone)
        if cancelled is not None and cancelled():
            raise PlanningCancelled("Plan preview cancelled.")
        by_key = {(w.topic, w.purpose): w for w in candidates}
        blocks = db.execute("""SELECT b.*,p.semester FROM plan_block b JOIN plan_member m
            ON m.plan_block=b.id JOIN study_plan p ON p.id=m.study_plan
            WHERE p.state='current' AND b.status IN ('scheduled','started') AND b.end_utc>?
            ORDER BY b.start_utc,b.id""", (now,)).fetchall()
        pins, conflicts, fixed, retained = [], [], [], []
        for b in blocks:
            a, end = b["start_utc"] // 60, b["end_utc"] // 60
            if b["semester"] != semester or b["status"] == "started":
                fixed.append((a, end))
            elif b["pinned"]:
                retained.append(b["id"])
                work = by_key.get((b["topic"], b["purpose"]))
                if (not any(x <= a and end <= y for x, y in free)
                        or work is None or a < work.eligible
                        or (work.cutoff is not None and end > work.cutoff)
                        or any(a < y and end > x for x, y in work.excluded)):
                    conflicts.append(f"Pinned block {b['id']} falls outside the feasible plan.")
                else:
                    pins.append((b["topic"], b["purpose"], b["subject"], a, end))
                fixed.append((a, end))
        allocations, remaining = allocate(subtract(free, fixed), candidates, preferred,
                                          lambda minute: _date(minute, zone), pins,
                                          _local(last + timedelta(days=1), 0, zone),
                                          cancelled=cancelled)
        return Preview(semester, revision, now, last, allocations, remaining,
                       tuple(conflicts + issues), tuple(retained))


def expire_blocks(db, now):
    return db.execute("""UPDATE plan_block SET status='missed' WHERE status='scheduled'
        AND end_utc<=? AND id IN (SELECT m.plan_block FROM plan_member m
            JOIN study_plan p ON p.id=m.study_plan WHERE p.state='current')""", (now,)).rowcount


def apply_preview(db, preview, key, now=None):
    result = db.execute("SELECT result_id FROM command_receipt WHERE command_key=?", (key,)).fetchone()
    if result:
        return result[0]
    now = int(clock()) if now is None else now
    revision = db.execute("SELECT data_revision FROM profile_state").fetchone()[0]
    if revision != preview.revision or any(block.start * 60 <= now for block in preview.allocations):
        raise ValueError("The preview is stale. Generate a fresh plan.")
    if preview.conflicts:
        raise ValueError("Resolve the preview conflicts before applying it.")
    expire_blocks(db, now)
    prior = db.execute("SELECT id FROM study_plan WHERE semester=? AND state='current'",
                       (preview.semester,)).fetchone()
    reusable = {}
    retained = []
    old = []
    if prior:
        old = db.execute("""SELECT b.* FROM plan_member m JOIN plan_block b ON b.id=m.plan_block
                           WHERE m.study_plan=?""", (prior[0],)).fetchall()
        for row in old:
            if row["status"] != "scheduled" or row["pinned"]:
                if row["status"] != "superseded":
                    retained.append(row["id"])
            else:
                reusable[(row["topic"], row["purpose"], row["start_utc"], row["end_utc"])] = row
        db.execute("UPDATE study_plan SET state='superseded' WHERE id=?", (prior[0],))
    new = db.execute("""INSERT INTO study_plan(semester,made_utc,as_of_utc,horizon_end_date,
        input_revision,algorithm_version,state,cause) VALUES (?,?,?,?,?,1,'current','preview')""",
        (preview.semester, now, preview.as_of, preview.horizon.isoformat(), revision)).lastrowid
    for block in preview.allocations:
        w = block.work
        match = reusable.pop((w.topic, w.purpose, block.start * 60, block.end * 60), None)
        if match is not None and match["due_exam"] == w.exam:
            retained.append(match["id"])
            continue
        if match is not None:
            reusable[(match["topic"], match["purpose"], match["start_utc"], match["end_utc"])] = match
        previous = next((r["id"] for r in reusable.values()
                         if r["topic"] == w.topic and r["purpose"] == w.purpose), None)
        key_id = db.execute("""INSERT INTO plan_block(subject,topic,start_utc,end_utc,purpose,status,
            reason_json,supersedes_block,due_exam) VALUES (?,?,?,?,?,'scheduled',?,?,?)""",
            (w.subject, w.topic, block.start * 60, block.end * 60, w.purpose,
             json.dumps(block.reason), previous, w.exam)).lastrowid
        retained.append(key_id)
    db.executemany("UPDATE plan_block SET status='superseded' WHERE id=?",
                   [(row["id"],) for row in reusable.values()])
    db.executemany("INSERT INTO plan_member VALUES (?,?)", [(new, block) for block in retained])
    db.execute("INSERT INTO command_receipt VALUES (?,'apply_plan',?,?)", (key, new, now))
    return new


def edit_block(db, block, action, now, start=None):
    row = db.execute("""SELECT b.* FROM plan_block b JOIN plan_member m ON m.plan_block=b.id
        JOIN study_plan p ON p.id=m.study_plan WHERE b.id=? AND p.state='current'
        AND b.status='scheduled' AND b.end_utc>?""", (block, now)).fetchone()
    if row is None:
        raise ValueError("The block is no longer editable.")
    if action == "skip":
        db.execute("UPDATE plan_block SET status='skipped' WHERE id=?", (block,))
    elif action == "pin":
        db.execute("UPDATE plan_block SET pinned=1-pinned WHERE id=?", (block,))
    elif action == "move":
        end = start + row["end_utc"] - row["start_utc"]
        if start < now or db.execute("""SELECT 1 FROM plan_block b JOIN plan_member m
            ON m.plan_block=b.id JOIN study_plan p ON p.id=m.study_plan WHERE p.state='current'
            AND b.id<>? AND b.status IN ('scheduled','started') AND b.start_utc<? AND b.end_utc>?""",
            (block, end, start)).fetchone():
            raise ValueError("Choose a future time without another plan block.")
        replacement = db.execute("""INSERT INTO plan_block(subject,topic,start_utc,end_utc,purpose,
            pinned,status,reason_json,supersedes_block,due_exam)
            VALUES (?,?,?,?,?,1,'scheduled',?,?,?)""", (
                row["subject"], row["topic"], start, end, row["purpose"],
                json.dumps("Moved and pinned"), block, row["due_exam"],
            )).lastrowid
        db.execute("""INSERT INTO plan_member SELECT p.id,? FROM plan_member m
            JOIN study_plan p ON p.id=m.study_plan WHERE p.state='current' AND m.plan_block=?""",
            (replacement, block))
        db.execute("UPDATE plan_block SET status='superseded' WHERE id=?", (block,))


def read_plan(database):
    with closing(connect(database)) as db:
        row = db.execute("SELECT value_json FROM setting WHERE key='active_semester'").fetchone()
        semester = json.loads(row[0]) if row else None
        return (
            semester,
            [dict(r) for r in db.execute("""SELECT id,name FROM subject
                WHERE semester=? AND archived=0 ORDER BY name,id""", (semester,))],
            [dict(r) for r in _active_leaves(db, semester)],
            [dict(r) | {"topics": [topic[0] for topic in db.execute(
                "SELECT topic FROM exam_topic WHERE exam=?", (r["id"],)
            )]} for r in _exams(db, semester)],
            [dict(r) | {"kind": "weekly"} for r in db.execute(
                "SELECT * FROM availability WHERE semester=? ORDER BY weekday,start_min", (semester,)
            )] + [dict(r) for r in db.execute("""SELECT * FROM calendar_exception WHERE semester=?
                ORDER BY local_date,start_min""", (semester,))],
            [dict(r) for r in db.execute("""SELECT b.*,s.name AS subject_name,t.title FROM plan_block b
                JOIN plan_member m ON m.plan_block=b.id JOIN study_plan p ON p.id=m.study_plan
                JOIN subject s ON s.id=b.subject LEFT JOIN topic t ON t.id=b.topic
                WHERE p.state='current' AND p.semester=? AND b.status<>'superseded'
                AND s.archived=0 ORDER BY b.start_utc,b.id""", (semester,))],
        )


def next_block_expiry(database):
    with closing(connect(database)) as db:
        return db.execute("""SELECT min(b.end_utc) FROM plan_block b
            JOIN plan_member m ON b.id=m.plan_block JOIN study_plan p ON m.study_plan=p.id
            WHERE p.state='current' AND b.status='scheduled'""").fetchone()[0]


def next_study_block(database, semester):
    with closing(connect(database)) as db:
        row = db.execute("""SELECT b.*,s.name AS subject_name,t.title FROM plan_block b
            JOIN plan_member m ON m.plan_block=b.id JOIN study_plan p ON p.id=m.study_plan
            JOIN subject s ON s.id=b.subject LEFT JOIN topic t ON t.id=b.topic
            WHERE p.state='current' AND p.semester=? AND b.status='scheduled'
            AND s.archived=0 ORDER BY b.start_utc,b.id LIMIT 1""", (semester,)).fetchone()
        return dict(row) if row else None


def save_study_window(db, semester, start, end, daily):
    """Add a first recurring study window without replacing other commitments."""
    if db.execute("SELECT 1 FROM availability WHERE semester=?", (semester,)).fetchone():
        raise ValueError("This workspace already has study hours. Edit them from Study hours.")
    for weekday in range(1,8 if daily else 6):
        save_availability(db,semester,None,weekday,"",start,end,"weekly")
