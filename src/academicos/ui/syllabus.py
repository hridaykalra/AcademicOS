"""Syllabus navigation, reviewed text import and coverage actions."""

from datetime import datetime
import json
import sys
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QPoint, QPointF, QRect, QProcess, QTimer, Qt, Signal
from PySide6.QtGui import (
    QColor, QFontMetrics, QKeySequence, QTextCharFormat, QTextCursor, QTextDocument, QTextLayout,
)
from PySide6.QtWidgets import (
    QApplication, QInputDialog, QMessageBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel,
    QLineEdit, QMenu, QPlainTextEdit, QProgressBar, QScrollArea, QPushButton, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QAbstractItemView, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.syllabus import (
    accept_outline, add_child, append_unit_topics, archive_node, edit_node, move_node, save_note, set_topic_highlights, split_topic,
)
from ..application.revisions import request_review
from ..application.workspace import archive_record, rename_subject
from ..domain.outline import draft_pasted_syllabus, parse_outline, split_topic_text


from .panels import ResponsiveSplit, SubjectCards, actions_menu, button, install_row_actions, label, panel, prepare_table


COVERAGE = {"pending": "Not started", "active": "Studying", "covered": "Covered"}
HIGHLIGHT_RANGES = Qt.ItemDataRole.UserRole + 2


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


class SyllabusDraft(QTreeWidget):
    def __init__(self):
        super().__init__()
        self.setHeaderLabels(["Unit or topic"])
        self.setAccessibleName("Editable syllabus preview")

    def row(self, parent, title, index=None):
        item = QTreeWidgetItem([title])
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
        if parent is None:
            self.addTopLevelItem(item)
        else:
            parent.insertChild(parent.childCount() if index is None else index, item)
            parent.setExpanded(True)
        return item

    def set_outline(self, text):
        self.clear()
        unit = None
        for raw in text.splitlines():
            if raw.startswith("  "):
                self.row(unit, raw.strip())
            else:
                unit = self.row(None, raw)
        self.setCurrentItem(self.topLevelItem(0))

    def outline(self):
        lines = []
        for index in range(self.topLevelItemCount()):
            unit = self.topLevelItem(index)
            lines.append(unit.text(0).strip())
            lines.extend("  " + unit.child(i).text(0).strip() for i in range(unit.childCount()))
        return "\n".join(lines)

    def add_topic(self):
        item = self.currentItem()
        if item is None:
            return
        unit = item.parent() or item
        index = unit.indexOfChild(item) + 1 if item.parent() else None
        new_row = self.row(unit, "", index)
        self.setCurrentItem(new_row)
        self.editItem(new_row)

    def merge_previous(self):
        item = self.currentItem()
        unit = item.parent() if item else None
        if unit is not None and (index := unit.indexOfChild(item)) > 0:
            previous = unit.child(index - 1)
            previous.setText(0, f"{previous.text(0)}, {item.text(0)}")
            unit.takeChild(index)
            self.setCurrentItem(previous)

    def move_topic(self):
        item = self.currentItem()
        unit = item.parent() if item else None
        if unit is None or self.topLevelItemCount() < 2:
            return
        targets = [self.topLevelItem(i) for i in range(self.topLevelItemCount())]
        options = [f"{i + 1}. {target.text(0)}" for i, target in enumerate(targets)]
        selection, accepted = QInputDialog.getItem(self, "Move topic", "Destination unit", options,
                                                    targets.index(unit), False)
        if accepted and (target := targets[options.index(selection)]) is not unit:
            target.addChild(unit.takeChild(unit.indexOfChild(item)))
            target.setExpanded(True)
            self.setCurrentItem(item)

    def remove_row(self):
        item = self.currentItem()
        if item is None:
            return
        if unit := item.parent():
            unit.takeChild(unit.indexOfChild(item))
        else:
            self.takeTopLevelItem(self.indexOfTopLevelItem(item))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentItem():
            self.add_topic()
        else:
            super().keyPressEvent(event)


class PasteSyllabusDialog(QDialog):
    def __init__(self, parent, *, subject_name="", unit_title=None):
        super().__init__(parent)
        self.unit_title = unit_title
        self.setWindowTitle("Paste topics" if unit_title is not None else "Paste syllabus")
        self.resize(650, 570)
        layout = QVBoxLayout(self)
        if subject_name:
            destination = f"{subject_name} / {unit_title}" if unit_title is not None else subject_name
            layout.addWidget(label(destination, "SectionTitle"))
        self.original = QPlainTextEdit()
        self.original.setAccessibleName("Original syllabus text")
        self.original.setPlaceholderText("UNIT I: Introduction\nOperating system basics\nSystem calls\n\nUNIT II: Processes\nCPU scheduling")
        if unit_title is not None:
            self.original.setPlaceholderText("Paste the topics for this unit here.")
        self.original.textChanged.connect(self.invalidate_preview)
        layout.addWidget(self.original)
        layout.addWidget(button("Review paste", self.review), 0, Qt.AlignmentFlag.AlignLeft)
        self.instructions = label("Double-click a topic to edit it. Press Enter to insert a topic." if unit_title
                                  else "Double-click a name to edit it. Press Enter to insert a topic.")
        layout.addWidget(self.instructions)
        self.draft = SyllabusDraft()
        self.draft.setEnabled(False)
        layout.addWidget(self.draft)
        self.row_tools, self.row_actions = actions_menu(self, (
            ("Add unit", self.add_unit),
            ("Add topic", self.draft.add_topic),
            ("Merge with previous", self.draft.merge_previous),
            ("Move to unit…", self.draft.move_topic),
            ("Remove row", self.draft.remove_row),
        ), "Edit preview")
        if unit_title is not None:
            self.row_actions[0].setVisible(False)
            self.row_actions[3].setVisible(False)
        self.draft.currentItemChanged.connect(self.update_row_actions)
        self.row_tools.setEnabled(False)
        layout.addWidget(self.row_tools, 0, Qt.AlignmentFlag.AlignLeft)
        self.error = label()
        layout.addWidget(self.error)
        self.controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Save |
                                         QDialogButtonBox.StandardButton.Cancel)
        self.save_button = self.controls.button(QDialogButtonBox.StandardButton.Save)
        self.save_button.setText("Add topics" if unit_title is not None else "Add syllabus")
        self.save_button.setEnabled(False)
        self.controls.accepted.connect(self.save)
        self.controls.rejected.connect(self.reject)
        layout.addWidget(self.controls)

    def update_row_actions(self, item, *_):
        unit = item.parent() if item is not None else None
        self.row_actions[1].setEnabled(item is not None)
        self.row_actions[2].setEnabled(unit is not None and unit.indexOfChild(item) > 0)
        self.row_actions[3].setEnabled(unit is not None and self.draft.topLevelItemCount() > 1)
        self.row_actions[4].setEnabled(item is not None and (self.unit_title is None or unit is not None))

    def add_unit(self):
        item = self.draft.row(None, "")
        self.draft.setCurrentItem(item)
        self.draft.editItem(item)

    def invalidate_preview(self):
        self.save_button.setEnabled(False)
        self.error.setText("Review the updated paste before saving." if self.draft.isEnabled() else "")

    def review(self):
        try:
            draft = draft_pasted_syllabus(self.original.toPlainText())
            if not draft:
                raise ValueError("Paste your syllabus first.")
            if self.unit_title is not None:
                lines = draft.splitlines()
                if len(lines) < 2 or any(not line.startswith("  ") for line in lines[1:]):
                    raise ValueError("Paste topics for one unit. Use Paste syllabus to add multiple units.")
                draft = "\n".join([self.unit_title, *lines[1:]])
        except ValueError as error:
            self.error.setText(str(error))
            return
        if self.draft.isEnabled() and self.draft.outline() != self.reviewed_outline:
            if QMessageBox.question(self, "Replace edited preview?",
                                    "Reviewing the source again will replace your preview edits."
                                    ) != QMessageBox.StandardButton.Yes:
                return
        self.draft.set_outline(draft)
        if self.unit_title is not None:
            heading = self.draft.topLevelItem(0)
            heading.setFlags(heading.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.reviewed_outline = self.draft.outline()
        self.draft.setEnabled(True)
        self.row_tools.setEnabled(True)
        self.save_button.setEnabled(True)
        self.error.clear()
        self.draft.setFocus()

    def save(self):
        try:
            if any(not item.text(0).strip() for item in self.draft.findItems(
                    "*", Qt.MatchFlag.MatchWildcard | Qt.MatchFlag.MatchRecursive)):
                raise ValueError("Name or remove the empty rows before saving.")
            rows = parse_outline(self.draft.outline())
            if self.unit_title is not None and len(rows) < 2:
                raise ValueError("Add at least one topic to this unit.")
        except ValueError as error:
            self.error.setText(str(error))
            return
        self.accept()


class SyllabusTextDelegate(QStyledItemDelegate):
    def text_layout(self, option, index):
        font = option.font
        if not index.parent().isValid():
            font.setBold(True)
        rect = option.rect.adjusted(4, 0, -4, 0)
        title = QFontMetrics(font).elidedText(index.data(), Qt.TextElideMode.ElideRight, rect.width())
        layout = QTextLayout(title, font)
        layout.beginLayout()
        line = layout.createLine()
        layout.endLayout()
        return layout, line, rect

    def paint(self, painter, option, index):
        tree = self.parent()
        item = tree.itemFromIndex(index)
        layout, line, rect = self.text_layout(option, index)
        base = QStyleOptionViewItem(option)
        self.initStyleOption(base, index)
        base.text = ""
        span = tree.text_selection.get(item)
        if tree.text_selection:
            base.state &= ~QStyle.StateFlag.State_Selected
        tree.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, base, painter, tree)
        if not line.isValid():
            return
        formats = [self.selection_format(start, min(end, line.textLength()) - start, QApplication.instance().property("syllabusMarker") or "gold",
                                         QApplication.instance().property("markerInk") or "black")
                   for start, end in item.data(0, HIGHLIGHT_RANGES) or () if start < line.textLength()]
        if span:
            formats.append(self.selection_format(span[0], span[1] - span[0], option.palette.highlight().color(),
                                                 option.palette.highlightedText().color()))
        painter.save()
        painter.setClipRect(rect)
        painter.setPen(option.palette.text().color())
        layout.draw(painter, QPointF(rect.x(), rect.y() + (rect.height() - line.height()) / 2), formats)
        painter.restore()

    @staticmethod
    def selection_format(start, length, background, foreground):
        selection = QTextLayout.FormatRange()
        selection.start = start
        selection.length = length
        style = QTextCharFormat()
        style.setBackground(QColor(background))
        style.setForeground(QColor(foreground))
        selection.format = style
        return selection


