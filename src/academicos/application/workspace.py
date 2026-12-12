"""Academic structure commands. Each mutation runs in a single write transaction."""

from dataclasses import dataclass
from datetime import date
import json
import sqlite3

from ..storage.database import connect


@dataclass(frozen=True)
class Record:
    id: int
    name: str
    parent: int | None
    archived: bool
    start: str | None = None
    end: str | None = None
    code: str | None = None
    credits: float | None = None


class Workspace:
    def __init__(self, database):
        self.database = database

    def snapshot(self):
        db = connect(self.database)
        try:
            queries = {
                "course": "SELECT id, name, NULL, archived FROM course ORDER BY name, id",
                "academic_year": """SELECT id, label, course, 0, from_date, to_date
                    FROM academic_year ORDER BY from_date DESC, id""",
                "semester": """SELECT id, name, academic_year, archived, from_date, to_date
                    FROM semester ORDER BY from_date DESC, id""",
                "subject": """SELECT id, name, semester, archived, NULL, NULL, code, credits
                    FROM subject ORDER BY name, id""",
            }
            records = {
                kind: tuple(Record(*row) for row in db.execute(query))
                for kind, query in queries.items()
            }
            row = db.execute(
                "SELECT value_json FROM setting WHERE key = 'active_semester'"
            ).fetchone()
            return records, json.loads(row[0]) if row else None
        finally:
            db.close()

    def write(self, command, *args, affects_plan=True):
        db = connect(self.database)
        try:
            db.execute("BEGIN IMMEDIATE")
            before = db.total_changes
            result = command(db, *args)
            if affects_plan and db.total_changes != before:
                db.execute("UPDATE profile_state SET data_revision = data_revision + 1")
            db.execute("COMMIT")
            return result
        except Exception:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()


def save_record(db, kind, record):
    name = record.name.strip()
    if not name:
        raise ValueError("Enter a name.")
    if kind in ("academic_year", "semester"):
        start, end = date.fromisoformat(record.start), date.fromisoformat(record.end)
        if start > end:
            raise ValueError("The end date must follow the start date.")
        if kind == "semester":
            year = db.execute("SELECT from_date, to_date FROM academic_year WHERE id = ?",
                              (record.parent,)).fetchone()
            if year is None or not year[0] <= start.isoformat() <= end.isoformat() <= year[1]:
                raise ValueError("The teaching period must fit inside its academic year.")
        elif record.id and db.execute(
            """SELECT 1 FROM semester WHERE academic_year = ?
            AND (from_date < ? OR to_date > ?)""",
            (record.id, start.isoformat(), end.isoformat()),
        ).fetchone():
            raise ValueError("Adjust the teaching periods before shortening this year.")

    values = {
        "course": {"name": name},
        "academic_year": {"label": name, "course": record.parent,
                          "from_date": record.start, "to_date": record.end},
        "semester": {"name": name, "academic_year": record.parent,
                     "from_date": record.start, "to_date": record.end},
        "subject": {"name": name, "semester": record.parent,
                    "code": record.code, "credits": record.credits},
    }[kind]
    if record.id:
        assignments = ", ".join(f"{column} = ?" for column in values)
        if db.execute(f"UPDATE {kind} SET {assignments} WHERE id = ?",
                      (*values.values(), record.id)).rowcount != 1:
            raise ValueError("This record is no longer available.")
        return record.id
    columns = ", ".join(values)
    params = ", ".join("?" for _ in values)
    return db.execute(f"INSERT INTO {kind} ({columns}) VALUES ({params})",
                      tuple(values.values())).lastrowid


