from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from academicos.application.revisions import read_revisions
from academicos.application.study import (
    Sample, checkpoint, correct_focus, correct_outcome, finish, read_study, recover, resume, start,
)
from academicos.application.syllabus import accept_outline, read_syllabus
from academicos.application.workspace import Record, Workspace, save_record
from academicos.storage.database import initialize


class StudyTests(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.database = Path(d.name) / "academic.sqlite3"
        initialize(self.database)
        self.write = Workspace(self.database).write
        course = self.write(save_record, "course", Record(0, "Physics", None, False))
        year = self.write(save_record, "academic_year",
                          Record(0, "Year", course, False, "2026-01-01", "2026-12-31"))
        term = self.write(save_record, "semester",
                          Record(0, "Term", year, False, "2026-01-01", "2026-12-31"))
        self.subject = self.write(save_record, "subject", Record(0, "Optics", term, False))
        self.write(accept_outline, self.subject, "Waves\n  Light", "outline")
        self.topic = read_syllabus(self.database, self.subject)[3][0][0]

    def begin(self):
        return self.write(start, self.subject, self.topic, "Explain refraction",
                          "learn", Sample(1000, 10), "start")

    def test_pause_resume_finish_and_correct(self):
        session = self.begin()
        self.assertEqual(self.begin(), session)
        self.write(checkpoint, session, Sample(1000, 10), Sample(1010, 20), True, "Break")
        self.write(resume, session, Sample(1015, 25))
        args = (session, Sample(1015, 25), Sample(1020, 30), "hard", "low", 3,
                "Practised sketching rays", True, "finish")
        self.assertEqual(self.write(finish, *args), self.write(finish, *args))
        row = read_study(self.database)[2][0]
        self.assertEqual((row["focused"], row["end_utc"] - row["start_utc"]), (15, 20))
        self.assertEqual(read_syllabus(self.database, self.subject)[3][0][-1], "pending")
        self.write(correct_focus, session, 12, "Three seconds were setup", Sample(1025, 35))
        self.assertEqual(read_study(self.database)[2][0]["focused"], 12)

    def test_restart_credits_only_checkpoint(self):
        session = self.begin()
        self.write(checkpoint, session, Sample(1000, 10), Sample(1015, 25))
        self.write(recover)
        self.write(recover)
        row = read_study(self.database)[2][0]
        self.assertEqual((row["state"], row["focused"]), ("paused", 15))
        self.write(finish, session, None, Sample(1300, 300), None, None, None,
                   "", False, "finish-late")
        self.assertEqual(read_study(self.database)[2][0]["focused"], 15)

    def test_sleep_gap_pauses_without_credit(self):
        session = self.begin()
        self.assertTrue(self.write(checkpoint, session, Sample(1000, 10), Sample(1600, 11)))
        row = read_study(self.database)[2][0]
        self.assertEqual((row["state"], row["focused"]), ("paused", 0))

    def test_finished_outcome_replays_after_correction(self):
        session = self.begin()
        self.write(finish, session, Sample(1000, 10), Sample(1020, 30), "easy", None, None,
                   "", True, "finished-with-recall")
        row = read_revisions(self.database)[0][0]
        self.assertEqual(row["reason"], "Latest recall: Easy")
        self.write(correct_outcome, session, "again", None, None, "Misclicked", Sample(1025, 35))
        revised = read_revisions(self.database)[0][0]
        self.assertEqual(revised["reason"], "Latest recall: Again")
        self.assertLess(revised["due_date"], row["due_date"])

    def test_killed_writer_leaves_last_checkpoint_recoverable(self):
        from subprocess import PIPE, Popen
        import sys

        script = """
import sys
from pathlib import Path
from academicos.application.study import Sample, start, checkpoint
from academicos.application.workspace import Workspace
write = Workspace(Path(sys.argv[1])).write
session = write(start, int(sys.argv[2]), int(sys.argv[3]), "", "learn",
                Sample(1000, 10), "crash-start")
write(checkpoint, session, Sample(1000, 10), Sample(1015, 25))
print("checkpoint", flush=True)
sys.stdin.read()
"""
        with Popen([sys.executable, "-c", script, str(self.database), str(self.subject),
                    str(self.topic)], stdin=PIPE, stdout=PIPE, stderr=PIPE, text=True) as process:
            try:
                from select import select
                ready, _, _ = select([process.stdout], [], [], 5)
                self.assertTrue(ready)
                self.assertEqual(process.stdout.readline().strip(), "checkpoint")
            finally:
                process.kill()
                process.wait(timeout=5)
        self.write(recover)
        row = read_study(self.database)[2][0]
        self.assertEqual((row["state"], row["focused"]), ("paused", 15))
