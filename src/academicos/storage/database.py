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
