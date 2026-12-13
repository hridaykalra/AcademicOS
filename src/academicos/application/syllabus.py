"""Syllabus queries and commands under the workspace transaction owner."""

from contextlib import closing
from difflib import SequenceMatcher
from time import time

from ..domain.outline import parse_outline
from ..storage.database import connect


ACTIVE_SUBJECTS = """
    FROM subject AS s JOIN semester AS t ON s.semester = t.id
    JOIN academic_year AS y ON t.academic_year = y.id JOIN course AS c ON y.course = c.id
    WHERE s.archived = 0 AND t.archived = 0 AND c.archived = 0
"""


def workspace_subjects(db, active_only=False):
    scope = "" if not active_only else """AND t.id=(
        SELECT json_extract(value_json,'$') FROM setting WHERE key='active_semester'
    )"""
    return [tuple(row) for row in db.execute(
        "SELECT s.id,s.name,t.name " + ACTIVE_SUBJECTS + scope + " ORDER BY t.name,s.name,s.id"
    )]


def read_syllabus(database, subject=None, *, active_only=False, exact=False):
    with closing(connect(database)) as db:
        subjects = workspace_subjects(db, active_only)
        if subjects and subject not in {item[0] for item in subjects}:
            subject = None if exact else subjects[0][0]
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


def accept_outline(db, subject, text, command_key, original=None):
    receipt = db.execute("SELECT result_id FROM command_receipt WHERE command_key = ?",
                         (command_key,)).fetchone()
    if receipt:
        return receipt[0]
    _verify_subject(db, subject)
    rows = parse_outline(text)
    now = int(time())
    if original:
        db.execute("INSERT INTO syllabus_source(subject,raw_text,imported_utc) VALUES (?,?,?)",
                   (subject,original,now))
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


def append_unit_topics(db, subject, unit, text, command_key, original):
    if db.execute("SELECT 1 FROM command_receipt WHERE command_key=?", (command_key,)).fetchone():
        return
    _node(db, subject, "unit", unit)
    rows = parse_outline(text)
    if len(rows) < 2 or any(row.depth != 1 for row in rows[1:]):
        raise ValueError("Review one unit with at least one topic.")
    position = db.execute("SELECT coalesce(max(position),-1)+1 FROM topic WHERE unit=?",
                          (unit,)).fetchone()[0]
    db.executemany("INSERT INTO topic(unit,title,position) VALUES (?,?,?)",
                   ((unit, row.title, position + i) for i, row in enumerate(rows[1:])))
    now = int(time())
    db.execute("INSERT INTO syllabus_source(subject,raw_text,imported_utc) VALUES (?,?,?)",
               (subject, original, now))
    db.execute("INSERT INTO command_receipt VALUES (?, 'append_unit_topics', ?, ?)",
               (command_key, unit, now))


def active_leaf_subject(db, topic):
    leaf = db.execute("""SELECT u.subject FROM topic t JOIN unit u ON t.unit = u.id
        WHERE t.id = ? AND t.archived = 0 AND u.archived = 0
        AND NOT EXISTS (SELECT 1 FROM topic p WHERE p.id=t.parent_topic AND p.archived=1)
        AND NOT EXISTS (
            SELECT 1 FROM topic child WHERE child.parent_topic = t.id AND child.archived = 0
        )""", (topic,)).fetchone()
    if leaf is None:
        raise ValueError("Coverage can be recorded on an active syllabus leaf.")
    _verify_subject(db, leaf[0])
    return leaf[0]


def set_coverage(db, topic, coverage, command_key, at_utc=None, session=None):
    if coverage not in ("pending", "active", "covered"):
        raise ValueError("Select a valid coverage state.")
    if db.execute("SELECT 1 FROM topic_event WHERE command_key = ?", (command_key,)).fetchone():
        return
    active_leaf_subject(db, topic)
    db.execute("""INSERT INTO topic_event(topic, at_utc, kind, coverage, command_key, session)
        VALUES (?, ?, 'coverage', ?, ?, ?)""",
        (topic, int(time()) if at_utc is None else at_utc, coverage, command_key, session))
    from .revisions import rebuild_topic
    rebuild_topic(db, topic)


def read_topic_highlights(database, subject):
    with closing(connect(database)) as db:
        highlights = {}
        for topic, start, end in db.execute("""SELECT h.topic,h.start_offset,h.end_offset
            FROM topic_highlight h JOIN topic t ON t.id=h.topic JOIN unit u ON u.id=t.unit
            WHERE u.subject=? AND u.archived=0 AND t.archived=0
            ORDER BY h.topic,h.start_offset""", (subject,)):
            highlights.setdefault(topic, []).append((start, end))
        return highlights


def _merge_highlights(ranges):
    merged = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(end, merged[-1][1])
        else:
            merged.append((start, end))
    return merged


def _replace_highlights(db, topic, ranges):
    db.execute("DELETE FROM topic_highlight WHERE topic=?", (topic,))
    db.executemany("INSERT INTO topic_highlight VALUES (?,?,?)",
                   ((topic, start, end) for start, end in ranges))


