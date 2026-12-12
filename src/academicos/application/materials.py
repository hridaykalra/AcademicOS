"""Resource records and subject/topic links."""

from contextlib import closing
from pathlib import Path
from time import time
from urllib.parse import urlsplit

from .syllabus import ACTIVE_SUBJECTS, _verify_subject
from ..storage.blobs import blob_path, copy_blob
from ..storage.database import connect


def validate_web(locator):
    try:
        parsed = urlsplit(locator)
        if (parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname
                or parsed.username or parsed.password or "\\" in locator
                or any(c.isspace() or ord(c) < 32 for c in locator)):
            raise ValueError
        parsed.port
    except ValueError:
        raise ValueError("Enter an HTTP or HTTPS URL without credentials.") from None
    return locator


def _target(db, subject, topic, coursework=None):
    _verify_subject(db, subject)
    if topic is not None and not db.execute("""SELECT 1 FROM topic t JOIN unit u ON u.id=t.unit
        WHERE t.id=? AND u.subject=? AND t.archived=0 AND u.archived=0 AND NOT EXISTS (
            SELECT 1 FROM topic p WHERE p.id=t.parent_topic AND p.archived=1
        )""", (topic, subject)).fetchone():
        raise ValueError("Choose a topic belonging to this subject.")


def save_material(db, profile, resource, subject, topic, title, kind, locator, tags):
    _target(db, subject, topic)
    title, locator = title.strip(), locator.strip()
    if not title or not locator:
        raise ValueError("Enter a title and a file or link.")
    if resource is not None and not db.execute("""SELECT 1 FROM resource_link
        WHERE resource=?""", (resource,)).fetchone():
        raise ValueError("The material no longer exists.")
    digest = None
    size = None
    if kind == "web":
        validate_web(locator)
    elif kind in ("path", "managed"):
        if kind == "managed" and resource is not None and db.execute(
                "SELECT 1 FROM resource WHERE id=? AND kind='managed' AND locator=?",
                (resource, locator)).fetchone():
            digest = locator
            size = blob_path(profile, digest).stat().st_size
        else:
            try:
                path = Path(locator).expanduser().resolve(strict=True)
                if not path.is_file():
                    raise ValueError("Choose a regular local file.")
            except OSError as error:
                raise ValueError("The selected file could not be opened.") from error
            if kind == "managed":
                digest, size = copy_blob(profile, path)
                locator = digest
            else:
                locator = str(path)
    else:
        raise ValueError("Choose a material type.")
    values = (title, kind, locator, size, digest)
    if resource is None:
        resource = db.execute("""INSERT INTO resource(title,kind,locator,byte_count,digest,created_utc)
            VALUES (?,?,?,?,?,?)""", (*values, int(time()))).lastrowid
    else:
        db.execute("""UPDATE resource SET title=?,kind=?,locator=?,byte_count=?,digest=?
            WHERE id=?""", (*values, resource))
        db.execute("DELETE FROM resource_link WHERE resource=?", (resource,))
        db.execute("DELETE FROM resource_tag WHERE resource=?", (resource,))
    db.execute("INSERT INTO resource_link(resource,subject,topic) VALUES (?,?,?)",
               (resource, subject, topic))
    for label in dict.fromkeys(part.strip() for part in tags.split(",") if part.strip()):
        normalized = label.casefold()
        db.execute("INSERT OR IGNORE INTO tag(label,normalised_label) VALUES (?,?)",
                   (label, normalized))
        tag = db.execute("SELECT id FROM tag WHERE normalised_label=?", (normalized,)).fetchone()[0]
        db.execute("INSERT OR IGNORE INTO resource_tag VALUES (?,?)", (resource, tag))
    return resource


def remove_material(db, resource):
    db.execute("DELETE FROM resource_tag WHERE resource=?", (resource,))
    db.execute("DELETE FROM resource_link WHERE resource=?", (resource,))
    db.execute("DELETE FROM resource WHERE id=?", (resource,))


def material_target(profile, row):
    if row["kind"] == "web":
        return validate_web(row["locator"])
    if row["kind"] == "managed":
        path = blob_path(profile, row["locator"])
    else:
        path = Path(row["locator"])
        if not path.is_absolute():
            raise ValueError("The material does not point to an absolute local path.")
    try:
        path = path.resolve(strict=True)
        if not path.is_file():
            raise OSError
    except OSError:
        raise ValueError("The file is missing. Edit the material to locate a replacement.") from None
    return path


def read_materials(database, subject=None, search=""):
    with closing(connect(database)) as db:
        subjects = [tuple(r) for r in db.execute(
            "SELECT s.id,s.name,t.name " + ACTIVE_SUBJECTS + " ORDER BY t.name,s.name,s.id"
        )]
        keys = {r[0] for r in subjects}
        if subject not in keys:
            subject = subjects[0][0] if subjects else None
        topics = [tuple(r) for r in db.execute("""SELECT t.id,t.title FROM topic t
            JOIN unit u ON u.id=t.unit WHERE u.subject=? AND u.archived=0 AND t.archived=0
            AND NOT EXISTS (SELECT 1 FROM topic p WHERE p.id=t.parent_topic AND p.archived=1)
            ORDER BY u.position,t.position,t.id""", (subject,))]
        rows = [dict(r) for r in db.execute("""SELECT r.*,l.topic,t.title AS topic_title,
            coalesce((SELECT group_concat(g.label,', ') FROM resource_tag rg
                JOIN tag g ON g.id=rg.tag WHERE rg.resource=r.id),'') AS tags
            FROM resource r JOIN resource_link l ON l.resource=r.id
            LEFT JOIN topic t ON t.id=l.topic WHERE l.subject=?
            ORDER BY r.title,r.id""", (subject,))]
        search = search.strip().casefold()
        return subjects, subject, topics, [r for r in rows if not search or
            any(search in (r[key] or "").casefold() for key in ("title","tags","topic_title"))]
