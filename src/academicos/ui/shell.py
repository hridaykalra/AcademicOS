"""Main window, serialized background operations and navigation."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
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
    QFileDialog, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton, QTabWidget,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..adapters.ical import render_calendar, write_calendar
from ..application.calendar_export import calendar_items
from ..application.coursework import deliver_coursework_reminders, read_coursework, upcoming_coursework
from ..application.materials import read_materials
from ..application.reports import read_report, report_options
from ..application.revisions import backfill, calendar_zone, read_revisions
from ..application.plans import expire_blocks, make_preview, next_block_expiry, read_plan, next_study_block
from ..application.study import Sample, read_study, recover, start
from ..application.syllabus import read_note, read_syllabus, topic_history
from ..application.timetable import read_timetable
from ..application.workspace import Workspace
from ..storage.backup import activate_restore, export_profile, stage_restore
from .coursework import CourseworkPage, deadline_label
from .focus import FocusPage
from .materials import MaterialsPage
from .plans import PlanPage, stamp
from .reports import ReportsPage
from .syllabus import SyllabusPage
from .timetable import TimetablePage
from .workspace import WorkspacePage


class Shell(QMainWindow):
    operation_finished = Signal(object, object, object)

    def __init__(self, profile, database):
        super().__init__()
        self.profile = profile
        self.closing_session = False
        self.workspace = Workspace(database)
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="profile")
        self.operation_finished.connect(self.finish_operation, Qt.ConnectionType.QueuedConnection)
        self.setWindowTitle("AcademicOS")
        self.resize(980, 640)

        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("AcademicOS navigation")
        self.setCentralWidget(self.tabs)
        today = QWidget()
        layout = QVBoxLayout(today)
        layout.setContentsMargins(32, 28, 32, 28)
        title = QLabel("Today")
        heading = title.font()
        heading.setPointSize(heading.pointSize() + 8)
        heading.setBold(True)
        title.setFont(heading)
        layout.addWidget(title)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        open_workspace = QPushButton("Open &workspace")
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.next_block = QPushButton()
        self.next_block.hide()
        self.next_block.clicked.connect(lambda: self.start_plan_block(self.today_block))
        actions.addWidget(self.next_block)
        actions.addWidget(open_workspace)
        actions.addStretch()
        self.today_block = None
        layout.addWidget(QLabel("Revision queue"))
        self.revision_list = QTreeWidget()
        self.revision_list.setAccessibleName("Revision queue")
        self.revision_list.setHeaderLabels(["Topic", "Due", "Evidence"])
        self.revision_list.setColumnWidth(0, 360)
        self.revision_list.setRootIsDecorated(False)
        self.revision_list.setAlternatingRowColors(True)
        layout.addWidget(self.revision_list, 1)
        layout.addWidget(QLabel("Upcoming coursework"))
        self.due_coursework = QTreeWidget()
        self.due_coursework.setAccessibleName("Upcoming coursework")
        self.due_coursework.setHeaderLabels(["Coursework","Deadline"])
        self.due_coursework.setColumnWidth(0,360)
        self.due_coursework.setMaximumHeight(145)
        self.due_coursework.setRootIsDecorated(False)
        layout.addWidget(self.due_coursework)
        self.tabs.addTab(today, "Today")
        self.editor = WorkspacePage()
        self.editor.write_requested.connect(self.write)
        self.tabs.addTab(self.editor, "Workspace")
        open_workspace.clicked.connect(lambda: self.tabs.setCurrentWidget(self.editor))

        self.syllabus = SyllabusPage()
        self.syllabus.subject_changed.connect(self.load_syllabus)
        self.syllabus.write_requested.connect(self.write)
        self.syllabus.history_requested.connect(self.load_history)
        self.syllabus.note_requested.connect(self.load_note)
        self.tabs.addTab(self.syllabus, "Subjects")
        self.focus = FocusPage()
        self.focus.write_requested.connect(self.write)
        self.focus.checkpoint_requested.connect(self.focus_checkpoint)
        self.tabs.addTab(self.focus, "FocusForge")
        self.plan = PlanPage()
        self.plan.write_requested.connect(self.write)
        self.plan.preview_requested.connect(self.preview_plan)
        self.preview_stop = None
        self.cancel_generation = QPushButton("&Cancel generation")
        self.cancel_generation.hide()
        self.cancel_generation.clicked.connect(self.cancel_plan_generation)
        self.statusBar().addPermanentWidget(self.cancel_generation)
        self.plan.start_requested.connect(self.start_plan_block)
        self.tabs.addTab(self.plan, "Plan")
        self.materials = MaterialsPage(profile)
        self.materials.load_requested.connect(self.load_materials)
        self.materials.write_requested.connect(self.write)
        self.tabs.addTab(self.materials,"Materials")
        self.coursework = CourseworkPage()
        self.coursework.write_requested.connect(self.write)
        self.coursework.material_requested.connect(self.open_coursework_materials)
        self.tabs.addTab(self.coursework,"Coursework")
        self.timetable=TimetablePage()
        self.timetable.load_requested.connect(self.load_timetable)
        self.timetable.write_requested.connect(self.write)
        self.timetable.export_requested.connect(self.export_calendar)
        self.tabs.addTab(self.timetable,"Timetable")
        self.reports=ReportsPage()
        self.reports.requested.connect(self.load_report)
        self.tabs.addTab(self.reports,"Reports")
        self.reminder_timer = QTimer(self)
        self.reminder_timer.setSingleShot(True)
        self.reminder_timer.timeout.connect(self.check_coursework_reminders)
        self.tabs.currentChanged.connect(self.page_changed)
        self.plan_timer = QTimer(self)
        self.plan_timer.setSingleShot(True)
        self.plan_timer.timeout.connect(self.catch_up_plan)

        settings = QWidget()
        settings_layout = QVBoxLayout(settings)
        details = QLabel("Move your academic workspace to another computer with a backup.")
        details.setWordWrap(True)
        settings_layout.addWidget(details)
        for title, action in (("Export &backup", self.export), ("&Restore backup", self.restore)):
            button = QPushButton(title)
            button.clicked.connect(action)
            settings_layout.addWidget(button)
        settings_layout.addStretch()
        self.tabs.addTab(settings, "Data")
        self.read_workspace()

    def arm_plan_timer(self, deadline):
        self.plan_timer.stop()
        if deadline is not None:
            self.plan_timer.start(max(1, min(2_147_000_000, int((deadline - time()) * 1000) + 1)))

    def catch_up_plan(self):
        if not self.tabs.isEnabled():
            self.plan_timer.start(250)
            return
        if self.tabs.currentWidget() is self.plan:
            self.load_plan()
        elif self.tabs.currentIndex() == 0:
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
        if not row or row["status"] != "scheduled":
            return
        sample = Sample.now()
        def started(_, error):
            if error:
                self.statusBar().showMessage(error)
                return
            self.focus.anchor = sample
            self.tabs.setCurrentWidget(self.focus)
        self.submit(lambda: self.workspace.write(start, row["subject"], row["topic"], "",
                    row["purpose"], sample, uuid4().hex, row["id"]), started)

    def load_focus(self):
        self.submit(lambda: read_study(self.workspace.database), self.show_focus)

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

    def load_materials(self,subject,search):
        def loaded(data,error):
            if error:
                self.statusBar().showMessage(error)
            else:
                self.materials.refresh(data)
        self.submit(lambda:read_materials(self.workspace.database,subject,search,
                                          include_coursework=True),loaded)

    def open_coursework_materials(self,subject):
        self.materials.subject.blockSignals(True)
        self.materials.subject.setCurrentIndex(self.materials.subject.findData(subject))
        self.materials.subject.blockSignals(False)
        self.tabs.blockSignals(True)
        self.tabs.setCurrentWidget(self.materials)
        self.tabs.blockSignals(False)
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
        if not self.tabs.isEnabled():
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
            return (read_coursework(self.workspace.database),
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
        if self.tabs.widget(index) is self.syllabus:
            self.load_syllabus(self.syllabus.subject.currentData())
        elif self.tabs.widget(index) is self.focus:
            self.load_focus()
        elif self.tabs.widget(index) is self.plan:
            self.load_plan()
        elif self.tabs.widget(index) is self.materials:
            self.materials.load()
        elif self.tabs.widget(index) is self.coursework:
            self.load_coursework()
        elif self.tabs.widget(index) is self.timetable:
            self.timetable.load()
        elif self.tabs.widget(index) is self.reports:
            self.open_reports()
        elif index == 0:
            self.read_workspace()

    def load_syllabus(self, subject):
        def loaded(data, error):
            if error:
                self.statusBar().showMessage(error)
            else:
                self.syllabus.refresh(data)
        self.submit(lambda: read_syllabus(self.workspace.database, subject), loaded)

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
                    self.workspace.write(deliver_coursework_reminders,affects_plan=False))
        self.submit(query, self.show_workspace)

    def show_workspace(self, snapshot, error):
        if error:
            self.statusBar().showMessage(error)
            return
        workspace, revisions, self.today_block, deadline, coursework, reminders = snapshot
        self.due_coursework.clear()
        for row in coursework:
            self.due_coursework.addTopLevelItem(QTreeWidgetItem([
                f"{row['title']} · {row['subject_name']}",deadline_label(row),
            ]))
        if not coursework:
            self.due_coursework.addTopLevelItem(QTreeWidgetItem(["No active coursework"]))
        self.show_reminders(reminders)
        self.arm_plan_timer(deadline)
        self.next_block.setVisible(self.today_block is not None)
        if self.today_block:
            row = self.today_block
            self.next_block.setText(f"Start {row['title'] or row['subject_name']} · {stamp(row['start_utc'])}")
        self.editor.refresh(workspace)
        records, active = workspace
        self.revision_list.clear()
        today = datetime.now(calendar_zone()).date().isoformat()
        if not revisions:
            self.revision_list.addTopLevelItem(QTreeWidgetItem(["No reviews scheduled"]))
        for row, reasons in revisions:
            due = row["due_date"]
            label = "Overdue" if due < today else "Today" if due == today else due
            self.revision_list.addTopLevelItem(QTreeWidgetItem([
                f"{row['title']} · {row['name']}", label,
                " · ".join([row["reason"], *reasons]),
            ]))
        period = next((item for item in records["semester"] if item.id == active), None)
        if period:
            count = sum(subject.parent == active and not subject.archived
                        for subject in records["subject"])
            self.summary.setText(f"{period.name}\n{count} active subjects")
        else:
            self.summary.setText("Add your programme, academic year and teaching period "
                                 "in Workspace. Select a period to see it here.")

    def submit(self, action, callback):
        self.tabs.setEnabled(False)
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
        self.tabs.setEnabled(True)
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
                if self.tabs.currentWidget() is self.syllabus:
                    self.load_syllabus(self.syllabus.subject.currentData())
                elif self.tabs.currentWidget() is self.focus:
                    self.load_focus()
                elif self.tabs.currentWidget() is self.plan:
                    self.load_plan()
                elif self.tabs.currentWidget() is self.materials:
                    self.materials.load()
                elif self.tabs.currentWidget() is self.coursework:
                    self.load_coursework()
                elif self.tabs.currentWidget() is self.timetable:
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
        if not self.tabs.isEnabled():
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
