"""Weekly class agenda, attendance marks and calendar export."""

from datetime import date, datetime, timedelta
from time import time

from PySide6.QtCore import QDate, Qt, QTime, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFormLayout,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QTimeEdit,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.revisions import calendar_zone
from ..application.timetable import mark_attendance, save_rule, set_exception, set_threshold
from .panels import ResponsiveSplit, actions_menu, button, label, panel, prepare_table

WEEKDAYS=("Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday")
MARKS={None:"Unknown","present":"Present","absent":"Absent","excused":"Excused"}


def qdate(value):
    return QDate.fromString(str(value),"yyyy-MM-dd")


def minutes(field):
    value=field.time()
    return value.hour()*60+value.minute()


class ClassDialog(QDialog):
    def __init__(self,subjects,row,parent):
        super().__init__(parent)
        row=row or {}
        self.key=row.get("id")
        self.subjects={subject["id"]:subject for subject in subjects}
        self.setWindowTitle("Edit weekly class" if row else "Add weekly class")
        form=QFormLayout(self)
        self.subject=QComboBox()
        for subject in subjects:
            self.subject.addItem(subject["name"],subject["id"])
        if row:
            self.subject.setCurrentIndex(self.subject.findData(row["subject"]))
        self.title=QLineEdit(row.get("title",""))
        self.location=QLineEdit(row.get("location") or "")
        self.weekday=QComboBox()
        self.weekday.addItems(WEEKDAYS)
        self.weekday.setCurrentIndex(row.get("weekday",1)-1)
        self.start=QTimeEdit(QTime(*divmod(row.get("start_min",540),60)))
        self.end=QTimeEdit(QTime(*divmod(row.get("end_min",600)%1440,60)))
        self.first=QDateEdit()
        self.last=QDateEdit()
        self.first.setCalendarPopup(True)
        self.last.setCalendarPopup(True)
        self.subject.currentIndexChanged.connect(self.reset_dates)
        self.reset_dates()
        if row:
            self.first.setDate(qdate(row["from_date"]))
            self.last.setDate(qdate(row["to_date"]))
        for label,widget in (("&Subject",self.subject),("Class &title",self.title),("&Location",self.location),
                             ("&Weekday",self.weekday),("&Start",self.start),("&End",self.end),
                             ("First &date",self.first),("Last d&ate",self.last)):
            form.addRow(label,widget)
        self.error=QLabel()
        self.error.setWordWrap(True)
        form.addRow(self.error)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def reset_dates(self):
        subject=self.subjects[self.subject.currentData()]
        self.first.setDate(qdate(subject["from_date"]))
        self.last.setDate(qdate(subject["to_date"]))

    def values(self):
        return (self.key,self.subject.currentData(),self.title.text(),self.location.text(),
                self.weekday.currentIndex()+1,minutes(self.start),minutes(self.end) or 1440,
                self.first.date().toString("yyyy-MM-dd"),self.last.date().toString("yyyy-MM-dd"))


class ExportDialog(QDialog):
    def __init__(self,first,parent):
        super().__init__(parent)
        self.setWindowTitle("Preview calendar export")
        form=QFormLayout(self)
        self.first=QDateEdit(qdate(first))
        self.last=QDateEdit(qdate(first+timedelta(days=6)))
        self.first.setCalendarPopup(True)
        self.last.setCalendarPopup(True)
        form.addRow("From",self.first)
        form.addRow("Through",self.last)
        self.types={}
        for key,label in (("classes","Classes"),("exams","Exams"),("coursework","Coursework deadlines"),
                          ("study","Planned study")):
            option=QCheckBox(label)
            option.setChecked(key in ("classes","exams"))
            self.types[key]=option
            form.addRow(option)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self):
        return (date.fromisoformat(self.first.date().toString("yyyy-MM-dd")),
                date.fromisoformat(self.last.date().toString("yyyy-MM-dd")),
                {key for key,option in self.types.items() if option.isChecked()})


