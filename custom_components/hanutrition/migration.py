"""Conservative, atomic legacy conversion. No name/active/order identity inference."""
from contextlib import closing
from datetime import date
import json
import math
from pathlib import Path
import sqlite3
from uuid import uuid4
from .integrity import canonical_date

LEGACY_COLUMNS = {
 'users': {'id','name','email','goal_calories','goal_protein','goal_carbs','goal_fat','active','created_at'},
 'meals': {'id','user_id','meal_type','meal_date','notes','created_at'},
 'food_entries': {'id','meal_id','food_name','calories','protein','carbs','fat','serving_g','serving_unit','quantity'},
 'food_db': {'name','calories','protein','carbs','fat','serving_g','serving_unit'},
}
NUTRIENTS = {'calories':('energy_kcal','kcal','energy'), 'protein':('protein','g','protein'),
             'carbs':('legacy_carbohydrate','g','unknown_available_or_total'), 'fat':('fat','g','fat')}


class MigrationError(ValueError):
    def __init__(self, report):
        super().__init__('Legacy migration preflight/integrity failed; original retained')
        self.report = report


def preflight(c):
    report={'source_counts':{},'source_sums':{},'warnings':{},'errors':[]}
    for table, columns in LEGACY_COLUMNS.items():
        actual={r[1] for r in c.execute(f'PRAGMA table_info({table})')}
        if actual != columns:
            report['errors'].append({'table':table,'code':'unknown_columns'})
    if report['errors']:
        for error in report['errors']: error.setdefault('category','sqlite_integrity' if error['code']=='integrity_check' else 'functional')
        raise MigrationError(report)
    if c.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
        report['errors'].append({'code':'integrity_check'})
    for table in LEGACY_COLUMNS:
        report['source_counts'][table]=c.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
    for table, key in [('food_entries','id'),('food_db','name')]:
        for row in c.execute(f'SELECT * FROM {table}'):
            for field in NUTRIENTS:
                value=row[field]
                if value is not None and (not isinstance(value,(int,float)) or not math.isfinite(value) or value<0 or value>1000000000):
                    # No names or values in diagnostics; table and field suffice.
                    report['errors'].append({'table':table,'field':field,'code':'invalid_nutrient'})
            value=row['quantity'] if table=='food_entries' else None
            if table=='food_entries' and value is not None and (not isinstance(value,(int,float)) or not math.isfinite(value) or value<=0):
                report['errors'].append({'table':table,'code':'invalid_quantity'})
    for table,fields in [('users',('goal_calories','goal_protein','goal_carbs','goal_fat')),('food_entries',('serving_g','quantity')),('food_db',('serving_g',))]:
        for row in c.execute(f'SELECT * FROM {table}'):
            for field in fields:
                value=row[field]
                maximum=1000000000 if field.startswith('goal_') else 1000000
                if value is not None and (not isinstance(value,(int,float)) or not math.isfinite(value) or value<0 or value>maximum or (field in ('serving_g','quantity') and value==0)):
                    report['errors'].append({'table':table,'field':field,'code':'invalid_numeric','category':'functional'})
    for row in c.execute('SELECT meal_date FROM meals'):
        try:
            canonical_date(row[0])
        except (ValueError,TypeError):
            report['errors'].append({'table':'meals','code':'invalid_local_date'})
    for sql, code in [
        ('SELECT COUNT(*) FROM meals m LEFT JOIN users u ON u.id=m.user_id WHERE u.id IS NULL','orphan_meal'),
        ('SELECT COUNT(*) FROM food_entries e LEFT JOIN meals m ON m.id=e.meal_id WHERE m.id IS NULL','orphan_entry')]:
        if c.execute(sql).fetchone()[0]:
            report['errors'].append({'code':code})
    report['warnings']['duplicate_display_names']=c.execute('SELECT COUNT(*) FROM (SELECT name FROM users GROUP BY name HAVING COUNT(*)>1)').fetchone()[0]
    report['warnings']['duplicate_meal_slots']=c.execute('SELECT COUNT(*) FROM (SELECT user_id,meal_date,meal_type FROM meals GROUP BY user_id,meal_date,meal_type HAVING COUNT(*)>1)').fetchone()[0]
    report['warnings']['empty_meals']=c.execute('SELECT COUNT(*) FROM meals m WHERE NOT EXISTS(SELECT 1 FROM food_entries e WHERE e.meal_id=m.id)').fetchone()[0]
    report['warnings']['all_legacy_owners_uninferred']=True
    report['warnings']['all_legacy_portions_and_zero_values_unverified']=True
    if report['errors']:
        for error in report['errors']: error.setdefault('category','sqlite_integrity' if error['code']=='integrity_check' else 'functional')
        raise MigrationError(report)
    for field in NUTRIENTS:
        report['source_sums'][field]=c.execute(f'SELECT SUM({field}) FROM (SELECT {field} FROM food_entries ORDER BY id)').fetchone()[0]
    return report


