import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import patch

from test_documents import write_docx, write_pdf

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.pop("QT_QPA_PLATFORMTHEME", None)

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QFileDialog, QCheckBox

from academicos.storage.database import initialize
from academicos.ui.coursework import CourseworkDialog, TodoDialog
from academicos.ui.focus import OutcomeDialog
from academicos.ui.materials import MaterialDialog
from academicos.ui.plans import ExamDialog
from academicos.ui.shell import Shell
from academicos.ui.syllabus import OutlineDialog, PasteUnitDialog
from academicos.ui.timetable import ClassDialog
from academicos.ui.workspace import RecordDialog, YearDialog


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
                self.wait_for(shell.navigation.isEnabled)
                shell.today.primary.click()
                self.assertIs(shell.navigation.currentWidget(),shell.editor)
                self.wait_for(shell.navigation.isEnabled)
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
                    self.wait_for(lambda: shell.navigation.isEnabled() and
                                  any(record.name == title for record in
                                      shell.workspace.snapshot()[0][kind]))
                    roots = page.tree
                    item = roots.findItems(title, self.match_flags())[0]
                    roots.setCurrentItem(item)
                page.tree.setCurrentItem(page.tree.currentItem().parent())
                page.select_button.click()
                self.wait_for(lambda: "1 active subject" in shell.today.summary.text())
                self.assertIn("Autumn", shell.today.summary.text())
                shell.navigation.setCurrentWidget(shell.syllabus)
                self.wait_for(shell.navigation.isEnabled)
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
                shell.navigation.setCurrentWidget(shell.focus)
                self.wait_for(shell.navigation.isEnabled)
                shell.focus.topic.setCurrentIndex(shell.focus.topic.findText("Refraction"))
                shell.focus.primary.setFocus()
                QTest.keyClick(shell.focus.primary, Qt.Key.Key_Space)
                self.wait_for(lambda: shell.focus.primary.text() == "&Pause")
                shell.focus.finish_button.setFocus()
                QTest.keyClick(shell.focus.finish_button, Qt.Key.Key_Space)
                self.wait_for(lambda: shell.focus.findChild(OutcomeDialog) is not None
                              and shell.navigation.isEnabled())
                outcome = shell.focus.findChild(OutcomeDialog)
                outcome.recall.setCurrentIndex(2)
                outcome.findChild(QDialogButtonBox).button(
                    QDialogButtonBox.StandardButton.Save
                ).click()
                self.wait_for(lambda: shell.focus.history.topLevelItemCount() == 1)
                shell.navigation.setCurrentWidget(shell.plan)
                self.wait_for(lambda: shell.plan.semester is not None and shell.navigation.isEnabled())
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
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.materials.folders.count()==1)
                shell.materials.folders.setCurrentRow(0)
                shell.materials.open_folder_button.click()
                self.wait_for(shell.navigation.isEnabled)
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
                shell.navigation.setCurrentIndex(0)
                self.wait_for(lambda:"Measure focal length" in shell.today.due_coursework.topLevelItem(0).text(0))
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
                self.wait_for(lambda:shell.reports.data is not None and shell.navigation.isEnabled())
                self.assertEqual(shell.reports.metrics[1].text(),"1")
                self.assertEqual(shell.reports.sessions.topLevelItemCount(),1)






            finally:
                self.wait_for(shell.navigation.isEnabled)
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
                self.wait_for(shell.navigation.isEnabled)
                with patch("academicos.ui.shell.make_preview",side_effect=pending):
                    shell.preview_plan(1,25)
                    self.assertTrue(shell.cancel_generation.isVisible())
                    self.assertTrue(shell.cancel_generation.isEnabled())
                    QTest.mouseClick(shell.cancel_generation,Qt.MouseButton.LeftButton)
                    self.wait_for(shell.navigation.isEnabled)
                    self.assertIsNone(shell.plan.preview)
                    self.assertIn("cancelled",shell.statusBar().currentMessage())
            finally:
                self.wait_for(shell.navigation.isEnabled)
                shell.close()

    def test_key_controls_and_report_alternative_expose_accessible_names(self):
        with TemporaryDirectory() as directory:
            profile=Path(directory)
            database=profile/"academic.sqlite3"
            initialize(database)
            shell=Shell(profile,database)
            shell.show()
            try:
                self.wait_for(shell.navigation.isEnabled)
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

    def test_today_can_start_a_due_review(self):
        from datetime import date,timedelta
        from academicos.application.revisions import request_review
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
                self.wait_for(shell.navigation.isEnabled)
                self.assertEqual(shell.navigation.period.currentText(),"Term")
                self.assertTrue(shell.today.review_button.isEnabled())
                shell.today.review_button.click()
                self.wait_for(lambda:shell.focus.active is not None and shell.navigation.isEnabled())
                self.assertEqual(shell.focus.active["topic"],topic)
                self.assertEqual(shell.focus.active["purpose"],"review")
                shell.focus.primary.click()
                self.wait_for(lambda:shell.focus.active["state"]=="paused" and shell.navigation.isEnabled())
            finally:
                self.wait_for(shell.navigation.isEnabled)
                shell.close()

    def test_simple_setup_paste_pdfs_todo_and_plan_at_laptop_size(self):
        from academicos.application.materials import read_materials

        with TemporaryDirectory() as directory:
            profile=Path(directory)
            database=profile/"academic.sqlite3"
            initialize(database)
            pdf=profile/"Wave notes.pdf"
            write_pdf(pdf,b"BT /F1 12 Tf 30 700 Td (Wave notes) Tj ET")
            shell=Shell(profile,database)
            shell.resize(1366,768)
            shell.show()
            try:
                self.wait_for(shell.navigation.isEnabled)
                actions={action.text():action for action in shell.navigation.add_menu.actions()}
                self.assertEqual(list(actions),["New workspace","Subject","Paste syllabus unit","PDFs","To-do"])
                actions["New workspace"].trigger()
                year=shell.editor.findChild(YearDialog)
                year.name.setText("Year 2")
                year.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.editor.active is not None)
                active=shell.editor.active
                self.assertEqual(shell.navigation.period.currentText(),"Year 2")

                actions["Subject"].trigger()
                subject_dialog=next(d for d in shell.editor.findChildren(RecordDialog) if d.isVisible())
                subject_dialog.name.setText("Optics")
                subject_dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.editor.subjects.topLevelItemCount()==1)

                actions["Paste syllabus unit"].trigger()
                self.wait_for(lambda:shell.syllabus.findChild(PasteUnitDialog) is not None)
                draft=shell.syllabus.findChild(PasteUnitDialog)
                draft.title.setText("Unit 1 — Waves")
                draft.topics.setPlainText("Interference; Diffraction\nPolarisation")
                draft.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
                self.wait_for(lambda:shell.navigation.isEnabled() and
                              shell.syllabus.progress.text()=="0 of 3 topics covered")

                with patch.object(QFileDialog,"getOpenFileNames",return_value=([str(pdf)],"PDF files")):
                    actions["PDFs"].trigger()
                    self.wait_for(lambda:shell.navigation.isEnabled() and
                                  shell.materials.tree.topLevelItemCount()==1)
                subject=shell.materials.subject.currentData()
                saved=read_materials(database,subject)[-1][0]
                self.assertEqual(saved["kind"],"managed")
                self.assertTrue((profile/"blobs"/saved["digest"]).is_file())
                shell.materials.show_folders()
                self.assertTrue(shell.materials.folders.isVisible())

                actions["To-do"].trigger()
                self.wait_for(lambda:shell.findChild(TodoDialog) is not None)
                todo=shell.findChild(TodoDialog)
                todo.title.setText("Read wave notes")
                todo.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
                self.wait_for(lambda:shell.navigation.isEnabled() and
                              "Read wave notes" in shell.today.due_coursework.topLevelItem(0).text(0))
                shell.today.due_coursework.topLevelItem(0).setCheckState(0,Qt.CheckState.Checked)
                self.wait_for(lambda:shell.navigation.isEnabled() and
                              shell.today.due_coursework.topLevelItem(0).text(0)=="No open to-dos")

                shell.today.primary.click()
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.plan.quick_hours.isVisible())
                shell.plan.quick_hours.click()
                hours=next(d for d in shell.plan.findChildren(QDialog) if d.isVisible())
                hours.findChild(QCheckBox).setChecked(True)
                hours.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.plan.has_hours)
                shell.plan.agenda_buttons[0].click()
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.plan.preview is not None)
                self.assertTrue(shell.plan.preview.allocations)
                self.assertEqual(shell.plan.preview.semester,active)
                shell.navigation.setCurrentWidget(shell.focus)
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.focus.primary.isEnabled())
                self.assertFalse(shell.focus.goal.isVisible())
                shell.focus.primary.click()
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.focus.active is not None)
                shell.focus.primary.click()
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.focus.active["state"]=="paused")

                shell.resize(800,600)
                self.wait_for(lambda:shell.navigation.compact)
                self.assertFalse(shell.navigation.add_control.visibleRegion().isEmpty())
                for page,control in ((shell.editor,shell.editor.new_year),
                                     (shell.syllabus,shell.syllabus.paste_button),
                                     (shell.plan,shell.plan.agenda_buttons[0]),
                                     (shell.focus,shell.focus.primary)):
                    shell.navigation.setCurrentWidget(page)
                    self.wait_for(shell.navigation.isEnabled)
                    scroll=shell.navigation.stack.currentWidget()
                    scroll.ensureWidgetVisible(control)
                    self.assertFalse(control.visibleRegion().isEmpty(),control.text())

            finally:
                self.wait_for(shell.navigation.isEnabled)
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
            write(accept_outline,subject,"Waves\n  Interference","outline")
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
                self.wait_for(shell.navigation.isEnabled)
                shell.navigation.setCurrentWidget(shell.syllabus)
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.syllabus.tree.topLevelItemCount()==1)
                self.assertFalse(shell.syllabus.import_button.visibleRegion().isEmpty())
                topic=shell.syllabus.tree.topLevelItem(0).child(0)
                shell.syllabus.tree.setCurrentItem(topic)
                shell.syllabus.coverage.setCurrentIndex(2)
                shell.syllabus.change.click()
                self.wait_for(lambda:shell.syllabus.progress.text()=="1 of 1 topics covered")

                shell.navigation.setCurrentWidget(shell.coursework)
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.coursework.tree.topLevelItemCount()==1)
                self.assertFalse(shell.coursework.add_button.visibleRegion().isEmpty())
                shell.coursework.tree.setCurrentItem(shell.coursework.tree.topLevelItem(0))
                shell.coursework.status.setCurrentIndex(shell.coursework.status.findData("finished"))
                shell.coursework.save_status.click()
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.coursework.selected()
                              and shell.coursework.selected()["status"]=="finished")
                shell.coursework.open_materials.click()
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.materials.task==task)
                self.assertIn("Diffraction report",shell.materials.hint.text())
                shell.materials.add_button.click()
                form=shell.materials.findChild(MaterialDialog)
                self.assertEqual(tuple(form.topic.currentData()),(None,task))
                form.title.setText("Wave guide")
                form.kind.setCurrentIndex(form.kind.findData("web"))
                form.locator.setText("https://example.org/guide")
                form.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.materials.tree.topLevelItemCount()==1)
                shell.materials.search.setText("other")
                self.assertEqual(shell.materials.tree.topLevelItemCount(),0)
                shell.materials.search.setText("wave")
                self.assertEqual(shell.materials.tree.topLevelItemCount(),1)

                shell.timetable.week=day-timedelta(days=day.weekday())
                shell.navigation.setCurrentWidget(shell.timetable)
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.timetable.tree.topLevelItemCount()==1)
                self.assertFalse(shell.timetable.add_button.visibleRegion().isEmpty())
                shell.timetable.tree.setCurrentItem(shell.timetable.tree.topLevelItem(0))
                shell.timetable.mark_value.setCurrentIndex(shell.timetable.mark_value.findData("present"))
                shell.timetable.mark_button.click()
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.timetable.selected()
                              and shell.timetable.selected().mark=="present")

                shell.navigation.setCurrentWidget(shell.reports)
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.reports.data is not None)
                shell.reports.preset.setCurrentIndex(1)
                shell.reports.preset.activated.emit(1)
                self.wait_for(lambda:shell.navigation.isEnabled() and shell.reports.days.topLevelItemCount()==30)
                shell.reports.days.itemActivated.emit(shell.reports.days.topLevelItem(28),0)
                self.assertIs(shell.reports.tabs.currentWidget(),shell.reports.sessions)
                self.assertEqual(shell.reports.sessions.topLevelItemCount(),1)

                shell.resize(800,600)
                self.wait_for(lambda:shell.navigation.compact)
                for page, control in ((shell.syllabus,shell.syllabus.import_button),
                                      (shell.coursework,shell.coursework.add_button),
                                      (shell.timetable,shell.timetable.add_button),
                                      (shell.materials,shell.materials.add_button),
                                      (shell.reports,shell.reports.refresh_button)):
                    shell.navigation.setCurrentWidget(page)
                    self.wait_for(shell.navigation.isEnabled)
                    self.assertFalse(control.visibleRegion().isEmpty(),control.text())

            finally:
                self.wait_for(shell.navigation.isEnabled)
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
                    self.wait_for(shell.navigation.isEnabled)
                    self.assertEqual(shell.size().toTuple(), (800,600))
                    shell.navigation.list.setFocus()
                    QTest.keyClick(shell.navigation.list, Qt.Key.Key_Down)
                    self.assertIs(shell.navigation.currentWidget(), shell.editor)
                    self.assertTrue(shell.editor.tree.accessibleName())
                finally:
                    self.wait_for(shell.navigation.isEnabled)
                    shell.close()
        finally:
            self.app.setFont(prior_font)

    @staticmethod
    def match_flags():
        from PySide6.QtCore import Qt
        return Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive
