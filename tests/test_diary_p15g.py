"""Independent P1.5g regressions, executed RED before fixes."""
import asyncio
from datetime import datetime,timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import pytest
from test_catalog import n,portion
from test_diary_p15f import fixture

@pytest.mark.parametrize('other_food',[False,True])
@pytest.mark.parametrize('multiplier',[None,2])
def test_f22_new_selection_multiplier(modules,tmp_path,other_food,multiplier):
    async def check(rt,a,call,p):
        if other_food:
            f,r=await rt.worker(lambda:rt.db.catalog_create(a,'B',{'protein':n(20)},portions=[portion('Neu',200)]))
        else:
            f=p['food_id'];await rt.worker(lambda:rt.db.catalog_update(a,f,1,portions=[portion('Neu',200)]))
            r=await rt.worker(lambda:rt.db.catalog_get(a,f)['revision_id'])
        pid=await rt.worker(lambda:rt.db.catalog_get(a,f)['portions'][0]['id'])
        entry=(await call('diary/create_entry',**p,idempotency_key='create'))['data']['entry_id']
        old=(await call('diary/get_entry',entry_id=entry))['data']
        changes=dict(food_id=f,food_revision=r,quantity=200,unit='g',portion_id=pid)
        if multiplier is not None:changes['multiplier']=multiplier
        result=await call('diary/update_entry',entry_id=entry,expected_version=1,changes=changes,idempotency_key='switch')
        assert 'data' in result,result
        current=(await call('diary/get_entry',entry_id=entry))['data']
        assert current['quantity']==200*(multiplier or 1)
        assert current['multiplier']==(multiplier or 1)
        assert current['nutrients']['protein']['value']==(40 if other_food else 32)*(multiplier or 1)
        assert (await call('diary/get_entry',entry_id=entry,revision=1))['data']=={**old,'version':2}
        await call('diary/update_entry',entry_id=entry,expected_version=2,changes={'note':'preserve'},idempotency_key='note')
        assert (await call('diary/get_entry',entry_id=entry))['data']['multiplier']==(multiplier or 1)
    asyncio.run(fixture(modules,tmp_path,check))

@pytest.mark.parametrize('state',['missing','inactive','readonly','identity_disabled','scope_removed'])
def test_f23_requester_current_ha_rights(modules,tmp_path,state):
    async def check(rt,a,call,p):
        b=await rt.worker(rt.db.create_subject)
        await rt.worker(rt.db.configure_identity,'bob','human',b,{'diary:read','diary:delete'})
        for scope in ('diary:read','diary:delete'):await rt.worker(rt.db.grant,'bob',a,scope,datetime(2999,1,1,tzinfo=timezone.utc))
        entry=(await call('diary/create_entry',**p,idempotency_key='create'))['data']['entry_id']
        proposal=(await call('diary/delete_proposal',entry_id=entry,expected_version=1,idempotency_key='proposal'))['data']
        if state=='identity_disabled':await rt.worker(rt.db.configure_identity,'alice','human',a,{'diary:read','diary:delete'},False)
        if state=='scope_removed':await rt.worker(rt.db.configure_identity,'alice','human',a,{'diary:read'})
        bad=None if state=='missing' else NS(is_active=state!='inactive',groups=[NS(id='system-read-only')] if state=='readonly' else [])
        async def user(actor):return bad if actor=='alice' else NS(is_active=True,groups=[])
        hass=NS(auth=NS(async_get_user=AsyncMock(side_effect=user)),config=NS(time_zone='Europe/Berlin'))
        before=await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
        result=await rt.application.execute(hass,NS(user_id='bob'),a,'diary/confirm_delete',proposal_id=proposal['proposal_id'],idempotency_key='confirm')
        assert result.get('error',{}).get('code')=='forbidden',result
        assert before==await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
    asyncio.run(fixture(modules,tmp_path,check))

def test_f22_same_revision_portion_only(modules,tmp_path):
    async def check(rt,a,call,p):
        f,r=await rt.worker(lambda:rt.db.catalog_create(a,'Two',{'protein':n(20)},portions=[portion('First',250),portion('Second',200)]))
        portions=await rt.worker(lambda:rt.db.catalog_get(a,f)['portions'])
        first=next(x for x in portions if x['quantity']==250);second=next(x for x in portions if x['quantity']==200)
        entry=(await call('diary/create_entry',**{**p,'food_id':f,'food_revision':r,'portion_id':first['id']},idempotency_key='create'))['data']['entry_id']
        assert 'data' in await call('diary/update_entry',entry_id=entry,expected_version=1,changes={'portion_id':second['id']},idempotency_key='switch')
        saved=(await call('diary/get_entry',entry_id=entry))['data']
        assert saved['quantity']==200 and saved['multiplier']==1 and saved['nutrients']['protein']['value']==40
        assert (await call('diary/get_entry',entry_id=entry,revision=1))['data']['quantity']==125
    asyncio.run(fixture(modules,tmp_path,check))