class TimetablePage(QWidget):
    load_requested=Signal(object,object)
    write_requested=Signal(object,object,object)
    export_requested=Signal(object,object,object,object)

    def __init__(self):
        super().__init__()
        self.semester=None
        self.subjects=[]
        self.rules={}
        today=datetime.now(calendar_zone()).date()
        self.week=today-timedelta(days=today.weekday())
        layout=QVBoxLayout(self)
        toolbar=QHBoxLayout()
        self.period=label("", "SectionTitle")
        toolbar.addWidget(self.period,1)
        self.export_button=button("Export &calendar",self.export)
        self.add_button=button("Add weekly &class",lambda:self.edit(None),primary=True)
        toolbar.addWidget(self.export_button)
        toolbar.addWidget(self.add_button)
        layout.addLayout(toolbar)

        week,week_layout=panel("Weekly meetings")
        navigation=QHBoxLayout()
        navigation.addWidget(button("Previous",lambda:self.move_week(-7)))
        navigation.addWidget(button("This week",self.reset_week))
        navigation.addWidget(button("Next",lambda:self.move_week(7)))
        navigation.addStretch()
        week_layout.addLayout(navigation)
        self.tree=prepare_table(QTreeWidget(),["Class","Date","Time","Room","Status"],[99,88,90,92])
        self.tree.setAccessibleName("Weekly class meetings")
        week_layout.addWidget(self.tree,1)
        self.empty=label("No classes scheduled this week.")
        week_layout.addWidget(self.empty)

        details,detail_layout=panel("Selected class")
        self.title=label("Select a class","DetailTitle")
        self.detail=label("Choose a meeting to mark attendance or change its schedule.")
        self.mark_value=QComboBox()
        self.mark_value.setAccessibleName("Attendance mark")
        for key,title in MARKS.items():
            self.mark_value.addItem(title,key)
        self.mark_button=button("Save &attendance",self.mark,primary=True)
        self.mark_value.currentIndexChanged.connect(self.update_mark_button)
        self.more,self.actions=actions_menu(self,(
            ("Edit weekly class",self.edit_selected),
            ("Move this meeting",self.move_occurrence),
            ("Cancel this meeting",lambda:self.change_occurrence("cancel")),
            ("Restore this meeting",lambda:self.change_occurrence("reset")),
        ))
        for control in (self.title,self.detail,self.mark_value,self.mark_button,self.more):
            detail_layout.addWidget(control)
        detail_layout.addStretch()
        layout.addWidget(ResponsiveSplit(week,details),1)

        attendance,attendance_layout=panel("Attendance by subject")
        self.attendance=prepare_table(QTreeWidget(),["Subject","Present / recorded","Excused","Unknown"],
                                      [180,82,82],minimum=132)
        self.attendance.setAccessibleName("Attendance by subject")
        self.attendance.setMaximumHeight(170)
        self.threshold_button=button("Set attendance threshold",self.threshold)
        attendance_layout.addWidget(self.attendance)
        attendance_layout.addWidget(self.threshold_button,0,Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(attendance)
        self.tree.currentItemChanged.connect(self.update_buttons)
        self.attendance.currentItemChanged.connect(self.update_buttons)
        self.update_buttons()

    def selected(self):
        item=self.tree.currentItem()
        return item.data(0,Qt.ItemDataRole.UserRole) if item else None

    def update_buttons(self,*_):
        meeting=self.selected()
        self.add_button.setEnabled(bool(self.subjects))
        self.threshold_button.setEnabled(self.attendance.currentItem() is not None)
        self.export_button.setEnabled(self.semester is not None)
        self.more.setEnabled(meeting is not None)
        markable=bool(meeting and not meeting.cancelled and meeting.end<=time())
        self.mark_value.setEnabled(markable)
        if meeting:
            self.title.setText(meeting.title)
            location=f" · {meeting.location}" if meeting.location else ""
            date_text=meeting.day.strftime("%a %d %b")
            state="Cancelled" if meeting.cancelled else "Available after class ends" if not markable else ""
            self.detail.setText(f"{meeting.subject_name} · {date_text}{location}"+(f"\n{state}" if state else ""))
            self.mark_value.setCurrentIndex(self.mark_value.findData(meeting.mark))
        else:
            self.title.setText("Select a class")
            self.detail.setText("Choose a meeting to mark attendance or change its schedule.")
        self.update_mark_button()

    def update_mark_button(self,*_):
        meeting=self.selected()
        self.mark_button.setEnabled(bool(
            meeting and self.mark_value.isEnabled() and self.mark_value.currentData()!=meeting.mark
        ))

    def reset_week(self):
        today=datetime.now(calendar_zone()).date()
        self.week=today-timedelta(days=today.weekday())
        self.load()

    def load(self):
        self.load_requested.emit(self.week,self.week+timedelta(days=6))

    def move_week(self,days):
        self.week+=timedelta(days=days)
        self.load()

    def refresh(self,data):
        self.semester,self.subjects,rules,meetings,totals=data
        self.rules={row["id"]:row for row in rules}
        selected=self.selected()
        self.tree.clear()
        self.attendance.clear()
        self.empty.setVisible(not meetings)
        self.period.setText(self.week.strftime("%d %b")+" – "+(self.week+timedelta(days=6)).strftime("%d %b"))
        zone=calendar_zone()
        for meeting in meetings:
            begin=datetime.fromtimestamp(meeting.start,zone).strftime("%H:%M")
            end=datetime.fromtimestamp(meeting.end,zone).strftime("%H:%M")
            status="Cancelled" if meeting.cancelled else MARKS[meeting.mark]
            name=meeting.title+" · "+meeting.subject_name
            if meeting.day!=meeting.original:
                name+=" (moved)"
            item=QTreeWidgetItem([name,meeting.day.strftime("%a %d %b"),f"{begin}–{end}",
                                  meeting.location,status])
            item.setData(0,Qt.ItemDataRole.UserRole,meeting)
            self.tree.addTopLevelItem(item)
            if selected and (selected.rule,selected.original)==(meeting.rule,meeting.original):
                self.tree.setCurrentItem(item)
        for subject in self.subjects:
            values=totals.get(subject["id"],dict.fromkeys(("present","absent","excused","unknown"),0))
            past=values["present"]+values["absent"]
            fraction=f"{values['present']} / {past}" if past else "Unknown"
            if past:
                percent=100*values["present"]/past
                fraction+=f" · {percent:.0f}%"
                if subject["attendance_threshold"] is not None and percent<subject["attendance_threshold"]:
                    fraction+=f" · Below {subject['attendance_threshold']}%"
            item=QTreeWidgetItem([subject["name"],fraction,str(values["excused"]),str(values["unknown"])])
            item.setData(0,Qt.ItemDataRole.UserRole,subject)
            self.attendance.addTopLevelItem(item)
        self.update_buttons()

    def edit_selected(self):
        meeting=self.selected()
        if meeting is not None:
            self.edit(self.rules[meeting.rule])

    def edit(self,row):
        dialog=ClassDialog(self.subjects,row,self)
        def accepted():
            def saved(_,error):
                if error:
                    dialog.error.setText(error)
                    dialog.open()
                else:
                    dialog.deleteLater()
            self.write_requested.emit(save_rule,dialog.values(),saved)
        dialog.accepted.connect(accepted)
        dialog.rejected.connect(dialog.deleteLater)
        dialog.open()

    def change_occurrence(self,kind):
        meeting=self.selected()
        if meeting is not None:
            self.write_requested.emit(set_exception,(meeting.rule,meeting.original.isoformat(),kind),None)

    def move_occurrence(self):
        meeting=self.selected()
        if meeting is None:
            return
        dialog=QDialog(self)
        dialog.setWindowTitle("Move class occurrence")
        form=QFormLayout(dialog)
        day=QDateEdit(qdate(meeting.day))
        day.setCalendarPopup(True)
        start=QTimeEdit(QTime(*divmod(self.rules[meeting.rule]["start_min"],60)))
        end=QTimeEdit(QTime(*divmod(self.rules[meeting.rule]["end_min"]%1440,60)))
        form.addRow("Replacement date",day)
        form.addRow("Start",start)
        form.addRow("End",end)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        form.addRow(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            self.write_requested.emit(set_exception,(meeting.rule,meeting.original.isoformat(),"move",
                day.date().toString("yyyy-MM-dd"),minutes(start),minutes(end) or 1440),None)

    def mark(self):
        meeting=self.selected()
        if meeting is None:
            return
        self.write_requested.emit(mark_attendance,(
            meeting.rule,meeting.original.isoformat(),self.mark_value.currentData(),
        ),None)

    def threshold(self):
        subject=self.attendance.currentItem().data(0,Qt.ItemDataRole.UserRole)
        current=subject["attendance_threshold"]
        value,ok=QInputDialog.getInt(self,"Attendance threshold","Percentage (−1 to disable)",
                                      current if current is not None else -1,-1,100)
        if ok:
            self.write_requested.emit(set_threshold,(subject["id"],None if value<0 else value),None)

    def export(self):
        dialog=ExportDialog(self.week,self)
        if dialog.exec()==QDialog.DialogCode.Accepted:
            first,last,types=dialog.values()
            self.export_requested.emit(self.semester,first,last,types)
