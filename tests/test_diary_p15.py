"""Application boundary diary acceptance and transport-independent security."""
import asyncio
from datetime import datetime,timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from test_catalog import n,portion


def test_diary_acceptance_and_persistence(modules,tmp_path):
    async def run():
        path=str(tmp_path/'diary.db');rt=modules.runtime.Runtime(path,str(tmp_path));await rt.open()
        hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))),config=NS(time_zone='Europe/Berlin'))
        a=await rt.worker(rt.db.create_subject);b=await rt.worker(rt.db.create_subject)
        scopes={'foods:read','foods:write','diary:read','diary:write','diary:delete'}
        await rt.worker(rt.db.configure_identity,'alice','human',a,scopes)
        await rt.worker(rt.db.configure_identity,'bob','human',b,scopes)
        await rt.worker(rt.db.configure_identity,'agent','technical',None,{'diary:read','diary:write','diary:delete'})
        async def call(op,actor='alice',**p):return await rt.application.execute(hass,NS(user_id=actor),a,op,**p)
        async def ok(op,**p):
            result=await call(op,**p);assert 'data' in result,result;return result['data']
        try:
            f,r=await rt.worker(lambda:rt.db.catalog_create(a,'Mein Proteinquark',{k:n(v,k) for k,v in [('energy_kcal',112),('protein',16),('fat',2),('carbohydrate_available',7.5)]},portions=[portion('Becher',250)]))
            p=dict(food_id=f,food_revision=r,quantity=250,unit='g',local_date='2026-12-22',meal_type='breakfast',idempotency_key='A')
            created=await ok('diary/create_entry',**p);entry=created['entry_id']
            original=await ok('diary/get_entry',entry_id=entry)
            assert original['nutrients']['energy_kcal']['value']==280
            assert {k:original['nutrients'][k]['value'] for k in ('energy_kcal','protein','carbohydrate_available','fat')}=={'energy_kcal':280,'protein':40,'carbohydrate_available':18.75,'fat':5}
            assert original['occurred_at'] is None and original['time_precision']=='date_only'
            assert await ok('diary/create_entry',**p)==created
            assert (await call('diary/create_entry',**{**p,'quantity':125}))['error']['code']=='conflict'
            await ok('diary/update_entry',entry_id=entry,expected_version=1,changes={'quantity':125,'meal_type':'lunch','note':'Synthetisch'},idempotency_key='B')
            updated=await ok('diary/get_entry',entry_id=entry)
            assert {k:updated['nutrients'][k]['value'] for k in ('energy_kcal','protein','carbohydrate_available','fat')}=={'energy_kcal':140,'protein':20,'carbohydrate_available':9.375,'fat':2.5}
            assert updated['nutrients']['carbohydrate_available']['value']==9.375
            assert updated['meal_type']=='lunch'
            assert (await call('diary/update_entry',entry_id=entry,expected_version=1,changes={'quantity':100},idempotency_key='stale-update'))['error']['code']=='conflict'
            assert (await ok('diary/get_entry',entry_id=entry,revision=1))['nutrients']['protein']['value']==40
            await rt.worker(lambda:rt.db.catalog_update(a,f,1,nutrients={'protein':n(99)}))
            assert (await ok('diary/get_entry',entry_id=entry))['nutrients']['protein']['value']==20
            assert (await call('diary/list',actor='bob',start_date='2026-12-22',end_date_exclusive='2026-12-23'))['error']['code']=='forbidden'
            grant=await rt.worker(rt.db.grant,'agent',a,'diary:read',datetime(2999,1,1,tzinfo=timezone.utc))
            assert (await call('diary/day_summary',actor='agent',local_date='2026-12-22'))['data']['metrics']['protein']['known_sum']==20
            assert (await call('diary/create_entry',actor='agent',**p))['error']['code']=='forbidden'
            write=await rt.worker(rt.db.grant,'agent',a,'diary:write',datetime(2999,1,1,tzinfo=timezone.utc))
            results=await asyncio.gather(*[call('diary/create_entry',actor='agent',**p) for _ in range(3)])
            assert len({x['data']['entry_id'] for x in results})==1
            await rt.close();rt=modules.runtime.Runtime(path,str(tmp_path));await rt.open()
            assert (await call('diary/create_entry',actor='agent',**p))['data']==results[0]['data']
            await rt.worker(rt.db.grant,'agent',a,'diary:delete',datetime(2999,1,1,tzinfo=timezone.utc))
            proposal=await ok('diary/delete_proposal',actor='agent',entry_id=entry,expected_version=2,idempotency_key='proposal')
            assert (await call('diary/confirm_delete',actor='agent',proposal_id=proposal['proposal_id'],idempotency_key='delete'))['error']['code']=='forbidden'
            assert not (await ok('diary/get_entry',entry_id=entry))['deleted']
            assert (await ok('diary/confirm_delete',proposal_id=proposal['proposal_id'],idempotency_key='confirm'))['deleted']
            assert (await ok('diary/get_entry',entry_id=entry,revision=1))['quantity']==250
            await rt.worker(rt.db.revoke,write);await rt.worker(rt.db.revoke,grant)
            assert (await call('diary/create_entry',actor='agent',**p))['error']['code']=='forbidden'
            assert (await call('diary/day_summary',actor='agent',local_date='2026-12-22'))['error']['code']=='forbidden'
            assert (await ok('diary/day_summary',local_date='2026-12-21'))['metrics']['protein']['known_sum'] is None
        finally:await rt.close()
    asyncio.run(run())


