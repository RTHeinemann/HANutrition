"""One authorized v1 application boundary, shared by WS and narrow transports."""
import base64
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from .authorization import AccessDenied, Identity, OPERATIONS
from .catalog_validation import CatalogError, require, text, validate_request
from .diary import canonical
from .persistence import uid
from .storage import transaction

READS={'foods/capture_lookup':'foods_read','diary/pending_deletions':'diary_delete','foods/search':'foods_read','foods/get':'foods_read','foods/portion_quantity':'foods_read','diary/list':'diary_list','diary/get_entry':'diary_list','diary/day_summary':'diary_list','recipes/list':'foods_read','recipes/get':'foods_read','goals/get':'goals_read','goals/list':'goals_read'}
WRITES={'foods/capture_plan':'foods_read','foods/ensure':'foods_write','foods/add_portion':'foods_write','diary/reject_delete':'diary_delete','foods/create':'foods_write','foods/update':'foods_write','foods/archive':'foods_write','foods/set_image':'foods_write','foods/preferences':'foods_write','diary/create_entry':'log_meal','diary/update_entry':'log_meal','diary/delete_proposal':'diary_delete','diary/confirm_delete':'diary_delete','recipes/create':'foods_write','recipes/update':'foods_write','recipes/delete':'foods_write','recipes/archive':'foods_write','recipes/set_image':'foods_write','recipes/book':'log_meal','goals/set':'goals_change'}


def wire(value):
    return json.loads(json.dumps(value,default=lambda v:float(v) if isinstance(v,Decimal) else str(v)))


def normalized_payload(value):
    if isinstance(value,dict):
        from .catalog_validation import numeric
        result={}
        for key,item in value.items():
            if key in {'quantity','basis','multiplier','value'} and item is not None:
                number=numeric(item)
                result[key]=number//1000 if number%1000==0 else float(Decimal(number)/1000)
            else:result[key]=normalized_payload(item)
        return result
    if isinstance(value,(list,tuple)):return [normalized_payload(item) for item in value]
    return value


