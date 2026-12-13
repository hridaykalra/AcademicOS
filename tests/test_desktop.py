import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import patch

from test_documents import write_docx, write_pdf

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.pop("QT_QPA_PLATFORMTHEME", None)

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QTimer, Qt
from PySide6.QtGui import QAccessible, QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QCheckBox, QFileDialog, QInputDialog, QMessageBox

from academicos.application.syllabus import workspace_coverage
from academicos.storage.database import initialize
from academicos.ui.coursework import CourseworkDialog
from academicos.ui.today import TaskDialog
from academicos.ui.focus import OutcomeDialog
from academicos.ui.materials import MaterialDialog
from academicos.ui.plans import ExamDialog
from academicos.ui.shell import Shell
from academicos.ui.syllabus import HIGHLIGHT_RANGES, OutlineDialog, PasteSyllabusDialog
from academicos.ui.timetable import ClassDialog
from academicos.ui.workspace import RecordDialog, YearDialog


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def tearDown(self):
        # Dispose test-owned windows while Qt can still deliver deletion events.
        windows = [widget for widget in self.app.topLevelWidgets()
                   if isinstance(widget, (Shell, QDialog)) and widget.parentWidget() is None]
        for window in windows:
            if window.isVisible():
                window.close()
            window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def wait_for(self, condition):
        deadline = monotonic() + 6
        while not condition() and monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(condition())

    def coverage(self, shell):
        return workspace_coverage(shell.workspace.database, shell.active_workspace)

    def open_first_subject(self, shell):
        shell.navigation.setCurrentWidget(shell.syllabus)
        self.wait_for(shell.is_idle)
        self.assertIsNone(shell.syllabus.subject.currentData())
        self.assertTrue(shell.syllabus.cards.isVisible())
        card = shell.syllabus.cards.item(0)
        position = shell.syllabus.cards.visualItemRect(card).center()
        QTest.mouseClick(shell.syllabus.cards.viewport(), Qt.MouseButton.LeftButton, pos=position)
        self.wait_for(lambda: shell.is_idle() and shell.syllabus.subject.currentData() is not None)
        self.assertFalse(shell.syllabus.cards.isVisible())

    def test_create_workspace_and_select_period(self):
        with TemporaryDirectory() as directory:
            profile = Path(directory)
            database = profile / "academic.sqlite3"
            initialize(database)
            shell = Shell(profile, database)
            shell.show()
            try:
                self.wait_for(shell.is_idle)
                shell.navigation.setCurrentWidget(shell.editor)
                self.assertIs(shell.navigation.currentWidget(),shell.editor)
                self.wait_for(shell.is_idle)
                page = shell.editor
                page.detail_control.setChecked(True)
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
                    self.wait_for(lambda: shell.is_idle() and
                                  any(record.name == title for record in
                                      shell.workspace.snapshot()[0][kind]))
                    roots = page.tree
                    item = roots.findItems(title, self.match_flags())[0]
                    roots.setCurrentItem(item)
                page.tree.setCurrentItem(page.tree.currentItem().parent())
                page.select_button.click()
                self.wait_for(lambda: shell.today.summary.text() == "Autumn")
                self.assertEqual(shell.today.values["subjects"].text(), "1")
                self.open_first_subject(shell)
                self.wait_for(shell.is_idle)
                shell.syllabus.import_button.click()
                draft = shell.syllabus.findChild(OutlineDialog)
                draft.draft.setPlainText("Waves\n  Light\n    Refraction\n  Polarisation")
                self.assertTrue(draft.save.isEnabled())
                draft.save.click()
                self.wait_for(lambda: shell.is_idle() and self.coverage(shell) == (0, 2))
                topic = shell.syllabus.tree.findItems("Refraction", self.match_flags())[0]
                shell.syllabus.tree.setCurrentItem(topic)
                shell.syllabus.highlight_action.trigger()
                self.wait_for(lambda: shell.is_idle() and self.coverage(shell) == (1, 2))
                shell.navigation.setCurrentWidget(shell.focus)
                self.wait_for(shell.is_idle)
                shell.focus.topic.setCurrentIndex(shell.focus.topic.findText("Refraction"))
                shell.focus.primary.setFocus()
                QTest.keyClick(shell.focus.primary, Qt.Key.Key_Space)
                self.wait_for(lambda: shell.focus.primary.text() == "&Pause")
                shell.focus.finish_button.setFocus()
                QTest.keyClick(shell.focus.finish_button, Qt.Key.Key_Space)
                self.wait_for(lambda: shell.focus.findChild(OutcomeDialog) is not None
                              and shell.is_idle())
                outcome = shell.focus.findChild(OutcomeDialog)
                outcome.recall.setCurrentIndex(2)
                outcome.findChild(QDialogButtonBox).button(
                    QDialogButtonBox.StandardButton.Save
                ).click()
                self.wait_for(lambda: shell.focus.history.topLevelItemCount() == 1)
                shell.navigation.setCurrentWidget(shell.plan)
                self.wait_for(lambda: shell.plan.semester is not None and shell.is_idle())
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
                shell.navigation.setCurrentWidget(shell.materials)
                self.wait_for(lambda:shell.is_idle() and shell.materials.folders.count()==1)
                shell.materials.folders.setCurrentRow(0)
                shell.materials.folders.itemClicked.emit(shell.materials.folders.currentItem())
                self.wait_for(shell.is_idle)
                shell.materials.add_button.click()
                material = shell.materials.findChild(MaterialDialog)
                material.title.setText("Lab reference")
                material.kind.setCurrentIndex(material.kind.findData("web"))
                material.locator.setText("https://example.org/optics")
                material.findChild(QDialogButtonBox).button(
                    QDialogButtonBox.StandardButton.Save
                ).click()
                self.wait_for(lambda: shell.materials.tree.topLevelItemCount() == 1)
                shell.navigation.setCurrentWidget(shell.coursework)
                self.wait_for(shell.coursework.add_button.isEnabled)
                shell.coursework.add_button.click()
                task = shell.coursework.findChild(CourseworkDialog)
                task.title.setText("Measure focal length")
                task.kind.setCurrentIndex(task.kind.findData("practical"))
                task.has_due.setChecked(True)
                task.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
                self.wait_for(lambda:shell.coursework.tree.topLevelItemCount()==1)
                self.assertEqual(shell.coursework.tree.topLevelItem(0).text(2),"Practical")
                shell.navigation.setCurrentWidget(shell.timetable)
                self.wait_for(shell.timetable.add_button.isEnabled)
                shell.timetable.add_button.click()
                class_form=shell.timetable.findChild(ClassDialog)
                class_form.title.setText("Optics tutorial")
                class_form.findChild(QDialogButtonBox).button(
                    QDialogButtonBox.StandardButton.Save
                ).click()
                self.wait_for(lambda:bool(shell.timetable.rules))
                self.assertEqual(next(iter(shell.timetable.rules.values()))["title"],"Optics tutorial")
                shell.navigation.setCurrentWidget(shell.reports)
                self.wait_for(lambda:shell.reports.data is not None and shell.is_idle())
                self.assertEqual(shell.reports.metrics[1].text(),"1")
                self.assertEqual(shell.reports.sessions.topLevelItemCount(),1)






            finally:
                self.wait_for(shell.is_idle)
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
                self.wait_for(shell.is_idle)
                with patch("academicos.ui.shell.make_preview",side_effect=pending):
                    shell.preview_plan(1,25)
                    self.assertTrue(shell.cancel_generation.isVisible())
                    self.assertTrue(shell.cancel_generation.isEnabled())
                    QTest.mouseClick(shell.cancel_generation,Qt.MouseButton.LeftButton)
                    self.wait_for(shell.is_idle)
                    self.assertIsNone(shell.plan.preview)
                    self.assertIn("cancelled",shell.statusBar().currentMessage())
            finally:
                self.wait_for(shell.is_idle)
                shell.close()

    def test_key_controls_and_report_alternative_expose_accessible_names(self):
        with TemporaryDirectory() as directory:
            profile=Path(directory)
            database=profile/"academic.sqlite3"
            initialize(database)
            shell=Shell(profile,database)
            shell.show()
            try:
                self.wait_for(shell.is_idle)
                for widget,expected in (
                    (shell.navigation,"AcademicOS navigation"),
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

    def test_legacy_due_review_can_start_a_focus_session(self):
        from datetime import date,timedelta
        from academicos.application.revisions import read_revisions, request_review
        from academicos.application.syllabus import accept_outline,read_syllabus
        from academicos.application.workspace import Record,Workspace,save_record,select_semester

        with TemporaryDirectory() as directory:
            profile=Path(directory)
            database=profile/"academic.sqlite3"
            initialize(database)
            write=Workspace(database).write
            today=date.today()
            course=write(save_record,"course",Record(0,"Science",None,False))
            first,last=str(today-timedelta(days=10)),str(today+timedelta(days=30))
            year=write(save_record,"academic_year",Record(0,"Year",course,False,first,last))
            period=write(save_record,"semester",Record(0,"Term",year,False,first,last))
            subject=write(save_record,"subject",Record(0,"Optics",period,False))
            write(select_semester,period)
            write(accept_outline,subject,"Waves\n  Interference","review-setup")
            topic=read_syllabus(database,subject)[3][0][0]
            write(request_review,topic,"review-request")
            shell=Shell(profile,database)
            shell.show()
            try:
                self.wait_for(shell.is_idle)
                self.assertEqual(shell.navigation.period.currentText(),"Term")
                shell.start_review(read_revisions(database, period)[0][0])
                self.wait_for(lambda:shell.focus.active is not None and shell.is_idle())
                self.assertEqual(shell.focus.active["topic"],topic)
                self.assertEqual(shell.focus.active["purpose"],"review")
                shell.focus.primary.click()
                self.wait_for(lambda:shell.focus.active["state"]=="paused" and shell.is_idle())
            finally:
                self.wait_for(shell.is_idle)
                shell.close()

    def test_workspace_checklist_and_pdf_workflow_at_laptop_size(self):
        from academicos.application.materials import read_materials
        from academicos.application.syllabus import read_original_pastes
        from academicos.application.tasks import read_tasks

        with TemporaryDirectory() as directory:
            profile = Path(directory)
            database = profile / "academic.sqlite3"
            initialize(database)
            pdfs = [profile / "Wave notes.pdf", profile / "Wave slides.pdf"]
            for pdf in pdfs:
                write_pdf(pdf, b"BT /F1 12 Tf 30 700 Td (Wave notes) Tj ET")
            shell = Shell(profile, database)
            shell.resize(1366, 768)
            shell.show()

            def save(dialog):
                dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()

            def current_dialog(parent, kind):
                return next((dialog for dialog in parent.findChildren(kind) if dialog.isVisible()), None)

            def create_workspace(name):
                shell.navigation.setCurrentWidget(shell.study_tasks)
                self.wait_for(shell.is_idle)
                if shell.active_workspace is None:
                    shell.study_tasks.primary.click()
                else:
                    shell.navigation.workspace_actions[0].trigger()
                year = current_dialog(shell.editor, YearDialog)
                year.name.setText(name)
                save(year)
                self.wait_for(lambda: shell.is_idle() and shell.navigation.period.currentText() == name)
                self.assertEqual(shell.study_tasks.primary.text(), "Add your first subject")
                return shell.active_workspace

            try:
                self.wait_for(shell.is_idle)
                self.assertEqual(shell.size().toTuple(), (1366, 768))
                navigation = shell.navigation
                self.assertEqual([navigation.list.item(i).text() for i in range(navigation.list.count())],
                                 ["Today", "Subjects", "PDFs", "Assignments", "Study Plan", "FocusForge", "Study Tasks"])
                self.assertIs(navigation.year_controls.parentWidget(), navigation.sidebar)
                self.assertFalse(hasattr(navigation, "add_control"))
                first = create_workspace("2026–2027")
                self.assertIs(navigation.currentWidget(), shell.today)
                self.assertEqual(shell.today.values["subjects"].text(), "0")
                navigation.setCurrentWidget(shell.study_tasks)
                self.wait_for(shell.is_idle)
                shell.study_tasks.primary.click()
                subject_dialog = current_dialog(shell.editor, RecordDialog)
                subject_dialog.name.setText("Operating Systems")
                save(subject_dialog)
                self.wait_for(lambda: shell.is_idle() and shell.syllabus.subject.currentData() is not None)
                subject = shell.syllabus.subject.currentData()
                self.assertTrue(shell.syllabus.pdf_button.isVisible())
                shell.syllabus.pdf_button.click()
                self.wait_for(lambda: shell.is_idle() and shell.materials.subject.currentData() == subject)
                self.assertEqual(shell.materials.tree.topLevelItemCount(), 0)
                self.open_first_subject(shell)
                self.assertTrue(shell.syllabus.add_content.isVisible())
                original = ("UNIT I: Introduction\nOperating system basics\nSystem calls\n\n"
                            "Unit 2: Processes\nProcesses and threads; CPU scheduling")
                shell.syllabus.paste_button.click()
                self.wait_for(lambda: current_dialog(shell.syllabus, PasteSyllabusDialog) is not None)
                draft = current_dialog(shell.syllabus, PasteSyllabusDialog)
                draft.original.setPlainText(original)
                self.assertFalse(draft.save_button.isEnabled())
                draft.review()
                self.assertIn("  CPU scheduling", draft.draft.outline())
                processes = draft.draft.topLevelItem(1)
                processes.setText(0, "Unit 2: Process management")
                processes.child(0).setText(0, "Processes")
                draft.draft.row(processes, "Threads", 1)
                save(draft)
                self.wait_for(lambda: shell.is_idle() and shell.syllabus.tree.topLevelItemCount() == 2)
                self.assertEqual(shell.syllabus.tree.topLevelItem(1).childCount(), 3)
                self.assertEqual(read_original_pastes(database, subject), [original])
                self.assertEqual(self.coverage(shell), (0, 5))

                topic = shell.syllabus.tree.topLevelItem(0).child(0)
                topic_id = topic.data(0, Qt.ItemDataRole.UserRole)[0]
                shell.syllabus.tree.setCurrentItem(topic)
                shell.syllabus.add_today.click()
                self.wait_for(shell.is_idle)
                shell.navigation.setCurrentWidget(shell.study_tasks)
                self.wait_for(shell.is_idle)
                self.assertLessEqual(shell.study_tasks.suggestions.topLevelItemCount(), 3)
                self.assertEqual(len(read_tasks(database, first)[0]), 1)
                item = shell.study_tasks.tasks.topLevelItem(0)
                shell.study_tasks.tasks.setCurrentItem(item)
                item.setCheckState(0, Qt.CheckState.Checked)
                self.wait_for(shell.is_idle)
                self.assertIn("0 of 5", shell.study_tasks.coverage.text())
                self.assertEqual(shell.study_tasks.selected()["done"], 1)
                self.assertEqual(shell.today.values["due"].text(), "1 of 1 complete")
                shell.study_tasks.cover_button.click()
                self.wait_for(lambda: shell.is_idle() and "1 of 5" in shell.study_tasks.coverage.text())
                self.assertFalse(shell.study_tasks.cover_button.isVisible())
                self.assertTrue(shell.study_tasks.covered_status.isVisible())
                item = shell.study_tasks.tasks.currentItem()
                item.setCheckState(0, Qt.CheckState.Unchecked)
                self.wait_for(lambda: shell.is_idle() and not shell.study_tasks.selected()["done"])
                self.assertIn("1 of 5", shell.study_tasks.coverage.text())
                self.assertEqual(shell.study_tasks.selected()["topic"], topic_id)

                shell.study_tasks.suggestions.itemWidget(shell.study_tasks.suggestions.topLevelItem(0), 2).click()
                self.wait_for(lambda: shell.is_idle() and len(read_tasks(database, first)[0]) == 2)
                shell.study_tasks.new_task.click()
                self.wait_for(lambda: current_dialog(shell, TaskDialog) is not None)
                task = current_dialog(shell, TaskDialog)
                task.title.setText("Submit assignment")
                task.day.setDate(task.day.date().addDays(-1))
                save(task)
                self.wait_for(lambda: shell.is_idle() and len(read_tasks(database, first)[0]) == 3)
                self.assertEqual(shell.study_tasks.tasks.topLevelItem(0).text(0), "Submit assignment")
                checklist = shell.study_tasks.tasks
                target = checklist.topLevelItem(0)
                other = checklist.topLevelItem(1)
                other_title = other.text(0)
                checklist.setCurrentItem(other)
                location = checklist.visualItemRect(target).center()
                event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, location,
                                          checklist.viewport().mapToGlobal(location))
                QApplication.sendEvent(checklist.viewport(), event)
                menu = shell.study_tasks.task_actions.menu()
                self.assertTrue(menu.isVisible())
                self.assertIs(checklist.currentItem(), target)
                edit = next(action for action in menu.actions() if action.text() == "Edit task…")
                QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(edit).center())
                self.wait_for(lambda: current_dialog(shell, TaskDialog) is not None)
                task = current_dialog(shell, TaskDialog)
                self.assertEqual(task.title.text(), "Submit assignment")
                task.title.setText("Submit lab assignment")
                save(task)
                self.wait_for(lambda: shell.is_idle() and
                              shell.study_tasks.tasks.topLevelItem(0).text(0) == "Submit lab assignment")
                self.assertEqual(checklist.topLevelItem(1).text(0), other_title)
                checklist.setFocus()
                QTest.keyClick(checklist, Qt.Key.Key_F2)
                self.wait_for(lambda: current_dialog(shell, TaskDialog) is not None)
                current_dialog(shell, TaskDialog).reject()
                self.wait_for(shell.is_idle)
                shell.study_tasks.tasks.currentItem().setCheckState(0, Qt.CheckState.Checked)
                self.wait_for(lambda: shell.is_idle() and shell.study_tasks.selected()["done"])
                shell.study_tasks.tasks.currentItem().setCheckState(0, Qt.CheckState.Unchecked)
                self.wait_for(lambda: shell.is_idle() and not shell.study_tasks.selected()["done"])
                with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
                    shell.study_tasks.remove_selected()
                self.wait_for(lambda: shell.is_idle() and len(read_tasks(database, first)[0]) == 2)

                self.open_first_subject(shell)
                self.wait_for(shell.is_idle)
                self.assertEqual(self.coverage(shell), (1, 5))
                self.assertEqual(shell.syllabus.tree.columnCount(), 1)
                tree = shell.syllabus.tree
                first_topic = tree.topLevelItem(0).child(1)
                last_topic = tree.topLevelItem(1).child(1)
                first_rect = tree.visualRect(tree.indexFromItem(first_topic))
                last_rect = tree.visualRect(tree.indexFromItem(last_topic))
                start = QPoint(first_rect.left() + 8, first_rect.center().y())
                end = QPoint(last_rect.left() + 90, last_rect.center().y())
                QTest.mousePress(tree.viewport(), Qt.MouseButton.LeftButton, pos=start)
                QTest.mouseMove(tree.viewport(), end)
                QTest.mouseRelease(tree.viewport(), Qt.MouseButton.LeftButton, pos=end)
                self.assertTrue(shell.syllabus.topic_menu.isVisible())
                self.assertEqual(len(shell.syllabus.highlighted_topics()), 3)
                shell.syllabus.topic_menu.hide()
                shell.syllabus.highlight_action.trigger()
                self.wait_for(lambda: shell.is_idle() and self.coverage(shell) == (4, 5))
                QTest.mousePress(tree.viewport(), Qt.MouseButton.LeftButton, pos=start)
                QTest.mouseMove(tree.viewport(), end)
                QTest.mouseRelease(tree.viewport(), Qt.MouseButton.LeftButton, pos=end)
                shell.syllabus.topic_menu.hide()
                shell.syllabus.unhighlight_action.trigger()
                self.wait_for(lambda: shell.is_idle() and self.coverage(shell) == (1, 5))
                uncovered = shell.syllabus.tree.topLevelItem(0).child(1)
                with patch("academicos.ui.syllabus.set_topic_highlights", side_effect=ValueError("Coverage could not be saved.")):
                    shell.syllabus.tree.setCurrentItem(uncovered)
                    shell.syllabus.highlight_action.trigger()
                    self.wait_for(shell.is_idle)
                self.assertEqual(uncovered.data(0, Qt.ItemDataRole.UserRole)[1], "pending")
                self.assertIn("could not be saved", shell.syllabus.coverage_feedback.text())
                self.assertEqual(self.coverage(shell), (1, 5))
                shell.syllabus.pdf_button.click()
                self.wait_for(lambda: shell.is_idle() and shell.materials.subject.currentData() == subject)
                self.assertFalse(shell.materials.new_folder_button.visibleRegion().isEmpty())
                with patch.object(QInputDialog, "getText", return_value=("Notes", True)):
                    shell.materials.new_folder_button.click()
                    self.wait_for(lambda: shell.is_idle() and shell.materials.folder is not None)
                self.assertEqual(shell.materials.breadcrumb.text(), "PDFs / Operating Systems / Notes")
                with patch.object(QFileDialog, "getOpenFileNames", return_value=([str(p) for p in pdfs], "PDF files")):
                    shell.materials.pdf_button.click()
                    self.wait_for(lambda: shell.is_idle() and shell.materials.tree.topLevelItemCount() == 2)
                for pdf in pdfs:
                    pdf.unlink()
                self.assertEqual(len(read_materials(database, subject)[-1]), 2)
                shell.close()
                shell = Shell(profile, database)
                shell.resize(1366, 768)
                shell.show()
                self.wait_for(lambda: shell.is_idle() and shell.active_workspace == first)
                shell.navigation.setCurrentWidget(shell.materials)
                self.wait_for(lambda: shell.is_idle() and shell.materials.folders.count() == 1)
                shell.materials.folders.setCurrentRow(0)
                shell.materials.folders.itemClicked.emit(shell.materials.folders.currentItem())
                self.wait_for(lambda: shell.is_idle() and shell.materials.tree.topLevelItemCount() == 1)
                folder = shell.materials.tree.topLevelItem(0)
                self.assertEqual((folder.text(0), folder.text(1)), ("Notes", "Folder"))
                shell.materials.tree.setCurrentItem(folder)
                shell.materials.open_button.click()
                self.assertEqual(shell.materials.tree.topLevelItemCount(), 2)
                shell.materials.tree.setCurrentItem(shell.materials.tree.topLevelItem(0))
                with patch("academicos.ui.materials.show_pdf_preview", return_value=False), patch(
                        "academicos.ui.materials.QDesktopServices.openUrl", return_value=True) as opened:
                    shell.materials.open_button.click()
                    self.assertTrue(Path(opened.call_args.args[0].toLocalFile()).read_bytes().startswith(b"%PDF-"))
                destination = profile / "Downloaded.pdf"
                with patch.object(QFileDialog, "getSaveFileName", return_value=(str(destination), "PDF files")):
                    shell.materials.download_button.click()
                    self.wait_for(lambda: shell.is_idle() and destination.is_file())
                self.assertTrue(destination.read_bytes().startswith(b"%PDF-"))
                with patch.object(QInputDialog, "getText", return_value=("Renamed notes", True)):
                    shell.materials.rename_file()
                    self.wait_for(lambda: shell.is_idle() and
                                  "Renamed notes" in [row["title"] for row in read_materials(database, subject)[-1]])

                second = create_workspace("Second Year")
                self.assertNotEqual(first, second)
                self.assertEqual(shell.study_tasks.tasks.topLevelItemCount(), 0)
                self.assertEqual(shell.study_tasks.suggestions.topLevelItemCount(), 0)
                self.assertEqual(shell.today.values["coverage"].text(), "No syllabus")
                shell.navigation.setCurrentWidget(shell.materials)
                self.wait_for(lambda: shell.is_idle() and shell.materials.folders.count() == 0)
                combo = shell.navigation.period
                combo.setCurrentIndex(combo.findData(first))
                combo.activated.emit(combo.currentIndex())
                self.wait_for(lambda: shell.is_idle() and shell.active_workspace == first)
                self.assertIn("1 of 5", shell.study_tasks.coverage.text())
                self.assertEqual(shell.today.values["coverage"].text(), "1 of 5 · 20%")
                self.assertEqual(len(read_tasks(database, first)[0]), 2)
                with patch.object(QInputDialog, "getText", return_value=("Renamed year", True)):
                    shell.rename_active_workspace()
                    self.wait_for(lambda: shell.is_idle() and combo.currentText() == "Renamed year")
                self.assertEqual(shell.active_workspace, first)

                shell.resize(800, 600)
                self.wait_for(lambda: shell.navigation.compact)
                self.assertFalse(shell.navigation.page_title.visibleRegion().isEmpty())
                self.assertFalse(combo.visibleRegion().isEmpty())
                self.open_first_subject(shell)
                self.wait_for(shell.is_idle)
                scroll = shell.navigation.stack.currentWidget()
                scroll.ensureWidgetVisible(shell.syllabus.paste_button)
                self.assertFalse(shell.syllabus.paste_button.visibleRegion().isEmpty())
            finally:
                self.wait_for(shell.is_idle)
                shell.close()

    def test_add_pdf_setup_and_workspace_assignment_checklist(self):
        from academicos.application.assignments import read_assignments
        from academicos.application.workspace import create_workspace

        with TemporaryDirectory() as directory:
            profile = Path(directory)
            database = profile / "academic.sqlite3"
            initialize(database)
            shell = Shell(profile, database)
            shell.show()
            try:
                self.wait_for(shell.is_idle)
                shell.navigation.setCurrentWidget(shell.assignments)
                self.wait_for(shell.is_idle)
                self.assertTrue(shell.assignments.create.isVisible())
                self.assertFalse(shell.assignments.cancel.isVisible())
                self.assertFalse(shell.assignments.save_button.isVisible())
                with patch.object(QFileDialog, "getOpenFileNames", return_value=([], "")) as upload:
                    shell.navigation.setCurrentWidget(shell.syllabus)
                    self.wait_for(shell.is_idle)
                    self.assertEqual(shell.syllabus.first_subject.text(), "Create workspace")
                    shell.navigation.setCurrentWidget(shell.materials)
                    self.wait_for(shell.is_idle)
                    self.assertEqual(shell.materials.first_subject.text(), "Create workspace")
                    shell.materials.first_subject.click()
                    self.wait_for(lambda: shell.editor.findChild(YearDialog) is not None)
                    year_dialog = shell.editor.findChild(YearDialog)
                    year_dialog.name.setText("First year")
                    year_dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
                    self.wait_for(lambda: shell.editor.findChild(RecordDialog) is not None)
                    subject_dialog = shell.editor.findChild(RecordDialog)
                    subject_dialog.name.setText("Optics")
                    subject_dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
                    self.wait_for(lambda: shell.is_idle() and shell.materials.subject.currentText() == "Optics")
                    self.assertFalse(upload.called)
                    self.assertFalse(shell.materials.pdf_button.visibleRegion().isEmpty())
                    shell.materials.pdf_button.click()
                    self.assertIn("Optics", upload.call_args.args[1])
                    self.assertEqual(shell.materials.tree.topLevelItemCount(), 0)
                first = shell.active_workspace
                shell.navigation.setCurrentWidget(shell.syllabus)
                self.wait_for(shell.is_idle)
                self.assertEqual(shell.syllabus.first_subject.text(), "Add subject")
                self.assertFalse(shell.syllabus.first_subject.visibleRegion().isEmpty())
                shell.navigation.setCurrentWidget(shell.assignments)
                self.wait_for(shell.is_idle)
                page = shell.assignments
                self.assertFalse(page.cancel.isVisible())
                self.assertFalse(page.save_button.visibleRegion().isEmpty())
                page.title.setText("Finish optics report")
                page.save_button.click()
                self.wait_for(lambda: shell.is_idle() and page.list.topLevelItemCount() == 1)
                page.list.topLevelItem(0).setCheckState(0, Qt.CheckState.Checked)
                self.wait_for(lambda: shell.is_idle() and read_assignments(database, first)[0]["done"] == 1)
                second = shell.workspace.write(create_workspace, "Second year", "2026-01-01", "2027-01-01")
                shell.switch_workspace(second)
                self.wait_for(lambda: shell.is_idle() and page.workspace == second)
                self.assertEqual(page.list.topLevelItemCount(), 0)
                shell.switch_workspace(first)
                self.wait_for(lambda: shell.is_idle() and page.workspace == first)
                self.assertEqual(page.list.topLevelItem(0).checkState(0), Qt.CheckState.Checked)
                item = page.list.topLevelItem(0)
                with patch("academicos.ui.assignments.check_assignment", side_effect=ValueError("Could not save assignment.")):
                    item.setCheckState(0, Qt.CheckState.Unchecked)
                    self.wait_for(shell.is_idle)
                self.assertEqual(item.checkState(0), Qt.CheckState.Checked)
                self.assertIn("Could not save", page.hint.text())
                page.list.setCurrentItem(item)
                page.edit()
                with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
                    page.remove()
                    self.wait_for(lambda: shell.is_idle() and page.list.topLevelItemCount() == 0)
                self.assertIsNone(page.editing)
                self.assertEqual(page.title.text(), "")
                self.assertEqual(page.save_button.text(), "Add assignment")
            finally:
                self.wait_for(shell.is_idle)
                shell.close()

    def test_returning_student_finds_files_and_keeps_drafts_in_their_year(self):
        from academicos.application.assignments import read_assignments, save_assignment
        from academicos.application.materials import add_pdfs, save_pdf_folder
        from academicos.application.tasks import local_day, read_tasks, save_task
        from academicos.application.workspace import Record, Workspace, archive_record, create_workspace, save_record, select_semester

        with TemporaryDirectory() as directory:
            profile = Path(directory)
            database = profile / "academic.sqlite3"
            initialize(database)
            write = Workspace(database).write
            start, end = "2026-01-01", "2027-01-01"
            first = write(create_workspace, "First year", start, end)
            subject = write(save_record, "subject", Record(0, "Optics", first, False))
            archived = write(save_record, "subject", Record(0, "Previous class", first, False))
            write(save_task, first, None, "Review old notes", local_day().isoformat(), archived)
            write(archive_record, "subject", archived, True)
            write(save_record, "subject", Record(0, "Chemistry", first, False))
            write(save_assignment, first, None, "Optics report")
            second = write(create_workspace, "Second year", start, end)
            write(save_record, "subject", Record(0, "Optics", second, False))
            write(save_assignment, second, None, "Research outline")
            write(select_semester, first)
            folder = write(save_pdf_folder, subject, "Week 4")
            handout = profile / "Diffraction handout.pdf"
            write_pdf(handout, b"BT /F1 12 Tf 30 700 Td (Diffraction) Tj ET")
            write(add_pdfs, profile, subject, [handout], folder)

            shell = Shell(profile, database)
            shell.resize(800, 600)
            shell.show()
            try:
                self.wait_for(shell.is_idle)
                self.assertEqual(shell.navigation.period.currentText(), "First year")
                self.assertGreater(shell.navigation.period.width(), shell.navigation.sidebar.width())
                shell.navigation.setCurrentWidget(shell.syllabus)
                self.wait_for(shell.is_idle)
                page = shell.syllabus
                page.subject_search.setText("chem")
                self.assertEqual([page.cards.item(i).isHidden() for i in range(2)], [False, True])
                page.subject_search.setText("missing")
                self.assertTrue(page.subject_matches.isVisible())

                shell.navigation.setCurrentWidget(shell.materials)
                self.wait_for(shell.is_idle)
                shell.materials.subject_search.setText("Opt")
                shell.materials.folders.itemClicked.emit(shell.materials.folders.item(1))
                self.wait_for(shell.is_idle)
                view = shell.materials
                self.assertTrue(view.search.isVisible())
                view.search.setText("diffraction")
                document = view.tree.topLevelItem(0)
                self.assertEqual((document.text(0), document.text(1)), ("Diffraction handout", "Week 4"))
                view.tree.setCurrentItem(document)
                handout.unlink()
                with patch("academicos.ui.materials.QDesktopServices.openUrl", return_value=True) as opened:
                    view.open_button.click()
                    if opened.called:
                        self.assertTrue(Path(opened.call_args.args[0].toLocalFile()).is_file())
                    else:
                        from PySide6.QtPdfWidgets import QPdfView
                        preview = view.findChild(QDialog, "PdfPreview")
                        self.assertTrue(preview.isVisible())
                        self.assertEqual(preview.windowTitle(), "Diffraction handout.pdf")
                        self.wait_for(shell.is_idle)
                        reader = preview.findChild(QPdfView).document()
                        self.assertEqual(reader.pageCount(), 1)
                        self.assertIn("Diffraction", reader.getAllText(0).text())
                        QTest.keyClick(preview, Qt.Key.Key_Escape)
                        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                        # Closing the preview while the worker is reading must discard delivery.
                        with patch.object(view, "submit") as pending:
                            view.open_button.click()
                            pending_preview = view.findChild(QDialog, "PdfPreview")
                            self.assertTrue(pending_preview.isVisible())
                            pending_preview.reject()
                            read, deliver = pending.call_args.args
                            deliver(read(), None)
                            self.assertFalse(pending_preview.isVisible())

                shell.navigation.setCurrentWidget(shell.assignments)
                self.wait_for(shell.is_idle)
                assignments = shell.assignments
                assignments.list.setCurrentItem(assignments.list.topLevelItem(0))
                QTest.keyClick(assignments.list, Qt.Key.Key_F2)
                self.assertTrue(assignments.cancel.isVisible())
                assignments.title.setText("Revised optics report")
                for year in (second, first):
                    combo = shell.navigation.period
                    combo.setCurrentIndex(combo.findData(year))
                    combo.activated.emit(combo.currentIndex())
                    self.wait_for(lambda: shell.is_idle() and assignments.workspace == year)
                    self.assertIs(shell.navigation.currentWidget(), assignments)
                    if year == second:
                        self.assertEqual(assignments.title.text(), "")
                        self.assertEqual(assignments.list.topLevelItem(0).text(0), "Research outline")
                self.assertEqual(assignments.title.text(), "Revised optics report")
                self.assertEqual(assignments.save_button.text(), "Save assignment")
                QTest.keyClick(assignments.title, Qt.Key.Key_Return)
                self.wait_for(lambda: shell.is_idle() and
                              read_assignments(database, first)[0]["title"] == "Revised optics report")

                shell.navigation.setCurrentWidget(shell.study_tasks)
                self.wait_for(shell.is_idle)
                shell.study_tasks.tasks.setCurrentItem(shell.study_tasks.tasks.topLevelItem(0))
                QTest.keyClick(shell.study_tasks.tasks, Qt.Key.Key_F2)
                self.wait_for(lambda: any(dialog.isVisible() for dialog in shell.findChildren(TaskDialog)))
                dialog = next(dialog for dialog in shell.findChildren(TaskDialog) if dialog.isVisible())
                self.assertEqual(dialog.subject.currentData(), archived)
                dialog.title.setText("Review old lecture notes")
                dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
                self.wait_for(shell.is_idle)
                rows, _ = read_tasks(database, first)
                self.assertEqual((rows[0]["title"], rows[0]["subject"]), ("Review old lecture notes", archived))
            finally:
                self.wait_for(shell.is_idle)
                shell.close()

    def test_study_plan_hands_off_to_focusforge_and_stays_workspace_scoped(self):
        from datetime import timedelta

        from academicos.application.plans import read_plan
        from academicos.application.syllabus import accept_outline, workspace_coverage
        from academicos.application.tasks import add_topic_task, local_day
        from academicos.application.workspace import Record, Workspace, create_workspace, save_record, select_semester

        with TemporaryDirectory() as directory:
            profile = Path(directory)
            database = profile / "academic.sqlite3"
            initialize(database)
            write = Workspace(database).write
            first_day = local_day().isoformat()
            last_day = (local_day() + timedelta(days=365)).isoformat()
            first = write(create_workspace, "First Year", first_day, last_day)
            subject = write(save_record, "subject", Record(0, "Mechanics", first, False))
            write(accept_outline, subject, "Unit I: Motion\n  Acceleration\n  Momentum", "outline")
            second = write(create_workspace, "Second Year", first_day, last_day)
            write(save_record, "subject", Record(0, "History", second, False))
            write(select_semester, first)
            shell = Shell(profile, database)
            shell.resize(1366, 768)
            shell.show()

            def save(dialog):
                dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()

            try:
                self.wait_for(shell.is_idle)
                shell.navigation.setCurrentWidget(shell.study_tasks)
                self.wait_for(shell.is_idle)
                self.assertFalse(shell.study_tasks.plan_button.visibleRegion().isEmpty())
                shell.study_tasks.plan_button.click()
                self.wait_for(lambda: shell.is_idle() and shell.plan.quick_hours.isVisible())
                self.assertFalse(shell.plan.quick_hours.visibleRegion().isEmpty())
                shell.plan.quick_hours.click()
                hours = next(dialog for dialog in shell.plan.findChildren(QDialog) if dialog.isVisible())
                hours.findChild(QCheckBox).setChecked(True)
                save(hours)
                self.wait_for(lambda: shell.is_idle() and shell.plan.preview_button.isVisible())
                shell.plan.tabs.setCurrentIndex(1)
                self.assertFalse(shell.plan.exam_buttons[0].visibleRegion().isEmpty())
                shell.plan.exam_buttons[0].click()
                self.wait_for(lambda: any(dialog.isVisible() for dialog in shell.plan.findChildren(ExamDialog)))
                exam = next(dialog for dialog in shell.plan.findChildren(ExamDialog) if dialog.isVisible())
                exam.title.setText("Mechanics assessment")
                exam.day.setDate(exam.day.date().addDays(5))
                save(exam)
                self.wait_for(lambda: shell.is_idle() and shell.plan.exams.topLevelItemCount() == 1)
                shell.plan.preview_button.click()
                self.wait_for(lambda: shell.is_idle() and shell.plan.save_button.isEnabled()
                              and shell.plan.save_button.isVisible())
                self.assertIn("proposed blocks", shell.plan.message.text())
                self.assertTrue(shell.plan.preview.allocations)
                preview = shell.plan.preview
                shell.navigation.setCurrentWidget(shell.study_tasks)
                self.wait_for(shell.is_idle)
                shell.navigation.setCurrentWidget(shell.plan)
                self.wait_for(shell.is_idle)
                self.assertIs(shell.plan.preview, preview)
                self.assertTrue(shell.plan.cancel_button.isVisible())
                with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
                    shell.plan.save_button.click()
                    self.wait_for(lambda: shell.is_idle() and shell.plan.start_button.isVisible())
                block = shell.plan.selected(shell.plan.agenda)
                self.assertIsNotNone(block)
                self.assertEqual(block["subject"], subject)
                shell.navigation.setCurrentWidget(shell.study_tasks)
                self.wait_for(lambda: shell.is_idle() and shell.study_tasks.next_block is not None)
                self.assertIn(block["title"], shell.study_tasks.study_caption.text())
                shell.study_tasks.focus_button.click()
                self.wait_for(lambda: shell.is_idle() and shell.focus.active is not None)
                session = shell.focus.active["id"]
                self.assertEqual(shell.focus.active["plan_block"], block["id"])
                self.assertEqual(shell.focus.active["topic"], block["topic"])
                self.assertEqual(shell.focus.active["state"], "running")

                shell.switch_workspace(second)
                self.wait_for(lambda: shell.is_idle() and shell.active_workspace == second)
                self.assertIs(shell.navigation.currentWidget(), shell.focus)
                self.assertTrue(shell.focus.jump_workspace.isVisible())
                self.assertIsNone(shell.study_tasks.next_block)
                self.assertEqual(shell.study_tasks.study_caption.text(), "Study tools")
                shell.navigation.setCurrentWidget(shell.plan)
                self.wait_for(shell.is_idle)
                self.assertEqual(shell.plan.semester, second)
                self.assertEqual(shell.plan.agenda.topLevelItemCount(), 0)
                self.assertEqual(shell.plan.setup_button.text(), "Add syllabus")
                shell.navigation.setCurrentWidget(shell.focus)
                self.wait_for(shell.is_idle)
                self.assertIn("First Year", shell.focus.elapsed.text())
                self.assertTrue(shell.focus.jump_workspace.isVisible())
                self.assertFalse(shell.focus.clock.isVisible())
                self.assertEqual(shell.focus.history.topLevelItemCount(), 0)
                shell.focus.jump_workspace.click()
                self.wait_for(lambda: shell.is_idle() and shell.focus.session_here)
                self.assertEqual(shell.active_workspace, first)
                self.assertEqual(shell.focus.active["id"], session)
                self.assertTrue(shell.focus.clock.isVisible())
                shell.focus.primary.click()
                self.wait_for(lambda: shell.is_idle() and shell.focus.active["state"] == "paused")
                shell.focus.primary.click()
                self.wait_for(lambda: shell.is_idle() and shell.focus.active["state"] == "running")
                shell.focus.finish_button.click()
                self.wait_for(lambda: shell.is_idle() and shell.focus.findChild(OutcomeDialog) is not None)
                outcome = shell.focus.findChild(OutcomeDialog)
                self.assertFalse(outcome.covered.isChecked())
                outcome.covered.setChecked(True)
                save(outcome)
                self.wait_for(lambda: shell.is_idle() and shell.focus.history.topLevelItemCount() == 1)
                self.assertEqual(workspace_coverage(database, first), (1, 2))
                self.assertEqual(next(row["status"] for row in read_plan(database)[-1] if row["id"] == block["id"]),
                                 "fulfilled")

                self.open_first_subject(shell)
                self.wait_for(shell.is_idle)
                topic = shell.syllabus.tree.topLevelItem(0).child(0)
                topic_key = topic.data(0, Qt.ItemDataRole.UserRole)[0]
                shell.syllabus.tree.setCurrentItem(topic)
                shell.syllabus.study_topic.click()
                self.wait_for(shell.is_idle)
                self.assertIsNone(shell.focus.active)
                self.assertEqual(shell.focus.subject.currentData(), subject)
                self.assertEqual(shell.focus.topic.currentData(), topic_key)
                write(add_topic_task, first, topic_key, local_day().isoformat())
                shell.navigation.setCurrentWidget(shell.study_tasks)
                self.wait_for(shell.is_idle)
                shell.study_tasks.tasks.setCurrentItem(shell.study_tasks.tasks.topLevelItem(0))
                self.assertTrue(shell.study_tasks.focus_action.isEnabled())
                shell.study_tasks.focus_action.trigger()
                self.wait_for(shell.is_idle)
                self.assertEqual(shell.focus.topic.currentData(), topic_key)

                shell.resize(800, 600)
                self.wait_for(lambda: shell.navigation.compact)
                self.assertFalse(shell.focus.primary.visibleRegion().isEmpty())
                shell.navigation.setCurrentWidget(shell.plan)
                self.wait_for(shell.is_idle)
                self.assertFalse(shell.plan.preview_button.visibleRegion().isEmpty())
            finally:
                self.wait_for(shell.is_idle)
                shell.close()

    def test_laptop_pages_expose_common_actions_and_keep_context(self):
        from datetime import datetime, timedelta
        from academicos.application.coursework import save_coursework
        from academicos.application.revisions import calendar_zone
        from academicos.application.study import Sample, finish, start
        from academicos.application.syllabus import accept_outline
        from academicos.application.timetable import save_rule
        from academicos.application.workspace import Record, Workspace, save_record, select_semester

        zone=calendar_zone()
        day=datetime.now(zone).date()-timedelta(days=1)
        first,last=str(day-timedelta(days=14)),str(day+timedelta(days=28))
        with TemporaryDirectory() as directory:
            profile=Path(directory)
            database=profile/"academic.sqlite3"
            initialize(database)
            write=Workspace(database).write
            course=write(save_record,"course",Record(0,"Science",None,False))
            year=write(save_record,"academic_year",Record(0,"Year",course,False,first,last))
            period=write(save_record,"semester",Record(0,"Term",year,False,first,last))
            write(select_semester,period)
            subject=write(save_record,"subject",Record(0,"Optics",period,False))
            write(accept_outline,subject,"Waves\n  Interference patterns","outline")
            task=write(save_coursework,None,subject,"practical","Diffraction report",last,None,
                       "open","Include measured angles.",None)
            write(save_rule,None,subject,"Wave lab","Lab 2",day.isoweekday(),540,600,first,last)
            wall=int(datetime(day.year,day.month,day.day,11,tzinfo=zone).timestamp())
            session=write(start,subject,None,"","learn",Sample(wall,0),"study")
            write(finish,session,Sample(wall,0),Sample(wall+20,20),"good",None,None,"",False,"finish")

            shell=Shell(profile,database)
            shell.resize(1366,768)
            shell.show()
            try:
                self.wait_for(shell.is_idle)
                self.open_first_subject(shell)
                self.wait_for(lambda:shell.is_idle() and shell.syllabus.tree.topLevelItemCount()==1)
                self.assertFalse(shell.syllabus.paste_button.visibleRegion().isEmpty())
                tree = shell.syllabus.tree
                topic = tree.topLevelItem(0).child(0)
                rect = tree.visualRect(tree.indexFromItem(topic))
                start = QPoint(rect.left() + 5, rect.center().y())
                from PySide6.QtGui import QFontMetrics
                word_width = QFontMetrics(tree.font()).horizontalAdvance("Interference")
                end = QPoint(rect.left() + 4 + word_width, rect.center().y())
                QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=start)
                self.assertFalse(shell.syllabus.topic_menu.isVisible())
                QTest.mousePress(tree.viewport(), Qt.MouseButton.LeftButton, pos=start)
                QTest.mouseMove(tree.viewport(), end)
                QTest.mouseRelease(tree.viewport(), Qt.MouseButton.LeftButton, pos=end)
                self.assertTrue(shell.syllabus.topic_menu.isVisible())
                self.assertTrue(shell.syllabus.highlight_action.isVisible())
                self.assertEqual(tree.columnCount(), 1)
                shell.syllabus.topic_menu.hide()
                shell.syllabus.highlight_action.trigger()
                self.assertFalse(shell.is_idle())
                self.assertTrue(shell.navigation.isEnabled())
                self.wait_for(lambda: shell.is_idle() and self.coverage(shell) == (1, 1))
                saved_topic = tree.currentItem()
                self.assertEqual(saved_topic.data(0, HIGHLIGHT_RANGES), [(0, 12)])
                shell.syllabus.apply_highlight(False)
                self.wait_for(lambda: shell.is_idle() and self.coverage(shell) == (0, 1))

                shell.navigation.setCurrentWidget(shell.coursework)
                self.wait_for(lambda:shell.is_idle() and shell.coursework.tree.topLevelItemCount()==1)
                self.assertFalse(shell.coursework.add_button.visibleRegion().isEmpty())
                shell.coursework.tree.setCurrentItem(shell.coursework.tree.topLevelItem(0))
                shell.coursework.status.setCurrentIndex(shell.coursework.status.findData("finished"))
                shell.coursework.save_status.click()
                self.wait_for(lambda:shell.is_idle() and shell.coursework.selected()
                              and shell.coursework.selected()["status"]=="finished")
                shell.coursework.open_materials.click()
                self.wait_for(lambda:shell.is_idle() and shell.materials.task==task)
                self.assertIn("Diffraction report",shell.materials.hint.text())
                shell.materials.add_button.click()
                form=shell.materials.findChild(MaterialDialog)
                self.assertEqual(tuple(form.topic.currentData()),(None,task))
                form.title.setText("Wave guide")
                form.kind.setCurrentIndex(form.kind.findData("web"))
                form.locator.setText("https://example.org/guide")
                form.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
                self.wait_for(lambda:shell.is_idle() and shell.materials.tree.topLevelItemCount()==1)
                shell.materials.search.setText("other")
                self.assertEqual(shell.materials.tree.topLevelItemCount(),0)
                shell.materials.search.setText("wave")
                self.assertEqual(shell.materials.tree.topLevelItemCount(),1)

                shell.timetable.week=day-timedelta(days=day.weekday())
                shell.navigation.setCurrentWidget(shell.timetable)
                self.wait_for(lambda:shell.is_idle() and shell.timetable.tree.topLevelItemCount()==1)
                self.assertFalse(shell.timetable.add_button.visibleRegion().isEmpty())
                shell.timetable.tree.setCurrentItem(shell.timetable.tree.topLevelItem(0))
                shell.timetable.mark_value.setCurrentIndex(shell.timetable.mark_value.findData("present"))
                shell.timetable.mark_button.click()
                self.wait_for(lambda:shell.is_idle() and shell.timetable.selected()
                              and shell.timetable.selected().mark=="present")

                shell.navigation.setCurrentWidget(shell.reports)
                self.wait_for(lambda:shell.is_idle() and shell.reports.data is not None)
                shell.reports.preset.setCurrentIndex(1)
                shell.reports.preset.activated.emit(1)
                self.wait_for(lambda:shell.is_idle() and shell.reports.days.topLevelItemCount()==30)
                shell.reports.days.itemActivated.emit(shell.reports.days.topLevelItem(28),0)
                self.assertIs(shell.reports.tabs.currentWidget(),shell.reports.sessions)
                self.assertEqual(shell.reports.sessions.topLevelItemCount(),1)

                shell.resize(800,600)
                self.wait_for(lambda:shell.navigation.compact)
                self.open_first_subject(shell)
                self.assertFalse(shell.syllabus.paste_button.visibleRegion().isEmpty())
                for page, control in ((shell.coursework,shell.coursework.add_button),
                                      (shell.timetable,shell.timetable.add_button),

                                      (shell.reports,shell.reports.refresh_button)):
                    shell.navigation.setCurrentWidget(page)
                    self.wait_for(shell.is_idle)
                    self.assertFalse(control.visibleRegion().isEmpty(),control.text())

            finally:
                self.wait_for(shell.is_idle)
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
                    self.wait_for(shell.is_idle)
                    self.assertEqual(shell.size().toTuple(), (800,600))
                    shell.navigation.list.setFocus()
                    QTest.keyClick(shell.navigation.list, Qt.Key.Key_Down)
                    self.assertIs(shell.navigation.currentWidget(), shell.syllabus)
                    self.assertTrue(shell.syllabus.tree.accessibleName())
                finally:
                    self.wait_for(shell.is_idle)
                    shell.close()
        finally:
            self.app.setFont(prior_font)

    @staticmethod
    def match_flags():
        from PySide6.QtCore import Qt
        return Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive
