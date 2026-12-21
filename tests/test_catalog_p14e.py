"""Independent F09–F13 regressions at CatalogService and historical admission."""
import asyncio
from contextlib import contextmanager
from datetime import datetime,timedelta,timezone
import importlib
import io
from pathlib import Path
import sqlite3
import subprocess
import sys
import tarfile
from types import ModuleType,SimpleNamespace as NS
from unittest.mock import AsyncMock
import pytest
from test_catalog import n


@contextmanager
def running(modules,tmp_path):
    async def open_runtime():
        rt=modules.runtime.Runtime(str(tmp_path/'service.db'),str(tmp_path));await rt.open()
        for actor,kind,subject in [('alice','human','a'),('bob','human','b'),('carol','human','c'),('technical','technical',None),('admin','human','d')]:
            if subject:
                created=await rt.worker(rt.db.create_subject)
                await rt.worker(rt.db.configure_identity,actor,kind,created,{'foods:read','foods:write','grants:manage'})
            else: await rt.worker(rt.db.configure_identity,actor,kind,None,{'foods:read','foods:write','grants:manage'})
        return rt
    loop=asyncio.new_event_loop();rt=loop.run_until_complete(open_runtime())
    users={key:NS(is_active=True,groups=[],is_admin=key=='admin') for key in ['alice','bob','carol','technical','admin']}
    hass=NS(auth=NS(async_get_user=AsyncMock(side_effect=users.get)))
    async def subject(actor): return (await rt.worker(rt.db.identity,actor)).subject
    async def call(actor,subject,operation,**payload): return await rt.catalog.execute(hass,NS(user_id=actor),subject,operation,**payload)
    async def dump(): return await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
    try:yield NS(rt=rt,loop=loop,call=call,subject=subject,dump=dump)
    finally:loop.run_until_complete(rt.close());loop.close()


@pytest.mark.parametrize('actor',['technical','carol','admin'])
def test_f09_only_actual_human_owner_can_share_even_with_both_grants(modules,tmp_path,actor):
    with running(modules,tmp_path) as env:
        async def run():
            a,b=await env.subject('alice'),await env.subject('bob')
            f,_=(await env.call('alice',a,'create',name='Private',nutrients={}))['data']
            for scope in ['foods:write','grants:manage']:
                await env.rt.worker(env.rt.db.grant,actor,a,scope,datetime.now(timezone.utc)+timedelta(days=1))
            before=await env.dump()
            with pytest.raises(modules.authorization.AccessDenied):
                await env.call(actor,a,'share',food=f,expected_version=1,recipient=b,allow_copy=True)
            assert await env.dump()==before
            # Self-share into a foreign human actor's own Subject is equally forbidden.
            if actor!='technical':
                with pytest.raises(modules.authorization.AccessDenied):
                    await env.call(actor,a,'share',food=f,expected_version=1,recipient=await env.subject(actor),allow_copy=True)
                assert await env.dump()==before
        env.loop.run_until_complete(run())


def test_f10_disabled_recipient_revocable_and_repeat_semantics(modules,tmp_path):
    with running(modules,tmp_path) as env:
        async def run():
            a,b=await env.subject('alice'),await env.subject('bob')
            f,r=(await env.call('alice',a,'create',name='Private',nutrients={'protein':n(16)}))['data']
            await env.call('alice',a,'share',food=f,expected_version=1,recipient=b,allow_copy=True)
            await env.rt.worker(env.rt.db.book_snapshot,b,'bob',r,250,'2026-12-21')
            await env.rt.worker(lambda:env.rt.db.get_connection().execute("UPDATE subjects SET status='disabled' WHERE id=?",(b,)))
            await env.rt.worker(lambda:env.rt.db.get_connection().commit())
            result=await env.call('alice',a,'share',food=f,expected_version=2,recipient=b,revoke=True)
            assert 'error' not in result
            current=(await env.call('alice',a,'get',food=f))['data']
            before=await env.dump()
            assert (await env.call('alice',a,'share',food=f,expected_version=2,recipient=b,revoke=True))['error']['code']=='conflict'
            assert await env.dump()==before
            for recipient in [b,'unknown-subject']:
                repeated=await env.call('alice',a,'share',food=f,expected_version=current['version'],recipient=recipient,revoke=True)
                assert repeated['data']==current['revision_id']
                assert await env.dump()==before
            await env.rt.worker(lambda:env.rt.db.get_connection().execute("UPDATE subjects SET status='bound' WHERE id=?",(b,)))
            await env.rt.worker(lambda:env.rt.db.get_connection().commit())
            assert (await env.call('bob',b,'get',food=f))['error']['code']=='not_found'
            assert await env.rt.worker(lambda:env.rt.db.get_connection().execute('SELECT COUNT(*) FROM food_copy_permissions WHERE food_id=?',(f,)).fetchone()[0])==0
            assert await env.rt.worker(lambda:env.rt.db.get_connection().execute("SELECT consumed_scaled FROM diary_snapshot_nutrients WHERE code='protein'").fetchone()[0])==40000
        env.loop.run_until_complete(run())


