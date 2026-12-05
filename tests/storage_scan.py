"""Read a running app's SQLite files to check that secrets never reach disk."""

from pathlib import Path


def stored_bytes(database: Path, read=Path.read_bytes) -> list[bytes]:
    """Bytes of the database and any side files, reading side files first.

    SQLite removes -wal and -shm files while the app runs. It removes the WAL only after copying it into
    the database, so reading the database last still sees every committed byte. A side file that
    vanishes after listing is skipped; a missing database is an error.
    """
    contents = []
    for path in sorted(database.parent.glob(f"{database.name}-*")):
        try:
            contents.append(read(path))
        except FileNotFoundError:
            continue
    return [*contents, read(database)]