def backup_database(source, destination):
    """SQLite online backup includes committed WAL pages. Never overwrite."""
    destination=Path(destination)
    # Exclusive creation; private contents, never reuse an existing backup.
    with destination.open('xb'):
        destination.chmod(0o600)
    try:
        with closing(sqlite3.connect(Path(source).resolve().as_uri()+'?mode=ro',uri=True)) as src:
            with closing(sqlite3.connect(destination)) as dst:
                src.backup(dst)
                if dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('Backup integrity check failed')
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return destination


def restore_backup(source, destination):
    """Restore to a NEW offline path only; activation/replacement is never automatic."""
    return backup_database(source,destination)


def ensure_subject(c, row):
    found=c.execute('SELECT id FROM subjects WHERE legacy_user_id=?',(row,)).fetchone()
    if found:
        return found[0]
    identifier=str(uuid4())
    c.execute("INSERT INTO subjects(id,legacy_user_id,status) VALUES(?,?,'legacy_unbound')",(identifier,row))
    return identifier


def ensure_meal(c, meal):
    existing=c.execute('SELECT id FROM diary_meals WHERE legacy_meal_id=?',(meal['id'],)).fetchone()
    if existing:
        return existing[0]
    identifier=str(uuid4())
    owner=ensure_subject(c,meal['user_id'])
    c.execute('INSERT INTO diary_meals(id,subject_id,local_date,meal_type,legacy_meal_id) VALUES(?,?,?,?,?)',
              (identifier,owner,meal['meal_date'],meal['meal_type'],meal['id']))
    return identifier


def snapshot_legacy(c, entry_id, actor=None):
    """Copy consumed values exactly once. Never scale them by quantity again."""
    if c.execute('SELECT 1 FROM diary_entries WHERE legacy_entry_id=?',(entry_id,)).fetchone():
        return
    e=c.execute('SELECT * FROM food_entries WHERE id=?',(entry_id,)).fetchone()
    meal=c.execute('SELECT * FROM meals WHERE id=?',(e['meal_id'],)).fetchone()
    owner=ensure_subject(c,meal['user_id'])
    meal_id=ensure_meal(c,meal)
    entry,revision=str(uuid4()),str(uuid4())
    c.execute('INSERT INTO diary_entries(id,subject_id,meal_id,legacy_entry_id) VALUES(?,?,?,?)',(entry,owner,meal_id,entry_id))
    c.execute("INSERT INTO diary_entry_revisions(id,entry_id,revision,copied_name,quantity_legacy,unit,local_date,time_precision,actor_id,reason,copied_notes) VALUES(?,?,1,?,?,'legacy_unverified',?,'date_only',?,'legacy_snapshot',?)",
        (revision,entry,e['food_name'],None if e['quantity'] is None else str(e['quantity']),meal['meal_date'],actor,meal['notes']))
    for field,(code,unit,definition) in NUTRIENTS.items():
        # str(float) round-trips the exact legacy SQLite REAL. No quantization.
        exact=None if e[field] is None else str(e[field])
        c.execute("INSERT INTO diary_snapshot_nutrients(entry_revision_id,code,unit,definition,consumed_exact,status,calculation_version) VALUES(?,?,?,?,?,'legacy_unverified','legacy_exact')",
            (revision,code,unit,definition,exact))
    for field in ('quantity','serving_g','serving_unit'):
        c.execute('INSERT INTO legacy_evidence(source_table,source_key,field,original_value,issue) VALUES(?,?,?,?,?)',
            ('food_entries',str(entry_id),field,None if e[field] is None else str(e[field]),'unverified_portion_or_unit'))
    c.execute("INSERT INTO audit_events(actor_id,subject_id,operation,object_id,revision,result) VALUES(?,?,'legacy:snapshot',?,1,'ok')",(actor,owner,entry))