async def adopted(env):
    a=await env.subject('alice')
    root=await env.rt.worker(lambda:env.rt.db.get_connection().execute("SELECT f.id FROM foods f JOIN subjects s ON s.id=f.owner_subject_id WHERE s.status='legacy_unbound' LIMIT 1").fetchone()[0])
    f,r=await env.rt.worker(env.rt.db.catalog_adopt_legacy,'alice',root,'explicit single-item selection')
    r=await env.rt.worker(env.rt.db.confirm_food_basis,f,1,100,'g','alice','explicit label basis')
    await env.rt.worker(env.rt.db.grant,'technical',a,'foods:write',datetime.now(timezone.utc)+timedelta(days=1))
    return a,f,r


@pytest.mark.parametrize('actor',['alice','technical'])
def test_f11_copy_chain_preserves_legacy_review_obligation(modules,tmp_path,actor):
    with running(modules,tmp_path) as env:
        async def run():
            a,f,r=await adopted(env)
            copy,_=(await env.call(actor,a,'duplicate',food=f))['data']
            second,_=(await env.call(actor,a,'duplicate',food=copy))['data']
            for food in [f,copy,second]:
                item=(await env.call('alice',a,'get',food=food))['data']
                before=await env.dump()
                response=await env.call(actor,a,'update',food=food,expected_version=item['version'],nutrients={'protein':n(99)})
                assert response['error']['code']=='validation_error'
                assert await env.dump()==before
                assert (await env.call('alice',a,'get',food=food))['data']['nutrients']['protein']['status']=='legacy_unverified'
        env.loop.run_until_complete(run())


@pytest.mark.parametrize('basis',[100,100.0,'100.000'])
def test_f12_equal_basis_preserves_confirmation_and_full_form(modules,tmp_path,basis):
    with running(modules,tmp_path) as env:
        async def run():
            a,f,r=await adopted(env)
            original=(await env.call('alice',a,'get',food=f))['data']
            renamed=(await env.call('alice',a,'update',food=f,expected_version=2,name='Rename',basis=basis,unit='g'))['data']
            assert await env.rt.worker(env.rt.db._basis_trusted,renamed)
            confirmation=await env.rt.worker(lambda:tuple(env.rt.db.get_connection().execute('SELECT actor_id,evidence,origin_revision FROM basis_confirmations WHERE revision_id=?',(renamed,)).fetchone()))
            assert confirmation==('alice','explicit label basis',r)
            result=await env.call('technical',a,'update',food=f,expected_version=3,name='Full form',basis=basis,unit='g',nutrients=original['nutrients'],metadata={'brand':original['brand'],'barcode':original['barcode']},portions=[])
            assert 'error' not in result
            assert await env.rt.worker(env.rt.db._basis_trusted,result['data'])
            item=(await env.call('alice',a,'get',food=f))['data']
            assert item['nutrients']['protein']['status']=='legacy_unverified'
        env.loop.run_until_complete(run())


@pytest.fixture
def historical(tmp_path,monkeypatch):
    packages=[]
    def load(ref):
        name='history_'+ref;packages.append(name)
        target=tmp_path/name;target.mkdir(exist_ok=True)
        data=subprocess.check_output(['git','archive',ref,'custom_components/hanutrition'],cwd=Path(__file__).resolve().parents[1])
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:archive.extractall(target,filter='data')
        package=ModuleType(name);package.__path__=[str(target/'custom_components/hanutrition')]
        monkeypatch.setitem(sys.modules,name,package)
        return importlib.import_module(name+'.database')
    yield load
    for name in list(sys.modules):
        if any(name==prefix or name.startswith(prefix+'.') for prefix in packages):sys.modules.pop(name,None)


