"""Coursework editor for assignments, practicals and deadlines."""

from time import time

from PySide6.QtCore import QDate, Qt, QTime, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QTimeEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.coursework import ACTIVE, archive_coursework, save_coursework, set_coursework_status
from .panels import ResponsiveSplit, actions_menu, button, label, panel, prepare_table
from .plans import stamp

STATUS = {"open":"Open","in_progress":"In progress","finished":"Finished","submitted":"Submitted"}


class CourseworkDialog(QDialog):
    def __init__(self,row,subjects,parent):
        super().__init__(parent)
        row = row or {}
        self.key=row.get("id")
        self.setWindowTitle("Edit coursework" if row else "Add coursework")
        form=QFormLayout(self)
        self.title=QLineEdit(row.get("title",""))
        self.subject=QComboBox()
        for key,name,semester in subjects:
            self.subject.addItem(f"{name} · {semester}",key)
        self.subject.setCurrentIndex(max(0,self.subject.findData(row.get("subject"))))
        self.kind=QComboBox()
        self.kind.addItem("Assignment","assignment")
        self.kind.addItem("Practical","practical")
        self.kind.setCurrentIndex(self.kind.findData(row.get("kind","assignment")))
        self.status=QComboBox()
        for key,label in STATUS.items():
            self.status.addItem(label,key)
        self.status.setCurrentIndex(self.status.findData(row.get("status","open")))
        self.has_due=QCheckBox("Set a deadline")
        self.has_due.setChecked(row.get("due_date") is not None)
        self.due=QDateEdit(QDate.fromString(row["due_date"],"yyyy-MM-dd") if row.get("due_date")
                           else QDate.currentDate().addDays(1))
        self.due.setCalendarPopup(True)
        self.has_time=QCheckBox("Include time")
        self.has_time.setChecked(row.get("wall_min") is not None)
        self.wall=QTimeEdit(QTime(*divmod(row.get("wall_min") or 0,60)))
        self.reminder=QComboBox()
        for label,value in (("No reminder",None),("At the deadline",0),("15 minutes before",15),
                            ("1 hour before",60),("1 day before",1440),("1 week before",10080)):
            self.reminder.addItem(label,value)
        self.reminder.setCurrentIndex(max(0,self.reminder.findData(row.get("reminder_lead_min"))))
        self.detail=QPlainTextEdit(row.get("detail") or "")
        self.detail.setAccessibleName("Coursework notes")
        for label,widget in (
            ("&Title",self.title),("&Subject",self.subject),("&Kind",self.kind),
            ("St&atus",self.status),("",self.has_due),("Due &date",self.due),("",self.has_time),
            ("Due ti&me",self.wall),("&Reminder",self.reminder),("&Notes",self.detail),
        ):
            form.addRow(label,widget)
        self.has_due.toggled.connect(self.update_deadline)
        self.has_time.toggled.connect(self.update_deadline)
        self.update_deadline()
        self.error=QLabel()
        self.error.setWordWrap(True)
        form.addRow(self.error)
        buttons=QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def update_deadline(self):
        enabled=self.has_due.isChecked()
        self.due.setEnabled(enabled)
        self.reminder.setEnabled(enabled)
        self.has_time.setEnabled(enabled)
        self.wall.setEnabled(enabled and self.has_time.isChecked())

    def values(self):
        clock=self.wall.time()
        dated=self.has_due.isChecked()
        return (self.key,self.subject.currentData(),self.kind.currentData(),self.title.text(),
                self.due.date().toString("yyyy-MM-dd") if dated else None,
                clock.hour()*60+clock.minute() if dated and self.has_time.isChecked() else None,
                self.status.currentData(),self.detail.toPlainText(),
                self.reminder.currentData() if dated else None)


def deadline_label(row):
    if row["due_utc"] is None:
        return "No deadline"
    label=stamp(row["due_utc"]) if row["wall_min"] is not None else row["due_date"]
    return ("Overdue · "+label if row["due_utc"]<=int(time()) and row["status"] in ACTIVE else label)


class TodoDialog(QDialog):
    def __init__(self,subjects,parent):
        super().__init__(parent)
        self.setWindowTitle("Add to-do")
        form=QFormLayout(self)
        self.title=QLineEdit()
        self.title.setPlaceholderText("For example, revise Unit 2")
        self.subject=QComboBox()
        for record in subjects:
            self.subject.addItem(record.name,record.id)
        self.due=QDateEdit(QDate.currentDate())
        self.due.setCalendarPopup(True)
        self.due.setDisplayFormat("dd MMM yyyy")
        form.addRow("&To-do",self.title)
        form.addRow("&Subject",self.subject)
        form.addRow("&Date",self.due)
        self.error=label()
        form.addRow(self.error)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Add to-do")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self):
        return (None,self.subject.currentData(),"assignment",self.title.text(),
                self.due.date().toString("yyyy-MM-dd"),None,"open","",None)


