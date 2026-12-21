"""Parent review regressions; malformed input must never become partial state."""
import asyncio
import importlib
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import pytest
from test_catalog import n, owner, portion


def test_personal_portion_bound_identity_rename_and_basis_change(db):
    s=owner(db);f,r=db.catalog_create(s,'Original',{'protein':n(16)})
    db.catalog_preferences(s,f,portions=[portion('Mein Becher',250)])
    p=db.catalog_get(s,f)['personal']['portions'][0]
    assert p['food_revision_id']==r and p['selectable']
    assert db.catalog_portion_quantity(s,f,r,p['id'])['quantity']==250
    renamed=db.catalog_update(s,f,1,name='Rename')
    current=db.catalog_get(s,f)['personal']['portions'][0]
    assert current['id']==p['id'] and current['food_revision_id']==renamed
    assert db.catalog_portion_quantity(s,f,renamed,p['id'])['unit']=='g'
    changed=db.catalog_update(s,f,2,unit='ml',nutrients={'protein':n(5)},portions=[])
    stale=db.catalog_get(s,f)['personal']['portions'][0]
    assert not stale['selectable'] and stale['status']=='stale'
    assert stale['unit']=='g' and stale['food_revision_id']==r
    assert stale['bound_revision_ids']==[r,renamed]
    with pytest.raises(ValueError):db.catalog_portion_quantity(s,f,changed,p['id'])
    assert db.catalog_portion_quantity(s,f,r,p['id'])['quantity']==250
    assert db.catalog_portion_quantity(s,f,renamed,p['id'])['quantity']==250


def test_owner_representation_private_shared_not_public(db):
    a,b=owner(db),owner(db,'bob');f,_=db.catalog_create(a,'Private',{})
    assert db.catalog_get(a,f)['owner']=={'subject_id':a,'is_self':True}
    db.catalog_share(a,f,1,b)
    assert db.catalog_get(b,f)['owner']=={'subject_id':a,'is_self':False}
    public,_=db.create_food(None,'Public',{},visibility='public_import',provider='synthetic',license='test-only')
    assert 'owner' not in db.catalog_get(a,public)


BAD_PAYLOADS=[
    ('create',{'name':'Invalid','nutrients':[]}),
    ('create',{'name':'Invalid','nutrients':None}),
    ('create',{'name':'Invalid','nutrients':{'protein':None}}),
    ('create',{'name':'Invalid','nutrients':{'protein':{}}}),
    ('create',{'name':'Invalid','nutrients':{},'metadata':'bad'}),
    ('create',{'name':'Invalid','nutrients':{},'portions':[None]}),
    ('create',{'name':'Invalid','nutrients':{},'category':[]}),
    ('get',{'archived':1}),
    ('get',{'revision':[]}),
    ('search',{'favorites':'false'}),
    ('search',{'limit':True}),
    ('update',{'expected_version':True,'name':'Bad'}),
    ('update',{'expected_version':1.0,'name':'Bad'}),
    ('update',{'expected_version':0,'name':'Bad'}),
    ('update',{'expected_version':'1','name':'Bad'}),
    ('update',{'expected_version':1,'metadata':'bad'}),
    ('update',{'expected_version':1,'nutrients':None}),
    ('update',{'expected_version':1,'portions':[None]}),
    ('archive',{'expected_version':1,'archived':'false'}),
    ('share',{'expected_version':1,'recipient':'recipient','revoke':1}),
    ('share',{'expected_version':1,'recipient':'recipient','allow_copy':'yes'}),
    ('preferences',{'aliases':'abc'}),
    ('preferences',{'portions':None}),
    ('preferences',{'portions':[None]}),
    ('preferences',{'favorite':1}),
    ('duplicate',{'food':[]}),
    ('review',{'expected_version':1,'values':None,'evidence':'label checked'}),
    ('review',{'expected_version':1,'values':{'protein':None},'evidence':'label checked'}),
    ('review',{'expected_version':1,'values':{},'evidence':[]}),
]


