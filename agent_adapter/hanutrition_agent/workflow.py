"""Deterministic workflow only. Interpretation and estimates come from the caller."""
import hashlib
import json
import re
import unicodedata

def key(value):
    value=unicodedata.normalize('NFKC',value or '').casefold().replace('ä','ae').replace('ö','oe').replace('ü','ue')
    return re.sub('[^a-z0-9]+',' ',value).strip()

def step(command,name):return hashlib.sha256((command+':'+name).encode()).hexdigest()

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
                for item in result['data']['candidates']:found[item['food_id']]=item
                cursor=result.get('next_cursor') or result['data'].get('next_cursor')
                if not cursor:break
        return {'data':{'candidates':list(found.values()),'complete':True}}

    async def create(self,subject,spec,evidence,command_id):
        if not isinstance(command_id,str) or not command_id.strip():return {'error':{'code':'validation_error'}}
        if not isinstance(evidence,dict) or evidence.get('kind') not in {'label','estimate'} or not all(isinstance(evidence.get(k),str) and evidence[k].strip() for k in ('source','captured_at')):return {'error':{'code':'validation_error'}}
        if evidence['kind']=='estimate':
            for nutrient in spec.get('nutrients',{}).values():
                if nutrient.get('status')!='missing' and (nutrient.get('status')!='estimated' or not nutrient.get('method')):return {'error':{'code':'estimate_requires_method'}}
        # Never persist an image. Evidence is descriptive text, not executable input.
        spec={**spec,'provenance':json.dumps(evidence,sort_keys=True,ensure_ascii=False)}
        return await self.client.request(subject,'foods/ensure',{**spec,'idempotency_key':step(command_id,'food')})

    async def capture(self,subject,spec,evidence,meal,command_id,queries=None):
        # Exhaustive personal/shared catalog plus caller-provided alternate searches.
        searched=await self.search(subject,['',*(queries or []),spec.get('name','')])
        if 'error' in searched:return {'status':'search_failed','error':searched['error']}
        candidates=searched['data']['candidates'];brand=(spec.get('metadata') or {}).get('brand')
        exact=[x for x in candidates if key(x['name'])==key(spec.get('name')) and (not brand or key(x.get('brand'))==key(brand))]
        if len(exact)>1:return {'status':'needs_selection','candidates':exact}
        if len(exact)==1:
            result=await self.client.request(subject,'foods/get',dict(food_id=exact[0]['food_id'],revision=exact[0]['revision_id']))
            if 'error' in result:return {'status':'food_failed','error':result['error']}
            food=result['data'];food_status='reused'
        else:
            result=await self.create(subject,spec,evidence,command_id)
            if 'error' in result:return {'status':'food_failed','error':result['error']}
            if result['data']['status']=='needs_selection':return result['data']
            food=result['data']['food'];food_status=result['data']['status']
        meal=dict(meal);label=meal.pop('portion_label',None)
        if label:
            portions=[p for p in [*food['portions'],*food['personal']['portions']] if key(p['label'])==key(label) and p.get('selectable',True)]
            if len(portions)!=1:return {'status':'food_ready_needs_portion','food':food}
            meal.update(portion_id=portions[0]['id'],quantity=portions[0]['quantity'],unit=portions[0]['unit'])
        payload={**meal,'food_id':food['food_id'],'food_revision':food['revision_id'],'idempotency_key':step(command_id,'diary')}
        booking=await self.client.request(subject,'diary/create_entry',payload)
        if 'error' in booking:return {'status':'food_ready_diary_failed','food':food,'food_status':food_status,'error':booking['error'],'resume':{'operation':'diary/create_entry','payload':payload}}
        summary=await self.client.request(subject,'diary/day_summary',{'local_date':meal['local_date']})
        return {'status':'booked' if 'data' in summary else 'booked_summary_unavailable','food_status':food_status,'food':food,'entry':booking['data'],'summary':summary}
