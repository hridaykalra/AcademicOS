"""Left-hand navigation for the AcademicOS workspace."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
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
    "search": (((12,12),(17,17)),),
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
    elif key=="search":
        painter.drawEllipse(QRectF(3.5,3.5,10.5,10.5))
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

        self.search=QPushButton("  Find a page")
        self.search.setObjectName("QuickOpen")
        self.search.setAccessibleName("Find a page")
        self.search.setIcon(nav_icon("search","#7b9995"))
        self.search.setToolTip("Find a page (Ctrl+K)")
        self.search.clicked.connect(self.find_page)
        rail.addWidget(self.search)

        self.list=QListWidget()
        self.list.setObjectName("NavigationList")
        self.list.setAccessibleName("Pages")
        self.list.setIconSize(QSize(20,20))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.currentItemChanged.connect(self._navigate)
        rail.addWidget(self.list,1)

        self.period_label=QLabel("Active teaching period")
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
        self.shortcut=QShortcut(QKeySequence("Ctrl+K"),self)
        self.shortcut.activated.connect(self.find_page)

    def add_page(self,widget,title,key,group,description="",keywords=""):
        if group!=self.group:
            heading=QListWidgetItem(group.upper())
            heading.setFlags(Qt.ItemFlag.NoItemFlags)
            heading.setSizeHint(QSize(12,26))
            heading.setData(Qt.ItemDataRole.ForegroundRole,self.palette().placeholderText().color())
            self.list.addItem(heading)
            self.sections.append(heading)
            self.group=group
        item=QListWidgetItem(nav_icon(key,"#799a93"),title)
        item.setData(Qt.ItemDataRole.UserRole,len(self.entries))
        item.setToolTip(title)
        item.setSizeHint(QSize(20,34))
        self.list.addItem(item)
        self.entries.append((widget,item,title,keywords))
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
            self.period.addItem("Choose a period",None)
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
        self.list.setCurrentItem(self.by_widget[widget])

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
        self.search.setText("" if compact else "  Find a page")
        for header in self.sections:
            header.setHidden(compact)
        for _,item,title,_ in self.entries:
            item.setText("" if compact else title)
            item.setData(Qt.ItemDataRole.AccessibleTextRole,title)

    def find_page(self):
        if not self.isEnabled():
            return
        dialog=QDialog(self)
        dialog.setWindowTitle("Find a page")
        dialog.resize(420,370)
        layout=QVBoxLayout(dialog)
        search=QLineEdit()
        search.setAccessibleName("Search pages")
        search.setPlaceholderText("Search pages…")
        layout.addWidget(search)
        matches=QListWidget()
        matches.setAccessibleName("Matching pages")
        layout.addWidget(matches)

        def search_changed(query):
            matches.clear()
            for index,(_,item,title,keywords) in enumerate(self.entries):
                if all(word in (title+" "+keywords).casefold() for word in query.casefold().split()):
                    match=QListWidgetItem(item.icon(),title)
                    match.setData(Qt.ItemDataRole.UserRole,index)
                    matches.addItem(match)
            if matches.count():
                matches.setCurrentRow(0)

        def open_page(item):
            if item:
                dialog.accept()
                self.setCurrentIndex(item.data(Qt.ItemDataRole.UserRole))

        def move_selection(step):
            if matches.count():
                matches.setCurrentRow((matches.currentRow()+step)%matches.count())

        for key,step in (("Down",1),("Up",-1)):
            arrow=QShortcut(QKeySequence(key),search)
            arrow.setContext(Qt.ShortcutContext.WidgetShortcut)
            arrow.activated.connect(lambda step=step:move_selection(step))
        search_changed("")
        search.textChanged.connect(search_changed)
        search.returnPressed.connect(lambda:open_page(matches.currentItem()))
        matches.itemActivated.connect(open_page)
        search.setFocus()
        dialog.exec()
