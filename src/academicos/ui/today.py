"""The selected workspace's daily checklist."""

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QLineEdit, QMessageBox, QProgressBar, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.tasks import local_day
from .panels import actions_menu, button, label, panel, prepare_table


class TaskDialog(QDialog):
    def __init__(self, parent, choices, row=None, *, subject=None, topic=None):
        super().__init__(parent)
        self.setWindowTitle("Edit task" if row else "New task")
        self.resize(450, 230)
        self.row = row or {}
        subjects, self.topics = choices
        form = QFormLayout(self)
        self.title = QLineEdit(self.row.get("title", ""))
        self.day = QDateEdit(QDate.fromString(self.row.get("due_date", local_day().isoformat()), Qt.DateFormat.ISODate))
        self.day.setDisplayFormat("ddd, dd MMM yyyy")
        self.day.setCalendarPopup(True)
        self.subject = QComboBox()
        self.subject.addItem("No subject", None)
        for key, name in subjects:
            self.subject.addItem(name, key)
        self.topic = QComboBox()
        self.error = label()
        form.addRow("&Title", self.title)
        form.addRow("&Date", self.day)
        form.addRow("&Subject (optional)", self.subject)
        form.addRow("T&opic (optional)", self.topic)
        form.addRow(self.error)
        controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        controls.accepted.connect(self.save)
        controls.rejected.connect(self.reject)
        form.addRow(controls)
        self.subject.setCurrentIndex(max(0, self.subject.findData(self.row.get("subject", subject))))
        self.load_topics()
        self.topic.setCurrentIndex(max(0, self.topic.findData(self.row.get("topic", topic))))
        self.subject.currentIndexChanged.connect(self.load_topics)
        self.topic.currentIndexChanged.connect(self.fill_title)
        self.fill_title()

    def load_topics(self):
        self.topic.clear()
        self.topic.addItem("No syllabus topic", None)
        for key, subject, title, unit in self.topics:
            if subject == self.subject.currentData():
                self.topic.addItem(f"{title} · {unit}", key)
        self.topic.setEnabled(self.topic.count() > 1)

    def fill_title(self):
        key = self.topic.currentData()
        if key is not None and not self.title.text().strip():
            self.title.setText(next(title for topic, _, title, _ in self.topics if topic == key))

    def save(self):
        if not self.title.text().strip():
            self.error.setText("Enter a task title.")
            self.title.setFocus()
            return
        self.accept()

    def values(self):
        return (self.row.get("id"), self.title.text(), self.day.date().toString(Qt.DateFormat.ISODate),
                self.subject.currentData(), self.topic.currentData())


