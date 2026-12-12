"""Exam, availability and plan controls."""

from datetime import datetime
import json
from time import time
from uuid import uuid4

from PySide6.QtCore import QDate, QDateTime, Qt, QTime, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QDateTimeEdit, QDialog, QDialogButtonBox,
    QFormLayout, QGridLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QTabWidget, QTimeEdit, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.plans import (
    apply_preview, archive_exam, edit_block, remove_availability, save_availability, save_exam, save_study_window,
)
from ..application.revisions import calendar_zone
from .panels import button, label, panel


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

    def __init__(self):
        super().__init__()
        self.semester = None
        self.preview = self.key = None
        layout = QVBoxLayout(self)
        intro,intro_layout=panel()
        self.message=label("Set study hours to build your first plan.","SectionTitle")
        intro_layout.addWidget(self.message)
        self.quick_hours=button("Set study hours",self.open_study_window,primary=True)
        intro_layout.addWidget(self.quick_hours,0,Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(intro)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.agenda, self.agenda_buttons = self.make_tab("Agenda",
            ("Study block", "Start", "Minutes", "Status and reason"), (
                ("Build &plan", self.generate), ("&Save plan", self.apply),
                ("&Start block", self.start_block), ("Pin / unpin", lambda: self.change_block("pin")),
                ("Move", lambda: self.change_block("move")), ("Skip", lambda: self.change_block("skip")),
                ("Earlier blocks", self.more_history), ("Cancel preview", self.cancel_preview),
            ))
        self.exams, self.exam_buttons = self.make_tab("Exams", ("Exam", "Subject", "Date", "Scope"), (
            ("Add exam", lambda: self.exam_editor(None)),
            ("Edit exam", lambda: self.edit_selected(self.exams, self.exam_editor)),
            ("Archive exam", self.delete_exam),
        ))
        self.agenda.setRootIsDecorated(False)
        self.agenda.setColumnWidth(1,155)
        self.agenda.setColumnWidth(2,76)
        self.agenda.currentItemChanged.connect(self.update_agenda_actions)
        self.agenda.itemActivated.connect(lambda *_:self.start_block())
        self.agenda_buttons[0].setObjectName("Primary")
        self.agenda_buttons[1].setObjectName("Primary")
        self.hours, self.hour_buttons = self.make_tab("Study hours", ("Rule", "When", "Start", "End"), (
            ("Add hours", lambda: self.hours_editor(None)),
            ("Edit hours", lambda: self.edit_selected(self.hours, self.hours_editor)),
            ("Remove hours", self.delete_hours),
        ))

    def make_tab(self, title, columns, actions):
        page = QWidget()
        layout = QVBoxLayout(page)
        tree = QTreeWidget()
        tree.setAccessibleName(title)
        tree.setUniformRowHeights(True)
        tree.setHeaderLabels(columns)
        tree.setColumnWidth(0, 220)
        layout.addWidget(tree)
        controls = QGridLayout()
        buttons = []
        for index, (title_text, callback) in enumerate(actions):
            button = QPushButton(title_text)
            button.clicked.connect(callback)
            buttons.append(button)
            controls.addWidget(button, index // 3, index % 3)
        layout.addLayout(controls)
        self.tabs.addTab(page, title)
        return tree, buttons

    @staticmethod
    def make_item(texts, row=None):
        item = QTreeWidgetItem(list(texts))
        item.setData(0, Qt.ItemDataRole.UserRole, row)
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
        self.semester, self.subjects, self.leaves, exams, rules, self.blocks = data
        self.preview = None
        for widget in (self.agenda, self.exams, self.hours):
            widget.clear()
        self.tabs.setEnabled(self.semester is not None)
        self.has_hours=any(row["kind"] in ("weekly","add_free") for row in rules)
        self.quick_hours.setVisible(self.semester is not None and not self.has_hours)
        self.show_hint()
        self.agenda_buttons[1].setEnabled(False)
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
        self.history_limit = 100
        self.render_agenda()

    def render_agenda(self):
        upcoming = [row for row in self.blocks if row["status"] in ("scheduled","started")]
        historical = [row for row in self.blocks if row["status"] not in ("scheduled","started")]
        visible = historical[-self.history_limit:] + upcoming
        zone = calendar_zone()
        self.agenda.clear()
        self.agenda.addTopLevelItems([
            self.make_item((row["title"] or row["subject_name"],stamp(row["start_utc"],zone),
                str((row["end_utc"]-row["start_utc"])//60),
                f"{row['status'].capitalize()} {'· Pinned ' if row['pinned'] else ''}"
                f"· {json.loads(row['reason_json'])}"),row)
            for row in visible
        ])
        self.agenda_buttons[0].show()
        self.agenda_buttons[1].hide()
        self.agenda_buttons[6].setVisible(len(historical)>self.history_limit)
        self.agenda_buttons[6].setEnabled(len(historical)>self.history_limit)
        self.agenda_buttons[7].hide()
        self.update_agenda_actions()

    def update_agenda_actions(self,*_):
        row=self.selected(self.agenda)
        editable=bool(row and row["status"]=="scheduled" and self.preview is None)
        for button in self.agenda_buttons[2:6]:
            button.setEnabled(editable)

    def more_history(self):
        self.history_limit += 100
        self.render_agenda()

    def cancel_preview(self):
        self.preview = None
        self.agenda_buttons[1].setEnabled(False)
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

    def exam_editor(self, row):
        self.dialog(ExamDialog(self.subjects, self.leaves, row, self), save_exam)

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
        self.message.setText(
            "Create or choose a workspace to start planning." if self.semester is None else
            "Set study hours to build your first plan." if not self.has_hours else
            "Build a plan from your syllabus. Add exam dates to prioritize nearby deadlines."
        )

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
        if not self.has_hours:
            self.open_study_window()
        else:
            self.preview_requested.emit(self.semester,25)

    def show_preview(self, result):
        self.preview = result
        self.key = uuid4().hex
        self.agenda.clear()
        zone = calendar_zone()
        items = [
            self.make_item((row["title"] or row["subject_name"],stamp(row["start_utc"],zone),
                str((row["end_utc"]-row["start_utc"])//60),"Retained · "+row["status"]),row)
            for row in self.blocks if row["status"]=="started" or (row["pinned"] and row["status"]=="scheduled")
        ]
        items.extend(self.make_item((block.work.title,stamp(block.start*60,zone),
                     str(block.end-block.start),block.reason)) for block in result.allocations)
        items.extend(self.make_item((work.title,"Unscheduled",str(work.demand),
                     f"Exam · {stamp(work.cutoff*60,zone)}" if work.cutoff else "Remaining work"))
                     for work in result.remaining)
        self.agenda.addTopLevelItems(items)
        self.message.setText(" · ".join(result.conflicts) if result.conflicts else
            f"{len(result.allocations)} proposed blocks. "
            f"{sum(work.demand for work in result.remaining)} minutes unscheduled.")
        self.agenda_buttons[0].hide()
        self.agenda_buttons[1].show()
        self.agenda_buttons[1].setEnabled(not result.conflicts)
        self.agenda_buttons[6].hide()
        self.agenda_buttons[7].show()
        self.agenda_buttons[7].setEnabled(True)
        self.update_agenda_actions()

    def apply(self):
        if self.preview is None:
            return
        if QMessageBox.question(self, "Apply this study plan?",
                                "Replace future unpinned suggestions with this preview?"
                                ) == QMessageBox.StandardButton.Yes:
            self.write_requested.emit(apply_preview, (self.preview, self.key), None)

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
        if row is not None and row["status"]=="scheduled" and self.preview is None:
            self.start_requested.emit(row)
