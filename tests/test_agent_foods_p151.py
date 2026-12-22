"""P1.5.1 application acceptance; all writes use authorized services."""
import asyncio
from test_diary_p15f import fixture
from test_catalog import n

def test_ensure_parallel_and_reuse(modules,tmp_path):
    async def check(rt,a,call,p):
        data=dict(name='Pizza Peragia 24 cm',nutrients={'protein':{**n(12),'status':'estimated','method':'Synthetische typische Rezeptur; Masse geschätzt'}},metadata={'brand':'Synthetisches Restaurant'},portions=[{'label':'Ganze Pizza 24 cm','quantity':400,'unit':'g','conversion_source':'Explizite Massenschätzung 400 g; nicht gewogen'}])
        replies=await asyncio.gather(*[call('foods/ensure',**data,idempotency_key=str(i)) for i in range(3)])
        assert all('data' in x for x in replies),replies
        assert len({x['data']['food']['food_id'] for x in replies})==1
        assert sorted(x['data']['status'] for x in replies)==['created','reused','reused']
        food=replies[0]['data']['food'];assert food['nutrients']['protein']['status']=='estimated'
        changed=await call('foods/ensure',**{**data,'nutrients':{'protein':n(99)}},idempotency_key='again')
        assert changed['data']['food']['nutrients']['protein']['value']==12
        assert food['nutrients']['fat']['status']=='missing'
    asyncio.run(fixture(modules,tmp_path,check))

def test_ensure_search_failure_no_create(modules,tmp_path):
    async def check(rt,a,call,p):
        original=rt.db.catalog_search
        def fail(*args,**kwargs):raise ValueError('synthetic search timeout')
        rt.db.catalog_search=fail
        before=await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
        result=await call('foods/ensure',name='Never create',nutrients={},idempotency_key='fail')
        assert 'error' in result,result
        assert before==await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
        rt.db.catalog_search=original
    asyncio.run(fixture(modules,tmp_path,check))

def test_capture_peragia_partial_resume_and_half(modules,tmp_path):
    import sys
    from pathlib import Path
    from types import SimpleNamespace as NS
    from unittest.mock import AsyncMock
    from datetime import datetime,timezone
    sys.path.insert(0,str(Path(__file__).parents[1]/'agent_adapter'))
    from hanutrition_agent.workflow import Workflow
    async def check(rt,a,call,p):
        await rt.worker(rt.db.configure_identity,'jarvis','technical',None,{'foods:read','foods:write','diary:read','diary:write'})
        for scope in ('foods:read','foods:write','diary:read'):await rt.worker(rt.db.grant,'jarvis',a,scope,datetime(2999,1,1,tzinfo=timezone.utc))
        hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))),config=NS(time_zone='Europe/Berlin'))
        class Transport:
            fail_after_commit=False
            async def request(self,subject,op,payload):
                result=await rt.application.execute(hass,NS(user_id='jarvis'),subject,op,**payload)
                if op=='diary/create_entry' and 'data' in result and self.fail_after_commit:
                    self.fail_after_commit=False;return {'error':{'code':'transport_unavailable'}}
                return result
        transport=Transport();workflow=Workflow(transport)
        spec=dict(name='Peragia 24 cm',metadata={'brand':'Synthetische Pizzeria'},nutrients={'protein':{'value':12,'status':'estimated','unit':'g','definition':'protein','method':'Typische Rezeptur; Masse ausdrücklich auf400g geschätzt'}},portions=[dict(label='Ganze Pizza 24 cm',quantity=400,unit='g',conversion_source='Geschätzte Masse, nicht gewogen')])
        evidence=dict(kind='estimate',source='Synthetisches Menü: Schinken Brokkoli Hollandaise',captured_at='2026-12-22')
        meal=dict(portion_label='Ganze Pizza 24 cm',multiplier=1,local_date='2026-12-22',meal_type='lunch')
        partial=await workflow.capture(a,spec,evidence,meal,'lunch')
        assert partial['status']=='food_ready_diary_failed' and partial['error']['code']=='forbidden'
        fid=partial['food']['food_id']
        await rt.worker(rt.db.grant,'jarvis',a,'diary:write',datetime(2999,1,1,tzinfo=timezone.utc))
        transport.fail_after_commit=True
        timeout=await workflow.capture(a,spec,evidence,meal,'lunch');assert timeout['status']=='food_ready_diary_failed'
        full=await workflow.capture(a,spec,evidence,meal,'lunch');assert full['status']=='booked',full
        assert full['food']['food_id']==fid
        assert full['summary']['data']['metrics']['protein']['known_sum']==48
        retry=await workflow.capture(a,spec,evidence,meal,'lunch');assert retry['entry']==full['entry']
        half=await workflow.capture(a,spec,evidence,{**meal,'multiplier':.5},'another-consumption');assert half['food']['food_id']==fid
        entry=(await call('diary/get_entry',entry_id=half['entry']['entry_id']))['data']
        assert entry['quantity']==200 and entry['nutrients']['protein']['value']==24 and entry['nutrients']['fat']['value'] is None
        assert entry['nutrients']['protein']['status']=='estimated'
        await rt.worker(rt.db.close);await rt.worker(rt.db.initialize)
        assert (await workflow.capture(a,spec,evidence,{**meal,'multiplier':.5},'another-consumption'))['entry']==half['entry']
    asyncio.run(fixture(modules,tmp_path,check))

