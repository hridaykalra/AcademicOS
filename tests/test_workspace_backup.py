from contextlib import closing
from errno import ENOSPC
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from academicos.application.coursework import (
    read_coursework, save_coursework, due_instant, deliver_coursework_reminders,
)
from academicos.application.materials import material_target, read_materials, save_material
from academicos.application.syllabus import (
    accept_outline, add_child, archive_node, edit_node, move_node, read_note,
    read_syllabus, save_note, set_coverage, topic_history,
)
from academicos.application.workspace import (
    Record, Workspace, archive_record, create_workspace, save_record, select_semester,
)
from academicos.storage.backup import active_database, activate_restore, export_profile, stage_restore
from academicos.storage.database import MIGRATIONS, connect, initialize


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

    def test_workspace_years_scope_syllabus_materials_and_coverage(self):
        from academicos.application.syllabus import workspace_coverage

        write=self.workspace.write
        year1=write(create_workspace,"Year 1","2026-01-01","2026-12-31")
        first=write(save_record,"subject",Record(0,"Physics",year1,False))
        write(accept_outline,first,"Waves\n  Refraction","first")
        topic=read_syllabus(self.database,first)[3][0][0]
        write(set_coverage,topic,"covered","covered")
        self.assertEqual(workspace_coverage(self.database,year1),(1,1))
        year2=write(create_workspace,"Year 2","2027-01-01","2027-12-31")
        second=write(save_record,"subject",Record(0,"Optics",year2,False))
        self.assertEqual(self.workspace.snapshot()[1],year2)
        self.assertEqual([row[0] for row in read_syllabus(self.database,active_only=True)[0]],[second])
        self.assertEqual([row[0] for row in read_materials(self.database,active_only=True)[0]],[second])
        self.assertEqual(workspace_coverage(self.database,year2),(0,0))
        write(select_semester,year1)
        self.assertEqual(read_syllabus(self.database,active_only=True)[1],first)

    def test_full_profile_restore_keeps_two_years_and_study_data(self):
        from datetime import date
        from academicos.application.assignments import check_assignment, read_assignments, save_assignment
        from academicos.application.materials import add_pdfs, read_pdf_folders, save_pdf_folder
        from academicos.application.tasks import add_topic_task, change_task_state, read_tasks

        write = self.workspace.write
        first = write(create_workspace, "First", "2026-01-01", "2027-01-01")
        second = write(create_workspace, "Second", "2027-01-01", "2028-01-01")
        subject = write(save_record, "subject", Record(0, "Optics", first, False))
        write(accept_outline, subject, "Waves\n  Refraction", "waves")
        topic = read_syllabus(self.database, subject)[3][0][0]
        day = date(2026, 4, 1)
        task = write(add_topic_task, first, topic, day.isoformat())
        write(change_task_state, first, task, True)
        write(save_assignment, second, None, "Read chapter five")
        assignment = read_assignments(self.database, second)[0]["id"]
        write(check_assignment, second, assignment, True)
        folder = write(save_pdf_folder, subject, "Notes")
        pdf = self.profile / "Refraction.pdf"
        payload = b"%PDF-1.4\nAcademicOS backup fixture\n%%EOF"
        pdf.write_bytes(payload)
        write(add_pdfs, self.profile, subject, [pdf], folder)
        archive = self.profile / "all-workspaces.zip"
        export_profile(self.database, archive)

        restored_profile = self.profile / "restored-profile"
        restored_profile.mkdir()
        staged = restored_profile / "staged.sqlite3"
        counts = stage_restore(archive, staged)
        self.assertEqual((counts["semester"], counts["assignment"], counts["daily_task"], counts["pdf_folder"]),
                         (2, 1, 1, 1))
        restored = activate_restore(restored_profile, staged)
        self.assertEqual(read_syllabus(restored, subject)[3][0][0], topic)
        self.assertEqual(read_tasks(restored, first, day)[0][0]["done"], 1)
        self.assertEqual(read_pdf_folders(restored, subject), [(folder, "Notes")])
        row = read_materials(restored, subject)[3][0]
        self.assertEqual(material_target(restored_profile, row).read_bytes(), payload)
        self.assertEqual(read_assignments(restored, first), [])
        self.assertEqual(read_assignments(restored, second), [{"id": assignment, "title": "Read chapter five", "done": 1}])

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

    def test_outline_is_atomic_idempotent_and_tracks_only_leaves(self):
        self.populate()
        subject = self.workspace.snapshot()[0]["subject"][0].id
        with self.assertRaisesRegex(ValueError, "Line 2"):
            self.workspace.write(accept_outline, subject, "Waves\n    Refraction", "invalid")
        self.assertEqual(read_syllabus(self.database, subject)[2:], ([], []))
        for _ in range(2):
            self.workspace.write(accept_outline, subject, "Waves\n  Light\n    Refraction", "outline")
        _, _, units, topics = read_syllabus(self.database, subject)
        self.assertEqual(len(units), 1)
        parent, child = topics
        with self.assertRaisesRegex(ValueError, "syllabus leaf"):
            self.workspace.write(set_coverage, parent[0], "covered", "parent")
        for _ in range(2):
            self.workspace.write(set_coverage, child[0], "covered", "child")
        self.assertEqual(len(topic_history(self.database, child[0])), 1)
        self.assertEqual(read_syllabus(self.database, subject)[3][1][-1], "covered")

    def test_saved_syllabus_edits_preserve_ids_and_split_history(self):
        self.populate()
        write = self.workspace.write
        subject = self.workspace.snapshot()[0]["subject"][0].id
        write(accept_outline, subject, "Waves\n  Light\n  Sound", "outline-edit")
        light, sound = read_syllabus(self.database, subject)[3]
        write(edit_node, subject, "topic", light[0], "Visible light")
        write(move_node, subject, "topic", sound[0], -1)
        self.assertEqual([item[0] for item in read_syllabus(self.database, subject)[3]],
                         [sound[0], light[0]])
        write(save_note, subject, light[0], "Bring a prism")
        self.assertEqual(read_note(self.database, light[0]), "Bring a prism")
        write(set_coverage, light[0], "covered", "old-coverage")
        child = write(add_child, subject, "topic", light[0], "Refraction")
        self.assertEqual(read_syllabus(self.database, subject)[3][-1][-1], "pending")
        write(archive_node, subject, "topic", child, "return-to-leaf")
        self.assertEqual(read_syllabus(self.database, subject)[3][-1][-1], "pending")
        self.assertEqual([row[1] for row in topic_history(self.database, light[0])],
                         ["pending", "covered"])

    def test_export_rejects_a_live_database_destination(self):
        before = self.database.read_bytes()
        with self.assertRaises(ValueError):
            export_profile(self.database, self.database)
        self.assertEqual(self.database.read_bytes(), before)

    def test_failed_profile_pointer_swap_preserves_old_workspace(self):
        self.populate()
        before = self.workspace.snapshot()
        archive = self.profile / "backup.zip"
        export_profile(self.database, archive)
        staged = self.profile / "staged.sqlite3"
        stage_restore(archive, staged)
        import os
        replace = os.replace

        def fail_on_pointer(source, target):
            if target == self.profile / "CURRENT":
                raise OSError("simulated pointer failure")
            return replace(source, target)

        with patch("academicos.storage.backup.os.replace", side_effect=fail_on_pointer):
            with self.assertRaisesRegex(OSError, "pointer failure"):
                activate_restore(self.profile, staged)
        self.assertEqual(active_database(self.profile), self.database)
        self.assertEqual(Workspace(self.database).snapshot(), before)

    def test_managed_materials_deduplicate_and_restore_across_profiles(self):
        self.populate()
        subject = self.workspace.snapshot()[0]["subject"][0].id
        text = self.profile / "lecture.txt"
        text.write_text("Properties of light")
        write = self.workspace.write
        for title in ("Lecture","Duplicate reference"):
            write(save_material,self.profile,None,subject,None,title,"managed",str(text),"Optics, optICS")
        materials = read_materials(self.database,subject,"optics")[-1]
        self.assertEqual(len(materials),2)
        self.assertEqual(len(list((self.profile / "blobs").iterdir())),1)
        archive = self.profile / "materials.zip"
        export_profile(self.database,archive)
        other = self.profile / "other"
        other.mkdir()
        staged = other / "staged.sqlite3"
        self.assertEqual(stage_restore(archive,staged)["managed_files"],1)
        database = activate_restore(other,staged)
        row = read_materials(database,subject)[-1][0]
        self.assertEqual(material_target(other,row).read_text(),"Properties of light")

    def test_materials_reject_bad_schemes_and_report_missing_paths(self):
        self.populate()
        subject = self.workspace.snapshot()[0]["subject"][0].id
        write = self.workspace.write
        with self.assertRaisesRegex(ValueError,"HTTP or HTTPS"):
            write(save_material,self.profile,None,subject,None,"Unsafe","web","file:///tmp/other","")
        text = self.profile / "reference.txt"
        text.write_text("Notes")
        write(save_material,self.profile,None,subject,None,"Reference","path",str(text),"")
        text.unlink()
        with self.assertRaisesRegex(ValueError,"missing"):
            material_target(self.profile,read_materials(self.database,subject)[-1][0])

    def test_coursework_deadline_reminder_and_supporting_material(self):
        self.populate()
        write=self.workspace.write
        subject=self.workspace.snapshot()[0]["subject"][0].id
        task=write(save_coursework,None,subject,"practical","Measure focal length",
                   "2026-12-18",None,"open","Bring a ruler",60)
        write(save_material,self.profile,None,subject,None,"Guide","web",
              "https://example.org/lab","lab",task)
        row=read_coursework(self.database)[1][0]
        self.assertEqual(row["materials"],["Guide"])
        self.assertEqual(read_materials(self.database,subject,"focal")[-1][0]["coursework"],task)
        due=due_instant(row)
        self.assertEqual(write(deliver_coursework_reminders,due-3601),(0,due-3600))
        self.assertEqual(write(deliver_coursework_reminders,due-3600),(1,None))
        self.assertEqual(write(deliver_coursework_reminders,due),(0,None))
        for status in ("finished","submitted"):
            write(save_coursework,task,subject,"practical","Measure focal length",
                  "2026-12-19",None,status,"",60)
            self.assertEqual(write(deliver_coursework_reminders,due+86400),(0,None))
            self.assertEqual(read_coursework(self.database)[1][0]["status"],status)

    def test_restore_of_each_schema_generation_preserves_identity(self):
        for schema in range(1,len(MIGRATIONS)+1):
            with self.subTest(schema=schema),TemporaryDirectory(dir=self.profile) as directory:
                folder=Path(directory)
                old=folder/"old.sqlite3"
                initialize(old,MIGRATIONS[:schema])
                with closing(connect(old)) as db:
                    db.execute("INSERT INTO setting VALUES ('release-fixture',?)",(json.dumps(schema),))
                    if schema>=2:
                        db.execute("INSERT INTO course(id,name) VALUES (42,'Preserved programme')")
                backup=folder/"release.zip"
                export_profile(old,backup)
                if schema<=6:
                    with ZipFile(backup) as archive:
                        manifest=json.loads(archive.read("manifest.json"))
                        database=archive.read("academic.sqlite3")
                    manifest["format"]=1
                    manifest.pop("blobs")
                    with ZipFile(backup,"w") as archive:
                        archive.writestr("manifest.json",json.dumps(manifest))
                        archive.writestr("academic.sqlite3",database)
                staged=folder/"restore.sqlite3"
                stage_restore(backup,staged)
                with closing(connect(staged)) as db:
                    self.assertEqual(db.execute("SELECT max(version) FROM schema_migration").fetchone()[0],
                                     len(MIGRATIONS))
                    saved=db.execute("SELECT value_json FROM setting WHERE key='release-fixture'").fetchone()[0]
                    self.assertEqual(json.loads(saved),schema)
                    if schema>=2:
                        self.assertEqual(db.execute("SELECT name FROM course WHERE id=42").fetchone()[0],
                                         "Preserved programme")

    def test_disk_full_preserves_published_backup(self):
        self.populate()
        archive=self.profile/"backup.zip"
        export_profile(self.database,archive)
        original=archive.read_bytes()
        with patch("academicos.storage.backup.sync_file",side_effect=OSError(ENOSPC,"fixture disk full")):
            with self.assertRaises(OSError) as error:
                export_profile(self.database,archive)
        self.assertEqual(error.exception.errno,ENOSPC)
        self.assertEqual(archive.read_bytes(),original)
        self.assertEqual(stage_restore(archive,self.profile/"verified.sqlite3")["subject"],1)

    def test_unexpected_archive_member_never_changes_current_profile(self):
        archive = self.profile / "untrusted.zip"
        with ZipFile(archive, "w") as out:
            out.writestr("../escape", b"irrelevant")
        with self.assertRaisesRegex(ValueError, "exactly one manifest"):
            stage_restore(archive, self.profile / "staged.sqlite3")
        self.assertEqual(active_database(self.profile), self.database)
