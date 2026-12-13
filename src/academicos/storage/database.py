"""Open private SQLite profiles and apply ordered, transactional migrations."""

from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import sqlite3
import time
from pathlib import Path


@dataclass(frozen=True)
class Migration:
    version: int
    statements: tuple[str, ...]

    @property
    def checksum(self) -> str:
        return sha256("\n".join(self.statements).encode()).hexdigest()


MIGRATIONS = (
    Migration(1, (
        """CREATE TABLE setting (
            key TEXT PRIMARY KEY NOT NULL,
            value_json TEXT NOT NULL CHECK (json_valid(value_json))
        )""",
        """CREATE TABLE profile_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            data_revision INTEGER NOT NULL CHECK (data_revision >= 0)
        )""",
        "INSERT INTO profile_state VALUES (1, 0)",
        """CREATE TABLE command_receipt (
            command_key TEXT PRIMARY KEY NOT NULL,
            kind TEXT NOT NULL,
            result_id INTEGER,
            at_utc INTEGER NOT NULL
        )""",
    )),
    Migration(2, (
        """CREATE TABLE course (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL CHECK (trim(name) <> ''),
            archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1))
        )""",
        """CREATE TABLE academic_year (
            id INTEGER PRIMARY KEY, course INTEGER NOT NULL REFERENCES course(id),
            label TEXT NOT NULL CHECK (trim(label) <> ''),
            from_date TEXT NOT NULL, to_date TEXT NOT NULL,
            CHECK (from_date <= to_date), UNIQUE (course, label)
        )""",
        """CREATE TABLE semester (
            id INTEGER PRIMARY KEY, academic_year INTEGER NOT NULL REFERENCES academic_year(id),
            name TEXT NOT NULL CHECK (trim(name) <> ''),
            from_date TEXT NOT NULL, to_date TEXT NOT NULL,
            archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
            CHECK (from_date <= to_date), UNIQUE (academic_year, name)
        )""",
        """CREATE TABLE subject (
            id INTEGER PRIMARY KEY, semester INTEGER NOT NULL REFERENCES semester(id),
            name TEXT NOT NULL CHECK (trim(name) <> ''), code TEXT,
            credits REAL CHECK (credits >= 0), colour_token TEXT,
            attendance_threshold INTEGER CHECK (attendance_threshold BETWEEN 0 AND 100),
            archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
            UNIQUE (semester, code)
        )""",
    )),
    Migration(3, (
        """CREATE TABLE unit (
            id INTEGER PRIMARY KEY, subject INTEGER NOT NULL REFERENCES subject(id),
            title TEXT NOT NULL CHECK (trim(title) <> ''),
            position INTEGER NOT NULL CHECK (position >= 0),
            archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1))
        )""",
        """CREATE TABLE topic (
            id INTEGER PRIMARY KEY, unit INTEGER NOT NULL REFERENCES unit(id),
            parent_topic INTEGER, title TEXT NOT NULL CHECK (trim(title) <> ''),
            position INTEGER NOT NULL CHECK (position >= 0),
            estimate_min INTEGER CHECK (estimate_min > 0),
            importance INTEGER CHECK (importance BETWEEN 1 AND 3),
            difficulty INTEGER CHECK (difficulty BETWEEN 1 AND 3),
            archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
            UNIQUE (id, unit), CHECK (id <> parent_topic),
            FOREIGN KEY (parent_topic, unit) REFERENCES topic(id, unit)
        )""",
        """CREATE TRIGGER topic_parent_depth BEFORE INSERT ON topic
            WHEN NEW.parent_topic IS NOT NULL AND EXISTS (
                SELECT 1 FROM topic WHERE id = NEW.parent_topic AND parent_topic IS NOT NULL
            )
            BEGIN SELECT RAISE(ABORT, 'Subtopics cannot contain children'); END""",
        """CREATE TRIGGER topic_structure_immutable BEFORE UPDATE OF unit, parent_topic ON topic
            WHEN NEW.unit <> OLD.unit OR NEW.parent_topic IS NOT OLD.parent_topic
            BEGIN SELECT RAISE(ABORT, 'Topic parent is immutable'); END""",
        """CREATE TABLE topic_event (
            id INTEGER PRIMARY KEY, topic INTEGER NOT NULL REFERENCES topic(id),
            at_utc INTEGER NOT NULL, kind TEXT NOT NULL,
            coverage TEXT CHECK (coverage IN ('pending', 'active', 'covered')),
            difficulty INTEGER CHECK (difficulty BETWEEN 1 AND 3),
            detail TEXT, command_key TEXT NOT NULL UNIQUE
        )""",
        """CREATE TABLE note (
            id INTEGER PRIMARY KEY, subject INTEGER NOT NULL REFERENCES subject(id),
            topic INTEGER UNIQUE REFERENCES topic(id), body TEXT NOT NULL,
            updated_utc INTEGER NOT NULL
        )""",
        "CREATE INDEX unit_by_subject ON unit(subject, position)",
        "CREATE INDEX topic_siblings ON topic(unit, parent_topic, position)",
        "CREATE INDEX topic_by_parent ON topic(parent_topic, unit)",
        "CREATE INDEX topic_event_history ON topic_event(topic, at_utc DESC, id DESC)",
        "CREATE INDEX note_by_subject ON note(subject)",
    )),
    Migration(4, (
        """CREATE TABLE study_session (
            id INTEGER PRIMARY KEY, subject INTEGER NOT NULL REFERENCES subject(id),
            topic INTEGER REFERENCES topic(id), start_utc INTEGER NOT NULL, end_utc INTEGER,
            state TEXT NOT NULL CHECK (state IN ('running','paused','finished','discarded')),
            purpose TEXT NOT NULL CHECK (purpose IN ('learn','review')),
            goal TEXT, accomplishment TEXT, last_checkpoint_utc INTEGER NOT NULL,
            zone TEXT NOT NULL,
            CHECK (end_utc IS NULL OR end_utc >= start_utc)
        )""",
        """CREATE UNIQUE INDEX study_single_active ON study_session((1))
            WHERE state IN ('running','paused')""",
        "CREATE INDEX study_subject_time ON study_session(subject,start_utc)",
        "CREATE INDEX study_topic_time ON study_session(topic,start_utc)",
        """CREATE TABLE focus_segment (
            id INTEGER PRIMARY KEY, study_session INTEGER NOT NULL REFERENCES study_session(id),
            start_utc INTEGER NOT NULL, end_utc INTEGER,
            focused_seconds INTEGER NOT NULL CHECK (focused_seconds >= 0),
            CHECK (end_utc IS NULL OR end_utc >= start_utc)
        )""",
        "CREATE INDEX segment_session ON focus_segment(study_session,start_utc)",
        """CREATE UNIQUE INDEX one_open_segment ON focus_segment(study_session)
            WHERE end_utc IS NULL""",
        """CREATE TABLE interruption (
            id INTEGER PRIMARY KEY, study_session INTEGER NOT NULL REFERENCES study_session(id),
            at_utc INTEGER NOT NULL, reason TEXT
        )""",
        """CREATE TABLE outcome (
            id INTEGER PRIMARY KEY, study_session INTEGER NOT NULL UNIQUE REFERENCES study_session(id),
            recall TEXT CHECK (recall IN ('again','hard','good','easy')),
            confidence TEXT CHECK (confidence IN ('low','medium','high')),
            experienced_difficulty INTEGER CHECK (experienced_difficulty BETWEEN 1 AND 3),
            observations TEXT
        )""",
        """CREATE TABLE session_edit (
            id INTEGER PRIMARY KEY, study_session INTEGER NOT NULL REFERENCES study_session(id),
            edited_utc INTEGER NOT NULL, reason TEXT NOT NULL,
            before_json TEXT NOT NULL, after_json TEXT NOT NULL
        )""",
        "ALTER TABLE topic_event ADD COLUMN session INTEGER REFERENCES study_session(id)",
    )),
    Migration(5, (
        """CREATE TABLE revision_schedule (
            topic INTEGER PRIMARY KEY REFERENCES topic(id), stage INTEGER NOT NULL,
            due_date TEXT NOT NULL, last_evidence_utc INTEGER NOT NULL,
            reason TEXT NOT NULL, policy_version INTEGER NOT NULL
        )""",
        """CREATE TABLE revision_decision (
            id INTEGER PRIMARY KEY, topic INTEGER NOT NULL REFERENCES topic(id),
            decided_utc INTEGER NOT NULL, source_key TEXT NOT NULL,
            stage INTEGER NOT NULL, base_due_date TEXT NOT NULL, effective_due_date TEXT NOT NULL,
            policy_version INTEGER NOT NULL, reason TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1))
        )""",
        """CREATE UNIQUE INDEX effective_revision_decision
            ON revision_decision(topic,source_key) WHERE active=1""",
        "CREATE INDEX revision_due ON revision_schedule(due_date,topic)",
    )),
    Migration(6, (
        """CREATE TABLE exam (
            id INTEGER PRIMARY KEY, subject INTEGER NOT NULL REFERENCES subject(id),
            title TEXT NOT NULL CHECK (trim(title) <> ''), exam_date TEXT NOT NULL,
            wall_min INTEGER CHECK (wall_min BETWEEN 0 AND 1439),
            zone TEXT NOT NULL, scope_mode TEXT NOT NULL CHECK (scope_mode IN ('whole','selected')),
            archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0,1))
        )""",
        "CREATE INDEX exam_subject_date ON exam(subject,exam_date)",
        """CREATE TABLE exam_topic (
            exam INTEGER NOT NULL REFERENCES exam(id), topic INTEGER NOT NULL REFERENCES topic(id),
            PRIMARY KEY (exam,topic)
        )""",
        """CREATE TABLE availability (
            id INTEGER PRIMARY KEY, semester INTEGER NOT NULL REFERENCES semester(id),
            weekday INTEGER NOT NULL CHECK (weekday BETWEEN 1 AND 7),
            start_min INTEGER NOT NULL, end_min INTEGER NOT NULL,
            CHECK (0 <= start_min AND start_min < end_min AND end_min <= 1440)
        )""",
        """CREATE TABLE calendar_exception (
            id INTEGER PRIMARY KEY, semester INTEGER NOT NULL REFERENCES semester(id),
            local_date TEXT NOT NULL, start_min INTEGER NOT NULL, end_min INTEGER NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('add_free','busy')),
            CHECK (0 <= start_min AND start_min < end_min AND end_min <= 1440)
        )""",
        """CREATE TABLE study_plan (
            id INTEGER PRIMARY KEY, semester INTEGER NOT NULL REFERENCES semester(id),
            made_utc INTEGER NOT NULL, as_of_utc INTEGER NOT NULL, horizon_end_date TEXT NOT NULL,
            input_revision INTEGER NOT NULL, algorithm_version INTEGER NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('current','superseded')), cause TEXT NOT NULL
        )""",
        "CREATE UNIQUE INDEX current_plan ON study_plan(semester) WHERE state='current'",
        """CREATE TABLE plan_block (
            id INTEGER PRIMARY KEY, subject INTEGER NOT NULL REFERENCES subject(id),
            topic INTEGER REFERENCES topic(id), start_utc INTEGER NOT NULL,
            end_utc INTEGER NOT NULL CHECK (end_utc > start_utc),
            purpose TEXT NOT NULL CHECK (purpose IN ('learn','review')),
            pinned INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0,1)),
            status TEXT NOT NULL CHECK (status IN
                ('scheduled','started','fulfilled','partial','missed','skipped','superseded')),
            reason_json TEXT NOT NULL, supersedes_block INTEGER REFERENCES plan_block(id),
            due_exam INTEGER REFERENCES exam(id)
        )""",
        "CREATE INDEX block_status_start ON plan_block(status,start_utc)",
        """CREATE TABLE plan_member (
            study_plan INTEGER NOT NULL REFERENCES study_plan(id),
            plan_block INTEGER NOT NULL REFERENCES plan_block(id),
            PRIMARY KEY (study_plan,plan_block)
        )""",
        "CREATE INDEX member_by_block ON plan_member(plan_block,study_plan)",
        "ALTER TABLE study_session ADD COLUMN plan_block INTEGER REFERENCES plan_block(id)",
    )),
    Migration(7, (
        """CREATE TABLE resource (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL CHECK (trim(title) <> ''),
            kind TEXT NOT NULL CHECK (kind IN ('managed','path','web')), locator TEXT NOT NULL,
            byte_count INTEGER CHECK (byte_count >= 0), digest TEXT, created_utc INTEGER NOT NULL,
            CHECK ((kind='managed' AND digest=locator AND byte_count IS NOT NULL)
                OR (kind<>'managed' AND digest IS NULL AND byte_count IS NULL))
        )""",
        """CREATE TABLE resource_link (
            id INTEGER PRIMARY KEY, resource INTEGER NOT NULL REFERENCES resource(id),
            subject INTEGER NOT NULL REFERENCES subject(id), topic INTEGER REFERENCES topic(id)
        )""",
        """CREATE UNIQUE INDEX distinct_resource_link
            ON resource_link(resource,subject,coalesce(topic,0))""",
        "CREATE INDEX links_by_subject ON resource_link(subject,topic)",
        """CREATE TABLE tag (
            id INTEGER PRIMARY KEY, label TEXT NOT NULL, normalised_label TEXT NOT NULL UNIQUE
        )""",
        """CREATE TABLE resource_tag (
            resource INTEGER NOT NULL REFERENCES resource(id),
            tag INTEGER NOT NULL REFERENCES tag(id), PRIMARY KEY (resource,tag)
        )""",
        "CREATE INDEX resources_by_tag ON resource_tag(tag)",
    )),
    Migration(8, (
        """CREATE TABLE coursework (
            id INTEGER PRIMARY KEY, subject INTEGER NOT NULL REFERENCES subject(id),
            kind TEXT NOT NULL CHECK (kind IN ('assignment','practical')),
            title TEXT NOT NULL CHECK (trim(title) <> ''), due_date TEXT,
            wall_min INTEGER CHECK (due_date IS NOT NULL AND wall_min BETWEEN 0 AND 1439),
            zone TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('open','in_progress','finished','submitted')),
            detail TEXT, reminder_lead_min INTEGER CHECK (
                due_date IS NOT NULL AND reminder_lead_min BETWEEN 0 AND 10080
            ), archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0,1))
        )""",
        "CREATE INDEX coursework_by_subject ON coursework(subject,status,due_date)",
        """CREATE TABLE reminder_delivery (
            key TEXT PRIMARY KEY NOT NULL, scheduled_utc INTEGER NOT NULL,
            delivered_utc INTEGER NOT NULL
        )""",
        """ALTER TABLE resource_link ADD COLUMN coursework INTEGER REFERENCES coursework(id)
            CHECK (coursework IS NULL OR topic IS NULL)""",
        "DROP INDEX distinct_resource_link",
        """CREATE UNIQUE INDEX distinct_resource_link ON resource_link(
            resource,subject,coalesce(topic,0),coalesce(coursework,0))""",
        "CREATE INDEX links_by_coursework ON resource_link(coursework)",
    )),
    Migration(9, (
        """CREATE TABLE class_rule (
            id INTEGER PRIMARY KEY, subject INTEGER NOT NULL REFERENCES subject(id),
            title TEXT NOT NULL CHECK (trim(title) <> ''), location TEXT,
            weekday INTEGER NOT NULL CHECK (weekday BETWEEN 1 AND 7),
            start_min INTEGER NOT NULL, end_min INTEGER NOT NULL,
            from_date TEXT NOT NULL, to_date TEXT NOT NULL, zone TEXT NOT NULL,
            CHECK (start_min >= 0 AND end_min <= 1440 AND start_min < end_min),
            CHECK (from_date <= to_date)
        )""",
        "CREATE INDEX class_rules_by_subject ON class_rule(subject,from_date,to_date)",
        """CREATE TABLE class_exception (
            class_rule INTEGER NOT NULL REFERENCES class_rule(id),
            original_date TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('cancel','move')),
            replacement_date TEXT, start_min INTEGER, end_min INTEGER,
            PRIMARY KEY (class_rule,original_date),
            CHECK ((kind='cancel' AND replacement_date IS NULL AND start_min IS NULL AND end_min IS NULL)
                OR (kind='move' AND replacement_date IS NOT NULL AND start_min IS NOT NULL
                    AND end_min IS NOT NULL AND start_min >= 0 AND end_min <= 1440 AND start_min < end_min))
        )""",
        "CREATE INDEX moved_class_dates ON class_exception(replacement_date)",
        """CREATE TABLE attendance (
            class_rule INTEGER NOT NULL REFERENCES class_rule(id), original_date TEXT NOT NULL,
            mark TEXT NOT NULL CHECK (mark IN ('present','absent','excused')),
            updated_utc INTEGER NOT NULL, PRIMARY KEY (class_rule,original_date)
        )""",
        "INSERT INTO setting(key,value_json) VALUES ('calendar_export_id',json_quote(lower(hex(randomblob(16)))))",
    )),
    Migration(10, (
        "CREATE INDEX finished_sessions_by_block ON study_session(plan_block) WHERE state='finished'",
        "CREATE INDEX interruptions_by_session ON interruption(study_session)",
    )),
    Migration(11, (
        """CREATE TABLE syllabus_source (
            id INTEGER PRIMARY KEY, subject INTEGER NOT NULL REFERENCES subject(id),
            raw_text TEXT NOT NULL, imported_utc INTEGER NOT NULL
        )""",
        "CREATE INDEX syllabus_source_by_subject ON syllabus_source(subject,id)",
        """CREATE TABLE daily_task (
            id INTEGER PRIMARY KEY, semester INTEGER NOT NULL REFERENCES semester(id),
            subject INTEGER REFERENCES subject(id), topic INTEGER REFERENCES topic(id),
            title TEXT NOT NULL CHECK (trim(title) <> ''), due_date TEXT NOT NULL,
            done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0,1)),
            CHECK (topic IS NULL OR subject IS NOT NULL)
        )""",
        "CREATE INDEX daily_tasks_by_workspace_date ON daily_task(semester,due_date,done)",
        "CREATE INDEX daily_tasks_by_topic ON daily_task(topic)",
        """INSERT INTO daily_task(semester,subject,title,due_date,done)
           SELECT s.semester,c.subject,c.title,coalesce(c.due_date,date('now','localtime')),
                  c.status IN ('finished','submitted')
           FROM coursework c JOIN subject s ON s.id=c.subject WHERE c.archived=0""",
        """CREATE TABLE pdf_folder (
            id INTEGER PRIMARY KEY, subject INTEGER NOT NULL REFERENCES subject(id),
            name TEXT NOT NULL COLLATE NOCASE CHECK (trim(name) <> ''),
            UNIQUE(subject,name)
        )""",
        "ALTER TABLE resource_link ADD COLUMN pdf_folder INTEGER REFERENCES pdf_folder(id)",
        "CREATE INDEX resource_links_by_folder ON resource_link(pdf_folder)",
    )),
    Migration(12, (
        """CREATE TABLE assignment (
            id INTEGER PRIMARY KEY, semester INTEGER NOT NULL REFERENCES semester(id),
            title TEXT NOT NULL CHECK (trim(title) <> ''),
            done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0,1))
        )""",
        "CREATE INDEX assignment_by_workspace ON assignment(semester,done,id)",
    )),
    Migration(13, (
        """CREATE TABLE topic_highlight (
            topic INTEGER NOT NULL REFERENCES topic(id) ON DELETE CASCADE,
            start_offset INTEGER NOT NULL CHECK (start_offset >= 0),
            end_offset INTEGER NOT NULL CHECK (end_offset > start_offset),
            PRIMARY KEY (topic, start_offset)
        )""",
    )),
)


