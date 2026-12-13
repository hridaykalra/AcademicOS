"""Workspace-scoped daily tasks and opt-in syllabus suggestions."""

from contextlib import closing
from datetime import date
from uuid import uuid4

from .syllabus import active_leaf_subject, set_coverage
from ..storage.database import connect


def local_day():
    return date.today()


def save_task(db, workspace, key, title, day, subject=None, topic=None):
    title=title.strip()
    if not title:
        raise ValueError("Enter a task title.")
    day=date.fromisoformat(day).isoformat()
    if not db.execute("""SELECT 1 FROM semester t JOIN academic_year y ON t.academic_year=y.id
        JOIN course c ON c.id=y.course WHERE t.id=? AND t.archived=0 AND c.archived=0""",
        (workspace,)).fetchone():
        raise ValueError("Create or choose a workspace first.")
    existing = db.execute("SELECT subject,topic FROM daily_task WHERE id=? AND semester=?",
                          (key, workspace)).fetchone() if key is not None else None
    if key is not None and existing is None:
        raise ValueError("This task is no longer available.")
    same_subject = existing is not None and existing["subject"] == subject
    same_link = same_subject and existing["topic"] == topic
    if topic is not None and not same_link and active_leaf_subject(db, topic) != subject:
        raise ValueError("Choose a topic from the selected subject.")
    if subject is not None and not same_subject and not db.execute("""SELECT 1 FROM subject
          WHERE id=? AND semester=? AND archived=0""", (subject, workspace)).fetchone():
        raise ValueError("Choose a subject in this workspace.")
    if key is None:
        return db.execute("""INSERT INTO daily_task(semester,subject,topic,title,due_date)
          VALUES (?,?,?,?,?)""",(workspace,subject,topic,title,day)).lastrowid
    if not db.execute("""UPDATE daily_task SET subject=?,topic=?,title=?,due_date=?
        WHERE id=? AND semester=?""",(subject,topic,title,day,key,workspace)).rowcount:
        raise ValueError("This task is no longer available.")
    return key


def add_topic_task(db, workspace, topic, day=None):
    day=day or local_day().isoformat()
    subject=active_leaf_subject(db,topic)
    title=db.execute("SELECT title FROM topic WHERE id=?",(topic,)).fetchone()[0]
    existing=db.execute("""SELECT id FROM daily_task
        WHERE semester=? AND topic=? AND due_date=? AND done=0""",(workspace,topic,day)).fetchone()
    if existing:
        return existing[0]
    return save_task(db,workspace,None,title,day,subject,topic)


def change_task_state(db,workspace,key,done,cover=False):
    row=db.execute("""SELECT d.topic,
        (SELECT e.coverage FROM topic_event e WHERE e.topic=d.topic AND e.coverage IS NOT NULL
         ORDER BY e.at_utc DESC,e.id DESC LIMIT 1) AS coverage
        FROM daily_task d WHERE d.id=? AND d.semester=?""",(key,workspace)).fetchone()
    if row is None:
        raise ValueError("This task is no longer available.")
    if done and cover:
        if row["topic"] is None:
            raise ValueError("This task has no syllabus topic.")
        if row["coverage"] != "covered":
            set_coverage(db,row["topic"],"covered",uuid4().hex)
        else:
            active_leaf_subject(db, row["topic"])
    db.execute("UPDATE daily_task SET done=? WHERE id=?",(int(done),key))


def delete_task(db,workspace,key):
    db.execute("DELETE FROM daily_task WHERE id=? AND semester=?",(key,workspace))


def read_tasks(database,workspace,day=None, *, include_all=False):
    day=(day or local_day()).isoformat()
    with closing(connect(database)) as db:
        tasks=[dict(row) for row in db.execute("""SELECT d.*,s.name AS subject_name,t.title AS topic_name,u.title AS unit_title,
          (SELECT e.coverage FROM topic_event e WHERE e.topic=d.topic AND e.coverage IS NOT NULL
           ORDER BY e.at_utc DESC,e.id DESC LIMIT 1) AS topic_coverage,
          CASE WHEN current_topic.id IS NOT NULL AND u.archived=0 AND s.archived=0
             AND NOT EXISTS (SELECT 1 FROM topic c WHERE c.parent_topic=t.id AND c.archived=0)
             AND NOT EXISTS (SELECT 1 FROM topic p WHERE p.id=t.parent_topic AND p.archived=1)
               THEN 1 ELSE 0 END AS can_cover
          FROM daily_task d LEFT JOIN subject s ON s.id=d.subject LEFT JOIN topic t ON t.id=d.topic
          LEFT JOIN topic current_topic ON current_topic.id=d.topic AND current_topic.archived=0
          LEFT JOIN unit u ON u.id=t.unit
          WHERE d.semester=? AND (d.due_date=? OR (d.done=0 AND d.due_date<?) OR ?)
          ORDER BY d.done,d.due_date,d.id""",(workspace,day,day,include_all))]
        suggestions=[dict(row) for row in db.execute("""WITH candidates AS (
          SELECT t.id,t.title,s.name AS subject_name,u.title AS unit_title,
            row_number() OVER (PARTITION BY s.id ORDER BY u.position,t.position,t.id) AS turn
          FROM topic t JOIN unit u ON u.id=t.unit JOIN subject s ON s.id=u.subject
          WHERE s.semester=? AND s.archived=0 AND u.archived=0 AND t.archived=0
          AND NOT EXISTS (SELECT 1 FROM topic c WHERE c.parent_topic=t.id AND c.archived=0)
          AND NOT EXISTS (SELECT 1 FROM topic p WHERE p.id=t.parent_topic AND p.archived=1)
          AND coalesce((SELECT e.coverage FROM topic_event e WHERE e.topic=t.id AND e.coverage IS NOT NULL
             ORDER BY e.at_utc DESC,e.id DESC LIMIT 1),'pending') <> 'covered'
          AND NOT EXISTS (SELECT 1 FROM daily_task d WHERE d.semester=s.semester AND d.topic=t.id
             AND (d.due_date=? OR (d.done=0 AND d.due_date<?)))
        ) SELECT * FROM candidates ORDER BY turn,subject_name,id LIMIT 3""",(workspace,day,day))]
        return tasks,suggestions


def task_choices(database,workspace):
    with closing(connect(database)) as db:
        subjects=[tuple(row) for row in db.execute("""SELECT id,name FROM subject
            WHERE semester=? AND archived=0 ORDER BY name,id""",(workspace,))]
        topics=[tuple(row) for row in db.execute("""SELECT t.id,u.subject,t.title,u.title
            FROM topic t JOIN unit u ON u.id=t.unit JOIN subject s ON s.id=u.subject
            WHERE s.semester=? AND s.archived=0 AND u.archived=0 AND t.archived=0
            AND NOT EXISTS (SELECT 1 FROM topic c WHERE c.parent_topic=t.id AND c.archived=0)
            AND NOT EXISTS (SELECT 1 FROM topic p WHERE p.id=t.parent_topic AND p.archived=1)
            ORDER BY u.position,t.position,t.id""",(workspace,))]
        return subjects,topics
