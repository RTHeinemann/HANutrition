"""SQLite lifecycle primitives. Call only on the owning database worker."""
from contextlib import contextmanager, closing
from functools import wraps
from pathlib import Path
import sqlite3
import shutil
import tempfile

VERSION = 5
LEGACY_TABLES = {'users', 'meals', 'food_entries', 'food_db'}


def _inspect_readonly(path):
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
    if version == 1 and tables == LEGACY_TABLES:
        return 'current'
    if 2 <= version <= VERSION and LEGACY_TABLES <= tables:
        required = {'subjects','identities','identity_scopes','access_grants','foods','food_revisions',
                    'food_nutrients','food_portions','food_shares','diary_meals','diary_entries',
                    'diary_entry_revisions','diary_snapshot_nutrients','goal_revisions','goal_values',
                    'day_status','command_receipts','confirmation_proposals','audit_events','schema_migrations'}
        if version >= 3:
            required |= {'legacy_evidence','legacy_food_links','migration_reports'}
        if version >= 4: required.add('basis_confirmations')
        if version >= 5: required |= {'food_revision_details','food_preferences','nutrient_reviews'}
        if required <= tables:
            with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro', uri=True)) as conn:
                versions={r[0] for r in conn.execute('SELECT version FROM schema_migrations')}
            if versions == set(range(1,version+1)):
                from .integrity import validate_structure
                with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro', uri=True)) as checked:
                    validate_structure(checked,version)
                    checked.row_factory=sqlite3.Row
                    from .migration_admission import validate
                    validate(checked,version)
                return 'current'
    raise ValueError('Unknown or missing database version/schema')


def _header_guard(path):
    with Path(path).open('rb') as stream:
        header=stream.read(100)
    if header.startswith(b'SQLite format 3\x00') and int.from_bytes(header[60:64],'big')>VERSION:
        raise ValueError('Unsupported database version')


def inspect_version(path):
    """Admit read-only, with narrowly scoped hot-journal crash recovery.

    Never recover a newer/unknown schema in-place. A private disposable copy of
    the DB plus rollback journal is used ONLY to validate recovery/admission;
    it is NOT a durable backup and never replaces the source. SQLite performs
    actual journal recovery under its own locks after the recovered schema passes.
    """
    if path == ':memory:' or not Path(path).exists():
        return 'fresh'
    _header_guard(path)
    try:
        return _inspect_readonly(path)
    except sqlite3.OperationalError as error:
        journal=Path(str(path)+'-journal')
        if getattr(error,'sqlite_errorcode',None) not in (sqlite3.SQLITE_READONLY,sqlite3.SQLITE_READONLY_ROLLBACK) or not journal.exists():
            raise
        with tempfile.TemporaryDirectory(prefix='.hanutrition-recovery-',dir=Path(path).parent) as temporary:
            probe=Path(temporary)/'probe.db'
            shutil.copyfile(path,probe)
            shutil.copyfile(journal,str(probe)+'-journal')
            with closing(sqlite3.connect(probe)) as conn:
                conn.execute('PRAGMA user_version').fetchone()  # SQLite recovery on disposable probe only.
            _inspect_readonly(str(probe))  # Reject recovered unknown/future schema before touching source.
        _header_guard(path)
        with closing(sqlite3.connect(path)) as conn:
            conn.execute('PRAGMA user_version').fetchone()  # Atomic, library-owned hot-journal recovery.
        return _inspect_readonly(path)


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
