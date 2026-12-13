"""Manage links and local study attachments."""

from pathlib import Path

from PySide6.QtCore import QMimeDatabase, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QInputDialog, QLineEdit, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

# Initialize the optional PySide types and enum converters on the GUI thread.
# Loading a document on the worker can otherwise race lazy QtPdfWidgets imports.
try:
    from PySide6.QtPdf import QPdfDocument
    from PySide6.QtPdfWidgets import QPdfView
    PDF_OK = QPdfDocument.Error.None_
    PDF_PASSWORD = QPdfDocument.Error.IncorrectPassword
except ImportError:
    QPdfView = None


from ..application.materials import (
    add_pdfs, material_target, remove_pdf_folder, remove_subject_pdf,
    rename_subject_pdf, save_material, save_pdf_folder,
)
from .navigation import nav_icon
from .panels import SubjectCards, actions_menu, button, install_row_actions, label, panel, prepare_table

SOURCE_LABELS = {"managed":"Managed copy","path":"File reference","web":"Web link"}
SOURCE_HELP = {
    "path":"Use the file at its current location. If it moves, you can relink it here.",
    "managed":"Keep a copy in AcademicOS so it travels with your backups.",
    "web":"Save a browser link. Use an HTTP or HTTPS address.",
}


def show_pdf_preview(parent, path, title):
    """Use Qt's PDF reader when available, including for extensionless stored copies."""
    if QPdfView is None:
        return False

    dialog = QDialog(parent)
    dialog.setObjectName("PdfPreview")
    dialog.setWindowTitle(title if title.casefold().endswith(".pdf") else f"{title}.pdf")
    layout = QVBoxLayout(dialog)
    view = QPdfView(dialog)
    view.setPageMode(QPdfView.PageMode.MultiPage)
    view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
    view.setAccessibleName(title)
    layout.addWidget(view, 1)
    footer = QHBoxLayout()
    caption = label("Opening PDF…")
    footer.addWidget(caption, 1)
    close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    close.rejected.connect(dialog.reject)
    footer.addWidget(close)
    layout.addLayout(footer)
    window = parent.window()
    dialog.resize(min(850, window.width()), min(680, window.height()))
    dialog.open()
    gui_thread = dialog.thread()

    def read_document():
        document = QPdfDocument()
        error = document.load(str(path))
        if error == PDF_PASSWORD:
            return None
        if error != PDF_OK:
            raise ValueError("The PDF could not be read. Try replacing it with a working copy.")
        document.moveToThread(gui_thread)
        return document

    def loaded(document, error):
        # Keep the shell alive until delivery if the student closed it while loading.
        if not dialog.isVisible():
            dialog.deleteLater()
            return
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        if error:
            caption.setText(error)
            return
        if document is None:
            dialog.close()
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                QMessageBox.warning(parent, "Material unavailable", "The desktop reader could not open this PDF.")
            return
        document.setParent(dialog)
        view.setDocument(document)
        dialog.finished.connect(lambda _: view.setDocument(None))
        count = document.pageCount()
        caption.setText(f"{dialog.windowTitle()} · {count} {'page' if count == 1 else 'pages'}")
        view.setFocus()

    parent.submit(read_document, loaded)
    return True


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
    download_requested = Signal(object, str)
    subject_requested = Signal()

    def __init__(self, profile, submit):
        super().__init__()
        self.submit = submit
        self.profile = profile
        self.topics = []
        self.coursework = []
        self.rows = []
        self.task = None
        self.reveal_file = None
        self.folder_mode = True
        self.folder = None
        self.library_workspace = None
        self.subfolders = []
        layout = QVBoxLayout(self)
        self.folders_panel, folders_layout = panel("Subject folders")
        self.root_hint = label("Open a subject to find its PDFs.")
        folders_layout.addWidget(self.root_hint)
        self.first_subject = button("Add your first subject", self.subject_requested.emit, primary=True)
        folders_layout.addWidget(self.first_subject, 0, Qt.AlignmentFlag.AlignLeft)
        self.folders = SubjectCards(self.activate_folder)
        self.folders.setAccessibleName("Subject PDF folders")
        self.subject_search = QLineEdit()
        self.subject_search.setPlaceholderText("Find a subject")
        self.subject_search.setAccessibleName("Find a PDF subject")
        self.subject_search.setMaximumWidth(350)
        self.subject_search.setClearButtonEnabled(True)
        self.subject_search.textChanged.connect(self.filter_subjects)
        folders_layout.addWidget(self.subject_search)
        self.subject_matches = label("No subjects match your search.")
        folders_layout.addWidget(self.subject_matches)
        folders_layout.addWidget(self.folders)
        layout.addWidget(self.folders_panel)
        self.root_space = QWidget()
        layout.addWidget(self.root_space, 1)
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
        self.search.setMaximumWidth(370)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.render_rows)
        self.add_button = button("Other material",lambda:self.edit(None))
        self.pdf_button = button("&Add PDFs",self.choose_pdfs,primary=True)
        self.subject.hide()
        self.add_button.setParent(self)
        self.add_button.hide()
        toolbar.addWidget(button("‹ All subjects", self.open_library))
        self.back_button = button("", self.back_to_subject)
        toolbar.addWidget(self.back_button)
        toolbar.addStretch()
        files_layout.addLayout(toolbar)
        self.breadcrumb = label("", "SectionTitle")
        files_layout.addWidget(self.breadcrumb)
        folder_tools = QHBoxLayout()
        folder_tools.addWidget(self.pdf_button)
        self.new_folder_button = button("New folder", self.new_folder)
        folder_tools.addWidget(self.new_folder_button)
        self.folder_actions, _ = actions_menu(self, (
            ("Rename folder", self.rename_folder),
            ("Delete folder", self.delete_folder),
        ), "Folder actions")
        folder_tools.addWidget(self.folder_actions)
        folder_tools.addStretch()
        folder_tools.addWidget(self.search, 1)
        files_layout.addLayout(folder_tools)

        context = QHBoxLayout()
        self.hint = label("Choose a subject to view its materials.")
        self.clear_task = button("Show all subject materials",self.reset_task)
        self.clear_task.hide()
        context.addWidget(self.hint,1)
        context.addWidget(self.clear_task)
        files_layout.addLayout(context)
        self.upload_feedback = label()
        self.upload_feedback.hide()
        files_layout.addWidget(self.upload_feedback)

        library, library_layout = panel("Files")
        self.tree = prepare_table(QTreeWidget(), ["Name", "Source"], [125], minimum=76)
        self.tree.setAccessibleName("Study materials")
        self.tree.itemActivated.connect(self.open_entry)
        self.tree.currentItemChanged.connect(self.enable_actions)
        library_layout.addWidget(self.tree,1)

        info = QWidget()
        info_layout = QVBoxLayout(info)
        info_layout.setContentsMargins(0, 3, 0, 0)
        self.title = label("", "SectionTitle")
        self.details = label("Open a file or link, or edit its source and tags.")
        self.open_button = button("&Open PDF", self.open_current, primary=True)
        self.relink = button("&Edit or relink",lambda:self.edit(self.selected()))
        self.relink.setParent(self)
        self.relink.hide()
        self.download_button = button("Download PDF", self.download_selected)
        self.more, actions = actions_menu(self, (
            ("Open file", self.open_selected),
            ("Download PDF", self.download_selected),
            ("Rename PDF…", self.rename_file),
            ("Relink file…", lambda: self.edit(self.selected())),
            ("Delete file…", self.remove),
        ), "File actions")
        _, self.download_action, self.rename_action, self.relink_action, _ = actions
        install_row_actions(self.tree, self.more.menu(),
                            lambda item: bool(item.data(0, Qt.ItemDataRole.UserRole)),
                            self.rename_file)
        info_layout.addWidget(self.title)
        info_layout.addWidget(self.details)
        file_actions = QHBoxLayout()
        for control in (self.open_button, self.download_button, self.more):
            file_actions.addWidget(control)
        file_actions.addStretch()
        info_layout.addLayout(file_actions)
        self.file_info = info
        library_layout.addWidget(info)
        self.file_list = library
        files_layout.addWidget(library)
        files_layout.addStretch()
        self.enable_actions()

    def open_library(self):
        self.show_folders()
        self.load()

    def show_folders(self):
        self.folder_mode=True
        self.folder=None
        self.task=None
        self.contents.hide()
        self.upload_feedback.hide()
        self.folders_panel.show()
        self.root_space.show()
        if self.folders.currentItem():
            self.folders.setFocus()
            self.folders.scrollToItem(self.folders.currentItem())

    def show_files(self):
        self.folder_mode=False
        self.folders_panel.hide()
        self.root_space.hide()
        self.contents.show()

    def filter_subjects(self, text):
        matches = self.folders.filter_names(text)
        self.folders.setVisible(matches > 0)
        self.subject_matches.setVisible(bool(text.strip()) and matches == 0)

    def activate_folder(self,item):
        self.open_subject(item.data(Qt.ItemDataRole.UserRole))

    def open_subject(self, subject):
        self.show_files()
        self.upload_feedback.hide()
        self.folder = None
        self.task = None
        self.subject.blockSignals(True)
        self.subject.setCurrentIndex(self.subject.findData(subject))
        self.subject.blockSignals(False)
        self.search.clear()
        self.load_requested.emit(subject, "")

    def open_entry(self, item, _column):
        folder = item.data(0, Qt.ItemDataRole.UserRole + 1)
        if folder is not None:
            self.folder = folder
            self.upload_feedback.hide()
            self.search.clear()
            self.render_folder()
        else:
            self.open_selected()

    def back_to_subject(self):
        self.folder = None
        self.upload_feedback.hide()
        self.search.clear()
        self.render_folder()

    def new_folder(self):
        subject = self.subject.currentData()
        if subject is None or self.folder_mode:
            return
        name, ok = QInputDialog.getText(self, "New folder", "Folder name")
        if ok:
            def created(key, error):
                if not error:
                    self.folder = key
            self.write_requested.emit(save_pdf_folder, (subject, name), created)

    def rename_folder(self):
        if self.folder is not None:
            name, ok = QInputDialog.getText(self, "Rename folder", "Folder name",
                                            text=dict(self.subfolders)[self.folder])
            if ok:
                self.write_requested.emit(save_pdf_folder, (self.subject.currentData(), name, self.folder), None)

    def delete_folder(self):
        if self.folder is None:
            return
        count = sum(row["pdf_folder"] == self.folder for row in self.rows)
        name = dict(self.subfolders)[self.folder]
        if QMessageBox.question(self, "Delete folder?",
                f"Delete “{name}” and its {count} PDF file(s) from AcademicOS? "
                "The original uploads are kept.") == QMessageBox.StandardButton.Yes:
            self.write_requested.emit(remove_pdf_folder, (self.subject.currentData(), self.folder), None)

    def rename_file(self):
        if (row := self.selected()) and row["kind"] != "web":
            name, ok = QInputDialog.getText(self, "Rename PDF", "PDF name", text=row["title"])
            if ok:
                self.write_requested.emit(rename_subject_pdf, (self.subject.currentData(), row["id"], name), None)

    def download_selected(self):
        if row := self.selected():
            name = row["title"].replace("/", "_")
            if not name.casefold().endswith(".pdf"):
                name += ".pdf"
            target, _ = QFileDialog.getSaveFileName(self, "Download PDF", name, "PDF files (*.pdf)")
            if target:
                if not Path(target).suffix:
                    target += ".pdf"
                self.download_requested.emit(row, target)

    def choose_pdfs(self):
        subject=self.subject.currentData()
        if subject is None:
            return
        destination = self.subject.currentText()
        if self.folder is not None:
            destination += f" / {dict(self.subfolders)[self.folder]}"
        files, _ = QFileDialog.getOpenFileNames(self, f"Add PDFs to {destination}", "", "PDF files (*.pdf)")
        if files:
            self.upload_feedback.show()
            self.upload_feedback.setText(f"Adding PDFs to {destination}…")
            def uploaded(resources, error):
                if error:
                    self.upload_feedback.setText(f"Upload failed. {error}")
                else:
                    added = len(resources)
                    skipped = len(files) - added
                    messages = []
                    if added:
                        messages.append(f"Added {added} PDF" + ("." if added == 1 else "s."))
                        self.search.clear()
                        self.reveal_file = resources[0]
                    if skipped:
                        messages.append(f"{skipped} already in this folder.")
                    self.upload_feedback.setText(" ".join(messages))
            self.write_requested.emit(add_pdfs, (self.profile, subject, files, self.folder), uploaded)

    def selected(self):
        item = self.tree.currentItem()
        return item.data(0,Qt.ItemDataRole.UserRole) if item else None

    def enable_actions(self,*_):
        row = self.selected()
        self.add_button.setEnabled(self.subject.currentData() is not None)
        self.pdf_button.setEnabled(self.subject.currentData() is not None)
        item = self.tree.currentItem()
        folder_selected = item is not None and item.data(0, Qt.ItemDataRole.UserRole + 1) is not None
        self.file_info.setVisible(row is not None or folder_selected)
        self.open_button.setEnabled(row is not None or folder_selected)
        if folder_selected:
            self.open_button.setText("Open folder")
        elif row and row["kind"] == "web":
            self.open_button.setText("Open link")
        elif row and row["kind"] == "path" and Path(row["locator"]).suffix.casefold() != ".pdf":
            self.open_button.setText("Open file")
        else:
            self.open_button.setText("Open PDF")
        for control in (self.relink, self.more):
            control.setEnabled(row is not None)
        self.download_button.setVisible(bool(row and row["kind"] != "web"))
        self.more.setVisible(row is not None)
        self.download_action.setVisible(bool(row and row["kind"] != "web"))
        self.rename_action.setVisible(bool(row and row["kind"] != "web"))
        self.relink_action.setVisible(bool(row and row["kind"] == "path"))
        self.title.setText(row["title"] if row else item.text(0) if folder_selected else "")
        if row:
            linked = row["topic_title"] or row["coursework_title"] or "Subject only"
            detail = f"{SOURCE_LABELS[row['kind']]} · {linked}"
            if row["kind"] != "managed":
                detail += f"\n{row['locator']}"
            if row["tags"]:
                detail += f"\nTags · {row['tags']}"
            self.details.setText(detail)
        else:
            self.details.setText("Open this folder to see its PDFs." if folder_selected else "Select a file or folder.")

    def load(self):
        self.load_requested.emit(self.subject.currentData(),"")

    def switch_subject(self,*_):
        self.task = None
        self.folder = None
        self.load()

    def reset_task(self):
        self.task = None
        self.render_rows()

    def refresh(self,data,folders=(), *, counts=None, workspace=None):
        subjects, subject, self.topics, self.rows, self.coursework = data
        if self.library_workspace != workspace:
            self.library_workspace = workspace
            self.subject_search.clear()
            self.search.clear()
        self.subject.blockSignals(True)
        self.subject.clear()
        for key,name,semester in subjects:
            self.subject.addItem(name,key)
        self.subject.setCurrentIndex(self.subject.findData(subject))
        self.subject.blockSignals(False)
        previous = self.folders.currentItem()
        focus_key = subject if not self.folder_mode else (
            previous.data(Qt.ItemDataRole.UserRole) if previous else subject
        )
        self.first_subject.setVisible(not subjects)
        self.first_subject.setText("Add your first subject" if workspace is not None else "Create workspace")
        self.root_hint.setText("Open a subject to find its PDFs." if subjects else
                               "Add a subject to give your PDFs a home." if workspace is not None else
                               "Create an academic year before adding subject PDFs.")
        self.subject_search.setVisible(bool(subjects))
        cards = [(key, name, counts.get(key, 0)) for key, name, _ in subjects] if counts is not None else []
        signature = (workspace, cards)
        if counts is not None and getattr(self, "_library_signature", None) != signature:
            self._library_signature = signature
            self.folders.clear()
            for key, name, count in cards:
                caption = f"{count} file" if count == 1 else f"{count} files"
                self.folders.add_card(key, name, caption)
            self.filter_subjects(self.subject_search.text())
            QTimer.singleShot(0, self.folders.fit)
        if focus_key is not None:
            for index in range(self.folders.count()):
                item = self.folders.item(index)
                if item.data(Qt.ItemDataRole.UserRole) == focus_key:
                    self.folders.setCurrentItem(item)
                    break
        self.folders_panel.setVisible(self.folder_mode)
        self.contents.setVisible(not self.folder_mode)
        if self.task not in {key for key,_ in self.coursework}:
            self.task = None
        self.subfolders = folders
        self.render_folder()

    def render_folder(self):
        names = dict(self.subfolders)
        if self.folder not in names:
            self.folder = None
        self.back_button.setVisible(self.folder is not None)
        self.back_button.setText("‹ Subject files")
        self.back_button.setToolTip(f"Back to {self.subject.currentText()}")
        self.new_folder_button.setVisible(self.folder is None)
        self.folder_actions.setVisible(self.folder is not None)
        breadcrumb = f"PDFs / {self.subject.currentText()}"
        if self.folder is not None:
            breadcrumb += f" / {names[self.folder]}"
        self.breadcrumb.setText(breadcrumb)
        self.search.setPlaceholderText("Find PDFs in this folder" if self.folder is not None else
                                       "Find PDFs in this subject")
        self.render_rows()

    def render_rows(self,*_):
        selected = self.selected()
        terms = self.search.text().casefold().split()
        current = self.tree.currentItem()
        selected_folder = current.data(0, Qt.ItemDataRole.UserRole + 1) if current else None
        search_subject = bool(terms and self.folder is None)
        names = dict(self.subfolders)
        matches = 0
        selected_id = self.reveal_file
        if selected_id is None and selected:
            selected_id = selected["id"]
        self.reveal_file = None
        self.tree.clear()
        if self.folder is None and self.task is None:
            for key, name in self.subfolders:
                if all(term in name.casefold() for term in terms):
                    folder_item = QTreeWidgetItem([name, "Folder"])
                    folder_item.setIcon(0, nav_icon("workspace", self.palette().highlight().color()))
                    folder_item.setData(0, Qt.ItemDataRole.UserRole + 1, key)
                    self.tree.addTopLevelItem(folder_item)
                    if key == selected_folder and selected_id is None:
                        self.tree.setCurrentItem(folder_item)
                    matches += 1
        for row in self.rows:
            linked = row["topic_title"] or row["coursework_title"] or ""
            if self.task is None and not search_subject and row["pdf_folder"] != self.folder:
                continue
            if self.task is not None and row["coursework"] != self.task:
                continue
            location = names.get(row["pdf_folder"], "Subject files")
            searchable = " ".join((row["title"], row["tags"], linked, location)).casefold()
            if not all(term in searchable for term in terms):
                continue
            item = QTreeWidgetItem([row["title"], location if search_subject else SOURCE_LABELS[row["kind"]]])
            item.setToolTip(1, location)
            item.setToolTip(0, row["title"] + (".pdf" if row["kind"] == "managed" and not row["title"].casefold().endswith(".pdf") else ""))
            item.setData(0,Qt.ItemDataRole.UserRole,row)
            self.tree.addTopLevelItem(item)
            matches += 1
            if row["id"] == selected_id:
                self.tree.setCurrentItem(item)
        self.tree.headerItem().setText(1, "Folder" if search_subject else "Source")
        self.tree.setFixedHeight(min(270, max(76, 42 + 26 * matches)))
        self.file_list.setVisible(matches > 0)
        task_title = dict(self.coursework).get(self.task)
        self.clear_task.setVisible(task_title is not None)
        count = f"{matches} item" if matches == 1 else f"{matches} items"
        if task_title:
            self.hint.setText(f"{task_title} · {count} linked")
        elif terms:
            scope = "this subject" if search_subject else "this folder"
            self.hint.setText(f"{count} found in {scope}." if matches else f"No matches in {scope}.")
        elif self.subject.currentData() is not None:
            self.hint.setText(count if matches else "No PDFs here yet. Use Add PDFs to upload files.")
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
            self.write_requested.emit(remove_subject_pdf, (self.subject.currentData(), row["id"], row["pdf_folder"]), None)

    def open_current(self):
        if item := self.tree.currentItem():
            self.open_entry(item, 0)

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
            if mime == "application/pdf" and show_pdf_preview(self, target, row["title"]):
                return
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
