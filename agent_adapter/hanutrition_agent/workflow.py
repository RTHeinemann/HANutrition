"""Deterministic workflow only. Interpretation and estimates come from the caller."""
import hashlib
import json
import re
import unicodedata

def key(value):
    value=unicodedata.normalize('NFKC',value or '').casefold().replace('ä','ae').replace('ö','oe').replace('ü','ue')
    return re.sub('[^a-z0-9]+',' ',value).strip()

def step(command,name):return hashlib.sha256((command+':'+name).encode()).hexdigest()

def valid_evidence(value):
    from datetime import datetime
    if not isinstance(value,dict) or not {'kind','source','captured_at'}<=set(value) or not set(value)<={'kind','source','captured_at','method','uncertainty'} or not isinstance(value['kind'],str) or value['kind'] not in {'label','estimate'}:return False
    for field,item in value.items():
        if not isinstance(item,str) or not item.strip() or len(item) > (500 if field=='source' else 40 if field=='captured_at' else 1000):return False
        if any(s in item.lower() for s in ('base64','data:image','data:application','-----begin')) or re.search(r'[A-Za-z0-9+/]{160,}={0,2}',item):return False
    try:
        instant=datetime.fromisoformat(value['captured_at'].replace('Z','+00:00'))
        return instant.date().isoformat()==value['captured_at'] if len(value['captured_at'])==10 else instant.tzinfo is not None
    except ValueError:return False

class Workflow:
    def __init__(self,client):self.client=client
    async def search(self,subject,queries):
        found={}
        if not isinstance(queries,list) or not queries or not all(isinstance(q,str) for q in queries):return {'error':{'code':'validation_error'}}
        for query in queries:
            cursor=None
            while True:
                payload=dict(query=query,limit=200)
                if cursor:payload['cursor']=cursor
                result=await self.client.request(subject,'foods/search',payload)
                if 'error' in result:return result
                for item in result['data']['candidates']:
                    prior=found.get(item['food_id'],{})
                    found[item['food_id']]={**item,'matched_queries':sorted(set(prior.get('matched_queries',[]))|({query} if query else set()))}
                cursor=result.get('next_cursor') or result['data'].get('next_cursor')
                if not cursor:break
        return {'data':{'candidates':list(found.values()),'complete':True}}

    async def create(self,subject,spec,evidence,command_id):
        if not isinstance(command_id,str) or not command_id.strip():return {'error':{'code':'validation_error'}}
        if not valid_evidence(evidence):return {'error':{'code':'validation_error'}}
        if evidence['kind']=='estimate':
            for nutrient in spec.get('nutrients',{}).values():
                if nutrient.get('status')!='missing' and (nutrient.get('status')!='estimated' or not nutrient.get('method')):return {'error':{'code':'estimate_requires_method'}}
        # Never persist an image. Evidence is descriptive text, not executable input.
        spec={**spec,'provenance':json.dumps(evidence,sort_keys=True,ensure_ascii=False)}
        return await self.client.request(subject,'foods/ensure',{**spec,'idempotency_key':step(command_id,'food')})

    async def capture(self,subject,spec,evidence,meal,command_id,queries=None):
        if not isinstance(command_id,str) or not command_id.strip():return {'error':{'code':'validation_error'}}
        if evidence and not valid_evidence(evidence):return {'error':{'code':'validation_error'}}
        request=dict(spec=spec,evidence=evidence,meal=meal,queries=queries or [],allow_create=getattr(self.client,'food_writes',True),booking_key=step(command_id,'diary'),idempotency_key=step(command_id,'capture'))
        lookup=await self.client.request(subject,'foods/search',{'capture_lookup':request})
        if 'error' in lookup:return {'status':'search_failed','error':lookup['error']}
        plan=lookup['data']['plan']
        if plan is None:
            result=await self.client.request(subject,'foods/capture_plan',request)
            if 'error' in result:return {'status':'food_failed','error':result['error']}
            plan=result['data']
        if plan['status']!='planned':return plan
        food=plan['food'];food_status=plan['food_status'];payload=plan['payload']
        booking=await self.client.request(subject,'diary/create_entry',payload)
        if 'error' in booking:return {'status':'food_ready_diary_failed','food':food,'food_status':food_status,'error':booking['error'],'resume':{'operation':'diary/create_entry','payload':payload}}
        summary=await self.client.request(subject,'diary/day_summary',{'local_date':payload['local_date']})
        return {'status':'booked' if 'data' in summary else 'booked_summary_unavailable','food_status':food_status,'food':food,'entry':booking['data'],'summary':summary}
