"""Replay topic evidence into a revision projection."""

from contextlib import closing
from datetime import datetime
from pathlib import Path
from time import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..engines.revision import POLICY, attention, step
from ..storage.database import connect


def calendar_zone():
    try:
        name = str(Path("/etc/localtime").resolve()).split("/zoneinfo/", 1)[1]
        return ZoneInfo(name)
    except (IndexError, OSError, ZoneInfoNotFoundError):
        return ZoneInfo("UTC")


def rebuild_topic(db, topic):
    # Suppress the separate coverage transition when one session also graded recall.
    evidence = db.execute("""SELECT 'event:'||e.id AS source,e.at_utc,e.id AS ordinal,
        NULL AS recall,NULL AS confidence,NULL AS difficulty,
        e.coverage='covered' AS covered,e.kind='request_review' AS request
        FROM topic_event e WHERE e.topic=? AND e.kind='request_review'
        AND NOT EXISTS (SELECT 1 FROM outcome o WHERE o.study_session=e.session AND o.recall IS NOT NULL)
        UNION ALL
        SELECT 'session:'||s.id,s.end_utc,s.id,o.recall,o.confidence,o.experienced_difficulty,0,0
        FROM study_session s JOIN outcome o ON o.study_session=s.id
        WHERE s.topic=? AND s.state='finished' AND o.recall IS NOT NULL
        ORDER BY at_utc,source,ordinal""", (topic, topic)).fetchall()
    prior = None
    final_stamp = None
    active = {row["source_key"]: row for row in db.execute(
        "SELECT * FROM revision_decision WHERE topic=? AND active=1", (topic,)
    )}
    retained = set()
    for item in evidence:
        stamp = item["at_utc"]
        decision = step(prior, datetime.fromtimestamp(stamp, calendar_zone()).date(),
                        item["recall"], item["confidence"], item["difficulty"],
                        item["covered"], item["request"])
        if decision is prior:
            continue
        prior = decision
        final_stamp = stamp
        key = item["source"]
        retained.add(key)
        due = decision.due.isoformat()
        old = active.get(key)
        if old and (old["stage"], old["base_due_date"], old["reason"], old["policy_version"]) == (
                decision.stage, due, decision.reason, POLICY):
            continue
        if old:
            db.execute("UPDATE revision_decision SET active=0 WHERE id=?", (old["id"],))
        db.execute("""INSERT INTO revision_decision(topic,decided_utc,source_key,stage,
            base_due_date,effective_due_date,policy_version,reason) VALUES (?,?,?,?,?,?,?,?)""",
            (topic, stamp, key, decision.stage, due, due, POLICY, decision.reason))
    for key in active.keys() - retained:
        db.execute("UPDATE revision_decision SET active=0 WHERE id=?", (active[key]["id"],))
    if prior is None:
        db.execute("DELETE FROM revision_schedule WHERE topic=?", (topic,))
    else:
        db.execute("""INSERT INTO revision_schedule VALUES (?,?,?,?,?,?)
            ON CONFLICT(topic) DO UPDATE SET stage=excluded.stage,due_date=excluded.due_date,
            last_evidence_utc=excluded.last_evidence_utc,reason=excluded.reason,
            policy_version=excluded.policy_version""",
            (topic, prior.stage, prior.due.isoformat(), final_stamp, prior.reason, POLICY))


def request_review(db, topic, key):
    from .syllabus import active_leaf_subject
    active_leaf_subject(db, topic)
    changed = db.execute("""INSERT INTO topic_event(topic,at_utc,kind,command_key)
        VALUES (?,?,'request_review',?) ON CONFLICT(command_key) DO NOTHING""",
        (topic, int(time()), key)).rowcount
    if changed:
        rebuild_topic(db, topic)


def read_revisions(database, semester=None, limit=-1):
    with closing(connect(database)) as db:
        items = db.execute("""SELECT r.topic,r.due_date,r.reason,t.title,s.name,s.id AS subject
            FROM revision_schedule r JOIN topic t ON t.id=r.topic JOIN unit u ON u.id=t.unit
            JOIN subject s ON s.id=u.subject JOIN semester sem ON sem.id=s.semester
            JOIN academic_year y ON y.id=sem.academic_year JOIN course c ON c.id=y.course
            WHERE t.archived=0 AND u.archived=0 AND s.archived=0 AND sem.archived=0 AND c.archived=0
            AND NOT EXISTS (SELECT 1 FROM topic p WHERE p.id=t.parent_topic AND p.archived=1)
            AND NOT EXISTS (SELECT 1 FROM topic n WHERE n.parent_topic=t.id AND n.archived=0)
            AND (? IS NULL OR sem.id=?)
            ORDER BY r.due_date,t.title,r.topic LIMIT ?""", (semester, semester, limit)).fetchall()
        rows = []
        for item in items:
            outcomes = db.execute("""SELECT o.recall,o.confidence,o.experienced_difficulty
                FROM outcome o JOIN study_session s ON s.id=o.study_session
                WHERE s.topic=? AND s.state='finished'
                ORDER BY s.end_utc DESC,s.id DESC LIMIT 3""", (item["topic"],)).fetchall()
            rows.append((dict(item), attention(outcomes)))
        return rows


def backfill(db):
    for row in db.execute("SELECT DISTINCT topic FROM revision_decision WHERE active=1 AND reason='First coverage'").fetchall():
        rebuild_topic(db, row[0])
    topics = db.execute("""SELECT topic FROM topic_event WHERE kind='request_review'
        UNION SELECT s.topic FROM study_session s JOIN outcome o ON o.study_session=s.id
        WHERE s.topic IS NOT NULL AND s.state='finished' AND o.recall IS NOT NULL
        EXCEPT SELECT topic FROM revision_schedule""").fetchall()
    for topic in topics:
        rebuild_topic(db, topic[0])
