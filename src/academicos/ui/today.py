"""The daily dashboard and its next study action."""

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.revisions import calendar_zone
from .coursework import deadline_label
from .plans import stamp


def text(value="",name=""):
    label=QLabel(value)
    label.setObjectName(name)
    label.setWordWrap(True)
    return label


class TodayPage(QWidget):
    open_workspace=Signal()
    add_subject=Signal()
    paste_syllabus=Signal()
    open_plan=Signal()
    open_coursework=Signal()
    start_block=Signal(object)
    start_review=Signal(object)
    add_task=Signal()
    complete_task=Signal(int)

    def __init__(self):
        super().__init__()
        self.block=None
        self.has_period=False
        self.has_subjects=False
        self.has_outline=False
        layout=QVBoxLayout(self)
        layout.setContentsMargins(3,0,3,0)
        layout.setSpacing(16)
        layout.addWidget(text(datetime.now(calendar_zone()).strftime("%A, %d %B"),"DateLabel"))
        layout.addWidget(text("Today","TodayTitle"))
        self.summary=text("Loading your workspace…","Muted")
        layout.addWidget(self.summary)

        hero=QFrame()
        hero.setObjectName("StudyHero")
        actions=QHBoxLayout(hero)
        actions.setContentsMargins(20,17,20,18)
        information=QVBoxLayout()
        information.setSpacing(5)
        self.hero_label=text("NEXT ACTION","HeroLabel")
        self.hero_title=text("Your next study session","HeroTitle")
        self.hero_detail=text("","HeroDetail")
        for label in (self.hero_label,self.hero_title,self.hero_detail):
            information.addWidget(label)
        actions.addLayout(information,1)
        self.primary=QPushButton("Open workspace")
        self.primary.setObjectName("Primary")
        self.primary.clicked.connect(self.primary_action)
        actions.addWidget(self.primary,0,Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(hero)

        self.columns=QGridLayout()
        self.columns.setSpacing(12)
        self.revision_list=self.make_list("Revision queue",["Topic","Due","Evidence"])
        self.revision_list.itemActivated.connect(self.review)
        self.due_coursework=self.make_list("To-dos",["To-do","Due"])
        self.due_coursework.itemActivated.connect(lambda *_:self.open_coursework.emit())
        self.review_button=QPushButton("Start review")
        self.review_button.setObjectName("Subtle")
        self.review_button.setEnabled(False)
        self.review_button.clicked.connect(self.review_selected)
        self.revisions=self.section("Revision queue",self.revision_list,self.review_button)
        self.add_task_button=QPushButton("Add to-do")
        self.add_task_button.setObjectName("Subtle")
        self.add_task_button.clicked.connect(self.add_task.emit)
        self.coursework=self.section("To-dos",self.due_coursework,self.add_task_button)
        self.due_coursework.itemChanged.connect(self.mark_task)
        layout.addLayout(self.columns,1)
        self.wide=None
        self.arrange(False)

    @staticmethod
    def section(title,table,action):
        frame=QFrame()
        frame.setObjectName("Panel")
        layout=QVBoxLayout(frame)
        layout.setContentsMargins(12,10,12,12)
        layout.setSpacing(9)
        header=QHBoxLayout()
        header.addWidget(text(title,"SectionTitle"),1)
        header.addWidget(action)
        layout.addLayout(header)
        layout.addWidget(table,1)
        return frame

    @staticmethod
    def make_list(name,headers):
        table=QTreeWidget()
        table.setAccessibleName(name)
        table.setHeaderLabels(headers)
        table.setRootIsDecorated(False)
        table.setUniformRowHeights(True)
        table.setMinimumHeight(154)
        table.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        table.header().setStretchLastSection(False)
        table.header().setSectionResizeMode(1,QHeaderView.ResizeMode.Fixed)
        table.setColumnWidth(1,100)
        if len(headers)>2:
            table.setColumnWidth(2,170)
        return table

    def arrange(self,wide):
        if self.wide==wide:
            return
        self.wide=wide
        self.columns.removeWidget(self.revisions)
        self.columns.removeWidget(self.coursework)
        self.columns.addWidget(self.revisions,0,0)
        self.columns.addWidget(self.coursework,0 if wide else 1,1 if wide else 0)
        self.columns.setColumnStretch(0,3)
        self.columns.setColumnStretch(1,2 if wide else 0)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.arrange(event.size().width()>=820)

    def primary_action(self):
        if self.block:
            self.start_block.emit(self.block)
        elif not self.has_period:
            self.open_workspace.emit()
        elif not self.has_subjects:
            self.add_subject.emit()
        elif not self.has_outline:
            self.paste_syllabus.emit()
        else:
            self.open_plan.emit()

    def review(self,item,_column):
        row=item.data(0,Qt.ItemDataRole.UserRole)
        if row:
            self.start_review.emit(row)

    def review_selected(self):
        selected=self.revision_list.currentItem()
        if selected and selected.data(0,Qt.ItemDataRole.UserRole):
            self.review(selected,0)
        else:
            for index in range(self.revision_list.topLevelItemCount()):
                item=self.revision_list.topLevelItem(index)
                if item.data(0,Qt.ItemDataRole.UserRole):
                    self.review(item,0)
                    return

    def mark_task(self,item,column):
        key=item.data(0,Qt.ItemDataRole.UserRole)
        if column==0 and key is not None and item.checkState(0)==Qt.CheckState.Checked:
            self.complete_task.emit(key)

    def reset_task(self,key):
        for index in range(self.due_coursework.topLevelItemCount()):
            item=self.due_coursework.topLevelItem(index)
            if item.data(0,Qt.ItemDataRole.UserRole)==key:
                item.setCheckState(0,Qt.CheckState.Unchecked)
                break

    def refresh(self,workspace,revisions,block,coursework,coverage=(0,0)):
        self.block=block
        records,active=workspace
        period=next((item for item in records["semester"] if item.id==active),None)
        self.has_period=period is not None
        count=sum(subject.parent==active and not subject.archived for subject in records["subject"])
        self.has_subjects=count>0
        covered,total=coverage
        self.has_outline=total>0
        if period:
            progress=f"  ·  {covered} of {total} topics covered" if total else ""
            self.summary.setText(f"{period.name}  ·  {count} active subject{'s' if count!=1 else ''}{progress}")
        else:
            self.summary.setText("Set up a teaching period to bring your classes and study plans together.")
        if block:
            self.hero_label.setText("NEXT STUDY SESSION")
            self.hero_title.setText(block["title"] or block["subject_name"])
            length=(block["end_utc"]-block["start_utc"])//60
            self.hero_detail.setText(f"{block['subject_name']}  ·  {stamp(block['start_utc'])}  ·  {length} min")
            self.primary.setText("Start study")
        elif period and not self.has_subjects:
            self.hero_label.setText("NEXT STEP")
            self.hero_title.setText("Add your first subject")
            self.hero_detail.setText("Each subject gets a syllabus and its own PDF folder.")
            self.primary.setText("Add subject")
        elif period and not self.has_outline:
            self.hero_label.setText("NEXT STEP")
            self.hero_title.setText("Paste your syllabus")
            self.hero_detail.setText("Start with one unit and its topics.")
            self.primary.setText("Paste syllabus unit")
        elif period:
            self.hero_label.setText("STUDY PLAN")
            self.hero_title.setText("Set up your next study block")
            self.hero_detail.setText("Add study hours and build a plan around your subjects and exams.")
            self.primary.setText("Open study plan")
        else:
            self.hero_label.setText("GET STARTED")
            self.hero_title.setText("Create your academic workspace")
            self.hero_detail.setText("Create a workspace for the year, then add subjects and paste their syllabi.")
            self.primary.setText("Set up workspace")
        self.add_task_button.setEnabled(bool(period))
        today=datetime.now(calendar_zone()).date().isoformat()
        self.due_coursework.clear()
        for row in coursework:
            item=QTreeWidgetItem([f"{row['title']} · {row['subject_name']}",
                                  "Today" if row["due_date"]==today else deadline_label(row)])
            item.setData(0,Qt.ItemDataRole.UserRole,row["id"])
            item.setCheckState(0,Qt.CheckState.Unchecked)
            self.due_coursework.addTopLevelItem(item)
        if not coursework:
            self.due_coursework.addTopLevelItem(QTreeWidgetItem(["No open to-dos"]))
        self.revision_list.clear()
        self.review_button.setEnabled(False)
        for row,reasons in revisions:
            due=row["due_date"]
            label="Overdue" if due<today else "Today" if due==today else due
            item=QTreeWidgetItem([f"{row['title']} · {row['name']}",label,
                                  " · ".join([row["reason"],*reasons])])
            if due<=today:
                item.setData(0,Qt.ItemDataRole.UserRole,row)
                item.setToolTip(0,"Activate to start a review session")
                self.review_button.setEnabled(True)
            self.revision_list.addTopLevelItem(item)
        if not revisions:
            self.revision_list.addTopLevelItem(QTreeWidgetItem(["No reviews scheduled"]))
