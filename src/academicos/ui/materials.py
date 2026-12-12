"""Manage links and local study attachments."""

from pathlib import Path

from PySide6.QtCore import QMimeDatabase, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.materials import add_pdfs, material_target, remove_material, save_material
from .navigation import nav_icon
from .panels import ResponsiveSplit, actions_menu, button, label, panel, prepare_table

SOURCE_LABELS = {"managed":"Managed copy","path":"File reference","web":"Web link"}
SOURCE_HELP = {
    "path":"Use the file at its current location. If it moves, you can relink it here.",
    "managed":"Keep a copy in AcademicOS so it travels with your backups.",
    "web":"Save a browser link. Use an HTTP or HTTPS address.",
}


class MaterialDialog(QDialog):
    def __init__(self, row, topics, coursework, parent, *, task=None):
        super().__init__(parent)
        self.setWindowTitle("Edit material" if row else "Add material")
        row = row or {}
        self.key = row.get("id")
        form = QFormLayout(self)
        self.title = QLineEdit(row.get("title",""))
        self.kind = QComboBox()
        for kind, title in (("path","Reference a file"),("managed","Keep a copy"),("web","Web link")):
            self.kind.addItem(title,kind)
        self.kind.setCurrentIndex(self.kind.findData(row.get("kind","path")))
        self.locator = QLineEdit(row.get("locator",""))
        if row.get("kind") == "managed":
            self.locator.setReadOnly(True)
            self.locator.setToolTip("Choose a replacement file to update the stored copy.")
        self.kind.currentIndexChanged.connect(lambda: self.locator.setReadOnly(False))
        browse = QPushButton("Choose &file")
        browse.clicked.connect(self.browse)
        self.topic = QComboBox()
        self.topic.addItem("Subject only",(None,None))
        for key, title in topics:
            self.topic.addItem(f"Topic · {title}",(key,None))
        for key,title in coursework:
            self.topic.addItem(f"Coursework · {title}",(None,key))
        selected=(row.get("topic"),row.get("coursework",task))
        for index in range(self.topic.count()):
            if tuple(self.topic.itemData(index))==selected:
                self.topic.setCurrentIndex(index)
                break
        self.tags = QLineEdit(row.get("tags",""))
        for caption, widget in (("&Title",self.title),("&Source",self.kind),
                              ("Path or &URL",self.locator),("",browse),("&Linked to",self.topic),
                              ("Tags (comma separated)",self.tags)):
            form.addRow(caption,widget)
        help_text=label(SOURCE_HELP[self.kind.currentData()])
        form.addRow(help_text)
        def update_source():
            is_web=self.kind.currentData()=="web"
            browse.setEnabled(not is_web)
            self.locator.setPlaceholderText("https://…" if is_web else "Choose a local file")
            help_text.setText(SOURCE_HELP[self.kind.currentData()])
        self.kind.currentIndexChanged.connect(update_source)
        update_source()
        self.error = QLabel()
        self.error.setWordWrap(True)
        form.addRow(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def browse(self):
        name, _ = QFileDialog.getOpenFileName(self,"Choose study material")
        if name:
            if self.kind.currentData() == "web":
                self.kind.setCurrentIndex(self.kind.findData("path"))
            self.locator.setReadOnly(False)
            self.locator.setText(name)
            if not self.title.text():
                self.title.setText(Path(name).stem)


class MaterialsPage(QWidget):
    load_requested = Signal(object, str)
    write_requested = Signal(object, object, object)

    def __init__(self, profile):
        super().__init__()
        self.profile = profile
        self.topics = []
        self.coursework = []
        self.rows = []
        self.task = None
        self.folder_mode = True
        layout = QVBoxLayout(self)
        self.folders_panel, folders_layout = panel("Subject folders")
        folders_layout.addWidget(label("Open a subject folder to add and view its PDFs."))
        self.folders=QListWidget()
        self.folders.setAccessibleName("Subject PDF folders")
        self.folders.setObjectName("FolderGrid")
        self.folders.setViewMode(QListWidget.ViewMode.IconMode)
        self.folders.setMovement(QListWidget.Movement.Static)
        self.folders.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.folders.setGridSize(QSize(154,76))
        self.folders.setIconSize(QSize(28,28))
        self.folders.itemActivated.connect(self.activate_folder)
        folders_layout.addWidget(self.folders,1)
        self.open_folder_button=button("Open selected folder",self.open_selected_folder,primary=True)
        self.folders.currentItemChanged.connect(
            lambda current,_:self.open_folder_button.setEnabled(current is not None))
        self.open_folder_button.setEnabled(False)
        folders_layout.addWidget(self.open_folder_button,0,Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.folders_panel,1)
        self.contents=QWidget()
        files_layout=QVBoxLayout(self.contents)
        files_layout.setContentsMargins(0,0,0,0)
        layout.addWidget(self.contents,1)
        toolbar = QHBoxLayout()
        self.subject = QComboBox()
        self.subject.setAccessibleName("Materials subject")
        self.subject.currentIndexChanged.connect(self.switch_subject)
        self.search = QLineEdit()
        self.search.setAccessibleName("Search materials")
        self.search.setPlaceholderText("Search titles, topics or tags")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.render_rows)
        self.add_button = button("Other material",lambda:self.edit(None))
        self.pdf_button = button("&Add PDFs",self.choose_pdfs,primary=True)
        toolbar.addWidget(button("All folders",self.show_folders))
        toolbar.addWidget(self.subject,1)
        toolbar.addWidget(self.search,2)
        toolbar.addWidget(self.pdf_button)
        toolbar.addWidget(self.add_button)
        files_layout.addLayout(toolbar)

        context = QHBoxLayout()
        self.hint = label("Choose a subject to view its materials.")
        self.clear_task = button("Show all subject materials",self.reset_task)
        self.clear_task.hide()
        context.addWidget(self.hint,1)
        context.addWidget(self.clear_task)
        files_layout.addLayout(context)

        library, library_layout = panel("Library")
        self.tree = prepare_table(QTreeWidget(),["Title","Source","Linked to","Tags"],[110,150,100])
        self.tree.setAccessibleName("Study materials")
        self.tree.itemActivated.connect(lambda *_:self.open_selected())
        self.tree.currentItemChanged.connect(self.enable_actions)
        library_layout.addWidget(self.tree,1)

        info, info_layout = panel("Selected material")
        self.title = label("Select a material","DetailTitle")
        self.details = label("Open a file or link, or edit its source and tags.")
        self.open_button = button("&Open material",self.open_selected,primary=True)
        self.relink = button("&Edit or relink",lambda:self.edit(self.selected()))
        self.more,_ = actions_menu(self,(("Remove material",self.remove),))
        for widget in (self.title,self.details,self.open_button,self.relink,self.more):
            info_layout.addWidget(widget)
        info_layout.addStretch()
        files_layout.addWidget(ResponsiveSplit(library,info),1)
        self.enable_actions()

    def show_folders(self):
        self.folder_mode=True
        self.task=None
        self.contents.hide()
        self.folders_panel.show()

    def show_files(self):
        self.folder_mode=False
        self.folders_panel.hide()
        self.contents.show()

    def activate_folder(self,item):
        self.show_files()
        self.task=None
        subject=item.data(Qt.ItemDataRole.UserRole)
        self.subject.blockSignals(True)
        self.subject.setCurrentIndex(self.subject.findData(subject))
        self.subject.blockSignals(False)
        self.search.clear()
        self.load()

    def open_selected_folder(self):
        item=self.folders.currentItem()
        if item:
            self.activate_folder(item)

    def choose_pdfs(self):
        subject=self.subject.currentData()
        if subject is None:
            return
        files,_=QFileDialog.getOpenFileNames(self,"Add PDFs to this subject","","PDF files (*.pdf)")
        if files:
            self.write_requested.emit(add_pdfs,(self.profile,subject,files),None)

    def selected(self):
        item = self.tree.currentItem()
        return item.data(0,Qt.ItemDataRole.UserRole) if item else None

    def enable_actions(self,*_):
        row = self.selected()
        self.add_button.setEnabled(self.subject.currentData() is not None)
        self.pdf_button.setEnabled(self.subject.currentData() is not None)
        for control in (self.open_button,self.relink,self.more):
            control.setEnabled(row is not None)
        self.title.setText(row["title"] if row else "Select a material")
        if row:
            linked = row["topic_title"] or row["coursework_title"] or "Subject only"
            detail = f"{SOURCE_LABELS[row['kind']]} · {linked}"
            if row["kind"] != "managed":
                detail += f"\n{row['locator']}"
            if row["tags"]:
                detail += f"\nTags · {row['tags']}"
            self.details.setText(detail)
        else:
            self.details.setText("Open a file or link, or edit its source and tags.")

    def load(self):
        self.load_requested.emit(self.subject.currentData(),"")

    def switch_subject(self,*_):
        self.task = None
        self.load()

    def reset_task(self):
        self.task = None
        self.render_rows()

    def refresh(self,data):
        subjects, subject, self.topics, self.rows, self.coursework = data
        self.subject.blockSignals(True)
        self.subject.clear()
        for key,name,semester in subjects:
            self.subject.addItem(f"{name} · {semester}",key)
        self.subject.setCurrentIndex(self.subject.findData(subject))
        self.subject.blockSignals(False)
        self.folders.clear()
        for key,name,_ in subjects:
            item=QListWidgetItem(nav_icon("workspace","#82b4a4",28),name)
            item.setData(Qt.ItemDataRole.UserRole,key)
            self.folders.addItem(item)
        self.folders_panel.setVisible(self.folder_mode)
        self.contents.setVisible(not self.folder_mode)
        if self.task not in {key for key,_ in self.coursework}:
            self.task = None
        self.render_rows()

    def render_rows(self,*_):
        selected = self.selected()
        search = self.search.text().strip().casefold()
        matches = 0
        self.tree.clear()
        for row in self.rows:
            linked = row["topic_title"] or row["coursework_title"] or ""
            if self.task is not None and row["coursework"] != self.task:
                continue
            if search and not any(search in value.casefold() for value in (row["title"],row["tags"],linked)):
                continue
            item = QTreeWidgetItem([row["title"],SOURCE_LABELS[row["kind"]],linked,row["tags"]])
            item.setData(0,Qt.ItemDataRole.UserRole,row)
            self.tree.addTopLevelItem(item)
            matches += 1
            if selected and row["id"] == selected["id"]:
                self.tree.setCurrentItem(item)
        task_title = dict(self.coursework).get(self.task)
        self.clear_task.setVisible(task_title is not None)
        if task_title:
            self.hint.setText(f"{task_title}  ·  {matches} linked materials")
        elif self.subject.currentData() is not None:
            self.hint.setText(f"{matches} materials" if matches else
                              "No matching materials." if search else "Add a file or web link for this subject.")
        else:
            self.hint.setText("Create a subject in Workspace before adding materials.")
        self.enable_actions()

    def edit(self,row):
        subject = self.subject.currentData()
        if subject is None:
            return
        dialog = MaterialDialog(row,self.topics,self.coursework,self,task=self.task)

        def accepted():
            def done(_,error):
                if error:
                    dialog.error.setText(error)
                    dialog.open()
                else:
                    dialog.deleteLater()
            topic,coursework=dialog.topic.currentData()
            self.write_requested.emit(save_material,(
                self.profile,dialog.key,subject,topic,dialog.title.text(),
                dialog.kind.currentData(),dialog.locator.text(),dialog.tags.text(),coursework,
            ),done)
        dialog.accepted.connect(accepted)
        dialog.rejected.connect(dialog.deleteLater)
        dialog.open()

    def remove(self):
        row = self.selected()
        if row and QMessageBox.question(self,"Remove material?",
                "Remove this entry from AcademicOS? The original file will be kept."
                ) == QMessageBox.StandardButton.Yes:
            self.write_requested.emit(remove_material,(row["id"],),None)

    def open_selected(self):
        row = self.selected()
        if row is None:
            return
        try:
            target = material_target(self.profile,row)
        except ValueError as error:
            QMessageBox.warning(self,"Material unavailable",str(error))
            return
        if isinstance(target,str):
            if QMessageBox.question(self,"Open in browser?",target) != QMessageBox.StandardButton.Yes:
                return
            url = QUrl(target)
        else:
            database = QMimeDatabase()
            mime = database.mimeTypeForFile(str(target),QMimeDatabase.MatchMode.MatchContent).name()
            recognized = (mime in {"application/pdf","text/plain"} or mime.startswith("image/")
                          or mime.startswith("application/vnd.oasis.opendocument.")
                          or mime.startswith("application/vnd.openxmlformats-officedocument."))
            if not recognized:
                QMessageBox.information(self,"Open containing folder",
                    "Open the file from your file manager. AcademicOS only opens recognized documents and images.")
                target = target.parent
            url = QUrl.fromLocalFile(str(target))
        if not QDesktopServices.openUrl(url):
            QMessageBox.warning(self,"Material unavailable","The desktop handler could not open this material.")
