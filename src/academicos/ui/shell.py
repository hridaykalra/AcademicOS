"""Main window, serialized background operations and navigation."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog, QLabel, QMainWindow, QMessageBox, QPushButton, QTabWidget,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.revisions import backfill, calendar_zone, read_revisions
from ..application.study import read_study, recover
from ..application.syllabus import read_note, read_syllabus, topic_history
from ..application.workspace import Workspace
from ..storage.backup import activate_restore, export_profile, stage_restore
from .focus import FocusPage
from .syllabus import SyllabusPage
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
        layout.addWidget(open_workspace)
        layout.addWidget(QLabel("Revision queue"))
        self.revision_list = QTreeWidget()
        self.revision_list.setHeaderLabels(["Topic", "Due", "Evidence"])
        self.revision_list.setColumnWidth(0, 230)
        layout.addWidget(self.revision_list, 1)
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
        self.tabs.currentChanged.connect(self.page_changed)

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

    def page_changed(self, index):
        if self.tabs.widget(index) is self.syllabus:
            self.load_syllabus(self.syllabus.subject.currentData())
        elif self.tabs.widget(index) is self.focus:
            self.load_focus()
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
        self.submit(lambda: (self.workspace.snapshot(), read_revisions(self.workspace.database)),
                    self.show_workspace)

    def show_workspace(self, snapshot, error):
        if error:
            self.statusBar().showMessage(error)
            return
        workspace, revisions = snapshot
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
                else:
                    self.read_workspace()
        self.submit(lambda: self.workspace.write(command, *args), done)

    def export(self):
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export AcademicOS backup", "academicos-backup.zip", "ZIP backups (*.zip)"
        )
        if filename:
            self.submit(lambda: export_profile(self.workspace.database, Path(filename)),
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
