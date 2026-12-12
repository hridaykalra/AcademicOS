"""Main window, serialized background operations and navigation."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog, QLabel, QMainWindow, QMessageBox, QPushButton, QTabWidget,
    QVBoxLayout, QWidget,
)

from ..application.workspace import Workspace
from ..storage.backup import activate_restore, export_profile, stage_restore
from .workspace import WorkspacePage


class Shell(QMainWindow):
    operation_finished = Signal(object, object, object)

    def __init__(self, profile, database):
        super().__init__()
        self.profile = profile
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
        layout.addStretch()
        self.tabs.addTab(today, "Today")
        self.editor = WorkspacePage()
        self.editor.write_requested.connect(self.write)
        self.tabs.addTab(self.editor, "Workspace")
        open_workspace.clicked.connect(lambda: self.tabs.setCurrentWidget(self.editor))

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

    def read_workspace(self):
        self.submit(self.workspace.snapshot, self.show_workspace)

    def show_workspace(self, snapshot, error):
        if error:
            self.statusBar().showMessage(error)
            return
        self.editor.refresh(snapshot)
        records, active = snapshot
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
                self.statusBar().showMessage(error)
            else:
                self.statusBar().showMessage("Saved", 2000)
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
                       f"{counts['semester']} teaching periods, {counts['subject']} subjects.")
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
            self.statusBar().showMessage("Backup restored.")
            self.read_workspace()

        self.submit(lambda: stage_restore(Path(filename), staged), preview)

    def closeEvent(self, event):
        if not self.tabs.isEnabled():
            self.statusBar().showMessage("Wait for the current profile operation to finish.")
            event.ignore()
            return
        self.worker.shutdown()
        super().closeEvent(event)

    def activate(self):
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