def test_diary_time_missing_portion_and_atomicity(modules,tmp_path):
    async def run():
        rt=modules.runtime.Runtime(':memory:',str(tmp_path));await rt.open()
        hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))),config=NS(time_zone='Europe/Berlin'))
        try:
            a=await rt.worker(rt.db.create_subject);await rt.worker(rt.db.configure_identity,'alice','human',a,{'foods:write','foods:read','diary:read','diary:write','diary:delete'})
            f,r=await rt.worker(lambda:rt.db.catalog_create(a,'Partial',{'protein':n(0)},portions=[portion('Becher',250)]))
            pid=await rt.worker(lambda:rt.db.catalog_get(a,f)['portions'][0]['id'])
            async def call(op,**p):return await rt.application.execute(hass,NS(user_id='alice'),a,op,**p)
            p=dict(food_id=f,food_revision=r,quantity=100,unit='g',meal_type='snack',local_date='2026-03-29',occurred_at='2026-03-28T23:30:00+00:00',portion_id=pid,multiplier=.5,idempotency_key='dst')
            result=await call('diary/create_entry',**p);assert 'data' in result,result
            entry=(await call('diary/get_entry',entry_id=result['data']['entry_id']))['data'];assert entry['quantity']==125 and entry['nutrients']['protein']['value']==0
            summary=(await call('diary/day_summary',local_date=p['local_date']))['data'];assert summary['metrics']['protein']['known_sum']==0 and summary['metrics']['energy_kcal']['known_sum'] is None
            for day,instant in [('2026-10-25','2026-10-25T02:30:00+02:00'),('2026-10-25','2026-10-25T02:30:00+01:00')]:
                assert 'data' in await call('diary/create_entry',**{**p,'local_date':day,'occurred_at':instant,'idempotency_key':instant})
            for change in [{'occurred_at':'2026-03-29T23:30:00+00:00'},{'occurred_at':'2026-03-29T12:00:00'},{'quantity':float('inf')},{'unit':'ml'},{'local_date':'20260329'}]:
                before=await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
                assert 'error' in await call('diary/create_entry',**{**p,**change,'idempotency_key':'bad'})
                assert before==await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
            proposal=(await call('diary/delete_proposal',entry_id=entry['entry_id'],expected_version=1,idempotency_key='proposal'))['data']
            await rt.worker(lambda:rt.db.get_connection().execute("UPDATE confirmation_proposals SET immutable_payload='{}' WHERE id=?",(proposal['proposal_id'],)))
            await rt.worker(lambda:rt.db.get_connection().commit())
            assert (await call('diary/confirm_delete',proposal_id=proposal['proposal_id'],idempotency_key='confirm'))['error']['code']=='conflict'
        finally:await rt.close()
    asyncio.run(run())


