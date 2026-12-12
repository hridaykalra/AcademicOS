"""Portable backups for the academic workspace database."""

from contextlib import closing
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from tempfile import NamedTemporaryFile, TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

from .blobs import blob_path, database_blobs
from .database import MIGRATIONS, connect, initialize


MAX_DATABASE_BYTES = 4 * 1024**3
TABLES = ("course", "academic_year", "semester", "subject", "unit", "topic", "daily_task", "pdf_folder", "assignment")


def active_database(profile):
    pointer = profile / "CURRENT"
    if not pointer.exists():
        return profile / "academic.sqlite3"
    name = pointer.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"profile-[0-9a-f]{32}\.sqlite3", name):
        raise RuntimeError("The active profile pointer is invalid.")
    database = profile / name
    if not database.is_file():
        raise RuntimeError("The active profile database is missing.")
    return database


def sync_file(path):
    with path.open("rb") as file:
        os.fsync(file.fileno())


def sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def digest(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def export_profile(database, destination):
    if destination.suffix.lower() != ".zip":
        raise ValueError("Save the backup with a .zip extension.")
    if destination.is_symlink():
        raise ValueError("Choose a backup destination that is not a symbolic link.")
    if destination.exists() and not destination.is_file():
        raise ValueError("Choose a regular file for the backup destination.")
    profile = database.resolve().parent
    reserved = {"CURRENT", "instance.lock", "academic.sqlite3"}
    if destination.resolve().parent == profile and (
        destination.name in reserved or destination.resolve() == database.resolve()
    ):
        raise ValueError("Choose a destination outside the live profile files.")
    if destination.exists() and destination.samefile(database):
        raise ValueError("The backup destination refers to the live database.")
    with TemporaryDirectory(dir=destination.parent, prefix=".academicos-") as directory:
        staging = Path(directory)
        snapshot = staging / "snapshot.sqlite3"
        with closing(connect(database)) as source, closing(sqlite3.connect(snapshot)) as target:
            source.backup(target)
            target.execute("PRAGMA journal_mode = DELETE")
        with closing(connect(snapshot)) as db:
            version = db.execute("SELECT max(version) FROM schema_migration").fetchone()[0]
            blobs = database_blobs(db)
        size = snapshot.stat().st_size
        if size + sum(blobs.values()) > MAX_DATABASE_BYTES or len(blobs) > 49_998:
            raise ValueError("The profile exceeds the supported backup size or file count.")
        manifest = {"format": 2, "schema": version, "size": size, "sha256": digest(snapshot),
                    "blobs": blobs}
        archive = staging / "backup.zip"
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as output:
            output.writestr("manifest.json", json.dumps(manifest))
            output.write(snapshot, "academic.sqlite3")
            for key, length in sorted(blobs.items()):
                path = blob_path(database.parent, key)
                if path.is_symlink() or path.stat().st_size != length or digest(path) != key:
                    raise ValueError("A managed attachment is missing or damaged.")
                output.write(path, f"blobs/{key}")
        with ZipFile(archive) as output:
            if output.testzip() is not None:
                raise ValueError("Backup verification failed.")
        sync_file(archive)
        os.replace(archive, destination)
        sync_directory(destination.parent)


def schema_objects(db):
    return db.execute("""SELECT type, name, tbl_name, sql FROM sqlite_schema
        WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name""").fetchall()


def _extract_verified(archive, name, path, size, checksum):
    if archive.getinfo(name).file_size != size:
        raise ValueError("An archive member has an unexpected size.")
    with archive.open(name) as source, path.open("xb") as output:
        written = 0
        while chunk := source.read(1024**2):
            written += len(chunk)
            if written > size:
                raise ValueError("The archive exceeded its declared size.")
            output.write(chunk)
    if written != size or digest(path) != checksum:
        raise ValueError("An archive member checksum does not match.")


def _staged_blob_directory(staged):
    return staged.with_name(staged.name + ".blobs")


def stage_restore(archive_path, staged):
    from .blobs import DIGEST_PATTERN, MAX_BLOB_BYTES

    with ZipFile(archive_path) as archive:
        names = archive.namelist()
        if (len(names) != len(set(names)) or len(names) > 50_000
                or "manifest.json" not in names or "academic.sqlite3" not in names):
            raise ValueError("The archive must contain exactly one manifest and one database.")
        for member in archive.infolist():
            mode = stat.S_IFMT(member.external_attr >> 16)
            if mode not in (0, stat.S_IFREG) or member.flag_bits & 1:
                raise ValueError("Backup members must be regular, unencrypted files.")
        if archive.getinfo("manifest.json").file_size > 8 * 1024**2:
            raise ValueError("The backup manifest is too large.")
        manifest = json.loads(archive.read("manifest.json"))
        if not isinstance(manifest, dict) or manifest.get("format") not in (1, 2):
            raise ValueError("Unsupported AcademicOS backup format.")
        version = manifest.get("schema")
        if type(version) is not int or not 1 <= version <= len(MIGRATIONS):
            raise ValueError("This backup requires another AcademicOS schema version.")
        blobs = manifest.get("blobs", {}) if manifest["format"] == 2 else {}
        if not isinstance(blobs, dict) or any(
            DIGEST_PATTERN.fullmatch(key) is None or type(size) is not int
            or not 0 <= size <= MAX_BLOB_BYTES for key, size in blobs.items()
        ):
            raise ValueError("The attachment manifest is invalid.")
        if set(names) != {"manifest.json", "academic.sqlite3"} | {f"blobs/{key}" for key in blobs}:
            raise ValueError("Backup members do not match the manifest.")
        size = archive.getinfo("academic.sqlite3").file_size
        if manifest.get("size") != size or not 0 < size <= MAX_DATABASE_BYTES - sum(blobs.values()):
            raise ValueError("The database size does not match the backup manifest or size limit.")
        _extract_verified(archive, "academic.sqlite3", staged, size, manifest.get("sha256"))
        if blobs:
            directory = _staged_blob_directory(staged)
            directory.mkdir(mode=0o700)
            for key, length in blobs.items():
                _extract_verified(archive, f"blobs/{key}", directory / key, length, key)

    with TemporaryDirectory(dir=staged.parent) as directory:
        reference = Path(directory) / "reference.sqlite3"
        initialize(reference, MIGRATIONS[:version])
        with (
            closing(sqlite3.connect(reference)) as expected,
            closing(sqlite3.connect(f"{staged.as_uri()}?mode=ro&immutable=1", uri=True)) as db,
        ):
            db.execute("PRAGMA trusted_schema = OFF")
            if schema_objects(db) != schema_objects(expected):
                raise ValueError("The database contains unexpected schema objects.")
            if (db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                    or db.execute("PRAGMA foreign_key_check").fetchone() is not None):
                raise ValueError("Database integrity checks failed.")
            if database_blobs(db) != blobs:
                raise ValueError("The backup attachments do not match the profile.")
            if db.execute("SELECT count(*) FROM schema_migration").fetchone()[0] != version:
                raise ValueError("The manifest schema does not match the database.")
    initialize(staged)
    with closing(connect(staged)) as db:
        counts = {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                  for table in TABLES}
        counts["managed_files"] = len(blobs)
        counts["external_references"] = db.execute(
            "SELECT count(*) FROM resource WHERE kind='path'").fetchone()[0]
        db.execute("PRAGMA journal_mode = DELETE")
    return counts


def activate_restore(profile, staged):
    replacement = profile / f"profile-{uuid4().hex}.sqlite3"
    sync_file(staged)
    staged_blobs = _staged_blob_directory(staged)
    if staged_blobs.is_dir():
        (profile / "blobs").mkdir(mode=0o700, exist_ok=True)
        for path in staged_blobs.iterdir():
            sync_file(path)
            os.replace(path, blob_path(profile, path.name))
        sync_directory(profile / "blobs")
    os.replace(staged, replacement)
    sync_directory(profile)
    with NamedTemporaryFile(dir=profile, prefix=".current-", delete=False) as file:
        pointer = Path(file.name)
        file.write((replacement.name + "\n").encode("ascii"))
        file.flush()
        os.fsync(file.fileno())
    try:
        os.replace(pointer, profile / "CURRENT")
    finally:
        pointer.unlink(missing_ok=True)
    sync_directory(profile)
    return replacement
