"""Shared presentation for structured pages and their contextual actions."""

from PySide6.QtCore import QEvent, QItemSelectionModel, QObject, QSize, QTimer, Qt
from PySide6.QtWidgets import (
    QBoxLayout, QFrame, QHeaderView, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)


def label(text="", style="Muted"):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    widget.setObjectName(style)
    return widget


def button(text, callback=None, *, primary=False):
    widget = QPushButton(text)
    if primary:
        widget.setObjectName("Primary")
    if callback:
        widget.clicked.connect(callback)
    return widget


def actions_menu(parent, items, title="More actions"):
    control = button(title)
    menu = QMenu(control)
    actions = []
    for text, callback in items:
        action = menu.addAction(text)
        action.triggered.connect(callback)
        actions.append(action)
    control.setMenu(menu)
    return control, actions


def panel(title=""):
    frame = QFrame()
    frame.setObjectName("Panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(14, 12, 14, 12)
    layout.setSpacing(8)
    if title:
        layout.addWidget(label(title, "SectionTitle"))
    return frame, layout


def prepare_table(tree, headers, widths, *, hierarchy=False, minimum=175):
    tree.setHeaderLabels(headers)
    tree.setRootIsDecorated(hierarchy)
    tree.setUniformRowHeights(True)
    tree.setAlternatingRowColors(True)
    tree.setMinimumHeight(minimum)
    header = tree.header()
    header.setStretchLastSection(False)
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    for index, width in enumerate(widths, start=1):
        tree.setColumnWidth(index, width)
    return tree


class ResponsiveSplit(QFrame):
    """Keep details next to a list at wide sizes and below it at compact sizes."""

    def __init__(self, main, detail, *, minimum_width=815):
        super().__init__()
        self.minimum_width = minimum_width
        self.detail = detail
        self.columns = QBoxLayout(QBoxLayout.Direction.TopToBottom, self)
        self.columns.setContentsMargins(0, 0, 0, 0)
        self.columns.setSpacing(12)
        self.columns.addWidget(main, 1)
        self.columns.addWidget(detail)
        self.detail.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

    def resizeEvent(self, event):
        self.columns.setDirection(QBoxLayout.Direction.LeftToRight
                                  if event.size().width() >= self.minimum_width
                                  else QBoxLayout.Direction.TopToBottom)
        wide = self.columns.direction() == QBoxLayout.Direction.LeftToRight
        self.detail.setMaximumWidth(320 if wide else 16_777_215)
        self.detail.setMinimumWidth(245 if wide else 0)
        super().resizeEvent(event)


def install_row_actions(tree, menu, is_row, edit):
    """Use the pointer row for mouse actions and the focused row for shortcuts."""
    def show(position):
        item = tree.itemAt(position)
        if item is not None and is_row(item):
            if item.isSelected():
                tree.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
            else:
                tree.setCurrentItem(item)
            menu.popup(tree.viewport().mapToGlobal(position))

    def show_current():
        item = tree.currentItem()
        if item is not None and is_row(item):
            tree.scrollToItem(item)
            show(tree.visualItemRect(item).center())

    tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    tree.customContextMenuRequested.connect(show)
    class RowKeys(QObject):
        def eventFilter(self, watched, event):
            if event.type() != QEvent.Type.KeyPress:
                return False
            item = tree.currentItem()
            if item is None or not is_row(item):
                return False
            if event.key() == Qt.Key.Key_F2:
                edit()
                return True
            if event.key() == Qt.Key.Key_Menu or (
                event.key() == Qt.Key.Key_F10 and event.modifiers() == Qt.KeyboardModifier.ShiftModifier
            ):
                show_current()
                return True
            return False

    tree.row_keys = RowKeys(tree)
    tree.installEventFilter(tree.row_keys)
    tree.viewport().installEventFilter(tree.row_keys)


class SubjectCards(QListWidget):
    def __init__(self, activate):
        super().__init__()
        self.setObjectName("SubjectCards")
        self.resize_timer = QTimer(self, singleShot=True, interval=16)
        self.resize_timer.timeout.connect(self.fit)
        self.setViewMode(self.ViewMode.IconMode)
        self.setMovement(self.Movement.Static)
        self.setResizeMode(self.ResizeMode.Adjust)
        self.setWrapping(True)
        self.setWordWrap(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.itemClicked.connect(activate)
        self.itemActivated.connect(activate)

    def add_card(self, key, title, caption="", meter=None):
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, key)
        item.setData(Qt.ItemDataRole.UserRole + 1, title)
        item.setToolTip(title)
        item.setData(Qt.ItemDataRole.AccessibleTextRole, f"{title}: {caption}" if caption else title)
        card = QWidget()
        card.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        content = QVBoxLayout(card)
        content.setContentsMargins(9, 3, 9, 3)
        content.setSpacing(2)
        content.addWidget(label(title, "SectionTitle"))
        if caption:
            content.addWidget(label(caption))
        if meter is not None:
            content.addWidget(meter)
        self.addItem(item)
        self.setItemWidget(item, card)
        return item

    def filter_names(self, text):
        terms = text.casefold().split()
        visible = 0
        for index in range(self.count()):
            item = self.item(index)
            name = item.data(Qt.ItemDataRole.UserRole + 1).casefold()
            match = all(term in name for term in terms)
            item.setHidden(not match)
            visible += match
        if self.currentItem() is not None and self.currentItem().isHidden():
            self.setCurrentItem(None)
        self.fit()
        return visible

    def fit(self):
        self.resize_timer.stop()
        width = max(1, self.viewport().width() - 2)
        columns = max(1, width // 255)
        cell_width = width // columns
        card_width = max(1, cell_width - 8)
        visible = [self.item(i) for i in range(self.count()) if not self.item(i).isHidden()]
        # Use the same card height across the grid, including space for
        # wrapped subject names, larger fonts, and the optional coverage bar.
        height = max((self.itemWidget(item).layout().heightForWidth(card_width - 4) + 8
                      for item in visible), default=0)
        height = max(80, height)
        grid = QSize(cell_width, height + 8)
        if self.gridSize() != grid:
            self.setGridSize(grid)
        hint = QSize(card_width, height)
        for item in visible:
            if item.sizeHint() != hint:
                item.setSizeHint(hint)
        rows = (len(visible) + columns - 1) // columns
        self.setFixedHeight((height + 8) * rows + 4)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width() and not self.resize_timer.isActive():
            self.resize_timer.start()
