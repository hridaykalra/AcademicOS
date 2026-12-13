"""Main window, serialized background operations and navigation."""

from copy import deepcopy
from dataclasses import asdict, replace
from collections import Counter
from functools import partial
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
from shutil import which
from tempfile import TemporaryDirectory
from threading import Event
from time import time
from uuid import uuid4
from zipfile import BadZipFile

from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtCore import QFileSystemWatcher, QSettings, QEvent, QProcess, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QInputDialog, QMainWindow, QMessageBox, QPushButton, QWidget,
)

from ..adapters.ical import render_calendar, write_calendar
from ..application.assignments import read_assignments
from ..application.calendar_export import calendar_items
from ..application.coursework import deliver_coursework_reminders, read_coursework
from ..application.materials import download_pdf, library_file_counts, read_materials, read_pdf_folders
from ..application.reports import read_report, report_options
from ..application.revisions import backfill
from ..application.plans import expire_blocks, make_preview, next_block_expiry, next_study_block, read_plan
from ..application.study import Sample, current_focus, read_study, recover, start
from ..application.syllabus import (
    read_note, read_original_pastes, read_syllabus, read_topic_highlights, subject_coverages, topic_history, workspace_coverage,
)
from ..application.tasks import add_topic_task, change_task_state, delete_task, local_day, read_tasks, save_task, task_choices
from ..application.timetable import read_timetable
from ..application.workspace import Workspace, archive_record, create_workspace, rename_subject, rename_workspace, save_record, select_semester
from ..storage.backup import activate_restore, export_profile, stage_restore
from .preferences import OMARCHY, SYSTEM, SHORTCUTS, omarchy_theme_file, read_preferences, write_json
from .settings import SettingsDialog
from .theme import apply_theme
from .assignments import AssignmentsPage
from .backup import BackupPage
from .coursework import CourseworkPage
from .focus import FocusPage
from .materials import MaterialsPage
from .navigation import Navigation
from .plans import PlanPage
from .reports import ReportsPage
from .syllabus import SyllabusPage
from .timetable import TimetablePage
from .today import StudyTasksPage, TaskDialog, TodayPage
from .workspace import WorkspacePage


