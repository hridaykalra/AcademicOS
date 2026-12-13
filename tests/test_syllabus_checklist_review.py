import os
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.pop("QT_QPA_PLATFORMTHEME", None)

from PySide6.QtWidgets import QApplication

from academicos.application.syllabus import (
    accept_outline, append_unit_topics, read_original_pastes, read_syllabus, topic_history,
    workspace_coverage,
)
from academicos.application.tasks import add_topic_task, change_task_state
from academicos.application.workspace import Record, Workspace, create_workspace, save_record
from academicos.domain.outline import draft_pasted_syllabus
from academicos.storage.database import initialize
from academicos.ui.syllabus import PasteSyllabusDialog, SyllabusPage
from academicos.ui.today import TaskDialog


class ChecklistReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_reviewed_topics_append_once_to_existing_unit(self):
        source = "1. Module — IV: Methods\n▪Counting to 1,000; Scaling\n•Sampling"
        dialog = PasteSyllabusDialog(None, subject_name="Math", unit_title="Statistics")
        dialog.original.setPlainText(source)
        dialog.review()
        self.assertEqual(dialog.draft.outline(), "Statistics\n  Counting to 1,000\n  Scaling\n  Sampling")
        with TemporaryDirectory() as tmp:
            db = Path(tmp) / "academic.sqlite3"
            initialize(db)
            write = Workspace(db).write
            year = write(create_workspace, "Year", "2026-01-01", "2027-01-01")
            subject = write(save_record, "subject", Record(0, "Math", year, False))
            write(accept_outline, subject, "Statistics\n  Mean", "first")
            units, topics = read_syllabus(db, subject)[2:]
            unit = units[0][0]
            task = write(add_topic_task, year, topics[0][0], date.today().isoformat())
            for _ in range(2):
                write(change_task_state, year, task, True, True)
                write(append_unit_topics, subject, unit, dialog.draft.outline(), "second", source)
            self.assertEqual(workspace_coverage(db, year), (0, 4))
            self.assertEqual(topic_history(db, topics[0][0]), [])
            self.assertEqual(read_original_pastes(db, subject), [source])
            self.assertEqual(read_syllabus(db, subject)[2], units)
        dialog.close()

    def test_subject_page_counts_phrases_without_changing_saved_text(self):
        page = SyllabusPage()
        self.addCleanup(page.close)
        title = "Limits, series. Integration."
        page.refresh(([(2, "Math", "Year")], 2, [(3, "Methods, applications")],
                      [(4, 3, None, title, "pending")]), workspace=1)
        self.assertEqual(page.topic_summary.text(), "3 topics")
        self.assertEqual(page.tree.topLevelItem(0).child(0).text(0), title)

    def test_unit_action_keeps_the_selected_destination_on_retry_and_cancel(self):
        page = SyllabusPage()
        page.refresh(([(2, "Math", "Year")], 2, [(3, "Methods"), (4, "Practice")], []),
                     workspace=1)
        page.tree.setCurrentItem(page.tree.topLevelItem(1))
        writes = []
        page.write_requested.connect(lambda *args: writes.append(args))
        page.paste_topics_button.click()
        dialog = page.findChild(PasteSyllabusDialog)
        dialog.original.setPlainText("Worked examples")
        dialog.review()
        dialog.save_button.click()
        command, args, callback = writes.pop()
        self.assertIs(command, append_unit_topics)
        self.assertEqual(args[:3], (2, 4, "Practice\n  Worked examples"))
        callback(None, "Could not save")
        self.assertTrue(dialog.isVisible())
        self.assertEqual(dialog.error.text(), "Could not save")
        self.assertEqual(dialog.original.toPlainText(), "Worked examples")
        dialog.reject()
        self.assertEqual(writes, [])
        page.close()

    def test_preview_rejects_multiple_units_for_single_destination(self):
        dialog = PasteSyllabusDialog(None, unit_title="Methods")
        dialog.original.setPlainText("Unit 1\nFirst\nUnit 2\nSecond")
        dialog.review()
        self.assertFalse(dialog.save_button.isEnabled())
        self.assertIn("one unit", dialog.error.text())
        dialog.close()
        with self.assertRaisesRegex(ValueError, "10,000"):
            draft_pasted_syllabus("Topic\n" * 10_001)

    def test_topic_suggestion_tracks_selection_until_student_edits_title(self):
        choices = ([(1, "Math")], [(8, 1, "Counting", "Statistics"), (9, 1, "Sampling", "Statistics")])
        dialog = TaskDialog(None, choices, subject=1, topic=8)
        self.assertEqual(dialog.title.text(), "Counting")
        dialog.topic.setCurrentIndex(dialog.topic.findData(9))
        self.assertEqual(dialog.title.text(), "Sampling")
        dialog.title.setText("Practice exercises")
        dialog.topic.setCurrentIndex(dialog.topic.findData(8))
        self.assertEqual(dialog.title.text(), "Practice exercises")
        dialog.close()
