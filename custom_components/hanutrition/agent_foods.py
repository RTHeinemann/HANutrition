"""Deterministic agent food identity and bounded provenance. No transport/LLM."""
from datetime import datetime
import json,re,unicodedata
from .catalog_validation import require,text,numeric,CatalogError,validate_request

def key(value):return re.sub(r'[^a-z0-9]+',' ',unicodedata.normalize('NFKC',value or '').casefold().replace('ä','ae').replace('ö','oe').replace('ü','ue')).strip()

def bounded(value,limit):
    require(isinstance(value,str) and 0<len(value.strip())<=limit)
    require(not any(x in value.lower() for x in ('base64','data:image','data:application','-----begin')))
    require(not re.search(r'[A-Za-z0-9+/]{160,}={0,2}',value))

def variant_valid(value):
    require(isinstance(value,dict) and set(value)<={'diameter_cm','size_label','product_quantity','product_unit'})
    for field,item in value.items():
        if field in {'diameter_cm','product_quantity'}:numeric(item,positive=True,maximum='1000000')
        else:bounded(item,80)
    require(('product_quantity' in value)==('product_unit' in value))
    if 'product_unit' in value:require(value['product_unit'] in {'g','ml'})

def evidence_valid(value):
    require(isinstance(value,dict) and {'kind','source','captured_at'}<=set(value) and set(value)<={'kind','source','captured_at','method','uncertainty'})
    require(isinstance(value['kind'],str) and value['kind'] in {'label','estimate'});bounded(value['source'],500)
    bounded(value['captured_at'],40)
    try:
        instant=datetime.fromisoformat(value['captured_at'].replace('Z','+00:00'))
    except (ValueError,TypeError):raise CatalogError('validation_error') from None
    if len(value['captured_at'])!=10:require(instant.tzinfo is not None)
    else:require(instant.date().isoformat()==value['captured_at'])
    for name in ('method','uncertainty'):
        if name in value:bounded(value[name],1000)

def provenance(value):
    if value=='manual':return None,{}
    require(isinstance(value,str) and len(value)<=4000)
    try:stored=json.loads(value)
    except (ValueError,TypeError):raise CatalogError('validation_error') from None
    if isinstance(stored,dict) and stored.get('format')=='agent_food_v1':
        require(set(stored)=={'format','evidence','variant'});variant_valid(stored['variant'])
        if stored['evidence'] is not None:evidence_valid(stored['evidence'])
        return stored['evidence'],stored['variant']
    evidence_valid(stored);return stored,{}

def prepare(spec,evidence=None):
    spec=dict(spec)
    validate_request('ensure',spec)
    bounded(spec.get('name'),240)
    for name,value in (spec.get('metadata') or {}).items():
        if value is not None:bounded(value,2000 if name=='source_url' else 500)
    for portion in spec.get('portions',[]):bounded(portion['conversion_source'],1000)
    old,stored_variant=provenance(spec.get('provenance','manual'))
    if evidence is not None:evidence_valid(evidence)
    else:evidence=old
    variant=spec.get('variant',stored_variant);variant_valid(variant)
    if evidence and evidence['kind']=='estimate':
        for item in spec.get('nutrients',{}).values():require(item.get('status')=='missing' or item.get('status')=='estimated' and bool(item.get('method')))
    for item in spec.get('nutrients',{}).values():
        if item.get('method') is not None:bounded(item['method'],1000)
    spec['provenance']=json.dumps(dict(format='agent_food_v1',evidence=evidence,variant=variant),sort_keys=True,ensure_ascii=False)
    return spec,variant

