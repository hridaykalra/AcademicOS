"""Palette and shared visual language for the desktop app."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase, QPalette


def apply_theme(app):
    light=app.styleHints().colorScheme()==Qt.ColorScheme.Light
    app.setStyle("Fusion")
    font=app.font()
    if "Inter" in QFontDatabase.families():
        font.setFamily("Inter")
    font.setPointSizeF(max(10,font.pointSizeF()))
    app.setFont(font)
    if light:
        base, sidebar, panel, control, border = "#f4f6f4","#e9eeeb","#ffffff","#f8faf8","#cbd7d0"
        ink, mute, accent, selection = "#182b27","#516b64","#176a56","#d6ebe1"
        hero, hero_border, hero_ink = "#deeee6","#bed9cc","#183a31"
        on_accent = "#ffffff"
    else:
        base, sidebar, panel, control, border = "#151d1d","#101716","#1a2423","#202b29","#32423e"
        ink, mute, accent, selection = "#edf4ef","#a9bdb5","#a5e0ca","#253b34"
        hero, hero_border, hero_ink = "#233d35","#3b5e51","#e8f4ed"
        on_accent = "#13332a"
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
    app.setPalette(palette)
    app.setStyleSheet(f"""
        QFrame#Sidebar {{ background: {sidebar}; border-right: 1px solid {border}; }}
        QLabel#BrandMark {{ background: #a5e0ca; border-radius: 7px; }}
        QLabel#BrandName {{ font-size: 17px; font-weight: 700; padding-left: 3px; }}
        QLabel#SidebarLabel, QLabel#Muted {{ color: {mute}; }}
        QLabel#PageTitle {{ font-size: 27px; font-weight: 700; }}
        QLabel#TodayTitle {{ font-size: 45px; font-weight: 750; }}
        QLabel#DateLabel {{ color: {accent}; font-size: 12px; font-weight: 650; }}
        QLabel#SectionTitle {{ font-size: 16px; font-weight: 700; }}
        QLabel#DetailTitle {{ font-size: 19px; font-weight: 700; }}
        QLabel#MetricValue {{ font-size: 25px; font-weight: 700; color: {ink}; }}
        QProgressBar {{ background: {control}; border: none; border-radius: 2px; }}
        QProgressBar::chunk {{ background: {accent}; border-radius: 2px; }}
        QMenu {{ background: {panel}; border: 1px solid {border}; padding: 4px; }}
        QMenu::item {{ padding: 6px 22px 6px 8px; }}
        QMenu::item:selected {{ background: {selection}; }}
        QFrame#StudyHero {{ background: {hero}; border: 1px solid {hero_border}; border-radius: 10px; }}
        QLabel#HeroLabel {{ color: {accent}; font-size: 11px; font-weight: 700; }}
        QLabel#HeroTitle {{ color: {hero_ink}; font-size: 23px; font-weight: 700; }}
        QLabel#FocusClock {{ color: {hero_ink}; font-size: 38px; font-weight: 700; }}
        QLabel#HeroDetail {{ color: {hero_ink}; }}
        QFrame#Panel {{ background: {panel}; border: 1px solid {border}; border-radius: 9px; }}
        QScrollArea#PageScroll {{ border: none; }}
        QListWidget#FolderGrid {{ background: {panel}; border: none; }}
        QListWidget#FolderGrid::item {{ background: {control}; border: 1px solid {border};
            border-radius: 7px; margin: 4px; padding: 6px; }}
        QListWidget#FolderGrid::item:selected {{ background: {selection}; color: {ink};
            border-color: {accent}; }}
        QListWidget#SubjectCards {{ background: {panel}; border: none; }}
        QListWidget#SubjectCards::item {{ background: {control}; border: 1px solid {border};
            border-radius: 6px; margin: 2px 0; }}
        QListWidget#SubjectCards::item:hover {{ border-color: {mute}; }}
        QListWidget#SubjectCards::item:selected {{ background: {selection}; border-color: {accent}; }}
        QListWidget#SubjectCards::item:focus {{ border-color: {accent}; }}
        QListWidget#NavigationList {{ background: {sidebar}; border: none; outline: none; }}
        QListWidget#NavigationList::item {{ color: {mute}; padding-left: 7px;
            margin: 1px 0; border: 1px solid transparent; border-radius: 6px; }}
        QListWidget#NavigationList::item:hover:enabled {{ color: {ink}; background: {control}; }}
        QListWidget#NavigationList::item:selected {{ color: {ink}; background: {selection};
            border-left: 3px solid {accent}; padding-left: 5px; }}
        QListWidget#NavigationList::item:disabled {{ color: {mute}; font-size: 10px; }}
        QListWidget#NavigationList::item:focus {{ border-color: {accent}; }}
        QPushButton {{ background: {control}; border: 1px solid {border}; border-radius: 6px;
            padding: 6px 10px; min-height: 16px; }}
        QPushButton:hover:enabled {{ background: {selection}; border-color: {mute}; }}
        QPushButton:focus {{ border-color: {accent}; }}
        QPushButton:disabled {{ color: {mute}; background: {base}; }}
        QPushButton#Primary {{ background: {accent}; color: {on_accent};
            border: 1px solid {accent}; padding: 9px 16px; font-weight: 700; }}
        QPushButton#Primary:hover:enabled {{ background: {selection}; color: {ink}; }}
        QPushButton#Primary:disabled {{ background: {base}; color: {mute}; border-color: {border}; }}
        QPushButton#Primary:focus {{ border: 2px solid {ink}; padding: 8px 15px; }}
        QPushButton#WorkspaceMenu {{ padding: 3px; font-size: 18px; }}
        QPushButton#WorkspaceMenu::menu-indicator {{ image: none; width: 0; }}
        QPushButton#Subtle {{ background: transparent; border-color: transparent; color: {accent}; }}
        QPushButton#Subtle:focus {{ border-color: {accent}; }}
        QLineEdit, QComboBox, QDateEdit, QTimeEdit, QDateTimeEdit, QSpinBox, QPlainTextEdit {{
            background: {panel}; border: 1px solid {border}; border-radius: 5px; padding: 4px 7px; }}
        QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QTimeEdit:focus, QPlainTextEdit:focus {{ border-color: {accent}; }}
        QScrollBar:vertical {{ background: {base}; width: 11px; }}
        QScrollBar::handle:vertical {{ background: {border}; min-height: 28px; border-radius: 4px; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QTreeWidget {{ background: {panel}; border: 1px solid {border}; border-radius: 5px; }}
        QTreeWidget:focus {{ border-color: {accent}; }}
        QTreeWidget::indicator:unchecked {{ border: 1px solid {mute}; border-radius: 3px; }}
        QTreeWidget::item:focus {{ outline: 1px solid {accent}; }}
        QTreeWidget::item {{ padding: 4px 3px; }}
        QTreeWidget::item:selected {{ background: {selection}; color: {ink}; }}
        QHeaderView::section {{ background: {control}; color: {mute}; border: none;
            border-bottom: 1px solid {border}; padding: 7px 8px; }}
        QTabWidget::pane {{ border: 1px solid {border}; border-radius: 5px; }}
        QTabBar::tab {{ background: {base}; color: {mute}; padding: 7px 11px;
            border-bottom: 2px solid transparent; }}
        QTabBar::tab:selected {{ color: {ink}; border-bottom-color: {accent}; }}
        QTabBar::tab:focus {{ border-bottom-color: {accent}; }}
        QStatusBar {{ background: {sidebar}; color: {mute}; }}
        QStatusBar::item {{ border: none; }}
    """)
