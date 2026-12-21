import sqlite3
import pytest
from test_migration import legacy


def test_f01_edit_never_confirms_legacy_basis(db):
    row=db.get_connection().execute("SELECT food_id,id FROM food_revisions WHERE basis_status='legacy_unverified' LIMIT 1").fetchone()
    owner=db.get_connection().execute('SELECT owner_subject_id FROM foods WHERE id=?',(row[0],)).fetchone()[0]
    with pytest.raises(ValueError):
        db.book_snapshot(owner,'internal',row[1],1,'2026-12-21')
    revision=db.revise_food(row[0],1,'Edited',{})
    with pytest.raises(ValueError):
        db.book_snapshot(owner,'internal',revision,1,'2026-12-21')


def test_f02_replace_cannot_rewrite_history(db):
    c=db.get_connection()
    row=c.execute('SELECT * FROM food_revisions LIMIT 1').fetchone()
    with pytest.raises(sqlite3.IntegrityError):
        c.execute('INSERT OR REPLACE INTO food_revisions SELECT * FROM food_revisions WHERE id=?',(row['id'],))
    c.rollback()


def test_f03_basic_date_cannot_bypass_overlap(db):
    owner=db.create_subject()
    db.add_goal(owner,'2026-12-01','2026-12-31',{},'internal')
    with pytest.raises((ValueError,sqlite3.IntegrityError)):
        db.add_goal(owner,'20261215','20261226',{},'internal')


@pytest.mark.parametrize('sql',[
    'UPDATE food_entries SET serving_g=-125',
    'UPDATE users SET goal_protein=-1',
    "UPDATE food_db SET serving_g=1e999",
])
def test_f04_invalid_legacy_numerics_abort(modules,tmp_path,sql):
    path=tmp_path/'legacy.db';c=legacy(path);c.execute(sql);c.commit();c.close()
    original=path.read_bytes()
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        with pytest.raises(ValueError): db.initialize()
    finally: db.close()
    assert path.read_bytes()==original


def test_f05_missing_trigger_denied_on_reopen(modules,tmp_path):
    path=tmp_path/'db';db=modules.database.NutritionDatabase(str(path),str(tmp_path));db.initialize()
    db.get_connection().execute('DROP TRIGGER immutable_food_revisions_UPDATE');db.close()
    try:
        with pytest.raises(ValueError): db.initialize()
    finally: db.close()


def test_f06_private_food_is_not_bookable_by_foreign_subject(db):
    alice,bob=db.create_subject(),db.create_subject()
    food,rev=db.create_food(alice,'Private',{})
    with pytest.raises(ValueError): db.book_snapshot(bob,'internal',rev,1,'2026-12-21')


def test_f01_explicit_confirmation_keeps_provenance_and_old_revision(db):
    c=db.get_connection();row=c.execute("SELECT * FROM food_revisions WHERE basis_status='legacy_unverified' LIMIT 1").fetchone()
    owner=c.execute('SELECT owner_subject_id FROM foods WHERE id=?',(row['food_id'],)).fetchone()[0]
    db.configure_identity('human-owner','human',owner,{'foods:write'})
    db.configure_identity('technical','technical',None,{'foods:write'})
    with pytest.raises(ValueError):db.confirm_food_basis(row['food_id'],1,100,'g','technical','synthetic evidence')
    rev=db.confirm_food_basis(row['food_id'],1,100,'g','human-owner','synthetic verified source')
    db.book_snapshot(owner,'internal',rev,1,'2026-12-21')
    next_rev=db.revise_food(row['food_id'],2,'Edited after confirmation',{})
    db.book_snapshot(owner,'internal',next_rev,1,'2026-12-21')
    old=c.execute('SELECT * FROM food_revisions WHERE id=?',(row['id'],)).fetchone()
    assert dict(old)==dict(row)
    assert c.execute('SELECT provenance FROM food_revisions WHERE id=?',(rev,)).fetchone()[0]==row['provenance']


