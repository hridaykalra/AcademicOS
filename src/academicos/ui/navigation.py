"""Left-hand navigation for the AcademicOS workspace."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu,
    QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)


# Draw the small navigation symbols using the same line weight throughout.
LINES = {
    "today": (((3,9),(10,3),(17,9)),((5,8),(5,17),(15,17),(15,8)),((8,17),(8,12),(12,12),(12,17))),
    "plan": (((4,5),(6,7),(9,3)),((11,5),(17,5)),((4,10),(6,12),(9,8)),((11,10),(17,10)),
             ((4,15),(6,17),(9,13)),((11,15),(17,15))),
    "focus": (((10,6),(10,10),(13,12)),),
    "workspace": (((3,8),(3,17),(17,17),(17,6),(11,6),(9,4),(3,4),(3,8),(17,8)),),
    "subjects": (((3,4),(7,4),(10,6),(13,4),(17,4),(17,15),(13,15),(10,17),(7,15),(3,15),(3,4)),
                 ((10,6),(10,17))),
    "timetable": (((5,3),(5,6)),((15,3),(15,6)),((3,8),(17,8))),
    "coursework": (((5,3),(15,3),(15,17),(5,17),(5,3)),((8,7),(12,7)),((8,10),(12,10)),((8,13),(11,13))),
    "materials": (((6,5),(3,8),(10,16),(17,9),(11,3),(6,8),(9,11),(13,7)),),
    "reports": (((4,4),(4,16),(17,16)),((7,13),(7,9)),((11,13),(11,5)),((15,13),(15,7))),
    "data": (((4,10),(4,16),(16,16),(16,10)),((6,10),(10,14),(14,10)),((10,3),(10,13))),
    "add": (((5,10),(15,10)),((10,5),(10,15))),
}


def nav_icon(key, color, size=20):
    pixmap=QPixmap(size*2,size*2)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter=QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size/20,size/20)
    painter.setPen(QPen(QColor(color),1.45,Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
    if key=="focus":
        painter.drawEllipse(QRectF(3,3,14,14))
    elif key=="timetable":
        painter.drawRoundedRect(QRectF(3,5,14,12),2,2)
    for line in LINES.get(key,()):
        for start,end in zip(line,line[1:]):
            painter.drawLine(QPointF(*start),QPointF(*end))
    painter.end()
    return QIcon(pixmap)


class Navigation(QWidget):
    currentChanged=Signal(int)
    period_changed=Signal(int)

    def __init__(self,parent=None):
        super().__init__(parent)
        self.setAccessibleName("AcademicOS navigation")
        self.entries=[]
        self.sections=[]
        self.extra_items=[]
        self.extras=False
        self.by_widget={}
        self.compact=False
        self.group=None
        self.stack=QStackedWidget()
        outer=QHBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        outer.setSpacing(0)
        self.sidebar=QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(218)
        rail=QVBoxLayout(self.sidebar)
        rail.setContentsMargins(12,16,12,11)
        rail.setSpacing(10)

        brand=QHBoxLayout()
        self.mark=QLabel()
        self.mark.setObjectName("BrandMark")
        self.mark.setFixedSize(32,32)
        self.mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mark.setPixmap(nav_icon("subjects","#092e28").pixmap(20,20))
        brand.addWidget(self.mark)
        self.brand=QLabel("AcademicOS")
        self.brand.setObjectName("BrandName")
        brand.addWidget(self.brand,1)
        rail.addLayout(brand)

        self.add_control=QPushButton("Add")
        self.add_control.setObjectName("SidebarAdd")
        self.add_control.setAccessibleName("Add to AcademicOS")
        self.add_control.setIcon(nav_icon("add","#245748"))
        self.add_control.setIconSize(QSize(16,16))
        self.add_control.setToolTip("Create a workspace, subject, syllabus, PDFs or a to-do")
        self.add_menu=QMenu(self.add_control)
        self.add_control.setMenu(self.add_menu)
        rail.addWidget(self.add_control)

        self.list=QListWidget()
        self.list.setObjectName("NavigationList")
        self.list.setAccessibleName("Pages")
        self.list.setIconSize(QSize(20,20))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.currentItemChanged.connect(self._navigate)
        rail.addWidget(self.list,1)
        self.more=QPushButton("More tools")
        self.more.setObjectName("Subtle")
        self.more.setCheckable(True)
        self.more.setToolTip("Show or hide optional tools")
        self.more.setAccessibleName("More tools")
        self.more.toggled.connect(self.toggle_extras)
        rail.addWidget(self.more)

        self.period_label=QLabel("Active workspace")
        self.period_label.setObjectName("SidebarLabel")
        rail.addWidget(self.period_label)
        self.period=QComboBox()
        self.period.setAccessibleName("Active teaching period")
        self.period.activated.connect(self._select_period)
        rail.addWidget(self.period)
        self.set_periods([],None)
        outer.addWidget(self.sidebar)
        outer.addWidget(self.stack,1)
        self.stack.currentChanged.connect(self.currentChanged)


    def add_page(self,widget,title,key,group,description="",*,extra=False):
        if group!=self.group:
            heading=QListWidgetItem(group.upper())
            heading.setFlags(Qt.ItemFlag.NoItemFlags)
            heading.setSizeHint(QSize(12,26))
            heading.setData(Qt.ItemDataRole.ForegroundRole,self.palette().placeholderText().color())
            self.list.addItem(heading)
            self.sections.append(heading)
            if extra:
                self.extra_items.append(heading)
                heading.setHidden(not self.extras)
            self.group=group
        item=QListWidgetItem(nav_icon(key,"#799a93"),title)
        item.setData(Qt.ItemDataRole.UserRole,len(self.entries))
        item.setToolTip(title)
        item.setSizeHint(QSize(20,34))
        self.list.addItem(item)
        self.entries.append((widget,item,title))
        if extra:
            self.extra_items.append(item)
            item.setHidden(not self.extras)
        self.by_widget[widget]=item

        canvas=QWidget()
        layout=QVBoxLayout(canvas)
        layout.setContentsMargins(24,21,24,20)
        layout.setSpacing(14)
        if description:
            heading=QLabel(title)
            heading.setObjectName("PageTitle")
            detail=QLabel(description)
            detail.setObjectName("Muted")
            detail.setWordWrap(True)
            layout.addWidget(heading)
            layout.addWidget(detail)
        layout.addWidget(widget,1)
        scroll=QScrollArea()
        scroll.setObjectName("PageScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(canvas)
        self.stack.addWidget(scroll)
        if len(self.entries)==1:
            self.list.setCurrentItem(item)

    def _navigate(self,item,_previous):
        if item is not None:
            index=item.data(Qt.ItemDataRole.UserRole)
            if index is not None:
                self.stack.setCurrentIndex(index)

    def _select_period(self,index):
        value=self.period.itemData(index)
        if value is not None:
            self.period_changed.emit(value)

    def set_periods(self,periods,active):
        self.period.blockSignals(True)
        self.period.clear()
        if not periods or active is None:
            self.period.addItem("Choose a workspace",None)
        for name,key in periods:
            self.period.addItem(name,key)
        index=self.period.findData(active)
        self.period.setCurrentIndex(max(0,index))
        self.period.setToolTip(self.period.currentText())
        self.period.setEnabled(bool(periods))
        self.period.blockSignals(False)

    def currentIndex(self):
        return self.stack.currentIndex()

    def currentWidget(self):
        return self.widget(self.currentIndex())

    def widget(self,index):
        return self.entries[index][0] if 0<=index<len(self.entries) else None

    def setCurrentIndex(self,index):
        if 0<=index<len(self.entries):
            self.list.setCurrentItem(self.entries[index][1])

    def setCurrentWidget(self,widget):
        item=self.by_widget[widget]
        if item in self.extra_items and not self.extras:
            self.more.setChecked(True)
        self.list.setCurrentItem(item)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        compact=event.size().width()<860
        if compact==self.compact:
            return
        self.compact=compact
        self.sidebar.setFixedWidth(66 if compact else 218)
        self.brand.setVisible(not compact)
        self.period_label.setVisible(not compact)
        self.period.setVisible(not compact)
        self.add_control.setText("" if compact else "Add")
        self.more.setText("⋯" if compact else "More tools")
        for header in self.sections:
            header.setHidden(compact or (header in self.extra_items and not self.extras))
        for _,item,title in self.entries:
            item.setText("" if compact else title)
            item.setData(Qt.ItemDataRole.AccessibleTextRole,title)

    def toggle_extras(self,visible):
        self.extras=visible
        if not visible and self.list.currentItem() in self.extra_items:
            self.setCurrentIndex(0)
        for item in self.extra_items:
            item.setHidden(not visible or (self.compact and item in self.sections))
