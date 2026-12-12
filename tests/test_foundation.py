from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from academicos.bootstrap import profile_directory, profile_lock
from academicos.storage.database import (
    MIGRATIONS, Migration, MigrationError, connect, initialize,
)


class FoundationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.profile = Path(temporary.name) / "academicos"
        self.profile.mkdir()
        self.database = self.profile / "academic.sqlite3"

    def test_profile_respects_absolute_xdg_path(self):
        with patch.dict("os.environ", {"XDG_DATA_HOME": str(self.profile.parent)}):
            self.assertEqual(profile_directory(), self.profile)

    def test_profile_lock_prevents_second_owner(self):
        with profile_lock(self.profile) as first, profile_lock(self.profile) as second:
            self.assertTrue(first)
            self.assertFalse(second)
        with profile_lock(self.profile) as acquired:
            self.assertTrue(acquired)

    def test_migration_is_repeatable_and_wal_enabled(self):
        initialize(self.database)
        initialize(self.database)
        with closing(connect(self.database)) as db:
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            self.assertEqual(db.execute("SELECT count(*) FROM schema_migration").fetchone()[0],
                             len(MIGRATIONS))

    def test_failed_upgrade_rolls_back_schema_and_ledger(self):
        initialize(self.database)
        staged = Migration(len(MIGRATIONS) + 1, ("CREATE TABLE staged (id INTEGER)",))
        broken = Migration(staged.version + 1, ("INSERT INTO missing VALUES (1)",))
        with self.assertRaises(sqlite3.OperationalError):
            initialize(self.database, (*MIGRATIONS, staged, broken))
        with closing(connect(self.database)) as db:
            self.assertIsNone(db.execute(
                "SELECT name FROM sqlite_schema WHERE name = 'staged'"
            ).fetchone())
        initialize(self.database)

    def test_newer_ledger_is_rejected(self):
        newer = Migration(len(MIGRATIONS) + 1, ("CREATE TABLE future (id INTEGER)",))
        initialize(self.database, (*MIGRATIONS, newer))
        with self.assertRaises(MigrationError):
            initialize(self.database)
        initialize(self.database, (*MIGRATIONS, newer))