@pytest.mark.parametrize('table',['food_revisions','food_nutrients','food_portions','diary_entry_revisions','diary_snapshot_nutrients','goal_revisions','goal_values','audit_events','basis_confirmations'])
@pytest.mark.parametrize('form',['INSERT OR REPLACE','REPLACE','UPSERT','UPDATE','DELETE'])
def test_f02_all_immutable_conflicts_and_reopen(modules,tmp_path,table,form):
    path=tmp_path/'db';db=modules.database.NutritionDatabase(str(path),str(tmp_path));db.initialize()
    try:
        owner=db.create_subject();food,rev=db.create_food(owner,'Synthetic',{'protein':dict(value=1,status='known',unit='g',definition='protein')})
        db.book_snapshot(owner,'actor',rev,1,'2026-12-21')
        db.add_goal(owner,'2026-01-01','2026-02-01',{'protein':{'mode':'minimum','minimum':1}},'actor')
        db.configure_identity('human','human',owner,{'foods:write'})
        db.confirm_food_basis(food,1,100,'g','human','synthetic evidence')
        c=db.get_connection();c.execute("INSERT INTO food_portions VALUES('portion',?,'piece',1000,'g','synthetic')",(rev,));c.commit()
        for reopen in (False,True):
            if reopen:db.close();db.initialize()
            c=db.get_connection();assert c.execute('PRAGMA recursive_triggers').fetchone()[0]==1
            row=c.execute(f'SELECT * FROM {table} LIMIT 1').fetchone();cols=list(row.keys());vals=tuple(row)
            before=[tuple(r) for r in c.execute(f'SELECT * FROM {table}')]
            sql=f"{form if form!='UPSERT' else 'INSERT'} INTO {table}({','.join(cols)}) VALUES({','.join('?' for _ in cols)})"
            if form=='UPDATE':sql=f'UPDATE {table} SET '+cols[0]+'=? WHERE '+cols[0]+'=?';vals=(row[0],row[0])
            if form=='DELETE':sql=f'DELETE FROM {table} WHERE '+cols[0]+'=?';vals=(row[0],)
            if form=='UPSERT':sql+=' ON CONFLICT DO UPDATE SET '+cols[0]+'=excluded.'+cols[0]
            with pytest.raises(sqlite3.IntegrityError):c.execute(sql,vals)
            c.rollback()
            assert [tuple(r) for r in c.execute(f'SELECT * FROM {table}')]==before
    finally:db.close()


@pytest.mark.parametrize('bad',['20261215','2026-W51-1','2026-02-29','2026-13-01','0000-01-01','2026-1-01'])
def test_f03_all_date_writers_reject_noncanonical(db,bad):
    owner=db.create_subject();food,rev=db.create_food(owner,'Synthetic',{})
    with pytest.raises(ValueError):db.add_goal(owner,bad,None,{},'actor')
    with pytest.raises(ValueError):db.book_snapshot(owner,'actor',rev,1,bad)
    with pytest.raises(sqlite3.IntegrityError):db.get_connection().execute('INSERT INTO day_status(subject_id,local_date,status,actor_id) VALUES(?,?,?,?)',(owner,bad,'unknown','actor'))
    db.get_connection().rollback()


@pytest.mark.parametrize('start,end',[('2024-02-28','2024-02-29'),('2024-02-29','2024-03-01'),('2026-12-31','2027-01-01')])
def test_f03_canonical_boundaries_are_half_open(db,start,end):
    owner=db.create_subject();db.add_goal(owner,start,end,{},'actor');db.add_goal(owner,end,None,{},'actor')


@pytest.mark.parametrize('table,field',[('users','goal_calories'),('users','goal_protein'),('users','goal_carbs'),('users','goal_fat'),('food_entries','serving_g'),('food_entries','quantity'),('food_db','serving_g'),('food_entries','calories'),('food_entries','protein'),('food_entries','carbs'),('food_entries','fat'),('food_db','calories'),('food_db','protein'),('food_db','carbs'),('food_db','fat')])
@pytest.mark.parametrize('bad',[-1,float('inf'),'not-numeric','NaN',1e15])
def test_f04_numeric_matrix_original_unchanged(modules,tmp_path,table,field,bad):
    path=tmp_path/'db';c=legacy(path);c.execute(f'UPDATE {table} SET {field}=?',(bad,));c.commit();c.close();before=path.read_bytes()
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        with pytest.raises(modules.database.migration.MigrationError) as failure:db.initialize()
        assert any(e['category']=='functional' for e in failure.value.report['errors'])
    finally:db.close()
    assert path.read_bytes()==before


def make_v3(path,modules):
    from conftest import ROOT
    from importlib import import_module
    c=sqlite3.connect(path);c.row_factory=sqlite3.Row
    import_module('hn_unit.integrity').execute_sql(c,(ROOT/'custom_components/hanutrition/schema_history/v3.sql').read_text())
    c.executemany('INSERT INTO schema_migrations(version) VALUES(?)',[(1,),(2,),(3,)])
    c.execute('PRAGMA user_version=3');c.commit();return c


@pytest.mark.parametrize('damage',["DROP TRIGGER immutable_audit_events_DELETE","ALTER TABLE foods DROP COLUMN deleted_at", "DROP TRIGGER goals_no_overlap"])
def test_f05_damaged_v3_is_rejected_without_repair(modules,tmp_path,damage):
    path=tmp_path/'db';c=make_v3(path,modules);c.execute(damage);c.close();before=path.read_bytes()
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        with pytest.raises(ValueError):db.initialize()
    finally:db.close()
    assert path.read_bytes()==before and not list(tmp_path.glob('*.backup'))


