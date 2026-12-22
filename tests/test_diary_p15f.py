"""Independent F16–F21 review regressions; no legacy test relaxation."""
import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import pytest
from test_catalog import n, portion

async def fixture(modules, tmp_path, check):
    rt=modules.runtime.Runtime(str(tmp_path/'review.db'),str(tmp_path));await rt.open()
    hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))),config=NS(time_zone='Europe/Berlin'))
    a=await rt.worker(rt.db.create_subject)
    await rt.worker(rt.db.configure_identity,'alice','human',a,{'foods:read','foods:write','diary:read','diary:write','diary:delete'})
    async def call(op,**p):return await rt.application.execute(hass,NS(user_id='alice'),a,op,**p)
    f,r=await rt.worker(lambda:rt.db.catalog_create(a,'Review',{'protein':n(16)},portions=[portion('Becher',250)]))
    pid=await rt.worker(lambda:rt.db.catalog_get(a,f)['portions'][0]['id'])
    p=dict(food_id=f,food_revision=r,quantity=125,unit='g',local_date='2026-12-22',meal_type='snack',portion_id=pid,multiplier=.5)
    try:await check(rt,a,call,p)
    finally:await rt.close()

@pytest.mark.parametrize('bad',[None,'',[],{},'nonexistent'])
def test_f16_explicit_revision(modules,tmp_path,bad):
    async def check(rt,a,call,p):
        result=await call('diary/create_entry',**{**p,'food_revision':bad},idempotency_key='bad')
        assert 'error' in result,result
    asyncio.run(fixture(modules,tmp_path,check))

@pytest.mark.parametrize('changes',[{'note':'updated'},{'local_date':'2026-12-23'},{'meal_type':'lunch'},{'quantity':125,'unit':'g','local_date':'2026-12-22','meal_type':'snack','note':''}])
def test_f17_portion_survives_metadata_and_fullform(modules,tmp_path,changes):
    async def check(rt,a,call,p):
        entry=(await call('diary/create_entry',**p,idempotency_key='create'))['data']['entry_id']
        result=await call('diary/update_entry',entry_id=entry,expected_version=1,changes=changes,idempotency_key='update')
        assert 'data' in result,result
        current=(await call('diary/get_entry',entry_id=entry))['data']
        assert (current['portion_id'],current['multiplier'],current['quantity'])==(p['portion_id'],.5,125)
    asyncio.run(fixture(modules,tmp_path,check))

def test_f19_delete_revision_status(modules,tmp_path):
    async def check(rt,a,call,p):
        entry=(await call('diary/create_entry',**p,idempotency_key='create'))['data']['entry_id']
        proposal=(await call('diary/delete_proposal',entry_id=entry,expected_version=1,idempotency_key='proposal'))['data']
        await call('diary/confirm_delete',proposal_id=proposal['proposal_id'],idempotency_key='confirm')
        current=(await call('diary/get_entry',entry_id=entry))['data']
        old=(await call('diary/get_entry',entry_id=entry,revision=1))['data']
        assert current['change_reason']=='delete_entry'
        assert current['deleted'] and current['revision_deleted']
        assert old['deleted'] and not old['revision_deleted']
        assert old['change_reason']=='create_entry'
        assert current['nutrients']==old['nutrients']
    asyncio.run(fixture(modules,tmp_path,check))

def test_f20_pending_and_reject_original_proposal(modules,tmp_path):
    async def check(rt,a,call,p):
        entry=(await call('diary/create_entry',**p,idempotency_key='create'))['data']['entry_id']
        proposal=(await call('diary/delete_proposal',entry_id=entry,expected_version=1,idempotency_key='proposal'))['data']
        pending=await call('diary/pending_deletions')
        assert 'data' in pending,pending
        assert pending['data']['proposals'][0]['proposal_id']==proposal['proposal_id']
        result=await call('diary/reject_delete',proposal_id=proposal['proposal_id'],idempotency_key='reject')
        assert result['data']['status']=='rejected'
        assert not (await call('diary/get_entry',entry_id=entry))['data']['deleted']
        assert (await call('diary/confirm_delete',proposal_id=proposal['proposal_id'],idempotency_key='confirm'))['error']['code']=='conflict'
        assert (await call('diary/pending_deletions'))['data']['proposals']==[]
    asyncio.run(fixture(modules,tmp_path,check))

