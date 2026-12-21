"""Synthetic legacy fixtures only. No HA/config/production data is consumed."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

import pytest


def legacy(path, *, wal=False):
    c=sqlite3.connect(path)
    c.row_factory=sqlite3.Row
    if wal:
        c.execute('PRAGMA journal_mode=WAL')
        c.execute('PRAGMA wal_autocheckpoint=0')
    c.executescript('''
    CREATE TABLE users(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,email TEXT UNIQUE,goal_calories REAL DEFAULT 2500,goal_protein REAL DEFAULT 200,goal_carbs REAL DEFAULT 300,goal_fat REAL DEFAULT 70,active INTEGER DEFAULT 0,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE meals(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,meal_type TEXT NOT NULL,meal_date TEXT NOT NULL,notes TEXT,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(user_id) REFERENCES users(id));
    CREATE TABLE food_entries(id INTEGER PRIMARY KEY AUTOINCREMENT,meal_id INTEGER NOT NULL,food_name TEXT NOT NULL,calories REAL NOT NULL,protein REAL NOT NULL,carbs REAL NOT NULL,fat REAL NOT NULL,serving_g REAL,serving_unit TEXT DEFAULT 'g',quantity REAL DEFAULT 1,FOREIGN KEY(meal_id) REFERENCES meals(id));
    CREATE TABLE food_db(name TEXT PRIMARY KEY,calories REAL NOT NULL,protein REAL NOT NULL,carbs REAL NOT NULL,fat REAL NOT NULL,serving_g REAL,serving_unit TEXT DEFAULT 'g');
    INSERT INTO users(id,name,active) VALUES(1,'Same synthetic name',1),(2,'Same synthetic name',1);
    INSERT INTO meals(id,user_id,meal_type,meal_date,notes) VALUES(1,1,'lunch','2026-12-20','synthetic private note'),(2,2,'lunch','2026-12-20',NULL),(3,1,'lunch','2026-12-20',NULL);
    INSERT INTO food_entries(id,meal_id,food_name,calories,protein,carbs,fat,quantity,serving_g) VALUES(1,1,'Synthetic A',123.456789,2.25,0,1.1,3,182),(2,2,'Synthetic B',200,3.75,9.1,0,2,NULL);
    INSERT INTO food_db VALUES('unknown seed',52,0.3,14,0.2,182,'182');
    ''')
    return c


def test_legacy_multiuser_backup_restore_counts_sums_and_repeat(modules,tmp_path):
    path=tmp_path/'legacy.db'
    writer=legacy(path,wal=True)
    assert Path(str(path)+'-wal').stat().st_size>0
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        db.initialize()
        c=db.get_connection()
        report=json.loads(c.execute('SELECT report_json FROM migration_reports WHERE version=3').fetchone()[0])
        assert report['source_counts'] == {'users':2,'meals':3,'food_entries':2,'food_db':1}
        assert report['target_legacy_entry_count']==2 and report['target_legacy_meal_count']==3
        assert report['source_sums']==report['target_sums']==dict(calories=323.456789,protein=6.0,carbs=9.1,fat=1.1)
        assert report['warnings']['duplicate_display_names']==1
        assert report['warnings']['duplicate_meal_slots']==1 and report['warnings']['empty_meals']==1
        assert c.execute("SELECT COUNT(*) FROM subjects WHERE ha_user_id IS NOT NULL OR status!='legacy_unbound'").fetchone()[0]==0
        assert c.execute('SELECT COUNT(*) FROM identities').fetchone()[0]==0
        assert c.execute("SELECT COUNT(*) FROM foods WHERE visibility!='private'").fetchone()[0]==0
        assert c.execute('SELECT basis_status FROM food_revisions').fetchone()[0]=='legacy_unverified'
        assert c.execute('SELECT copied_notes FROM diary_entry_revisions r JOIN diary_entries e ON e.id=r.entry_id WHERE e.legacy_entry_id=1').fetchone()[0]=='synthetic private note'
        snapshots=[tuple(r) for r in c.execute("SELECT e.legacy_entry_id,n.consumed_exact,n.status,r.quantity_legacy,r.occurred_at,r.timezone FROM diary_snapshot_nutrients n JOIN diary_entry_revisions r ON r.id=n.entry_revision_id JOIN diary_entries e ON e.id=r.entry_id WHERE n.code='energy_kcal' ORDER BY e.legacy_entry_id")]
        assert snapshots==[(1,'123.456789','legacy_unverified','3.0',None,None),(2,'200.0','legacy_unverified','2.0',None,None)]
        assert not c.execute('PRAGMA foreign_key_check').fetchall()
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        backup=tmp_path/report['backup_file']
        restored=tmp_path/'restored.db'
        modules.database.migration.restore_backup(backup,restored)
        with closing(sqlite3.connect(restored)) as original:
            assert original.execute('PRAGMA user_version').fetchone()[0]==0
            assert original.execute('SELECT SUM(calories) FROM food_entries').fetchone()[0]==323.456789
            assert original.execute('SELECT quantity FROM food_entries WHERE id=1').fetchone()[0]==3
            assert original.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        with pytest.raises(FileExistsError):
            modules.database.migration.restore_backup(backup,restored)
        db.close()
        writer.close()
        db.initialize()
        assert db.get_connection().execute('SELECT COUNT(*) FROM diary_entries').fetchone()[0]==2
        assert len(list(tmp_path.glob('legacy.db.pre-p13-*.backup')))==1
        restored_db=modules.database.NutritionDatabase(str(restored),str(tmp_path))
        try:
            restored_db.initialize()
            assert restored_db.get_connection().execute('SELECT COUNT(*) FROM diary_entries').fetchone()[0]==2
        finally:
            restored_db.close()
    finally:
        writer.close()
        db.close()


@pytest.mark.parametrize('bad_sql,code',[
    ("INSERT INTO meals(user_id,meal_type,meal_date) VALUES(999,'lunch','2026-12-20')",'orphan_meal'),
    ("INSERT INTO food_entries(meal_id,food_name,calories,protein,carbs,fat) VALUES(999,'orphan',1,1,1,1)",'orphan_entry'),
    ("UPDATE food_entries SET calories=-1 WHERE id=1",'invalid_nutrient'),
    ("UPDATE food_entries SET quantity=-1 WHERE id=1",'invalid_quantity'),
    ("UPDATE meals SET meal_date='invalid' WHERE id=1",'invalid_local_date'),
])
def test_preflight_invalid_legacy_is_unchanged(modules,tmp_path,bad_sql,code):
    path=tmp_path/'legacy.db'
    c=legacy(path)
    c.execute(bad_sql)
    c.commit()
    c.close()
    before=path.read_bytes()
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        with pytest.raises(modules.database.migration.MigrationError) as failure:
            db.initialize()
        assert code in {e['code'] for e in failure.value.report['errors']}
    finally:
        db.close()
    assert path.read_bytes()==before
    assert not list(tmp_path.glob('*.backup'))


def test_aborted_migration_rolls_back_ddl_and_restarts_without_duplicates(modules,tmp_path,monkeypatch):
    path=tmp_path/'legacy.db'
    legacy(path).close()
    before=path.read_bytes()
    migrate=modules.database.migration
    validate=migrate.validate_result
    def fail(c, report):
        validate(c,report)  # Verify that real data + DDL was actually copied first.
        assert c.execute('SELECT COUNT(*) FROM diary_entries').fetchone()[0]==2
        raise RuntimeError('synthetic interruption before commit')
    monkeypatch.setattr(migrate,'validate_result',fail)
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        with pytest.raises(RuntimeError,match='synthetic interruption'):
            db.initialize()
        assert not db.get_connection().in_transaction
    finally:
        db.close()
    assert path.read_bytes()==before
    with closing(sqlite3.connect(path)) as c:
        assert c.execute('PRAGMA user_version').fetchone()[0]==0
        assert c.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='subjects'").fetchone()[0]==0
    monkeypatch.setattr(migrate,'validate_result',validate)
    db.initialize()
    assert db.get_connection().execute('SELECT COUNT(*) FROM diary_entries').fetchone()[0]==2
    db.close()


@pytest.mark.parametrize('kind',['unknown_unversioned','missing_version','future'])
def test_unknown_schema_versions_have_no_side_effects(modules,tmp_path,kind):
    path=tmp_path/'unknown.db'
    if kind=='unknown_unversioned':
        with closing(sqlite3.connect(path)) as c:
            c.execute('CREATE TABLE unrelated(id INTEGER)')
    elif kind=='missing_version':
        db=modules.database.NutritionDatabase(str(path),str(tmp_path))
        db.initialize()
        db.get_connection().execute('PRAGMA user_version=0')
        db.close()
    else:
        with closing(sqlite3.connect(path)) as c:
            c.execute('PRAGMA user_version=999')
    before=path.read_bytes()
    files=set(tmp_path.iterdir())
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        with pytest.raises(ValueError):
            db.initialize()
    finally:
        db.close()
    assert path.read_bytes()==before and set(tmp_path.iterdir())==files


def test_process_crash_during_migration_recovers_on_next_start(modules,tmp_path):
    import subprocess
    import sys
    from conftest import ROOT
    path=tmp_path/'crash.db'
    legacy(path).close()
    code='''
import importlib, os, sys
from types import ModuleType
package=ModuleType('synthetic_db')
package.__path__=[sys.argv[1]]
sys.modules['synthetic_db']=package
module=importlib.import_module('synthetic_db.database')
install=module.install
def small_cache(c):
    c.execute('PRAGMA cache_size=1')
    install(c)
module.install=small_cache
validate=module.migration.validate_result
def die(c, report):
    validate(c,report)
    os._exit(73)
module.migration.validate_result=die
module.NutritionDatabase(sys.argv[2],sys.argv[3]).initialize()
'''
    result=subprocess.run([sys.executable,'-c',code,str(ROOT/'custom_components/hanutrition'),str(path),str(tmp_path)],check=False)
    assert result.returncode==73
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        db.initialize()
        assert db.get_connection().execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert db.get_connection().execute('SELECT COUNT(*) FROM diary_entries').fetchone()[0]==2
        assert db.get_connection().execute('SELECT SUM(calories) FROM food_entries').fetchone()[0]==323.456789
    finally:
        db.close()


def test_unknown_hot_journal_schema_is_not_recovered_in_place(modules,tmp_path):
    import subprocess
    import sys
    path=tmp_path/'unknown-hot.db'
    code='''import os,sqlite3,sys
c=sqlite3.connect(sys.argv[1])
c.execute('CREATE TABLE unrelated(id INTEGER PRIMARY KEY, payload TEXT)')
c.commit()
c.execute('PRAGMA cache_size=1')
c.execute('BEGIN IMMEDIATE')
c.executemany('INSERT INTO unrelated(payload) VALUES(?)', [('X'*1000,)]*1000)
os._exit(73)
'''
    result=subprocess.run([sys.executable,'-c',code,str(path)],check=False)
    assert result.returncode==73
    files={p.name:p.read_bytes() for p in tmp_path.iterdir()}
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    with pytest.raises(ValueError,match='Unknown or missing'):
        db.initialize()
    assert {p.name:p.read_bytes() for p in tmp_path.iterdir()}==files


def test_ordered_upgrade_from_v2_preserves_explicit_ha_binding(modules,tmp_path):
    path=tmp_path/'v2.db'
    c=legacy(path)
    # Build exactly the prior versioned model without the v3 evidence columns/tables.
    with modules.database.transaction(c):
        from conftest import ROOT
        from importlib import import_module
        contract=(ROOT/'custom_components/hanutrition/schema_history/v3.sql').read_text().replace('CREATE TABLE ','CREATE TABLE IF NOT EXISTS ')
        import_module('hn_unit.integrity').execute_sql(c,contract)
        c.executemany('INSERT INTO schema_migrations VALUES(?,CURRENT_TIMESTAMP)',[(1,),(2,)])
        for table,column in [('food_nutrients','legacy_exact'),('diary_entry_revisions','copied_notes'),('food_revisions','basis_status'),('food_revisions','brand'),('food_revisions','barcode'),('food_revisions','normalization_version')]:
            c.execute(f'ALTER TABLE {table} DROP COLUMN {column}')
        for table in ('legacy_evidence','legacy_food_links','migration_reports'):
            c.execute(f'DROP TABLE {table}')
        c.execute("INSERT INTO subjects(id,ha_user_id,legacy_user_id,status) VALUES('explicit-owner','ha-explicit',1,'bound')")
        c.execute("INSERT INTO identities VALUES('ha-explicit','human','explicit-owner',1)")
        c.execute("INSERT INTO identity_scopes VALUES('ha-explicit','diary:read')")
        c.execute('PRAGMA user_version=2')
    c.close()
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        db.initialize()
        assert db.identity('ha-explicit').subject=='explicit-owner'
        assert db.identity('ha-explicit').scopes==frozenset({'diary:read'})
        assert db.get_connection().execute('SELECT id FROM subjects WHERE legacy_user_id=1').fetchone()[0]=='explicit-owner'
        assert db.get_connection().execute("SELECT status FROM subjects WHERE legacy_user_id=2").fetchone()[0]=='legacy_unbound'
        assert [r[0] for r in db.get_connection().execute('SELECT version FROM schema_migrations ORDER BY version')]==[1,2,3,4,5]
        assert db.get_connection().execute('SELECT COUNT(*) FROM diary_entries').fetchone()[0]==2
    finally:
        db.close()


def test_ordered_upgrade_from_v1(modules,tmp_path):
    path=tmp_path/'v1.db'
    c=legacy(path)
    c.execute('PRAGMA user_version=1')
    c.close()
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        db.initialize()
        assert [r[0] for r in db.get_connection().execute('SELECT version FROM schema_migrations ORDER BY version')]==[1,2,3,4,5]
        assert db.get_connection().execute('SELECT COUNT(*) FROM diary_entries').fetchone()[0]==2
        assert db.get_connection().execute('SELECT COUNT(*) FROM identities').fetchone()[0]==0
    finally:
        db.close()
