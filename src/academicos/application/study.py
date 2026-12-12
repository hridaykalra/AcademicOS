"""Durable FocusForge commands and queries."""

from contextlib import closing
from dataclasses import dataclass
import json
from time import monotonic, time

from .revisions import calendar_zone, rebuild_topic
from .syllabus import _verify_subject, set_coverage, workspace_subjects
from ..storage.database import connect


@dataclass(frozen=True)
class Sample:
    wall: int
    monotonic: float

    @classmethod
    def now(cls):
        return cls(int(time()), monotonic())


def _active(db):
    return db.execute("""SELECT * FROM study_session
        WHERE state IN ('running','paused')""").fetchone()


def _require(db, session, *states):
    row = db.execute("SELECT * FROM study_session WHERE id=?", (session,)).fetchone()
    if row is None or row["state"] not in states:
        raise ValueError("This session is no longer in the expected state.")
    return row


def _receipt(db, key, kind):
    result = db.execute("SELECT kind,result_id FROM command_receipt WHERE command_key=?",
                        (key,)).fetchone()
    if result and result["kind"] != kind:
        raise ValueError("The command is already recorded for another action.")
    return result["result_id"] if result else None


def start(db, subject, topic, goal, purpose, sample, key, plan_block=None):
    existing = _receipt(db, key, "start_study")
    if existing is not None:
        return existing
    if _active(db):
        raise ValueError("Finish the current session before starting another.")
    _verify_subject(db, subject)
    latest = db.execute("SELECT max(end_utc) FROM study_session WHERE state='finished'").fetchone()[0]
    if latest is not None and sample.wall < latest:
        raise ValueError("The system clock is earlier than existing study history.")
    if topic is not None and not db.execute("""SELECT 1 FROM topic t
        JOIN unit u ON t.unit=u.id WHERE t.id=? AND u.subject=? AND u.archived=0
        AND t.archived=0 AND NOT EXISTS (SELECT 1 FROM topic p
            WHERE p.id=t.parent_topic AND p.archived=1)
        AND NOT EXISTS (SELECT 1 FROM topic c WHERE c.parent_topic=t.id AND c.archived=0)
    """, (topic, subject)).fetchone():
        raise ValueError("Choose an active leaf from the selected subject.")
    if plan_block is not None:
        block = db.execute("""SELECT b.* FROM plan_block b JOIN plan_member m ON m.plan_block=b.id
            JOIN study_plan p ON p.id=m.study_plan WHERE b.id=? AND p.state='current'
            AND b.status='scheduled' AND b.end_utc>?""", (plan_block, sample.wall)).fetchone()
        if block is None or (block["subject"], block["topic"], block["purpose"]) != (
                subject, topic, purpose):
            raise ValueError("This planned block changed. Refresh the plan first.")
        db.execute("UPDATE plan_block SET status='started' WHERE id=?", (plan_block,))
    session = db.execute("""INSERT INTO study_session
        (subject,topic,start_utc,state,purpose,goal,last_checkpoint_utc,zone,plan_block)
        VALUES (?,?,?,'running',?,?,?,?,?)""",
        (subject, topic, sample.wall, purpose, goal.strip(), sample.wall,
         str(calendar_zone()), plan_block)).lastrowid
    db.execute("INSERT INTO focus_segment(study_session,start_utc,focused_seconds) VALUES (?,?,0)",
               (session, sample.wall))
    db.execute("INSERT INTO command_receipt VALUES (?,'start_study',?,?)",
               (key, session, sample.wall))
    return session


def checkpoint(db, session, before, now, pause=False, interruption=None):
    row = _require(db, session, "running")
    if row["last_checkpoint_utc"] != before.wall:
        raise ValueError("The timer checkpoint changed. Reload the session.")
    elapsed = now.monotonic - before.monotonic
    wall_delta = now.wall - before.wall
    reliable = 0 <= elapsed <= 30 and wall_delta >= 0 and abs(wall_delta - elapsed) <= 5
    end = now.wall if reliable else before.wall
    # The caller preserves subsecond remainder in each successful anchor.
    segment = db.execute("""SELECT start_utc,focused_seconds FROM focus_segment
        WHERE study_session=? AND end_utc IS NULL""", (session,)).fetchone()
    seconds = min(int(elapsed), max(0, end - segment[0] - segment[1])) if reliable else 0
    close = pause or not reliable
    db.execute("""UPDATE focus_segment SET focused_seconds=focused_seconds+?, end_utc=?
        WHERE study_session=? AND end_utc IS NULL""", (seconds, end if close else None, session))
    db.execute("UPDATE study_session SET last_checkpoint_utc=?, state=? WHERE id=?",
               (end, "paused" if close else "running", session))
    if interruption is not None or not reliable:
        db.execute("INSERT INTO interruption(study_session,at_utc,reason) VALUES (?,?,?)",
                   (session, end, interruption or "Clock or suspend gap"))
    return close


