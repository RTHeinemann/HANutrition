"""stdio MCP entry point. Install separately; never imported by HA."""
import os
from mcp.server.fastmcp import FastMCP
from .client import Client
from .workflow import Workflow

server=FastMCP('HANutrition agent')
client=Client(os.environ['HN_HA_URL'],os.environ['HN_HA_TOKEN'],os.environ.get('HN_SUBJECTS','').split(','),os.environ.get('HN_FOOD_WRITES')=='true',os.environ.get('HN_DIARY_WRITES')=='true')
workflow=Workflow(client)

@server.tool()
async def nutrition_capabilities(subject:str):return await client.request(subject,'capabilities',{})
@server.tool()
async def nutrition_search_foods(subject:str,queries:list[str]):return await workflow.search(subject,queries)
@server.tool()
async def nutrition_get_food(subject:str,food_id:str,revision:str):return await client.request(subject,'foods/get',dict(food_id=food_id,revision=revision))
@server.tool()
async def nutrition_create_food(subject:str,spec:dict,evidence:dict,command_id:str):return await workflow.create(subject,spec,evidence,command_id)
@server.tool()
async def nutrition_add_personal_portion(subject:str,food_id:str,portion:dict,idempotency_key:str):return await client.request(subject,'foods/add_portion',dict(food_id=food_id,portion=portion,idempotency_key=idempotency_key))
@server.tool()
async def nutrition_food_preferences(subject:str,payload:dict):return await client.request(subject,'foods/preferences',payload)
@server.tool()
async def nutrition_portion_quantity(subject:str,payload:dict):return await client.request(subject,'foods/portion_quantity',payload)
@server.tool()
async def nutrition_log_meal(subject:str,payload:dict):return await client.request(subject,'diary/create_entry',payload)
@server.tool()
async def nutrition_update_entry(subject:str,payload:dict):return await client.request(subject,'diary/update_entry',payload)
@server.tool()
async def nutrition_list_entries(subject:str,payload:dict):return await client.request(subject,'diary/list',payload)
@server.tool()
async def nutrition_get_entry(subject:str,entry_id:str):return await client.request(subject,'diary/get_entry',dict(entry_id=entry_id))
@server.tool()
async def nutrition_get_day_summary(subject:str,local_date:str):return await client.request(subject,'diary/day_summary',dict(local_date=local_date))
@server.tool()
async def nutrition_capture_meal(subject:str,spec:dict,evidence:dict,meal:dict,command_id:str,queries:list[str]|None=None):return await workflow.capture(subject,spec,evidence,meal,command_id,queries)

def main():server.run(transport='stdio')
if __name__=='__main__':main()