@pytest.mark.parametrize('bad',['negative_goal','infinite_portion'])
def test_f13_real_v3_to_current_keeps_v4_functional_preflight(modules,tmp_path,historical,bad):
    old=historical('56f8f99');prior=historical('ee8bc3a')
    path=tmp_path/'historical.db';db=old.NutritionDatabase(str(path),str(tmp_path));db.initialize()
    try:
        if bad=='negative_goal':db.add_user('Synthetic invalid',goal_protein=-1)
        else:db.add_food_to_db('Synthetic invalid',1,1,1,1,serving_g=float('inf'))
    finally:db.close()
    before=path.read_bytes()
    # The previously accepted v4 implementation rejects this exact predecessor DB.
    older=prior.NutritionDatabase(str(path),str(tmp_path))
    try:
        with pytest.raises(prior.migration.MigrationError):older.initialize()
    finally:older.close()
    assert path.read_bytes()==before
    for _ in range(2):
        current=modules.database.NutritionDatabase(str(path),str(tmp_path))
        try:
            with pytest.raises(modules.database.migration.MigrationError) as failure:current.initialize()
            assert all(e['category']=='functional' for e in failure.value.report['errors'])
        finally:current.close()
        assert path.read_bytes()==before
    assert not list(tmp_path.glob('*.backup'))


@pytest.mark.parametrize('scopes',[{'foods:write'},{'grants:manage'},set()])
def test_f09_owner_missing_either_scope_cannot_share_or_revoke(modules,tmp_path,scopes):
    with running(modules,tmp_path) as env:
        async def run():
            a,b=await env.subject('alice'),await env.subject('bob')
            f,_=(await env.call('alice',a,'create',name='Private',nutrients={}))['data']
            await env.call('alice',a,'share',food=f,expected_version=1,recipient=b,allow_copy=True)
            await env.rt.worker(env.rt.db.configure_identity,'alice','human',a,scopes)
            before=await env.dump()
            for revoke in [False,True]:
                with pytest.raises(modules.authorization.AccessDenied):await env.call('alice',a,'share',food=f,expected_version=2,recipient=b,revoke=revoke,allow_copy=True)
                assert await env.dump()==before
        env.loop.run_until_complete(run())


@pytest.mark.parametrize('actor',['technical','carol','admin'])
def test_f09_delegated_actor_cannot_revoke_owner_share(modules,tmp_path,actor):
    with running(modules,tmp_path) as env:
        async def run():
            a,b=await env.subject('alice'),await env.subject('bob')
            f,_=(await env.call('alice',a,'create',name='Private',nutrients={}))['data']
            await env.call('alice',a,'share',food=f,expected_version=1,recipient=b,allow_copy=True)
            for scope in ['foods:write','grants:manage']:await env.rt.worker(env.rt.db.grant,actor,a,scope,datetime.now(timezone.utc)+timedelta(days=1))
            before=await env.dump()
            with pytest.raises(modules.authorization.AccessDenied):await env.call(actor,a,'share',food=f,expected_version=2,recipient=b,revoke=True)
            assert await env.dump()==before
        env.loop.run_until_complete(run())


