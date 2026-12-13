"""Transactional desktop settings with live previews."""

from copy import deepcopy
from dataclasses import asdict

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
    QFileDialog, QFontComboBox, QFormLayout, QHBoxLayout, QInputDialog, QKeySequenceEdit,
    QMenu, QListWidget, QMessageBox, QPushButton, QScrollArea, QSpinBox, QTabWidget,
    QVBoxLayout, QWidget,
)

from .preferences import (CHOICES, COLOR_NAMES, DASHBOARD, NUMBER_OPTIONS, OMARCHY, PRESETS,
                          SHORTCUTS, SYSTEM, Preferences, import_theme, theme_name, write_json)
from .theme import colors_for


LABELS = {"font_size": "Font size (pt)", "font_weight": "Font weight", "radius": "Corner radius",
          "border_width": "Border thickness", "spacing": "Page spacing", "padding": "Button padding",
          "icon_size": "Navigation icon size", "animation": "Animation duration (%)",
          "sidebar_width": "Expanded sidebar width", "buttons": "Buttons", "cards": "Cards",
          "window": "Window mode", "sidebar": "Sidebar", "density": "Interface density"}


class SettingsDialog(QDialog):
    preview = Signal(object)
    sections = ("Appearance", "Themes", "Layout customization", "Keyboard shortcuts")

    def __init__(self, parent, preferences, path, section="Appearance"):
        super().__init__(parent)
        self.original = deepcopy(preferences)
        self.draft = deepcopy(preferences)
        self.path = path
        self.setWindowTitle("AcademicOS settings")
        self.resize(640, 530)
        self.timer = QTimer(self, singleShot=True, interval=65)
        self.timer.timeout.connect(lambda: self.preview.emit(self.draft))
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.fill()
        self.tabs.setCurrentIndex(self.sections.index(section) if section in self.sections else 0)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        reset = buttons.addButton("Restore defaults", QDialogButtonBox.ButtonRole.ResetRole)
        reset.clicked.connect(self.restore_defaults)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def set_value(self, key, value):
        setattr(self.draft, key, value)
        self.timer.start()

    def row(self, form, label, field, reset=None):
        if reset is None:
            form.addRow(label, field)
            return
        box = QHBoxLayout()
        box.addWidget(field, 1)
        button = QPushButton("↺")
        button.setToolTip("Reset " + label.lower())
        button.setAccessibleName(button.toolTip())
        button.clicked.connect(reset)
        box.addWidget(button)
        form.addRow(label, box)
        field.setAccessibleName(label)

    def reset(self, key):
        self.set_value(key, getattr(Preferences(), key))
        self.fill()

    def fill(self):
        index = self.tabs.currentIndex()
        position = self.tabs.currentWidget().verticalScrollBar().value() if index >= 0 else 0
        while self.tabs.count():
            widget = self.tabs.widget(0)
            self.tabs.removeTab(0)
            widget.deleteLater()
        forms = []
        for title in self.sections:
            widget = QWidget()
            form = QFormLayout(widget)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setWidget(widget)
            self.tabs.addTab(area, title)
            forms.append(form)
        appearance, themes, layout, shortcuts = forms
        self.tabs.setCurrentIndex(max(0, index))
        font = QFontComboBox()
        font.setCurrentFont(QFont(self.draft.font_family))
        font.currentFontChanged.connect(lambda value: self.set_value("font_family", value.family()))
        self.row(appearance, "Font family", font, lambda: self.reset("font_family"))
        for key in ("font_size", "font_weight", "density", "radius", "border_width", "padding", "buttons",
                    "cards", "animation", "sidebar", "sidebar_width", "icon_size", "spacing", "window"):
            if key in CHOICES:
                field = QComboBox()
                field.addItems(CHOICES[key])
                field.setCurrentText(getattr(self.draft, key))
                field.currentTextChanged.connect(lambda value, key=key: self.set_value(key, value))
            else:
                _, low, high = NUMBER_OPTIONS[key]
                field = QSpinBox()
                field.setRange(low, high)
                field.setValue(getattr(self.draft, key))
                if key == "animation":
                    field.setSpecialValueText("Off")
                    field.setSingleStep(10)
                if key == "font_weight":
                    field.setSingleStep(50)
                field.valueChanged.connect(lambda value, key=key: self.set_value(key, value))
            self.row(layout if key in ("sidebar", "sidebar_width", "icon_size", "spacing", "window")
                     else appearance, LABELS[key], field, lambda key=key: self.reset(key))
        self.theme_box = theme = QComboBox()
        theme.addItems([SYSTEM, OMARCHY, *PRESETS, *self.draft.custom])
        theme.setCurrentText(self.draft.theme)
        theme.textActivated.connect(self.select_theme)
        self.row(themes, "Palette", theme, lambda: self.select_theme(SYSTEM))
        manage = QPushButton("Manage themes…")
        menu = QMenu(manage)
        menu.addAction("Save as new theme…", self.copy_theme)
        self.update_action = menu.addAction("Update saved theme", self.update_theme)
        self.update_action.setEnabled(self.draft.theme in self.draft.custom)
        menu.addSeparator()
        menu.addAction("Import theme…", self.load_theme)
        menu.addAction("Export palette…", self.export_theme)
        menu.addAction("Browse Base16 collection ↗", lambda: QDesktopServices.openUrl(
            QUrl("https://github.com/tinted-theming/schemes")))
        manage.setMenu(menu)
        themes.addRow("", manage)
        self.swatches = {}
        for key, label in COLOR_NAMES.items():
            self.swatches[key] = field = QPushButton()
            field.clicked.connect(lambda checked=False, k=key: self.pick_color(k))
            self.row(themes, label, field, lambda k=key: self.reset_color(k))
        self.refresh_colors()
        tools = QCheckBox("Show Study Plan and FocusForge on Study Tasks")
        tools.setChecked(self.draft.study_tools)
        tools.toggled.connect(lambda value: self.set_value("study_tools", value))
        self.row(layout, "Study tools", tools, lambda: self.reset("study_tools"))
        self.order = QListWidget()
        self.order.setAccessibleName("Study Tasks sections")
        for key in self.draft.dashboard:
            self.order.addItem(DASHBOARD[key])
            item = self.order.item(self.order.count()-1)
            item.setData(Qt.ItemDataRole.UserRole, key)
            if key != "checklist":
                item.setCheckState(Qt.CheckState.Unchecked if key in self.draft.hidden else Qt.CheckState.Checked)
        self.order.setCurrentRow(0)
        self.order.itemChanged.connect(self.dashboard_changed)
        layout.addRow("Study Tasks sections", self.order)
        moves = QHBoxLayout()
        for text, offset in (("Move up", -1), ("Move down", 1)):
            button = QPushButton(text)
            button.clicked.connect(lambda checked=False, delta=offset: self.move_section(delta))
            moves.addWidget(button)
        reset_order = QPushButton("Reset sections")
        reset_order.clicked.connect(self.reset_dashboard)
        moves.addWidget(reset_order)
        layout.addRow(moves)
        for key, (label, default) in SHORTCUTS.items():
            edit = QKeySequenceEdit(QKeySequence(self.draft.shortcuts.get(key, default)))
            edit.keySequenceChanged.connect(lambda seq, k=key: self.draft.shortcuts.update(
                {k: seq.toString(QKeySequence.SequenceFormat.PortableText)}))
            self.row(shortcuts, label, edit, lambda k=key: self.reset_shortcut(k))

        if position:
            scroll = self.tabs.currentWidget().verticalScrollBar()
            QTimer.singleShot(0, scroll, lambda: scroll.setValue(position))

    def move_section(self, offset):
        row = self.order.currentRow()
        if 0 <= row + offset < self.order.count():
            self.order.insertItem(row + offset, self.order.takeItem(row))
            self.order.setCurrentRow(row + offset)
            self.dashboard_changed()

    def dashboard_changed(self):
        items = [self.order.item(i) for i in range(self.order.count())]
        self.draft.dashboard = [i.data(Qt.ItemDataRole.UserRole) for i in items]
        self.draft.hidden = [k for k, i in zip(self.draft.dashboard, items)
                             if k != "checklist" and i.checkState() == Qt.CheckState.Unchecked]
        self.timer.start()

    def reset_dashboard(self):
        self.draft.dashboard = list(DASHBOARD)
        self.draft.hidden.clear()
        self.fill()
        self.timer.start()

    def reset_shortcut(self, key):
        self.draft.shortcuts.pop(key, None)
        self.fill()

    def restore_defaults(self):
        self.draft = Preferences(custom=self.draft.custom)
        self.fill()
        self.timer.start()

    def refresh_colors(self):
        colors = colors_for(QApplication.instance(), self.draft)
        for key, field in self.swatches.items():
            if field.text() == colors[key]:
                continue
            field.setText(colors[key])
            swatch = QPixmap(18, 18)
            swatch.fill(QColor(colors[key]))
            field.setIcon(QIcon(swatch))

    def select_theme(self, name):
        self.draft.theme = name
        self.draft.overrides.clear()
        if self.theme_box.findText(name) < 0:
            self.theme_box.addItem(name)
        self.theme_box.setCurrentText(name)
        self.update_action.setEnabled(name in self.draft.custom)
        self.refresh_colors()
        self.timer.start()

    def pick_color(self, key):
        color = QColorDialog.getColor(QColor(colors_for(QApplication.instance(), self.draft)[key]), self, COLOR_NAMES[key])
        if color.isValid():
            self.draft.overrides[key] = color.name()
            self.refresh_colors()
            self.timer.start()

    def reset_color(self, key):
        self.draft.overrides.pop(key, None)
        self.refresh_colors()
        self.timer.start()

    def add_theme(self, name, colors):
        name = theme_name(name)
        if name in {*PRESETS, SYSTEM, OMARCHY, *self.draft.custom}:
            raise ValueError("A theme already uses that name.")
        self.draft.custom[name] = colors
        self.select_theme(name)

    def copy_theme(self):
        name, ok = QInputDialog.getText(self, "Save as new theme", "Theme name")
        if ok:
            try:
                self.add_theme(name, colors_for(QApplication.instance(), self.draft))
            except ValueError as error:
                QMessageBox.warning(self, "Theme name", str(error))

    def update_theme(self):
        name = self.draft.theme
        self.draft.custom[name] = colors_for(QApplication.instance(), self.draft)
        self.select_theme(name)

    def load_theme(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import theme", "", "Themes (*.json *.yaml *.yml)")
        if path:
            try:
                name, colors = import_theme(path)
                if name in {*PRESETS, SYSTEM, OMARCHY, *self.draft.custom}:
                    name, ok = QInputDialog.getText(self, "Import theme", "Save imported theme as", text=name[:55]+" copy")
                    if not ok:
                        return
                self.add_theme(name, colors)
            except (ValueError, OSError, RecursionError) as error:
                QMessageBox.warning(self, "Could not import theme", str(error))

    def export_theme(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export palette", "theme.json", "AcademicOS theme (*.json)")
        if path:
            try:
                write_json(path, {"format": "academicos-theme", "version": 1, "name": self.draft.theme,
                                  "colors": colors_for(QApplication.instance(), self.draft)})
            except OSError as error:
                QMessageBox.warning(self, "Could not export theme", str(error))

    def save(self):
        sequences = [self.draft.shortcuts.get(key, default) for key, (_, default) in SHORTCUTS.items()]
        used = [value for value in sequences if value]
        if len(used) != len(set(used)):
            QMessageBox.warning(self, "Keyboard shortcuts", "Assign a different shortcut to each action.")
            return
        try:
            write_json(self.path, asdict(self.draft))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Could not save settings", str(error))
            return
        self.timer.stop()
        self.preview.emit(self.draft)
        self.accept()

    def reject(self):
        self.timer.stop()
        self.preview.emit(self.original)
        super().reject()
