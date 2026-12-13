"""Workspace statistics and daily study tasks."""

from PySide6.QtCore import QDate, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QLineEdit, QMessageBox, QProgressBar, QSizePolicy, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.tasks import local_day
from .panels import actions_menu, button, install_row_actions, label, panel, prepare_table
from .plans import stamp


class TaskDialog(QDialog):
    def __init__(self, parent, choices, row=None, *, subject=None, topic=None):
        super().__init__(parent)
        self.setWindowTitle("Edit task" if row else "New task")
        self.resize(450, 230)
        self.row = row or {}
        subjects, topics = choices
        subjects = list(subjects)
        linked_subject = self.row.get("subject")
        if linked_subject is not None and all(key != linked_subject for key, _ in subjects):
            subjects.append((linked_subject, f"{self.row['subject_name']} (archived)"))
        self.topics = list(topics)
        linked_topic = self.row.get("topic")
        if linked_topic is not None and all(topic[0] != linked_topic for topic in topics):
            unit = self.row.get("unit_title") or "Syllabus"
            self.topics.append((linked_topic, linked_subject, self.row["topic_name"], f"{unit} (previous link)"))
        form = QFormLayout(self)
        self.title = QLineEdit(self.row.get("title", ""))
        self.suggested_title = None
        self.title.textEdited.connect(self.keep_custom_title)
        self.day = QDateEdit(QDate.fromString(self.row.get("due_date", local_day().isoformat()), Qt.DateFormat.ISODate))
        self.day.setDisplayFormat("ddd, dd MMM yyyy")
        self.day.setCalendarPopup(True)
        self.subject = QComboBox()
        self.subject.addItem("No subject", None)
        for key, name in subjects:
            self.subject.addItem(name, key)
        self.topic = QComboBox()
        for chooser in (self.subject, self.topic):
            chooser.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            chooser.setMinimumContentsLength(14)
            chooser.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            chooser.currentTextChanged.connect(chooser.setToolTip)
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

    def keep_custom_title(self):
        self.suggested_title = None

    def fill_title(self):
        key = self.topic.currentData()
        if self.title.text().strip() and self.title.text() != self.suggested_title:
            return
        self.suggested_title = next((title for topic, _, title, _ in self.topics if topic == key), None)
        self.title.setText(self.suggested_title or "")
        self.title.setCursorPosition(0)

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
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        card, statistics = panel("Statistics")
        self.summary = label()
        statistics.addWidget(self.summary)
        self.values = {}
        for key, title in (("subjects", "Subjects"), ("coverage", "Topics covered"),
                           ("due", "Tasks due today"), ("overdue", "Overdue tasks")):
            row = QHBoxLayout()
            row.addWidget(label(title), 1)
            value = label("", "SectionTitle")
            value.setAccessibleName(title)
            self.values[key] = value
            row.addWidget(value)
            statistics.addLayout(row)
        layout.addWidget(card)
        layout.addStretch()

    def refresh(self, workspace, rows, coverage, day):
        records, active = workspace
        name = next((record.name for record in records["semester"] if record.id == active), "")
        self.summary.setText(name or "Create a workspace from the academic year menu to see statistics.")
        today = day.isoformat()
        due = [row for row in rows if row["due_date"] == today]
        covered, total = coverage
        values = {
            "subjects": str(sum(subject.parent == active and not subject.archived
                                for subject in records["subject"])),
            "coverage": f"{covered} of {total} · {round(100 * covered / total)}%" if total else "No syllabus",
            "due": f"{sum(row['done'] for row in due)} of {len(due)} complete" if due else "None",
            "overdue": str(sum(not row["done"] and row["due_date"] < today for row in rows)),
        }
        for key, value in values.items():
            self.values[key].setText(value if active is not None else "—")


