"""Coursework editor for assignments, practicals and deadlines."""

from time import time

from PySide6.QtCore import QDate, Qt, QTime, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFormLayout,
    QGridLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
    QTimeEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.coursework import ACTIVE, archive_coursework, save_coursework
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


class CourseworkPage(QWidget):
    write_requested=Signal(object,object,object)
    material_requested=Signal(object)

    def __init__(self):
        super().__init__()
        self.subjects=[]
        layout=QVBoxLayout(self)
        self.summary=QLabel("Create a subject before adding coursework.")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.tree=QTreeWidget()
        self.tree.setAccessibleName("Assignments and practicals")
        self.tree.setHeaderLabels(["Coursework","Subject","Kind","Deadline","Status"])
        self.tree.setColumnWidth(0,240)
        self.tree.currentItemChanged.connect(self.selection)
        self.tree.itemActivated.connect(lambda *_:self.edit(self.selected()))
        layout.addWidget(self.tree,1)
        self.detail=QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setAccessibleName("Selected coursework and supporting materials")
        self.detail.setMaximumBlockCount(500)
        layout.addWidget(self.detail)
        buttons=QGridLayout()
        self.buttons=[]
        for index,(label,callback) in enumerate((
            ("&Add coursework",lambda:self.edit(None)),
            ("&Edit",lambda:self.edit(self.selected())),
            ("Supporting &materials",self.materials),
            ("&Archive",self.archive),
        )):
            button=QPushButton(label)
            button.clicked.connect(callback)
            buttons.addWidget(button,index//2,index%2)
            self.buttons.append(button)
        layout.addLayout(buttons)
        self.selection()

    def selected(self):
        item=self.tree.currentItem()
        return item.data(0,Qt.ItemDataRole.UserRole) if item else None

    def selection(self,*_):
        row=self.selected()
        self.buttons[0].setEnabled(bool(self.subjects))
        for button in self.buttons[1:]:
            button.setEnabled(row is not None)
        self.detail.setPlainText(("" if row is None else
            (row["detail"] or "")+"\n\nSupporting materials\n"+
            ("\n".join(row["materials"]) or "No materials linked")
        ).strip())

    def refresh(self,data):
        self.subjects,rows=data
        last=self.selected()
        self.tree.clear()
        for row in rows:
            item=QTreeWidgetItem([row["title"],row["subject_name"],row["kind"].capitalize(),
                                   deadline_label(row),STATUS[row["status"]]])
            item.setData(0,Qt.ItemDataRole.UserRole,row)
            self.tree.addTopLevelItem(item)
            if last and last["id"]==row["id"]:
                self.tree.setCurrentItem(item)
        self.summary.setText(f"{len(rows)} assignments and practicals" if self.subjects
                             else "Create a subject in Workspace before adding coursework.")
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
            self.material_requested.emit(row["subject"])

    def archive(self):
        row=self.selected()
        if row and QMessageBox.question(self,"Archive coursework?",
            "This removes the task and its reminders from active views."
        )==QMessageBox.StandardButton.Yes:
            self.write_requested.emit(archive_coursework,(row["id"],),None)
