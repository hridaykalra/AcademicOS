"""FocusForge timer, outcome entry and recent session corrections."""

from uuid import uuid4

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from ..application.study import Sample, checkpoint, correct_focus, correct_outcome, finish, resume, start


def duration(seconds):
    minutes, seconds = divmod(max(seconds, 0), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


class OutcomeDialog(QDialog):
    def __init__(self, has_topic, parent):
        super().__init__(parent)
        self.setWindowTitle("Finish study session")
        form = QFormLayout(self)
        self.recall = self.choices(form, "Recall", ("Again", "Hard", "Good", "Easy"))
        self.confidence = self.choices(form, "Confidence", ("Low", "Medium", "High"))
        self.difficulty = self.choices(form, "Difficulty", ("Low", "Medium", "High"))
        self.accomplishment = QLineEdit()
        form.addRow("Accomplishment", self.accomplishment)
        self.covered = QCheckBox("Mark topic covered")
        self.covered.setEnabled(has_topic)
        form.addRow(self.covered)
        self.error = QLabel()
        self.error.setWordWrap(True)
        form.addRow(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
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

    def __init__(self):
        super().__init__()
        self.active = self.anchor = None
        self.leaves = []
        layout = QVBoxLayout(self)
        fields = QFormLayout()
        self.subject = QComboBox()
        self.topic = QComboBox()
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
        layout.addLayout(fields)
        timer_panel=QFrame()
        timer_panel.setObjectName("StudyHero")
        timer_layout=QVBoxLayout(timer_panel)
        timer_layout.setContentsMargins(18,12,18,14)
        timer_layout.setSpacing(6)
        state=QLabel("FOCUSED TIME")
        state.setObjectName("HeroLabel")
        timer_layout.addWidget(state)
        self.clock=QLabel()
        self.clock.setObjectName("FocusClock")
        self.clock.setAccessibleName("Focused time")
        self.clock.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        timer_layout.addWidget(self.clock)
        self.elapsed=QLabel()
        self.elapsed.setObjectName("HeroDetail")
        timer_layout.addWidget(self.elapsed)
        actions=QHBoxLayout()
        self.primary = QPushButton()
        self.primary.setObjectName("Primary")
        self.primary.clicked.connect(self.toggle)
        self.interrupt = QPushButton("&Interrupt")
        self.interrupt.clicked.connect(lambda: self.pause("Interruption"))
        self.finish_button = QPushButton("&Finish")
        self.finish_button.clicked.connect(self.finish_session)
        self.discard = QPushButton("&Discard")
        self.discard.clicked.connect(self.discard_session)
        for button in (self.primary, self.interrupt, self.finish_button, self.discard):
            actions.addWidget(button)
        actions.addStretch()
        timer_layout.addLayout(actions)
        layout.addWidget(timer_panel)
        recent=QLabel("Recent sessions")
        recent.setObjectName("SectionTitle")
        layout.addWidget(recent)
        self.history = QTreeWidget()
        self.history.setAccessibleName("Recent FocusForge sessions")
        self.history.setHeaderLabels(["Recent study", "Focused", "Elapsed"])
        self.history.setRootIsDecorated(False)
        self.history.setColumnWidth(0,270)
        self.history.setColumnWidth(1,130)
        layout.addWidget(self.history)
        correction = QPushButton("Correct focused time")
        correction.clicked.connect(self.correct)
        history_actions=QHBoxLayout()
        history_actions.addWidget(correction)
        outcome = QPushButton("Correct learning outcome")
        outcome.clicked.connect(self.correct_learning)
        history_actions.addWidget(outcome)
        history_actions.addStretch()
        layout.addLayout(history_actions)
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

    def refresh(self, data):
        subjects, self.leaves, sessions = data
        was_active=self.active is not None
        self.active = next((r for r in sessions if r["state"] in ("running", "paused")), None)
        selected = self.active["subject"] if self.active else self.subject.currentData()
        self.subject.blockSignals(True)
        self.subject.clear()
        for key, name, period in subjects:
            self.subject.addItem(f"{name} · {period}", key)
        self.subject.setCurrentIndex(max(0, self.subject.findData(selected)))
        self.subject.blockSignals(False)
        self.choose_subject()
        if self.active:
            self.topic.setCurrentIndex(max(0, self.topic.findData(self.active["topic"])))
            self.goal.setText(self.active["goal"] or "")
            self.purpose.setCurrentIndex(self.purpose.findData(self.active["purpose"]))
        if was_active and not self.active and not self.options.isChecked():
            self.purpose.setCurrentIndex(0)
            self.goal.clear()
        self.history.clear()
        for row in sessions:
            if row["state"] != "finished":
                continue
            item = QTreeWidgetItem([
                row["topic_title"] or row["subject_name"], duration(row["focused"]),
                duration(row["end_utc"] - row["start_utc"]),
            ])
            item.setData(0, Qt.ItemDataRole.UserRole, row)
            self.history.addTopLevelItem(item)
        self.sync()

    def sync(self):
        running = self.active is not None and self.active["state"] == "running"
        self.primary.setText("&Pause" if running else "&Resume" if self.active else "&Start focus session")
        self.primary.setEnabled(bool(self.active) or self.subject.count() > 0)
        for button in (self.interrupt,self.finish_button,self.discard):
            button.setVisible(self.active is not None)
        self.interrupt.setEnabled(running)
        self.finish_button.setEnabled(self.active is not None)
        self.discard.setEnabled(self.active is not None)
        for field in (self.subject, self.topic, self.goal, self.purpose):
            field.setEnabled(self.active is None)
        if running:
            self.timer.start()
        else:
            self.timer.stop()
        self.render_clock()

    def render_clock(self):
        if not self.active:
            self.clock.setText("00:00:00")
            self.elapsed.setText("Ready to start" if self.subject.count()
                                 else "Add a subject in Workspace to start studying.")
            return
        now = Sample.now()
        extra = 0
        if self.active["state"] == "running" and self.anchor:
            extra = min(15, max(0, int(now.monotonic - self.anchor.monotonic)))
        focused = self.active["focused"] + extra
        elapsed = max(focused, now.wall - self.active["start_utc"])
        self.clock.setText(duration(focused))
        state="In progress" if self.active["state"]=="running" else "Paused"
        self.elapsed.setText(f"{state}  ·  Elapsed {duration(elapsed)}")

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
        dialog = OutcomeDialog(False, self)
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
