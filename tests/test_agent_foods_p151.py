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