@pytest.mark.parametrize('stage',['unreviewed','partial','complete'])
def test_f11_review_status_evidence_copies_status_revisions_and_snapshots(modules,tmp_path,stage):
    with running(modules,tmp_path) as env:
        async def run():
            a,f,r=await adopted(env)
            before_original=await env.rt.worker(lambda:tuple(env.rt.db.get_connection().execute('SELECT * FROM food_revisions WHERE id=?',(r,)).fetchone()))
            if stage!='unreviewed':
                values={'protein':n(16)}
                if stage=='complete':
                    values.update({code:n(1,code) for code in ['energy_kcal','fat','carbohydrate_available','carbohydrate_total']})
                    values['legacy_carbohydrate']=n(None,'legacy_carbohydrate','missing')
                r=(await env.call('alice',a,'review',food=f,expected_version=2,values=values,evidence='explicit '+stage+' label check'))['data']
            await env.rt.worker(env.rt.db.book_snapshot,a,'alice',r,250,'2026-12-21')
            snapshots=await env.rt.worker(lambda:[tuple(row) for row in env.rt.db.get_connection().execute('SELECT * FROM diary_snapshot_nutrients')])
            for _ in range(2):
                f,copied=(await env.call('technical',a,'duplicate',food=f))['data']
                assert await env.rt.worker(env.rt.db._basis_trusted,copied)
                current=(await env.call('alice',a,'get',food=f))['data']
                assert current['nutrients']['protein']['status']==('legacy_unverified' if stage=='unreviewed' else 'known')
                if stage!='unreviewed':
                    evidence=await env.rt.worker(lambda:tuple(env.rt.db.get_connection().execute("SELECT actor_id,evidence FROM nutrient_reviews WHERE revision_id=? AND code='protein'",(copied,)).fetchone()))
                    assert evidence==('alice','explicit '+stage+' label check')
                for operation,changes in [('update',{'name':'Rename'}),('archive',{}),('archive',{'archived':False})]:
                    current=(await env.call('alice',a,'get',food=f,archived=True))['data']
                    result=await env.call('technical',a,operation,food=f,expected_version=current['version'],**changes)
                    assert 'error' not in result
                current=(await env.call('alice',a,'get',food=f))['data']
                prior=await env.dump()
                for actor in ['alice','technical']:
                    assert (await env.call(actor,a,'update',food=f,expected_version=current['version'],nutrients={'protein':n(99)}))['error']['code']=='validation_error'
                    assert await env.dump()==prior
                assert (await env.call('technical',a,'review',food=f,expected_version=current['version'],values={'protein':n(99)},evidence='not human'))['error']['code']=='validation_error'
                assert await env.dump()==prior
            assert await env.rt.worker(lambda:[tuple(row) for row in env.rt.db.get_connection().execute('SELECT * FROM diary_snapshot_nutrients')])==snapshots
            assert await env.rt.worker(lambda:tuple(env.rt.db.get_connection().execute('SELECT * FROM food_revisions WHERE id=?',(before_original[0],)).fetchone()))==before_original
            # Independent, explicitly new manual inputs remain allowed with write permission.
            manual,_=(await env.call('technical',a,'create',name='Independent manual',nutrients={'protein':n(2)},provenance='explicit independent manual input'))['data']
            assert 'error' not in await env.call('technical',a,'update',food=manual,expected_version=1,nutrients={'protein':n(3)})
        env.loop.run_until_complete(run())


def test_f12_actual_basis_change_requires_human_and_rechecks_values(modules,tmp_path):
    with running(modules,tmp_path) as env:
        async def run():
            a,f,r=await adopted(env)
            checked=(await env.call('alice',a,'review',food=f,expected_version=2,values={'protein':n(16)},evidence='protein checked'))['data']
            before=await env.dump()
            for actor in ['alice','technical']:
                assert (await env.call(actor,a,'update',food=f,expected_version=3,basis=100,unit='ml',nutrients={'protein':n(16)},portions=[]))['error']['code']=='validation_error'
                assert await env.dump()==before
            changed=await env.rt.worker(env.rt.db.confirm_food_basis,f,3,100,'ml','alice','explicit new volume basis')
            assert await env.rt.worker(env.rt.db._basis_trusted,changed)
            item=(await env.call('alice',a,'get',food=f))['data']
            assert item['basis']['unit']=='ml' and item['nutrients']['protein']['status']=='legacy_unverified'
            assert (await env.call('alice',a,'get',food=f,revision=checked))['data']['nutrients']['protein']['status']=='known'
        env.loop.run_until_complete(run())


@pytest.mark.parametrize('bad',['negative_goal','infinite_portion'])
def test_f13_already_bug_migrated_v5_denied_readonly(modules,tmp_path,historical,bad):
    old=historical('56f8f99');bug=historical('94a40be');path=tmp_path/'already-v5.db'
    db=old.NutritionDatabase(str(path),str(tmp_path));db.initialize()
    try:
        if bad=='negative_goal':db.add_user('Synthetic invalid',goal_protein=-1)
        else:db.add_food_to_db('Synthetic invalid',1,1,1,1,serving_g=float('inf'))
    finally:db.close()
    db=bug.NutritionDatabase(str(path),str(tmp_path));db.initialize();db.close()
    original=path.read_bytes();files=set(tmp_path.iterdir())
    for _ in range(2):
        db=modules.database.NutritionDatabase(str(path),str(tmp_path))
        try:
            with pytest.raises(modules.database.migration.MigrationError) as failure:db.initialize()
            assert {e['category'] for e in failure.value.report['errors']}=={'functional'}
        finally:db.close()
        assert path.read_bytes()==original and set(tmp_path.iterdir())==files