def test_cursor_binding_and_staleness(modules,tmp_path):
    async def run():
        rt=modules.runtime.Runtime(':memory:',str(tmp_path));await rt.open()
        hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))),config=NS(time_zone='UTC'))
        try:
            a=await rt.worker(rt.db.create_subject);await rt.worker(rt.db.configure_identity,'alice','human',a,{'foods:read','foods:write','diary:read'})
            for i in range(3):await rt.worker(lambda:rt.db.catalog_create(a,'Cursor '+str(i),{}))
            async def call(**p):return await rt.application.execute(hass,NS(user_id='alice'),a,'foods/search',**p)
            first=(await call(query='Cursor',limit=1))['data'];cursor=first['next_cursor']
            second=(await call(query='Cursor',limit=1,cursor=cursor))['data']
            assert first['candidates'][0]['food_id']!=second['candidates'][0]['food_id']
            assert (await call(query='Other',limit=1,cursor=cursor))['error']['code']=='stale_cursor'
            await rt.worker(lambda:rt.db.catalog_create(a,'Cursor new',{}))
            assert (await call(query='Cursor',limit=1,cursor=cursor))['error']['code']=='stale_cursor'
        finally:await rt.close()
    asyncio.run(run())


def test_two_connections_normalized_receipt_and_expiry(modules,tmp_path,monkeypatch):
    import importlib
    from datetime import timedelta
    async def run():
        path=str(tmp_path/'parallel.db');first=modules.runtime.Runtime(path,str(tmp_path));await first.open()
        second=modules.runtime.Runtime(path,str(tmp_path));await second.open()
        hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))),config=NS(time_zone='UTC'))
        try:
            a=await first.worker(first.db.create_subject);await first.worker(first.db.configure_identity,'alice','human',a,{'foods:read','foods:write','diary:read','diary:write','diary:delete'})
            f,r=await first.worker(lambda:first.db.catalog_create(a,'Parallel',{'protein':n(16)}))
            p=dict(food_id=f,food_revision=r,quantity=250,unit='g',local_date='2026-12-22',meal_type='breakfast',idempotency_key='same')
            async def call(rt,op,**args):return await rt.application.execute(hass,NS(user_id='alice'),a,op,**args)
            results=await asyncio.gather(call(first,'diary/create_entry',**p),call(second,'diary/create_entry',**{**p,'quantity':'250.000'}))
            assert results[0]['data']==results[1]['data']
            assert await first.worker(lambda:first.db.get_connection().execute('SELECT count(*) FROM diary_entries WHERE subject_id=?',(a,)).fetchone()[0])==1
            proposal=(await call(first,'diary/delete_proposal',entry_id=results[0]['data']['entry_id'],expected_version=1,idempotency_key='proposal'))['data']
            module=importlib.import_module('hn_unit.diary');real=module.datetime
            class Future(real):
                @classmethod
                def now(cls,tz=None):return real.now(tz)+timedelta(minutes=11)
            monkeypatch.setattr(module,'datetime',Future)
            before=await first.worker(lambda:tuple(first.db.get_connection().iterdump()))
            assert (await call(first,'diary/confirm_delete',proposal_id=proposal['proposal_id'],idempotency_key='expired'))['error']['code']=='confirmation_expired'
            assert before==await first.worker(lambda:tuple(first.db.get_connection().iterdump()))
        finally:await first.close();await second.close()
    asyncio.run(run())


def test_api_query_budget_and_private_cursor_isolation(modules,tmp_path):
    async def run():
        rt=modules.runtime.Runtime(':memory:',str(tmp_path));await rt.open()
        hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))),config=NS(time_zone='UTC'))
        try:
            a=await rt.worker(rt.db.create_subject);b=await rt.worker(rt.db.create_subject)
            await rt.worker(rt.db.configure_identity,'alice','human',a,{'foods:read','foods:write'})
            await rt.worker(rt.db.configure_identity,'bob','human',b,{'foods:read','foods:write'})
            for i in range(3):await rt.worker(lambda:rt.db.catalog_create(a,'Visible '+str(i),{}))
            statements=[];await rt.worker(lambda:rt.db.get_connection().set_trace_callback(statements.append))
            first=await rt.application.execute(hass,NS(user_id='alice'),a,'foods/search',limit=1)
            await rt.worker(lambda:rt.db.get_connection().set_trace_callback(None))
            assert 'data' in first,first
            assert len(statements)<20
            await rt.worker(lambda:rt.db.catalog_create(b,'Unrelated private',{}))
            second=await rt.application.execute(hass,NS(user_id='alice'),a,'foods/search',limit=1,cursor=first['data']['next_cursor'])
            assert 'data' in second,second
            assert first['data_revision']==second['data_revision']
        finally:await rt.close()
    asyncio.run(run())


