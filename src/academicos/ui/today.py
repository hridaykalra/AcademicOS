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
    open_plan=Signal()
    open_coursework=Signal()
    start_block=Signal(object)
    start_review=Signal(object)

    def __init__(self):
        super().__init__()
        self.block=None
        self.has_period=False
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
        self.due_coursework=self.make_list("Upcoming coursework",["Coursework","Deadline"])
        self.due_coursework.itemActivated.connect(lambda *_:self.open_coursework.emit())
        self.review_button=QPushButton("Start review")
        self.review_button.setObjectName("Subtle")
        self.review_button.setEnabled(False)
        self.review_button.clicked.connect(self.review_selected)
        self.revisions=self.section("Revision queue",self.revision_list,self.review_button)
        open_coursework=QPushButton("Open coursework")
        open_coursework.setObjectName("Subtle")
        open_coursework.clicked.connect(self.open_coursework.emit)
        self.coursework=self.section("Coursework",self.due_coursework,open_coursework)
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
        elif self.has_period:
            self.open_plan.emit()
        else:
            self.open_workspace.emit()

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

    def refresh(self,workspace,revisions,block,coursework):
        self.block=block
        records,active=workspace
        period=next((item for item in records["semester"] if item.id==active),None)
        self.has_period=period is not None
        if period:
            count=sum(subject.parent==active and not subject.archived for subject in records["subject"])
            self.summary.setText(f"{period.name}  ·  {count} active subject{'s' if count!=1 else ''}")
        else:
            self.summary.setText("Set up a teaching period to bring your classes and study plans together.")
        if block:
            self.hero_label.setText("NEXT STUDY SESSION")
            self.hero_title.setText(block["title"] or block["subject_name"])
            length=(block["end_utc"]-block["start_utc"])//60
            self.hero_detail.setText(f"{block['subject_name']}  ·  {stamp(block['start_utc'])}  ·  {length} min")
            self.primary.setText("Start study")
        elif period:
            self.hero_label.setText("STUDY PLAN")
            self.hero_title.setText("Set up your next study block")
            self.hero_detail.setText("Add study hours and build a plan around your subjects and exams.")
            self.primary.setText("Open study plan")
        else:
            self.hero_label.setText("GET STARTED")
            self.hero_title.setText("Create your academic workspace")
            self.hero_detail.setText("Add a programme, academic year, and teaching period to get started.")
            self.primary.setText("Set up workspace")
        self.due_coursework.clear()
        for row in coursework:
            self.due_coursework.addTopLevelItem(QTreeWidgetItem([
                f"{row['title']} · {row['subject_name']}",deadline_label(row),
            ]))
        if not coursework:
            self.due_coursework.addTopLevelItem(QTreeWidgetItem(["No active coursework"]))
        self.revision_list.clear()
        self.review_button.setEnabled(False)
        today=datetime.now(calendar_zone()).date().isoformat()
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