def test_f13_valid_unattested_v5_once_checked_backed_up_no_enduring_legacy_dependency(modules,tmp_path,historical):
    import json
    old=historical('56f8f99');bug=historical('94a40be');path=tmp_path/'valid-v5.db'
    db=old.NutritionDatabase(str(path),str(tmp_path));db.initialize();db.close()
    db=bug.NutritionDatabase(str(path),str(tmp_path));db.initialize();db.close()
    from contextlib import closing
    with closing(sqlite3.connect(path)) as original_connection: original_dump=tuple(original_connection.iterdump())
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        db.initialize();c=db.get_connection()
        result=json.loads(c.execute('SELECT report_json FROM migration_reports WHERE version=5').fetchone()[0])
        assert result['functional_preflight']=='retrospective_v3_to_v4'
        backups=list(tmp_path.glob('*.pre-p14e-*.backup'));assert len(backups)==1
        with closing(sqlite3.connect(backups[0])) as backup:
            assert tuple(backup.iterdump())==original_dump
            assert backup.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        recovery=tmp_path/'recovery';recovery.mkdir()
        restored=recovery/'restored.db';modules.database.migration.restore_backup(backups[0],restored)
        with closing(sqlite3.connect(restored)) as backup: assert tuple(backup.iterdump())==original_dump
        verified=modules.database.NutritionDatabase(str(restored),str(recovery))
        try:verified.initialize();assert verified.get_connection().execute('PRAGMA user_version').fetchone()[0]==5
        finally:verified.close()
        normalized=[tuple(row) for row in c.execute('SELECT * FROM food_revisions')]
        # Later irrelevant legacy mutations are not a fresh source for normalized models.
        c.execute('UPDATE users SET goal_protein=-1');c.commit();db.close();db.initialize()
        assert [tuple(row) for row in db.get_connection().execute('SELECT * FROM food_revisions')]==normalized
        assert len(list(tmp_path.glob('*.pre-p14e-*.backup')))==1
    finally:db.close()


@pytest.mark.parametrize('source',['fresh',0,1,2,3,4,5,999])
def test_f13_real_version_matrix_backup_restore_reopen(modules,tmp_path,historical,source):
    from contextlib import closing
    path=tmp_path/'matrix.db';before={}
    refs={0:'7a3bb4d',1:'2bddf92',2:'e1f021e',3:'56f8f99',4:'25748f4',5:'94a40be'}
    if source in refs:
        old=historical(refs[source]);db=old.NutritionDatabase(str(path),str(tmp_path));db.initialize();db.close()
        with closing(sqlite3.connect(path)) as c:
            assert c.execute('PRAGMA user_version').fetchone()[0]==source
            for table, in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
                columns=[r[1] for r in c.execute('PRAGMA table_info('+table+')')]
                before[table]=(columns,c.execute('SELECT '+','.join(columns)+' FROM '+table).fetchall())
    elif source==999:
        with closing(sqlite3.connect(path)) as c:c.execute('PRAGMA user_version=999')
        original=path.read_bytes()
    db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        if source==999:
            with pytest.raises(ValueError):db.initialize()
            assert path.read_bytes()==original
            return
        db.initialize();c=db.get_connection()
        assert c.execute('PRAGMA user_version').fetchone()[0]==5
        assert [r[0] for r in c.execute('SELECT version FROM schema_migrations ORDER BY version')]==[1,2,3,4,5]
        for table,(columns,rows) in before.items():
            current=c.execute('SELECT '+','.join(columns)+' FROM '+table).fetchall()
            assert all(tuple(row) in [tuple(r) for r in current] for row in rows),table
        dump=tuple(c.iterdump());db.close();db.initialize();assert tuple(db.get_connection().iterdump())==dump
        if source not in {'fresh',5}:
            backup=list(tmp_path.glob('matrix.db.pre-p13-*.backup'));assert len(backup)==1
            restored=tmp_path/'restored.db';modules.database.migration.restore_backup(backup[0],restored)
            with closing(sqlite3.connect(restored)) as c:assert c.execute('PRAGMA user_version').fetchone()[0]==source
            restore=modules.database.NutritionDatabase(str(restored),str(tmp_path))
            try:restore.initialize();assert restore.get_connection().execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            finally:restore.close()
    finally:db.close()


