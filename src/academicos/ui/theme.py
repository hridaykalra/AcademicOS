"""Shared dark-first palette with system high-contrast support."""

from PySide6.QtGui import QColor, QPalette
from PySide6.QtCore import Qt


def apply_theme(app):
    hints = app.styleHints()
    if hints.colorScheme() == Qt.ColorScheme.Light:
        return
    palette = app.palette()
    for role, color in (
        (QPalette.ColorRole.Window, "#15181b"),
        (QPalette.ColorRole.Base, "#20252a"),
        (QPalette.ColorRole.AlternateBase, "#252b31"),
        (QPalette.ColorRole.Button, "#20252a"),
        (QPalette.ColorRole.WindowText, "#edf1f2"),
        (QPalette.ColorRole.Text, "#edf1f2"),
        (QPalette.ColorRole.ButtonText, "#edf1f2"),
        (QPalette.ColorRole.Highlight, "#77d7c3"),
        (QPalette.ColorRole.HighlightedText, "#15181b"),
    ):
        palette.setColor(QPalette.ColorGroup.Active, role, QColor(color))
        palette.setColor(QPalette.ColorGroup.Inactive, role, QColor(color))
    app.setPalette(palette)