class TodayPage(QWidget):
    open_workspace = Signal()
    add_subject = Signal()
    paste_syllabus = Signal()
    add_task = Signal()
    edit_task = Signal(object)
    delete_task = Signal(int)
    task_state = Signal(int, bool, bool)
    add_suggestion = Signal(int)
    rename_workspace = Signal()
    backup_requested = Signal()

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        top, overview = panel()
        top.setObjectName("StudyHero")
        self.summary = label("", "HeroTitle")
        self.coverage = label()
        self.meter = QProgressBar()
        self.meter.setAccessibleName("Workspace syllabus coverage")
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(6)
        overview.addWidget(self.summary)
        overview.addWidget(self.coverage)
        overview.addWidget(self.meter)
        toolbar = QHBoxLayout()
        self.primary = button("Create workspace", self.primary_action, primary=True)
        self.options, self.workspace_actions = actions_menu(self, (
            ("Rename workspace", self.rename_workspace.emit),
            ("Backup & data", self.backup_requested.emit),
        ), "Workspace options")
        toolbar.addWidget(self.primary)
        toolbar.addStretch()
        toolbar.addWidget(self.options)
        overview.addLayout(toolbar)
        layout.addWidget(top)

        self.checklist, tasks = panel("Study checklist")
        self.task_hint = label()
        tasks.addWidget(self.task_hint)
        self.tasks = prepare_table(QTreeWidget(), ["Task", "Due", "Subject"], [105, 130],
                                   hierarchy=True, minimum=130)
        self.tasks.setAccessibleName("Today and overdue tasks")
        self.tasks.itemChanged.connect(self.mark_task)
        self.tasks.currentItemChanged.connect(self.update_actions)
        self.tasks.itemActivated.connect(lambda *_: self.open_selected())
        tasks.addWidget(self.tasks)
        self.task_actions, actions = actions_menu(self, (
            ("Edit task", self.open_selected),
            ("Delete task", self.remove_selected),
        ), "Task actions")
        self.cover_button = button("Complete & mark topic covered", self.complete_and_cover)
        task_controls = QHBoxLayout()
        task_controls.addWidget(self.task_actions)
        task_controls.addWidget(self.cover_button)
        task_controls.addStretch()
        tasks.addLayout(task_controls)
        layout.addWidget(self.checklist, 2)

        self.suggestion_panel, suggestions = panel()
        suggestion_header = QHBoxLayout()
        suggestion_header.addWidget(label("Suggested from your syllabus", "SectionTitle"), 1)
        self.suggest_button = button("Add to Today", self.add_selected)
        suggestion_header.addWidget(self.suggest_button)
        suggestions.addLayout(suggestion_header)
        self.suggestions = prepare_table(QTreeWidget(), ["Topic", "Subject and unit"], [250], minimum=92)
        self.suggestions.setMaximumHeight(120)
        self.suggestions.setAccessibleName("Suggested unfinished topics")
        self.suggestions.itemActivated.connect(lambda *_: self.add_selected())
        suggestions.addWidget(self.suggestions)
        self.suggestions.currentItemChanged.connect(
            lambda item, _: self.suggest_button.setEnabled(item is not None))
        self.suggest_button.setEnabled(False)
        layout.addWidget(self.suggestion_panel)
        self.primary_signal = self.open_workspace
        self.checklist.hide()
        self.suggestion_panel.hide()
        self.update_actions()

    def primary_action(self):
        self.primary_signal.emit()

    def selected(self):
        item = self.tasks.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else None

    def update_actions(self, *_):
        row = self.selected()
        self.task_actions.setEnabled(bool(row))
        self.cover_button.setVisible(bool(row and row["can_cover"]))
        if row and row["can_cover"]:
            self.cover_button.setText("Mark topic covered" if row["done"] else "Complete & mark topic covered")

    def open_selected(self):
        if row := self.selected():
            self.edit_task.emit(row)

    def remove_selected(self):
        row = self.selected()
        if row and QMessageBox.question(self, "Delete task?",
                f"Remove “{row['title']}” from the checklist? Syllabus coverage is kept.") == QMessageBox.StandardButton.Yes:
            self.delete_task.emit(row["id"])

    def complete_and_cover(self):
        if row := self.selected():
            self.task_state.emit(row["id"], True, True)

    def mark_task(self, item, column):
        row = item.data(0, Qt.ItemDataRole.UserRole)
        if row and column == 0:
            self.task_state.emit(row["id"], item.checkState(0) == Qt.CheckState.Checked, False)

    def add_selected(self):
        if item := self.suggestions.currentItem():
            self.add_suggestion.emit(item.data(0, Qt.ItemDataRole.UserRole))

    def refresh(self, workspace, daily, coverage):
        records, active = workspace
        rows, suggestions = daily
        subjects = [subject for subject in records["subject"] if subject.parent == active and not subject.archived]
        name = next((record.name for record in records["semester"] if record.id == active), "")
        count, total = coverage
        self.summary.setText(name or "Start with an academic year")
        self.coverage.setText(
            f"{count} of {total} topics covered · {round(count * 100 / total)}%" if total else
            "Add a syllabus to track coverage." if subjects else
            "Create a workspace for your subjects, tasks, and PDFs." if active is None else
            "Add your first subject to get started."
        )
        self.meter.setVisible(bool(total))
        self.meter.setRange(0, max(1, total))
        self.meter.setValue(count)
        self.workspace_actions[0].setEnabled(active is not None)
        options = (("Create workspace", self.open_workspace) if active is None else
                   ("Add your first subject", self.add_subject) if not subjects else
                   ("Add syllabus", self.paste_syllabus) if not total else ("New task", self.add_task))
        self.primary.setText(options[0])
        self.primary_signal = options[1]
        self.checklist.setVisible(active is not None)
        self.suggestion_panel.setVisible(bool(suggestions))
        selected = self.selected()
        self.tasks.blockSignals(True)
        expanded = {name: item.isExpanded() for name, item in getattr(self, "groups", {}).items()}
        self.tasks.clear()
        self.groups = {}
        today = local_day().isoformat()
        done = sum(row["done"] for row in rows)
        upcoming = sum(not row["done"] and row["due_date"] > today for row in rows)
        self.task_hint.setText("Today and unfinished overdue tasks" if len(rows) > done + upcoming
                               else "No open tasks for today.")
        groups = {"Upcoming": upcoming, "Completed": done}
        for row in rows:
            group = "Completed" if row["done"] else "Upcoming" if row["due_date"] > today else None
            if group and group not in self.groups:
                section = QTreeWidgetItem([f"{group} ({groups[group]})"])
                self.tasks.addTopLevelItem(section)
                section.setExpanded(expanded.get(group, False))
                self.groups[group] = section
            due = "Today" if row["due_date"] == today else row["due_date"]
            item = QTreeWidgetItem([row["title"], due, row["subject_name"] or ""])
            item.setData(0, Qt.ItemDataRole.UserRole, row)
            item.setCheckState(0, Qt.CheckState.Checked if row["done"] else Qt.CheckState.Unchecked)
            if row["topic_name"]:
                item.setToolTip(0, f"Syllabus topic: {row['topic_name']}")
            if group:
                self.groups[group].addChild(item)
            else:
                self.tasks.addTopLevelItem(item)
            if selected and row["id"] == selected["id"]:
                if group:
                    self.groups[group].setExpanded(True)
                self.tasks.setCurrentItem(item)
        self.tasks.blockSignals(False)
        self.update_actions()
        self.suggestions.clear()
        for row in suggestions:
            item = QTreeWidgetItem([row["title"], f"{row['subject_name']} · {row['unit_title']}"])
            item.setData(0, Qt.ItemDataRole.UserRole, row["id"])
            self.suggestions.addTopLevelItem(item)
        if suggestions:
            self.suggestions.setCurrentItem(self.suggestions.topLevelItem(0))
