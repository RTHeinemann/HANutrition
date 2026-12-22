"""Independent F27-F31 RED regressions."""
import asyncio,json,sys
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import pytest
from test_diary_p15f import fixture
from test_catalog import n,portion
sys.path.insert(0,str(Path(__file__).parents[1]/'agent_adapter'))
from hanutrition_agent.workflow import Workflow

def run_case(modules,tmp_path,check):
    async def wrapped(rt,a,call,p):
        hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))),config=NS(time_zone='Europe/Berlin'))
        class Transport:
            async def request(self,s,op,payload):return await rt.application.execute(hass,NS(user_id='alice'),s,op,**payload)
        await check(rt,a,call,p,Workflow(Transport()))
    asyncio.run(fixture(modules,tmp_path,wrapped))

@pytest.mark.parametrize('workflow',[False,True])
def test_f27_conflicting_barcode(modules,tmp_path,workflow):
    async def check(rt,a,call,p,w):
        await call('foods/ensure',name='Proteinriegel',metadata={'brand':'Sample','barcode':'11111111'},nutrients={'energy_kcal':n(200,'energy_kcal')},portions=[portion('Stück',50)],idempotency_key='A')
        spec=dict(name='Proteinriegel',metadata={'brand':'Sample','barcode':'22222222'},nutrients={'energy_kcal':n(350,'energy_kcal')},portions=[portion('Stück',100)])
        if workflow:
            result=await w.capture(a,spec,dict(kind='label',source='Synthetic label',captured_at='2026-12-22'),dict(portion_label='Stück',meal_type='lunch',local_date='2026-12-22'),'B')
            assert result['status']=='needs_selection' or result['food']['barcode']=='22222222',result
        else:
            result=(await call('foods/ensure',**spec,idempotency_key='B'))['data']
            assert result['status']=='needs_selection' or result['food']['barcode']=='22222222',result
    run_case(modules,tmp_path,check)

def test_f28_portion_conflict(modules,tmp_path):
    async def check(rt,a,call,p,w):
        spec=dict(name='Peragia',metadata={'brand':'LaVita'},nutrients={},portions=[portion('GanzePizza',400)])
        await call('foods/ensure',**spec,idempotency_key='small')
        result=(await call('foods/ensure',**{**spec,'portions':[portion('GanzePizza',650)]},idempotency_key='large'))['data']
        assert result['status']=='needs_selection',result
    run_case(modules,tmp_path,check)

def test_f29_whole_command_rename_and_changed_payload(modules,tmp_path):
    async def check(rt,a,call,p,w):
        spec=dict(name='Review',nutrients={});e=dict(kind='label',source='Label',captured_at='2026-12-22');meal=dict(quantity=100,unit='g',meal_type='lunch',local_date='2026-12-22')
        first=await w.capture(a,spec,e,meal,'whole')
        assert first['status']=='booked',first
        await rt.worker(lambda:rt.db.catalog_update(a,p['food_id'],1,name='Renamed'))
        before=await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
        def no_search(*args,**kwargs):raise AssertionError('resume must not search')
        rt.db.catalog_search=no_search
        retry=await w.capture(a,spec,e,meal,'whole')
        assert retry.get('entry')==first['entry'],retry
        assert before==await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
        bad=await w.capture(a,{**spec,'name':'Other'},e,meal,'whole')
        assert bad.get('error',{}).get('code')=='conflict',bad
        assert before==await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
    run_case(modules,tmp_path,check)

def test_f29_empty_key_no_operations():
    class Transport:
        async def request(self,*args):raise AssertionError('no operation with empty key')
    async def check():
        result=await Workflow(Transport()).capture('s',{'name':'Review'},{},{},'  ')
        assert result['error']['code']=='validation_error'
    asyncio.run(check())

@pytest.mark.parametrize('brand',[None,'Unknown maker'])
def test_f30_alternative_candidate_not_ignored(modules,tmp_path,brand):
    async def check(rt,a,call,p,w):
        await call('foods/ensure',name='Kichererbsenmus',nutrients={},idempotency_key='existing')
        result=await w.capture(a,dict(name='Hummus',nutrients={},metadata={'brand':brand}),dict(kind='label',source='Label',captured_at='2026-12-22'),dict(quantity=100,unit='g',meal_type='lunch',local_date='2026-12-22'),'hummus',['','Kichererbsenmus'])
        assert result['status']=='needs_selection',result
    run_case(modules,tmp_path,check)

