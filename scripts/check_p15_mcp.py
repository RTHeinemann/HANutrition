"""Actual MCP stdio protocol against isolated HA. Synthetic credentials only."""
import asyncio
import json
import os
from pathlib import Path
import sys
_auth=json.loads(Path('/fixture/test-auth.json').read_text())
os.environ['HOMEASSISTANT_URL']='http://hn-p15-ha:8123'
os.environ['HOMEASSISTANT_TOKEN']=_auth['agent']['access_token']
from ha_mcp._vendor.fastmcp import Client
from ha_mcp._vendor.fastmcp.client.transports import StdioTransport

async def main():
    auth=json.loads(Path('/fixture/test-auth.json').read_text());a=auth['agent'];subject=auth['alice']['subject']
    env={**os.environ,'HOMEASSISTANT_URL':'http://hn-p15-ha:8123','HOMEASSISTANT_TOKEN':a['access_token'],'READ_ONLY_MODE':'true','HA_MCP_DISABLE_SETTINGS_UI':'true'}
    def data(result):
        if result.structured_content:return result.structured_content
        return json.loads(result.content[0].text)
    transport=StdioTransport(command='/app/.venv/bin/ha-mcp',args=[],env=env)
    async with Client(transport) as client:
        tools=await client.list_tools();names=[t.name for t in tools]
        # Read-only intentionally hides/blocks generic WS, including read commands.
        try:
            result=await client.call_tool('ha_call_service',{'ws_command':'hanutrition/v1/diary/day_summary','data':{'subject':subject,'payload':{'local_date':'2026-12-22'}}},raise_on_error=False)
            result_text=json.dumps(data(result))
        except Exception as error:result_text=str(error)
        assert 'READ_ONLY' in result_text or 'not found' in result_text.lower() or 'unknown tool' in result_text.lower(),result_text
        print('NATIVE_HAMCP_READONLY_WS_BLOCKED',flush=True)
    native_env={**env,'READ_ONLY_MODE':'false'}
    async with Client(StdioTransport(command='/app/.venv/bin/ha-mcp',args=[],env=native_env)) as client:
        await client.call_tool('ha_get_skill_guide',{})
        response=await client.call_tool('ha_call_service',{'domain':'hanutrition','service':'capabilities_v1','return_response':True},raise_on_error=False)
        raw=data(response)
        assert 'service_response' in json.dumps(raw) and 'websocket' in json.dumps(raw),raw
        print('NATIVE_HAMCP_SUPPORTS_RESPONSE_PASS',flush=True)
    env['HN_ALLOW_WRITES']='false'
    async with Client(StdioTransport(command=sys.executable,args=['/checks/p15_mcp_adapter.py'],env=env)) as client:
        caps=data(await client.call_tool('nutrition_request',{'operation':'capabilities','subject':subject,'payload':{}}))
        assert caps['data']['identity_kind']=='technical',caps
        denied=data(await client.call_tool('nutrition_request',{'operation':'diary/create_entry','subject':subject,'payload':{}}))
        assert denied['error']['code']=='forbidden',denied
        result=data(await client.call_tool('nutrition_request',{'operation':'diary/day_summary','subject':subject,'payload':{'local_date':'2026-12-22'}}))
        assert 'data' in result,result
        assert 'known_sum' in result['data']['metrics']['protein'],result
        print('REAL_MCP_ADAPTER_AUTH_AND_READONLY_PASS',flush=True)
    proof=json.loads(Path('/fixture/transport-proof.json').read_text())
    env['HN_ALLOW_WRITES']='true'
    async with Client(StdioTransport(command=sys.executable,args=['/checks/p15_mcp_adapter.py'],env=env)) as client:
        async def request(op,payload):return data(await client.call_tool('nutrition_request',{'operation':op,'subject':subject,'payload':payload}))
        mcp_payload={**proof['payload'],'idempotency_key':'mcp-own-entry'}
        result=await request('diary/create_entry',mcp_payload)
        receipt=result['data']
        assert (await request('diary/create_entry',mcp_payload))['data']==receipt
        path=Path('/fixture/mcp-proof.json')
        if os.environ.get('HN_EXPECT_RESTART')=='true':
            assert json.loads(path.read_text())==receipt
            proposals=json.loads(Path('/fixture/p15f-proposals.json').read_text())
            for choice,deleted in [('confirm',True),('reject',False)]:
                saved=await request('diary/get_entry',{'entry_id':proposals[choice]['entry']['entry_id']})
                assert saved['data']['deleted'] is deleted,saved
            print('REAL_MCP_RESTART_PROPOSAL_OUTCOMES_PERSIST_PASS',flush=True)
            print('REAL_MCP_RESTART_REPLAY_PASS',flush=True)
        else:path.write_text(json.dumps(receipt))
        if os.environ.get('HN_EXPECT_RESTART')!='true':
            from ha_mcp._vendor.websockets.asyncio.client import connect
            async with connect('ws://hn-p15-ha:8123/api/websocket') as ws:
                await ws.recv();await ws.send(json.dumps({'type':'auth','access_token':auth['bob']['access_token']}));assert json.loads(await ws.recv())['type']=='auth_ok'
                await ws.send(json.dumps({'id':1,'type':'hn_test/control','operation':'grant_delete'}));assert json.loads(await ws.recv())['success']
            proposals={}
            for choice in ('confirm','reject','expire'):
                created=await request('diary/create_entry',{**mcp_payload,'idempotency_key':'p15f-'+choice})
                proposed=await request('diary/delete_proposal',{'entry_id':created['data']['entry_id'],'expected_version':1,'idempotency_key':'p15f-'+choice})
                assert 'data' in proposed,proposed
                proposals[choice]=proposed['data']
            Path('/fixture/p15f-proposals.json').write_text(json.dumps(proposals))
            print('REAL_MCP_P15F_ORIGINAL_PROPOSALS_CREATED',flush=True)
        result=await request('diary/create_entry',{**mcp_payload,'quantity':125})
        assert result['error']['code']=='conflict',result
        denied=await request('diary/confirm_delete',{'proposal_id':proof['proposal'],'idempotency_key':'mcp-confirm'})
        assert denied['error']['code']=='forbidden',denied
        query={'query':'Mehrdeutiger Transportquark','limit':1}
        first=await request('foods/search',query)
        assert 'data' in first,first
        assert first['data']['count']==2 and first['next_cursor']
        second=await request('foods/search',{**query,'cursor':first['next_cursor']})
        assert first['data']['candidates'][0]['food_id']!=second['data']['candidates'][0]['food_id']
        assert first['data_revision']==second['data_revision']
        stale=await request('foods/search',{**query,'query':'different filter','cursor':first['next_cursor']})
        assert stale['error']['code']=='stale_cursor',stale
        missing=await request('diary/get_entry',{'entry_id':proof['partial_entry_id']})
        assert missing['data']['nutrients']['energy_kcal']['value'] is None
        assert missing['data']['nutrients']['energy_kcal']['status']=='missing'
        assert missing['data']['nutrients']['protein']['value']==0
        assert missing['data']['nutrients']['protein']['status']=='known'
        from ha_mcp._vendor.websockets.asyncio.client import connect
        async with connect('ws://hn-p15-ha:8123/api/websocket') as ws:
            await ws.recv();await ws.send(json.dumps({'type':'auth','access_token':auth['bob']['access_token']}))
            assert json.loads(await ws.recv())['type']=='auth_ok'
            await ws.send(json.dumps({'id':1,'type':'hn_test/control','operation':'inspect'}))
            audit=json.loads(await ws.recv())
            assert audit['result']['mcp_actor']==a['actor'],audit
        print('REAL_MCP_HA_ACTOR_AUDIT_MATCH_PASS',flush=True)
        print('REAL_MCP_PAGINATION_AMBIGUITY_MISSING_ZERO_PASS',flush=True)
        print('REAL_MCP_WRITE_RECEIPT_CONFLICT_HUMAN_ONLY_PASS',flush=True)

asyncio.run(main())
