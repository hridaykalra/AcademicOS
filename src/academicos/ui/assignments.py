"""A short assignment checklist for the active academic year."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLineEdit, QMessageBox, QHBoxLayout, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from ..application.assignments import check_assignment, delete_assignment, save_assignment
from .panels import actions_menu, button, install_row_actions, label, panel, prepare_table


class AssignmentsPage(QWidget):
    write_requested = Signal(object, object, object)
    workspace_requested = Signal()

    def __init__(self):
        super().__init__()
        self.workspace = None
        self.editing = None
        self.drafts = {}
        layout = QVBoxLayout(self)
        card, content = panel("Assignment checklist")
        self.title = QLineEdit()
        self.title.setPlaceholderText("e.g. Submit chemistry lab report")
        self.title.setAccessibleName("Assignment title")
        self.title.setMaximumWidth(440)
        self.title.returnPressed.connect(self.save)
        self.save_button = button("Add assignment", self.save, primary=True)
        self.cancel = button("Cancel edit", self.cancel_edit)
        self.cancel.hide()
        fields = QHBoxLayout()
        fields.addWidget(self.title, 1)
        fields.addWidget(self.save_button)
        fields.addWidget(self.cancel)
        fields.addStretch()
        content.addLayout(fields)
        self.hint = label()
        content.addWidget(self.hint)
        self.create = button("Create workspace", self.workspace_requested.emit, primary=True)
        content.addWidget(self.create, 0, Qt.AlignmentFlag.AlignLeft)
        self.list = prepare_table(QTreeWidget(), ["Assignment"], [])
        self.list.setAccessibleName("Assignment checklist")
        self.list.itemChanged.connect(self.toggle)
        self.list.itemActivated.connect(lambda *_: self.edit())
        content.addWidget(self.list)
        self.menu, _ = actions_menu(self, (("Edit…", self.edit), ("Delete…", self.remove)), "Assignment actions")
        self.list.currentItemChanged.connect(lambda item, _: self.menu.setEnabled(item is not None))
        install_row_actions(self.list, self.menu.menu(), lambda item: item is not None, self.edit)
        content.addWidget(self.menu, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(card)
        layout.addStretch()
        self.refresh(None, ())

    def refresh(self, workspace, rows):
        switched = workspace != self.workspace
        if switched:
            if self.workspace is not None and (self.editing is not None or self.title.text().strip()):
                self.drafts[self.workspace] = (self.editing, self.title.text())
            self.cancel_edit()
        self.workspace = workspace
        if self.editing is not None and not any(row["id"] == self.editing for row in rows):
            self.cancel_edit()
        current = self.list.currentItem()
        key = current.data(0, Qt.ItemDataRole.UserRole) if current and not switched else None
        if switched and workspace in self.drafts:
            editing, title = self.drafts.pop(workspace)
            if editing is None or any(row["id"] == editing for row in rows):
                self.editing = editing
                self.title.setText(title)
                if editing is not None:
                    key = editing
                    self.save_button.setText("Save assignment")
                    self.cancel.show()
        self.list.blockSignals(True)
        self.list.clear()
        for row in rows:
            item = QTreeWidgetItem([row["title"]])
            item.setToolTip(0, row["title"])
            item.setData(0, Qt.ItemDataRole.UserRole, row["id"])
            item.setCheckState(0, Qt.CheckState.Checked if row["done"] else Qt.CheckState.Unchecked)
            self.list.addTopLevelItem(item)
            if row["id"] == key:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self.menu.setVisible(bool(rows))
        self.menu.setEnabled(self.list.currentItem() is not None)
        self.list.setVisible(bool(rows))
        self.title.setVisible(workspace is not None)
        self.save_button.setVisible(workspace is not None)
        self.create.setVisible(workspace is None)
        self.hint.setText("Create an academic year to keep its assignments together." if workspace is None else
                          "" if rows else "Enter a title above. Then tick it off when it’s done.")
        self.hint.setVisible(not rows)

    def save(self):
        if self.workspace is None:
            return
        if not self.title.text().strip():
            self.hint.setText("Enter an assignment title.")
            self.hint.show()
            self.title.setFocus()
            return

        def saved(_, error):
            if error:
                self.hint.setText(error)
                self.hint.show()
            else:
                self.cancel_edit()
                self.title.setFocus()

        self.write_requested.emit(save_assignment, (self.workspace, self.editing, self.title.text()), saved)

    def toggle(self, item, _):
        done = item.checkState(0) == Qt.CheckState.Checked
        def saved(_, error):
            if error:
                self.list.blockSignals(True)
                item.setCheckState(0, Qt.CheckState.Unchecked if done else Qt.CheckState.Checked)
                self.list.blockSignals(False)
                self.hint.setText(error)
                self.hint.show()
        self.write_requested.emit(check_assignment, (self.workspace, item.data(0, Qt.ItemDataRole.UserRole),
                                                     done), saved)

    def edit(self):
        if item := self.list.currentItem():
            self.editing = item.data(0, Qt.ItemDataRole.UserRole)
            self.title.setText(item.text(0))
            self.title.setFocus()
            self.title.selectAll()
            self.save_button.setText("Save assignment")
            self.cancel.show()

    def cancel_edit(self):
        self.editing = None
        self.title.clear()
        self.save_button.setText("Add assignment")
        self.cancel.hide()

    def remove(self):
        if (item := self.list.currentItem()) and QMessageBox.question(
            self, "Delete assignment?", f"Delete “{item.text(0)}”?"
        ) == QMessageBox.StandardButton.Yes:
            self.write_requested.emit(delete_assignment, (self.workspace, item.data(0, Qt.ItemDataRole.UserRole)), None)

    def begin(self):
        self.cancel_edit()
        self.title.setFocus()
