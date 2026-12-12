import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import patch

from test_documents import write_docx

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.pop("QT_QPA_PLATFORMTHEME", None)

from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox

from academicos.storage.database import initialize
from academicos.ui.coursework import CourseworkDialog
from academicos.ui.focus import OutcomeDialog
from academicos.ui.materials import MaterialDialog
from academicos.ui.plans import ExamDialog
from academicos.ui.shell import Shell
from academicos.ui.syllabus import OutlineDialog
from academicos.ui.timetable import ClassDialog
from academicos.ui.workspace import RecordDialog


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def wait_for(self, condition):
        deadline = monotonic() + 3
        while not condition() and monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(condition())

    def test_create_workspace_and_select_period(self):
        with TemporaryDirectory() as directory:
            profile = Path(directory)
            database = profile / "academic.sqlite3"
            initialize(database)
            shell = Shell(profile, database)
            shell.show()
            try:
                self.wait_for(shell.tabs.isEnabled)
                shell.tabs.setCurrentWidget(shell.editor)
                page = shell.editor
                for kind, title in (
                    ("course", "Science"), ("academic_year", "2026"),
                    ("semester", "Autumn"), ("subject", "Optics"),
                ):
                    self.assertTrue(page.add_buttons[kind].isEnabled())
                    page.add_buttons[kind].click()
                    dialog = next(item for item in reversed(page.findChildren(RecordDialog))
                                  if item.isVisible())
                    dialog.name.setText(title)
                    dialog.findChild(QDialogButtonBox).button(
                        QDialogButtonBox.StandardButton.Save
                    ).click()
                    self.wait_for(lambda: shell.tabs.isEnabled() and
                                  any(record.name == title for record in
                                      shell.workspace.snapshot()[0][kind]))
                    roots = page.tree
                    item = roots.findItems(title, self.match_flags())[0]
                    roots.setCurrentItem(item)
                page.tree.setCurrentItem(page.tree.currentItem().parent())
                page.select_button.click()
                self.wait_for(lambda: "1 active subjects" in shell.summary.text())
                self.assertIn("Autumn", shell.summary.text())
                shell.tabs.setCurrentWidget(shell.syllabus)
                self.wait_for(shell.tabs.isEnabled)
                shell.syllabus.import_button.click()
                draft = shell.syllabus.findChild(OutlineDialog)
                draft.draft.setPlainText("Waves\n  Light\n    Refraction\n  Polarisation")
                self.assertTrue(draft.save.isEnabled())
                draft.save.click()
                self.wait_for(lambda: shell.syllabus.progress.text() == "0 of 2 topics covered")
                topic = shell.syllabus.tree.findItems("Refraction", self.match_flags())[0]
                shell.syllabus.tree.setCurrentItem(topic)
                shell.syllabus.coverage.setCurrentIndex(2)
                shell.syllabus.change.click()
                self.wait_for(lambda: shell.syllabus.progress.text() == "1 of 2 topics covered")
                shell.tabs.setCurrentWidget(shell.focus)
                self.wait_for(shell.tabs.isEnabled)
                shell.focus.topic.setCurrentIndex(shell.focus.topic.findText("Refraction"))
                shell.focus.primary.setFocus()
                QTest.keyClick(shell.focus.primary, Qt.Key.Key_Space)
                self.wait_for(lambda: shell.focus.primary.text() == "&Pause")
                shell.focus.finish_button.setFocus()
                QTest.keyClick(shell.focus.finish_button, Qt.Key.Key_Space)
                self.wait_for(lambda: shell.focus.findChild(OutcomeDialog) is not None
                              and shell.tabs.isEnabled())
                outcome = shell.focus.findChild(OutcomeDialog)
                outcome.recall.setCurrentIndex(2)
                outcome.findChild(QDialogButtonBox).button(
                    QDialogButtonBox.StandardButton.Save
                ).click()
                self.wait_for(lambda: shell.focus.history.topLevelItemCount() == 1)
                shell.tabs.setCurrentWidget(shell.plan)
                self.wait_for(lambda: shell.plan.semester is not None and shell.tabs.isEnabled())
                shell.plan.exam_buttons[0].click()
                exam = shell.plan.findChild(ExamDialog)
                exam.title.setText("Physics final")
                exam.findChild(QDialogButtonBox).button(
                    QDialogButtonBox.StandardButton.Save
                ).click()
                self.wait_for(lambda: shell.plan.exams.topLevelItemCount() == 1)
                shell.plan.preview_requested.emit(shell.plan.semester, 25)
                self.wait_for(lambda: shell.plan.preview is not None)
                self.assertIn("minutes unscheduled", shell.plan.message.text())
                shell.tabs.setCurrentWidget(shell.materials)
                self.wait_for(shell.materials.buttons[0].isEnabled)
                shell.materials.buttons[0].click()
                material = shell.materials.findChild(MaterialDialog)
                material.title.setText("Lab reference")
                material.kind.setCurrentIndex(material.kind.findData("web"))
                material.locator.setText("https://example.org/optics")
                material.findChild(QDialogButtonBox).button(
                    QDialogButtonBox.StandardButton.Save
                ).click()
                self.wait_for(lambda: shell.materials.tree.topLevelItemCount() == 1)
                shell.tabs.setCurrentWidget(shell.coursework)
                self.wait_for(shell.coursework.buttons[0].isEnabled)
                shell.coursework.buttons[0].click()
                task = shell.coursework.findChild(CourseworkDialog)
                task.title.setText("Measure focal length")
                task.kind.setCurrentIndex(task.kind.findData("practical"))
                task.has_due.setChecked(True)
                task.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
                self.wait_for(lambda:shell.coursework.tree.topLevelItemCount()==1)
                self.assertEqual(shell.coursework.tree.topLevelItem(0).text(2),"Practical")
                shell.tabs.setCurrentIndex(0)
                self.wait_for(lambda:"Measure focal length" in shell.due_coursework.topLevelItem(0).text(0))
                shell.tabs.setCurrentWidget(shell.timetable)
                self.wait_for(shell.timetable.buttons[0].isEnabled)
                shell.timetable.buttons[0].click()
                class_form=shell.timetable.findChild(ClassDialog)
                class_form.title.setText("Optics tutorial")
                class_form.findChild(QDialogButtonBox).button(
                    QDialogButtonBox.StandardButton.Save
                ).click()
                self.wait_for(lambda:bool(shell.timetable.rules))
                self.assertEqual(next(iter(shell.timetable.rules.values()))["title"],"Optics tutorial")
                shell.tabs.setCurrentWidget(shell.reports)
                self.wait_for(lambda:shell.reports.data is not None and shell.tabs.isEnabled())
                self.assertIn("1 sessions finished",shell.reports.summary.text())
                self.assertEqual(shell.reports.sessions.topLevelItemCount(),1)






            finally:
                self.wait_for(shell.tabs.isEnabled)
                shell.close()

    def test_document_draft_is_reviewable_and_cancel_has_no_writes(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "outline.docx"
            write_docx(path, '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
                             '<w:r><w:t>Waves</w:t></w:r></w:p>')
            dialog = OutlineDialog(None)
            dialog.show()
            dialog.extract_file(str(path))
            self.wait_for(lambda: dialog.draft.toPlainText() == "Waves")
            self.assertIn("Paragraph 1",dialog.source.toPlainText())
            self.assertEqual(dialog.preview.topLevelItem(0).text(1),"Paragraph 1")
            dialog.reject()
            self.assertEqual(dialog.result(),dialog.DialogCode.Rejected)

    def test_plan_cancellation_control_remains_available_during_generation(self):
        from academicos.engines.planner import PlanningCancelled

        def pending(*args,cancelled,**kwargs):
            deadline=monotonic()+5
            while not cancelled() and monotonic()<deadline:
                from time import sleep
                sleep(.01)
            raise PlanningCancelled("Plan preview cancelled.")

        with TemporaryDirectory() as directory:
            profile=Path(directory)
            database=profile/"academic.sqlite3"
            initialize(database)
            shell=Shell(profile,database)
            shell.show()
            try:
                self.wait_for(shell.tabs.isEnabled)
                with patch("academicos.ui.shell.make_preview",side_effect=pending):
                    shell.preview_plan(1,25)
                    self.assertTrue(shell.cancel_generation.isVisible())
                    self.assertTrue(shell.cancel_generation.isEnabled())
                    QTest.mouseClick(shell.cancel_generation,Qt.MouseButton.LeftButton)
                    self.wait_for(shell.tabs.isEnabled)
                    self.assertIsNone(shell.plan.preview)
                    self.assertIn("cancelled",shell.statusBar().currentMessage())
            finally:
                self.wait_for(shell.tabs.isEnabled)
                shell.close()

    def test_key_controls_and_report_alternative_expose_accessible_names(self):
        with TemporaryDirectory() as directory:
            profile=Path(directory)
            database=profile/"academic.sqlite3"
            initialize(database)
            shell=Shell(profile,database)
            shell.show()
            try:
                self.wait_for(shell.tabs.isEnabled)
                for widget,expected in (
                    (shell.tabs,"AcademicOS navigation"),
                    (shell.editor.tree,"Academic workspace hierarchy"),
                    (shell.focus.history,"Recent FocusForge sessions"),
                    (shell.materials.search,"Search materials"),
                    (shell.timetable.tree,"Weekly class meetings"),
                    (shell.reports.days,"Daily focus"),
                ):
                    interface=QAccessible.queryAccessibleInterface(widget)
                    self.assertIsNotNone(interface)
                    self.assertEqual(interface.text(QAccessible.Text.Name),expected)
                self.assertIn("same values",QAccessible.queryAccessibleInterface(
                    shell.reports.chart).text(QAccessible.Text.Name))
            finally:
                shell.close()

    def test_compact_window_at_double_text_size(self):
        prior_font = self.app.font()
        larger_font = self.app.font()
        larger_font.setPointSizeF(prior_font.pointSizeF() * 2)
        self.app.setFont(larger_font)
        try:
            with TemporaryDirectory() as directory:
                profile = Path(directory)
                database = profile / "academic.sqlite3"
                initialize(database)
                shell = Shell(profile, database)
                shell.resize(800,600)
                shell.show()
                try:
                    self.wait_for(shell.tabs.isEnabled)
                    self.assertEqual(shell.size().toTuple(), (800,600))
                    shell.tabs.tabBar().setFocus()
                    QTest.keyClick(shell.tabs.tabBar(), Qt.Key.Key_Right)
                    self.assertIs(shell.tabs.currentWidget(), shell.editor)
                    self.assertTrue(shell.editor.tree.accessibleName())
                finally:
                    shell.close()
        finally:
            self.app.setFont(prior_font)

    @staticmethod
    def match_flags():
        from PySide6.QtCore import Qt
        return Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive
