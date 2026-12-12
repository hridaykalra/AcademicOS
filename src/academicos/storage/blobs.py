"""Immutable, digest-addressed local attachments."""

from hashlib import sha256
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile

MAX_BLOB_BYTES = 512 * 1024**2
DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}")


def blob_path(profile: Path, digest: str) -> Path:
    if DIGEST_PATTERN.fullmatch(digest) is None:
        raise ValueError("The attachment digest is invalid.")
    return profile / "blobs" / digest


def copy_blob(profile: Path, source: Path) -> tuple[str, int]:
    blob_directory = profile / "blobs"
    blob_directory.mkdir(mode=0o700, exist_ok=True)
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    fd = os.open(source, flags)
    digest, size = sha256(), 0
    with os.fdopen(fd, "rb") as input_file:
        metadata = os.fstat(input_file.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > MAX_BLOB_BYTES:
            raise ValueError("Choose a regular file up to 512 MiB.")
        with NamedTemporaryFile(dir=blob_directory, prefix=".attachment-", delete=False) as out:
            temporary = Path(out.name)
            try:
                while chunk := input_file.read(1024**2):
                    size += len(chunk)
                    if size > MAX_BLOB_BYTES:
                        raise ValueError("The attachment exceeds 512 MiB.")
                    digest.update(chunk)
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
                key = digest.hexdigest()
                os.replace(temporary, blob_path(profile, key))
                directory_fd = os.open(blob_directory, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
                return key, size
            finally:
                temporary.unlink(missing_ok=True)


def database_blobs(db) -> dict[str, int]:
    if not db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='resource'").fetchone():
        return {}
    blobs = {}
    for key, count in db.execute("SELECT digest,byte_count FROM resource WHERE kind='managed'"):
        if (not isinstance(key, str) or DIGEST_PATTERN.fullmatch(key) is None
                or type(count) is not int or not 0 <= count <= MAX_BLOB_BYTES
                or (key in blobs and blobs[key] != count)):
            raise ValueError("The database contains invalid attachment metadata.")
        blobs[key] = count
    return blobs
