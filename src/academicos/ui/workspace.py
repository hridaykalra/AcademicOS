"""Keyboard-accessible academic workspace editor."""

from datetime import date

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QDateEdit, QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.workspace import Record, archive_record, create_workspace, save_record, select_semester
from .panels import ResponsiveSplit, button, label, panel, prepare_table


LABELS = {"course": "Programme", "academic_year": "Academic year",
          "semester": "Teaching period", "subject": "Subject"}
PARENTS = {"course": None, "academic_year": "course",
           "semester": "academic_year", "subject": "semester"}


class RecordDialog(QDialog):
    def __init__(self, kind, record, parent, *, simple=False):
        super().__init__(parent)
        self.kind, self.record = kind, record
        self.setWindowTitle(("Edit " if record.id else "Add ") + LABELS[kind].lower())
        layout = QFormLayout(self)
        self.name = QLineEdit(record.name)
        layout.addRow("&Name", self.name)
        if kind in ("academic_year", "semester"):
            self.start = QDateEdit(QDate.fromString(record.start, "yyyy-MM-dd"))
            self.end = QDateEdit(QDate.fromString(record.end, "yyyy-MM-dd"))
            for field in (self.start, self.end):
                field.setCalendarPopup(True)
                field.setDisplayFormat("yyyy-MM-dd")
            layout.addRow("&Start", self.start)
            layout.addRow("&End", self.end)
        if kind == "subject":
            self.code = QLineEdit(record.code or "")
            self.credits = QLineEdit("" if record.credits is None else str(record.credits))
            layout.addRow("Subject &code", self.code)
            layout.addRow("C&redits", self.credits)
            if simple:
                layout.setRowVisible(self.code,False)
                layout.setRowVisible(self.credits,False)
        self.error = QLabel()
        self.error.setWordWrap(True)
        layout.addRow(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def value(self):
        start = end = code = credits = None
        if self.kind in ("academic_year", "semester"):
            start = self.start.date().toString("yyyy-MM-dd")
            end = self.end.date().toString("yyyy-MM-dd")
        if self.kind == "subject":
            code = self.code.text().strip() or None
            text = self.credits.text().strip()
            if text:
                from math import isfinite
                try:
                    credits = float(text)
                except ValueError:
                    raise ValueError("Credits must be a nonnegative number.") from None
                if not isfinite(credits) or credits < 0:
                    raise ValueError("Credits must be a nonnegative number.")
        return Record(self.record.id, self.name.text(), self.record.parent,
                      self.record.archived, start, end, code, credits)


class YearDialog(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle("Create a workspace")
        form=QFormLayout(self)
        today=QDate.currentDate()
        self.name=QLineEdit()
        self.name.setPlaceholderText("For example, Year 2")
        form.addRow("Year name",self.name)
        form.addRow(label("Your subjects, syllabus and PDFs will live in this workspace."))
        self.dates=QCheckBox("Change year dates")
        form.addRow(self.dates)
        self.start=QDateEdit(today)
        self.end=QDateEdit(today.addYears(1).addDays(-1))
        for caption,field in (("Starts",self.start),("Ends",self.end)):
            field.setCalendarPopup(True)
            field.setDisplayFormat("dd MMM yyyy")
            form.addRow(caption,field)
            form.setRowVisible(field,False)
        self.dates.toggled.connect(lambda checked:(
            form.setRowVisible(self.start,checked),form.setRowVisible(self.end,checked)))
        self.error=label()
        form.addRow(self.error)
        controls=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        controls.button(QDialogButtonBox.StandardButton.Save).setText("Create workspace")
        controls.accepted.connect(self.accept)
        controls.rejected.connect(self.reject)
        form.addRow(controls)

    def values(self):
        return (self.name.text(),self.start.date().toString("yyyy-MM-dd"),
                self.end.date().toString("yyyy-MM-dd"))


class WorkspacePage(QWidget):
    write_requested = Signal(object, object, object)
    subject_requested = Signal(int)

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        self.active=None
        toolbar=QHBoxLayout()
        self.new_year=button("Create workspace",self.create_year,primary=True)
        toolbar.addWidget(self.new_year)
        self.new_subject=button("Add subject",self.add_subject)
        toolbar.addWidget(self.new_subject)
        toolbar.addStretch()
        layout.addLayout(toolbar)
        years, years_layout=panel("Workspace years")
        self.years=prepare_table(QTreeWidget(),["Workspace","Dates"],[220])
        self.years.setAccessibleName("Workspace years")
        self.years.itemActivated.connect(self.activate_year)
        years_layout.addWidget(self.years)
        self.use_year=button("Switch to selected workspace",self.switch_year)
        self.years.currentItemChanged.connect(self.year_selection)
        years_layout.addWidget(self.use_year)
        subjects,subjects_layout=panel("Subjects")
        self.subject_hint=label("Create a workspace to add subjects.")
        subjects_layout.addWidget(self.subject_hint)
        self.subjects=prepare_table(QTreeWidget(),["Subject"],[])
        self.subjects.setAccessibleName("Workspace subjects")
        self.subjects.itemActivated.connect(self.open_subject)
        subjects_layout.addWidget(self.subjects)
        self.subject_open=button("Open syllabus",self.open_selected_subject)
        self.subject_open.setEnabled(False)
        self.subjects.currentItemChanged.connect(
            lambda current,_:self.subject_open.setEnabled(current is not None))
        subjects_layout.addWidget(self.subject_open)
        layout.addWidget(ResponsiveSplit(years,subjects),1)
        details=QCheckBox("Detailed academic structure")
        layout.addWidget(details)
        self.detail=QWidget()
        detail_layout=QVBoxLayout(self.detail)
        layout.addWidget(self.detail)
        self.detail.hide()
        details.toggled.connect(self.detail.setVisible)
        self.detail_control=details
        self.hint = QLabel()
        self.hint.setObjectName("Muted")
        self.hint.setWordWrap(True)
        detail_layout.addWidget(self.hint)
        self.tree = QTreeWidget()
        self.tree.setAccessibleName("Academic workspace hierarchy")
        self.tree.setHeaderLabels(["Academic structure", "Dates / status"])
        self.tree.setColumnWidth(0, 270)
        self.tree.currentItemChanged.connect(self.update_actions)
        detail_layout.addWidget(self.tree)
        buttons = QGridLayout()
        self.add_buttons = {}
        for index, (kind, name) in enumerate(LABELS.items()):
            control = QPushButton("Add " + name.lower())
            control.clicked.connect(lambda checked=False, target=kind: self.add(target))
            buttons.addWidget(control, index // 2, index % 2)
            self.add_buttons[kind] = control
        detail_layout.addLayout(buttons)
        actions = QHBoxLayout()
        self.edit_button = QPushButton("&Edit")
        self.edit_button.clicked.connect(self.edit)
        self.archive_button = QPushButton("&Archive")
        self.archive_button.clicked.connect(self.archive)
        self.select_button = QPushButton("Set &active period")
        self.select_button.clicked.connect(self.select)
        for control in (self.edit_button, self.archive_button, self.select_button):
            actions.addWidget(control)
        actions.addStretch()
        detail_layout.addLayout(actions)
        self.add_buttons["course"].setObjectName("Primary")
        self.update_actions()

    def create_year(self):
        dialog=YearDialog(self)
        def saved(_,error):
            if error:
                dialog.error.setText(error)
                dialog.open()
            else:
                dialog.deleteLater()
        dialog.accepted.connect(
            lambda:self.write_requested.emit(create_workspace,dialog.values(),saved)
        )
        dialog.rejected.connect(dialog.deleteLater)
        dialog.open()

    def add_subject(self):
        if self.active is None:
            self.create_year()
            return
        self.open_editor("subject",Record(0,"",self.active,False),simple=True)

    def year_selection(self,current,_):
        self.use_year.setEnabled(bool(current and current.data(0,Qt.ItemDataRole.UserRole)!=self.active))

    def activate_year(self,item,_column):
        key=item.data(0,Qt.ItemDataRole.UserRole)
        if key!=self.active:
            self.write_requested.emit(select_semester,(key,),None)

    def switch_year(self):
        item=self.years.currentItem()
        if item:
            self.activate_year(item,0)

    def open_subject(self,item,_column):
        self.subject_requested.emit(item.data(0,Qt.ItemDataRole.UserRole))

    def open_selected_subject(self):
        item=self.subjects.currentItem()
        if item:
            self.open_subject(item,0)

    def current(self):
        item = self.tree.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else (None, None)

    def update_actions(self, *_):
        kind, record = self.current()
        self.hint.setText({
            None:"Add a programme to begin, or select an entry to continue setting it up.",
            "course":"Add an academic year under this programme.",
            "academic_year":"Add a teaching period such as a semester or quarter.",
            "semester":"Add subjects to this period or make it active.",
            "subject":"Open Subjects to add a syllabus and track coverage.",
        }[kind])
        for target, button in self.add_buttons.items():
            button.setEnabled(target == "course" or kind == PARENTS[target])
        self.edit_button.setEnabled(record is not None)
        self.archive_button.setEnabled(kind in ("course", "semester", "subject"))
        self.archive_button.setText("&Unarchive" if record and record.archived else "&Archive")
        self.select_button.setEnabled(kind == "semester" and not record.archived)

    def refresh(self, snapshot, selection=None):
        records, active = snapshot
        self.active=active
        courses={entry.id for entry in records["course"] if not entry.archived}
        years={entry.id:entry.name for entry in records["academic_year"] if entry.parent in courses}
        self.years.clear()
        for period in records["semester"]:
            if period.archived or period.parent not in years:
                continue
            parent=years[period.parent]
            title=period.name if parent==period.name else f"{parent} · {period.name}"
            item=QTreeWidgetItem([title+("  ·  Active" if period.id==active else ""),
                                  f"{period.start} – {period.end}"])
            item.setData(0,Qt.ItemDataRole.UserRole,period.id)
            self.years.addTopLevelItem(item)
            if period.id==active:
                self.years.setCurrentItem(item)
        self.year_selection(self.years.currentItem(),None)
        current_subject=self.subjects.currentItem()
        selected_id=current_subject.data(0,Qt.ItemDataRole.UserRole) if current_subject else None
        self.subjects.clear()
        for subject in records["subject"]:
            if subject.parent==active and not subject.archived:
                item=QTreeWidgetItem([subject.name])
                item.setData(0,Qt.ItemDataRole.UserRole,subject.id)
                self.subjects.addTopLevelItem(item)
                if subject.id==selected_id:
                    self.subjects.setCurrentItem(item)
        if self.subjects.currentItem() is None and self.subjects.topLevelItemCount()==1:
            self.subjects.setCurrentItem(self.subjects.topLevelItem(0))
        self.new_subject.setEnabled(active is not None)
        self.subject_hint.setText("Create a workspace to add subjects." if active is None else
            "Add your first subject, then paste its syllabus." if not self.subjects.topLevelItemCount()
            else "Open a subject to paste its syllabus or update coverage.")
        if selection is None:
            kind, record = self.current()
            selection = (kind, record.id) if record else None
        self.tree.clear()
        items = {}
        for kind, members in records.items():
            for record in members:
                status = "Archived" if record.archived else ""
                if kind == "semester" and record.id == active:
                    status = "Active"
                dates = f"{record.start} to {record.end}" if record.start else ""
                item = QTreeWidgetItem([record.name, " · ".join(filter(None, (dates, status)))])
                item.setData(0, Qt.ItemDataRole.UserRole, (kind, record))
                parent = items.get((PARENTS[kind], record.parent))
                if parent is None:
                    self.tree.addTopLevelItem(item)
                else:
                    parent.addChild(item)
                items[kind, record.id] = item
        self.tree.expandAll()
        if selection in items:
            self.tree.setCurrentItem(items[selection])
        self.update_actions()

    def add(self, kind):
        _, parent = self.current()
        today = date.today()
        start = parent.start if kind == "semester" else date(today.year, 1, 1).isoformat()
        end = parent.end if kind == "semester" else date(today.year, 12, 31).isoformat()
        self.open_editor(kind, Record(0, "", None if kind == "course" else parent.id,
                                      False, start, end))

    def edit(self):
        self.open_editor(*self.current())

    def open_editor(self, kind, record, *, simple=False):
        dialog = RecordDialog(kind, record, self, simple=simple)
        def accepted():
            try:
                value = dialog.value()
            except ValueError as error:
                dialog.error.setText(str(error))
                dialog.open()
                return
            def complete(result, error):
                if error:
                    dialog.error.setText(error)
                    dialog.open()
                else:
                    dialog.deleteLater()
            self.write_requested.emit(save_record, (kind, value), complete)
        dialog.accepted.connect(accepted)
        dialog.rejected.connect(dialog.deleteLater)
        dialog.open()

    def archive(self):
        kind, record = self.current()
        self.write_requested.emit(archive_record, (kind, record.id, not record.archived), None)

    def select(self):
        _, record = self.current()
        self.write_requested.emit(select_semester, (record.id,), None)