def set_topic_highlights(db, selections, highlighted, command_key):
    """Apply text ranges using Qt's UTF-16 offsets."""
    for topic, start, end in selections:
        active_leaf_subject(db, topic)
        title = db.execute("SELECT title FROM topic WHERE id=?", (topic,)).fetchone()[0]
        if not 0 <= start < end <= len(title.encode("utf-16-le")) // 2:
            raise ValueError("The syllabus text changed. Select it again.")
        before = [tuple(row) for row in db.execute("""SELECT start_offset,end_offset
            FROM topic_highlight WHERE topic=? ORDER BY start_offset""", (topic,))]
        if highlighted:
            after = _merge_highlights([*before, (start, end)])
        else:
            after = []
            for left, right in before:
                if right <= start or end <= left:
                    after.append((left, right))
                else:
                    if left < start:
                        after.append((left, start))
                    if end < right:
                        after.append((end, right))
        if after == before:
            continue
        _replace_highlights(db, topic, after)
        latest = db.execute("""SELECT coverage,command_key FROM topic_event
            WHERE topic=? AND coverage IS NOT NULL ORDER BY at_utc DESC, id DESC LIMIT 1""",
                            (topic,)).fetchone()
        covered = bool(latest and latest["coverage"] == "covered")
        if after and not covered:
            set_coverage(db, topic, "covered", f"highlight:{command_key}:{topic}")
        elif not after and covered and latest["command_key"].startswith("highlight:"):
            set_coverage(db, topic, "pending", f"highlight:{command_key}:{topic}")


def topic_history(database, topic):
    with closing(connect(database)) as db:
        return [tuple(row) for row in db.execute(
            """SELECT at_utc, coverage FROM topic_event
            WHERE topic = ? AND coverage IS NOT NULL ORDER BY at_utc DESC, id DESC LIMIT 100""",
            (topic,),
        )]


def _node(db, subject, kind, key):
    _verify_subject(db, subject)
    if kind == "unit":
        row = db.execute("SELECT * FROM unit WHERE id=? AND subject=? AND archived=0",
                         (key, subject)).fetchone()
    else:
        row = db.execute("""SELECT t.* FROM topic t JOIN unit u ON u.id=t.unit
            WHERE t.id=? AND u.subject=? AND t.archived=0 AND u.archived=0""",
            (key, subject)).fetchone()
    if row is None:
        raise ValueError("The selected syllabus entry is no longer available.")
    return row


def edit_node(db, subject, kind, key, title):
    previous = _node(db, subject, kind, key)["title"]
    title = title.strip()
    if not 1 <= len(title) <= 500:
        raise ValueError("Enter a title of 1 to 500 characters.")
    table = "unit" if kind == "unit" else "topic"
    db.execute(f"UPDATE {table} SET title=? WHERE id=?", (title, key))
    if kind == "topic" and title != previous:
        ranges = db.execute("SELECT start_offset,end_offset FROM topic_highlight WHERE topic=?",
                            (key,)).fetchall()
        if ranges:
            remapped = []
            for old, new, length in SequenceMatcher(None, previous, title, autojunk=False).get_matching_blocks():
                old_offset = len(previous[:old].encode("utf-16-le")) // 2
                new_offset = len(title[:new].encode("utf-16-le")) // 2
                old_end = old_offset + len(previous[old:old + length].encode("utf-16-le")) // 2
                for start, end in ranges:
                    left, right = max(start, old_offset), min(end, old_end)
                    if left < right:
                        remapped.append((left + new_offset - old_offset, right + new_offset - old_offset))
            _replace_highlights(db, key, _merge_highlights(remapped))


def move_node(db, subject, kind, key, direction):
    row = _node(db, subject, kind, key)
    if direction not in (-1, 1):
        raise ValueError("Choose an adjacent position.")
    if kind == "unit":
        table, where, params = "unit", "subject=?", (subject,)
    else:
        table, where, params = "topic", "unit=? AND parent_topic IS ?", (
            row["unit"], row["parent_topic"],
        )
    siblings = [item[0] for item in db.execute(
        f"SELECT id FROM {table} WHERE {where} AND archived=0 ORDER BY position,id", params
    )]
    index = siblings.index(key)
    target = index + direction
    if 0 <= target < len(siblings):
        siblings[index], siblings[target] = siblings[target], siblings[index]
        db.executemany(f"UPDATE {table} SET position=? WHERE id=?", enumerate(siblings))


