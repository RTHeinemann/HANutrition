"""Run via docker exec in disposable serve_p15_test fixture, never existing HA."""
import asyncio
import json
from pathlib import Path
import aiohttp

async def main():
    auth=json.loads(Path('/config/test-auth.json').read_text());base='http://127.0.0.1:8123';s=auth['alice']['subject'];connections=[]
    async with aiohttp.ClientSession() as session:
        assert (await session.get(base+'/api/')).status==401
        assert (await session.get(base+'/api/',headers={'Authorization':'Bearer '+auth['alice']['access_token']})).status==200
        bad=await session.ws_connect(base+'/api/websocket');await bad.receive_json();await bad.send_json({'type':'auth','access_token':'synthetic-invalid'});assert (await bad.receive_json())['type']=='auth_invalid';await bad.close()
        async def connect(name):
            ws=await session.ws_connect(base+'/api/websocket');assert (await ws.receive_json())['type']=='auth_required';await ws.send_json({'type':'auth','access_token':auth[name]['access_token']});assert (await ws.receive_json())['type']=='auth_ok';connections.append(ws);return ws
        alice=await connect('alice');bob=await connect('bob');agent=await connect('agent');sequence=0
        async def call(ws,op,payload=None,subject=s):
            nonlocal sequence
            sequence+=1;message=dict(id=sequence,type='hanutrition/v1/'+op,payload=payload or {})
            if subject is not None:message['subject']=subject
            await ws.send_json(message);result=await ws.receive_json();assert result.get('success'),result;return result['result']
        async def control(op):
            nonlocal sequence
            sequence+=1;await bob.send_json(dict(id=sequence,type='hn_test/control',operation=op));result=await bob.receive_json();assert result.get('success'),result;return result['result']
        action=await session.post(base+'/api/services/hanutrition/capabilities_v1?return_response',headers={'Authorization':'Bearer '+auth['agent']['access_token']},json={})
        assert action.status==200,(action.status,await action.text())
        response=await action.json();assert response['service_response']['data']['transport']=='websocket',response
        listener=await connect('bob');sequence+=1
        await listener.send_json(dict(id=sequence,type='subscribe_events',event_type='call_service'))
        assert (await listener.receive_json())['success']
        human=await connect('newhuman');unknown=await connect('unknownagent')
        assert (await call(unknown,'onboarding',{},None)).get('error',{}).get('code')=='forbidden'
        assert (await call(agent,'onboarding',{},None)).get('error',{}).get('code')=='forbidden'
        onboarding=await call(human,'onboarding',{},None)
        assert isinstance(onboarding['data']['subject'],str),onboarding
        assert (await call(human,'onboarding',{},None))['data']==onboarding['data']
        assert (await call(human,'onboarding',{'actor':'alice'},None))['error']['code']=='forbidden'
        await control('revoke')
        assert (await call(agent,'capabilities'))['data']['identity_kind']=='technical'
        assert (await call(bob,'diary/day_summary',{'local_date':'2026-12-22'}))['error']['code']=='forbidden'
        assert (await call(agent,'diary/day_summary',{'local_date':'2026-12-22'}))['error']['code']=='forbidden'
        await control('grant_read')
        assert 'data' in await call(agent,'diary/day_summary',{'local_date':'2026-12-22'})
        values={k:dict(value=v,status='known',unit='kcal' if k=='energy_kcal' else 'g',definition=k) for k,v in [('energy_kcal',112),('protein',16),('fat',2),('carbohydrate_available',7.5)]}
        f,r=(await call(alice,'foods/create',dict(name='Transportquark',nutrients=values,idempotency_key='transport-food')))['data']
        payload=dict(food_id=f,food_revision=r,quantity=250,unit='g',meal_type='breakfast',local_date='2026-12-22',idempotency_key='transport-agent-entry')
        assert (await call(agent,'diary/create_entry',payload))['error']['code']=='forbidden'
        await control('grant_write');receipt=(await call(agent,'diary/create_entry',payload))['data']
        assert (await call(agent,'diary/create_entry',payload))['data']==receipt
        assert (await call(agent,'diary/create_entry',{**payload,'quantity':125}))['error']['code']=='conflict'
        row=(await call(alice,'diary/get_entry',{'entry_id':receipt['entry_id']}))['data'];assert row['nutrients']['energy_kcal']['value']==280
        assert (await control('inspect'))['receipt_actor']==auth['agent']['actor']
        await call(alice,'foods/update',dict(food_id=f,expected_version=1,nutrients={'protein':dict(value=99,status='known',unit='g',definition='protein')},idempotency_key='transport-catalog-change'))
        assert (await call(alice,'diary/get_entry',{'entry_id':receipt['entry_id']}))['data']['nutrients']['protein']['value']==40
        partial_f,partial_r=(await call(alice,'foods/create',dict(name='Partial transport food',nutrients={'protein':dict(value=0,status='known',unit='g',definition='protein')},idempotency_key='partial-food')))['data']
        partial=(await call(agent,'diary/create_entry',dict(food_id=partial_f,food_revision=partial_r,quantity=100,unit='g',local_date='2026-12-21',meal_type='snack',idempotency_key='partial-entry')))['data']
        for suffix in ['A','B']:
            await call(alice,'foods/create',dict(name='Mehrdeutiger Transportquark',metadata={'brand':'Synthetic '+suffix},nutrients={},idempotency_key='ambiguity-'+suffix))
        await control('grant_foodread')
        count=(await call(agent,'diary/day_summary',{'local_date':'2026-12-22'}))['data']['entry_count']
        candidates=(await call(agent,'foods/search',{'query':'Mehrdeutiger Transportquark'}))['data']
        assert candidates['count']==2 and len({c['food_id'] for c in candidates['candidates']})==2,candidates
        assert (await call(agent,'diary/day_summary',{'local_date':'2026-12-22'}))['data']['entry_count']==count
        await control('reload');assert (await call(agent,'diary/create_entry',payload))['data']==receipt
        await control('grant_delete');proposal=(await call(agent,'diary/delete_proposal',dict(entry_id=receipt['entry_id'],expected_version=1,idempotency_key='transport-delete-proposal')))['data']
        assert (await call(agent,'diary/confirm_delete',dict(proposal_id=proposal['proposal_id'],idempotency_key='transport-agent-confirm')))['error']['code']=='forbidden'
        await control('revoke');assert (await call(agent,'diary/create_entry',payload))['error']['code']=='forbidden'
        await control('grant_read');await control('grant_write');await control('grant_foodread')
        proof=dict(payload=payload,receipt=receipt,proposal=proposal['proposal_id'],partial_entry_id=partial['entry_id']);Path('/config/transport-proof.json').write_text(json.dumps(proof))
        try:
            event=await asyncio.wait_for(listener.receive_json(),.2)
            raise AssertionError('Private WS flow emitted call_service event: '+str(event))
        except asyncio.TimeoutError:pass
        print('REAL_HA_P15_PRIVATE_WS_NO_SERVICE_EVENTS_PASS',flush=True)
        print('REAL_HA_P15_HTTP_WS_PASS: HTTP401/200 WS-invalid/authenticated identity/grants/deny/replay/conflict/reload/revoke/proposal',flush=True)
        for ws in connections:await ws.close()

asyncio.run(main())
