"""Resource records and subject/topic links."""

from contextlib import closing
from pathlib import Path
import os
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from time import time
from urllib.parse import urlsplit

from .syllabus import _verify_subject, workspace_subjects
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
    if coursework is not None and (topic is not None or not db.execute(
        "SELECT 1 FROM coursework WHERE id=? AND subject=? AND archived=0",(coursework,subject)
    ).fetchone()):
        raise ValueError("Choose coursework belonging to this subject or a syllabus topic.")
    if topic is not None and not db.execute("""SELECT 1 FROM topic t JOIN unit u ON u.id=t.unit
        WHERE t.id=? AND u.subject=? AND t.archived=0 AND u.archived=0 AND NOT EXISTS (
            SELECT 1 FROM topic p WHERE p.id=t.parent_topic AND p.archived=1
        )""", (topic, subject)).fetchone():
        raise ValueError("Choose a topic belonging to this subject.")


def _insert_resource(db, title, kind, locator, size, digest):
    return db.execute("""INSERT INTO resource(title,kind,locator,byte_count,digest,created_utc)
        VALUES (?,?,?,?,?,?)""", (title, kind, locator, size, digest, int(time()))).lastrowid


def save_material(db, profile, resource, subject, topic, title, kind, locator, tags, coursework=None):
    _target(db, subject, topic, coursework)
    title, locator = title.strip(), locator.strip()
    if not title or not locator:
        raise ValueError("Enter a title and a file or link.")
    if resource is not None and not db.execute("""SELECT 1 FROM resource_link
        WHERE resource=? AND subject=?""", (resource, subject)).fetchone():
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
        resource = _insert_resource(db, *values)
        db.execute("INSERT INTO resource_link(resource,subject,topic,coursework) VALUES (?,?,?,?)",
                   (resource, subject, topic, coursework))
    else:
        db.execute("""UPDATE resource SET title=?,kind=?,locator=?,byte_count=?,digest=?
            WHERE id=?""", (*values, resource))
        db.execute("UPDATE resource_link SET topic=?, coursework=? WHERE resource=? AND subject=?",
                   (topic, coursework, resource, subject))
        db.execute("DELETE FROM resource_tag WHERE resource=?", (resource,))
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
        if row["kind"] == "managed":
            raise ValueError("The stored copy is missing. Restore a backup containing it or upload the original PDF again.") from None
        raise ValueError("The referenced file is missing. Use Relink file to locate it again.") from None
    return path


def read_materials(database, subject=None, search="", *, include_coursework=False,
                   active_only=False, subjects_only=False):
    with closing(connect(database)) as db:
        subjects = workspace_subjects(db, active_only)
        keys = {r[0] for r in subjects}
        if subject not in keys:
            subject = subjects[0][0] if subjects else None
        if subjects_only:
            result = (subjects, subject, [], [])
            return (*result, []) if include_coursework else result
        topics = [tuple(r) for r in db.execute("""SELECT t.id,t.title FROM topic t
            JOIN unit u ON u.id=t.unit WHERE u.subject=? AND u.archived=0 AND t.archived=0
            AND NOT EXISTS (SELECT 1 FROM topic p WHERE p.id=t.parent_topic AND p.archived=1)
            ORDER BY u.position,t.position,t.id""", (subject,))]
        rows = [dict(r) for r in db.execute("""SELECT r.*,l.topic,l.coursework,l.pdf_folder,t.title AS topic_title,w.title AS coursework_title,
            coalesce((SELECT group_concat(g.label,', ') FROM resource_tag rg
                JOIN tag g ON g.id=rg.tag WHERE rg.resource=r.id),'') AS tags
            FROM resource r JOIN resource_link l ON l.resource=r.id
            LEFT JOIN topic t ON t.id=l.topic LEFT JOIN coursework w ON w.id=l.coursework
            WHERE l.subject=?
            ORDER BY r.title,r.id""", (subject,))]
        search = search.strip().casefold()
        filtered = [r for r in rows if not search or any(
            search in (r[key] or "").casefold()
            for key in ("title","tags","topic_title","coursework_title"))]
        if include_coursework:
            tasks = [tuple(r) for r in db.execute("""SELECT id,title FROM coursework
                WHERE subject=? AND archived=0 ORDER BY title,id""",(subject,))]
            return subjects,subject,topics,filtered,tasks
        return subjects,subject,topics,filtered


def library_file_counts(database, workspace):
    with closing(connect(database)) as db:
        return dict(db.execute("""SELECT l.subject, count(DISTINCT l.resource)
            FROM resource_link l JOIN subject s ON s.id=l.subject
            WHERE s.semester=? AND s.archived=0 GROUP BY l.subject""", (workspace,)))