def test_f05_v3_upgrade_backup_restore(modules,tmp_path):
    from contextlib import closing
    path=tmp_path/'db';c=make_v3(path,modules)
    c.execute("INSERT INTO users(id,name) VALUES(1,'Synthetic')")
    c.execute("INSERT INTO subjects(id,ha_user_id,legacy_user_id,status) VALUES('owner','ha-owner',1,'bound')")
    c.execute("INSERT INTO identities VALUES('ha-owner','human','owner',1)")
    c.execute("INSERT INTO identity_scopes VALUES('ha-owner','diary:read')")
    c.execute("INSERT INTO diary_meals(id,subject_id,local_date,meal_type) VALUES('meal','owner','2026-12-21','snack')")
    c.execute("INSERT INTO diary_entries(id,subject_id,meal_id) VALUES('entry','owner','meal')")
    c.execute("INSERT INTO diary_entry_revisions(id,entry_id,revision,copied_name,unit,local_date,time_precision,reason) VALUES('revision','entry',1,'Synthetic','g','2026-12-21','date_only','fixture')")
    c.execute("INSERT INTO diary_snapshot_nutrients(entry_revision_id,code,unit,definition,consumed_scaled,status,calculation_version) VALUES('revision','protein','g','protein',1234,'known','1')")
    c.commit();c.close()
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        db.initialize();assert db.get_connection().execute('PRAGMA user_version').fetchone()[0]==5
        assert db.identity('ha-owner').subject=='owner'
        assert db.get_connection().execute('SELECT consumed_scaled FROM diary_snapshot_nutrients').fetchone()[0]==1234
        backups=list(tmp_path.glob('*.backup'));assert len(backups)==1
        restored=tmp_path/'restored';modules.database.migration.restore_backup(backups[0],restored)
        with closing(sqlite3.connect(restored)) as c:assert c.execute('PRAGMA user_version').fetchone()[0]==3
        second=modules.database.NutritionDatabase(str(restored),str(tmp_path))
        try:second.initialize();assert second.get_connection().execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        finally:second.close()
        db.close();db.initialize()
    finally:db.close()


def test_f06_sharing_revocation_public_delete_and_history(db):
    a,b=db.create_subject(),db.create_subject();food,rev=db.create_food(a,'Private',{})
    db.book_snapshot(a,'actor',rev,1,'2026-12-21')
    c=db.get_connection();c.execute("UPDATE foods SET visibility='shared' WHERE id=?",(food,));c.execute('INSERT INTO food_shares VALUES(?,?)',(food,b));c.commit()
    db.book_snapshot(b,'actor',rev,1,'2026-12-21')
    c.execute('DELETE FROM food_shares WHERE food_id=?',(food,));c.commit()
    with pytest.raises(ValueError):db.book_snapshot(b,'actor',rev,1,'2026-12-21')
    public,pubrev=db.create_food(None,'Public',{},visibility='public_import',provider='synthetic',license='test-only')
    db.book_snapshot(b,'actor',pubrev,1,'2026-12-21')
    c.execute("UPDATE foods SET deleted_at='synthetic deletion' WHERE id=?",(public,));c.commit()
    with pytest.raises(ValueError):db.book_snapshot(b,'actor',pubrev,1,'2026-12-21')
    assert c.execute('SELECT COUNT(*) FROM diary_entry_revisions').fetchone()[0]==3


@pytest.mark.parametrize('bad',['20261220','2026-W51-7','2026-02-29'])
def test_f03_legacy_date_rejected_without_rewriting(modules,tmp_path,bad):
    path=tmp_path/'db';c=legacy(path);c.execute('UPDATE meals SET meal_date=?',(bad,));c.commit();c.close();before=path.read_bytes()
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        with pytest.raises(modules.database.migration.MigrationError):db.initialize()
    finally:db.close()
    assert path.read_bytes()==before


def test_f04_missing_and_zero_are_not_conflated(modules,tmp_path):
    path=tmp_path/'db';c=legacy(path)
    c.execute('UPDATE users SET goal_protein=0,goal_fat=NULL')
    c.execute('UPDATE food_entries SET calories=0,quantity=NULL,serving_g=NULL')
    c.commit();c.close()
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        db.initialize();c=db.get_connection()
        assert tuple(c.execute('SELECT goal_protein,goal_fat FROM users LIMIT 1').fetchone())==(0,None)
        assert c.execute("SELECT consumed_exact FROM diary_snapshot_nutrients WHERE code='energy_kcal' LIMIT 1").fetchone()[0]=='0.0'
        assert c.execute('SELECT quantity_legacy FROM diary_entry_revisions LIMIT 1').fetchone()[0] is None
    finally:db.close()


