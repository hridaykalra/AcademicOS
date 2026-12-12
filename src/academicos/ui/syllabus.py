"""Syllabus navigation, reviewed text import and coverage actions."""

from datetime import datetime
import json
import sys
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QProcess, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QInputDialog, QMessageBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QProgressBar, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.syllabus import (
    accept_outline, add_child, archive_node, edit_node, move_node, save_note, set_coverage,
)
from ..application.revisions import request_review
from ..domain.outline import parse_outline


from .panels import ResponsiveSplit, actions_menu, button, label, panel, prepare_table


COVERAGE = {"pending": "Not started", "active": "Studying", "covered": "Covered"}


class OutlineDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Review syllabus outline")
        self.resize(900,560)
        self.imported_lines = {}
        self.command_key = uuid4().hex
        layout = QVBoxLayout(self)
        guidance = QLabel("Enter one unit per unindented line. Indent topics by two spaces "
                          "and subtopics by four. Saving appends units to this subject.")
        guidance.setWordWrap(True)
        layout.addWidget(guidance)
        controls = QHBoxLayout()
        self.load_button = QPushButton("Open &syllabus file")
        self.load_button.clicked.connect(self.load)
        self.cancel_import = QPushButton("Stop extraction")
        self.cancel_import.clicked.connect(self.stop_extraction)
        self.cancel_import.setEnabled(False)
        controls.addWidget(self.load_button)
        controls.addWidget(self.cancel_import)
        controls.addStretch()
        layout.addLayout(controls)
        self.process = QProcess(self)
        self.process.finished.connect(self.import_finished)
        self.process.errorOccurred.connect(self.import_error)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(lambda: self.stop_extraction("Extraction timed out."))
        self.stopped = None
        columns = QHBoxLayout()
        self.draft = QPlainTextEdit()
        self.draft.setAccessibleName("Editable outline")
        self.draft.setPlaceholderText("Unit title\n  Topic title\n    Subtopic title")
        self.preview = QTreeWidget()
        self.preview.setHeaderLabels(["Preview", "Source line"])
        self.preview.itemActivated.connect(self.show_line)
        columns.addWidget(self.draft)
        columns.addWidget(self.preview)
        layout.addLayout(columns,2)
        self.source = QPlainTextEdit()
        self.source.setReadOnly(True)
        self.source.setAccessibleName("Extracted source and locations")
        self.source.hide()
        layout.addWidget(self.source,1)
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
        self.finished.connect(lambda: self.stop_extraction())
        self.rebuild()

    def load(self):
        filename, _ = QFileDialog.getOpenFileName(self,"Open syllabus","",
            "Syllabus documents (*.txt *.pdf *.docx)")

        if not filename:
            return
        if Path(filename).suffix.lower() in {".pdf",".docx"}:
            self.extract_file(filename)
            return
        self.imported_lines = {}
        self.source.hide()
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

    def extract_file(self,filename):
        self.stopped = None
        self.load_button.setEnabled(False)
        self.cancel_import.setEnabled(True)
        self.save.setEnabled(False)
        self.draft.setReadOnly(True)
        self.message.setText("Extracting syllabus text…")
        self.timeout.start(30_000)
        self.process.start(sys.executable,["-m","academicos.workers.documents",filename])

    def stop_extraction(self,message="Extraction cancelled."):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.stopped = message if isinstance(message,str) else "Extraction cancelled."
            self.process.kill()

    def restore_controls(self):
        self.timeout.stop()
        self.load_button.setEnabled(True)
        self.cancel_import.setEnabled(False)
        self.draft.setReadOnly(False)
        self.rebuild()

    def import_error(self,error):
        if error == QProcess.ProcessError.FailedToStart:
            self.restore_controls()
            self.message.setText("The document extraction worker could not start.")

    def import_finished(self,exit_code,exit_status):
        self.restore_controls()
        if self.stopped:
            self.message.setText(self.stopped)
            return
        if exit_code or exit_status != QProcess.ExitStatus.NormalExit:
            self.message.setText("Extraction ended before a draft was ready.")
            return
        try:
            result = json.loads(bytes(self.process.readAllStandardOutput()))
        except (ValueError,UnicodeError):
            self.message.setText("The extraction worker returned an unreadable draft.")
            return
        if "error" in result:
            self.message.setText(result["error"])
            return
        draft = result["draft"]
        self.imported_lines = {
            index:(line,span) for index,(line,span) in enumerate(
                zip(draft.splitlines(),result["spans"]),1
            )
        }
        self.source.setPlainText(result["source"])
        self.source.show()
        self.draft.setPlainText(draft)
        self.message.setText(f"Review the suggestions before saving. "
                             f"{result['unassigned']} source lines were left unassigned.")

    def show_line(self, item, _):
        block = self.draft.document().findBlockByNumber(item.data(0,Qt.ItemDataRole.UserRole) - 1)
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
        lines = self.draft.toPlainText().splitlines()
        for row in rows:
            original, span = self.imported_lines.get(row.line,("", ""))
            location = span if lines[row.line-1] == original else f"Draft line {row.line}"
            item = QTreeWidgetItem([row.title,location])
            item.setData(0,Qt.ItemDataRole.UserRole,row.line)
            if row.depth == 0:
                self.preview.addTopLevelItem(item)
            else:
                parents[row.depth - 1].addChild(item)
            parents[row.depth] = item
        self.preview.expandAll()
        self.message.setText(f"{len(rows)} outline rows ready for review.")
        self.save.setEnabled(True)