class SyllabusTree(QTreeWidget):
    text_selected = Signal(QPoint)

    def __init__(self):
        super().__init__()
        self.text_selection = {}
        self.anchor = None
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setItemDelegate(SyllabusTextDelegate(self))
        self.viewport().setCursor(Qt.CursorShape.IBeamCursor)

    def text_at(self, position):
        item = self.itemAt(position)
        if item is None:
            return None
        index = self.indexFromItem(item)
        rect = self.visualRect(index)
        if position.x() < rect.left():
            return None
        option = QStyleOptionViewItem()
        self.initViewItemOption(option)
        option.rect = rect
        layout, line, rect = self.itemDelegate().text_layout(option, index)
        x = position.x() - rect.left()
        if not line.isValid():
            return item, 0
        visible_length = line.textLength() - int(layout.text() != item.text(0))
        return item, min(visible_length, line.xToCursor(x))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.text_selection.clear()
            self.viewport().update()
            if event.modifiers() == Qt.KeyboardModifier.NoModifier:
                self.anchor = self.text_at(event.position().toPoint())
        super().mousePressEvent(event)

    def update_text_selection(self, position):
        target = self.text_at(position)
        if self.anchor is None or target is None:
            return
        start, end = self.anchor, target
        if (self.visualItemRect(start[0]).top(), start[1]) > (self.visualItemRect(end[0]).top(), end[1]):
            start, end = end, start
        item = start[0]
        self.text_selection.clear()
        while item is not None:
            first = start[1] if item is start[0] else 0
            last = end[1] if item is end[0] else len(item.text(0).encode("utf-16-le")) // 2
            if last > first:
                self.text_selection[item] = first, last
            if item is end[0]:
                break
            item = self.itemBelow(item)
        self.viewport().update()

    def mouseMoveEvent(self, event):
        if self.anchor is not None and event.buttons() & Qt.MouseButton.LeftButton:
            position = event.position().toPoint()
            bar = self.verticalScrollBar()
            if position.y() < 0 or position.y() >= self.viewport().height():
                bar.setValue(bar.value() + (-1 if position.y() < 0 else 1))
                position.setY(0 if position.y() < 0 else self.viewport().height() - 1)
            self.update_text_selection(position)
            return
        super().mouseMoveEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self.text_at(event.position().toPoint())
            if hit is not None:
                item, offset = hit
                topic = item.data(0, Qt.ItemDataRole.UserRole)
                if topic and topic[2]:
                    document = QTextDocument(item.text(0))
                    cursor = QTextCursor(document)
                    cursor.setPosition(offset)
                    cursor.select(QTextCursor.SelectionType.WordUnderCursor)
                    if cursor.hasSelection():
                        self.anchor = None
                        self.text_selection = {item: (cursor.selectionStart(), cursor.selectionEnd())}
                        self.viewport().update()
                        return
        super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.anchor is not None:
            self.update_text_selection(event.position().toPoint())
            self.anchor = None
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self.text_selection:
            self.text_selected.emit(event.globalPosition().toPoint())

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Copy) and (self.text_selection or self.selectedItems()):
            self.copy_selection()
            return
        if self.text_selection and event.key() in (
            Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Escape,
        ):
            self.text_selection.clear()
            self.viewport().update()
        super().keyPressEvent(event)

    def copy_selection(self):
        if self.text_selection:
            parts = [item.text(0).encode("utf-16-le")[2 * start:2 * end].decode("utf-16-le", errors="ignore")
                     for item, (start, end) in self.text_selection.items()]
        else:
            parts = [item.text(0) for item in self.selectedItems()]
        if parts:
            QApplication.clipboard().setText("\n".join(parts))


