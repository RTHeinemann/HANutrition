"""SQLite lifecycle primitives. Call only on the owning database worker."""
from contextlib import contextmanager, closing
from functools import wraps
from pathlib import Path
import sqlite3

VERSION = 2
LEGACY_TABLES = {'users', 'meals', 'food_entries', 'food_db'}


def inspect_version(path):
    """Read-only admission, before directories, PRAGMAs, seeds or backup writes."""
    if path == ':memory:' or not Path(path).exists():
        return 'fresh'
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro', uri=True)) as conn:
        version = conn.execute('PRAGMA user_version').fetchone()[0]
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    if version > VERSION or version < 0:
        raise ValueError('Unsupported database version')
    if not tables and version == 0:
        return 'fresh'
    if version == 0 and tables == LEGACY_TABLES:
        return 'legacy'
    if 1 <= version <= VERSION and LEGACY_TABLES <= tables:
        return 'current'
    raise ValueError('Unknown or missing database version/schema')


def atomic(fn):
    @wraps(fn)
    def wrapped(self, *args, **kwargs):
        with transaction(self.get_connection()):
            return fn(self, *args, **kwargs)
    return wrapped


@contextmanager
def transaction(conn):
    """Own the entire write, including commit failures. No implicit adoption."""
    if conn.in_transaction:
        raise RuntimeError('Unexpected open transaction')
    conn.execute('BEGIN IMMEDIATE')
    try:
        yield conn
        conn.commit()
    except BaseException:
        try:
            conn.rollback()
        except BaseException:
            conn.close()  # Poisoned connection must not accept a later request.
        raise