class PasteUnitDialog(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle("Paste a syllabus unit")
        self.resize(560,400)
        layout=QVBoxLayout(self)
        layout.addWidget(label("Unit title", "SectionTitle"))
        self.title=QLineEdit()
        self.title.setAccessibleName("Unit title")
        self.title.setPlaceholderText("For example, Unit 1 — Wave optics")
        layout.addWidget(self.title)
        layout.addWidget(label("Topics", "SectionTitle"))
        layout.addWidget(label("Paste one topic per line. Semicolons can also separate topics."))
        self.topics=QPlainTextEdit()
        self.topics.setAccessibleName("Syllabus topics")
        layout.addWidget(self.topics,1)
        self.error=label()
        layout.addWidget(self.error)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Add unit")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def outline(self):
        name=self.title.text().strip()
        topics=[line.strip() for line in self.topics.toPlainText().replace(";","\n").splitlines()
                if line.strip()]
        if not name or not topics:
            raise ValueError("Enter the unit title and paste at least one topic.")
        return "\n".join([name,*("  "+topic for topic in topics)])


class SyllabusPage(QWidget):
    subject_changed = Signal(object)
    write_requested = Signal(object, object, object)
    history_requested = Signal(int)
    note_requested = Signal(int)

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
        self.paste_button = button("&Paste syllabus unit", self.open_paste, primary=True)
        self.import_button = button("Import outline", self.open_import)
        controls.addWidget(self.paste_button)
        controls.addWidget(self.import_button)
        layout.addLayout(controls)

        summary, summary_layout = panel()
        summary_layout.setContentsMargins(14, 10, 14, 10)
        self.progress = label("", "SectionTitle")
        self.meter = QProgressBar()
        self.meter.setAccessibleName("Syllabus coverage")
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(5)
        summary_layout.addWidget(self.progress)
        summary_layout.addWidget(self.meter)
        layout.addWidget(summary)

        outline, outline_layout = panel("Outline")
        self.tree = prepare_table(QTreeWidget(), ["Unit or topic", "Coverage"], [124], hierarchy=True)
        self.tree.setAccessibleName("Syllabus hierarchy")
        self.tree.currentItemChanged.connect(self.sync_actions)
        outline_layout.addWidget(self.tree, 1)

        details, detail_layout = panel("Selected entry")
        self.selection_title = label("Select a topic", "DetailTitle")
        self.selection_hint = label("Choose a topic to record coverage or request a review.")
        detail_layout.addWidget(self.selection_title)
        detail_layout.addWidget(self.selection_hint)
        self.coverage = QComboBox()
        self.coverage.setAccessibleName("Topic coverage")
        for key, title in COVERAGE.items():
            self.coverage.addItem(title, key)
        detail_layout.addWidget(self.coverage)
        self.change = button("&Save coverage", self.record, primary=True)
        self.coverage.currentIndexChanged.connect(self.update_coverage_button)
        self.review = button("Request &review", self.request_review)
        self.history = button("View topic &history", self.open_history)
        self.more, self.editing = actions_menu(self, (
            ("Rename entry", self.rename_node),
            ("Add sub-entry", self.add_node),
            ("Move up", lambda: self.move(-1)),
            ("Move down", lambda: self.move(1)),
            ("Archive entry", self.archive),
            ("Edit topic note", self.open_note),
        ))
        for control in (self.change, self.review, self.history, self.more):
            detail_layout.addWidget(control)
        detail_layout.addStretch()
        layout.addWidget(ResponsiveSplit(outline, details), 1)
        self.sync_actions()

    def node(self):
        item = self.tree.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole + 1) if item else None

    def rename_node(self):
        kind, key = self.node()
        title, ok = QInputDialog.getText(self, "Rename syllabus entry", "Title",
                                        text=self.tree.currentItem().text(0))
        if ok:
            self.write_requested.emit(edit_node, (self.subject.currentData(), kind, key, title), None)

    def add_node(self):
        kind, key = self.node()
        if kind == "topic" and self.selected()[2]:
            answer = QMessageBox.question(
                self, "Split topic?",
                "The new subtopic begins pending. Earlier coverage stays in the parent history.",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        title, ok = QInputDialog.getText(self, "Add syllabus child", "Title")
        if ok:
            self.write_requested.emit(add_child, (self.subject.currentData(), kind, key, title), None)

    def move(self, direction):
        kind, key = self.node()
        self.write_requested.emit(move_node, (self.subject.currentData(), kind, key, direction), None)

    def archive(self):
        if QMessageBox.question(self, "Archive syllabus entry?",
                                "This hides the entry and its children from active coverage. "
                                "Removing the last subtopic returns its parent to pending."
                                ) == QMessageBox.StandardButton.Yes:
            kind, key = self.node()
            self.write_requested.emit(archive_node,
                                      (self.subject.currentData(), kind, key, uuid4().hex), None)

    def open_note(self):
        self.note_requested.emit(self.node()[1])

    def show_note(self, topic, body):
        text, ok = QInputDialog.getMultiLineText(self, "Topic note", "Note", body)
        if ok:
            self.write_requested.emit(save_note, (self.subject.currentData(), topic, text), None)

    def refresh(self, data):
        subjects, selection, units, topics = data
        previous = self.node()
        self.subject.blockSignals(True)
        self.subject.clear()
        for key, name, semester in subjects:
            self.subject.addItem(f"{name} · {semester}", key)
        self.subject.setCurrentIndex(self.subject.findData(selection))
        self.subject.blockSignals(False)
        self.import_button.setEnabled(self.subject.currentIndex() >= 0)
        self.paste_button.setEnabled(self.subject.currentIndex() >= 0)
        self.tree.clear()
        unit_items = {}
        topic_items = {}
        containers = {parent for _, _, parent, _, _ in topics if parent is not None}
        covered = total = 0
        for key, title in units:
            item = QTreeWidgetItem([title])
            self.tree.addTopLevelItem(item)
            item.setData(0, Qt.ItemDataRole.UserRole + 1, ("unit", key))
            unit_items[key] = item
        for key, unit, parent, title, coverage in topics:
            leaf = key not in containers
            item = QTreeWidgetItem([title, COVERAGE[coverage] if leaf else ""])
            item.setData(0, Qt.ItemDataRole.UserRole, (key, coverage, leaf))
            item.setData(0, Qt.ItemDataRole.UserRole + 1, ("topic", key))
            (topic_items[parent] if parent is not None else unit_items[unit]).addChild(item)
            topic_items[key] = item
            if leaf:
                total += 1
                covered += coverage == "covered"
        self.tree.expandAll()
        if previous:
            items = unit_items if previous[0] == "unit" else topic_items
            if previous[1] in items:
                self.tree.setCurrentItem(items[previous[1]])
        if self.subject.currentIndex() < 0:
            self.progress.setText("Add a subject in Workspace to start its syllabus.")
        else:
            self.progress.setText(f"{covered} of {total} topics covered" if total else
                                  "No topics yet. Add an outline to get started.")
        self.meter.setVisible(bool(total))
        self.meter.setRange(0,max(1,total))
        self.meter.setValue(covered)
        self.sync_actions()

    def selected(self):
        item = self.tree.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else None

    def sync_actions(self, *_):
        topic = self.selected()
        node = self.node()
        for action in self.editing:
            action.setEnabled(node is not None)
        item = self.tree.currentItem()
        if item and topic and item.parent().data(0, Qt.ItemDataRole.UserRole) is not None:
            self.editing[1].setEnabled(False)
        self.editing[-1].setEnabled(topic is not None)
        self.more.setEnabled(node is not None)
        self.history.setEnabled(topic is not None)
        leaf = bool(topic and topic[2])
        for control in (self.change, self.coverage, self.review):
            control.setEnabled(leaf)
        self.selection_title.setText(item.text(0) if item else "Select a topic")
        self.selection_hint.setText(
            "Record coverage or add this topic to your review queue." if leaf else
            "Coverage is tracked on topics without subtopics." if item else
            "Choose a topic to record coverage or request a review."
        )
        if topic:
            self.coverage.setCurrentIndex(self.coverage.findData(topic[1]))
        self.update_coverage_button()

    def update_coverage_button(self,*_):
        topic=self.selected()
        self.change.setEnabled(bool(topic and topic[2] and self.coverage.currentData()!=topic[1]))

    def record(self):
        self.write_requested.emit(set_coverage,
                                  (self.selected()[0], self.coverage.currentData(), uuid4().hex),
                                  None)

    def request_review(self):
        self.write_requested.emit(request_review, (self.selected()[0], uuid4().hex), None)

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

    def open_paste(self):
        subject=self.subject.currentData()
        if subject is None:
            return
        dialog=PasteUnitDialog(self)
        key=uuid4().hex
        def accepted():
            try:
                draft=dialog.outline()
            except ValueError as error:
                dialog.error.setText(str(error))
                dialog.open()
                return
            def saved(_,error):
                if error:
                    dialog.error.setText(error)
                    dialog.open()
                else:
                    dialog.deleteLater()
            self.write_requested.emit(accept_outline,(subject,draft,key),saved)
        dialog.accepted.connect(accepted)
        dialog.rejected.connect(dialog.deleteLater)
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
