from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from academicos.application.workspace import (
    Record, Workspace, archive_record, save_record, select_semester,
)
from academicos.storage.backup import active_database, activate_restore, export_profile, stage_restore
from academicos.storage.database import MIGRATIONS, initialize


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.profile = Path(directory.name)
        self.database = active_database(self.profile)
        initialize(self.database)
        self.workspace = Workspace(self.database)

    def populate(self):
        write = self.workspace.write
        course = write(save_record, "course", Record(0, "Science", None, False))
        year = write(save_record, "academic_year", Record(
            0, "2026–27", course, False, "2026-07-01", "2027-06-30"
        ))
        semester = write(save_record, "semester", Record(
            0, "Autumn", year, False, "2026-07-01", "2026-12-31"
        ))
        write(save_record, "subject", Record(0, "Optics", semester, False, code="PHY1"))
        write(select_semester, semester)
        return course, year, semester

    def test_edit_and_archive_preserve_history(self):
        course, year, semester = self.populate()
        with self.assertRaisesRegex(ValueError, "Adjust the teaching periods"):
            self.workspace.write(save_record, "academic_year", Record(
                year, "Short", course, False, "2026-09-01", "2027-06-30"
            ))
        self.workspace.write(save_record, "semester", Record(
            semester, "Fall", year, False, "2026-07-01", "2026-12-31"
        ))
        reopened = Workspace(self.database)
        self.assertEqual(reopened.snapshot()[0]["semester"][0].name, "Fall")
        self.workspace.write(archive_record, "course", course, True)
        self.assertIsNone(reopened.snapshot()[1])
        self.assertEqual(reopened.snapshot()[0]["subject"][0].name, "Optics")
        with self.assertRaisesRegex(ValueError, "active teaching period"):
            self.workspace.write(select_semester, semester)

    def test_backup_round_trip_preserves_ids_and_retains_previous_file(self):
        self.populate()
        before = self.workspace.snapshot()
        archive = self.profile / "portable.zip"
        export_profile(self.database, archive)
        staged = self.profile / "staged.sqlite3"
        counts = stage_restore(archive, staged)
        self.assertEqual(counts["subject"], 1)
        self.assertEqual(active_database(self.profile), self.database)
        restored = activate_restore(self.profile, staged)
        self.assertTrue(self.database.is_file())
        self.assertEqual(active_database(self.profile), restored)
        self.assertEqual(Workspace(restored).snapshot(), before)

    def test_previous_schema_is_upgraded_before_activation(self):
        old = self.profile / "old.sqlite3"
        initialize(old, MIGRATIONS[:1])
        archive = self.profile / "old.zip"
        initialize(old, before_upgrade=lambda: export_profile(old, archive))
        staged = self.profile / "staged.sqlite3"
        self.assertEqual(stage_restore(archive, staged)["subject"], 0)
        self.assertEqual(Workspace(staged).snapshot()[0]["subject"], ())

    def test_unexpected_archive_member_never_changes_current_profile(self):
        archive = self.profile / "untrusted.zip"
        with ZipFile(archive, "w") as out:
            out.writestr("../escape", b"irrelevant")
        with self.assertRaisesRegex(ValueError, "exactly one manifest"):
            stage_restore(archive, self.profile / "staged.sqlite3")
        self.assertEqual(active_database(self.profile), self.database)
