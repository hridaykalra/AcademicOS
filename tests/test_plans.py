from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zoneinfo import ZoneInfo

from academicos.application.plans import (
    _local, apply_preview, edit_block, expire_blocks, make_preview, read_plan, save_availability, save_exam,
)
from academicos.application.revisions import calendar_zone
from academicos.application.study import Sample, finish, start
from academicos.application.syllabus import accept_outline, read_syllabus
from academicos.application.workspace import Record, Workspace, save_record, select_semester
from academicos.engines.planner import Work, allocate
from academicos.storage.database import initialize


class PlannerEngineTests(unittest.TestCase):
    def test_gap_boundaries_and_ambiguous_wall_time(self):
        zone = ZoneInfo("Europe/Berlin")
        spring = date(2026, 3, 29)
        self.assertEqual(_local(spring, 150, zone), _local(spring, 180, zone))
        autumn = date(2026, 10, 25)
        self.assertEqual(_local(autumn, 180, zone) - _local(autumn, 150, zone), 90)

    def test_earlier_exam_keeps_its_capacity_when_both_cannot_fit(self):
        local_day = lambda _: date(2026, 12, 14)
        algebra = Work(1, 1, "Algebra", "learn", 50, 0, cutoff=100)
        optics = Work(2, 2, "Optics", "learn", 50, 1, cutoff=200)
        result, remainder = allocate([(0, 60)], [algebra, optics], 25, local_day, horizon_end=250)
        self.assertEqual([(b.work.topic, b.start, b.end) for b in result],
                         [(1, 0, 25), (1, 30, 55)])
        self.assertEqual([(w.topic, w.demand) for w in remainder], [(2, 50)])
        result, remainder = allocate([(0, 60), (100, 160)], [algebra, optics], 25, local_day,
                                     horizon_end=250)
        self.assertEqual([b.work.topic for b in result], [1, 1, 2, 2])
        self.assertEqual(remainder, ())


class PlannerWorkflowTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "academic.sqlite3"
        initialize(self.database)
        self.write = Workspace(self.database).write
        course = self.write(save_record, "course", Record(0, "Physics", None, False))
        year = self.write(save_record, "academic_year",
                          Record(0, "Year", course, False, "2026-01-01", "2026-12-31"))
        self.term = self.write(save_record, "semester",
                          Record(0, "Term", year, False, "2026-01-01", "2026-12-31"))
        self.write(select_semester, self.term)
        self.subject = self.write(save_record, "subject", Record(0, "Optics", self.term, False))
        self.write(accept_outline, self.subject, "Waves\n  Light", "outline")
        self.topic = read_syllabus(self.database, self.subject)[3][0][0]
        self.now = int(datetime(2026, 12, 14, 16, tzinfo=calendar_zone()).timestamp())
        self.exam = self.write(save_exam, None, self.subject, "Optics final", "2026-12-16",
                              None, [self.topic])
        self.write(save_availability, self.term, None, 1, "", 1080, 1150, "weekly")
        self.write(save_availability, self.term, None, 2, "", 1080, 1150, "weekly")

    def preview(self, now=None):
        return make_preview(self.database, self.term, now=self.now if now is None else now)

    def test_apply_start_finish_and_repair_after_miss(self):
        proposal = self.preview()
        self.assertEqual(proposal, self.preview())
        self.assertEqual(len(proposal.allocations), 2)
        apply = (apply_preview, proposal, "plan")
        self.assertEqual(self.write(*apply, self.now), self.write(*apply, self.now))
        block, later = read_plan(self.database)[-1]
        start_at = block["start_utc"]
        session = self.write(start, self.subject, self.topic, "", "learn", Sample(start_at, 10),
                             "session", block["id"])
        self.write(finish, session, Sample(start_at, 10), Sample(start_at + 10, 20), "good", None,
                   None, "Studied rays", True, "finish")
        self.assertEqual(read_plan(self.database)[-1][0]["status"], "fulfilled")

    def test_committed_miss_and_stale_preview(self):
        proposal = self.preview()
        self.write(save_exam, self.exam, self.subject, "Moved exam", "2026-12-15",
                   None, [self.topic])
        with self.assertRaisesRegex(ValueError, "stale"):
            self.write(apply_preview, proposal, "old", self.now)
        self.write(apply_preview, self.preview(), "fresh", self.now)
        first = read_plan(self.database)[-1][0]
        now = first["end_utc"]
        self.write(expire_blocks, now)
        repaired = self.preview(now)
        self.write(apply_preview, repaired, "repair", now)
        history = read_plan(self.database)[-1]
        self.assertTrue(any(b["id"] == first["id"] and b["status"] == "missed" for b in history))

    def test_pin_conflict_remains_visible_after_availability_change(self):
        self.write(apply_preview, self.preview(), "first", self.now)
        first = read_plan(self.database)[-1][0]
        self.write(edit_block, first["id"], "pin", self.now)
        self.write(save_availability, self.term, None, 1, "2026-12-14", 1080, 1200, "busy")
        changed = self.preview()
        self.assertIn(first["id"], changed.retained)
        self.assertIn("Pinned block", changed.conflicts[0])
