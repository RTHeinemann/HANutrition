"""Official MCP protocol, standalone adapter and isolated synthetic HA only."""
import asyncio,json,os,sys
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from websockets.asyncio.client import connect

async def main():
    root=Path(__file__).resolve().parents[1];fixture=root/'.ha-p15-test'
    auth=json.loads((fixture/'test-auth.json').read_text());base=os.environ['HN_TEST_URL']
    # Synthetic admin grants only; adapter itself has no grant tool.
    async with connect(base.replace('http','ws',1)+'/api/websocket') as ws:
        await ws.recv();await ws.send(json.dumps(dict(type='auth',access_token=auth['bob']['access_token'])));assert json.loads(await ws.recv())['type']=='auth_ok'
        for i,op in enumerate(() if os.environ.get('HN_EXPECT_RESTART')=='true' else ('grant_read','grant_write','grant_foodread','grant_foodwrite'),1):
            await ws.send(json.dumps(dict(id=i,type='hn_test/control',operation=op)));assert json.loads(await ws.recv())['success']
    env={**os.environ,'HN_HA_URL':base,'HN_HA_TOKEN':auth['agent']['access_token'],'HN_SUBJECTS':auth['alice']['subject'],'HN_FOOD_WRITES':'true','HN_DIARY_WRITES':'true'}
    params=StdioServerParameters(command=sys.executable,args=['-m','hanutrition_agent.server'],env=env)
    async with stdio_client(params) as streams:
        async with ClientSession(*streams) as session:
            await session.initialize();assert len((await session.list_tools()).tools)==13
            async def tool(name,**args):
                result=await session.call_tool(name,{'subject':auth['alice']['subject'],**args});assert not result.isError,result
                return result.structuredContent or json.loads(result.content[0].text)
            method='Synthetische Beispielschätzung aus Menü-Zutaten; angenommene Masse400g, nicht gewogen, breite Unsicherheit; keine Herstelleranalyse'
            spec=dict(name='Pizza Peragia 24 cm',metadata={'brand':'Synthetische Pizzeria'},nutrients={code:dict(value=value,status='estimated',unit='kcal' if code=='energy_kcal' else 'g',definition=code,method=method) for code,value in [('energy_kcal',250),('protein',10),('fat',12),('carbohydrate_available',25)]},portions=[dict(label='Ganze Pizza 24 cm',quantity=400,unit='g',conversion_source='Explizit geschätzte Masse400g; Durchmesser24cm ist kein Gewicht')])
            evidence=dict(kind='estimate',source='Synthetisches Menübild: Peragia Schinken Brokkoli Hollandaise 24cm',captured_at='2026-12-22')
            meal=dict(portion_label='Ganze Pizza 24 cm',multiplier=1,meal_type='lunch',local_date='2026-12-22')
            whole=await tool('nutrition_capture_meal',spec=spec,evidence=evidence,meal=meal,command_id='p151-whole')
            assert whole['status']=='booked',whole
            half=await tool('nutrition_capture_meal',spec=spec,evidence=evidence,meal={**meal,'multiplier':.5},command_id='p151-half')
            assert half['status']=='booked' and half['food']['food_id']==whole['food']['food_id'],half
            entry=await tool('nutrition_get_entry',entry_id=half['entry']['entry_id']);assert entry['data']['quantity']==200 and entry['data']['nutrients']['energy_kcal']['value']==500
            search=await tool('nutrition_search_foods',queries=['PERAGIA','Pizza Peragia 24 cm']);assert search['data']['complete'] and len(search['data']['candidates'])==1
            if os.environ.get('HN_EXPECT_RESTART')!='true':
                (fixture/'p151-responses.json').write_text(json.dumps(dict(capture_whole=whole,capture_half=half,get_half_entry=entry,search=search),ensure_ascii=False,indent=2))
            refs=dict(food_id=whole['food']['food_id'],whole=whole['entry'],half=half['entry'],half_kcal=500)
            proof=fixture/'p151-proof.json'
            if os.environ.get('HN_EXPECT_RESTART')=='true':assert json.loads(proof.read_text())==refs;print('REAL_MCP_P151_RESTART_PERSISTENCE_PASS')
            else:proof.write_text(json.dumps(refs))
            print('REAL_MCP_P151_CREATE_SEARCH_REUSE_HALF_BOOK_SUMMARY_PASS',json.dumps(refs))

asyncio.run(main())
