"""Syllabus navigation, reviewed text import and coverage actions."""

from datetime import datetime
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel,
    QPlainTextEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.syllabus import accept_outline, set_coverage
from ..domain.outline import parse_outline


COVERAGE = {"pending": "Not started", "active": "Studying", "covered": "Covered"}


class OutlineDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Review syllabus outline")
        self.resize(720, 460)
        self.command_key = uuid4().hex
        layout = QVBoxLayout(self)
        guidance = QLabel("Enter one unit per unindented line. Indent topics by two spaces "
                          "and subtopics by four. Saving appends units to this subject.")
        guidance.setWordWrap(True)
        layout.addWidget(guidance)
        load = QPushButton("Open &text file")
        load.clicked.connect(self.load)
        layout.addWidget(load)
        columns = QHBoxLayout()
        self.draft = QPlainTextEdit()
        self.draft.setAccessibleName("Editable outline")
        self.draft.setPlaceholderText("Unit title\n  Topic title\n    Subtopic title")
        self.preview = QTreeWidget()
        self.preview.setHeaderLabels(["Preview", "Source line"])
        self.preview.itemActivated.connect(self.show_line)
        columns.addWidget(self.draft)
        columns.addWidget(self.preview)
        layout.addLayout(columns)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.save = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save.setText("Add reviewed outline")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.draft.textChanged.connect(self.rebuild)
        self.rebuild()

    def load(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Open text syllabus", "",
                                                   "Text documents (*.txt)")
        if not filename:
            return
        try:
            with Path(filename).open("rb") as file:
                contents = file.read(1024**2 + 1)
            if len(contents) > 1024**2:
                raise ValueError("Choose a text file smaller than 1 MiB.")
            self.draft.setPlainText(contents.decode("utf-8-sig"))
        except (OSError, UnicodeError):
            self.message.setText("Could not read this file as UTF-8 text.")
        except ValueError as error:
            self.message.setText(str(error))

    def show_line(self, item, _):
        block = self.draft.document().findBlockByNumber(int(item.text(1)) - 1)
        cursor = self.draft.textCursor()
        cursor.setPosition(block.position())
        self.draft.setTextCursor(cursor)
        self.draft.setFocus()

    def rebuild(self):
        self.preview.clear()
        self.save.setEnabled(False)
        try:
            rows = parse_outline(self.draft.toPlainText())
        except ValueError as error:
            self.message.setText(str(error))
            return
        parents = {}
        for row in rows:
            item = QTreeWidgetItem([row.title, str(row.line)])
            if row.depth == 0:
                self.preview.addTopLevelItem(item)
            else:
                parents[row.depth - 1].addChild(item)
            parents[row.depth] = item
        self.preview.expandAll()
        self.message.setText(f"{len(rows)} outline rows ready for review.")
        self.save.setEnabled(True)