class Application:
    def __init__(self,runtime):self.runtime=runtime

    async def execute(self,hass,context,subject,operation,**payload):
        if operation=='foods/search' and set(payload)=={'capture_lookup'} and isinstance(payload['capture_lookup'],dict):
            return await self.execute(hass,context,subject,'foods/capture_lookup',**payload['capture_lookup'])
        rt=self.runtime;actor=getattr(context,'user_id',None)
        async with rt.lock:
            request_id=uid()
            try:
                if not rt.loaded:raise CatalogError('unavailable')
                require(isinstance(operation,str) and operation in READS.keys()|WRITES.keys()|{'capabilities'})
                if operation=='capabilities':
                    require(not payload)
                    user=await hass.auth.async_get_user(actor) if actor else None
                    if actor is None or (user is not None and getattr(user, 'system_generated', False)):
                        # System context (ha-mcp/automations, or ha-mcp's
                        # system-generated machine account on LIVE): metadata
                        # only, no subject, scopes or private payloads.
                        data=dict(supported_operations=sorted(READS.keys()|WRITES.keys()))
                        return dict(api_version='1',request_id=request_id,calculation_version='1',data_revision=hashlib.sha256(canonical(data).encode()).hexdigest(),data=data)
                    identity=await rt.trust_identity(hass,actor)
                    if not user or not user.is_active or not identity or not identity.enabled:raise AccessDenied()
                    target=subject or identity.subject
                    effective=set()
                    if target:
                        for gate in set(READS.values())|set(WRITES.values()):
                            try:
                                await rt.authorizer.authorize(hass,actor,target,gate)
                                effective.add(OPERATIONS[gate])
                            except AccessDenied:pass
                    allowed=sorted(op for op,gate in (READS|WRITES).items() if OPERATIONS[gate] in effective and (op!='foods/capture_plan' or bool({'foods:write','diary:write'}&effective)) and (op not in {'foods/ensure','foods/add_portion'} or 'foods:read' in effective) and (op not in {'diary/delete_proposal','diary/confirm_delete','diary/reject_delete','diary/pending_deletions'} or 'diary:read' in effective) and (op not in {'diary/confirm_delete','diary/reject_delete','diary/pending_deletions'} or identity.kind=='human'))
                    data=dict(subject=identity.subject,identity_kind=identity.kind,scopes=sorted(effective),operations=allowed,supported_operations=sorted(READS.keys()|WRITES.keys()),timezone=hass.config.time_zone)
                    return dict(api_version='1',request_id=request_id,calculation_version='1',data_revision=hashlib.sha256(canonical(data).encode()).hexdigest(),data=data)
                gate=(READS|WRITES)[operation]
                await rt.authorizer.authorize(hass,actor,subject,gate)
                if operation in {'diary/delete_proposal','diary/confirm_delete','diary/reject_delete','diary/pending_deletions'}:
                    await rt.authorizer.authorize(hass,actor,subject,'diary_list')
                if operation in {'foods/ensure','foods/add_portion'}:
                    await rt.authorizer.authorize(hass,actor,subject,'foods_read')
                if operation=='diary/confirm_delete':
                    requester=await rt.worker(rt.db.diary_proposal_requester,subject,payload.get('proposal_id'))
                    # HA access stays on the event loop. Repository repeats all
                    # HANutrition identity/scope/grant checks under BEGIN IMMEDIATE.
                    await rt.authorizer.authorize(hass,requester,subject,'diary_list')
                    await rt.authorizer.authorize(hass,requester,subject,'diary_delete')
                can_create=False
                if operation=='foods/capture_plan':
                    try:
                        await rt.authorizer.authorize(hass,actor,subject,'foods_write');can_create=True
                    except AccessDenied:pass
                    can_book=False
                    try:
                        await rt.authorizer.authorize(hass,actor,subject,'log_meal');can_book=True
                    except AccessDenied:pass
                    if not can_create and not can_book:raise AccessDenied()
                # Authorization immediately precedes queued work and is rechecked in
                # the BEGIN IMMEDIATE transaction, including receipt replays.
                # System callers (no user context, or ha-mcp's system-generated
                # machine account on LIVE) have no persisted identity row; the
                # outer authorize() has already gated them on auto-trust and
                # write scopes, so the recheck mirrors exactly that.
                system_user=await hass.auth.async_get_user(actor) if actor else None
                is_system=actor is None or (system_user is not None and getattr(system_user, 'system_generated', False))
                def work():
                    db=rt.db;c=db.get_connection()
                    def authorized():
                        if is_system and OPERATIONS[gate] in {'diary:write', 'foods:write', 'goals:write'}:
                            return Identity('technical', subject, frozenset({OPERATIONS[gate]}), True)
                        identity=db.identity(actor);scope=OPERATIONS[gate]
                        if operation in {'diary/confirm_delete','diary/reject_delete','diary/pending_deletions'} and (not identity or identity.kind!='human'):raise AccessDenied()
                        if not identity or not identity.enabled or scope not in identity.scopes or not (identity.kind=='human' and identity.subject==subject or db.allows(actor,subject,scope,datetime.now(timezone.utc))):raise AccessDenied()
                        if operation in {'diary/delete_proposal','diary/confirm_delete','diary/reject_delete','diary/pending_deletions'}:
                            if 'diary:read' not in identity.scopes or not (identity.kind=='human' and identity.subject==subject or db.allows(actor,subject,'diary:read',datetime.now(timezone.utc))):raise AccessDenied()
                        if operation in {'foods/ensure','foods/add_portion'} and ('foods:read' not in identity.scopes or not (identity.kind=='human' and identity.subject==subject or db.allows(actor,subject,'foods:read',datetime.now(timezone.utc)))):raise AccessDenied()
                        if operation=='foods/capture_plan' and not any(scope in identity.scopes and (identity.kind=='human' and identity.subject==subject or db.allows(actor,subject,scope,datetime.now(timezone.utc))) for scope in ('foods:write','diary:write')):raise AccessDenied()
                        return identity
                    def validate_args(args):
                        if operation in {'foods/capture_plan','foods/capture_lookup'}:
                            from .agent_foods import validate_plan
                            validate_plan(args,operation=='foods/capture_lookup');return
                        if operation.startswith('goals/'):
                            shapes={
                                'goals/get':({'local_date'},set()),
                                'goals/list':(set(),set()),
                                'goals/set':({'valid_from','values'},{'valid_until','reason'}),
                            }
                            required,optional=shapes[operation]
                            require(required<=set(args) and set(args)<=required|optional)
                            return
                        if operation.startswith('recipes/'):
                            shapes={
                                'recipes/list':(set(),{'archived'}),
                                'recipes/get':({'recipe_id'},{'archived'}),
                                'recipes/create':({'name','servings','components'},set()),
                                'recipes/update':({'recipe_id','name','servings','components'},set()),
                                'recipes/delete':({'recipe_id'},set()),
                                'recipes/archive':({'recipe_id'},{'archived'}),
                                'recipes/set_image':({'recipe_id','data_base64','mime_type'},set()),
                                'recipes/book':({'recipe_id','local_date','meal_type'},{'multiplier','occurred_at','note'}),
                            }
                            required,optional=shapes[operation]
                            require(required<=set(args) and set(args)<=required|optional)
                            return
                        if operation.startswith('foods/'):
                            op=operation.split('/')[1];args=dict(args)
                            require(not ('food_id' in args and 'food' in args))
                            if 'food_id' in args:args['food']=args.pop('food_id')
                            validate_request(op,args)
                        else:
                            shapes={
                                'diary/create_entry':({'food_id','food_revision','quantity','unit','local_date','meal_type'},{'occurred_at','note','portion_id','multiplier'}),
                                'diary/update_entry':({'entry_id','expected_version','changes'},set()),
                                'diary/get_entry':({'entry_id'},{'revision'}),
                                'diary/list':({'start_date','end_date_exclusive'},{'limit','offset'}),
                                'diary/day_summary':({'local_date'},set()),
                                'diary/delete_proposal':({'entry_id','expected_version'},set()),
                                'diary/confirm_delete':({'proposal_id'},set()),
                                'diary/reject_delete':({'proposal_id'},set()),
                                'diary/pending_deletions':(set(),set()),
                            }
                            required,optional=shapes[operation]
                            require(required<=set(args) and set(args)<=required|optional)
                    def dispatch(args):
                        validate_args(args)
                        if operation=='foods/capture_lookup':
                            query=dict(args);key=query.pop('idempotency_key');query.pop('allow_create')
                            digest=hashlib.sha256(canonical(dict(subject=subject,payload=normalized_payload(query))).encode()).hexdigest()
                            receipt=c.execute('SELECT * FROM command_receipts WHERE actor_id=? AND operation=? AND idempotency_key=?',(actor,'foods/capture_plan',key)).fetchone()
                            if not receipt:return dict(plan=None)
                            if receipt['canonical_request_id']!=digest:raise CatalogError('conflict')
                            saved=json.loads(receipt['result_reference'])
                            for food in ([saved['food']] if 'food' in saved else saved.get('candidates',[])):db.catalog_get(subject,food['food_id'],food['revision_id'])
                            return dict(plan=saved)
                        if operation=='foods/capture_plan':
                            from .agent_foods import build_plan
                            def allow_create():
                                identity=db.identity(actor)
                                if not args['allow_create'] or not can_create or not identity or not identity.enabled or 'foods:write' not in identity.scopes or not (identity.kind=='human' and identity.subject==subject or db.allows(actor,subject,'foods:write',datetime.now(timezone.utc))):raise AccessDenied()
                            return build_plan(db,subject,args,allow_create)
                        if operation.startswith('foods/'):
                            op=operation.split('/')[1];args=dict(args)
                            if 'food_id' in args:args['food']=args.pop('food_id')
                            if op=='search':return db.catalog_search(subject,**args)
                            validate_request(op,args)
                            fn=getattr(db,'catalog_'+op)
                            return fn.__wrapped__(db,subject,**args) if hasattr(fn,'__wrapped__') else fn(subject,**args)
                        if operation.startswith('goals/'):
                            op=operation.split('/')[1]
                            fn=getattr(db,'goal_'+op)
                            if op=='set':
                                return fn.__wrapped__(db,subject,actor,**args) if hasattr(fn,'__wrapped__') else fn(subject,actor,**args)
                            return fn.__wrapped__(db,subject,**args) if hasattr(fn,'__wrapped__') else fn(subject,**args)
                        if operation.startswith('recipes/'):
                            op=operation.split('/')[1]
                            fn=getattr(db,'recipe_'+op)
                            if op=='book':
                                call_kwargs=dict(subject=subject,actor=actor,recipe_id=args['recipe_id'],local_date=args['local_date'],meal_type=args['meal_type'],timezone_name=hass.config.time_zone,multiplier=args.get('multiplier',1),occurred_at=args.get('occurred_at'),note=args.get('note'))
                                return fn.__wrapped__(db,**call_kwargs) if hasattr(fn,'__wrapped__') else fn(**call_kwargs)
                            return fn.__wrapped__(db,subject,**args) if hasattr(fn,'__wrapped__') else fn(subject,**args)
                        op=operation.split('/')[1]
                        if op in {'create_entry','update_entry'}:return db.diary_write(subject,actor,op,args,hass.config.time_zone)
                        if op=='delete_proposal':return db.diary_delete_proposal(subject,actor,**args)
                        if op=='confirm_delete':return db.diary_confirm_delete(subject,actor,**args)
                        if op=='reject_delete':return db.diary_reject_delete(subject,actor,**args)
                        result=getattr(db,'diary_'+op)(subject,**args)
                        if op in {'list','day_summary'}:result['timezone']=hass.config.time_zone
                        if op=='list':result.update(start_date=args['start_date'],end_date_exclusive=args['end_date_exclusive'])
                        return result
                    if operation in READS:
                        authorized()
                        args=dict(payload)
                        if operation not in {'foods/search','diary/list'}:return dispatch(args)
                        require('offset' not in args)
                        cursor=args.pop('cursor',None)
                        binding=hashlib.sha256(canonical(dict(actor=actor,subject=subject,operation=operation,filters=args)).encode()).hexdigest()
                        # Persisted change markers survive close/reopen. No secret or
                        # authority is carried by a cursor; each page is reauthorized.
                        if operation=='foods/search':
                            rows=c.execute("""SELECT f.id,f.current_revision,f.visibility,p.favorite,p.aliases_json,p.portions_json FROM foods f LEFT JOIN food_preferences p ON p.food_id=f.id AND p.subject_id=:subject WHERE f.deleted_at IS NULL AND (f.owner_subject_id=:subject OR f.visibility='public_import' OR (f.visibility='shared' AND EXISTS(SELECT 1 FROM food_shares WHERE food_id=f.id AND subject_id=:subject))) ORDER BY f.id""",dict(subject=subject)).fetchall()
                        else:
                            rows=c.execute('SELECT id,version,deleted_at FROM diary_entries WHERE subject_id=? ORDER BY id',(subject,)).fetchall()
                        state=hashlib.sha256(canonical([tuple(r) for r in rows]).encode()).hexdigest()
                        offset=0
                        if cursor is not None:
                            text(cursor);require(len(cursor)<=2048)
                            try:decoded=json.loads(base64.urlsafe_b64decode(cursor))
                            except (ValueError,TypeError):raise CatalogError('stale_cursor') from None
                            if not isinstance(decoded,dict) or decoded.get('binding')!=binding or decoded.get('state')!=state:raise CatalogError('stale_cursor')
                            offset=decoded.get('offset');require(type(offset) is int and 0<=offset<=1000000)
                        result=dispatch(dict(args,offset=offset))
                        if result['has_more']:
                            result['next_cursor']=base64.urlsafe_b64encode(canonical(dict(binding=binding,state=state,offset=offset+args.get('limit',50))).encode()).decode()
                        result['data_revision']=state
                        return result
                    args=dict(payload);key=args.pop('idempotency_key',None);text(key);require(len(key)<=200)
                    validate_args(args)
                    digest=hashlib.sha256(canonical(dict(subject=subject,payload=normalized_payload({k:v for k,v in args.items() if operation!='foods/capture_plan' or k!='allow_create'}))).encode()).hexdigest()
                    with transaction(c):
                        authorized()
                        receipt=c.execute('SELECT * FROM command_receipts WHERE actor_id=? AND operation=? AND idempotency_key=?',(actor,operation,key)).fetchone()
                        if receipt:
                            if receipt['canonical_request_id']!=digest:raise CatalogError('conflict')
                            saved=json.loads(receipt['result_reference'])
                            # Scopes alone do not retain access after a food-share
                            # revoke. Revalidate every private object in new receipts.
                            if operation in {'foods/ensure','foods/capture_plan'}:
                                foods=[saved['food']] if 'food' in saved else saved.get('candidates',[])
                                for food in foods:db.catalog_get(subject,food['food_id'],food['revision_id'])
                            if operation=='foods/add_portion':db.catalog_get(subject,args.get('food_id',args.get('food')))
                            return saved
                        result=wire(dispatch(args))
                        c.execute('INSERT INTO command_receipts(actor_id,operation,idempotency_key,canonical_request_id,result_reference) VALUES(?,?,?,?,?)',(actor,operation,key,digest,canonical(result)))
                        return result
                result=wire(await rt.worker(work))
                if operation=='diary/pending_deletions':
                    for proposal in result['proposals']:
                        try:
                            requester=proposal['requester']['actor_id']
                            await rt.authorizer.authorize(hass,requester,subject,'diary_list')
                            await rt.authorizer.authorize(hass,requester,subject,'diary_delete')
                            proposal['can_confirm']=True
                        except AccessDenied:
                            proposal.update(can_confirm=False,status='requester_forbidden')
                response=dict(api_version='1',request_id=request_id,calculation_version='1',data_revision=result.get('data_revision',hashlib.sha256(canonical(result).encode()).hexdigest()) if isinstance(result,dict) else hashlib.sha256(canonical(result).encode()).hexdigest(),data=result)
                if isinstance(result,dict) and 'next_cursor' in result:response['next_cursor']=result['next_cursor']
                return response
            except AccessDenied:
                return dict(api_version='1',request_id=request_id,error={'code':'forbidden'})
            except (CatalogError,ValueError) as error:
                # Shape errors only; unknown programming exceptions stay visible.
                codes={'validation_error','not_found','conflict','confirmation_expired','forbidden','stale_cursor','unavailable','in_use'}
                return dict(api_version='1',request_id=request_id,error={'code':str(error) if str(error) in codes else 'validation_error'})
