"""Palette and shared visual language for the desktop app."""

from weakref import WeakSet

from shiboken6 import isValid

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QWidget
from PySide6.QtGui import QColor, QFont, QPalette

from .preferences import OMARCHY, PRESETS, Preferences, omarchy_colors, omarchy_theme_file


class WindowStyles(QObject):
    """Update visible page roots now and hidden ones when they next appear."""

    def __init__(self, app):
        super().__init__(app)
        self.roots = WeakSet()
        self.sheet = None
        self.base_sheet = None
        app.installEventFilter(self)

    def refresh(self, sheet):
        if self.base_sheet is None:
            self.base_sheet = sheet
            self.parent().setStyleSheet(sheet)
        if sheet != self.sheet:
            self.sheet = sheet
            for root in tuple(self.roots):
                if not isValid(root):
                    self.roots.discard(root)
                elif root.isVisible():
                    self.apply(root)

    def apply(self, root):
        # Most popups already inherit the current page stylesheet.
        inherited = self.base_sheet
        ancestor = root.parentWidget()
        while ancestor is not None:
            if ancestor in self.roots and ancestor.styleSheet():
                inherited = ancestor.styleSheet()
                break
            ancestor = ancestor.parentWidget()
        local = "" if inherited == self.sheet else self.sheet
        if root.styleSheet() != local:
            root.setStyleSheet(local)

    def eventFilter(self, widget, event):
        if event.type() == QEvent.Type.Show and isinstance(widget, QWidget):
            if widget.property("themeRoot") or (
                widget.isWindow() and not widget.property("themeContainer")
            ):
                self.roots.add(widget)
                self.apply(widget)
        return False


def luminance(color):
    rgb = QColor(color).getRgbF()[:3]
    return sum(weight * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)
               for weight, v in zip((.2126, .7152, .0722), rgb))


def blend(a, b, fraction):
    return QColor(*(round(x + (y - x) * fraction) for x, y in
                    zip(QColor(a).getRgb()[:3], QColor(b).getRgb()[:3]))).name()


def readable(text, surface):
    level = luminance(surface)
    target = "#000000" if level > .179 else "#ffffff"
    for step in range(21):
        candidate = blend(text, target, step / 20)
        other = luminance(candidate)
        if (max(level, other) + .05) / (min(level, other) + .05) >= 4.5:
            return candidate
    return target


def colors_for(app, prefs):
    light = app.styleHints().colorScheme() == Qt.ColorScheme.Light
    selected = prefs.custom.get(prefs.theme, PRESETS.get(prefs.theme, {}))
    if prefs.theme == OMARCHY:
        selected = omarchy_colors(omarchy_theme_file())
    if "base" in selected:
        light = luminance(selected["base"]) > .179
    colors = PRESETS["AcademicOS Light" if light else "AcademicOS Dark"].copy()
    if selected and "hero" not in selected:
        colors["hero"] = blend(selected.get("base", colors["base"]), selected.get("accent", colors["accent"]), .15)
    colors.update(selected)
    colors.update(prefs.overrides)
    return colors