def test_ambiguity_brand_and_portion_append(modules,tmp_path):
    async def check(rt,a,call,p):
        for brand in ('A','B'):
            assert (await call('foods/ensure',name='Same Pizza',metadata={'brand':brand},nutrients={'protein':n(20)},idempotency_key=brand))['data']['status']=='created'
        assert (await call('foods/ensure',name='Same Pizza',nutrients={},idempotency_key='ambiguous'))['data']['status']=='needs_selection'
        # Atomic append, not replacement of previously stored personal portions.
        for label in ('Spoon','Plate'):
            result=await call('foods/add_portion',food_id=p['food_id'],portion=dict(label=label,quantity=30,unit='g',conversion_source='Synthetic measured'),idempotency_key=label)
            assert 'data' in result,result
        current=(await call('foods/get',food_id=p['food_id']))['data'];assert len(current['personal']['portions'])==2
    asyncio.run(fixture(modules,tmp_path,check))

def test_workflow_search_error_and_adapter_write_gates():
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).parents[1]/'agent_adapter'))
    from hanutrition_agent.workflow import Workflow
    from hanutrition_agent.client import Client
    async def run():
        class FailedSearch:
            def __init__(self):self.calls=[]
            async def request(self,s,op,p):self.calls.append(op);return {'error':{'code':'transport_unavailable'}}
        client=FailedSearch();result=await Workflow(client).capture('s',{'name':'Peragia'},{},{},'intent')
        assert result['status']=='search_failed' and client.calls==['foods/search']
        readonly=Client('http://127.0.0.1:9','synthetic',{'s'})
        for op in ('foods/ensure','diary/create_entry','foods/share','diary/confirm_delete'):
            assert (await readonly.request('s',op,{}))['error']['code']=='forbidden'
        assert (await readonly.request('foreign','foods/search',{}))['error']['code']=='forbidden'
    asyncio.run(run())