def test_timeout_during_write_retries_once(modules,tmp_path):
    import threading
    import time
    async def run():
        rt=modules.runtime.Runtime(':memory:',str(tmp_path));await rt.open()
        hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))),config=NS(time_zone='UTC'))
        try:
            a=await rt.worker(rt.db.create_subject);await rt.worker(rt.db.configure_identity,'alice','human',a,{'foods:write','foods:read','diary:read','diary:write'})
            f,r=await rt.worker(lambda:rt.db.catalog_create(a,'Timeout',{'protein':n(16)}))
            entered=threading.Event();original=rt.db.diary_write
            def delayed(*args,**kwargs):entered.set();time.sleep(.1);return original(*args,**kwargs)
            rt.db.diary_write=delayed
            p=dict(food_id=f,food_revision=r,quantity=250,unit='g',meal_type='breakfast',local_date='2026-12-22',idempotency_key='timeout')
            async def call():return await rt.application.execute(hass,NS(user_id='alice'),a,'diary/create_entry',**p)
            task=asyncio.create_task(call());assert await asyncio.to_thread(entered.wait,2)
            try:await asyncio.wait_for(task,.001)
            except asyncio.TimeoutError:pass
            else:raise AssertionError('Expected timeout')
            rt.db.diary_write=original
            result=await call();assert 'data' in result,result
            assert await rt.worker(lambda:rt.db.get_connection().execute('SELECT count(*) FROM diary_entries WHERE subject_id=?',(a,)).fetchone()[0])==1
        finally:await rt.close()
    asyncio.run(run())


def test_delegated_human_confirmation_requires_explicit_read_delete_grants(modules,tmp_path):
    async def run():
        rt=modules.runtime.Runtime(':memory:',str(tmp_path));await rt.open()
        hass=NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))),config=NS(time_zone='UTC'))
        try:
            a=await rt.worker(rt.db.create_subject);b=await rt.worker(rt.db.create_subject)
            for actor,subject in [('alice',a),('bob',b)]:await rt.worker(rt.db.configure_identity,actor,'human',subject,{'diary:read','diary:write','diary:delete','foods:read','foods:write'})
            f,r=await rt.worker(lambda:rt.db.catalog_create(a,'Confirmed',{}))
            async def call(op,actor='alice',**p):return await rt.application.execute(hass,NS(user_id=actor),a,op,**p)
            entry=(await call('diary/create_entry',food_id=f,food_revision=r,quantity=100,unit='g',local_date='2026-12-22',meal_type='snack',idempotency_key='create'))['data']['entry_id']
            proposal=(await call('diary/delete_proposal',entry_id=entry,expected_version=1,idempotency_key='proposal'))['data']['proposal_id']
            args=dict(actor='bob',proposal_id=proposal,idempotency_key='confirm')
            assert (await call('diary/confirm_delete',**args))['error']['code']=='forbidden'
            await rt.worker(rt.db.grant,'bob',a,'diary:delete',datetime(2999,1,1,tzinfo=timezone.utc))
            assert (await call('diary/confirm_delete',**args))['error']['code']=='forbidden'
            await rt.worker(rt.db.grant,'bob',a,'diary:read',datetime(2999,1,1,tzinfo=timezone.utc))
            assert (await call('diary/confirm_delete',**args))['data']['deleted']
            assert (await call('diary/get_entry',entry_id=entry,revision=1))['data']['quantity']==100
        finally:await rt.close()
    asyncio.run(run())
