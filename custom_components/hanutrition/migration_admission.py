"""Read-only functional admission for historical v3 and unverified v3→v5 paths.

Validated v4/v5 originals do not become an ongoing legacy data dependency.
No original data or existing evidence is repaired. A successful retrospective
check may be attested in migration metadata only, after verified backup.
"""
import json
from .migration import MigrationError, preflight


def report(c, version):
    row=c.execute('SELECT report_json FROM migration_reports WHERE version=?',(version,)).fetchone()
    if row is None:return {}
    try:
        value=json.loads(row[0])
        if not isinstance(value,dict):raise ValueError
        return value
    except (ValueError,TypeError):
        raise MigrationError({'errors':[{'code':'invalid_migration_provenance','category':'functional'}]}) from None


def retrospective_required(c):
    current=report(c,5)
    return (current.get('from_version')==3 and not current.get('functional_preflight')
            and 'source_counts' not in report(c,4))


def validate(c, version):
    if version<3:return
    if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or c.execute('PRAGMA foreign_key_check').fetchall():
        raise MigrationError({'errors':[{'code':'sqlite_integrity','category':'sqlite_integrity'}]})
    if version==3 or (version==5 and retrospective_required(c)):
        return preflight(c)


def attest(c, checked, backup_name):
    current=report(c,5)
    current.update(functional_preflight='retrospective_v3_to_v4',
                   retrospective_admission={'report':checked,'backup_file':backup_name})
    c.execute('UPDATE migration_reports SET report_json=? WHERE version=5',(json.dumps(current,sort_keys=True),))
    c.execute("INSERT INTO audit_events(operation,result) VALUES('migration:retrospective_v3_admission','ok')")