def test_ensure_existing_known_and_scopes(modules,tmp_path):
    from datetime import datetime,timezone
    from types import SimpleNamespace as NS
    from unittest.mock import AsyncMock
    async def check(rt,a,call,p):
        same=await call('foods/ensure',name='Review',nutrients={'protein':{**n(99),'status':'estimated','method':'estimate'}},idempotency_key='same')
        assert same['data']['status']=='reused' and same['data']['food']['food_id']==p['food_id']
        assert same['data']['food']['nutrients']['protein']['value']==16 and same['data']['food']['nutrients']['protein']['status']=='known'
        await rt.worker(rt.db.configure_identity,'agent','technical',None,{'foods:read','foods:write'})
        for scope in ('foods:read',):await rt.worker(rt.db.grant,'agent',a,scope,datetime(2999,1,1,tzinfo=timezone.utc))
        hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))),config=NS(time_zone='Europe/Berlin'))
        result=await rt.application.execute(hass,NS(user_id='agent'),a,'foods/ensure',name='No grant',nutrients={},idempotency_key='deny')
        assert result['error']['code']=='forbidden'
        grant=await rt.worker(rt.db.grant,'agent',a,'foods:write',datetime(2999,1,1,tzinfo=timezone.utc))
        payload=dict(name='Grant replay',nutrients={},idempotency_key='replay')
        assert 'data' in await rt.application.execute(hass,NS(user_id='agent'),a,'foods/ensure',**payload)
        await rt.worker(rt.db.revoke,grant)
        assert (await rt.application.execute(hass,NS(user_id='agent'),a,'foods/ensure',**payload))['error']['code']=='forbidden'
        other=await rt.worker(rt.db.create_subject)
        await rt.worker(rt.db.configure_identity,'other-human','human',other,{'foods:read','foods:write'})
        hidden,_=await rt.worker(lambda:rt.db.catalog_create(other,'Hidden private',{}))
        visible=await call('foods/ensure',name='Hidden private',nutrients={},idempotency_key='private')
        assert visible['data']['status']=='created' and visible['data']['food']['food_id']!=hidden
    asyncio.run(fixture(modules,tmp_path,check))

def test_ensure_all_pages_and_two_connections(modules,tmp_path):
    from types import SimpleNamespace as NS
    from unittest.mock import AsyncMock
    async def check(rt,a,call,p):
        def seed():
            for i in range(205):rt.db.catalog_create(a,f'Page {i:03d}',{})
        await rt.worker(seed)
        last=await call('foods/ensure',name='Page 204',nutrients={},idempotency_key='last')
        assert last['data']['status']=='reused'
        second=modules.runtime.Runtime(str(tmp_path/'review.db'),str(tmp_path));await second.open()
        hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))),config=NS(time_zone='Europe/Berlin'))
        try:
            args=dict(name='Parallel unique',nutrients={})
            results=await asyncio.gather(call('foods/ensure',**args,idempotency_key='connection1'),second.application.execute(hass,NS(user_id='alice'),a,'foods/ensure',**args,idempotency_key='connection2'))
            assert all('data' in x for x in results),results
            assert len({x['data']['food']['food_id'] for x in results})==1
        finally:await second.close()
    asyncio.run(fixture(modules,tmp_path,check))

def test_ensure_reviewed_nonmatch_is_revision_bound(modules,tmp_path):
    async def check(rt,a,call,p):
        data=dict(name='Review other size',nutrients={})
        blocked=(await call('foods/ensure',**data,idempotency_key='variants'))['data']
        assert blocked['status']=='needs_selection'
        rejected={x['food_id']:x['revision_id'] for x in blocked['candidates']}
        await rt.worker(lambda:rt.db.catalog_update(a,p['food_id'],1,name='Review changed'))
        stale=(await call('foods/ensure',**data,rejected_candidates=rejected,idempotency_key='stale-review'))['data']
        assert stale['status']=='needs_selection'
        current={x['food_id']:x['revision_id'] for x in stale['candidates']}
        created=(await call('foods/ensure',**data,rejected_candidates=current,idempotency_key='reviewed'))['data']
        assert created['status']=='created'
    asyncio.run(fixture(modules,tmp_path,check))

def test_ensure_receipt_rechecks_food_visibility(modules,tmp_path):
    async def check(rt,a,call,p):
        b=await rt.worker(rt.db.create_subject)
        await rt.worker(rt.db.configure_identity,'owner-b','human',b,{'foods:read','foods:write','grants:manage'})
        food,_=await rt.worker(lambda:rt.db.catalog_create(b,'Previously shared',{}))
        await rt.worker(lambda:rt.db.catalog_share(b,food,1,a))
        payload=dict(name='Previously shared',nutrients={},idempotency_key='shared')
        assert (await call('foods/ensure',**payload))['data']['status']=='reused'
        await rt.worker(lambda:rt.db.catalog_share(b,food,2,a,revoke=True))
        assert 'error' in await call('foods/ensure',**payload)
    asyncio.run(fixture(modules,tmp_path,check))
