from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from academicos.application.materials import (
    add_pdfs, material_target, read_materials, read_pdf_folders, remove_pdf_folder, save_pdf_folder,
)
from academicos.application.syllabus import (
    accept_outline, edit_node, read_syllabus, read_topic_highlights, set_topic_highlights, split_topic,
    subject_counts, subject_coverages, workspace_coverage,
)
from academicos.application.tasks import add_topic_task, change_task_state, delete_task, read_tasks, save_task
from academicos.application.workspace import Record, Workspace, create_workspace, save_record
from academicos.storage.database import MIGRATIONS, connect, initialize

from test_documents import write_pdf


class DailyWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.profile = Path(self.directory.name)
        self.database = self.profile / "academic.sqlite3"
        self.write = Workspace(self.database).write

    def workspace(self, name):
        return self.write(create_workspace, name, "2026-01-01", "2027-01-01")

    def subject(self, workspace, name, syllabus):
        key = self.write(save_record, "subject", Record(0, name, workspace, False))
        self.write(accept_outline, key, syllabus, name)
        return key, read_syllabus(self.database, key)[3]

    def test_word_highlights_persist_and_remove_only_the_selected_text(self):
        initialize(self.database, migrations=MIGRATIONS[:12])
        year = self.workspace("First")
        subject, topics = self.subject(year, "Optics", "Waves\n  🔬Light waves")
        topic = topics[0][0]
        initialize(self.database)

        self.write(set_topic_highlights, [(topic, 2, 7)], True, "light")
        self.assertEqual(read_topic_highlights(self.database, subject), {topic: [(2, 7)]})
        self.assertEqual(workspace_coverage(self.database, year), (0, 1))
        self.write(set_topic_highlights, [(topic, 6, 13)], True, "overlap")
        self.write(set_topic_highlights, [(topic, 7, 8)], False, "only-space")
        self.assertEqual(read_topic_highlights(self.database, subject), {topic: [(2, 7), (8, 13)]})

        self.write(edit_node, subject, "topic", topic, "A 🔬Light waves")
        self.assertEqual(read_topic_highlights(self.database, subject), {topic: [(4, 9), (10, 15)]})
        self.write(set_topic_highlights, [(topic, 4, 9)], False, "remove-first")
        self.assertEqual(read_topic_highlights(self.database, subject), {topic: [(10, 15)]})
        self.assertEqual(workspace_coverage(self.database, year), (0, 1))
        self.write(set_topic_highlights, [(topic, 10, 15)], False, "remove-last")
        self.assertEqual(read_topic_highlights(self.database, subject), {})
        self.assertEqual(workspace_coverage(self.database, year), (0, 1))

    def test_coverage_counts_topics_and_remains_independent_of_task_state(self):
        initialize(self.database)
        first = self.workspace("First")
        subject, topics = self.subject(first, "Math", "Limits\n  Sequences\n  Series\n  Continuity")
        self.subject(first, "Physics", "Waves\n  Diffraction")
        second = self.workspace("Second")
        other, _ = self.subject(second, "Chemistry", "Matter\n  States of matter")
        day = date(2026, 5, 7)
        topic = topics[0][0]
        self.assertEqual(len(read_tasks(self.database, first, day)[1]), 3)
        key = self.write(add_topic_task, first, topic, day.isoformat())
        self.assertEqual(self.write(add_topic_task, first, topic, day.isoformat()), key)
        self.assertNotIn(topic, [row["id"] for row in read_tasks(self.database, first, day)[1]])
        self.assertEqual(len(read_tasks(self.database, second, day)[0]), 0)
        with self.assertRaises(ValueError):
            self.write(save_task, second, None, "Wrong year", day.isoformat(), other, topic)
        self.write(change_task_state, first, key, True)
        self.assertEqual(workspace_coverage(self.database, first), (0, 4))
        self.write(change_task_state, first, key, True, True)
        duplicate = self.write(save_task, first, None, "Practice again", day.isoformat(), subject, topic)
        self.write(change_task_state, first, duplicate, True, True)
        self.write(change_task_state, first, key, False)
        self.write(delete_task, first, duplicate)
        self.write(edit_node, subject, "unit", topics[0][1], "Calculus")
        self.write(edit_node, subject, "topic", topic, "Intro to sequences")
        self.assertEqual(workspace_coverage(self.database, first), (0, 4))
        self.assertEqual(workspace_coverage(self.database, second), (0, 1))
        self.assertEqual(subject_coverages(self.database, first)[0], (subject, "Math", 3, 0))

    def test_paste_boundaries_and_saved_split_preserve_the_old_task_link(self):
        from academicos.domain.outline import draft_pasted_syllabus, parse_outline, split_topic_text

        text = "UNIT I: Memory, files and I/O\n1. Scheduling (FCFS, SJF), starvation. Version 2.1; e.g. loopback."
        self.assertEqual([row.title for row in parse_outline(draft_pasted_syllabus(text))], [
            "UNIT I: Memory, files and I/O", "Scheduling (FCFS, SJF)", "starvation", "Version 2.1", "e.g. loopback"
        ])
        self.assertEqual(split_topic_text("IPv4 vs. IPv6, version 2.1, e.g. loopback."),
                         ["IPv4 vs. IPv6", "version 2.1", "e.g. loopback"])
        initialize(self.database)
        workspace = self.workspace("First")
        subject, topics = self.subject(workspace, "Math", "Limits\n  Sequences, Series")
        parent = topics[0][0]
        day = date(2026, 5, 7)
        task = self.write(add_topic_task, workspace, parent, day.isoformat())
        self.write(change_task_state, workspace, task, True, True)
        self.write(split_topic, subject, parent, ["Sequences", "Series"])
        self.assertEqual(workspace_coverage(self.database, workspace), (0, 2))
        self.write(save_task, workspace, task, "Review both", day.isoformat(), subject, parent)
        self.write(change_task_state, workspace, task, False)
        rows, suggestions = read_tasks(self.database, workspace, day)
        self.assertEqual([row["title"] for row in suggestions], ["Sequences", "Series"])
        self.assertEqual((rows[0]["topic"], rows[0]["can_cover"], rows[0]["done"]), (parent, 0, 0))
        with self.assertRaises(ValueError):
            self.write(split_topic, subject, parent, ["Duplicate", "Split"])

    def test_subject_counts_use_list_boundaries_for_saved_and_pasted_topics(self):
        from academicos.domain.outline import draft_pasted_syllabus, split_topic_text

        line = 'Limits,Series.Derivatives. "Supply, demand", f(x, y), 1,000 samples, 2.5 Hz.'
        expected = ["Limits", "Series", "Derivatives", '"Supply, demand"', "f(x, y)",
                    "1,000 samples", "2.5 Hz"]
        self.assertEqual(split_topic_text(line), expected)
        self.assertEqual(split_topic_text("www.example.org, notes.pdf. TCP/IP,,;"),
                         ["www.example.org", "notes.pdf", "TCP/IP"])
        initialize(self.database)
        year = self.workspace("First")
        legacy, rows = self.subject(year, "Existing", "Unit 1, basics\n  Group, heading\n    " + line)
        pasted, _ = self.subject(year, "Pasted", draft_pasted_syllabus("Unit 1, basics\n" + line))
        empty = self.write(save_record, "subject", Record(0, "Empty", year, False))
        self.assertEqual(subject_counts(self.database, year),
                         [(empty, "Empty", 0), (legacy, "Existing", 7), (pasted, "Pasted", 7)])
        self.write(edit_node, legacy, "topic", rows[-1][0], "Limits,Series")
        self.assertEqual(subject_counts(self.database, year)[1], (legacy, "Existing", 2))

    def test_pdf_folder_rejects_wrong_subject_and_invalid_batch(self):
        initialize(self.database)
        first = self.workspace("First")
        subject, _ = self.subject(first, "Math", "Limits\n  Sequences")
        second = self.workspace("Second")
        other, _ = self.subject(second, "History", "Period 1\n  Sources")
        folder = self.write(save_pdf_folder, subject, "Notes")
        pdf = self.profile / "notes.pdf"
        write_pdf(pdf, b"BT /F1 12 Tf 30 700 Td (Notes) Tj ET")
        bad = self.profile / "bad.pdf"
        bad.write_text("This is not a PDF.")
        with self.assertRaisesRegex(ValueError, "readable PDF"):
            self.write(add_pdfs, self.profile, subject, [pdf, bad], folder)
        self.assertEqual(read_materials(self.database, subject)[-1], [])
        with self.assertRaisesRegex(ValueError, "folder"):
            self.write(add_pdfs, self.profile, other, [pdf], folder)
        self.write(add_pdfs, self.profile, subject, [pdf], folder)
        self.write(add_pdfs, self.profile, other, [pdf])
        with self.assertRaises(ValueError):
            self.write(remove_pdf_folder, other, folder)
        self.write(remove_pdf_folder, subject, folder)
        self.assertEqual(read_pdf_folders(self.database, subject), [])
        self.assertEqual(read_materials(self.database, subject)[-1], [])
        self.assertTrue(material_target(self.profile, read_materials(self.database, other)[-1][0]).is_file())
        self.assertTrue(pdf.is_file())

    def test_same_name_pdf_uploads_are_distinguishable_and_retry_safe(self):
        from academicos.application.materials import library_file_counts, save_material

        initialize(self.database)
        year = self.workspace("First")
        other_year = self.workspace("Second")
        subject, _ = self.subject(year, "Math", "Limits\n  Sequences")
        folder = self.write(save_pdf_folder, subject, "Notes")
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.write(save_pdf_folder, subject, "notes")
        files = []
        for index in range(2):
            source = self.profile / str(index) / "Lecture.pdf"
            source.parent.mkdir()
            write_pdf(source, f"BT /F1 12 Tf 30 700 Td (Week {index}) Tj ET".encode())
            files.append(source)
        first, second = self.write(add_pdfs, self.profile, subject, files, folder)
        self.assertEqual(self.write(add_pdfs, self.profile, subject, files, folder), [])
        rows = read_materials(self.database, subject)[-1]
        self.assertEqual([(r["id"], r["title"]) for r in rows], [(first, "Lecture"), (second, "Lecture (2)")])
        self.assertEqual([material_target(self.profile, r).read_bytes() for r in rows],
                         [p.read_bytes() for p in files])
        self.write(save_material, self.profile, first, subject, None, "Week one", "managed", rows[0]["locator"], "")
        self.assertTrue(all(r["pdf_folder"] == folder for r in read_materials(self.database, subject)[-1]))
        self.assertEqual(len(self.write(add_pdfs, self.profile, subject, files[:1])), 1)
        self.assertEqual(library_file_counts(self.database, year), {subject: 3})
        self.assertEqual(library_file_counts(self.database, other_year), {})

    def test_upgrade_copies_existing_coursework_into_checklist(self):
        from academicos.application.coursework import save_coursework

        initialize(self.database, migrations=MIGRATIONS[:10])
        workspace = self.workspace("Existing year")
        subject, _ = self.subject(workspace, "History", "Period 1\n  Sources")
        self.write(save_coursework, None, subject, "assignment", "Archive review", "2026-05-06",
                   None, "open", "Notes preserved", None)
        initialize(self.database)
        tasks, _ = read_tasks(self.database, workspace, date(2026, 5, 7))
        self.assertEqual([(row["title"], row["done"], row["subject"]) for row in tasks],
                         [("Archive review", 0, subject)])
        with closing(connect(self.database)) as db:
            self.assertEqual(db.execute("SELECT detail FROM coursework").fetchone()[0], "Notes preserved")