class SyllabusPage(QWidget):
    subject_changed = Signal(object)
    write_requested = Signal(object, object, object)
    history_requested = Signal(int)
    note_requested = Signal(int)
    topic_requested = Signal(int)
    focus_requested = Signal(object, object)
    pdf_requested = Signal(int)
    originals_requested = Signal(int)
    subject_requested = Signal()

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        self.last_subject = None
        self.library_workspace = None
        self.library, shelf_layout = panel()
        self.cards = SubjectCards(self.choose_subject)
        self.cards.setAccessibleName("Subjects and syllabus coverage")
        self.library_hint = label()
        shelf_layout.addWidget(self.library_hint)
        self.first_subject = button("Add your first subject", self.subject_requested.emit, primary=True)
        library_tools = QHBoxLayout()
        library_tools.addWidget(self.first_subject)
        self.subject_search = QLineEdit()
        self.subject_search.setPlaceholderText("Find a subject")
        self.subject_search.setAccessibleName("Find a subject")
        self.subject_search.setClearButtonEnabled(True)
        self.subject_search.setMaximumWidth(350)
        self.subject_search.textChanged.connect(self.filter_subjects)
        library_tools.addWidget(self.subject_search, 1)
        library_tools.addStretch()
        shelf_layout.addLayout(library_tools)
        self.subject_matches = label()
        shelf_layout.addWidget(self.subject_matches)
        shelf_layout.addWidget(self.cards)
        layout.addWidget(self.library)
        self.library_space = QWidget()
        layout.addWidget(self.library_space, 1)
        self.back = button("‹ All subjects", lambda: self.subject_changed.emit(None))
        layout.addWidget(self.back, 0, Qt.AlignmentFlag.AlignLeft)
        controls = QHBoxLayout()
        self.subject = QComboBox()
        self.subject.hide()
        self.subject.setAccessibleName("Syllabus subject")
        self.subject.currentIndexChanged.connect(
            lambda _: self.subject_changed.emit(self.subject.currentData())
        )
        self.subject_title = label("", "SectionTitle")
        self.subject_title.setObjectName("DetailTitle")
        layout.addWidget(self.subject_title)
        self.paste_button = button("&Paste syllabus", self.open_paste, primary=True)
        self.import_button = button("Import outline", self.open_import)
        self.add_content, _ = actions_menu(self, (
            ("Add unit…", self.add_unit),
            ("Import outline…", self.open_import),
        ), "+ Add")
        self.add_content.setAccessibleName("Add to this subject")
        self.subject_tools, self.subject_actions = actions_menu(self, (
            ("View original paste", self.open_originals),
            ("Rename subject", self.rename_subject),
            ("Remove subject", self.remove_subject),
        ), "Subject actions")
        controls.addWidget(self.paste_button)
        controls.addWidget(self.add_content)
        self.pdf_button = button("Open subject PDFs", lambda: self.pdf_requested.emit(self.subject.currentData()))
        controls.addWidget(self.pdf_button)
        controls.addStretch(1)
        controls.addWidget(self.subject_tools)
        layout.addLayout(controls)
        self.empty_syllabus, empty = panel("No syllabus yet")
        empty.addWidget(label("Paste your syllabus to turn its units and topics into a checklist."))
        layout.addWidget(self.empty_syllabus)
        self.coverage_feedback = label()
        self.coverage_feedback.hide()
        layout.addWidget(self.coverage_feedback)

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

        outline, outline_layout = panel("Syllabus")
        self.tree = prepare_table(SyllabusTree(), ["Unit or topic"], [], hierarchy=True)
        self.tree.setHeaderHidden(True)
        self.tree.setAccessibleName("Syllabus hierarchy")
        self.tree.currentItemChanged.connect(self.sync_actions)
        self.tree.text_selected.connect(self.show_topic_menu)
        self.tree.itemSelectionChanged.connect(self.sync_highlight_actions)
        self.topic_menu = QMenu(self.tree)
        self.topic_menu.setAccessibleName("Selected topic actions")
        self.highlight_action = self.topic_menu.addAction("Highlight", lambda: self.apply_highlight(True))
        self.unhighlight_action = self.topic_menu.addAction("Remove highlight", lambda: self.apply_highlight(False))
        self.topic_menu.addSeparator()
        self.topic_menu.addAction("Copy", self.tree.copy_selection)
        self.today_action = self.topic_menu.addAction("Add to Today", self.add_selection_to_today)
        self.focus_action = self.topic_menu.addAction("Open in FocusForge", self.focus_selection)
        outline_layout.addWidget(self.tree, 1)

        details, detail_layout = panel("Syllabus actions")
        self.selection_title = label("Select a topic", "DetailTitle")
        self.selection_hint = label("Select a topic to add it to Today.")
        detail_layout.addWidget(self.selection_title)
        detail_layout.addWidget(self.selection_hint)
        self.review = button("Request &review", self.request_review)
        self.history = button("View topic &history", self.open_history)
        self.more, self.editing = actions_menu(self, (
            ("Rename entry", self.rename_node),
            ("Split topic…", self.split_selected_topic),
            ("Add topic", self.add_node),
            ("Move up", lambda: self.move(-1)),
            ("Move down", lambda: self.move(1)),
            ("Remove entry", self.archive),
            ("Add to Today", self.add_selected_topic),
            ("Paste topics into unit…", self.paste_unit_topics),
            ("Open in FocusForge", self.open_topic_focus),
        ), "Entry actions")
        self.highlight_entry = self.more.menu().addAction("Highlight", self.toggle_highlight)
        for control in (self.review, self.history, self.import_button):
            control.setParent(self)
            control.hide()
        install_row_actions(self.tree, self.more.menu(),
                            lambda item: bool(item.data(0, Qt.ItemDataRole.UserRole + 1)),
                            self.rename_node)
        self.add_today = button("Add to Today", self.add_selected_topic)
        detail_layout.addWidget(self.add_today)
        self.paste_topics_button = button("Paste topics", self.paste_unit_topics)
        detail_layout.addWidget(self.paste_topics_button)
        self.study_topic = button("Open in FocusForge", self.open_topic_focus)
        detail_layout.addWidget(self.study_topic)
        detail_layout.addWidget(self.more)
        detail_layout.addStretch()
        self.detail = ResponsiveSplit(outline, details)
        layout.addWidget(self.detail, 1)
        self.summary = summary
        self.sync_actions()

    @staticmethod
    def progress_bar(covered, total, name):
        meter = QProgressBar()
        meter.setAccessibleName(name)
        meter.setRange(0, total)
        meter.setValue(covered)
        meter.setTextVisible(False)
        meter.setMaximumHeight(6)
        return meter

    def filter_subjects(self, text):
        matches = self.cards.filter_names(text)
        self.cards.setVisible(matches > 0)
        self.subject_matches.setText("No subjects match your search.")
        self.subject_matches.setVisible(bool(text.strip()) and matches == 0)

    def choose_subject(self, item):
        self.subject_changed.emit(item.data(Qt.ItemDataRole.UserRole))

    def add_unit(self):
        title, ok = QInputDialog.getText(self, "Add unit", "Unit name")
        if ok and title.strip():
            self.write_requested.emit(accept_outline, (self.subject.currentData(), title.strip(), uuid4().hex), None)

    def rename_subject(self):
        title, ok = QInputDialog.getText(self, "Rename subject", "Subject name", text=self.subject.currentText())
        if ok:
            self.write_requested.emit(rename_subject, (self.subject.currentData(), title), None)

    def remove_subject(self):
        if QMessageBox.question(self, "Remove subject?",
                "This hides the subject, its syllabus and PDFs from this workspace. "
                "Existing tasks and stored files are kept.") == QMessageBox.StandardButton.Yes:
            self.write_requested.emit(archive_record, ("subject", self.subject.currentData(), True), None)

    def open_originals(self):
        self.originals_requested.emit(self.subject.currentData())

    def show_originals(self, pastes):
        dialog = QDialog(self)
        dialog.setWindowTitle("Original syllabus paste")
        dialog.resize(620, 430)
        layout = QVBoxLayout(dialog)
        versions = QComboBox()
        versions.setAccessibleName("Original syllabus versions")
        for index in range(len(pastes)):
            versions.addItem("Most recent paste" if index == 0 else f"Earlier paste {index}")
        document = QPlainTextEdit(pastes[0] if pastes else "No original paste has been saved.")
        document.setAccessibleName("Original syllabus")
        document.setReadOnly(True)
        versions.currentIndexChanged.connect(lambda index: document.setPlainText(pastes[index]))
        layout.addWidget(versions)
        layout.addWidget(document)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(dialog.reject)
        layout.addWidget(close)
        dialog.finished.connect(dialog.deleteLater)
        dialog.open()

    def topic_selection(self):
        items = self.tree.text_selection or self.tree.selectedItems()
        for item in items:
            topic = item.data(0, Qt.ItemDataRole.UserRole)
            if topic and topic[2]:
                span = self.tree.text_selection.get(item)
                if span is None:
                    span = (0, len(item.text(0).encode("utf-16-le")) // 2)
                yield item, topic, span

    def highlighted_topics(self):
        return [topic for _, topic, _ in self.topic_selection()]

    def sync_highlight_actions(self):
        selected = list(self.topic_selection())
        can_add = can_remove = False
        for item, _, (start, end) in selected:
            ranges = item.data(0, HIGHLIGHT_RANGES) or ()
            can_add |= not any(left <= start and end <= right for left, right in ranges)
            can_remove |= any(left < end and start < right for left, right in ranges)
        self.highlight_action.setVisible(can_add)
        self.unhighlight_action.setVisible(can_remove)
        self.highlight_entry.setVisible(bool(selected))
        self.highlight_entry.setText("Highlight" if can_add else "Remove highlight")

    def show_topic_menu(self, cursor):
        self.sync_highlight_actions()
        topics = self.highlighted_topics()
        single = len(topics) == 1
        self.today_action.setVisible(single)
        self.focus_action.setVisible(single)
        self.topic_menu.ensurePolished()
        self.topic_menu.popup(cursor - QPoint(0, self.topic_menu.sizeHint().height() + 8))

    def toggle_highlight(self):
        self.sync_highlight_actions()
        self.apply_highlight(self.highlight_action.isVisible())

    def apply_highlight(self, highlighted):
        selections = [(topic[0], start, end) for _, topic, (start, end) in self.topic_selection()]
        if not selections:
            return

        def saved(_, error):
            self.coverage_feedback.setText(error or "")
            self.coverage_feedback.setVisible(bool(error))

        self.write_requested.emit(set_topic_highlights, (selections, highlighted, uuid4().hex), saved)

    def node(self):
        item = self.tree.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole + 1) if item else None

    def rename_node(self):
        kind, key = self.node()
        title, ok = QInputDialog.getText(self, "Rename syllabus entry", "Title",
                                        text=self.tree.currentItem().text(0))
        if ok:
            self.write_requested.emit(edit_node, (self.subject.currentData(), kind, key, title), None)

    def can_split_topic(self):
        item = self.tree.currentItem()
        topic = self.selected()
        return bool(topic and topic[2] and item.parent().parent() is None)

    def split_selected_topic(self):
        if not self.can_split_topic():
            return
        item = self.tree.currentItem()
        lines = "\n".join(split_topic_text(item.text(0)))
        result, accepted = QInputDialog.getMultiLineText(
            self, "Split topic", "Enter one subtopic per line. Coverage will count the new unchecked rows. "
            "The original topic keeps its history and task links.", lines)
        if accepted:
            titles = [line.strip() for line in result.splitlines() if line.strip()]
            self.write_requested.emit(split_topic, (self.subject.currentData(), self.node()[1], titles), None)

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

    def refresh(self, data, coverages=(), *, workspace=None, highlights=None):
        subjects, selection, units, topics = data
        highlights = highlights or {}
        if workspace != self.library_workspace:
            self.library_workspace = workspace
            self.last_subject = None
            self.subject_search.clear()
        same_subject = selection == self.subject.currentData()
        scroll_position = self.tree.verticalScrollBar().value()
        if not same_subject:
            self.coverage_feedback.hide()
        previous = self.node() if same_subject else None
        expanded = {self.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole + 1)
                    for i in range(self.tree.topLevelItemCount()) if self.tree.topLevelItem(i).isExpanded()}
        expanded_topics = set()
        for index in range(self.tree.topLevelItemCount()):
            unit_item = self.tree.topLevelItem(index)
            for child in range(unit_item.childCount()):
                topic_item = unit_item.child(child)
                if topic_item.isExpanded():
                    expanded_topics.add(topic_item.data(0, Qt.ItemDataRole.UserRole + 1))
        previous_units = {self.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole + 1)
                          for i in range(self.tree.topLevelItemCount())}
        self.subject.blockSignals(True)
        self.subject.clear()
        for key, name, semester in subjects:
            self.subject.addItem(name, key)
        self.subject.setCurrentIndex(self.subject.findData(selection))
        self.subject.blockSignals(False)
        self.import_button.setEnabled(self.subject.currentIndex() >= 0)
        self.paste_button.setEnabled(self.subject.currentIndex() >= 0)
        if selection is not None:
            self.last_subject = selection
        self.library.setVisible(selection is None)
        self.library_space.setVisible(selection is None)
        self.back.setVisible(selection is not None)
        signature = (workspace, coverages)
        if coverages is not None and getattr(self, "_library_signature", None) != signature:
            self._library_signature = signature
            self.cards.blockSignals(True)
            self.cards.clear()
            for key, name, total, covered in coverages:
                caption = f"{covered} of {total} topics covered · {round(covered * 100 / total)}%" if total else "Add syllabus"
                meter = self.progress_bar(covered, total, f"{name} syllabus coverage") if total else None
                item = self.cards.add_card(key, name, caption, meter)
                if key == self.last_subject:
                    self.cards.setCurrentItem(item)
            self.cards.blockSignals(False)
            self.filter_subjects(self.subject_search.text())
            QTimer.singleShot(0, self.cards.fit)
        elif selection is None and self.last_subject is not None:
            for i in range(self.cards.count()):
                item = self.cards.item(i)
                if item.data(Qt.ItemDataRole.UserRole) == self.last_subject:
                    self.cards.setCurrentItem(item)
                    break
        if selection is None and self.cards.currentItem():
            self.cards.setFocus()
            anchor = self.cards.currentItem()
            scroll = self.parentWidget()
            while scroll is not None and not isinstance(scroll, QScrollArea):
                scroll = scroll.parentWidget()
            if scroll is not None:
                QTimer.singleShot(0, lambda: scroll.ensureWidgetVisible(self.cards.itemWidget(anchor))
                                  if self.cards.currentItem() is anchor else None)
        self.subject_search.setVisible(bool(subjects))
        self.first_subject.setText("Add subject" if subjects else
                                   "Add your first subject" if workspace is not None else "Create workspace")
        self.library_hint.setText("Choose a subject to open its syllabus." if subjects else
                                  "Start with a subject, then paste its syllabus." if workspace is not None else
                                  "Create an academic year to keep your subjects together.")
        self.subject_title.setText(self.subject.currentText())
        for control in (self.subject_title, self.paste_button, self.add_content, self.pdf_button, self.subject_tools):
            control.setVisible(selection is not None)
        self.summary.setVisible(selection is not None and bool(units))
        self.detail.setVisible(selection is not None and bool(units))
        self.empty_syllabus.setVisible(selection is not None and not units)
        self.tree.blockSignals(True)
        self.tree.text_selection.clear()
        self.tree.clear()
        unit_items = {}
        topic_items = {}
        containers = {parent for _, _, parent, _, _ in topics if parent is not None}
        covered = total = 0
        for key, title in units:
            item = QTreeWidgetItem([title])
            item.setToolTip(0, title)
            item.setData(0, Qt.ItemDataRole.UserRole + 1, ("unit", key))
            unit_items[key] = item
        for key, unit, parent, title, coverage in topics:
            leaf = key not in containers
            item = QTreeWidgetItem([title])
            item.setToolTip(0, title)
            item.setData(0, Qt.ItemDataRole.UserRole, (key, coverage, leaf))
            if key in highlights:
                item.setData(0, HIGHLIGHT_RANGES, highlights[key])
            item.setData(0, Qt.ItemDataRole.UserRole + 1, ("topic", key))
            (topic_items[parent] if parent is not None else unit_items[unit]).addChild(item)
            topic_items[key] = item
            if leaf:
                total += 1
                covered += coverage == "covered"
        self.tree.addTopLevelItems(list(unit_items.values()))
        for key, item in unit_items.items():
            node = ("unit", key)
            if same_subject and node in previous_units:
                item.setExpanded(node in expanded)
            else:
                item.setExpanded(total <= 30)
        if same_subject:
            for _, key in expanded_topics:
                if key in topic_items:
                    topic_items[key].setExpanded(True)
        self.tree.blockSignals(False)
        if previous:
            items = unit_items if previous[0] == "unit" else topic_items
            if previous[1] in items:
                self.tree.setCurrentItem(items[previous[1]])
        if same_subject:
            self.tree.verticalScrollBar().setValue(scroll_position)
        if self.subject.currentIndex() < 0:
            self.progress.setText("Add a subject in Workspace to start its syllabus.")
        else:
            self.progress.setText(f"{covered} of {total} topics covered · {round(covered * 100 / total)}%" if total else
                                  "No tracked topics yet. Select a unit to add topics.")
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
        if item is not None:
            parent = item.parent() or self.tree.invisibleRootItem()
            position = parent.indexOfChild(item)
            self.editing[3].setEnabled(position > 0)
            self.editing[4].setEnabled(position + 1 < parent.childCount())
        self.editing[2].setEnabled(bool(node and node[0] == "unit"))
        self.editing[1].setVisible(bool(topic))
        self.editing[1].setEnabled(self.can_split_topic())
        self.editing[0].setText("Rename topic…" if topic else "Rename unit…")
        self.more.setEnabled(node is not None)
        self.history.setEnabled(topic is not None)
        leaf = bool(topic and topic[2])
        self.review.setEnabled(leaf)
        self.sync_highlight_actions()
        self.selection_title.setText(item.text(0) if item else "Choose a syllabus entry")
        self.editing[-2].setVisible(bool(node and node[0] == "unit"))
        for action in (self.editing[-3], self.editing[-1]):
            action.setVisible(leaf)
        self.paste_topics_button.setVisible(bool(node and node[0] == "unit"))
        self.add_today.setVisible(leaf)
        self.study_topic.setVisible(leaf)
        self.more.setVisible(node is not None)
        self.selection_hint.setText(
            "Select syllabus text to highlight the topics it touches." if leaf else
            "Paste topics into this unit or add one from Entry actions." if node and node[0] == "unit" else
            "Coverage counts the subtopics in this group." if item else
            "Drag across syllabus text to highlight topics."
        )

    def add_selection_to_today(self):
        if len(topics := self.highlighted_topics()) == 1:
            self.topic_requested.emit(topics[0][0])

    def focus_selection(self):
        if len(topics := self.highlighted_topics()) == 1:
            self.focus_requested.emit(self.subject.currentData(), topics[0][0])

    def add_selected_topic(self):
        if (topic := self.selected()) and topic[2]:
            self.topic_requested.emit(topic[0])

    def open_topic_focus(self):
        topic = self.selected()
        if topic and topic[2]:
            self.focus_requested.emit(self.subject.currentData(), topic[0])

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
        self.show_paste(subject)

    def paste_unit_topics(self):
        node = self.node()
        if node and node[0] == "unit":
            self.show_paste(self.subject.currentData(), unit=node[1], title=self.tree.currentItem().text(0))

    def show_paste(self, subject, *, unit=None, title=None):
        dialog = PasteSyllabusDialog(self, subject_name=self.subject.currentText(), unit_title=title)
        key = uuid4().hex
        def accepted():
            def saved(_, error):
                if error:
                    dialog.error.setText(error)
                    dialog.open()
                else:
                    dialog.deleteLater()
            payload = (dialog.draft.outline(), key, dialog.original.toPlainText())
            if unit is None:
                self.write_requested.emit(accept_outline, (subject, *payload), saved)
            else:
                self.write_requested.emit(append_unit_topics, (subject, unit, *payload), saved)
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
