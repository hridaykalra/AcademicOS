from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from academicos.adapters.ical import CalendarEvent, render_calendar, write_calendar
from academicos.application.calendar_export import calendar_items
from academicos.application.plans import make_preview, save_availability
from academicos.application.revisions import calendar_zone
from academicos.application.syllabus import accept_outline
from academicos.application.timetable import (
    attendance_totals, class_occurrences, mark_attendance, save_rule, set_exception,
)
from academicos.application.workspace import Record, Workspace, save_record
from academicos.storage.database import connect, initialize


class TimetableTests(unittest.TestCase):
    def setUp(self):
        directory=TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database=Path(directory.name)/"academic.sqlite3"
        initialize(self.database)
        self.write=Workspace(self.database).write
        course=self.write(save_record,"course",Record(0,"Science",None,False))
        year=self.write(save_record,"academic_year",
                        Record(0,"Year",course,False,"2026-01-01","2026-12-31"))
        self.term=self.write(save_record,"semester",
                            Record(0,"Winter",year,False,"2026-12-01","2026-12-31"))
        self.subject=self.write(save_record,"subject",Record(0,"Physics",self.term,False))
        self.rule=self.write(save_rule,None,self.subject,"Optics","Lab A",1,1080,1140,
                             "2026-12-01","2026-12-31")

    def test_classes_take_capacity_and_moving_one_invalidates_the_preview(self):
        self.write(accept_outline,self.subject,"Optics\n  Lenses","outline")
        self.write(save_availability,self.term,None,1,"",1080,1140,"weekly")
        now=int(datetime(2026,12,14,16,tzinfo=calendar_zone()).timestamp())
        before=make_preview(self.database,self.term,now=now)
        self.assertEqual(before.allocations,())
        self.write(set_exception,self.rule,"2026-12-14","move","2026-12-15",1080,1140)
        after=make_preview(self.database,self.term,now=now)
        self.assertNotEqual(before.revision,after.revision)
        self.assertTrue(after.allocations)

    def test_move_preserves_attendance_and_cancel_is_excluded(self):
        self.write(set_exception,self.rule,"2026-12-14","move","2026-12-15",1080,1140)
        end=int(datetime(2027,1,1,tzinfo=calendar_zone()).timestamp())
        for day,mark in (("2026-12-07","present"),("2026-12-14","absent"),("2026-12-21","excused")):
            self.write(mark_attendance,self.rule,day,mark,end)
        with closing(connect(self.database)) as db:
            rows=class_occurrences(db,date(2026,12,1),date(2026,12,31),self.term,lookup_marks=True)
            outside=class_occurrences(db,date(2026,12,15),date(2026,12,15),self.term,lookup_marks=True)
        self.assertEqual(outside[0].original,date(2026,12,14))
        self.assertEqual(outside[0].mark,"absent")
        self.assertEqual(attendance_totals(rows,end)[self.subject],
                         {"present":1,"absent":1,"excused":1,"unknown":1})
        self.write(set_exception,self.rule,"2026-12-14","cancel")
        with closing(connect(self.database)) as db:
            rows=class_occurrences(db,date(2026,12,1),date(2026,12,31),self.term,lookup_marks=True)
        self.assertEqual(attendance_totals(rows,end)[self.subject]["absent"],0)

    def test_calendar_preserves_uid_on_move_and_omits_cancellation(self):
        start,end=date(2026,12,14),date(2026,12,20)
        original=calendar_items(self.database,self.term,start,end,{"classes"})[0]
        self.write(set_exception,self.rule,"2026-12-14","move","2026-12-15",600,660)
        moved=calendar_items(self.database,self.term,start,end,{"classes"})[0]
        self.assertEqual(moved.uid,original.uid)
        self.assertNotEqual(moved.start,original.start)
        self.write(set_exception,self.rule,"2026-12-14","cancel")
        self.assertEqual(calendar_items(self.database,self.term,start,end,{"classes"}),[])

    def test_ical_text_folding_and_all_day_end(self):
        event=CalendarEvent("a@example.test","é"*65+", a; b\nnew line",date(2026,12,14))
        data=render_calendar([event],0)
        self.assertTrue(all(len(line)<=75 for line in data.split(b"\r\n")))
        decoded=data.replace(b"\r\n ",b"").decode()
        self.assertIn("DTEND;VALUE=DATE:20261215",decoded)
        self.assertIn(r"\, a\; b\nnew line",decoded)
        path=self.database.parent/"test.ics"
        write_calendar(path,data)
        self.assertEqual(path.read_bytes(),data)