def test_f16_history_race_and_update_validation(modules,tmp_path):
    async def check(rt,a,call,p):
        _,other=await rt.worker(lambda:rt.db.catalog_create(a,'Other',{'protein':n(20)}))
        await rt.worker(lambda:rt.db.catalog_update(a,p['food_id'],1,nutrients={'protein':n(99)}))
        entry=(await call('diary/create_entry',**p,idempotency_key='create'))['data']['entry_id']
        saved=(await call('diary/get_entry',entry_id=entry))['data']
        assert saved['nutrients']['protein']['value']==20
        for i,bad in enumerate([None,'',{},[],other]):
            before=await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
            result=await call('diary/update_entry',entry_id=entry,expected_version=1,changes={'food_id':p['food_id'],'food_revision':bad},idempotency_key=str(i))
            assert 'error' in result,result
            assert before==await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
        assert 'error' in await call('diary/create_entry',**{k:v for k,v in p.items() if k!='food_revision'},idempotency_key='missing')
        assert 'error' in await call('diary/update_entry',entry_id=entry,expected_version=1,changes={'food_id':p['food_id']},idempotency_key='missing-update')
        await call('diary/update_entry',entry_id=entry,expected_version=1,changes={'quantity':80},idempotency_key='amount')
        current=(await call('diary/get_entry',entry_id=entry))['data']
        assert current['portion_id'] is None and current['multiplier'] is None and current['quantity']==80
        assert (await call('diary/get_entry',entry_id=entry,revision=1))['data']=={**saved,'version':2}
    asyncio.run(fixture(modules,tmp_path,check))

def test_f20_revoke_stale_expiry_and_persistent_consumption(modules,tmp_path):
    from datetime import datetime,timezone,timedelta
    from unittest.mock import patch
    async def check(rt,a,call,p):
        await rt.worker(rt.db.configure_identity,'agent','technical',None,{'diary:read','diary:delete'})
        grants=[await rt.worker(rt.db.grant,'agent',a,scope,datetime(2999,1,1,tzinfo=timezone.utc)) for scope in ('diary:read','diary:delete')]
        async def proposal(key):
            entry=(await call('diary/create_entry',**p,idempotency_key=key))['data']['entry_id']
            return entry,(await rt.application.execute(NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))),config=NS(time_zone='Europe/Berlin')),NS(user_id='agent'),a,'diary/delete_proposal',entry_id=entry,expected_version=1,idempotency_key=key))['data']['proposal_id']
        entry,pid=await proposal('revoked')
        await rt.worker(rt.db.revoke,grants[1])
        assert (await call('diary/confirm_delete',proposal_id=pid,idempotency_key='revoked'))['error']['code']=='forbidden'
        await rt.worker(rt.db.grant,'agent',a,'diary:delete',datetime(2999,1,1,tzinfo=timezone.utc))
        await call('diary/update_entry',entry_id=entry,expected_version=1,changes={'note':'stale'},idempotency_key='stale')
        assert (await call('diary/confirm_delete',proposal_id=pid,idempotency_key='stale'))['error']['code']=='conflict'
        entry,pid=await proposal('expire')
        class Future(datetime):
            @classmethod
            def now(cls,tz=None):return datetime.now(tz)+timedelta(minutes=11)
        import sys
        diary=sys.modules[rt.db.diary_confirm_delete.__module__]
        with patch.object(diary,'datetime',Future):
            assert (await call('diary/confirm_delete',proposal_id=pid,idempotency_key='expired'))['error']['code']=='confirmation_expired'
            assert (await call('diary/reject_delete',proposal_id=pid,idempotency_key='expired-reject'))['error']['code']=='confirmation_expired'
        entry,pid=await proposal('reject')
        args=dict(proposal_id=pid,idempotency_key='reject')
        assert (await call('diary/reject_delete',**args))['data']['status']=='rejected'
        # Reopen actual database connection, not a replacement in-memory repository.
        await rt.worker(rt.db.close);await rt.worker(rt.db.initialize)
        assert (await call('diary/reject_delete',**args))['data']['status']=='rejected'
        assert (await call('diary/confirm_delete',proposal_id=pid,idempotency_key='consumed'))['error']['code']=='conflict'
    asyncio.run(fixture(modules,tmp_path,check))

def test_f21_legacy_exact_separate_from_trusted_value(modules,tmp_path):
    from test_migration import legacy
    path=tmp_path/'legacy.db';writer=legacy(path);writer.commit();writer.close()
    db=modules.database.NutritionDatabase(str(path),str(tmp_path));db.initialize()
    try:
        row=db.get_connection().execute('SELECT id,subject_id FROM diary_entries WHERE legacy_entry_id=1').fetchone()
        original=db.diary_get_entry(row['subject_id'],row['id'])
        metric=original['nutrients']['energy_kcal']
        assert metric['legacy_exact']=='123.456789' and metric['status']=='legacy_unverified' and metric['value'] is None
        assert db.diary_day_summary(row['subject_id'],'2026-12-20')['metrics']['energy_kcal']['known_sum'] is None
    finally:db.close()
