"""Focus reports with a bar chart and keyboard-accessible data tables."""

from collections import defaultdict
from datetime import date, datetime, timedelta

from PySide6.QtCore import QDate, QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QComboBox, QDateEdit, QGridLayout, QHBoxLayout, QTabWidget,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.revisions import calendar_zone
from .focus import duration
from .plans import stamp
from .panels import button, label, panel


class FocusChart(QWidget):
    def __init__(self):
        super().__init__()
        self.values=[]
        self.setMinimumHeight(138)
        self.setMaximumHeight(180)
        self.setAccessibleName("Focused time chart. The daily table provides the same values.")

    def set_days(self,days,first,last):
        count=(last-first).days+1
        grouped=defaultdict(int)
        for index in range(count):
            day=first+timedelta(days=index)
            key=day.replace(day=1) if count>90 else first+timedelta(days=index//7*7) if count>31 else day
            grouped[key]+=days.get(day,0)
        self.values=list(grouped.items())
        self.update()

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box=self.rect().adjusted(81,14,-16,-27)
        palette=self.palette()
        painter.setPen(palette.mid().color())
        painter.drawLine(box.bottomLeft(),box.bottomRight())
        peak=max((count for _,count in self.values),default=0)
        painter.setPen(palette.text().color())
        if not peak:
            painter.drawText(box,Qt.AlignmentFlag.AlignCenter,"No focused time in this range")
            return
        painter.drawText(10,box.top()+painter.fontMetrics().ascent(),duration(peak))
        painter.drawText(55,box.bottom(),"0")
        width=box.width()/len(self.values)
        spacing=min(10,max(2,width*.16))
        for index,(_,value) in enumerate(self.values):
            height=max(2,box.height()*value/peak) if value else 0
            bar=QRectF(box.left()+index*width+spacing/2,box.bottom()-height,
                       max(1,width-spacing),height)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(palette.highlight())
            if height:
                painter.drawRoundedRect(bar,3,3)
            else:
                painter.fillRect(QRectF(bar.x(),box.bottom()-1,bar.width(),1),palette.mid())
        painter.setPen(palette.text().color())
        painter.drawText(box.left(),box.bottom()+20,self.values[0][0].strftime("%d %b"))
        label=self.values[-1][0].strftime("%d %b")
        painter.drawText(box.right()-painter.fontMetrics().horizontalAdvance(label),box.bottom()+20,label)


class ReportsPage(QWidget):
    requested=Signal(object,object,object,object)

    def __init__(self):
        super().__init__()
        self.subjects=[]
        self.data=None
        layout=QVBoxLayout(self)
        self.period=QComboBox()
        self.period.setAccessibleName("Report teaching period")
        self.subject=QComboBox()
        self.subject.setAccessibleName("Report subject")
        self.period.currentIndexChanged.connect(self.filter_subjects)
        self.preset=QComboBox()
        self.preset.setAccessibleName("Report date range")
        for title,days in (("Last 7 days",7),("Last 30 days",30),("Last 90 days",90),("Custom dates",None)):
            self.preset.addItem(title,days)
        today=datetime.now(calendar_zone()).date()
        self.first=QDateEdit(QDate.fromString(str(today-timedelta(days=6)),"yyyy-MM-dd"))
        self.last=QDateEdit(QDate.fromString(str(today),"yyyy-MM-dd"))
        for field in (self.first,self.last):
            field.setCalendarPopup(True)
            field.setDisplayFormat("dd MMM yyyy")
            field.dateChanged.connect(lambda *_:self.preset.setCurrentIndex(3))
        self.preset.activated.connect(self.set_preset)
        self.preset.currentIndexChanged.connect(self.show_date_fields)

        filters=QGridLayout()
        controls=((self.preset,"Date range"),(self.period,"Teaching period"),(self.subject,"Subject"),
                  (self.first,"From"),(self.last,"Through"))
        self.date_fields=[]
        for index,(control,name) in enumerate(controls):
            title=label(name)
            title.setBuddy(control)
            row,col=divmod(index,3)
            filters.addWidget(title,2*row,col)
            filters.addWidget(control,2*row+1,col)
            filters.setColumnStretch(col,1)
            if index>=3:
                self.date_fields.extend((title,control))
        self.refresh_button=button("&Update report",self.load,primary=True)
        filter_bar=QHBoxLayout()
        filter_bar.addLayout(filters,1)
        filter_bar.addWidget(self.refresh_button,0,Qt.AlignmentFlag.AlignBottom)
        layout.addLayout(filter_bar)
        self.show_date_fields()

        metrics=QHBoxLayout()
        self.metrics=[]
        for title in ("Focused time","Sessions finished","Unfocused time"):
            frame,body=panel()
            body.addWidget(label(title))
            value=label("—","MetricValue")
            body.addWidget(value)
            self.metrics.append(value)
            metrics.addWidget(frame,1)
        layout.addLayout(metrics)
        self.summary=label()
        layout.addWidget(self.summary)
        self.tabs=QTabWidget()
        layout.addWidget(self.tabs,1)
        focus=QWidget()
        content=QVBoxLayout(focus)
        self.chart=FocusChart()
        self.chart_caption=label("Focus over time","SectionTitle")
        content.addWidget(self.chart_caption)
        content.addWidget(self.chart)
        self.days=self.make_table("Daily focus",["Date","Focused time"])
        self.days.itemActivated.connect(self.drill_day)
        content.addWidget(self.days,1)
        self.tabs.addTab(focus,"Daily focus")
        self.distribution=self.table_tab("Subjects and topics",["Subject / topic","Focused time"])
        self.distribution.itemActivated.connect(self.drill_topic)
        self.sessions=self.table_tab("Sessions",["Finished","Subject","Topic","Focus in range","Elapsed","Recall"])
        self.progress=self.table_tab("Progress",["Measure","Count","Planned time","Focused time"])
        self.attendance=self.table_tab("Attendance",["Subject","Present / recorded","Excused","Unknown"])

    @staticmethod
    def make_table(name,columns):
        table=QTreeWidget()
        table.setAccessibleName(name)
        table.setHeaderLabels(columns)
        table.setRootIsDecorated(False)
        table.setUniformRowHeights(True)
        table.setColumnWidth(0,235)
        return table

    def table_tab(self,name,columns):
        table=self.make_table(name,columns)
        self.tabs.addTab(table,name)
        return table

    def options(self,periods,subjects):
        current=self.period.currentData()
        self.subjects=subjects
        self.period.blockSignals(True)
        self.period.clear()
        self.period.addItem("All teaching periods",None)
        for key,name in periods:
            self.period.addItem(name,key)
        self.period.setCurrentIndex(max(0,self.period.findData(current)))
        self.period.blockSignals(False)
        self.filter_subjects()

    def filter_subjects(self,*_):
        selected=self.subject.currentData()
        semester=self.period.currentData()
        self.subject.clear()
        self.subject.addItem("All subjects",None)
        for key,name,period in self.subjects:
            if semester is None or semester==period:
                self.subject.addItem(name,key)
        self.subject.setCurrentIndex(max(0,self.subject.findData(selected)))

    def show_date_fields(self,*_):
        for field in self.date_fields:
            field.setVisible(self.preset.currentData() is None)

    def set_preset(self,index):
        days=self.preset.itemData(index)
        if days is None:
            self.first.setFocus()
            return
        today=QDate.currentDate()
        for field,value in ((self.first,today.addDays(1-days)),(self.last,today)):
            field.blockSignals(True)
            field.setDate(value)
            field.blockSignals(False)
        self.load()

    def load(self,*_):
        first=date.fromisoformat(self.first.date().toString("yyyy-MM-dd"))
        last=date.fromisoformat(self.last.date().toString("yyyy-MM-dd"))
        self.requested.emit(first,last,self.period.currentData(),self.subject.currentData())

    @staticmethod
    def item(columns,key=None):
        row=QTreeWidgetItem(list(columns))
        if key is not None:
            row.setData(0,Qt.ItemDataRole.UserRole,key)
        return row

    def render(self,result,first,last):
        self.data=result
        focus=result["focus"]
        total=sum(focus["days"].values())
        median=focus["median_elapsed"]
        self.metrics[0].setText(duration(total))
        self.metrics[1].setText(str(focus["completed"]))
        self.metrics[2].setText(duration(focus["unfocused"]))
        self.summary.setText(
            f"{focus['interruptions']} interruptions"
            + (f"  ·  Median session {duration(int(median))}" if median is not None else "")
        )
        days=(last-first).days+1
        bucket="Day" if days<=31 else "Week" if days<=90 else "Month"
        self.chart_caption.setText(f"Focused time by {bucket.lower()}")
        self.chart.set_days(focus["days"],first,last)
        self.days.clear()
        self.days.addTopLevelItems([
            self.item([day.strftime("%a %d %b %Y"),duration(focus["days"].get(day,0))],day)
            for day in (first+timedelta(days=offset) for offset in range((last-first).days+1))
        ])
        self.distribution.clear()
        self.distribution.setRootIsDecorated(True)
        keys=defaultdict(list)
        for (subject,_,topic,label),seconds in focus["topics"].items():
            keys[subject].append((topic,label or "Unassigned topic",seconds))
        for (key,name),seconds in sorted(focus["subjects"].items(),key=lambda item:-item[1]):
            subject=self.item([name,duration(seconds)],(key,))
            for topic,label,seconds in sorted(keys[key],key=lambda item:-item[2]):
                subject.addChild(self.item([label,duration(seconds)],(key,topic)))
            self.distribution.addTopLevelItem(subject)
        self.distribution.expandAll()
        self.show_sessions(focus["sessions"])
        self.progress.clear()
        coverage=result["coverage"]
        met,missed=result["reviews"]
        attempts=result["attempts"]
        count=sum(values[0] for values in attempts.values())
        self.progress.addTopLevelItems([
            self.item(["First coverage",str(coverage["first"])]),
            self.item(["Reopened",str(coverage["reopened"])]),
            self.item(["Covered again",str(coverage["again"])]),
            self.item(["Revision cycles met",f"{met} / {met+missed}" if met+missed else "Unavailable"]),
            self.item(["Plan adherence",f"{attempts['fulfilled'][0]} / {count}" if count else "Unavailable"]),
            *[self.item([status.capitalize(),str(total),duration(planned),duration(focused)])
              for status,(total,planned,focused) in attempts.items()],
        ])
        self.attendance.clear()
        for name,c in result["attendance"]:
            denominator=c["present"]+c["absent"]
            recorded=f"{c['present']} / {denominator}" if denominator else "Unknown"
            self.attendance.addTopLevelItem(self.item([name,recorded,str(c["excused"]),str(c["unknown"])]))

    def show_sessions(self,sessions):
        self.sessions.clear()
        zone=calendar_zone()
        self.sessions.addTopLevelItems([
            self.item([stamp(row["session_end"],zone),row["subject_name"],row["topic_name"] or "",
                       duration(row["focus"]),duration(row["session_end"]-row["session_start"]),
                       row["recall"].capitalize() if row["recall"] else ""])
            for row in sessions[:100]
        ])
        if len(sessions)>100:
            self.sessions.addTopLevelItem(self.item(["Most recent 100 sessions shown. Narrow the date range."]))

    def drill_day(self,item,_column):
        if self.data:
            day=item.data(0,Qt.ItemDataRole.UserRole)
            self.show_sessions([row for row in self.data["focus"]["sessions"] if day in row["days"]])
            self.tabs.setCurrentWidget(self.sessions)

    def drill_topic(self,item,_column):
        if self.data:
            key=item.data(0,Qt.ItemDataRole.UserRole)
            self.show_sessions([row for row in self.data["focus"]["sessions"] if row["subject"]==key[0]
                                and (len(key)==1 or row["topic"]==key[1])])
            self.tabs.setCurrentWidget(self.sessions)
