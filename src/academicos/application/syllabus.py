"""Syllabus queries and commands under the workspace transaction owner."""

from contextlib import closing
from time import time

from ..domain.outline import parse_outline
from ..storage.database import connect


ACTIVE_SUBJECTS = """
    FROM subject AS s JOIN semester AS t ON s.semester = t.id
    JOIN academic_year AS y ON t.academic_year = y.id JOIN course AS c ON y.course = c.id
    WHERE s.archived = 0 AND t.archived = 0 AND c.archived = 0
"""


def read_syllabus(database, subject=None):
    with closing(connect(database)) as db:
        subjects = [tuple(row) for row in db.execute(
            "SELECT s.id, s.name, t.name " + ACTIVE_SUBJECTS + " ORDER BY t.name, s.name, s.id"
        )]
        if subjects and subject not in {item[0] for item in subjects}:
            subject = subjects[0][0]
        if not subjects:
            subject = None
        units = [tuple(row) for row in db.execute(
            """SELECT id, title FROM unit WHERE subject = ? AND archived = 0
            ORDER BY position, id""", (subject,)
        )]
        topics = [tuple(row) for row in db.execute(
            """SELECT t.id, t.unit, t.parent_topic, t.title,
            coalesce((SELECT coverage FROM topic_event
                WHERE topic = t.id AND coverage IS NOT NULL ORDER BY at_utc DESC, id DESC LIMIT 1),
                'pending')
            FROM topic t JOIN unit u ON t.unit = u.id
            WHERE u.subject = ? AND u.archived = 0 AND t.archived = 0 AND (
                t.parent_topic IS NULL OR EXISTS (
                    SELECT 1 FROM topic p WHERE p.id = t.parent_topic AND p.archived = 0
                )
            )
            ORDER BY t.parent_topic IS NOT NULL, t.position, t.id""", (subject,)
        )]
        return subjects, subject, units, topics


def _verify_subject(db, subject):
    if not db.execute("SELECT s.id " + ACTIVE_SUBJECTS + " AND s.id = ?", (subject,)).fetchone():
        raise ValueError("Choose an active subject.")


def accept_outline(db, subject, text, command_key):
    receipt = db.execute("SELECT result_id FROM command_receipt WHERE command_key = ?",
                         (command_key,)).fetchone()
    if receipt:
        return receipt[0]
    _verify_subject(db, subject)
    rows = parse_outline(text)
    now = int(time())
    position = db.execute("SELECT coalesce(max(position), -1) FROM unit WHERE subject = ?",
                          (subject,)).fetchone()[0]
    unit = parent = None
    for index, row in enumerate(rows):
        if row.depth == 0:
            position += 1
            unit = db.execute("INSERT INTO unit(subject, title, position) VALUES (?, ?, ?)",
                              (subject, row.title, position)).lastrowid
        else:
            topic = db.execute("""INSERT INTO topic(unit, parent_topic, title, position)
                VALUES (?, ?, ?, ?)""",
                (unit, parent if row.depth == 2 else None, row.title, index)).lastrowid
            if row.depth == 1:
                parent = topic
    db.execute("INSERT INTO command_receipt VALUES (?, 'accept_outline', ?, ?)",
               (command_key, len(rows), now))
    return len(rows)


def set_coverage(db, topic, coverage, command_key):
    if coverage not in ("pending", "active", "covered"):
        raise ValueError("Select a valid coverage state.")
    if db.execute("SELECT 1 FROM topic_event WHERE command_key = ?", (command_key,)).fetchone():
        return
    leaf = db.execute("""SELECT u.subject FROM topic t JOIN unit u ON t.unit = u.id
        WHERE t.id = ? AND t.archived = 0 AND u.archived = 0 AND NOT EXISTS (
            SELECT 1 FROM topic child WHERE child.parent_topic = t.id AND child.archived = 0
        )""", (topic,)).fetchone()
    if leaf is None:
        raise ValueError("Coverage can be recorded on an active syllabus leaf.")
    _verify_subject(db, leaf[0])
    db.execute("""INSERT INTO topic_event(topic, at_utc, kind, coverage, command_key)
        VALUES (?, ?, 'coverage', ?, ?)""", (topic, int(time()), coverage, command_key))


def topic_history(database, topic):
    with closing(connect(database)) as db:
        return [tuple(row) for row in db.execute(
            """SELECT at_utc, coverage FROM topic_event
            WHERE topic = ? AND coverage IS NOT NULL ORDER BY at_utc DESC, id DESC LIMIT 100""",
            (topic,),
        )]