class StudyTasksPage(QWidget):
    open_workspace = Signal()
    add_subject = Signal()
    paste_syllabus = Signal()
    add_task = Signal()
    edit_task = Signal(object)
    delete_task = Signal(int)
    task_state = Signal(int, bool, bool)
    add_suggestion = Signal(int)
    plan_requested = Signal()
    focus_requested = Signal(object, object)
    block_requested = Signal(object)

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
        toolbar.addWidget(self.primary)
        toolbar.addStretch()
        overview.addLayout(toolbar)
        self.study_tools = QWidget()
        row = QHBoxLayout(self.study_tools)
        row.setContentsMargins(0, 3, 0, 0)
        self.study_caption = label("", "SectionTitle")
        self.plan_button = button("Study Plan", self.plan_requested.emit)
        self.focus_button = button("FocusForge", self.open_focus_or_block)
        row.addWidget(self.study_caption, 1)
        row.addWidget(self.plan_button)
        row.addWidget(self.focus_button)
        overview.addWidget(self.study_tools)
        self.overview = top
        self.section_hidden = []
        self.show_study_tools = True
        self.has_suggestions = self.has_subjects = self.has_syllabus = False
        layout.addWidget(top)
        self.next_block = None
        self.study_tools.hide()

        self.checklist, tasks = panel()
        checklist_header = QHBoxLayout()
        checklist_header.addWidget(label("Study checklist", "SectionTitle"))
        self.new_task = button("Add task", self.add_task.emit, primary=True)
        checklist_header.addWidget(self.new_task)
        checklist_header.addStretch()
        tasks.addLayout(checklist_header)
        self.task_hint = label()
        tasks.addWidget(self.task_hint)
        self.tasks = prepare_table(QTreeWidget(), ["Task", "Due", "Subject", "Syllabus"], [135, 136, 120],
                                   hierarchy=True, minimum=72)
        self.tasks.setAccessibleName("Today and overdue tasks")
        self.tasks.itemChanged.connect(self.mark_task)
        self.tasks.itemExpanded.connect(lambda _: self.fit_checklist())
        self.tasks.itemCollapsed.connect(lambda _: self.fit_checklist())
        self.tasks.currentItemChanged.connect(self.update_actions)
        self.tasks.itemActivated.connect(lambda *_: self.open_selected())
        tasks.addWidget(self.tasks)
        self.task_actions, actions = actions_menu(self, (
            ("Open in FocusForge", self.focus_selected),
            ("Edit task…", self.open_selected),
            ("Complete", self.toggle_selected),
            ("Mark topic covered", self.complete_and_cover),
            ("Delete task…", self.remove_selected),
        ), "Task actions")
        self.focus_action, _, self.toggle_action, self.cover_action, _ = actions
        install_row_actions(self.tasks, self.task_actions.menu(),
                            lambda item: bool(item.data(0, Qt.ItemDataRole.UserRole)),
                            self.open_selected)
        self.covered_status = label("Syllabus topic covered")
        self.cover_button = button("Complete && mark topic covered", self.complete_and_cover)
        task_controls = QHBoxLayout()
        task_controls.addWidget(self.task_actions)
        task_controls.addWidget(self.cover_button)
        task_controls.addWidget(self.covered_status)
        task_controls.addStretch()
        tasks.addLayout(task_controls)
        layout.addWidget(self.checklist)

        self.suggestion_panel, suggestions = panel()
        suggestions.addWidget(label("Suggested from your syllabus", "SectionTitle"))
        self.suggestions = prepare_table(QTreeWidget(), ["Topic", "Subject and unit", ""], [230, 108], minimum=74)
        self.suggestions.setAccessibleName("Suggested unfinished topics")
        self.suggestions.itemActivated.connect(lambda item, _: self.add_suggested(item))
        suggestions.addWidget(self.suggestions)
        self.suggestion_feedback = label()
        self.suggestion_feedback.hide()
        suggestions.addWidget(self.suggestion_feedback)
        self.workspace = None
        self.pending_suggestion = None
        self.suggestion_focus_row = None
        layout.addWidget(self.suggestion_panel)
        layout.addStretch()
        self.primary_signal = self.open_workspace
        self.checklist.hide()
        self.suggestion_panel.hide()
        self.update_actions()

    def customize(self, prefs):
        sections = {"overview": self.overview, "suggestions": self.suggestion_panel, "checklist": self.checklist}
        for index, key in enumerate(prefs.dashboard):
            self.layout().insertWidget(index, sections[key])
        self.section_hidden = prefs.hidden
        self.show_study_tools = prefs.study_tools
        self.update_sections()

    def update_sections(self):
        self.overview.setVisible(not self.has_syllabus or "overview" not in self.section_hidden)
        self.suggestion_panel.setVisible("suggestions" not in self.section_hidden and
                                         (self.has_suggestions or not self.suggestion_feedback.isHidden()))
        self.study_tools.setVisible(self.show_study_tools and self.has_subjects)

    def primary_action(self):
        self.primary_signal.emit()

    def open_focus_or_block(self):
        if self.next_block:
            self.block_requested.emit(self.next_block)
        else:
            self.focus_requested.emit(None, None)

    def focus_selected(self):
        if row := self.selected():
            self.focus_requested.emit(row["subject"], row["topic"])

    def selected(self):
        item = self.tasks.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else None

    def update_actions(self, *_):
        row = self.selected()
        self.task_actions.setEnabled(bool(row))
        self.focus_action.setEnabled(bool(row and row["can_cover"]))
        covered = bool(row and row["can_cover"] and row["topic_coverage"] == "covered")
        can_mark = bool(row and row["can_cover"] and not covered)
        self.cover_button.setVisible(can_mark)
        self.cover_action.setVisible(can_mark)
        self.covered_status.setVisible(covered)
        self.toggle_action.setText("Reopen" if row and row["done"] else "Complete")
        if row and row["can_cover"]:
            text = "Mark topic covered" if row["done"] else "Complete && mark topic covered"
            self.cover_button.setText(text)
            self.cover_action.setText(text)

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

    def fit_checklist(self):
        groups = getattr(self, "groups", {}).values()
        count = self.tasks.topLevelItemCount() + sum(group.childCount() for group in groups if group.isExpanded())
        self.tasks.setFixedHeight(min(290, max(72, 38 + 25 * count)))

    def toggle_selected(self):
        if row := self.selected():
            self.task_state.emit(row["id"], not row["done"], False)

    def add_suggested(self, item):
        self.pending_suggestion = (item.data(0, Qt.ItemDataRole.UserRole), item.text(0))
        self.suggestion_focus_row = self.suggestions.indexOfTopLevelItem(item)
        self.add_suggestion.emit(self.pending_suggestion[0])

    def suggestion_added(self, topic, error):
        pending = self.pending_suggestion
        if pending and pending[0] == topic:
            self.pending_suggestion = None
            self.suggestion_feedback.setText(error or f"Added {pending[1]} to Today.")
            self.suggestion_feedback.show()

    def refresh(self, workspace, daily, coverage, block, focus, *, day=None):
        records, active = workspace
        if active != self.workspace:
            self.workspace = active
            self.pending_suggestion = None
            self.suggestion_focus_row = None
            self.suggestion_feedback.hide()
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
        options = (("Create workspace", self.open_workspace) if active is None else
                   ("Add your first subject", self.add_subject) if not subjects else ("Add syllabus", self.paste_syllabus))
        self.primary.setText(options[0])
        self.primary.setVisible(not total)
        self.primary_signal = options[1]
        self.checklist.setVisible(active is not None)
        self.has_syllabus, self.has_subjects, self.has_suggestions = bool(total), bool(subjects), bool(suggestions)
        self.update_sections()
        self.next_block = block if focus is None else None
        if focus:
            title = focus["topic_title"] or focus["subject_name"]
            self.study_caption.setText(f"{'Paused' if focus['state'] == 'paused' else 'Focusing'} · {title}")
            self.focus_button.setText("Open session")
        elif block:
            title = block["title"] or block["subject_name"]
            self.study_caption.setText(f"Next block · {title} · {stamp(block['start_utc'])}")
            self.focus_button.setText("Start next block")
        else:
            self.study_caption.setText("Study tools")
            self.focus_button.setText("FocusForge")
        selected = self.selected()
        self.tasks.blockSignals(True)
        expanded = {name: item.isExpanded() for name, item in getattr(self, "groups", {}).items()}
        self.tasks.clear()
        self.groups = {}
        day = day or local_day()
        today = day.isoformat()
        date_label = QDate(day.year, day.month, day.day).toString("dddd, d MMMM")
        done = sum(row["done"] for row in rows)
        upcoming = sum(not row["done"] and row["due_date"] > today for row in rows)
        self.task_hint.setText(f"{date_label} · Today and overdue" if len(rows) > done + upcoming
                               else f"{date_label} · No open tasks for today.")
        groups = {"Upcoming": upcoming, "Completed": done}
        for row in rows:
            group = "Completed" if row["done"] else "Upcoming" if row["due_date"] > today else None
            if group and group not in self.groups:
                section = QTreeWidgetItem([f"{group} ({groups[group]})"])
                self.tasks.addTopLevelItem(section)
                section.setExpanded(expanded.get(group, False))
                self.groups[group] = section
            due = "Today" if row["due_date"] == today else row["due_date"]
            if not row["done"] and row["due_date"] < today:
                due = f"Overdue · {due}"
            subject = row["subject_name"] or ""
            unit = row.get("unit_title") or ""
            context = unit
            if row["topic_name"] and row["title"] != row["topic_name"]:
                context = f"{unit} / {row['topic_name']}" if unit else row["topic_name"]
            item = QTreeWidgetItem([row["title"], due, subject, context])
            item.setToolTip(0, row["title"])
            item.setToolTip(2, subject)
            item.setToolTip(3, context)
            item.setData(0, Qt.ItemDataRole.UserRole, row)
            item.setCheckState(0, Qt.CheckState.Checked if row["done"] else Qt.CheckState.Unchecked)
            if row["topic_name"]:
                unit = row.get("unit_title")
                path = f"{unit} / {row['topic_name']}" if unit else row["topic_name"]
                item.setToolTip(0, f"{row['title']}\nSyllabus topic: {path}")
            if group:
                self.groups[group].addChild(item)
            else:
                self.tasks.addTopLevelItem(item)
            if selected and row["id"] == selected["id"]:
                if group:
                    self.groups[group].setExpanded(True)
                self.tasks.setCurrentItem(item)
        self.tasks.blockSignals(False)
        self.fit_checklist()
        self.update_actions()
        self.suggestions.clear()
        row_height = 34
        for row in suggestions:
            context = f"{row['subject_name']} · {row['unit_title']}"
            item = QTreeWidgetItem([row["title"], context])
            item.setToolTip(0, row["title"])
            item.setToolTip(1, context)
            item.setData(0, Qt.ItemDataRole.UserRole, row["id"])
            self.suggestions.addTopLevelItem(item)
            add = button("Add to Today", lambda checked=False, item=item: self.add_suggested(item))
            add.setAccessibleName(f"Add {row['title']} to Today")
            width = max(108, add.sizeHint().width() + 12)
            row_height = max(row_height, add.sizeHint().height() + 4)
            item.setSizeHint(2, QSize(width, row_height))
            self.suggestions.setColumnWidth(2, width)
            self.suggestions.setItemWidget(item, 2, add)
        self.suggestions.setVisible(bool(suggestions))
        self.suggestions.setFixedHeight(self.suggestions.header().sizeHint().height() + 6 + row_height * len(suggestions))
        if self.suggestion_focus_row is not None:
            if suggestions:
                next_row = min(self.suggestion_focus_row, len(suggestions) - 1)
                self.suggestions.itemWidget(self.suggestions.topLevelItem(next_row), 2).setFocus()
            else:
                self.tasks.setFocus()
            self.suggestion_focus_row = None