@pytest.mark.parametrize('evidence',[{'kind':'label','source':'Label','captured_at':'2026-12-22','image_base64':'ZGF0YQ=='},{'kind':'label','source':'Label','captured_at':'yesterday'}])
def test_f31_server_evidence_reject(modules,tmp_path,evidence):
    async def check(rt,a,call,p,w):
        before=await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
        result=await call('foods/ensure',name='Evidence',nutrients={},provenance=json.dumps(evidence),idempotency_key='bad')
        assert 'error' in result,result
        assert before==await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
    run_case(modules,tmp_path,check)

def test_f28_structured_size_and_f30_alias(modules,tmp_path):
    async def check(rt,a,call,p,w):
        small=dict(name='Pizza',metadata={'brand':'LaVita'},variant={'diameter_cm':24},nutrients={},portions=[portion('GanzePizza',400)])
        first=(await call('foods/ensure',**small,idempotency_key='24'))['data'];assert first['status']=='created'
        large={**small,'variant':{'diameter_cm':32},'portions':[portion('GanzePizza',650)]}
        conflict=(await call('foods/ensure',**large,idempotency_key='32'))['data']
        assert conflict['status']=='needs_selection' and 'variant_conflict_or_unknown' in conflict['candidates'][0]['differences']
        assert (await call('foods/ensure',**small,idempotency_key='same24'))['data']['status']=='reused'
        food,_=await rt.worker(lambda:rt.db.catalog_create(a,'Kichererbsenmus',{}))
        await rt.worker(lambda:rt.db.catalog_preferences(a,food,aliases=['Hummus']))
        alias=(await call('foods/ensure',name='Hummus',nutrients={},idempotency_key='alias'))['data']
        assert alias['status']=='reused' and alias['food']['food_id']==food
    run_case(modules,tmp_path,check)

@pytest.mark.parametrize('bad',[{'image_base64':'AAAA'},{'source':'x'*501},{'captured_at':'2026-02-30'},{'captured_at':'2026-12-22T12:00:00'}])
def test_f31_adapter_rejects_before_transport(bad):
    class Transport:
        async def request(self,*args):raise AssertionError('must not send unsafe evidence')
    async def check():
        evidence={'kind':'label','source':'Label','captured_at':'2026-12-22',**bad}
        assert (await Workflow(Transport()).capture('s',{'name':'X'},evidence,{},'key'))['error']['code']=='validation_error'
    asyncio.run(check())

def test_f29_partial_plan_restart_and_visibility(modules,tmp_path):
    async def check(rt,a,call,p,w):
        spec=dict(name='Review',nutrients={});e=dict(kind='label',source='Label',captured_at='2026-12-22');meal=dict(quantity=100,unit='g',meal_type='lunch',local_date='2026-12-22')
        first=await w.capture(a,spec,e,meal,'restart')
        await rt.worker(lambda:rt.db.catalog_update(a,p['food_id'],1,name='New revision'))
        await rt.worker(rt.db.close);await rt.worker(rt.db.initialize)
        retry=await w.capture(a,spec,e,meal,'restart')
        assert retry['entry']==first['entry'] and retry['food']['revision_id']==first['food']['revision_id']
        await rt.worker(rt.db.configure_identity,'alice','human',a,{'diary:read','diary:write'})
        before=await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
        assert (await w.capture(a,spec,e,meal,'restart'))['error']['code']=='forbidden'
        assert before==await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
    run_case(modules,tmp_path,check)

def test_f27_unique_and_duplicate_leading_zero_barcode(modules,tmp_path):
    async def check(rt,a,call,p,w):
        first,_=await rt.worker(lambda:rt.db.catalog_create(a,'Original',{},metadata={'barcode':'00111111'}))
        exact=(await call('foods/ensure',name='Different name',nutrients={},metadata={'barcode':'00111111'},idempotency_key='unique'))['data']
        assert exact['status']=='reused' and exact['food']['barcode']=='00111111'
        await rt.worker(lambda:rt.db.catalog_create(a,'Other',{},metadata={'barcode':'00111111'}))
        ambiguous=(await call('foods/ensure',name='Different name',nutrients={},metadata={'barcode':'00111111'},idempotency_key='duplicate'))['data']
        assert ambiguous['status']=='needs_selection' and len(ambiguous['candidates'])==2
    run_case(modules,tmp_path,check)