class CourseworkPage(QWidget):
    write_requested=Signal(object,object,object)
    material_requested=Signal(object,object)

    def __init__(self):
        super().__init__()
        self.subjects = []
        self.rows = []
        layout = QVBoxLayout(self)
        toolbar = QHBoxLayout()
        self.filter = QComboBox()
        self.filter.setAccessibleName("Coursework filter")
        for name,key in (("All coursework","all"),("To do","active"),
                         ("Finished or submitted","completed")):
            self.filter.addItem(name,key)
        self.filter.currentIndexChanged.connect(self.render_rows)
        toolbar.addWidget(self.filter)
        toolbar.addStretch()
        self.add_button = button("&Add coursework",lambda:self.edit(None),primary=True)
        toolbar.addWidget(self.add_button)
        layout.addLayout(toolbar)

        overview, overview_layout = panel()
        self.summary = label("Create a subject before adding coursework.", "SectionTitle")
        overview_layout.addWidget(self.summary)
        layout.addWidget(overview)

        work, work_layout = panel("Assignments and practicals")
        self.tree = prepare_table(QTreeWidget(),["Coursework","Subject","Kind","Deadline","Status"],
                                  [110,84,132,100])
        self.tree.setAccessibleName("Assignments and practicals")
        self.tree.currentItemChanged.connect(self.selection)
        self.tree.itemActivated.connect(lambda *_:self.edit(self.selected()))
        work_layout.addWidget(self.tree,1)

        info, info_layout = panel("Selected coursework")
        self.title = label("Select coursework", "DetailTitle")
        self.metadata = label()
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setAccessibleName("Selected coursework and supporting materials")
        self.detail.setMaximumBlockCount(500)
        self.detail.setMaximumHeight(90)
        self.status = QComboBox()
        self.status.setAccessibleName("Coursework status")
        for key,title in STATUS.items():
            self.status.addItem(title,key)
        self.save_status = button("Save &status",self.change_status,primary=True)
        self.status.currentIndexChanged.connect(self.update_status_button)
        self.open_materials = button("Supporting &materials",self.materials)
        self.more,_ = actions_menu(self, (("Edit coursework",lambda:self.edit(self.selected())),
                                          ("Archive coursework",self.archive)))
        for widget in (self.title,self.metadata,self.detail,self.status,
                       self.save_status,self.open_materials,self.more):
            info_layout.addWidget(widget)
        info_layout.addStretch()
        layout.addWidget(ResponsiveSplit(work,info),1)
        self.selection()

    def selected(self):
        item=self.tree.currentItem()
        return item.data(0,Qt.ItemDataRole.UserRole) if item else None

    def selection(self,*_):
        row=self.selected()
        self.add_button.setEnabled(bool(self.subjects))
        for widget in (self.status,self.save_status,self.open_materials,self.more):
            widget.setEnabled(row is not None)
        self.title.setText(row["title"] if row else "Select coursework")
        self.metadata.setText(f"{row['subject_name']} · {deadline_label(row)}" if row else
                              "View the deadline, update status, or open supporting materials.")
        self.detail.setVisible(bool(row and (row["detail"] or row["materials"])))
        if row:
            self.status.setCurrentIndex(self.status.findData(row["status"]))
            self.detail.setPlainText(((row["detail"] or "")+"\n\nSupporting materials\n"+
                ("\n".join(row["materials"]) or "No materials linked")).strip())

        self.update_status_button()

    def update_status_button(self,*_):
        row=self.selected()
        self.save_status.setEnabled(bool(row and self.status.currentData()!=row["status"]))

    def change_status(self):
        row=self.selected()
        if row and self.status.currentData()!=row["status"]:
            self.write_requested.emit(set_coursework_status,(row["id"],self.status.currentData()),None)

    def refresh(self,data):
        self.subjects,self.rows=data
        self.render_rows()

    def render_rows(self,*_):
        last=self.selected()
        mode=self.filter.currentData()
        self.tree.clear()
        for row in self.rows:
            active=row["status"] in ACTIVE
            if (mode=="active" and not active) or (mode=="completed" and active):
                continue
            item=QTreeWidgetItem([row["title"],row["subject_name"],row["kind"].capitalize(),
                                   deadline_label(row),STATUS[row["status"]]])
            item.setData(0,Qt.ItemDataRole.UserRole,row)
            self.tree.addTopLevelItem(item)
            if last and last["id"]==row["id"]:
                self.tree.setCurrentItem(item)
        active=sum(row["status"] in ACTIVE for row in self.rows)
        overdue=sum(row["status"] in ACTIVE and row["due_utc"] is not None
                    and row["due_utc"]<=int(time()) for row in self.rows)
        self.summary.setText(f"{active} to do  ·  {overdue} overdue  ·  {len(self.rows)-active} completed"
                             if self.subjects else "Create a subject in Workspace before adding coursework.")
        self.selection()

    def edit(self,row):
        if not self.subjects:
            return
        dialog=CourseworkDialog(row,self.subjects,self)
        def accepted():
            def saved(_,error):
                if error:
                    dialog.error.setText(error)
                    dialog.open()
                else:
                    dialog.deleteLater()
            self.write_requested.emit(save_coursework,dialog.values(),saved)
        dialog.accepted.connect(accepted)
        dialog.rejected.connect(dialog.deleteLater)
        dialog.open()

    def materials(self):
        row=self.selected()
        if row:
            self.material_requested.emit(row["subject"],row["id"])

    def archive(self):
        row=self.selected()
        if row and QMessageBox.question(self,"Archive coursework?",
            "This removes the task and its reminders from active views."
        )==QMessageBox.StandardButton.Yes:
            self.write_requested.emit(archive_coursework,(row["id"],),None)