class MigrationError(RuntimeError):
    pass


def connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path, timeout=2, isolation_level=None)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA synchronous = FULL")
    except sqlite3.Error:
        connection.close()
        raise
    connection.row_factory = sqlite3.Row
    return connection


def initialize(
    path: Path,
    migrations: tuple[Migration, ...] = MIGRATIONS,
    before_upgrade: Callable[[], None] | None = None,
) -> None:
    expected = [(change.version, change.checksum) for change in migrations]
    if [version for version, _ in expected] != list(range(1, len(expected) + 1)):
        raise MigrationError("Migration versions must be consecutive.")

    with closing(connect(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            tables = db.execute(
                "SELECT name FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'"
            ).fetchall()
            if tables and "schema_migration" not in {row[0] for row in tables}:
                raise MigrationError("The database has no AcademicOS migration history.")
            db.execute("""CREATE TABLE IF NOT EXISTS schema_migration (
                version INTEGER PRIMARY KEY,
                applied_utc INTEGER NOT NULL,
                checksum TEXT NOT NULL
            )""")
            applied = [tuple(row) for row in db.execute(
                "SELECT version, checksum FROM schema_migration ORDER BY version"
            )]
            if applied != expected[:len(applied)]:
                raise MigrationError(
                    "The database migration history differs from this version of AcademicOS."
                )
            pending = migrations[len(applied):]
            if applied and pending and before_upgrade is not None:
                before_upgrade()
            for change in pending:
                for statement in change.statements:
                    db.execute(statement)
                db.execute("INSERT INTO schema_migration VALUES (?, ?, ?)",
                           (change.version, int(time.time()), change.checksum))
            if pending and (
                db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                or db.execute("PRAGMA foreign_key_check").fetchone() is not None
            ):
                raise MigrationError("Database validation failed during upgrade.")
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
        if db.execute("PRAGMA journal_mode = WAL").fetchone()[0] != "wal":
            raise MigrationError("The profile filesystem could not enable SQLite WAL.")