BAD_PAYLOADS.extend([
 ('create',{'name':1,'nutrients':{}}),
 ('create',{'name':'Bad','nutrients':{'protein':{'value':1,'unit':'g','definition':'protein','status':[]}}}),
 ('create',{'name':'Bad','nutrients':{'protein':n(True)}}),
 ('create',{'name':'Bad','nutrients':{'protein':n(float('nan'))}}),
 ('create',{'name':'Bad','nutrients':{'protein':n(None)}}),
 ('create',{'name':'Bad','nutrients':{'protein':dict(n(1),method={})}}),
 ('create',{'name':'Bad','nutrients':{},'metadata':{'brand':1}}),
 ('create',{'name':'Bad','nutrients':{},'metadata':{'normalization_version':None}}),
 ('create',{'name':'Bad','nutrients':{},'metadata':{'unknown':'x'}}),
 ('create',{'name':'Bad','nutrients':{},'portions':{}}),
 ('create',{'name':'Bad','nutrients':{},'portions':[dict(portion('bad',1),unit={})]}),
 ('create',{'name':'Bad','nutrients':{},'portions':[dict(portion('bad',1),quantity=None)]}),
 ('create',{'name':'Bad','nutrients':{},'portions':[dict(portion('bad',1),conversion_source=[])]}),
 ('create',{'name':'Bad','nutrients':{},'unit':{}}),
 ('create',{'name':'Bad','nutrients':{},'basis':[]}),
 ('create',{'name':'Bad','nutrients':{},'provenance':[]}),
 ('get',{'archived':None}),
 ('search',{'query':None}),
 ('search',{'query':[]}),
 ('search',{'limit':1.0}),
 ('update',{'expected_version':1,'unit':{}}),
 ('archive',{'expected_version':False}),
 ('share',{'expected_version':1,'recipient':[]}),
 ('share',{'expected_version':1,'recipient':'recipient','revoke':None}),
 ('preferences',{'aliases':None}),
 ('preferences',{'aliases':{}}),
 ('preferences',{'aliases':[None]}),
 ('review',{'expected_version':True,'values':{},'evidence':'label'}),
 ('review',{'expected_version':1,'values':[],'evidence':'label'}),
 ('portion_quantity',{'revision':'revision','portion_id':'id','multiplier':False}),
 ('portion_quantity',{'revision':None,'portion_id':'id'}),
])


@pytest.mark.parametrize('operation,payload',BAD_PAYLOADS)
def test_service_explicit_shapes_atomic(modules,tmp_path,operation,payload):
    async def run():
        rt=modules.runtime.Runtime(str(tmp_path/'shapes.db'),str(tmp_path));await rt.open()
        try:
            s=await rt.worker(rt.db.create_subject)
            await rt.worker(rt.db.configure_identity,'alice','human',s,{'foods:read','foods:write','grants:manage'})
            f,_=await rt.worker(lambda:rt.db.catalog_create(s,'Valid',{}))
            user=NS(is_active=True,groups=[]);hass=NS(auth=NS(async_get_user=AsyncMock(return_value=user)))
            args={} if operation in {'search','create'} else {'food':f};args.update(payload)
            before=await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
            result=await rt.catalog.execute(hass,NS(user_id='alice'),s,operation,**args)
            assert result['error']['code']=='validation_error'
            assert await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))==before
        finally:await rt.close()
    asyncio.run(run())


def test_personal_portion_provider_original_and_unbound_compatibility(db):
    import json
    s=owner(db);f,r=db.create_food(None,'Provider',{'protein':n(16)},visibility='public_import',provider='synthetic',license='test-only')
    c=db.get_connection()
    product=tuple(c.execute('SELECT * FROM food_revisions WHERE id=?',(r,)).fetchone())
    db.catalog_preferences(s,f,portions=[portion('Privat',250)])
    p=db.catalog_get(s,f)['personal']['portions'][0]
    db.catalog_preferences(s,f,favorite=True,aliases=['Alias'])
    assert db.catalog_get(s,f)['personal']['portions'][0]['id']==p['id']
    assert tuple(c.execute('SELECT * FROM food_revisions WHERE id=?',(r,)).fetchone())==product
    assert c.execute('SELECT COUNT(*) FROM food_portions WHERE food_revision_id=?',(r,)).fetchone()[0]==0
    assert db.catalog_portion_quantity(s,f,r,p['id'],'.5')['quantity']==125
    db.catalog_preferences(s,f,portions=[])
    retired=db.catalog_get(s,f)['personal']['portions'][0]
    assert retired['status']=='retired' and retired['bound_revision_ids']==[r]
    with pytest.raises(ValueError):db.catalog_portion_quantity(s,f,r,p['id'])
    # Simulate records written by the previous P1.4 code: never infer a revision.
    legacy=portion('Old unbound',100);legacy['quantity']='100'
    c.execute('UPDATE food_preferences SET portions_json=? WHERE subject_id=? AND food_id=?',(json.dumps([legacy]),s,f));c.commit()
    old=db.catalog_get(s,f)['personal']['portions'][0]
    assert old['status']=='unbound' and not old['selectable'] and old['food_revision_id'] is None
    db.catalog_preferences(s,f,portions=[portion('Explicit new binding',100)])
    assert db.catalog_get(s,f)['personal']['portions'][-1]['food_revision_id']==r


