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
            assert await env.rt.worker(lambda:env.rt.db.get_connection().execute('SELECT consumed_scaled FROM diary_snapshot_nutrients').fetchone()[0])==40000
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
