"""FocusForge timer, outcome entry and recent session corrections."""

from uuid import uuid4

from PySide6.QtCore import QDateTime, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QPushButton, QSizePolicy, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from ..application.study import Sample, checkpoint, correct_focus, correct_outcome, finish, resume, start
from .panels import actions_menu, button, label, panel, prepare_table


def duration(seconds):
    minutes, seconds = divmod(max(seconds, 0), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


class OutcomeDialog(QDialog):
    def __init__(self, has_topic, parent, *, correction=False):
        super().__init__(parent)
        self.setWindowTitle("Finish study session")
        form = QFormLayout(self)
        self.recall = self.choices(form, "Recall", ("Again", "Hard", "Good", "Easy"))
        self.confidence = self.choices(form, "Confidence", ("Low", "Medium", "High"))
        self.difficulty = self.choices(form, "Difficulty", ("Low", "Medium", "High"))
        self.accomplishment = QLineEdit()
        form.addRow("Accomplishment" if not correction else "Reason", self.accomplishment)
        if not correction:
            details = QCheckBox("Add notes or more detail")
            form.insertRow(1, details)
            advanced = (self.confidence, self.difficulty, self.accomplishment)
            for field in advanced:
                form.setRowVisible(field, False)
            def show_details(visible):
                for field in advanced:
                    form.setRowVisible(field, visible)
            details.toggled.connect(show_details)
        self.covered = QCheckBox("Mark topic covered")
        self.covered.setVisible(has_topic)
        form.addRow(self.covered)
        self.error = QLabel()
        self.error.setWordWrap(True)
        form.addRow(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Save session" if not correction else "Save correction")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    @staticmethod
    def choices(form, label, choices):
        combo = QComboBox()
        combo.addItem("Unrecorded", None)
        for choice in choices:
            combo.addItem(choice, choice.lower())
        form.addRow(label, combo)
        return combo


class FocusPage(QWidget):
    write_requested = Signal(object, object, object)
    checkpoint_requested = Signal(object, object, object)
    setup_requested = Signal()
    workspace_requested = Signal(int)

    def __init__(self):
        super().__init__()
        self.active = self.anchor = None
        self.workspace = None
        self.leaves = []
        layout = QVBoxLayout(self)
        self.setup_panel, setup = panel("Start a focus session")
        fields = QFormLayout()
        self.subject = QComboBox()
        self.topic = QComboBox()
        for chooser in (self.subject, self.topic):
            chooser.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            chooser.setMinimumContentsLength(14)
            chooser.currentTextChanged.connect(chooser.setToolTip)
        self.goal = QLineEdit()
        self.purpose = QComboBox()
        self.purpose.addItem("Learn", "learn")
        self.purpose.addItem("Review", "review")
        fields.addRow("&Subject",self.subject)
        fields.addRow("&Topic",self.topic)
        self.options=QCheckBox("Session options")
        fields.addRow(self.options)
        fields.addRow("Session &goal",self.goal)
        fields.addRow("&Purpose",self.purpose)
        for field in (self.goal,self.purpose):
            fields.setRowVisible(field,False)
        self.options.toggled.connect(lambda visible:(
            fields.setRowVisible(self.goal,visible),fields.setRowVisible(self.purpose,visible)))
        self.subject.currentIndexChanged.connect(self.choose_subject)
        setup.addLayout(fields)
        timer_panel=QFrame()
        timer_panel.setObjectName("StudyHero")
        timer_layout=QVBoxLayout(timer_panel)
        timer_layout.setContentsMargins(18,12,18,14)
        timer_layout.setSpacing(6)
        self.timer_label = label("Focused time", "HeroLabel")
        timer_layout.addWidget(self.timer_label)
        self.clock=QLabel()
        self.clock.setObjectName("FocusClock")
        self.clock.setAccessibleName("Focused time")
        self.clock.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        timer_layout.addWidget(self.clock)
        self.elapsed = label("", "HeroDetail")
        timer_layout.addWidget(self.elapsed)
        self.timer_actions = actions = QHBoxLayout()
        self.primary = QPushButton()
        self.primary.setObjectName("Primary")
        self.primary.clicked.connect(self.toggle)
        self.setup_actions = QHBoxLayout()
        self.setup_actions.addStretch()
        setup.addLayout(self.setup_actions)
        self.finish_button = button("&Finish", self.finish_session)
        self.session_menu, (self.interrupt, self.discard) = actions_menu(self, (
            ("Pause for an interruption", lambda: self.pause("Interruption")),
            ("Discard session", self.discard_session),
        ), "Session actions")
        self.add_subject = button("Add a subject", self.setup_requested.emit, primary=True)
        self.jump_workspace = button("Go to session workspace", self.open_session_workspace, primary=True)
        for control in (self.primary, self.finish_button, self.session_menu, self.add_subject, self.jump_workspace):
            actions.addWidget(control)
        actions.addStretch()
        timer_layout.addLayout(actions)
        self.timer_panel = timer_panel
        layout.addWidget(timer_panel)
        layout.addWidget(self.setup_panel)

        recent, recent_layout = panel("Recent sessions")
        recent.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.history_hint = label("Finished sessions will appear here.")
        recent_layout.addWidget(self.history_hint)
        self.history = prepare_table(QTreeWidget(), ["Session", "Date", "Focused", "Elapsed"],
                                     [110, 88, 88], minimum=120)
        self.history.setAccessibleName("Recent FocusForge sessions")
        recent_layout.addWidget(self.history)
        self.history_menu, _ = actions_menu(self, (
            ("Correct focused time", self.correct),
            ("Correct learning outcome", self.correct_learning),
        ), "Session history actions")
        self.history.currentItemChanged.connect(
            lambda item, _: self.history_menu.setEnabled(item is not None))
        self.history_menu.setEnabled(False)
        recent_layout.addWidget(self.history_menu, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(recent)
        layout.addStretch()
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        self.sync()

    def choose_subject(self):
        selection = self.topic.currentData()
        self.topic.clear()
        self.topic.addItem("Subject only", None)
        for subject, key, title in self.leaves:
            if subject == self.subject.currentData():
                self.topic.addItem(title, key)
        self.topic.setCurrentIndex(max(0, self.topic.findData(selection)))

    def refresh(self, data, workspace):
        switched = self.workspace != workspace
        self.workspace = workspace
        subjects, self.leaves, sessions = data
        was_active=self.active is not None
        self.active = next((r for r in sessions if r["state"] in ("running", "paused")), None)
        selected = self.active["subject"] if self.session_here else self.subject.currentData()
        self.subject.blockSignals(True)
        self.subject.clear()
        for key, name, _ in subjects:
            self.subject.addItem(name, key)
        self.subject.setCurrentIndex(max(0, self.subject.findData(selected)))
        self.subject.blockSignals(False)
        self.choose_subject()
        if self.session_here:
            self.topic.setCurrentIndex(max(0, self.topic.findData(self.active["topic"])))
            self.goal.setText(self.active["goal"] or "")
            self.purpose.setCurrentIndex(self.purpose.findData(self.active["purpose"]))
        elif switched or (was_active and not self.active):
            self.options.setChecked(False)
            self.purpose.setCurrentIndex(0)
            self.goal.clear()
        self.history.clear()
        for row in sessions:
            if row["state"] != "finished":
                continue
            item = QTreeWidgetItem([
                row["topic_title"] or row["subject_name"],
                QDateTime.fromSecsSinceEpoch(row["start_utc"]).toString("dd MMM yyyy"),
                duration(row["focused"]), duration(row["end_utc"] - row["start_utc"]),
            ])
            item.setData(0, Qt.ItemDataRole.UserRole, row)
            self.history.addTopLevelItem(item)
        self.sync()

    @property
    def session_here(self):
        return self.active is not None and self.active["workspace"] == self.workspace

    def open_session_workspace(self):
        if self.active is not None:
            self.workspace_requested.emit(self.active["workspace"])

    def prefill(self, subject, topic):
        index = self.subject.findData(subject)
        if self.active is None and index >= 0:
            self.subject.setCurrentIndex(index)
            self.topic.setCurrentIndex(max(0, self.topic.findData(topic)))
            self.purpose.setCurrentIndex(self.purpose.findData("learn"))
            self.goal.clear()
            self.primary.setFocus()

    def sync(self):
        running = self.active is not None and self.active["state"] == "running"
        can_start = self.active is None and self.subject.count() > 0
        other_session = self.active is not None and not self.session_here
        ready = can_start or self.session_here
        target = self.setup_actions if can_start else self.timer_actions
        if target.indexOf(self.primary) < 0:
            target.insertWidget(0, self.primary)
        self.setup_panel.setVisible(can_start)
        self.timer_label.setVisible(self.session_here)
        self.clock.setVisible(self.session_here)
        self.timer_panel.setVisible(not can_start)
        self.primary.setVisible(ready)
        self.primary.setText("&Pause" if running else "&Resume" if self.session_here else "&Start focus session")
        self.primary.setEnabled(ready)
        self.finish_button.setVisible(self.session_here)
        self.session_menu.setVisible(self.session_here)
        self.interrupt.setEnabled(running)
        self.jump_workspace.setVisible(other_session)
        self.add_subject.setVisible(self.active is None and not self.subject.count())
        self.add_subject.setText("Add a subject" if self.workspace is not None else "Create workspace")
        if running and not self.timer.isActive():
            self.timer.start()
        elif not running:
            self.timer.stop()
        self.history_hint.setVisible(self.history.topLevelItemCount() == 0)
        self.history.setVisible(self.history.topLevelItemCount() > 0)
        self.history_menu.setVisible(self.history.topLevelItemCount() > 0)
        self.render_clock()

    def render_clock(self):
        if self.active and not self.session_here:
            self.elapsed.setText(f"A session is open in {self.active['workspace_name']}.")
            return
        if not self.active:
            self.clock.setText("00:00:00")
            self.elapsed.setText(
                "Choose a subject below or start a block from Study Plan." if self.subject.count() else
                "Add a subject to start a focus session." if self.workspace is not None else
                "Create or choose a workspace to start a focus session."
            )
            return
        now = Sample.now()
        extra = 0
        if self.active["state"] == "running" and self.anchor:
            extra = min(15, max(0, int(now.monotonic - self.anchor.monotonic)))
        focused = self.active["focused"] + extra
        elapsed = max(focused, now.wall - self.active["start_utc"])
        self.clock.setText(duration(focused))
        state="In progress" if self.active["state"]=="running" else "Paused"
        title = self.active["topic_title"] or self.active["subject_name"]
        self.elapsed.setText(f"{title} · {state} · Elapsed {duration(elapsed)}")

    def tick(self):
        self.render_clock()
        if self.anchor and self.isEnabled():
            now = Sample.now()
            if (now.monotonic - self.anchor.monotonic >= 15
                    or abs(now.wall - self.anchor.wall - (now.monotonic - self.anchor.monotonic)) > 5):
                anchor = self.anchor

                def stored(paused, error):
                    if not error:
                        if paused:
                            self.anchor = None
                        else:
                            self.active["focused"] += int(now.monotonic - anchor.monotonic)
                            self.anchor = Sample(now.wall, anchor.monotonic + int(
                                now.monotonic - anchor.monotonic
                            ))

                self.checkpoint_requested.emit(checkpoint, (self.active["id"], anchor, now), stored)

    def toggle(self):
        if self.active and not self.session_here:
            return
        sample = Sample.now()
        if self.active and self.active["state"] == "running":
            self.pause()
            return

        def started(_, error):
            if not error:
                self.anchor = sample

        if self.active:
            self.write_requested.emit(resume, (self.active["id"], sample), started)
        else:
            self.write_requested.emit(start, (
                self.subject.currentData(), self.topic.currentData(), self.goal.text(),
                self.purpose.currentData(), sample, uuid4().hex,
            ), started)

    def pause(self, reason=None, then=None):
        if not self.active or self.active["state"] != "running":
            if then:
                then()
            return

        def paused(_, error):
            if not error:
                self.anchor = None
                self.active["state"] = "paused"
                self.sync()
                if then:
                    then()

        self.write_requested.emit(checkpoint, (
            self.active["id"], self.anchor, Sample.now(), True, reason,
        ), paused)

    def finish_session(self):
        if self.active["state"] == "running":
            self.pause(then=self.finish_session)
            return
        session = self.active["id"]
        dialog = OutcomeDialog(self.active["topic"] is not None, self)
        key = uuid4().hex

        def accepted():
            def saved(_, error):
                if error:
                    dialog.error.setText(error)
                    dialog.open()
                else:
                    dialog.deleteLater()
            self.write_requested.emit(finish, (
                session, None, Sample.now(), dialog.recall.currentData(),
                dialog.confidence.currentData(), dialog.difficulty.currentIndex() or None,
                dialog.accomplishment.text(), dialog.covered.isChecked(), key,
            ), saved)

        dialog.accepted.connect(accepted)
        dialog.rejected.connect(dialog.deleteLater)
        dialog.open()

    def discard_session(self):
        from PySide6.QtWidgets import QMessageBox
        if QMessageBox.question(self, "Discard this session?",
                                "It will be excluded from study history and reports.") != (
                                    QMessageBox.StandardButton.Yes):
            return
        self.write_requested.emit(finish, (
            self.active["id"], self.anchor, Sample.now(), None, None, None,
            None, False, uuid4().hex, True,
        ), lambda _, error: setattr(self, "anchor", None) if not error else None)

    def correct(self):
        item = self.history.currentItem()
        if item is None:
            return
        row = item.data(0, Qt.ItemDataRole.UserRole)
        seconds, ok = QInputDialog.getInt(self, "Correct focused time", "Focused seconds",
                                          row["focused"], 0, 2147483647)
        if ok:
            reason, confirmed = QInputDialog.getText(self, "Correction reason", "Reason")
            if confirmed:
                self.write_requested.emit(correct_focus, (row["id"], seconds, reason, Sample.now()), None)

    def correct_learning(self):
        item = self.history.currentItem()
        if item is None:
            return
        row = item.data(0, Qt.ItemDataRole.UserRole)
        dialog = OutcomeDialog(False, self, correction=True)
        dialog.setWindowTitle("Correct learning outcome")
        dialog.covered.hide()
        dialog.accomplishment.clear()
        dialog.accomplishment.setPlaceholderText("Reason for correction")
        dialog.recall.setCurrentIndex(dialog.recall.findData(row["recall"]))
        dialog.confidence.setCurrentIndex(dialog.confidence.findData(row["confidence"]))
        dialog.difficulty.setCurrentIndex(row["experienced_difficulty"] or 0)

        def accepted():
            def saved(_, error):
                if error:
                    dialog.error.setText(error)
                    dialog.open()
                else:
                    dialog.deleteLater()
            self.write_requested.emit(correct_outcome, (
                row["id"], dialog.recall.currentData(), dialog.confidence.currentData(),
                dialog.difficulty.currentIndex() or None, dialog.accomplishment.text(), Sample.now(),
            ), saved)

        dialog.accepted.connect(accepted)
        dialog.rejected.connect(dialog.deleteLater)
        dialog.open()