class Shell(QMainWindow):
    operation_finished = Signal(object, object, object)

    def __init__(self, profile, database):
        super().__init__()
        self.setProperty("themeContainer", True)
        self.profile = profile
        self.settings_path = Path(profile) / "appearance.json"
        initial = read_preferences(self.settings_path)
        apply_theme(QApplication.instance(), initial)
        self.closing_session = False
        self.active_workspace = None
        self.active_subjects = []
        self.pending_operations = 0
        self.checklist_date = None
        self.workspace = Workspace(database)
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="profile")
        self.operation_finished.connect(self.finish_operation, Qt.ConnectionType.QueuedConnection)
        self.setWindowTitle("AcademicOS")
        self.resize(1160, 740)

        self.navigation = Navigation()
        self.setCentralWidget(self.navigation)
        self.today = TodayPage()
        self.study_tasks = StudyTasksPage()
        self.editor = WorkspacePage()
        self.editor.write_requested.connect(self.write)
        self.syllabus = SyllabusPage()
        self.syllabus.subject_changed.connect(self.load_syllabus)
        self.syllabus.write_requested.connect(self.write)
        self.syllabus.history_requested.connect(self.load_history)
        self.syllabus.note_requested.connect(self.load_note)
        self.syllabus.subject_requested.connect(self.add_subject)
        self.syllabus.topic_requested.connect(self.add_syllabus_task)
        self.syllabus.focus_requested.connect(self.open_focus)
        self.syllabus.pdf_requested.connect(self.open_subject_pdfs)
        self.syllabus.originals_requested.connect(self.load_originals)
        self.focus = FocusPage()
        self.focus.write_requested.connect(self.write)
        self.focus.checkpoint_requested.connect(self.focus_checkpoint)
        self.focus.setup_requested.connect(self.add_subject)
        self.focus.workspace_requested.connect(self.switch_workspace)
        self.plan = PlanPage()
        self.plan.write_requested.connect(self.write)
        self.plan.preview_requested.connect(self.preview_plan)
        self.plan.start_requested.connect(self.start_plan_block)
        self.plan.workspace_requested.connect(self.add_year)
        self.plan.subject_requested.connect(self.add_subject)
        self.plan.syllabus_requested.connect(self.add_unit)
        self.preview_stop = None
        self.cancel_generation = QPushButton("&Cancel generation")
        self.cancel_generation.hide()
        self.cancel_generation.clicked.connect(self.cancel_plan_generation)
        self.statusBar().setProperty("themeRoot", True)
        self.statusBar().addPermanentWidget(self.cancel_generation)
        self.materials = MaterialsPage(profile, self.submit)
        self.materials.load_requested.connect(self.load_materials)
        self.materials.write_requested.connect(self.write)
        self.materials.subject_requested.connect(lambda: self.add_subject(after=self.open_subject_pdfs))
        self.materials.download_requested.connect(self.download_material)
        self.coursework = CourseworkPage()
        self.coursework.write_requested.connect(self.write)
        self.coursework.material_requested.connect(self.open_coursework_materials)
        self.timetable = TimetablePage()
        self.timetable.load_requested.connect(self.load_timetable)
        self.timetable.write_requested.connect(self.write)
        self.timetable.export_requested.connect(self.export_calendar)
        self.reports = ReportsPage()
        self.reports.requested.connect(self.load_report)

        self.assignments = AssignmentsPage()
        self.assignments.write_requested.connect(self.write)
        self.assignments.workspace_requested.connect(lambda: self.add_assignment())
        self.backup = BackupPage(self.export,self.restore)

        for page,title,key,group,description,extra in (
            (self.today,"Today","today","Study","",False),
            (self.editor,"Workspace","workspace","Study","",True),
            (self.syllabus,"Subjects","subjects","Study","Paste syllabus units and track topic coverage.",False),
            (self.materials,"PDFs","materials","Study","",False),
            (self.assignments,"Assignments","coursework","Study","",False),
            (self.plan,"Study Plan","plan","Study","",False),
            (self.focus,"FocusForge","focus","Study","",False),
            (self.study_tasks,"Study Tasks","checklist","Study","",False),
            (self.backup,"Backup & data","data","Data","",True),
            (self.coursework,"Coursework","coursework","Extra tools","Manage assignments, practicals and due dates.",True),
            (self.timetable,"Timetable","timetable","Extra tools","Manage weekly classes and mark attendance.",True),
            (self.reports,"Reports","reports","Extra tools","Explore your focus, progress and attendance over time.",True),
        ):
            self.navigation.add_page(page,title,key,group,description,extra=extra)

        self.study_tasks.open_workspace.connect(self.add_year)
        self.navigation.new_workspace.connect(self.add_year)
        self.study_tasks.add_subject.connect(self.add_subject)
        self.study_tasks.paste_syllabus.connect(self.add_unit)
        self.study_tasks.add_task.connect(self.add_todo)
        self.study_tasks.edit_task.connect(self.edit_task)
        self.study_tasks.delete_task.connect(lambda key: self.write(delete_task, (self.active_workspace, key), None))
        self.study_tasks.task_state.connect(self.set_task_state)
        self.study_tasks.add_suggestion.connect(self.add_syllabus_task)
        self.navigation.rename_workspace.connect(self.rename_active_workspace)
        self.navigation.backup_requested.connect(lambda: self.navigation.setCurrentWidget(self.backup))
        self.study_tasks.plan_requested.connect(lambda: self.navigation.setCurrentWidget(self.plan))
        self.study_tasks.focus_requested.connect(self.open_focus)
        self.study_tasks.block_requested.connect(self.start_plan_block)
        self.editor.subject_requested.connect(self.open_subject)
        self.navigation.currentChanged.connect(self.page_changed)
        self.navigation.period_changed.connect(self.switch_workspace)
        self.navigation.list.itemClicked.connect(self.reopen_library)
        self.reminder_timer = QTimer(self)
        self.reminder_timer.setSingleShot(True)
        self.reminder_timer.timeout.connect(self.check_coursework_reminders)
        self.plan_timer = QTimer(self)
        self.plan_timer.setSingleShot(True)
        self.plan_timer.timeout.connect(self.catch_up_plan)
        self.date_timer = QTimer(self)
        self.date_timer.setInterval(30_000)
        self.date_timer.timeout.connect(self.refresh_calendar_day)
        self.date_timer.start()
        self.geometry_store = QSettings(str(Path(profile) / "window.ini"), QSettings.Format.IniFormat)
        geometry = self.geometry_store.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)
        self.preferences = None
        self.shortcuts = {}
        self.expanded_mode = "Expanded"
        self.navigation.settings_requested.connect(self.open_settings)
        self.navigation.zen_requested.connect(partial(self.run_shortcut, "zen"))
        self.theme_files = QFileSystemWatcher(self)
        self.theme_refresh = QTimer(self, singleShot=True, interval=120)
        self.theme_refresh.timeout.connect(self.refresh_external_theme)
        self.theme_files.fileChanged.connect(lambda _: self.theme_refresh.start())
        self.theme_files.directoryChanged.connect(lambda _: self.theme_refresh.start())
        QApplication.instance().styleHints().colorSchemeChanged.connect(self.system_theme_changed)
        self.apply_preferences(initial, styled=True)
        self.read_workspace()

    def watch_theme(self):
        path = omarchy_theme_file()
        wanted = {str(p) for p in (path, path.parent, path.parent.parent)
                  if p.exists()} if self.preferences.theme == OMARCHY else set()
        current = set(self.theme_files.files() + self.theme_files.directories())
        if current - wanted:
            self.theme_files.removePaths(sorted(current - wanted))
        if wanted - current:
            self.theme_files.addPaths(sorted(wanted - current))

    def system_theme_changed(self, *_):
        if self.preferences and self.preferences.theme in (SYSTEM, OMARCHY):
            self.theme_refresh.start()

    def refresh_external_theme(self):
        self.apply_preferences(self.preferences, force=True)

    def apply_preferences(self, prefs, force=False, styled=False):
        old = self.preferences
        self.preferences = deepcopy(prefs)
        visual = ("theme", "custom", "overrides", "font_size", "font_family", "font_weight",
                  "density", "buttons", "cards", "padding", "radius", "border_width")
        changed = lambda keys: old is None or any(getattr(old, k) != getattr(prefs, k) for k in keys)
        repaint = force or changed(visual)
        if repaint and not styled:
            apply_theme(QApplication.instance(), prefs)
        if repaint or changed(("sidebar", "sidebar_width", "icon_size", "animation", "spacing")):
            self.navigation.customize(self.preferences)
        if changed(("dashboard", "hidden", "study_tools")):
            self.study_tasks.customize(prefs)
        if changed(("shortcuts",)):
            for key, (_, default) in SHORTCUTS.items():
                if key not in self.shortcuts:
                    shortcut = QShortcut(self)
                    shortcut.activated.connect(partial(self.run_shortcut, key))
                    self.shortcuts[key] = shortcut
                self.shortcuts[key].setKey(QKeySequence(prefs.shortcuts.get(key, default)))
        if changed(("window",)):
            state = self.windowState() & ~(Qt.WindowState.WindowFullScreen | Qt.WindowState.WindowMaximized)
            state |= {"Normal": Qt.WindowState.WindowNoState, "Maximized": Qt.WindowState.WindowMaximized,
                      "Full screen": Qt.WindowState.WindowFullScreen}[prefs.window]
            self.setWindowState(state)
        self.watch_theme()

    def run_shortcut(self, key):
        if not self.is_idle() or QApplication.activeModalWidget():
            return
        if key == "settings":
            self.open_settings("Settings")
        elif key in ("zen", "sidebar"):
            current = self.preferences.sidebar
            if key == "zen" and current != "Hidden":
                self.expanded_mode = current
            mode = (self.expanded_mode if current == "Hidden" else "Hidden") if key == "zen" else (
                "Icons only" if current == "Expanded" else "Expanded")
            prefs = replace(self.preferences, sidebar=mode)
            try:
                write_json(self.settings_path, asdict(prefs))
            except (ValueError, OSError) as error:
                self.statusBar().showMessage(str(error))
                return
            self.apply_preferences(prefs)
        elif key == "new_task":
            self.add_todo()
        else:
            pages = {"today": self.today, "subjects": self.syllabus, "pdfs": self.materials,
                     "assignments": self.assignments, "plan": self.plan, "focus": self.focus}
            self.navigation.setCurrentWidget(pages[key])

    def open_settings(self, section):
        if section == "About AcademicOS":
            QMessageBox.about(self, section, "AcademicOS 0.13.1\nAn offline academic workspace for your subjects, study plans and PDFs.")
            return
        dialog = SettingsDialog(self, self.preferences, self.settings_path, section)
        dialog.preview.connect(self.apply_preferences)
        dialog.exec()
        dialog.deleteLater()

    def navigate_without_loading(self,page):
        self.navigation.blockSignals(True)
        self.navigation.setCurrentWidget(page)
        self.navigation.blockSignals(False)

    def add_year(self, *, after=None):
        self.editor.create_year(submit=partial(self.write, after=after))

    def add_subject(self, *, after=None):
        if self.active_workspace is None:
            self.add_year(after=lambda _: self.add_subject(after=after))
        else:
            self.editor.add_subject(submit=partial(self.write, after=after))

    def add_assignment(self):
        if self.active_workspace is None:
            self.add_year(after=lambda _: self.add_assignment())
        else:
            self.navigate_without_loading(self.assignments)
            self.load_assignments(after=self.assignments.begin)

    def load_assignments(self, *, after=None):
        workspace = self.active_workspace
        def loaded(rows, error):
            if error:
                self.statusBar().showMessage(error)
            else:
                self.assignments.refresh(workspace, rows)
                if after:
                    after()
        self.submit(lambda: read_assignments(self.workspace.database, workspace), loaded)

    def open_subject(self, key):
        self.navigate_without_loading(self.syllabus)
        self.load_syllabus(key)

    def with_subject(self, title, action):
        page = self.navigation.currentWidget()
        if page is self.syllabus and self.syllabus.subject.currentData() is not None:
            return action(self.syllabus.subject.currentData())
        if page is self.materials and not self.materials.folder_mode:
            return action(self.materials.subject.currentData())
        if not self.active_subjects:
            self.add_subject(after=action)
            return
        if len(self.active_subjects) == 1:
            action(self.active_subjects[0].id)
            return
        counts = Counter(row.name for row in self.active_subjects)
        labels = [row.name if counts[row.name] == 1 else f"{row.name} ({row.id})"
                  for row in self.active_subjects]
        dialog = QInputDialog(self)
        dialog.setWindowTitle(title)
        dialog.setLabelText("Subject")
        dialog.setComboBoxItems(labels)
        if dialog.exec():
            action(self.active_subjects[labels.index(dialog.textValue())].id)

    def add_unit(self):
        def paste(subject):
            self.navigate_without_loading(self.syllabus)
            self.load_syllabus(subject, after=lambda _: self.syllabus.open_paste())

        self.with_subject("Add syllabus", paste)

    def open_subject_pdfs(self, subject):
        self.navigate_without_loading(self.materials)
        self.materials.open_subject(subject)

    def add_todo(self):
        self.open_task()

    def edit_task(self, row):
        self.open_task(row)

    def open_task(self, row=None, *, subject=None):
        workspace = self.active_workspace
        if workspace is None:
            self.add_year(after=lambda _: self.open_task(row, subject=subject))
            return
        self.navigate_without_loading(self.study_tasks)

        def loaded(choices, error):
            if error:
                self.statusBar().showMessage(error)
                return
            dialog = TaskDialog(self, choices, row, subject=subject)

            def saved(_, error):
                if error:
                    dialog.error.setText(error)
                    dialog.open()
                else:
                    dialog.deleteLater()

            dialog.accepted.connect(lambda: self.write(save_task, (workspace, *dialog.values()), saved))
            dialog.rejected.connect(dialog.deleteLater)
            dialog.rejected.connect(self.read_workspace)
            dialog.open()
            dialog.title.setFocus()
            if row:
                dialog.title.selectAll()

        self.submit(lambda: task_choices(self.workspace.database, workspace), loaded)

    def add_syllabus_task(self, topic):
        def added(_, error):
            self.study_tasks.suggestion_added(topic, error)
            if not error:
                QTimer.singleShot(0, lambda: self.statusBar().showMessage("Topic added to Today", 3500))
        self.write(add_topic_task, (self.active_workspace, topic), added)

    def set_task_state(self, key, done, cover):
        self.write(change_task_state, (self.active_workspace, key, done, cover),
                   lambda _, error: self.read_workspace() if error else None)

    def rename_active_workspace(self):
        title, ok = QInputDialog.getText(self, "Rename workspace", "Workspace name",
                                        text=self.navigation.period.currentText())
        if ok:
            self.write(rename_workspace, (self.active_workspace, title), None)

    def reopen_library(self, item):
        index = item.data(Qt.ItemDataRole.UserRole)
        if self.navigation.widget(index) is self.syllabus and self.syllabus.subject.currentData() is not None:
            self.load_syllabus(None)
        elif self.navigation.widget(index) is self.materials and not self.materials.folder_mode:
            self.materials.open_library()

    def switch_workspace(self, key):
        if key == self.active_workspace:
            return

        def selected(_, error):
            if error:
                self.read_workspace()
            else:
                self.editor.active = key

        self.write(select_semester, (key,), selected)

    def arm_plan_timer(self, deadline):
        self.plan_timer.stop()
        if deadline is not None:
            self.plan_timer.start(max(1, min(2_147_000_000, int((deadline - time()) * 1000) + 1)))

    def catch_up_plan(self):
        if not self.is_idle():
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

    def load_plan(self, *, after=None):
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
                if after:
                    after()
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
        if not row:
            return
        if row["status"] == "started":
            self.open_focus()
        elif row["status"] == "scheduled":
            self.start_study(row["subject"], row["topic"], row["purpose"], row["id"])

    def start_review(self,row):
        self.start_study(row["subject"],row["topic"],"review")

    def start_study(self,subject,topic,purpose,block=None):
        sample=Sample.now()
        def started(session, error):
            if error:
                self.statusBar().showMessage(error)
                if block is not None:
                    self.refresh_current_study_page()
                return
            if session is not None:
                self.focus.anchor = sample
            else:
                self.statusBar().showMessage("Finish the open session before starting this block.")
            self.open_focus()

        def start_or_open():
            if block is not None and current_focus(self.workspace.database):
                return None
            return self.workspace.write(start, subject, topic, "", purpose, sample, uuid4().hex, block)

        self.submit(start_or_open, started)

    def refresh_current_study_page(self):
        if self.navigation.currentWidget() is self.plan:
            self.load_plan()
        elif self.navigation.currentWidget() in (self.today, self.study_tasks):
            self.read_workspace()

    def open_focus(self, subject=None, topic=None):
        self.navigate_without_loading(self.focus)
        self.load_focus(subject=subject, topic=topic)

    def load_focus(self, *, subject=None, topic=None):
        def loaded(data, error):
            if error:
                self.statusBar().showMessage(error)
            else:
                self.focus.refresh(data, self.active_workspace)
                if subject is not None:
                    self.focus.prefill(subject, topic)

        self.submit(lambda: read_study(self.workspace.database, active_only=True), loaded)

    def focus_checkpoint(self, command, args, callback):
        if not self.is_idle():
            return
        def done(paused, error):
            callback(paused, error)
            if error:
                self.statusBar().showMessage(error)
            elif paused:
                self.load_focus()
                if self.navigation.currentWidget() in (self.today, self.study_tasks):
                    self.read_workspace()
        self.submit(lambda: self.workspace.write(command, *args), done)

    def load_materials(self,subject,search,*,after=None):
        def loaded(data,error):
            if error:
                self.statusBar().showMessage(error)
            else:
                materials, folders, counts = data
                self.materials.refresh(materials, folders, counts=counts, workspace=self.active_workspace)
                if after:
                    after(materials)

        workspace = self.active_workspace
        library = self.materials.folder_mode
        def query():
            database = self.workspace.database
            data = read_materials(database, subject, search, include_coursework=True, active_only=True,
                                  subjects_only=library)
            folders = [] if library else read_pdf_folders(database, data[1])
            counts = library_file_counts(database, workspace) if library else None
            return data, folders, counts

        self.submit(query, loaded)

    def download_material(self, row, path):
        def downloaded(_, error):
            if error:
                QMessageBox.warning(self, "Download failed", error)
            else:
                self.statusBar().showMessage("PDF downloaded", 2500)
        self.submit(lambda: download_pdf(self.profile, row, path), downloaded)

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
        if not self.is_idle():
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
            self.load_syllabus(None)
        elif self.navigation.widget(index) is self.focus:
            self.load_focus()
        elif self.navigation.widget(index) is self.plan:
            self.load_plan()
        elif self.navigation.widget(index) is self.materials:
            self.materials.show_folders()
            self.materials.load()
        elif self.navigation.widget(index) is self.assignments:
            self.load_assignments()
        elif self.navigation.widget(index) is self.coursework:
            self.load_coursework()
        elif self.navigation.widget(index) is self.timetable:
            self.timetable.load()
        elif self.navigation.widget(index) is self.reports:
            self.open_reports()
        elif self.navigation.widget(index) in (self.today, self.study_tasks, self.editor):
            self.read_workspace()

    def load_syllabus(self, subject, *, after=None):
        def loaded(data, error):
            if error:
                self.statusBar().showMessage(error)
            else:
                syllabus, coverage, highlights = data
                self.syllabus.refresh(syllabus, coverage, workspace=self.active_workspace, highlights=highlights)
                if after:
                    after(syllabus)
        database = self.workspace.database
        active = self.active_workspace
        def query():
            syllabus = read_syllabus(database, subject, active_only=True, exact=True)
            if syllabus[1] is None:
                return syllabus, subject_coverages(database, active), {}
            return syllabus, None, read_topic_highlights(database, syllabus[1])

        self.submit(query, loaded)

    def load_originals(self, subject):
        def loaded(pastes, error):
            if error:
                self.statusBar().showMessage(error)
            else:
                self.syllabus.show_originals(pastes)
        self.submit(lambda: read_original_pastes(self.workspace.database, subject), loaded)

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

    def refresh_calendar_day(self):
        if (self.navigation.currentWidget() in (self.today, self.study_tasks) and self.is_idle()
                and local_day() != self.checklist_date):
            self.read_workspace()

    def read_workspace(self, callback=None):
        day = local_day()

        def query():
            self.workspace.write(expire_blocks, int(time()))
            snapshot = self.workspace.snapshot()
            semester = snapshot[1]
            return (snapshot, read_tasks(self.workspace.database, semester, day, include_all=True),
                    next_block_expiry(self.workspace.database),
                    workspace_coverage(self.workspace.database, semester),
                    next_study_block(self.workspace.database, semester),
                    current_focus(self.workspace.database, semester) if semester is not None else None)
        def loaded(snapshot, error):
            if not error:
                self.checklist_date = day
            (callback or self.show_workspace)(snapshot, error)

        self.submit(query, loaded)

    def show_workspace(self, snapshot, error):
        if error:
            self.statusBar().showMessage(error)
            return
        workspace, daily, deadline, coverage, block, focus = snapshot
        self.arm_plan_timer(deadline)
        self.editor.refresh(workspace)
        records,active=workspace
        self.today.refresh(workspace, daily[0], coverage, self.checklist_date)
        self.study_tasks.refresh(workspace, daily, coverage, block, focus, day=self.checklist_date)
        self.active_subjects = [row for row in records["subject"] if row.parent == active and not row.archived]
        if active != self.active_workspace:
            self.active_workspace=active
            self.materials.show_folders()
        courses={record.id for record in records["course"] if not record.archived}
        years={record.id for record in records["academic_year"] if record.parent in courses}
        self.navigation.set_periods([
            (record.name,record.id) for record in records["semester"]
            if not record.archived and record.parent in years
        ],active)

    def is_idle(self):
        return self.pending_operations == 0

    def eventFilter(self, watched, event):
        # Keep the current page painted normally while a database operation
        # finishes. Block input that could act on the old workspace or rows.
        if self.pending_operations and event.type() in (
            QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
            QEvent.Type.MouseButtonDblClick, QEvent.Type.KeyPress,
            QEvent.Type.KeyRelease, QEvent.Type.ContextMenu, QEvent.Type.Wheel,
        ):
            if isinstance(watched, QWidget) and watched.window().objectName() != "PdfPreview" and (
                watched is self.navigation or self.navigation.isAncestorOf(watched)
            ):
                return True
        return super().eventFilter(watched, event)

    def submit(self, action, callback):
        if not self.pending_operations:
            QApplication.instance().installEventFilter(self)
        self.pending_operations += 1
        if not self.statusBar().currentMessage():
            self.statusBar().showMessage("Loading…")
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
        self.pending_operations -= 1
        if self.pending_operations == 0:
            QApplication.instance().removeEventFilter(self)
            if self.statusBar().currentMessage() == "Loading…":
                self.statusBar().clearMessage()
        callback(value, error)

    def write(self, command, args, callback, *, after=None):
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
                if command is create_workspace:
                    self.navigate_without_loading(self.today)
                    def ready(snapshot, issue):
                        self.show_workspace(snapshot, issue)
                        if not issue and after:
                            after(result)
                    self.read_workspace(ready)
                elif (command is save_record and args[0] == "subject" and not args[1].id
                      and self.navigation.currentWidget() is not self.editor):
                    def ready(snapshot, issue):
                        self.show_workspace(snapshot, issue)
                        if not issue:
                            (after or self.open_subject)(result)
                    self.read_workspace(ready)
                elif command is select_semester:
                    def ready(snapshot, issue):
                        self.show_workspace(snapshot, issue)
                        if issue:
                            return
                        page = self.navigation.currentWidget()
                        if page is self.syllabus:
                            self.syllabus.last_subject = None
                            self.load_syllabus(None)
                        elif page in (self.focus, self.materials, self.plan, self.assignments):
                            self.page_changed(self.navigation.currentIndex())
                    self.read_workspace(ready)
                elif command in (rename_subject, rename_workspace, archive_record):
                    def ready(snapshot, issue):
                        self.show_workspace(snapshot, issue)
                        if not issue and self.navigation.currentWidget() is self.syllabus:
                            self.load_syllabus(self.syllabus.subject.currentData())
                    self.read_workspace(ready)
                elif self.navigation.currentWidget() is self.syllabus:
                    self.load_syllabus(self.syllabus.subject.currentData())
                elif self.navigation.currentWidget() is self.focus:
                    self.load_focus()
                elif self.navigation.currentWidget() is self.plan:
                    self.load_plan()
                elif self.navigation.currentWidget() is self.materials:
                    self.materials.load()
                elif self.navigation.currentWidget() is self.assignments:
                    self.load_assignments()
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
            summary += (f"\n{counts['daily_task']} study tasks, {counts['assignment']} assignments "
                        f"and {counts['pdf_folder']} PDF folders.")
            confirmed = QMessageBox.question(
                self, "Replace all workspaces in this profile?",
                f"This backup contains {summary}\n\n"
                "Restoring activates all workspaces in this backup. The previous profile stays on disk."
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
            # Restored databases can reuse IDs from the previous profile.
            self.active_workspace = None
            self.plan.preview = None
            self.syllabus.library_workspace = None
            self.materials.library_workspace = None
            self.study_tasks.workspace = None
            self.focus.workspace = None
            self.assignments.drafts.clear()
            self.assignments.cancel_edit()
            self.focus.anchor = None
            def recovered(_, error):
                self.navigate_without_loading(self.today)
                self.statusBar().showMessage(error or "Backup restored.")
                self.read_workspace()
            def repair():
                self.workspace.write(recover)
                self.workspace.write(backfill)
            self.submit(repair, recovered)

        def inspect_backup():
            if current_focus(self.workspace.database):
                raise ValueError("Finish the active study session before restoring.")
            return stage_restore(Path(filename), staged)

        self.submit(inspect_backup, preview)

    def closeEvent(self, event):
        if not self.is_idle():
            self.statusBar().showMessage("Wait for the current profile operation to finish.")
            event.ignore()
            return
        if self.focus.active and self.focus.active["state"] == "running":
            event.ignore()
            self.closing_session = True
            self.focus.pause()
            return
        self.date_timer.stop()
        self.plan_timer.stop()
        self.reminder_timer.stop()
        self.geometry_store.setValue("geometry", self.saveGeometry())
        self.worker.shutdown()
        super().closeEvent(event)

    def activate(self):
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
