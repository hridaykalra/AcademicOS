"""A plain-language backup and restore screen."""

from PySide6.QtWidgets import QVBoxLayout, QWidget

from .panels import ResponsiveSplit, button, label, panel


class BackupPage(QWidget):
    def __init__(self,export,restore):
        super().__init__()
        layout=QVBoxLayout(self)
        save,save_layout=panel("Back up all workspaces")
        save_layout.addWidget(label("Create a ZIP with your workspace years, subjects, syllabus, "
                                    "study history and copied PDFs."))
        save_layout.addWidget(button("Back up all workspaces",export,primary=True))
        save_layout.addStretch()
        recover,recover_layout=panel("Restore a backup")
        recover_layout.addWidget(label("Preview the workspaces and files in a backup before replacing "
                                       "all workspaces in this AcademicOS profile."))
        recover_layout.addWidget(button("Restore backup",restore))
        recover_layout.addStretch()
        layout.addWidget(ResponsiveSplit(save,recover),0)
        layout.addWidget(label("Files added as references need to be relinked if their location changes."))
        layout.addStretch()
