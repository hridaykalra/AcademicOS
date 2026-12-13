"""Workspace assignment checklists."""

from contextlib import closing

from ..storage.database import connect


def read_assignments(database, workspace):
    with closing(connect(database)) as db:
        return [dict(row) for row in db.execute(
            "SELECT id, title, done FROM assignment WHERE semester=? ORDER BY done, id", (workspace,)
        )]


def save_assignment(db, workspace, key, title):
    title = title.strip()
    if not title:
        raise ValueError("Enter an assignment title.")
    if key is None:
        db.execute("INSERT INTO assignment(semester,title) VALUES (?,?)", (workspace, title))
    else:
        updated = db.execute("UPDATE assignment SET title=? WHERE semester=? AND id=?", (title, workspace, key))
        if not updated.rowcount:
            raise ValueError("This assignment is no longer in this workspace.")


def check_assignment(db, workspace, key, done):
    updated = db.execute("UPDATE assignment SET done=? WHERE semester=? AND id=?", (int(done), workspace, key))
    if not updated.rowcount:
        raise ValueError("This assignment is no longer in this workspace.")


def delete_assignment(db, workspace, key):
    db.execute("DELETE FROM assignment WHERE semester=? AND id=?", (workspace, key))