def add_pdfs(db, profile, subject, filenames, folder=None):
    _verify_subject(db, subject)
    if folder is not None:
        _folder(db, subject, folder)
    paths = []
    for name in filenames:
        path = Path(name).expanduser()
        if path.suffix.casefold() != ".pdf":
            raise ValueError(f"Choose a PDF file. “{path.name}” has a different extension.")
        try:
            resolved = path.resolve(strict=True)
            if not resolved.is_file():
                raise OSError()
            with resolved.open("rb") as file:
                if not file.read(8).startswith(b"%PDF-"):
                    raise ValueError(f"{path.name} is not a readable PDF.")
        except OSError as error:
            raise ValueError(f"Could not read “{path.name}”. Check the file location and permissions.") from error
        paths.append(resolved)
    # Match within the destination only. Existing libraries can already contain
    # different documents with the same displayed name.
    existing = {}
    for title, digest in db.execute("""SELECT r.title, r.digest FROM resource r
            JOIN resource_link l ON l.resource=r.id WHERE l.subject=? AND l.pdf_folder IS ?""",
            (subject, folder)):
        existing.setdefault(title.casefold().removesuffix(".pdf"), set()).add(digest)

    added = []
    for path in paths:
        digest, size = copy_blob(profile, path)
        title = path.stem
        suffix = 1
        while title.casefold() in existing:
            if digest in existing[title.casefold()]:
                break
            suffix += 1
            title = f"{path.stem} ({suffix})"
        else:
            key = _insert_resource(db, title, "managed", digest, size, digest)
            db.execute("INSERT INTO resource_link(resource,subject,pdf_folder) VALUES (?,?,?)",
                       (key, subject, folder))
            existing[title.casefold()] = {digest}
            added.append(key)
    return added


def _folder(db,subject,key):
    _verify_subject(db,subject)
    if not db.execute("SELECT 1 FROM pdf_folder WHERE id=? AND subject=?",(key,subject)).fetchone():
        raise ValueError("This folder is no longer available in the subject.")


def save_pdf_folder(db,subject,name,key=None):
    _verify_subject(db,subject)
    name=name.strip()
    if not name:
        raise ValueError("Enter a folder name.")
    if db.execute("SELECT 1 FROM pdf_folder WHERE subject=? AND name=? AND id IS NOT ?",
                  (subject, name, key)).fetchone():
        raise ValueError(f"A folder named “{name}” already exists in this subject.")
    if key is None:
        return db.execute("INSERT INTO pdf_folder(subject,name) VALUES (?,?)",(subject,name)).lastrowid
    _folder(db,subject,key)
    db.execute("UPDATE pdf_folder SET name=? WHERE id=?",(name,key))
    return key


def read_pdf_folders(database,subject):
    with closing(connect(database)) as db:
        return [tuple(row) for row in db.execute(
            "SELECT id,name FROM pdf_folder WHERE subject=? ORDER BY name,id",(subject,))]


def remove_subject_pdf(db,subject,key,folder=None):
    _verify_subject(db,subject)
    removed = db.execute("DELETE FROM resource_link WHERE resource=? AND subject=? AND pdf_folder IS ?",
                         (key, subject, folder))
    if not removed.rowcount:
        raise ValueError("This file is no longer in this folder.")
    if not db.execute("SELECT 1 FROM resource_link WHERE resource=?",(key,)).fetchone():
        remove_material(db,key)


def remove_pdf_folder(db,subject,key):
    _folder(db,subject,key)
    for row in db.execute("SELECT resource FROM resource_link WHERE pdf_folder=?",(key,)).fetchall():
        remove_subject_pdf(db,subject,row[0],key)
    db.execute("DELETE FROM pdf_folder WHERE id=?",(key,))


def rename_subject_pdf(db,subject,key,title):
    _verify_subject(db,subject)
    if not title.strip():
        raise ValueError("Enter a PDF name.")
    if not db.execute("SELECT 1 FROM resource_link WHERE resource=? AND subject=?",
                      (key,subject)).fetchone():
        raise ValueError("This PDF is no longer available in the subject.")
    db.execute("UPDATE resource SET title=? WHERE id=?",(title.strip(),key))


def download_pdf(profile,row,destination):
    source=material_target(profile,row)
    destination=Path(destination)
    if not isinstance(source,Path) or destination.suffix.casefold()!=".pdf" or destination.is_symlink():
        raise ValueError("Choose a regular destination with a .pdf extension.")
    if destination.exists() and source.samefile(destination):
        raise ValueError("Choose a different destination.")
    with source.open("rb") as original:
        if not original.read(8).startswith(b"%PDF-"):
            raise ValueError("This file is not a readable PDF.")
        original.seek(0)
        with NamedTemporaryFile(dir=destination.parent,prefix=".academicos-pdf-",delete=False) as draft:
            staged=Path(draft.name)
            try:
                copyfileobj(original,draft)
                draft.flush()
                os.fsync(draft.fileno())
                draft.close()
                os.replace(staged,destination)
            finally:
                staged.unlink(missing_ok=True)
