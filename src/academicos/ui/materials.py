"""Manage links and local study attachments."""

from pathlib import Path

from PySide6.QtCore import QMimeDatabase, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGridLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..application.materials import material_target, remove_material, save_material


class MaterialDialog(QDialog):
    def __init__(self, row, topics, coursework, parent):
        super().__init__(parent)
        self.setWindowTitle("Edit material" if row else "Add material")
        row = row or {}
        self.key = row.get("id")
        form = QFormLayout(self)
        self.title = QLineEdit(row.get("title",""))
        self.kind = QComboBox()
        for kind, label in (("path","Reference a file"),("managed","Keep a copy"),("web","Web link")):
            self.kind.addItem(label,kind)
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
        selected=(row.get("topic"),row.get("coursework"))
        for index in range(self.topic.count()):
            if tuple(self.topic.itemData(index))==selected:
                self.topic.setCurrentIndex(index)
                break
        self.tags = QLineEdit(row.get("tags",""))
        for label, widget in (("&Title",self.title),("&Source",self.kind),
                              ("Path or &URL",self.locator),("",browse),("&Linked to",self.topic),
                              ("Tags (comma separated)",self.tags)):
            form.addRow(label,widget)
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
        layout = QVBoxLayout(self)
        controls = QGridLayout()
        self.subject = QComboBox()
        self.subject.setAccessibleName("Materials subject")
        self.subject.currentIndexChanged.connect(self.load)
        self.search = QLineEdit()
        self.search.setAccessibleName("Search materials")
        self.search.setPlaceholderText("Search titles, topics or tags")
        self.search.returnPressed.connect(self.load)
        search_button = QPushButton("&Search")
        search_button.clicked.connect(self.load)
        controls.addWidget(self.subject,0,0)
        controls.addWidget(self.search,0,1)
        controls.addWidget(search_button,0,2)
        layout.addLayout(controls)
        self.hint = QLabel("Choose a subject to view its materials.")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.tree = QTreeWidget()
        self.tree.setAccessibleName("Study materials")
        self.tree.setHeaderLabels(["Title","Type","Linked to","Tags"])
        self.tree.setColumnWidth(0,250)
        self.tree.itemActivated.connect(lambda *_: self.open_selected())
        self.tree.currentItemChanged.connect(self.enable_actions)
        layout.addWidget(self.tree)
        actions = QGridLayout()
        self.buttons = []
        for index, (label, action) in enumerate((
            ("&Add material",lambda: self.edit(None)),
            ("&Open",self.open_selected),
            ("&Edit or relink",lambda: self.edit(self.selected())),
            ("&Remove",self.remove),
        )):
            button = QPushButton(label)
            button.clicked.connect(action)
            self.buttons.append(button)
            actions.addWidget(button,index//2,index%2)
        layout.addLayout(actions)
        self.enable_actions()

    def selected(self):
        item = self.tree.currentItem()
        return item.data(0,Qt.ItemDataRole.UserRole) if item else None

    def enable_actions(self,*_):
        self.buttons[0].setEnabled(self.subject.currentData() is not None)
        for button in self.buttons[1:]:
            button.setEnabled(self.selected() is not None)

    def load(self,*_):
        self.load_requested.emit(self.subject.currentData(),self.search.text())

    def refresh(self,data):
        subjects, subject, self.topics, rows, self.coursework = data
        self.subject.blockSignals(True)
        self.subject.clear()
        for key,name,semester in subjects:
            self.subject.addItem(f"{name} · {semester}",key)
        self.subject.setCurrentIndex(self.subject.findData(subject))
        self.subject.blockSignals(False)
        self.tree.clear()
        labels = {"managed":"Managed copy","path":"File reference","web":"Web link"}
        for row in rows:
            item = QTreeWidgetItem([row["title"],labels[row["kind"]],row["topic_title"] or row["coursework_title"] or "",row["tags"]])
            item.setData(0,Qt.ItemDataRole.UserRole,row)
            self.tree.addTopLevelItem(item)
        self.hint.setText(f"{len(rows)} materials" if subjects else "Create a subject in Workspace first.")
        self.enable_actions()

    def edit(self,row):
        subject = self.subject.currentData()
        if subject is None:
            return
        dialog = MaterialDialog(row,self.topics,self.coursework,self)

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