def test_populated_v4_upgrade_backup_restore_reupgrade_preserves_all(modules,tmp_path):
    from contextlib import closing
    from datetime import datetime,timezone
    from pathlib import Path
    import sqlite3
    integrity=importlib.import_module('hn_unit.integrity');path=tmp_path/'populated-v4.db'
    with closing(sqlite3.connect(path)) as c:
        c.execute('PRAGMA foreign_keys=ON')
        integrity.execute_sql(c,Path(modules.database.__file__).with_name('schema_history').joinpath('v4.sql').read_text())
        c.executemany('INSERT INTO schema_migrations(version) VALUES(?)',[(1,),(2,),(3,),(4,)])
        c.executemany('INSERT INTO users(id,name) VALUES(?,?)',[(1,'Synthetic A'),(2,'Synthetic B')])
        c.executemany("INSERT INTO subjects(id,ha_user_id,legacy_user_id,status) VALUES(?,?,?,'bound')",[('a','ha-a',1),('b','ha-b',2)])
        c.executemany("INSERT INTO identities VALUES(?,'human',?,1)",[('ha-a','a'),('ha-b','b')])
        c.executemany('INSERT INTO identity_scopes VALUES(?,?)',[('ha-a','foods:read'),('ha-a','foods:write'),('ha-b','diary:read')])
        c.execute("INSERT INTO access_grants VALUES('grant','ha-b','a','diary:read','2999-01-01T00:00:00+00:00',NULL)")
        c.execute("INSERT INTO foods(id,owner_subject_id,visibility,current_revision) VALUES('food','a','shared',2)")
        c.execute("INSERT INTO food_shares VALUES('food','b')")
        for number in [1,2]:
            c.execute("INSERT INTO food_revisions(id,food_id,revision,name,basis_scaled,basis_unit,provenance,brand,barcode,source_url) VALUES(?,?,?,'Synthetic quark',100000,'g','label evidence','Synthetic','00123','https://example.invalid/label')",('r'+str(number),'food',number))
            c.execute("INSERT INTO food_nutrients(food_revision_id,code,unit,definition,value_scaled,status) VALUES(?,'protein','g','protein',16000,'known')",('r'+str(number),))
            c.execute("INSERT INTO food_portions VALUES(?,?,'Becher',250000,'g','label evidence')",('p'+str(number),'r'+str(number)))
        c.execute("INSERT INTO diary_meals(id,subject_id,local_date,meal_type) VALUES('meal','b','2026-12-21','snack')")
        c.execute("INSERT INTO diary_entries(id,subject_id,meal_id) VALUES('entry','b','meal')")
        c.execute("INSERT INTO diary_entry_revisions(id,entry_id,revision,food_revision_id,copied_name,quantity_scaled,basis_scaled,unit,local_date,time_precision,actor_id,reason) VALUES('snapshot','entry',1,'r1','Synthetic quark',250000,100000,'g','2026-12-21','date_only','ha-b','fixture')")
        c.execute("INSERT INTO diary_snapshot_nutrients(entry_revision_id,code,unit,definition,basis_scaled,consumed_scaled,status,calculation_version) VALUES('snapshot','protein','g','protein',16000,40000,'known','1')")
        c.execute("INSERT INTO audit_events(actor_id,subject_id,operation,object_id,result) VALUES('ha-b','b','diary:create','entry','ok')")
        c.execute('PRAGMA user_version=4');c.commit()
        tables=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        baseline={table:c.execute('SELECT * FROM '+table+' ORDER BY rowid').fetchall() for table in tables}
        assert c.execute('PRAGMA foreign_key_check').fetchall()==[]
    def verify(db):
        c=db.get_connection()
        for table,rows in baseline.items():
            actual=[tuple(r) for r in c.execute('SELECT * FROM '+table+' ORDER BY rowid')]
            assert all(row in actual for row in rows),(table,rows,actual)
            if table not in {'schema_migrations','migration_reports'}: assert actual==rows
        assert c.execute('PRAGMA user_version').fetchone()[0]==5
        assert db.identity('ha-a').subject=='a'
        assert db.identity('ha-a').scopes==frozenset({'foods:read','foods:write'})
        assert db.allows('ha-b','a','diary:read',datetime.now(timezone.utc))
        assert db.catalog_get('b','food')['revision_id']=='r2'
        assert db.catalog_get('a','food','r1')['portions'][0]['id']=='p1'
        assert c.execute('SELECT consumed_scaled FROM diary_snapshot_nutrients').fetchone()[0]==40000
        assert c.execute('PRAGMA foreign_key_check').fetchall()==[]
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        db.initialize();verify(db)
        backups=list(tmp_path.glob('*.backup'));assert len(backups)==1
        restored=tmp_path/'restored-v4.db';modules.database.migration.restore_backup(backups[0],restored)
        with closing(sqlite3.connect(restored)) as c:
            assert c.execute('PRAGMA user_version').fetchone()[0]==4
            for table,rows in baseline.items(): assert c.execute('SELECT * FROM '+table+' ORDER BY rowid').fetchall()==rows
        db.close();db.initialize();verify(db)
        upgraded=modules.database.NutritionDatabase(str(restored),str(tmp_path))
        try:upgraded.initialize();verify(upgraded)
        finally:upgraded.close()
    finally:db.close()


