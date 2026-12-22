"""Isolated transport prototype, not installed or configured in OpenClaw.

Uses the test image's vendored FastMCP. No arbitrary WS command, URL, actor,
grant manipulation or human confirmation. HA remains the authority.
"""
import json
import os
from ha_mcp._vendor.websockets.asyncio.client import connect
from ha_mcp._vendor.fastmcp import FastMCP

server=FastMCP('HANutrition isolated prototype')
READS={'capabilities','foods/search','foods/get','foods/portion_quantity','diary/list','diary/get_entry','diary/day_summary'}
WRITES={'diary/create_entry','diary/update_entry','diary/delete_proposal'}

@server.tool
async def nutrition_request(operation:str,subject:str,payload:dict):
    if operation not in READS and not (os.environ.get('HN_ALLOW_WRITES')=='true' and operation in WRITES):
        return {'error':{'code':'forbidden'}}
    async with connect(os.environ['HOMEASSISTANT_URL'].replace('http','ws',1)+'/api/websocket') as ws:
        assert json.loads(await ws.recv())['type']=='auth_required'
        await ws.send(json.dumps({'type':'auth','access_token':os.environ['HOMEASSISTANT_TOKEN']}))
        if json.loads(await ws.recv())['type']!='auth_ok':return {'error':{'code':'unauthorized'}}
        await ws.send(json.dumps({'id':1,'type':'hanutrition/v1/'+operation,'subject':subject,'payload':payload}))
        result=json.loads(await ws.recv())
        return result.get('result',{'error':{'code':'transport_error'}})

if __name__=='__main__':server.run(transport='stdio',show_banner=False)