def recover(db):
    row = _active(db)
    if row and row["state"] == "running":
        end = row["last_checkpoint_utc"]
        db.execute("UPDATE focus_segment SET end_utc=? WHERE study_session=? AND end_utc IS NULL",
                   (end, row["id"]))
        db.execute("UPDATE study_session SET state='paused' WHERE id=?", (row["id"],))
        db.execute("INSERT INTO interruption(study_session,at_utc,reason) VALUES (?,?,'Restart')",
                   (row["id"], end))


def resume(db, session, sample):
    row = _require(db, session, "paused")
    if sample.wall < row["last_checkpoint_utc"]:
        raise ValueError("The system clock is earlier than the last checkpoint.")
    db.execute("INSERT INTO focus_segment(study_session,start_utc,focused_seconds) VALUES (?,?,0)",
               (session, sample.wall))
    db.execute("UPDATE study_session SET state='running',last_checkpoint_utc=? WHERE id=?",
               (sample.wall, session))


def finish(db, session, before, now, recall, confidence, difficulty, accomplishment,
           covered, key, discarded=False):
    existing = _receipt(db, key, "finish_study")
    if existing is not None:
        return existing
    row = _require(db, session, "paused", "running")
    if row["state"] == "running":
        checkpoint(db, session, before, now, pause=True)
    current = _require(db, session, "paused")
    endpoint = max(current["last_checkpoint_utc"], now.wall)
    db.execute("UPDATE study_session SET state=?,end_utc=?,accomplishment=? WHERE id=?",
               ("discarded" if discarded else "finished", endpoint, accomplishment, session))
    if not discarded:
        if any(value is not None for value in (recall, confidence, difficulty)):
            db.execute("""INSERT INTO outcome(study_session,recall,confidence,experienced_difficulty)
                VALUES (?,?,?,?)""", (session, recall, confidence, difficulty))
        if covered and row["topic"] is not None:
            set_coverage(db, row["topic"], "covered", key + ":coverage", endpoint, session)
        elif row["topic"] is not None and recall:
            rebuild_topic(db, row["topic"])
    if row["plan_block"] is not None:
        reconcile_block(db, row["plan_block"], endpoint)
    db.execute("INSERT INTO command_receipt VALUES (?,'finish_study',?,?)",
               (key, session, endpoint))
    return session


def current_focus(database, semester=None):
    """Return the open session summary, optionally scoped to a workspace."""
    with closing(connect(database)) as db:
        row = db.execute("""SELECT a.state,a.plan_block,s.name AS subject_name,t.title AS topic_title
            FROM study_session a JOIN subject s ON s.id=a.subject
            LEFT JOIN topic t ON t.id=a.topic
            WHERE (? IS NULL OR s.semester=?) AND a.state IN ('running','paused')""",
            (semester, semester)).fetchone()
        return dict(row) if row else None


def read_study(database, *, active_only=False):
    with closing(connect(database)) as db:
        subjects = workspace_subjects(db, active_only)
        leaves = [tuple(r) for r in db.execute("""SELECT u.subject,t.id,t.title FROM topic t
            JOIN unit u ON u.id=t.unit WHERE u.archived=0 AND t.archived=0
            AND NOT EXISTS (SELECT 1 FROM topic p WHERE p.id=t.parent_topic AND p.archived=1)
            AND NOT EXISTS (SELECT 1 FROM topic c WHERE c.parent_topic=t.id AND c.archived=0)
            ORDER BY u.position,t.position,t.id""")]
        sessions = [dict(r) for r in db.execute("""SELECT s.*, subject.name AS subject_name, subject.semester AS workspace,
            semester.name AS workspace_name,t.title AS topic_title, o.recall, o.confidence, o.experienced_difficulty,
            coalesce((SELECT sum(focused_seconds) FROM focus_segment f WHERE f.study_session=s.id),0)
                AS focused
            FROM study_session s JOIN subject ON subject.id=s.subject
            JOIN semester ON semester.id=subject.semester
            LEFT JOIN topic t ON t.id=s.topic LEFT JOIN outcome o ON o.study_session=s.id
            WHERE s.state <> 'discarded' AND (?=0 OR s.state IN ('paused','running')
                OR subject.semester=(SELECT json_extract(value_json,'$') FROM setting
                                     WHERE key='active_semester'))
            ORDER BY s.state IN ('paused','running') DESC, s.start_utc DESC,s.id DESC LIMIT 51""", (active_only,))]
        return subjects, leaves, sessions


