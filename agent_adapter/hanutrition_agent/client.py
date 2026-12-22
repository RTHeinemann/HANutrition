"""Authenticated bounded WS transport. No credentials or payload logging."""
import asyncio
import json
from urllib.parse import urlparse

READS={'capabilities','foods/search','foods/get','foods/portion_quantity','diary/list','diary/get_entry','diary/day_summary'}
FOOD_WRITES={'foods/ensure','foods/add_portion','foods/preferences'}
DIARY_WRITES={'diary/create_entry','diary/update_entry'}

class Client:
    def __init__(self,url,token,subjects,food_writes=False,diary_writes=False):
        parsed=urlparse(url)
        if parsed.scheme not in {'http','https'} or parsed.username or parsed.password or parsed.query or parsed.fragment:raise ValueError('Invalid HA URL')
        self.url=url.rstrip('/').replace('https:','wss:',1).replace('http:','ws:',1)+'/api/websocket'
        self.token=token;self.subjects=frozenset(subjects);self.food_writes=food_writes;self.diary_writes=diary_writes

    async def request(self,subject,operation,payload):
        if subject not in self.subjects or not (operation in READS or operation=='foods/capture_plan' and (self.food_writes or self.diary_writes) or self.food_writes and operation in FOOD_WRITES or self.diary_writes and operation in DIARY_WRITES):return {'error':{'code':'forbidden'}}
        from websockets.asyncio.client import connect
        from websockets.exceptions import WebSocketException
        try:
            async with asyncio.timeout(30):
                async with connect(self.url,max_size=8*1024*1024) as ws:
                    if json.loads(await ws.recv()).get('type')!='auth_required':return {'error':{'code':'transport_error'}}
                    await ws.send(json.dumps(dict(type='auth',access_token=self.token)))
                    if json.loads(await ws.recv()).get('type')!='auth_ok':return {'error':{'code':'unauthorized'}}
                    await ws.send(json.dumps(dict(id=1,type='hanutrition/v1/'+operation,subject=subject,payload=payload)))
                    while True:
                        result=json.loads(await ws.recv())
                        if result.get('id')==1:return result.get('result',{'error':{'code':'transport_error'}})
        except (TimeoutError,OSError,ValueError,WebSocketException):return {'error':{'code':'transport_unavailable','retry':'same_idempotency_key'}}