def add_child(db, subject, kind, key, title):
    row = _node(db, subject, kind, key)
    title = title.strip()
    if not 1 <= len(title) <= 500:
        raise ValueError("Enter a title of 1 to 500 characters.")
    if kind == "topic" and row["parent_topic"] is not None:
        raise ValueError("A subtopic cannot contain another level.")
    if kind == "topic" and db.execute("""SELECT 1 FROM study_session WHERE topic=?
        AND state IN ('running','paused')""", (key,)).fetchone():
        raise ValueError("Finish the active study session before adding a child to its topic.")
    unit, parent = (key, None) if kind == "unit" else (row["unit"], key)
    position = db.execute("""SELECT coalesce(max(position), -1)+1 FROM topic
        WHERE unit=? AND parent_topic IS ?""", (unit, parent)).fetchone()[0]
    return db.execute("INSERT INTO topic(unit,parent_topic,title,position) VALUES (?,?,?,?)",
                      (unit, parent, title, position)).lastrowid



def split_topic(db, subject, topic, titles):
    if len(titles) < 2:
        raise ValueError("Enter at least two subtopics.")
    if db.execute("SELECT 1 FROM topic WHERE parent_topic=? AND archived=0", (topic,)).fetchone():
        raise ValueError("This topic already has subtopics.")
    children = [add_child(db, subject, "topic", topic, title) for title in titles]
    db.executemany("""INSERT INTO exam_topic(exam,topic)
        SELECT exam,? FROM exam_topic WHERE topic=?""", [(child, topic) for child in children])
    db.execute("DELETE FROM exam_topic WHERE topic=?", (topic,))
    db.execute("UPDATE plan_block SET status='superseded' WHERE status='scheduled' AND topic=?", (topic,))


def archive_node(db, subject, kind, key, command_key):
    row = _node(db, subject, kind, key)
    table = "unit" if kind == "unit" else "topic"
    affected = ("SELECT id FROM topic WHERE unit=?" if kind == "unit" else
                "SELECT id FROM topic WHERE id=?1 OR parent_topic=?1")
    if db.execute(f"""SELECT 1 FROM study_session WHERE state IN ('running','paused')
        AND topic IN ({affected})""", (key,)).fetchone():
        raise ValueError("Finish the active study session before archiving its syllabus entry.")
    db.execute(f"""UPDATE plan_block SET status='superseded' WHERE status='scheduled'
        AND topic IN ({affected})""", (key,))
    db.execute(f"UPDATE {table} SET archived=1 WHERE id=?", (key,))
    if kind == "topic" and row["parent_topic"] is not None:
        parent = row["parent_topic"]
        if not db.execute("SELECT 1 FROM topic WHERE parent_topic=? AND archived=0",
                          (parent,)).fetchone():
            set_coverage(db, parent, "pending", command_key)


def save_note(db, subject, topic, body):
    _node(db, subject, "topic", topic)
    db.execute("""INSERT INTO note(subject,topic,body,updated_utc) VALUES (?,?,?,?)
        ON CONFLICT(topic) DO UPDATE SET body=excluded.body, updated_utc=excluded.updated_utc""",
        (subject, topic, body, int(time())))


def read_note(database, topic):
    with closing(connect(database)) as db:
        row = db.execute("SELECT body FROM note WHERE topic=?", (topic,)).fetchone()
        return row[0] if row else ""


def workspace_coverage(database, semester):
    with closing(connect(database)) as db:
        counts = db.execute("""SELECT count(*),count(*) FILTER (WHERE (
                SELECT coverage FROM topic_event e WHERE e.topic=t.id AND e.coverage IS NOT NULL
                ORDER BY e.at_utc DESC,e.id DESC LIMIT 1
            )='covered')
            FROM topic t JOIN unit u ON u.id=t.unit JOIN subject s ON s.id=u.subject
            WHERE s.semester=? AND s.archived=0 AND u.archived=0 AND t.archived=0
            AND NOT EXISTS (SELECT 1 FROM topic p WHERE p.id=t.parent_topic AND p.archived=1)
            AND NOT EXISTS (SELECT 1 FROM topic c WHERE c.parent_topic=t.id AND c.archived=0)""",
            (semester,)).fetchone()
        return counts[1], counts[0]


def read_original_pastes(database, subject):
    with closing(connect(database)) as db:
        return [row[0] for row in db.execute("""SELECT raw_text FROM syllabus_source
            WHERE subject=? ORDER BY id DESC""", (subject,))]


def subject_coverages(database, semester):
    with closing(connect(database)) as db:
        rows=db.execute("""SELECT s.id,s.name,count(t.id),count(t.id) FILTER (WHERE (
                 SELECT coverage FROM topic_event e WHERE e.topic=t.id AND e.coverage IS NOT NULL
                 ORDER BY e.at_utc DESC,e.id DESC LIMIT 1)='covered')
            FROM subject s LEFT JOIN unit u ON u.subject=s.id AND u.archived=0
            LEFT JOIN topic t ON t.unit=u.id AND t.archived=0
                AND NOT EXISTS (SELECT 1 FROM topic c WHERE c.parent_topic=t.id AND c.archived=0)
                AND NOT EXISTS (SELECT 1 FROM topic p WHERE p.id=t.parent_topic AND p.archived=1)
            WHERE s.semester=? AND s.archived=0 GROUP BY s.id ORDER BY s.name,s.id""",(semester,))
        return [tuple(row) for row in rows]