def apply_theme(app, settings=None):
    settings = settings or Preferences()
    if not app.property("academicFusion"):
        app.setStyle("Fusion")
        app.setProperty("academicFusion", True)
    font = QFont(settings.font_family, settings.font_size)
    font.setWeight(QFont.Weight(settings.font_weight))
    if app.property("academicFont") != font.toString():
        app.setFont(font)
        app.setProperty("academicFont", font.toString())
    colors = colors_for(app, settings)
    base, sidebar, panel, control, border = (colors[k] for k in ("base", "sidebar", "panel", "control", "border"))
    ink = readable(colors["ink"], base)
    mute = readable(colors["mute"], base)
    accent = readable(colors["accent"], base)
    selection = blend(sidebar, accent, .18)
    hero = colors["hero"]
    hero_border = blend(hero, accent, .24)
    hero_ink = readable(ink, hero)
    on_accent = readable("#ffffff", accent)
    app.setProperty("syllabusMarker", colors["marker"])
    app.setProperty("markerInk", readable("#292416", colors["marker"]))
    density = {"Compact": -2, "Comfortable": 0, "Spacious": 3}[settings.density]
    pad = settings.padding
    radius = settings.radius
    edge = settings.border_width
    card = base if settings.cards == "Plain" else panel
    button = control if settings.buttons == "Filled" else base
    palette=app.palette()
    for role,value in (
        (QPalette.ColorRole.Window,base),(QPalette.ColorRole.Base,panel),
        (QPalette.ColorRole.AlternateBase,control),(QPalette.ColorRole.Button,control),
        (QPalette.ColorRole.WindowText,ink),(QPalette.ColorRole.Text,ink),
        (QPalette.ColorRole.ButtonText,ink),(QPalette.ColorRole.PlaceholderText,mute),
        (QPalette.ColorRole.Highlight,accent),(QPalette.ColorRole.HighlightedText,on_accent),
    ):
        for group in (QPalette.ColorGroup.Active,QPalette.ColorGroup.Inactive):
            palette.setColor(group,role,QColor(value))
    for role in (QPalette.ColorRole.WindowText,QPalette.ColorRole.Text,QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled,role,QColor(mute))
    if app.palette() != palette:
        app.setPalette(palette)
    stylesheet = f"""
        QFrame#Sidebar {{ background: {sidebar}; border-right: 1px solid {border}; }}
        QPushButton#BrandName {{ text-align: left; background: transparent; border: none; font-size: {17 * settings.font_size // 10}px; font-weight: 700; padding-left: 3px; }}
        QLabel#SidebarLabel, QLabel#Muted {{ color: {mute}; }}
        QLabel#PageTitle {{ font-size: {27 * settings.font_size // 10}px; font-weight: 700; }}
        QLabel#TodayTitle {{ font-size: {45 * settings.font_size // 10}px; font-weight: 750; }}
        QLabel#DateLabel {{ color: {accent}; font-size: {12 * settings.font_size // 10}px; font-weight: 650; }}
        QLabel#SectionTitle {{ font-size: {16 * settings.font_size // 10}px; font-weight: 700; }}
        QLabel#DetailTitle {{ font-size: {19 * settings.font_size // 10}px; font-weight: 700; }}
        QLabel#MetricValue {{ font-size: {25 * settings.font_size // 10}px; font-weight: 700; color: {ink}; }}
        QProgressBar {{ background: {control}; border: none; border-radius: 2px; }}
        QProgressBar::chunk {{ background: {accent}; border-radius: 2px; }}
        QMenu {{ background: {panel}; border: 1px solid {border}; padding: 4px; }}
        QMenu::item {{ padding: 6px 22px 6px 8px; }}
        QMenu::item:selected {{ background: {selection}; }}
        QFrame#StudyHero {{ background: {hero}; border: 1px solid {hero_border}; border-radius: {radius}px; }}
        QLabel#HeroLabel {{ color: {accent}; font-size: {11 * settings.font_size // 10}px; font-weight: 700; }}
        QLabel#HeroTitle {{ color: {hero_ink}; font-size: {23 * settings.font_size // 10}px; font-weight: 700; }}
        QLabel#FocusClock {{ color: {hero_ink}; font-size: {38 * settings.font_size // 10}px; font-weight: 700; }}
        QLabel#HeroDetail {{ color: {hero_ink}; }}
        QFrame#Panel {{ background: {card}; border: {edge if settings.cards == "Outlined" else 0}px solid {border}; border-radius: {radius}px; }}
        QScrollArea#PageScroll {{ border: none; }}
        QListWidget#FolderGrid {{ background: {panel}; border: none; }}
        QListWidget#FolderGrid::item {{ background: {control}; border: 1px solid {border};
            border-radius: {radius}px; margin: 4px; padding: 6px; }}
        QListWidget#FolderGrid::item:selected {{ background: {selection}; color: {ink};
            border-color: {accent}; }}
        QListWidget#SubjectCards {{ background: {panel}; border: none; }}
        QListWidget#SubjectCards::item {{ background: {control}; border: 1px solid {border};
            border-radius: {radius}px; margin: 2px 0; }}
        QListWidget#SubjectCards::item:hover {{ border-color: {mute}; }}
        QListWidget#SubjectCards::item:selected {{ background: {selection}; border-color: {accent}; }}
        QListWidget#SubjectCards::item:focus {{ border-color: {accent}; }}
        QListWidget#NavigationList {{ background: {sidebar}; border: none; outline: none; }}
        QListWidget#NavigationList::item {{ color: {mute}; padding-left: 7px;
            margin: 1px 0; border: 1px solid transparent; border-radius: {radius}px; }}
        QListWidget#NavigationList::item:hover:enabled {{ color: {ink}; background: {control}; }}
        QListWidget#NavigationList::item:selected {{ color: {ink}; background: {selection};
            border-left: 3px solid {accent}; padding-left: 5px; }}
        QListWidget#NavigationList::item:disabled {{ color: {mute}; font-size: {10 * settings.font_size // 10}px; }}
        QListWidget#NavigationList::item:focus {{ border-color: {accent}; }}
        QPushButton {{ background: {button}; color: {readable(ink, button)}; border: {0 if settings.buttons == "Flat" else edge}px solid {border}; border-radius: {radius}px;
            padding: {max(2,pad-4+density)}px {pad}px; min-height: 16px; }}
        QPushButton:hover:enabled {{ background: {selection}; color: {readable(ink, selection)}; border-color: {mute}; }}
        QPushButton:focus {{ border-color: {accent}; }}
        QPushButton:disabled {{ color: {mute}; background: {base}; }}
        QPushButton#Primary {{ background: {accent}; color: {on_accent};
            border: 1px solid {accent}; padding: 9px 16px; font-weight: 700; }}
        QPushButton#Primary:hover:enabled {{ background: {selection}; color: {ink}; }}
        QPushButton#Primary:disabled {{ background: {base}; color: {mute}; border-color: {border}; }}
        QPushButton#Primary:focus {{ border: 2px solid {ink}; padding: 8px 15px; }}
        QPushButton#WorkspaceMenu {{ padding: 3px; font-size: {18 * settings.font_size // 10}px; }}
        QPushButton#WorkspaceMenu::menu-indicator {{ image: none; width: 0; }}
        QPushButton#Subtle {{ background: transparent; border-color: transparent; color: {accent}; }}
        QPushButton#Subtle:focus {{ border-color: {accent}; }}
        QLineEdit, QComboBox, QDateEdit, QTimeEdit, QDateTimeEdit, QSpinBox, QPlainTextEdit {{
            background: {panel}; border: 1px solid {border}; border-radius: {radius}px; padding: 4px 7px; }}
        QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QTimeEdit:focus, QPlainTextEdit:focus {{ border-color: {accent}; }}
        QScrollBar:vertical {{ background: {base}; width: 11px; }}
        QScrollBar::handle:vertical {{ background: {border}; min-height: 28px; border-radius: 4px; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QTreeWidget {{ background: {panel}; border: 1px solid {border}; border-radius: {radius}px; }}
        QTreeWidget:focus {{ border-color: {accent}; }}
        QTreeWidget::indicator:unchecked {{ border: 1px solid {mute}; border-radius: 3px; }}
        QTreeWidget::item:focus {{ outline: 1px solid {accent}; }}
        QTreeWidget::item {{ padding: 4px 3px; }}
        QTreeWidget::item:selected {{ background: {selection}; color: {ink}; }}
        QHeaderView::section {{ background: {control}; color: {mute}; border: none;
            border-bottom: 1px solid {border}; padding: 7px 8px; }}
        QTabWidget::pane {{ border: 1px solid {border}; border-radius: {radius}px; }}
        QTabBar::tab {{ background: {base}; color: {mute}; padding: 7px 11px;
            border-bottom: 2px solid transparent; }}
        QTabBar::tab:selected {{ color: {ink}; border-bottom-color: {accent}; }}
        QTabBar::tab:focus {{ border-bottom-color: {accent}; }}
        QStatusBar {{ background: {sidebar}; color: {mute}; }}
        QPushButton:pressed:enabled {{ background: {selection}; color: {readable(ink, selection)}; }}
        QFrame#Panel QLabel {{ color: {readable(ink, card)}; }}
        QFrame#Panel QLabel#Muted {{ color: {readable(mute, card)}; }}
        QFrame#StudyHero QLabel#Muted {{ color: {readable(mute, hero)}; }}
        QMenu {{ color: {readable(ink, panel)}; }}
        QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTreeWidget {{
            color: {readable(ink, panel)}; }}
        QFrame#Sidebar QLabel, QPushButton#BrandName {{ color: {readable(ink, sidebar)}; }}
        QListWidget#NavigationList::item {{ color: {readable(mute, sidebar)}; }}
        QListWidget#NavigationList::item:selected, QTreeWidget::item:selected, QMenu::item:selected {{
            color: {readable(ink, selection)}; }}
        QPushButton#BrandName:focus {{ border: 1px solid {accent}; }}
        QPushButton#BrandName:hover {{ background: {selection}; color: {readable(ink, selection)}; }}
        QStatusBar::item {{ border: none; }}
    """
    if not hasattr(app, "academic_styles"):
        app.academic_styles = WindowStyles(app)
    app.academic_styles.refresh(stylesheet)