def correct_focus(db, session, seconds, reason, sample):
    _require(db, session, "finished")
    segments = db.execute("""SELECT * FROM focus_segment
        WHERE study_session=? ORDER BY start_utc,id""", (session,)).fetchall()
    if not reason.strip() or not 0 <= seconds <= sum(
        max(s["end_utc"] - s["start_utc"], s["focused_seconds"]) for s in segments
    ):
        raise ValueError("Enter a reason and a duration within the recorded study intervals.")
    before = [s["focused_seconds"] for s in segments]
    after = before.copy()
    difference = seconds - sum(before)
    for index in reversed(range(len(segments))):
        segment = segments[index]
        room = max(segment["end_utc"] - segment["start_utc"] - after[index], 0)
        delta = min(difference, room) if difference >= 0 else max(difference, -after[index])
        after[index] += delta
        difference -= delta
        if not difference:
            break
    db.executemany("UPDATE focus_segment SET focused_seconds=? WHERE id=?",
                   [(total, segment["id"]) for total, segment in zip(after, segments)])
    db.execute("""INSERT INTO session_edit(study_session,edited_utc,reason,before_json,after_json)
        VALUES (?,?,?,?,?)""", (session, sample.wall, reason, json.dumps(before), json.dumps(after)))
    block = db.execute("SELECT plan_block FROM study_session WHERE id=?", (session,)).fetchone()[0]
    if block is not None:
        reconcile_block(db, block, sample.wall)


def correct_outcome(db, session, recall, confidence, difficulty, reason, sample):
    row = _require(db, session, "finished")
    if not reason.strip():
        raise ValueError("Enter a reason for the correction.")
    previous = db.execute("SELECT recall,confidence,experienced_difficulty FROM outcome "
                          "WHERE study_session=?", (session,)).fetchone()
    db.execute("""INSERT INTO outcome(study_session,recall,confidence,experienced_difficulty)
        VALUES (?,?,?,?) ON CONFLICT(study_session) DO UPDATE SET recall=excluded.recall,
        confidence=excluded.confidence,experienced_difficulty=excluded.experienced_difficulty""",
        (session, recall, confidence, difficulty))
    db.execute("""INSERT INTO session_edit(study_session,edited_utc,reason,before_json,after_json)
        VALUES (?,?,?,?,?)""", (session, sample.wall, reason,
        json.dumps(tuple(previous) if previous else None), json.dumps((recall, confidence, difficulty))))
    if row["topic"] is not None:
        rebuild_topic(db, row["topic"])


def reconcile_block(db, block, now):
    row = db.execute("SELECT * FROM plan_block WHERE id=?", (block,)).fetchone()
    focused = db.execute("""SELECT coalesce(sum(f.focused_seconds),0) FROM focus_segment f
        JOIN study_session s ON s.id=f.study_session
        WHERE s.plan_block=? AND s.state='finished'""", (block,)).fetchone()[0]
    covered = db.execute("""SELECT 1 FROM topic_event e JOIN study_session s ON e.session=s.id
        WHERE s.plan_block=? AND s.state='finished' AND e.coverage='covered'""",
        (block,)).fetchone()
    if focused >= row["end_utc"] - row["start_utc"] or (covered and row["purpose"] == "learn"):
        status = "fulfilled"
    elif focused or db.execute("""SELECT 1 FROM study_session WHERE plan_block=?
            AND state='finished'""", (block,)).fetchone():
        status = "partial"
    else:
        status = "scheduled" if now < row["end_utc"] else "missed"
    db.execute("UPDATE plan_block SET status=? WHERE id=?", (status, block))
