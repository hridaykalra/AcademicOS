"""Exam, availability and plan controls."""

from datetime import datetime
import json
from time import time
from uuid import uuid4

from PySide6.QtCore import QDate, QDateTime, Qt, QTime, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QDateTimeEdit, QDialog, QDialogButtonBox,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QTabWidget, QTimeEdit, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.plans import (
    apply_preview, archive_exam, edit_block, remove_availability, save_availability, save_exam, save_study_window,
)
from ..application.revisions import calendar_zone
from .panels import actions_menu, button, label, panel, prepare_table


def stamp(seconds, zone=None):
    return datetime.fromtimestamp(seconds, zone or calendar_zone()).strftime("%a %d %b %H:%M")


class ExamDialog(QDialog):
    def __init__(self, subjects, leaves, row, parent):
        super().__init__(parent)
        self.setWindowTitle("Edit exam" if row else "Add exam")
        form = QFormLayout(self)
        row = row or {}
        self.key = row.get("id")
        self.selected = set(row.get("topics", []))
        self.leaves = leaves
        self.title = QLineEdit(row.get("title", ""))
        self.subject = QComboBox()
        for subject in subjects:
            self.subject.addItem(subject["name"], subject["id"])
        if row:
            self.subject.setCurrentIndex(self.subject.findData(row["subject"]))
        self.day = QDateEdit(QDate.fromString(row["exam_date"], "yyyy-MM-dd") if row
                             else QDate.currentDate().addDays(1))
        self.day.setCalendarPopup(True)
        self.timed = QCheckBox("Exam time is known")
        value = row.get("wall_min")
        self.timed.setChecked(value is not None)
        self.wall = QTimeEdit(QTime(*(divmod(value, 60) if value is not None else (9, 0))))
        self.wall.setEnabled(self.timed.isChecked())
        self.timed.toggled.connect(self.wall.setEnabled)
        self.whole = QCheckBox("Whole syllabus")
        self.whole.setChecked(row.get("scope_mode") != "selected")
        self.scope = QListWidget()
        self.whole.toggled.connect(self.scope.setDisabled)
        self.scope.setDisabled(self.whole.isChecked())
        self.subject.currentIndexChanged.connect(self.fill_scope)
        self.fill_scope()
        for label, control in (("Title", self.title), ("Subject", self.subject),
                               ("Date", self.day), ("", self.timed), ("Start time", self.wall),
                               ("", self.whole), ("Topics", self.scope)):
            form.addRow(label, control)
        self.error = QLabel()
        self.error.setWordWrap(True)
        form.addRow(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def fill_scope(self):
        self.scope.clear()
        for topic in self.leaves:
            if topic["subject"] == self.subject.currentData():
                item = QListWidgetItem(topic["title"])
                item.setData(Qt.ItemDataRole.UserRole, topic["id"])
                item.setCheckState(Qt.CheckState.Checked if topic["id"] in self.selected
                                   else Qt.CheckState.Unchecked)
                self.scope.addItem(item)

    def value(self):
        day = self.day.date().toString("yyyy-MM-dd")
        value = self.wall.time()
        wall = value.hour() * 60 + value.minute() if self.timed.isChecked() else None
        selected = [self.scope.item(i).data(Qt.ItemDataRole.UserRole)
                    for i in range(self.scope.count())
                    if self.scope.item(i).checkState() == Qt.CheckState.Checked]
        return (self.key, self.subject.currentData(), self.title.text(), day, wall,
                None if self.whole.isChecked() else selected)


class AvailabilityDialog(QDialog):
    def __init__(self, semester, row, parent):
        super().__init__(parent)
        self.setWindowTitle("Study hours")
        self.semester = semester
        self.row = row or {}
        form = QFormLayout(self)
        self.kind = QComboBox()
        for title, value in (("Weekly hours", "weekly"), ("Extra study hours", "add_free"),
                             ("Busy commitment", "busy")):
            self.kind.addItem(title, value)
        self.kind.setCurrentIndex(self.kind.findData(self.row.get("kind", "weekly")))
        self.kind.setEnabled(row is None)
        self.weekday = QComboBox()
        for i, day in enumerate(("Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
                                 "Saturday", "Sunday"), 1):
            self.weekday.addItem(day, i)
        self.weekday.setCurrentIndex(self.weekday.findData(self.row.get("weekday", 1)))
        self.day = QDateEdit(QDate.fromString(self.row["local_date"], "yyyy-MM-dd")
                             if "local_date" in self.row else QDate.currentDate())
        self.day.setCalendarPopup(True)
        self.start = QTimeEdit(QTime(*divmod(self.row.get("start_min", 1080), 60)))
        self.end = QTimeEdit(QTime(*divmod(self.row.get("end_min", 1140) % 1440, 60)))
        self.kind.currentIndexChanged.connect(self.update_kind)
        for label, widget in (("Rule", self.kind), ("Weekday", self.weekday), ("Date", self.day),
                              ("Start", self.start), ("End (00:00 for midnight)", self.end)):
            form.addRow(label, widget)
        self.update_kind()
        self.error = QLabel()
        form.addRow(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def update_kind(self):
        weekly = self.kind.currentData() == "weekly"
        self.weekday.setEnabled(weekly)
        self.day.setEnabled(not weekly)

    def value(self):
        a, b = self.start.time(), self.end.time()
        return (self.semester, self.row.get("id"), self.weekday.currentData(),
                self.day.date().toString("yyyy-MM-dd"), a.hour() * 60 + a.minute(),
                b.hour() * 60 + b.minute() or 1440, self.kind.currentData())


class PlanPage(QWidget):
    write_requested = Signal(object, object, object)
    preview_requested = Signal(int, int)
    start_requested = Signal(object)
    workspace_requested = Signal()
    subject_requested = Signal()
    syllabus_requested = Signal()

    def __init__(self):
        super().__init__()
        self.semester = None
        self.subjects = self.leaves = self.blocks = ()
        self.has_hours = False
        self.preview = self.key = None
        layout = QVBoxLayout(self)
        intro, intro_layout = panel()
        intro.setObjectName("StudyHero")
        intro_layout.addWidget(label("Your next 14 days", "HeroTitle"))
        self.message = label()
        intro_layout.addWidget(self.message)
        self.setup_button = button("", self.continue_setup, primary=True)
        self.quick_hours = button("Set study hours", self.open_study_window, primary=True)
        self.preview_button = button("Preview plan", self.generate, primary=True)
        self.save_button = button("Save plan", self.apply, primary=True)
        self.cancel_button = button("Discard preview", self.cancel_preview)
        self.add_toolbar(intro_layout, self.setup_button, self.quick_hours,
                         self.preview_button, self.save_button, self.cancel_button)
        layout.addWidget(intro)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.setup_space = QWidget()
        layout.addWidget(self.setup_space, 1)
        agenda_page, self.agenda = self.make_tab("Agenda",
                                                ("Topic", "Subject", "Starts", "Minutes", "Status"),
                                                [140, 82, 68, 110], hierarchy=True)
        self.agenda_empty = label("No study blocks scheduled yet.")
        agenda_page.insertWidget(0, self.agenda_empty)
        self.agenda_empty.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.start_button = button("Start in FocusForge", self.start_block)
        self.block_menu, _ = actions_menu(self, (
            ("Pin / unpin", lambda: self.change_block("pin")),
            ("Move", lambda: self.change_block("move")),
            ("Skip", lambda: self.change_block("skip")),
        ), "Block actions")
        self.history_button = button("Load earlier blocks", self.more_history)
        self.add_toolbar(agenda_page, self.start_button, self.block_menu, self.history_button, above=True)
        self.block_detail = label()
        agenda_page.addWidget(self.block_detail)
        self.agenda.currentItemChanged.connect(self.update_agenda_actions)
        self.agenda.itemActivated.connect(lambda *_: self.start_block())

        exam_page, self.exams = self.make_tab("Exams", ("Exam", "Subject", "Date", "Scope"), [140, 125, 125])
        self.exam_buttons = [
            button("Add exam", lambda: self.exam_editor(None), primary=True),
            button("Edit exam", lambda: self.edit_selected(self.exams, self.exam_editor)),
            button("Archive exam", self.delete_exam),
        ]
        self.add_toolbar(exam_page, *self.exam_buttons, above=True)
        self.no_exams = label("Add an exam date to prioritize its topics in your plan.")
        exam_page.insertWidget(1, self.no_exams, 0, Qt.AlignmentFlag.AlignTop)
        exam_page.addStretch()
        self.exams.currentItemChanged.connect(self.update_edit_actions)

        hour_page, self.hours = self.make_tab("Study hours", ("Rule", "When", "Start", "End"), [140, 95, 95])
        self.hour_buttons = [
            button("Add hours", lambda: self.hours_editor(None), primary=True),
            button("Edit hours", lambda: self.edit_selected(self.hours, self.hours_editor)),
            button("Remove hours", self.delete_hours),
        ]
        self.add_toolbar(hour_page, *self.hour_buttons, above=True)
        self.no_hours = label("Add a study window to make time available for your plan.")
        hour_page.insertWidget(1, self.no_hours, 0, Qt.AlignmentFlag.AlignTop)
        hour_page.addStretch()
        self.hours.currentItemChanged.connect(self.update_edit_actions)
        self.refresh((None, (), (), (), (), ()))

    def make_tab(self, title, columns, widths, *, hierarchy=False):
        page = QWidget()
        layout = QVBoxLayout(page)
        tree = prepare_table(QTreeWidget(), columns, widths, hierarchy=hierarchy)
        tree.setAccessibleName(title)
        layout.addWidget(tree, 1)
        self.tabs.addTab(page, title)
        return layout, tree

    @staticmethod
    def add_toolbar(layout, *controls, above=False):
        row = QHBoxLayout()
        for control in controls:
            row.addWidget(control)
        row.addStretch()
        layout.insertLayout(0 if above else layout.count(), row)

    @staticmethod
    def make_item(texts, row=None):
        item = QTreeWidgetItem(list(texts))
        item.setData(0, Qt.ItemDataRole.UserRole, row)
        for column, text in enumerate(texts):
            item.setToolTip(column, text)
        return item

    @classmethod
    def item(cls,tree,texts,row=None):
        tree.addTopLevelItem(cls.make_item(texts,row))

    @staticmethod
    def selected(tree):
        item = tree.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else None

    def edit_selected(self, tree, action):
        row = self.selected(tree)
        if row:
            action(row)

    def refresh(self, data):
        preview = self.preview if self.semester == data[0] else None
        self.semester, self.subjects, self.leaves, exams, rules, self.blocks = data
        self.preview = preview
        for widget in (self.agenda, self.exams, self.hours):
            widget.clear()
        show_tabs = self.semester is not None and bool(self.subjects)
        self.tabs.setVisible(show_tabs)
        self.setup_space.setVisible(not show_tabs)
        self.has_hours = any(row["kind"] in ("weekly", "add_free") for row in rules)
        self.show_hint()
        self.exam_buttons[0].setEnabled(bool(self.subjects))
        for row in exams:
            day = row["exam_date"]
            if row["wall_min"] is not None:
                day += " {:02d}:{:02d}".format(*divmod(row["wall_min"], 60))
            subject_leaves = [topic for topic in self.leaves if topic["subject"] == row["subject"]
                              and (row["scope_mode"] == "whole" or topic["id"] in row["topics"])]
            covered = sum(t["coverage"] == "covered" for t in subject_leaves)
            self.item(self.exams, (row["title"], row["subject_name"], day,
                                  f"{covered} / {len(subject_leaves)} covered"), row)
        for row in rules:
            kind = row["kind"]
            labels = {"weekly": "Weekly", "add_free": "Extra free", "busy": "Busy"}
            day = (("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")[
                row["weekday"] - 1] if kind == "weekly" else row["local_date"])
            self.item(self.hours, (labels[kind], day, "{:02d}:{:02d}".format(*divmod(row["start_min"], 60)),
                                  "{:02d}:{:02d}".format(*divmod(row["end_min"], 60))), row)
        for tree, empty, buttons in ((self.exams, self.no_exams, self.exam_buttons),
                                     (self.hours, self.no_hours, self.hour_buttons)):
            populated = tree.topLevelItemCount() > 0
            tree.setVisible(populated)
            empty.setVisible(not populated)
            for control in buttons[1:]:
                control.setVisible(populated)
        self.history_limit = 25
        self.show_preview(preview) if preview else self.render_agenda()
        self.update_edit_actions()

    def render_agenda(self, *, expand_history=False):
        upcoming = [row for row in self.blocks if row["status"] in ("scheduled", "started")]
        historical = [row for row in self.blocks if row["status"] not in ("scheduled", "started")]
        zone = calendar_zone()
        self.agenda.clear()

        groups = {}
        for row in upcoming:
            start = datetime.fromtimestamp(row["start_utc"], zone)
            self.add_day_item(groups, start.strftime("%A %d %B"), self.saved_item(row, zone))
        if historical:
            history = QTreeWidgetItem([f"Past blocks ({len(historical)})"])
            self.agenda.addTopLevelItem(history)
            history.addChildren([self.saved_item(row, zone, history=True) for row in reversed(historical[-self.history_limit:])])
            history.setExpanded(expand_history)
        if upcoming:
            self.agenda.setCurrentItem(self.agenda.topLevelItem(0).child(0))
        self.preview_button.setVisible(bool(self.leaves) and self.has_hours)
        self.save_button.hide()
        self.cancel_button.hide()
        self.history_button.setVisible(len(historical) > self.history_limit)
        self.agenda.setVisible(bool(self.blocks))
        self.agenda_empty.setVisible(not self.blocks)
        self.update_agenda_actions()

    def add_day_item(self, groups, day, item):
        if day not in groups:
            group = QTreeWidgetItem([day])
            self.agenda.addTopLevelItem(group)
            groups[day] = group
        groups[day].addChild(item)
        groups[day].setExpanded(True)

    def saved_item(self, row, zone, *, history=False):
        time = stamp(row["start_utc"], zone) if history else datetime.fromtimestamp(
            row["start_utc"], zone).strftime("%H:%M")
        status = row["status"].capitalize() + (" · Pinned" if row["pinned"] else "")
        item = self.make_item((row["title"] or "Subject study", row["subject_name"], time,
                               str((row["end_utc"] - row["start_utc"]) // 60), status), row)
        item.setData(0, Qt.ItemDataRole.UserRole + 1, json.loads(row["reason_json"]))
        return item

    def update_agenda_actions(self, *_):
        item = self.agenda.currentItem()
        reason = item.data(0, Qt.ItemDataRole.UserRole + 1) if item else None
        self.block_detail.setText(reason or "")
        self.block_detail.setVisible(bool(reason))
        row = self.selected(self.agenda)
        scheduled = bool(row and row["status"] == "scheduled" and self.preview is None)
        started = bool(row and row["status"] == "started" and self.preview is None)
        self.start_button.setVisible(scheduled or started)
        self.start_button.setText("Open focus session" if started else "Start in FocusForge")
        self.block_menu.setVisible(scheduled)

    def update_edit_actions(self, *_):
        for tree, buttons in ((self.exams, self.exam_buttons), (self.hours, self.hour_buttons)):
            for control in buttons[1:]:
                control.setEnabled(tree.currentItem() is not None)

    def more_history(self):
        self.history_limit += 25
        self.render_agenda(expand_history=True)

    def cancel_preview(self):
        self.preview = None
        self.show_hint()
        self.render_agenda()

    def dialog(self, dialog, command):
        def accepted():
            def saved(_, error):
                if error:
                    dialog.error.setText(error)
                    dialog.open()
                else:
                    dialog.deleteLater()
            self.write_requested.emit(command, dialog.value(), saved)
        dialog.accepted.connect(accepted)
        dialog.rejected.connect(dialog.deleteLater)
        dialog.open()

    def exam_editor(self, row, *, subject=None):
        form = ExamDialog(self.subjects, self.leaves, row, self)
        if subject is not None:
            form.subject.setCurrentIndex(form.subject.findData(subject))
        self.dialog(form, save_exam)

    def hours_editor(self, row):
        self.dialog(AvailabilityDialog(self.semester, row, self), save_availability)

    def delete_exam(self):
        row = self.selected(self.exams)
        if row:
            self.write_requested.emit(archive_exam, (row["id"],), None)

    def delete_hours(self):
        row = self.selected(self.hours)
        if row:
            self.write_requested.emit(remove_availability, (row["id"], row["kind"]), None)

    def show_hint(self):
        if self.semester is None:
            caption = "Create or choose a workspace to start planning."
            action = ("Create workspace", self.workspace_requested)
        elif not self.subjects:
            caption = "Add a subject to start building your plan."
            action = ("Add first subject", self.subject_requested)
        elif not self.leaves:
            caption = "Paste a syllabus so Study Plan has topics to schedule."
            action = ("Add syllabus", self.syllabus_requested)
        elif not self.has_hours:
            caption = "Set the times you can study. The plan will fit syllabus topics into those hours."
            action = None
        elif any(row["status"] in ("scheduled", "started") for row in self.blocks):
            caption = "Select a block to start studying, or preview a revised schedule."
            action = None
        else:
            caption = "Preview a schedule from your syllabus. Add exam dates to prioritize nearby deadlines."
            action = None
        self.message.setText(caption)
        self.setup_action = action[1] if action else None
        self.setup_button.setText(action[0] if action else "")
        self.setup_button.setVisible(action is not None)
        self.quick_hours.setVisible(bool(self.leaves) and not self.has_hours)

    def continue_setup(self):
        if self.setup_action is not None:
            self.setup_action.emit()

    def open_study_window(self):
        dialog=QDialog(self)
        dialog.setWindowTitle("Set study hours")
        form=QFormLayout(dialog)
        start=QTimeEdit(QTime(17,0))
        end=QTimeEdit(QTime(19,0))
        daily=QCheckBox("Include weekends")
        form.addRow("From",start)
        form.addRow("Through",end)
        form.addRow(daily)
        help_text=label("This time repeats Monday to Friday. You can change individual days in Study hours.")
        daily.toggled.connect(lambda enabled:help_text.setText(
            "This time repeats every day. You can change individual days in Study hours." if enabled else
            "This time repeats Monday to Friday. You can change individual days in Study hours."
        ))
        form.addRow(help_text)
        error=label()
        form.addRow(error)
        controls=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        form.addRow(controls)
        controls.accepted.connect(dialog.accept)
        controls.rejected.connect(dialog.reject)
        def accepted():
            a,b=start.time(),end.time()
            def saved(_,problem):
                if problem:
                    error.setText(problem)
                    dialog.open()
                else:
                    dialog.deleteLater()
            self.write_requested.emit(save_study_window,(
                self.semester,a.hour()*60+a.minute(),b.hour()*60+b.minute(),daily.isChecked()
            ),saved)
        dialog.accepted.connect(accepted)
        dialog.rejected.connect(dialog.deleteLater)
        dialog.open()

    def generate(self):
        if self.semester is not None and self.leaves and self.has_hours:
            self.preview_requested.emit(self.semester, 25)

    def show_preview(self, result):
        self.preview = result
        self.key = uuid4().hex
        self.agenda.clear()
        zone = calendar_zone()
        groups = {}
        names = {row["id"]: row["name"] for row in self.subjects}
        retained = [row for row in self.blocks
                    if row["status"] == "started" or (row["pinned"] and row["status"] == "scheduled")]
        entries = [(row["start_utc"], self.saved_item(row, zone)) for row in retained]
        for block in result.allocations:
            start = datetime.fromtimestamp(block.start * 60, zone)
            item = self.make_item((block.work.title, names.get(block.work.subject, ""), start.strftime("%H:%M"),
                                   str(block.end - block.start), "Proposed"))
            item.setData(0, Qt.ItemDataRole.UserRole + 1, block.reason)
            entries.append((block.start * 60, item))
        for start, item in sorted(entries, key=lambda entry: entry[0]):
            self.add_day_item(groups, datetime.fromtimestamp(start, zone).strftime("%A %d %B"), item)
        for work in result.remaining:
            item = self.make_item((work.title, names.get(work.subject, ""), "", str(work.demand), "Unscheduled"))
            item.setData(0, Qt.ItemDataRole.UserRole + 1,
                         f"Exam · {stamp(work.cutoff * 60, zone)}" if work.cutoff else "Remaining work")
            self.add_day_item(groups, "Unscheduled", item)
        self.message.setText("Unsaved preview · " + (" · ".join(result.conflicts) if result.conflicts else
            f"{len(result.allocations)} proposed blocks. "
            f"{sum(work.demand for work in result.remaining)} minutes unscheduled."))
        has_entries = self.agenda.topLevelItemCount() > 0
        self.agenda_empty.setVisible(not has_entries)
        self.agenda.setVisible(has_entries)
        self.tabs.setCurrentIndex(0)
        self.preview_button.hide()
        self.save_button.show()
        self.save_button.setEnabled(not result.conflicts)
        self.history_button.hide()
        self.cancel_button.show()
        self.update_agenda_actions()

    def apply(self):
        if self.preview is None:
            return
        if QMessageBox.question(self, "Apply this study plan?",
                                "Replace future unpinned suggestions with this preview?"
                                ) == QMessageBox.StandardButton.Yes:
            def saved(_, error):
                if not error:
                    self.preview = None
            self.write_requested.emit(apply_preview, (self.preview, self.key), saved)

    def change_block(self, action):
        row = self.selected(self.agenda)
        if row is None:
            return
        start = None
        if action == "move":
            dialog = QDialog(self)
            form = QFormLayout(dialog)
            field = QDateTimeEdit(QDateTime.fromSecsSinceEpoch(row["start_utc"]))
            field.setCalendarPopup(True)
            form.addRow("New start", field)
            buttons = QDialogButtonBox(
                QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
            )
            form.addRow(buttons)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            start = field.dateTime().toSecsSinceEpoch()
        self.write_requested.emit(edit_block, (row["id"], action, int(time()), start), None)

    def start_block(self):
        row = self.selected(self.agenda)
        if row and row["status"] in ("scheduled", "started") and self.preview is None:
            self.start_requested.emit(row)