class SyllabusPage(QWidget):
    subject_changed = Signal(object)
    write_requested = Signal(object, object, object)
    history_requested = Signal(int)

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.subject = QComboBox()
        self.subject.setAccessibleName("Syllabus subject")
        self.subject.currentIndexChanged.connect(
            lambda _: self.subject_changed.emit(self.subject.currentData())
        )
        controls.addWidget(self.subject, 1)
        self.import_button = QPushButton("Add or &import outline")
        self.import_button.clicked.connect(self.open_import)
        controls.addWidget(self.import_button)
        layout.addLayout(controls)
        self.progress = QLabel()
        layout.addWidget(self.progress)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Syllabus", "Coverage"])
        self.tree.setColumnWidth(0, 320)
        self.tree.currentItemChanged.connect(self.sync_actions)
        layout.addWidget(self.tree)
        actions = QHBoxLayout()
        self.coverage = QComboBox()
        self.coverage.setAccessibleName("Topic coverage")
        for key, label in COVERAGE.items():
            self.coverage.addItem(label, key)
        actions.addWidget(self.coverage)
        self.change = QPushButton("&Save coverage")
        self.change.clicked.connect(self.record)
        actions.addWidget(self.change)
        self.history = QPushButton("Topic &history")
        self.history.clicked.connect(self.open_history)
        actions.addWidget(self.history)
        actions.addStretch()
        layout.addLayout(actions)
        self.sync_actions()

    def refresh(self, data):
        subjects, selection, units, topics = data
        current = self.tree.currentItem()
        previous = current.data(0, Qt.ItemDataRole.UserRole) if current else None
        self.subject.blockSignals(True)
        self.subject.clear()
        for key, name, semester in subjects:
            self.subject.addItem(f"{name} · {semester}", key)
        self.subject.setCurrentIndex(self.subject.findData(selection))
        self.subject.blockSignals(False)
        self.import_button.setEnabled(self.subject.currentIndex() >= 0)
        self.tree.clear()
        unit_items = {}
        topic_items = {}
        containers = {parent for _, _, parent, _, _ in topics if parent is not None}
        covered = total = 0
        for key, title in units:
            item = QTreeWidgetItem([title])
            self.tree.addTopLevelItem(item)
            unit_items[key] = item
        for key, unit, parent, title, coverage in topics:
            leaf = key not in containers
            item = QTreeWidgetItem([title, COVERAGE[coverage] if leaf else ""])
            item.setData(0, Qt.ItemDataRole.UserRole, (key, coverage, leaf))
            (topic_items[parent] if parent is not None else unit_items[unit]).addChild(item)
            topic_items[key] = item
            if leaf:
                total += 1
                covered += coverage == "covered"
        self.tree.expandAll()
        if previous and previous[0] in topic_items:
            self.tree.setCurrentItem(topic_items[previous[0]])
        if self.subject.currentIndex() < 0:
            self.progress.setText("Add a subject in Workspace to start its syllabus.")
        else:
            self.progress.setText(f"{covered} of {total} topics covered" if total else
                                  "No topics yet. Add an outline to get started.")
        self.sync_actions()

    def selected(self):
        item = self.tree.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else None

    def sync_actions(self, *_):
        topic = self.selected()
        self.history.setEnabled(topic is not None)
        self.change.setEnabled(bool(topic and topic[2]))
        self.coverage.setEnabled(self.change.isEnabled())
        if topic:
            self.coverage.setCurrentIndex(self.coverage.findData(topic[1]))

    def record(self):
        self.write_requested.emit(set_coverage,
                                  (self.selected()[0], self.coverage.currentData(), uuid4().hex),
                                  None)

    def open_history(self):
        self.history_requested.emit(self.selected()[0])

    def show_history(self, entries):
        dialog = QDialog(self)
        dialog.setWindowTitle("Topic coverage history")
        dialog.resize(450, 320)
        layout = QVBoxLayout(dialog)
        history = QTreeWidget()
        history.setHeaderLabels(["Date", "Coverage"])
        for stamp, coverage in entries:
            date = datetime.fromtimestamp(stamp).astimezone().strftime("%Y-%m-%d %H:%M")
            history.addTopLevelItem(QTreeWidgetItem([date, COVERAGE[coverage]]))
        if not entries:
            layout.addWidget(QLabel("No coverage changes recorded."))
        layout.addWidget(history)
        button = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        button.rejected.connect(dialog.reject)
        layout.addWidget(button)
        dialog.finished.connect(dialog.deleteLater)
        dialog.open()

    def open_import(self):
        dialog = OutlineDialog(self)
        subject = self.subject.currentData()
        def accepted():
            def done(_, error):
                if error:
                    dialog.message.setText(error)
                    dialog.open()
                else:
                    dialog.deleteLater()
            self.write_requested.emit(accept_outline,
                                      (subject, dialog.draft.toPlainText(), dialog.command_key),
                                      done)
        dialog.accepted.connect(accepted)
        dialog.rejected.connect(dialog.deleteLater)
        dialog.open()
