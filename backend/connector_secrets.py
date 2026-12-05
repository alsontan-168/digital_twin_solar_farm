"""Write-only connector credentials stored as mode-0600 files beside the workspace database."""

import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from .connector_contracts import ConnectorError


def secret_path(path, ref):
    return Path(path).parent / ".connector-secrets" / ref


def load_secret(path, ref):
    if not ref or not re.fullmatch(r"[a-f0-9]{32}", ref):
        return None
    try:
        with os.fdopen(os.open(secret_path(path, ref), os.O_RDONLY | os.O_NOFOLLOW), encoding="ascii") as file:
            if stat.S_IMODE(os.fstat(file.fileno()).st_mode) != 0o600:
                return None
            value = file.read(513)
            return value if valid_secret(value) else None
    except (OSError, UnicodeError):
        return None


def valid_secret(value):
    return bool(value and len(value) <= 512 and all("!" <= char <= "~" for char in value))


class SecretChanges:
    def __init__(self, path):
        self.path = path
        self.created = []
        self.retired = []

    def replace(self, old, value):
        if old:
            self.retired.append(old)
        if value is None:
            return None
        ref = uuid4().hex
        location = secret_path(self.path, ref)
        try:
            location.parent.mkdir(mode=0o700, exist_ok=True)
            with os.fdopen(os.open(location, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="ascii") as file:
                self.created.append(ref)
                os.fchmod(file.fileno(), 0o600)
                file.write(value)
                file.flush()
                os.fsync(file.fileno())
        except OSError:
            raise ConnectorError(503, "secret_storage", "The backend could not save the source credential.") from None
        return ref


@contextmanager
def secret_changes(path):
    changes = SecretChanges(path)
    try:
        yield changes
    except BaseException:
        for ref in changes.created:
            secret_path(path, ref).unlink(missing_ok=True)
        raise
    else:
        for ref in changes.retired:
            secret_path(path, ref).unlink(missing_ok=True)
