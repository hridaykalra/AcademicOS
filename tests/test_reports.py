from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zoneinfo import ZoneInfo

from academicos.application.reports import read_report
from academicos.application.revisions import calendar_zone
from academicos.application.study import Sample, finish, start
from academicos.application.syllabus import accept_outline, read_syllabus, set_coverage
from academicos.application.workspace import Record, Workspace, save_record
from academicos.engines.analytics import coverage_changes, revision_consistency, split_focus
from academicos.storage.database import initialize


class ReportTests(unittest.TestCase):
    def test_midnight_split_conserves_corrected_focus_on_dst_weekend(self):
        zone=ZoneInfo("Europe/Berlin")
        start=int(datetime(2026,10,24,23,30,tzinfo=zone).timestamp())
        end=int(datetime(2026,10,25,0,30,tzinfo=zone).timestamp())
        self.assertEqual(list(split_focus(start,end,2701,zone)),
                         [(date(2026,10,24),1350),(date(2026,10,25),1351)])

    def test_coverage_and_scheduled_review_denominators(self):
        events=[(1,1,"covered"),(1,3,"pending"),(1,4,"covered"),(1,5,"covered"),(2,6,"covered")]
        self.assertEqual(coverage_changes(events,2),{"first":1,"reopened":1,"again":1})
        first=date(2026,12,14)
        current=first+timedelta(days=1)
        cycles=[(first,first),(first,None),(current,None),(current,current+timedelta(days=1))]
        self.assertEqual(revision_consistency(cycles,first,current,current),(1,2))

    def test_report_reads_finished_subject_and_topic_evidence(self):
        with TemporaryDirectory() as directory:
            db=Path(directory)/"academic.sqlite3"
            initialize(db)
            write=Workspace(db).write
            course=write(save_record,"course",Record(0,"Science",None,False))
            year=write(save_record,"academic_year",Record(0,"Year",course,False,"2026-01-01","2026-12-31"))
            term=write(save_record,"semester",Record(0,"Winter",year,False,"2026-12-01","2026-12-31"))
            subject=write(save_record,"subject",Record(0,"Optics",term,False))
            write(accept_outline,subject,"Waves\n  Refraction","outline")
            topic=read_syllabus(db,subject)[3][0][0]
            day=date(2026,12,14)
            begin=int(datetime(2026,12,14,10,tzinfo=calendar_zone()).timestamp())
            session=write(start,subject,topic,"","learn",Sample(begin,50),"start")
            write(finish,session,Sample(begin,50),Sample(begin+20,70),"good",None,None,"",True,"saved")
            other=write(start,subject,None,"","learn",Sample(begin+30,80),"unused")
            write(finish,other,Sample(begin+30,80),Sample(begin+40,90),None,None,None,"",False,"discard",True)
            report=read_report(db,day,day+timedelta(days=3),term,subject,begin+4*86400)
            self.assertEqual(report["focus"]["days"],{day:20})
            self.assertEqual(report["focus"]["completed"],1)
            self.assertEqual(report["coverage"]["first"],1)
            self.assertEqual(report["reviews"],(0,1))