def ensure(db,subject,payload,before_create=None):
    validate_request('ensure',payload)
    payload,requested=prepare(payload)
    rejected=payload.pop('rejected_candidates',{});queries=payload.pop('search_queries',[]);selection=payload.pop('selection',None);payload.pop('variant',None)
    require(len(queries)<=20)
    for query in queries:
        if query:bounded(query,240)
    meta=payload.get('metadata') or {};name=key(payload['name']);brand=key(meta.get('brand'));barcode=meta.get('barcode')
    rows={};matches={}
    for query in ['',payload['name'],*queries]:
        offset=0
        while True:
            page=db.catalog_search(subject,query,limit=200,offset=offset)
            for row in page['candidates']:
                rows[row['food_id']]=row
                if query:matches.setdefault(row['food_id'],set()).add(query)
            if not page['has_more']:break
            offset+=200
    candidates=[];exact=[];barcode_exact=[]
    for row in rows.values():
        same_name=key(row['name'])==name;same_brand=not brand or key(row.get('brand'))==brand
        possible_brand=same_brand or not key(row.get('brand'))
        same_code=bool(barcode and row.get('barcode')==barcode)
        similar=bool(set(name.split()) & {t for t in key(row['name']).split() if len(t)>2})
        if not (same_code or possible_brand and (same_name or similar or row['food_id'] in matches)):continue
        food=db.catalog_get(subject,row['food_id'],row['revision_id']);differences=[]
        if barcode and food.get('barcode') and barcode!=food['barcode']:differences.append('barcode_conflict')
        # A barcode is strong evidence, not permission to ignore an explicit maker conflict.
        if same_code and brand and key(food.get('brand')) and brand!=key(food['brand']):differences.append('brand_conflict')
        _,existing=provenance(food['provenance']) if food['provenance']=='manual' or food['provenance'].startswith('{') else (None,{})
        norm=lambda value:{k:numeric(v) if k in {'diameter_cm','product_quantity'} else key(v) for k,v in value.items()}
        if norm(requested)!=norm(existing) and (requested or existing):differences.append('variant_conflict_or_unknown')
        for proposed in payload.get('portions',[]):
            for source,portions in (('product',food['portions']),('personal',food['personal']['portions'])):
                for portion in portions:
                    if source=='personal' and not portion['selectable']:continue
                    if key(proposed['label'])==key(portion['label']) and (numeric(proposed['quantity'])!=numeric(portion['quantity']) or proposed['unit']!=portion['unit']):differences.append(source+'_portion_conflict')
        alias=any(key(a)==name for a in food['personal']['aliases'])
        candidate={**row,'requested_identity':dict(name=payload['name'],brand=meta.get('brand'),barcode=barcode),'variant':existing,'requested_variant':requested,'product_portions':food['portions'],'personal_portions':food['personal']['portions'],'requested_portions':payload.get('portions',[]),'matched_queries':sorted(matches.get(row['food_id'],[])),'differences':sorted(set(differences))}
        candidates.append(candidate)
        if not differences and (same_code or same_brand and (same_name or alias)):exact.append(candidate)
        if same_code:barcode_exact.append(candidate)
    if selection:
        selected=[c for c in candidates if c['food_id']==selection['food_id'] and c['revision_id']==selection['revision_id']]
        if len(selected)!=1:raise CatalogError('conflict')
        chosen=selected[0]
    elif barcode_exact:
        chosen=barcode_exact[0] if len(barcode_exact)==1 and not barcode_exact[0]['differences'] else None
    else:chosen=exact[0] if len(exact)==1 else None
    if chosen:return dict(status='reused',food=db.catalog_get(subject,chosen['food_id'],chosen['revision_id']))
    candidates=[c for c in candidates if rejected.get(c['food_id'])!=c['revision_id']]
    if candidates:return dict(status='needs_selection',candidates=candidates)
    if before_create:before_create()
    food,revision=db.catalog_create.__wrapped__(db,subject,**payload)
    return dict(status='created',food=db.catalog_get(subject,food,revision))

def validate_plan(args,lookup=False):
    fields={'spec','evidence','meal','queries','allow_create','booking_key'}
    require(isinstance(args,dict) and set(args)==fields|({'idempotency_key'} if lookup else set()))
    require(isinstance(args['spec'],dict) and isinstance(args['meal'],dict) and isinstance(args['queries'],list) and all(isinstance(q,str) for q in args['queries']))
    require(len(args['queries'])<=20)
    for query in args['queries']:
        if query:bounded(query,240)
    meal=args['meal'];require({'local_date','meal_type'}<=set(meal) and set(meal)<={'quantity','unit','local_date','meal_type','occurred_at','note','portion_id','multiplier','portion_label'})
    if meal.get('note'):bounded(meal['note'],1000)
    if meal.get('portion_label'):bounded(meal['portion_label'],160)
    require(type(args['allow_create']) is bool);text(args['booking_key']);evidence_valid(args['evidence'])
    if lookup:text(args['idempotency_key'])
    prepared,_=prepare(args['spec'],args['evidence']);validate_request('ensure',prepared)

def build_plan(db,subject,args,before_create):
    prepared,_=prepare(args['spec'],args['evidence']);prepared['search_queries']=list(dict.fromkeys([*prepared.get('search_queries',[]),*args['queries']]))
    result=ensure(db,subject,prepared,before_create)
    if result['status']=='needs_selection':return result
    food=result['food'];meal=dict(args['meal']);label=meal.pop('portion_label',None)
    if label:
        portions=[p for p in [*food['portions'],*food['personal']['portions']] if key(p['label'])==key(label) and p.get('selectable',True)]
        if len(portions)!=1:return dict(status='food_ready_needs_portion',food=food)
        meal.update(portion_id=portions[0]['id'],quantity=portions[0]['quantity'],unit=portions[0]['unit'])
    meal.update(food_id=food['food_id'],food_revision=food['revision_id'],idempotency_key=args['booking_key'])
    return dict(status='planned',food=food,food_status=result['status'],payload=meal)