def test_manual_source_provenance_roundtrip_and_revisions(db):
    s=owner(db)
    source={'source_url':'https://example.invalid/label','retrieved_at':'2026-12-21T12:00:00+00:00','source_revision':'label-2026','brand':'Synthetic','barcode':'000123'}
    f,r=db.catalog_create(s,'Manual source',{'protein':n(16)},metadata=source,provenance='manual: individually transcribed package label')
    db.catalog_update(s,f,1,name='Rename')
    for revision in [r,None]:
        item=db.catalog_get(s,f,revision)
        assert item['provenance']=='manual: individually transcribed package label'
        assert all(item[key]==value for key,value in source.items())
        assert item['provider'] is None


def test_service_internal_errors_not_disguised_and_personal_selection(modules,tmp_path):
    async def run():
        rt=modules.runtime.Runtime(str(tmp_path/'errors.db'),str(tmp_path));await rt.open()
        try:
            s=await rt.worker(rt.db.create_subject)
            await rt.worker(rt.db.configure_identity,'alice','human',s,{'foods:read','foods:write'})
            f,r=await rt.worker(lambda:rt.db.catalog_create(s,'Valid',{}))
            await rt.worker(lambda:rt.db.catalog_preferences(s,f,portions=[portion('Personal',250)]))
            p=await rt.worker(lambda:rt.db.catalog_get(s,f)['personal']['portions'][0])
            hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))))
            result=await rt.catalog.execute(hass,NS(user_id='alice'),s,'portion_quantity',food=f,revision=r,portion_id=p['id'],multiplier=.5)
            assert result['data']['quantity']==125 and result['data']['food_revision_id']==r
            for operation in ['unknown',[],None]:
                assert (await rt.catalog.execute(hass,NS(user_id='alice'),s,operation))['error']['code']=='validation_error'
            def broken(*args,**kwargs):raise AttributeError('Internal bug must remain visible')
            rt.db.catalog_search=broken
            with pytest.raises(AttributeError,match='Internal bug'):
                await rt.catalog.execute(hass,NS(user_id='alice'),s,'search')
        finally:await rt.close()
    asyncio.run(run())


def test_personal_basis_quantity_change_needs_explicit_rebinding(db):
    s=owner(db);f,r=db.catalog_create(s,'Basis',{})
    db.catalog_preferences(s,f,portions=[portion('Becher',250)])
    pid=db.catalog_get(s,f)['personal']['portions'][0]['id']
    db.catalog_update(s,f,1,basis=200,nutrients={})
    assert db.catalog_get(s,f)['personal']['portions'][0]['status']=='stale'
    current=db.catalog_update(s,f,2,basis=100,nutrients={})
    with pytest.raises(ValueError):db.catalog_portion_quantity(s,f,current,pid)
    db.catalog_preferences(s,f,portions=[dict(portion('Becher',250),id=pid)])
    assert db.catalog_portion_quantity(s,f,current,pid)['quantity']==250
    historical=db.catalog_get(s,f,r)['personal']['portions'][0]
    assert historical['id']==pid and historical['food_revision_id']==r
