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
