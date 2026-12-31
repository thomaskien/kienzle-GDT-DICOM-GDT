"""Regular files only, durable staging, no replacing a destination on SMB."""

import ctypes
import errno
import fcntl
import hashlib
import os
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path, limit):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        mode = os.fstat(f.fileno())
        if not stat.S_ISREG(mode.st_mode) or mode.st_size > limit:
            raise OSError("Unzulässige Datei")
        data = f.read(limit + 1)
        if len(data) != mode.st_size:
            raise OSError("Datei während des Lesens geändert")
        return data


def present(path):
    try:
        path.lstat()
        return True
    except FileNotFoundError:
        return False


def move_new(source, target):
    """Linux renameat2 with RENAME_NOREPLACE. Fail closed on unsupported mounts."""
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    if rename(-100, os.fsencode(source), -100, os.fsencode(target), 1):
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            os.fsync(fd)
        except OSError as exc:
            if exc.errno not in (errno.EINVAL, errno.EOPNOTSUPP):
                raise
    finally:
        os.close(fd)


def publish(target, data, *, reuse=False):
    if reuse and present(target):
        if read(target, len(data)) != data:
            raise FileExistsError("Zieldatei mit anderem Inhalt")
        return
    with tempfile.NamedTemporaryFile(
        dir=target.parent, prefix=".kg-", suffix=".part", delete=False
    ) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            if read(tmp, len(data)) != data:
                raise OSError("Rückleseprüfung fehlgeschlagen")
            move_new(tmp, target)
            sync_dir(target.parent)
        finally:
            tmp.unlink(missing_ok=True)


@contextmanager
def exclusive(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / "service.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