def test_f13_sqlite_foreign_key_damage_classified_separately(modules,tmp_path,historical):
    old=historical('56f8f99');path=tmp_path/'orphan.db';db=old.NutritionDatabase(str(path),str(tmp_path));db.initialize();db.close()
    from contextlib import closing
    with closing(sqlite3.connect(path)) as c:
        c.execute("INSERT INTO meals(user_id,meal_type,meal_date) VALUES(999,'snack','2026-12-21')");c.commit()
    original=path.read_bytes();db=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        with pytest.raises(modules.database.migration.MigrationError) as failure:db.initialize()
        assert {e['category'] for e in failure.value.report['errors']}=={'sqlite_integrity'}
    finally:db.close()
    assert path.read_bytes()==original


def test_f12_full_form_without_readonly_original_evidence_preserves_it(modules,tmp_path):
    with running(modules,tmp_path) as env:
        async def run():
            a,f,r=await adopted(env)
            item=(await env.call('alice',a,'get',food=f))['data']
            values={code:{key:value for key,value in nutrient.items() if key!='legacy_exact'} for code,nutrient in item['nutrients'].items()}
            updated=(await env.call('technical',a,'update',food=f,expected_version=2,name='Full form without readonly evidence',basis='100.000',unit='g',nutrients=values))['data']
            assert await env.rt.worker(env.rt.db._basis_trusted,updated)
            current=(await env.call('alice',a,'get',food=f))['data']
            assert current['nutrients']==item['nutrients']
        env.loop.run_until_complete(run())


def test_f11_historical_known_without_nutrient_review_is_not_newly_trusted(modules,tmp_path,historical):
    old=historical('94a40be');path=tmp_path/'old-known.db';db=old.NutritionDatabase(str(path),str(tmp_path));db.initialize()
    try:
        a=db.create_subject();db.configure_identity('alice','human',a,{'foods:read','foods:write','grants:manage'})
        root=db.get_connection().execute("SELECT f.id FROM foods f JOIN subjects s ON s.id=f.owner_subject_id WHERE s.status='legacy_unbound' LIMIT 1").fetchone()[0]
        f,_=db.catalog_adopt_legacy('alice',root,'historical explicit selection')
        db.confirm_food_basis(f,1,100,'g','alice','historical basis only')
        copied,_=db.catalog_duplicate(a,f)
        db.catalog_update(a,copied,1,nutrients={'protein':n(99)})
        r=db.confirm_food_basis(copied,2,100,'g','alice','historical basis only, not a nutrient review')
        db.book_snapshot(a,'alice',r,100,'2026-12-21')
        original=[tuple(row) for row in db.get_connection().execute('SELECT * FROM diary_snapshot_nutrients')]
    finally:db.close()
    async def run():
        rt=modules.runtime.Runtime(str(path),str(tmp_path));await rt.open()
        try:
            hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))))
            item=(await rt.catalog.execute(hass,NS(user_id='alice'),a,'get',food=copied))['data']
            assert item['basis_status']=='known'
            assert item['nutrients']['protein']['status']=='legacy_unverified'
            assert item['normalized_nutrients']['protein']['value'] is None
            await rt.worker(rt.db.book_snapshot,a,'alice',r,100,'2026-12-22')
            latest=await rt.worker(lambda:tuple(rt.db.get_connection().execute("SELECT n.consumed_scaled,n.status FROM diary_snapshot_nutrients n JOIN diary_entry_revisions e ON e.id=n.entry_revision_id WHERE e.local_date='2026-12-22' AND n.code='protein'").fetchone()))
            assert latest==(None,'legacy_unverified')
            assert (await rt.worker(lambda:[tuple(row) for row in rt.db.get_connection().execute('SELECT * FROM diary_snapshot_nutrients')]))[:len(original)]==original
        finally:await rt.close()
    asyncio.run(run())
