"""Left-hand navigation for the AcademicOS workspace."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)


from .panels import actions_menu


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
    new_workspace = Signal()
    rename_workspace = Signal()
    backup_requested = Signal()

    def __init__(self,parent=None):
        super().__init__(parent)
        self.setAccessibleName("AcademicOS navigation")
        self.entries=[]
        self.extra_items=[]
        self.by_widget={}
        self.compact=False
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

        self.list=QListWidget()
        self.list.setObjectName("NavigationList")
        self.list.setAccessibleName("Pages")
        self.list.setIconSize(QSize(20,20))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.currentItemChanged.connect(self._navigate)
        self.period_label=QLabel("Academic year")
        self.period_label.setObjectName("SidebarLabel")
        self.year_heading = QHBoxLayout()
        self.year_heading.addWidget(self.period_label, 1)
        rail.addLayout(self.year_heading)
        self.period=QComboBox()
        self.period.setAccessibleName("Active workspace")
        self.period.setMinimumContentsLength(1)
        self.period.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.period.activated.connect(self._select_period)
        self.rail = rail
        self.year_controls = QWidget()
        self.year_row = year_row = QHBoxLayout(self.year_controls)
        year_row.setContentsMargins(0, 0, 0, 0)
        year_row.setSpacing(4)
        year_row.addWidget(self.period, 1)
        options, self.workspace_actions = actions_menu(self, (
            ("New workspace…", self.new_workspace.emit),
            ("Rename workspace…", self.rename_workspace.emit),
            ("Backup and restore…", self.backup_requested.emit),
        ), "⋯")
        options.setObjectName("WorkspaceMenu")
        options.setAccessibleName("Workspace options")
        options.setToolTip("Workspace options")
        options.setFixedWidth(38)
        self.workspace_menu = options
        self.year_heading.addWidget(options)
        rail.addWidget(self.year_controls)
        rail.addWidget(self.list,1)
        outer.addWidget(self.sidebar)

        main=QVBoxLayout()
        main.setContentsMargins(0,0,0,0)
        main.setSpacing(0)
        header=QHBoxLayout()
        header.setContentsMargins(24,18,24,0)
        self.page_title=QLabel()
        self.page_title.setObjectName("PageTitle")
        header.addWidget(self.page_title,1)
        self.header = header
        main.addLayout(header)
        main.addWidget(self.stack,1)
        outer.addLayout(main,1)
        self.stack.currentChanged.connect(self._page_changed)
        self.set_periods([],None)

    def _page_changed(self,index):
        self.page_title.setText(self.entries[index][2])
        self.currentChanged.emit(index)

    def add_page(self,widget,title,key,group,description="",*,extra=False):
        item=QListWidgetItem(nav_icon(key,"#799a93"),title)
        item.setData(Qt.ItemDataRole.UserRole,len(self.entries))
        item.setData(Qt.ItemDataRole.AccessibleTextRole,title)
        item.setToolTip(title)
        item.setSizeHint(QSize(20,38))
        self.entries.append((widget,item,title))
        if extra:
            self.extra_items.append(item)
        else:
            self.list.addItem(item)
        self.by_widget[widget]=item

        canvas=QWidget()
        layout=QVBoxLayout(canvas)
        layout.setContentsMargins(24,12,24,20)
        layout.setSpacing(12)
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
            self.period.addItem("Choose a workspace" if periods else "No workspace yet", None)
        for name,key in periods:
            self.period.addItem(name,key)
        index=self.period.findData(active)
        self.period.setCurrentIndex(max(0,index))
        self.period.setToolTip(self.period.currentText())
        self.fit_period()
        self.period.setEnabled(bool(periods))
        self.workspace_actions[1].setVisible(active is not None)
        self.period.blockSignals(False)

    def fit_period(self):
        text = self.period.fontMetrics().horizontalAdvance(self.period.currentText())
        self.period.setMinimumWidth(min(235, text + 36) if self.compact else 0)

    def currentIndex(self):
        return self.stack.currentIndex()

    def currentWidget(self):
        return self.widget(self.currentIndex())

    def widget(self,index):
        return self.entries[index][0] if 0<=index<len(self.entries) else None

    def setCurrentIndex(self,index):
        if 0<=index<len(self.entries):
            self.setCurrentWidget(self.entries[index][0])

    def setCurrentWidget(self,widget):
        item=self.by_widget[widget]
        if item in self.extra_items:
            self.list.setCurrentRow(-1)
            self.stack.setCurrentIndex(item.data(Qt.ItemDataRole.UserRole))
        else:
            self.list.setCurrentItem(item)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        compact=event.size().width()<830
        if compact==self.compact:
            return
        self.compact=compact
        self.sidebar.setFixedWidth(72 if compact else 218)
        self.brand.setVisible(not compact)
        self.period_label.setVisible(not compact)
        if compact:
            self.year_row.addWidget(self.workspace_menu)
            self.header.addWidget(self.year_controls)
            self.period.setMaximumWidth(235)
        else:
            self.year_heading.addWidget(self.workspace_menu)
            self.rail.insertWidget(self.rail.indexOf(self.list), self.year_controls)
            self.period.setMaximumWidth(16777215)
        self.fit_period()
        self.year_controls.show()
        for _,item,title in self.entries:
            item.setText("" if compact else title)