@pytest.mark.parametrize('change',['check','fk','trigger_body'])
def test_f05_semantically_damaged_v3_denied(modules,tmp_path,change):
    path=tmp_path/'db';c=make_v3(path,modules)
    if change=='trigger_body':
        c.execute('DROP TRIGGER immutable_audit_events_DELETE')
        c.execute("CREATE TRIGGER immutable_audit_events_DELETE BEFORE DELETE ON audit_events WHEN 0 BEGIN SELECT RAISE(ABORT,'immutable history'); END")
    else:
        table='food_revisions' if change=='check' else 'diary_entries'
        old=c.execute('SELECT sql FROM sqlite_master WHERE name=?',(table,)).fetchone()[0]
        new=old.replace('revision>0','revision>=0') if change=='check' else old.replace('REFERENCES diary_meals(id,subject_id)','REFERENCES diary_meals(id,id)')
        assert new!=old
        c.execute('PRAGMA writable_schema=ON');c.execute('UPDATE sqlite_master SET sql=? WHERE name=?',(new,table));c.execute('PRAGMA writable_schema=OFF')
    c.commit();c.close();before=path.read_bytes()
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        with pytest.raises(ValueError):db.initialize()
    finally:db.close()
    assert path.read_bytes()==before


def test_f02_alternate_unique_collision_even_if_privileged_code_disables_recursion(db):
    c=db.get_connection();row=c.execute('SELECT * FROM food_revisions LIMIT 1').fetchone();data=dict(row);data['id']='replacement-id'
    c.execute('PRAGMA recursive_triggers=OFF')
    try:
        with pytest.raises(sqlite3.IntegrityError):
            c.execute('INSERT OR REPLACE INTO food_revisions('+','.join(data)+') VALUES('+','.join('?' for _ in data)+')',tuple(data.values()))
        c.rollback();assert c.execute('SELECT 1 FROM food_revisions WHERE id=?',(row['id'],)).fetchone()
    finally:c.execute('PRAGMA recursive_triggers=ON')


def test_f01_preexisting_laundered_revision_stays_unbookable(db):
    c=db.get_connection();old=c.execute("SELECT * FROM food_revisions WHERE basis_status='legacy_unverified' LIMIT 1").fetchone()
    row=dict(old);row.update(id='simulated-v3-laundered-revision',revision=2,basis_status='known')
    c.execute('INSERT INTO food_revisions('+','.join(row)+') VALUES('+','.join('?' for _ in row)+')',tuple(row.values()))
    c.execute('UPDATE foods SET current_revision=2 WHERE id=?',(old['food_id'],));c.commit()
    owner=c.execute('SELECT owner_subject_id FROM foods WHERE id=?',(old['food_id'],)).fetchone()[0]
    with pytest.raises(ValueError,match='Unverified legacy food basis'):db.book_snapshot(owner,'internal',row['id'],1,'2026-12-21')
    assert c.execute('SELECT basis_status FROM food_revisions WHERE id=?',(row['id'],)).fetchone()[0]=='known'


def test_f05_commented_check_is_not_real_constraint(modules,tmp_path):
    path=tmp_path/'db';c=make_v3(path,modules)
    old=c.execute("SELECT sql FROM sqlite_master WHERE name='food_revisions'").fetchone()[0]
    new=old.replace('CHECK(revision>0)','/* CHECK(revision>0) */');assert old!=new
    c.execute('PRAGMA writable_schema=ON');c.execute("UPDATE sqlite_master SET sql=? WHERE name='food_revisions'",(new,));c.commit();c.close()
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        with pytest.raises(ValueError):db.initialize()
    finally:db.close()


def test_f05_partial_unique_is_not_full_unique(modules,tmp_path):
    from conftest import ROOT
    from importlib import import_module
    contract=(ROOT/'custom_components/hanutrition/schema_history/v3.sql').read_text()
    modified=contract.replace(', UNIQUE(food_id,revision)','');assert contract!=modified
    path=tmp_path/'db';c=sqlite3.connect(path)
    import_module('hn_unit.integrity').execute_sql(c,modified)
    c.execute('CREATE UNIQUE INDEX fake_food_revision_unique ON food_revisions(food_id,revision) WHERE 0')
    c.executemany('INSERT INTO schema_migrations(version) VALUES(?)',[(1,),(2,),(3,)]);c.execute('PRAGMA user_version=3');c.commit();c.close()
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        with pytest.raises(ValueError):db.initialize()
    finally:db.close()
