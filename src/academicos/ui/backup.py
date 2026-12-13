"""A plain-language backup and restore screen."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .panels import button, label, panel


class BackupPage(QWidget):
    def __init__(self, export, restore):
        super().__init__()
        layout = QVBoxLayout(self)
        save, save_layout = panel("Back up all workspaces")
        save_layout.addWidget(label("Save your years, subjects, study history and uploaded PDFs in one ZIP file."))
        save_layout.addWidget(button("Save backup…", export, primary=True), 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(save)
        recover, recover_layout = panel("Restore a backup")
        recover_layout.addWidget(label("Choose a backup to preview its contents before replacing all workspaces."))
        recover_layout.addWidget(button("Choose backup…", restore), 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(recover)
        layout.addWidget(label("Files saved as references still need to be available at their original locations."))
        layout.addStretch()