def validate_result(c, report):
    counts={table:c.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in LEGACY_COLUMNS}
    if counts != report['source_counts']:
        raise MigrationError({'errors':[{'code':'source_counts_changed'}]})
    copied=c.execute('SELECT COUNT(*) FROM diary_entries WHERE legacy_entry_id IS NOT NULL').fetchone()[0]
    meals=c.execute('SELECT COUNT(*) FROM diary_meals WHERE legacy_meal_id IS NOT NULL').fetchone()[0]
    if copied != counts['food_entries'] or meals != counts['meals']:
        raise MigrationError({'errors':[{'code':'copy_count_mismatch'}]})
    sums={}
    for field,(code,_,_) in NUTRIENTS.items():
        sums[field]=c.execute('SELECT SUM(value) FROM (SELECT CAST(n.consumed_exact AS REAL) AS value FROM diary_snapshot_nutrients n JOIN diary_entry_revisions r ON r.id=n.entry_revision_id JOIN diary_entries e ON e.id=r.entry_id WHERE e.legacy_entry_id IS NOT NULL AND r.revision=1 AND n.code=? ORDER BY e.legacy_entry_id)',(code,)).fetchone()[0]
    for entry in c.execute('SELECT * FROM food_entries ORDER BY id').fetchall():
        for field,(code,_,_) in NUTRIENTS.items():
            copied_value=c.execute('SELECT n.consumed_exact FROM diary_snapshot_nutrients n JOIN diary_entry_revisions r ON r.id=n.entry_revision_id JOIN diary_entries e ON e.id=r.entry_id WHERE e.legacy_entry_id=? AND r.revision=1 AND n.code=?',(entry['id'],code)).fetchone()
            if copied_value is None or copied_value[0] != (None if entry[field] is None else str(entry[field])):
                raise MigrationError({'errors':[{'code':'historical_value_mismatch'}]})
    if sums != report['source_sums']:
        raise MigrationError({'errors':[{'code':'historical_sum_mismatch'}]})
    if c.execute('PRAGMA foreign_key_check').fetchall() or c.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
        raise MigrationError({'errors':[{'code':'target_integrity_failed'}]})
    report.update(target_legacy_entry_count=copied,target_legacy_meal_count=meals,target_sums=sums,integrity='ok')


def migrate(c, report):
    for row in c.execute('SELECT id FROM users ORDER BY id').fetchall():
        owner=ensure_subject(c,row[0])
        user=c.execute('SELECT * FROM users WHERE id=?',(row[0],)).fetchone()
        for field in ('goal_calories','goal_protein','goal_carbs','goal_fat'):
            c.execute('INSERT INTO legacy_evidence(source_table,source_key,field,original_value,issue) VALUES(?,?,?,?,?)',
                ('users',str(row[0]),field,None if user[field] is None else str(user[field]),'unknown_goal_effective_date'))
    for meal in c.execute('SELECT * FROM meals ORDER BY id').fetchall():
        ensure_meal(c,meal)
    for row in c.execute('SELECT id FROM food_entries ORDER BY id').fetchall():
        snapshot_legacy(c,row[0])
    catalog='legacy-unbound-catalog'
    c.execute("INSERT OR IGNORE INTO subjects(id,status) VALUES(?,'legacy_unbound')",(catalog,))
    for food in c.execute('SELECT * FROM food_db ORDER BY name').fetchall():
        if c.execute('SELECT 1 FROM legacy_food_links WHERE legacy_name=?',(food['name'],)).fetchone():
            continue
        identifier,revision=str(uuid4()),str(uuid4())
        c.execute("INSERT INTO foods(id,owner_subject_id,visibility) VALUES(?,?,'private')",(identifier,catalog))
        c.execute("INSERT INTO food_revisions(id,food_id,revision,name,basis_scaled,basis_unit,basis_status,provenance) VALUES(?,?,1,?,100000,'g','legacy_unverified','legacy_unverified; seed/source/license unknown')",(revision,identifier,food['name']))
        c.execute('INSERT INTO legacy_food_links VALUES(?,?)',(food['name'],identifier))
        for field,(code,unit,definition) in NUTRIENTS.items():
            c.execute("INSERT INTO food_nutrients(food_revision_id,code,unit,definition,status,legacy_exact) VALUES(?,?,?,?,'legacy_unverified',?)",(revision,code,unit,definition,None if food[field] is None else str(food[field])))
        for field in ('serving_g','serving_unit'):
            c.execute('INSERT INTO legacy_evidence(source_table,source_key,field,original_value,issue) VALUES(?,?,?,?,?)',('food_db',food['name'],field,None if food[field] is None else str(food[field]),'unverified_portion_or_unit'))
    validate_result(c,report)
    c.execute('INSERT INTO migration_reports(version,report_json) VALUES(3,?)',(json.dumps(report,sort_keys=True),))
    c.execute('INSERT INTO schema_migrations(version) VALUES(3)')
