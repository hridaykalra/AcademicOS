"""Main window, serialized background operations and navigation."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
from shutil import which
from tempfile import TemporaryDirectory
from threading import Event
from time import time
from uuid import uuid4
from zipfile import BadZipFile

from PySide6.QtCore import QProcess, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog, QMainWindow, QMessageBox, QPushButton,
)

from ..adapters.ical import render_calendar, write_calendar
from ..application.calendar_export import calendar_items
from ..application.coursework import deliver_coursework_reminders, read_coursework, save_coursework, set_coursework_status, upcoming_coursework
from ..application.materials import read_materials
from ..application.reports import read_report, report_options
from ..application.revisions import backfill, read_revisions
from ..application.plans import expire_blocks, make_preview, next_block_expiry, read_plan, next_study_block
from ..application.study import Sample, read_study, recover, start
from ..application.syllabus import read_note, read_syllabus, topic_history, workspace_coverage
from ..application.timetable import read_timetable
from ..application.workspace import Workspace, select_semester
from ..storage.backup import activate_restore, export_profile, stage_restore
from .backup import BackupPage
from .coursework import CourseworkPage, TodoDialog
from .focus import FocusPage
from .materials import MaterialsPage
from .navigation import Navigation
from .plans import PlanPage
from .reports import ReportsPage
from .syllabus import SyllabusPage
from .timetable import TimetablePage
from .today import TodayPage
from .workspace import WorkspacePage


class Shell(QMainWindow):
    operation_finished = Signal(object, object, object)

    def __init__(self, profile, database):
        super().__init__()
        self.profile = profile
        self.closing_session = False
        self.active_workspace = None
        self.workspace = Workspace(database)
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="profile")
        self.operation_finished.connect(self.finish_operation, Qt.ConnectionType.QueuedConnection)
        self.setWindowTitle("AcademicOS")
        self.resize(1160, 740)

        self.navigation = Navigation()
        self.setCentralWidget(self.navigation)
        self.today = TodayPage()
        self.editor = WorkspacePage()
        self.editor.write_requested.connect(self.write)
        self.syllabus = SyllabusPage()
        self.syllabus.subject_changed.connect(self.load_syllabus)
        self.syllabus.write_requested.connect(self.write)
        self.syllabus.history_requested.connect(self.load_history)
        self.syllabus.note_requested.connect(self.load_note)
        self.focus = FocusPage()
        self.focus.write_requested.connect(self.write)
        self.focus.checkpoint_requested.connect(self.focus_checkpoint)
        self.plan = PlanPage()
        self.plan.write_requested.connect(self.write)
        self.plan.preview_requested.connect(self.preview_plan)
        self.plan.start_requested.connect(self.start_plan_block)
        self.preview_stop = None
        self.cancel_generation = QPushButton("&Cancel generation")
        self.cancel_generation.hide()
        self.cancel_generation.clicked.connect(self.cancel_plan_generation)
        self.statusBar().addPermanentWidget(self.cancel_generation)
        self.materials = MaterialsPage(profile)
        self.materials.load_requested.connect(self.load_materials)
        self.materials.write_requested.connect(self.write)
        self.coursework = CourseworkPage()
        self.coursework.write_requested.connect(self.write)
        self.coursework.material_requested.connect(self.open_coursework_materials)
        self.timetable = TimetablePage()
        self.timetable.load_requested.connect(self.load_timetable)
        self.timetable.write_requested.connect(self.write)
        self.timetable.export_requested.connect(self.export_calendar)
        self.reports = ReportsPage()
        self.reports.requested.connect(self.load_report)

        self.backup = BackupPage(self.export,self.restore)

        for page,title,key,group,description,extra in (
            (self.today,"Today","today","Study","",False),
            (self.editor,"Workspace","workspace","Study","Create a year and add its subjects.",False),
            (self.syllabus,"Subjects","subjects","Study","Paste syllabus units and track topic coverage.",False),
            (self.materials,"PDF folders","materials","Study","Keep your PDFs together by subject.",False),
            (self.plan,"Study plan","plan","Study","Turn your syllabus and study hours into a plan.",False),
            (self.focus,"FocusForge","focus","Study","Start a focused session for a subject or topic.",False),
            (self.backup,"Backup & data","data","Data","Save a backup or restore one from another computer.",False),
            (self.coursework,"Coursework","coursework","Extra tools","Manage assignments, practicals and due dates.",True),
            (self.timetable,"Timetable","timetable","Extra tools","Manage weekly classes and mark attendance.",True),
            (self.reports,"Reports","reports","Extra tools","Explore your focus, progress and attendance over time.",True),
        ):
            self.navigation.add_page(page,title,key,group,description,extra=extra)

        for title,action in (
            ("New workspace",self.add_year),
            ("Subject",self.add_subject),
            ("Paste syllabus unit",self.add_unit),
            ("PDFs",self.add_pdf),
            ("To-do",self.add_todo),
        ):
            self.navigation.add_menu.addAction(title).triggered.connect(action)

        self.today.open_workspace.connect(lambda:self.navigation.setCurrentWidget(self.editor))
        self.today.add_subject.connect(self.add_subject)
        self.today.paste_syllabus.connect(self.add_unit)
        self.today.open_plan.connect(lambda:self.navigation.setCurrentWidget(self.plan))
        self.editor.subject_requested.connect(self.open_subject)
        self.today.open_coursework.connect(lambda:self.navigation.setCurrentWidget(self.coursework))
        self.today.add_task.connect(self.add_todo)
        self.today.complete_task.connect(self.finish_todo)
        self.today.start_block.connect(self.start_plan_block)
        self.today.start_review.connect(self.start_review)
        self.navigation.currentChanged.connect(self.page_changed)
        self.navigation.period_changed.connect(self.switch_workspace)
        self.reminder_timer = QTimer(self)
        self.reminder_timer.setSingleShot(True)
        self.reminder_timer.timeout.connect(self.check_coursework_reminders)
        self.plan_timer = QTimer(self)
        self.plan_timer.setSingleShot(True)
        self.plan_timer.timeout.connect(self.catch_up_plan)
        self.read_workspace()

    def navigate_without_loading(self,page):
        self.navigation.blockSignals(True)
        self.navigation.setCurrentWidget(page)
        self.navigation.blockSignals(False)

    def add_year(self):
        self.navigate_without_loading(self.editor)
        self.editor.create_year()

    def add_subject(self):
        self.navigate_without_loading(self.editor)
        self.editor.add_subject()

    def open_subject(self,key):
        self.navigate_without_loading(self.syllabus)
        self.load_syllabus(key)

    def add_unit(self):
        if self.navigation.currentWidget() is self.syllabus and self.syllabus.subject.currentData() is not None:
            self.syllabus.open_paste()
        else:
            self.navigate_without_loading(self.syllabus)
            self.load_syllabus(None,after=lambda data:
                self.syllabus.open_paste() if len(data[0])==1 else
                self.statusBar().showMessage("Choose a subject, then select Paste syllabus unit."))

    def add_pdf(self):
        if self.navigation.currentWidget() is self.materials and not self.materials.folder_mode:
            self.materials.choose_pdfs()
        else:
            self.navigate_without_loading(self.materials)
            self.materials.show_folders()
            def choose(data):
                if len(data[0])==1:
                    self.materials.show_files()
                    self.materials.choose_pdfs()
                else:
                    self.statusBar().showMessage("Open a subject folder, then select Add PDFs.")
            self.load_materials(None,"",after=choose)

    def add_todo(self):
        def loaded(snapshot,error):
            if error:
                self.statusBar().showMessage(error)
                return
            records,active=snapshot
            subjects=[row for row in records["subject"] if row.parent==active and not row.archived]
            if not subjects:
                self.statusBar().showMessage("Add a subject before creating a to-do.")
                self.add_subject()
                return
            dialog=TodoDialog(subjects,self)
            def saved(_,error):
                if error:
                    dialog.error.setText(error)
                    dialog.open()
                else:
                    dialog.deleteLater()
            dialog.accepted.connect(lambda:self.write(save_coursework,dialog.values(),saved))
            dialog.rejected.connect(dialog.deleteLater)
            dialog.open()
        self.navigate_without_loading(self.today)
        self.submit(self.workspace.snapshot,loaded)

    def finish_todo(self,key):
        def completed(_,error):
            if error:
                self.today.reset_task(key)
        self.write(set_coursework_status,(key,"finished"),completed)

    def switch_workspace(self,key):
        def selected(_,error):
            if not error:
                self.editor.active=key
                self.materials.show_folders()
        self.write(select_semester,(key,),selected)

    def arm_plan_timer(self, deadline):
        self.plan_timer.stop()
        if deadline is not None:
            self.plan_timer.start(max(1, min(2_147_000_000, int((deadline - time()) * 1000) + 1)))

    def catch_up_plan(self):
        if not self.navigation.isEnabled():
            self.plan_timer.start(250)
            return
        if self.navigation.currentWidget() is self.plan:
            self.load_plan()
        elif self.navigation.currentIndex() == 0:
            self.read_workspace()
        else:
            def query():
                self.workspace.write(expire_blocks, int(time()))
                return next_block_expiry(self.workspace.database)
            self.submit(query, lambda result, error: self.arm_plan_timer(result) if not error
                        else self.statusBar().showMessage(error))

    def load_plan(self):
        def query():
            self.workspace.write(expire_blocks, int(time()))
            return read_plan(self.workspace.database), next_block_expiry(self.workspace.database)
        def loaded(result, error):
            if error:
                self.statusBar().showMessage(error)
            else:
                plan, deadline = result
                self.plan.refresh(plan)
                self.arm_plan_timer(deadline)
        self.submit(query, loaded)

    def cancel_plan_generation(self):
        if self.preview_stop is not None:
            self.preview_stop.set()
            self.cancel_generation.setEnabled(False)
            self.statusBar().showMessage("Cancelling plan preview…")

    def preview_plan(self, semester, minutes):
        stop = Event()
        self.preview_stop = stop
        self.cancel_generation.setEnabled(True)
        self.cancel_generation.show()
        self.statusBar().showMessage("Generating plan preview…")

        def loaded(result, error):
            self.preview_stop = None
            self.cancel_generation.hide()
            if stop.is_set():
                self.statusBar().showMessage("Plan preview cancelled.", 3000)
            elif error:
                self.statusBar().showMessage(error)
            else:
                self.statusBar().clearMessage()
                self.plan.show_preview(result)
        self.submit(lambda: make_preview(self.workspace.database, semester, minutes,
                                        cancelled=stop.is_set), loaded)

    def start_plan_block(self, row):
        if row and row["status"] == "scheduled":
            self.start_study(row["subject"],row["topic"],row["purpose"],row["id"])

    def start_review(self,row):
        self.start_study(row["subject"],row["topic"],"review")

    def start_study(self,subject,topic,purpose,block=None):
        sample=Sample.now()
        def started(_,error):
            if error:
                self.statusBar().showMessage(error)
                return
            self.focus.anchor=sample
            self.navigation.setCurrentWidget(self.focus)
        self.submit(lambda:self.workspace.write(start,subject,topic,"",purpose,sample,
                                                uuid4().hex,block),started)

    def load_focus(self):
        self.submit(lambda: read_study(self.workspace.database,active_only=True), self.show_focus)

    def show_focus(self, data, error):
        if error:
            self.statusBar().showMessage(error)
        else:
            self.focus.refresh(data)

    def focus_checkpoint(self, command, args, callback):
        def done(paused, error):
            callback(paused, error)
            if error:
                self.statusBar().showMessage(error)
            elif paused:
                self.load_focus()
        self.submit(lambda: self.workspace.write(command, *args), done)

    def load_materials(self,subject,search,*,after=None):
        def loaded(data,error):
            if error:
                self.statusBar().showMessage(error)
            else:
                self.materials.refresh(data)
                if after:
                    after(data)
        self.submit(lambda:read_materials(self.workspace.database,subject,search,
                                          include_coursework=True,active_only=True),loaded)

    def open_coursework_materials(self,subject,task):
        self.materials.subject.blockSignals(True)
        self.materials.subject.setCurrentIndex(self.materials.subject.findData(subject))
        self.materials.subject.blockSignals(False)
        self.materials.search.clear()
        self.materials.task=task
        self.materials.show_files()
        self.navigation.blockSignals(True)
        self.navigation.setCurrentWidget(self.materials)
        self.navigation.blockSignals(False)
        self.load_materials(subject,"")

    def show_reminders(self,result):
        count,deadline = result
        self.reminder_timer.stop()
        if deadline is not None:
            self.reminder_timer.start(max(1,min(2_147_000_000,int((deadline-time())*1000)+1)))
        if count:
            message = f"{count} coursework reminder{'s' if count != 1 else ''} due."
            self.statusBar().showMessage(message)
            notifier = which("notify-send")
            if notifier:
                QProcess.startDetached(notifier,["--app-name=AcademicOS","AcademicOS",message])

    def check_coursework_reminders(self):
        if not self.navigation.isEnabled():
            self.reminder_timer.start(250)
            return
        def loaded(result,error):
            if error:
                self.statusBar().showMessage(error)
            else:
                self.show_reminders(result)
        self.submit(lambda:self.workspace.write(deliver_coursework_reminders,affects_plan=False),loaded)

    def load_coursework(self):
        def query():
            _,active=self.workspace.snapshot()
            return (read_coursework(self.workspace.database,active),
                    self.workspace.write(deliver_coursework_reminders,affects_plan=False))
        def loaded(result,error):
            if error:
                self.statusBar().showMessage(error)
            else:
                data,reminders=result
                self.coursework.refresh(data)
                self.show_reminders(reminders)
        self.submit(query,loaded)

    def load_timetable(self,first,last):
        def loaded(data,error):
            if error:
                self.statusBar().showMessage(error)
            else:
                self.timetable.refresh(data)
        self.submit(lambda:read_timetable(self.workspace.database,first,last),loaded)

    def export_calendar(self,semester,first,last,types):
        def preview(events,error):
            if error:
                self.statusBar().showMessage(error)
                return
            if not events:
                QMessageBox.information(self,"Calendar export","No events match this date range.")
                return
            shown="\n".join(event.label for event in events[:5])
            if QMessageBox.question(self,"Export calendar?",f"{len(events)} events from {first} to {last}."
                    f"\n\n{shown}\n\nExport this calendar snapshot?")!=QMessageBox.StandardButton.Yes:
                return
            filename,_=QFileDialog.getSaveFileName(self,"Export calendar","AcademicOS.ics",
                                                  "iCalendar (*.ics)")
            if filename:
                path=Path(filename)
                if not path.suffix:
                    path=path.with_suffix(".ics")
                self.submit(lambda:write_calendar(path,render_calendar(events,int(time()))),
                            lambda _,error:self.statusBar().showMessage(error or "Calendar exported."))
        self.submit(lambda:calendar_items(self.workspace.database,semester,first,last,types),preview)

    def load_report(self,first,last,semester,subject):
        def loaded(result,error):
            if error:
                self.statusBar().showMessage(error)
            else:
                self.reports.render(result,first,last)
        self.submit(lambda:read_report(self.workspace.database,first,last,semester,subject),loaded)

    def open_reports(self):
        def loaded(options,error):
            if error:
                self.statusBar().showMessage(error)
            else:
                self.reports.options(*options)
                self.reports.load()
        self.submit(lambda:report_options(self.workspace.database),loaded)

    def page_changed(self, index):
        if self.navigation.widget(index) is self.syllabus:
            self.load_syllabus(self.syllabus.subject.currentData())
        elif self.navigation.widget(index) is self.focus:
            self.load_focus()
        elif self.navigation.widget(index) is self.plan:
            self.load_plan()
        elif self.navigation.widget(index) is self.materials:
            self.materials.load()
        elif self.navigation.widget(index) is self.coursework:
            self.load_coursework()
        elif self.navigation.widget(index) is self.timetable:
            self.timetable.load()
        elif self.navigation.widget(index) is self.reports:
            self.open_reports()
        elif index == 0 or self.navigation.widget(index) is self.editor:
            self.read_workspace()

    def load_syllabus(self, subject, *, after=None):
        def loaded(data, error):
            if error:
                self.statusBar().showMessage(error)
            else:
                self.syllabus.refresh(data)
                if after:
                    after(data)
        self.submit(lambda: read_syllabus(self.workspace.database,subject,active_only=True),loaded)

    def load_note(self, topic):
        def loaded(body, error):
            if error:
                self.statusBar().showMessage(error)
            else:
                self.syllabus.show_note(topic, body)
        self.submit(lambda: read_note(self.workspace.database, topic), loaded)

    def load_history(self, topic):
        def loaded(data, error):
            if error:
                self.statusBar().showMessage(error)
            else:
                self.syllabus.show_history(data)
        self.submit(lambda: topic_history(self.workspace.database, topic), loaded)

    def read_workspace(self):
        def query():
            self.workspace.write(expire_blocks, int(time()))
            snapshot = self.workspace.snapshot()
            semester = snapshot[1]
            return (snapshot, read_revisions(self.workspace.database, semester, limit=100),
                    next_study_block(self.workspace.database, semester),
                    next_block_expiry(self.workspace.database),
                    upcoming_coursework(self.workspace.database,semester),
                    workspace_coverage(self.workspace.database,semester),
                    self.workspace.write(deliver_coursework_reminders,affects_plan=False))
        self.submit(query, self.show_workspace)

    def show_workspace(self, snapshot, error):
        if error:
            self.statusBar().showMessage(error)
            return
        workspace,revisions,block,deadline,coursework,coverage,reminders=snapshot
        self.show_reminders(reminders)
        self.arm_plan_timer(deadline)
        self.editor.refresh(workspace)
        self.today.refresh(workspace,revisions,block,coursework,coverage)
        records,active=workspace
        if active != self.active_workspace:
            self.active_workspace=active
            self.materials.show_folders()
        courses={record.id for record in records["course"] if not record.archived}
        years={record.id for record in records["academic_year"] if record.parent in courses}
        self.navigation.set_periods([
            (record.name,record.id) for record in records["semester"]
            if not record.archived and record.parent in years
        ],active)

    def submit(self, action, callback):
        self.navigation.setEnabled(False)
        future = self.worker.submit(action)

        def completed(result):
            try:
                value = result.result()
            except sqlite3.IntegrityError:
                self.operation_finished.emit(
                    callback, None, "The change conflicts with an existing record or invalid data."
                )
            except (sqlite3.Error, OSError):
                self.operation_finished.emit(
                    callback, None, "Could not access the data. Check permissions and available space."
                )
            except (BadZipFile, ValueError, RuntimeError) as error:
                self.operation_finished.emit(callback, None, str(error))
            except Exception:
                self.operation_finished.emit(callback, None, "The operation failed unexpectedly.")
            else:
                self.operation_finished.emit(callback, value, None)

        future.add_done_callback(completed)

    def finish_operation(self, callback, value, error):
        self.navigation.setEnabled(True)
        callback(value, error)

    def write(self, command, args, callback):
        def done(result, error):
            if callback:
                callback(result, error)
            if error:
                self.closing_session = False
                self.statusBar().showMessage(error)
            elif self.closing_session:
                QTimer.singleShot(0, self.close)
            else:
                self.statusBar().showMessage("Saved", 2000)
                if self.navigation.currentWidget() is self.syllabus:
                    self.load_syllabus(self.syllabus.subject.currentData())
                elif self.navigation.currentWidget() is self.focus:
                    self.load_focus()
                elif self.navigation.currentWidget() is self.plan:
                    self.load_plan()
                elif self.navigation.currentWidget() is self.materials:
                    self.materials.load()
                elif self.navigation.currentWidget() is self.coursework:
                    self.load_coursework()
                elif self.navigation.currentWidget() is self.timetable:
                    self.timetable.load()
                else:
                    self.read_workspace()
        self.submit(lambda: self.workspace.write(command, *args), done)

    def export(self):
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export AcademicOS backup", "academicos-backup.zip", "ZIP backups (*.zip)"
        )
        if filename:
            destination = Path(filename)
            if not destination.suffix:
                destination = destination.with_suffix(".zip")
            self.submit(lambda: export_profile(self.workspace.database, destination),
                        lambda _, error: self.statusBar().showMessage(error or "Backup saved."))

    def restore(self):
        if self.focus.active:
            self.statusBar().showMessage("Finish the active study session before restoring.")
            return
        filename, _ = QFileDialog.getOpenFileName(
            self, "Restore AcademicOS backup", "", "ZIP backups (*.zip)"
        )
        if not filename:
            return
        directory = TemporaryDirectory(dir=self.profile, prefix=".restore-")
        staged = Path(directory.name) / "academic.sqlite3"

        def preview(counts, error):
            if error:
                directory.cleanup()
                self.statusBar().showMessage(error)
                return
            summary = (f"{counts['course']} programmes, {counts['academic_year']} academic years, "
                       f"{counts['semester']} teaching periods, {counts['subject']} subjects, "
                       f"{counts['unit']} units and {counts['topic']} topic records.")
            summary += (f"\n{counts['managed_files']} managed files and "
                        f"{counts['external_references']} external file references.")
            confirmed = QMessageBox.question(
                self, "Replace active workspace?",
                f"This backup contains {summary}\n\n"
                "The previous database will remain in the profile directory."
            ) == QMessageBox.StandardButton.Yes
            if confirmed:
                self.submit(lambda: activate_restore(self.profile, staged), activated)
            else:
                directory.cleanup()

        def activated(path, error):
            directory.cleanup()
            if error:
                self.statusBar().showMessage(error)
                return
            self.workspace = Workspace(path)
            self.focus.anchor = None
            def recovered(_, error):
                self.statusBar().showMessage(error or "Backup restored.")
                self.read_workspace()
            def repair():
                self.workspace.write(recover)
                self.workspace.write(backfill)
            self.submit(repair, recovered)

        self.submit(lambda: stage_restore(Path(filename), staged), preview)

    def closeEvent(self, event):
        if not self.navigation.isEnabled():
            self.statusBar().showMessage("Wait for the current profile operation to finish.")
            event.ignore()
            return
        if self.focus.active and self.focus.active["state"] == "running":
            event.ignore()
            self.closing_session = True
            self.focus.pause()
            return
        self.worker.shutdown()
        super().closeEvent(event)

    def activate(self):
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
