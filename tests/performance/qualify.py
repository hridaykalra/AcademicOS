"""Create or measure a synthetic MVP profile from a project checkout."""

import argparse
from contextlib import closing
from datetime import datetime, timedelta
import json
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter, time

from academicos.application.plans import make_preview, next_block_expiry, next_study_block
from academicos.application.revisions import calendar_zone, read_revisions
from academicos.application.workspace import Workspace
from academicos.storage.database import connect, initialize


def seed(database):
    if database.exists():
        raise ValueError("Choose a new synthetic profile directory.")
    database.parent.mkdir(parents=True, exist_ok=True)
    initialize(database)
    now = int(time())
    today = datetime.fromtimestamp(now, calendar_zone()).date()
    start, end = today - timedelta(days=120), today + timedelta(days=120)
    with closing(connect(database)) as db:
        db.execute("BEGIN")
        db.execute("INSERT INTO course(id,name) VALUES (1,'Sample programme')")
        db.execute("INSERT INTO academic_year VALUES (1,1,'Sample academic year',?,?)",
                   (start.isoformat(), end.isoformat()))
        db.executemany("""INSERT INTO semester(id,academic_year,name,from_date,to_date)
            VALUES (?,1,?,?,?)""", ((i, f"Sample semester {i}", start.isoformat(),
                                     end.isoformat()) for i in range(1, 13)))
        db.executemany("INSERT INTO subject(id,semester,name) VALUES (?,?,?)",
                       ((i, (i-1)//10+1, f"Sample subject {i}") for i in range(1, 121)))
        db.executemany("INSERT INTO unit(id,subject,title,position) VALUES (?,?,'Sample unit',0)",
                       ((i,i) for i in range(1, 121)))
        db.executemany("INSERT INTO topic(id,unit,title,position) VALUES (?,?,?,?)",
                       ((i,(i-1)//50+1,f"Sample topic {i}",i%50) for i in range(1,6001)))
        # Every synthetic session has nonoverlapping segments and five minutes of breaks.
        sessions = []
        segments = []
        for i in range(1,30001):
            topic = (i-1)%6000+1
            opened = now - (30001-i)*1500
            sessions.append((i,(topic-1)//50+1,topic,opened,opened+1200,opened+1200))
            count = 4 if i <= 10_000 else 3
            seconds = 900//count
            segments.extend((i, opened + j*300, opened + j*300 + seconds, seconds)
                            for j in range(count))
        db.executemany("""INSERT INTO study_session(id,subject,topic,start_utc,end_utc,state,purpose,
            last_checkpoint_utc,zone) VALUES (?,?,?,?,?,'finished','learn',?,'UTC')""", sessions)
        db.executemany("""INSERT INTO focus_segment(study_session,start_utc,end_utc,focused_seconds)
            VALUES (?,?,?,?)""", segments)
        db.executemany("INSERT INTO outcome(study_session,recall) VALUES (?,'good')",
                       ((i,) for i in range(1,30001)))
        db.executemany("""INSERT INTO revision_schedule(topic,stage,due_date,last_evidence_utc,reason,
            policy_version) VALUES (?,0,?,?,'Latest recall: Good',1)""",
            ((i,today.isoformat(),now-86400) for i in range(1,6001)))
        db.executemany("""INSERT INTO availability(semester,weekday,start_min,end_min)
            VALUES (12,?,1020,1260)""", ((i,) for i in range(1,8)))
        db.executemany("""INSERT INTO exam(subject,title,exam_date,zone,scope_mode)
            VALUES (?,'Sample exam',?,?,'whole')""",
            ((i,(today+timedelta(days=5+i%8)).isoformat(),str(calendar_zone()))
             for i in range(111,121)))
        db.executemany("""INSERT INTO study_plan(id,semester,made_utc,as_of_utc,horizon_end_date,
            input_revision,algorithm_version,state,cause) VALUES (?,?,?,?,?,0,1,'current','sample')""",
            ((i,i,now,now,today.isoformat()) for i in range(1,13)))
        db.executemany("""INSERT INTO plan_block(id,subject,topic,start_utc,end_utc,purpose,status,
            reason_json) VALUES (?,?,?,?,?,'learn','fulfilled','"Sample study"')""",
            ((i, ((i-1)%6000)//50+1, (i-1)%6000+1, now-i*1500, now-i*1500+1200)
             for i in range(1,40001)))
        db.executemany("INSERT INTO plan_member VALUES (?,?)",
                       ((((i-1)%6000)//500+1,i) for i in range(1,40001)))
        db.execute("INSERT INTO setting VALUES ('active_semester','12')")
        db.execute("COMMIT")


def measure(database, repetitions):
    def today():
        Workspace(database).snapshot()
        read_revisions(database, 12, limit=100)
        next_study_block(database, 12)
        next_block_expiry(database)

    for name, operation in (("Today data", today), ("14-day preview", lambda: make_preview(database, 12))):
        samples = []
        for _ in range(repetitions):
            start = perf_counter()
            operation()
            samples.append((perf_counter()-start)*1000)
        print(json.dumps({"operation": name, "runs": repetitions,
                          "median_ms": round(median(samples), 1),
                          "p95_ms": round(quantiles(samples, n=100, method="inclusive")[94], 1)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--seed", action="store_true")
    parser.add_argument("--runs", type=int, default=30, choices=range(2, 101), metavar="2–100")
    options = parser.parse_args()
    if options.seed:
        seed(options.database)
    else:
        measure(options.database, options.runs)