def archive_record(db, kind, record_id, archived):
    if kind not in ("course", "semester", "subject"):
        raise ValueError("Academic years belong to their programme and cannot be archived directly.")
    owner = {"course": "y.course", "semester": "s.semester", "subject": "s.id"}[kind]
    subjects = f"""SELECT s.id FROM subject s JOIN semester t ON t.id=s.semester
        JOIN academic_year y ON y.id=t.academic_year WHERE {owner}=?"""
    if archived and db.execute(f"""SELECT 1 FROM study_session WHERE state IN ('running','paused')
        AND subject IN ({subjects})""", (record_id,)).fetchone():
        raise ValueError("Finish the active study session before archiving its workspace.")
    if db.execute(f"UPDATE {kind} SET archived = ? WHERE id = ?",
                  (int(archived), record_id)).rowcount != 1:
        raise ValueError("This record is no longer available.")
    if archived:
        db.execute(f"""UPDATE plan_block SET status='superseded' WHERE status='scheduled'
            AND subject IN ({subjects})""", (record_id,))
        db.execute("""DELETE FROM setting WHERE key = 'active_semester' AND NOT EXISTS (
            SELECT 1 FROM semester AS s JOIN academic_year AS y ON y.id = s.academic_year
            JOIN course AS c ON c.id = y.course
            WHERE s.id = json_extract(setting.value_json, '$')
            AND s.archived = 0 AND c.archived = 0
        )""")


def select_semester(db, semester_id):
    if not db.execute("""SELECT 1 FROM semester AS s
        JOIN academic_year AS y ON y.id = s.academic_year
        JOIN course AS c ON c.id = y.course
        WHERE s.id = ? AND s.archived = 0 AND c.archived = 0""", (semester_id,)).fetchone():
        raise ValueError("Choose an active teaching period.")
    db.execute("""INSERT INTO setting (key, value_json) VALUES ('active_semester', ?)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json""",
        (json.dumps(semester_id),))


def create_workspace(db, title, first, last):
    """Create one academic year and its default study period, then select it."""
    title = title.strip()
    if not title:
        raise ValueError("Name this workspace, for example Year 2.")
    if db.execute("""SELECT 1 FROM semester t JOIN academic_year y ON y.id=t.academic_year
        JOIN course c ON y.course=c.id WHERE t.name=? COLLATE NOCASE
        AND t.archived=0 AND c.archived=0""", (title,)).fetchone():
        raise ValueError("You already have a workspace with that name.")
    home = db.execute("""SELECT id FROM course WHERE name='My studies' AND archived=0
                          ORDER BY id LIMIT 1""").fetchone()
    course = home[0] if home else save_record(db, "course", Record(0, "My studies", None, False))
    if db.execute("SELECT 1 FROM academic_year WHERE course=? AND label=?", (course,title)).fetchone():
        raise ValueError("That year name already exists. Choose another name.")
    year = save_record(db,"academic_year",Record(0,title,course,False,first,last))
    period = save_record(db,"semester",Record(0,title,year,False,first,last))
    select_semester(db,period)
    return period


def rename_workspace(db, semester, title):
    title = title.strip()
    if not title:
        raise ValueError("Enter a workspace name.")
    if db.execute("""SELECT 1 FROM semester WHERE id<>? AND name=? COLLATE NOCASE
        AND archived=0""", (semester,title)).fetchone():
        raise ValueError("A workspace already has that name.")
    previous = db.execute("""SELECT t.name,y.id,y.label,y.course
        FROM semester t JOIN academic_year y ON y.id=t.academic_year
        WHERE t.id=? AND t.archived=0""", (semester,)).fetchone()
    if previous is None:
        raise ValueError("This workspace is no longer available.")
    old_name, year, year_label, course = previous
    db.execute("UPDATE semester SET name=? WHERE id=?", (title, semester))
    if old_name == year_label:
        db.execute("""UPDATE academic_year SET label=? WHERE id=?
            AND NOT EXISTS (SELECT 1 FROM semester WHERE academic_year=? AND id<>?)
            AND NOT EXISTS (SELECT 1 FROM academic_year WHERE course=? AND label=? AND id<>?)""",
            (title, year, year, semester, course, title, year))



def rename_subject(db, key, title):
    title = title.strip()
    if not title:
        raise ValueError("Enter a subject name.")
    if db.execute("UPDATE subject SET name=? WHERE id=? AND archived=0",
                  (title, key)).rowcount != 1:
        raise ValueError("This subject is no longer available.")
