"""One authorized v1 application boundary, shared by WS and narrow transports."""
import base64
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from .authorization import AccessDenied, OPERATIONS
from .catalog_validation import CatalogError, require, text, validate_request
from .diary import canonical
from .persistence import uid
from .storage import transaction

READS={'foods/search':'foods_read','foods/get':'foods_read','foods/portion_quantity':'foods_read','diary/list':'diary_list','diary/get_entry':'diary_list','diary/day_summary':'diary_list'}
WRITES={'foods/create':'foods_write','foods/update':'foods_write','foods/preferences':'foods_write','diary/create_entry':'log_meal','diary/update_entry':'log_meal','diary/delete_proposal':'diary_delete','diary/confirm_delete':'diary_delete'}


def wire(value):
    return json.loads(json.dumps(value,default=lambda v:float(v) if isinstance(v,Decimal) else str(v)))


class Application:
    def __init__(self,runtime):self.runtime=runtime

    async def execute(self,hass,context,subject,operation,**payload):
        rt=self.runtime;actor=getattr(context,'user_id',None)
        async with rt.lock:
            request_id=uid()
            try:
                if not rt.loaded:raise CatalogError('unavailable')
                require(isinstance(operation,str) and operation in READS.keys()|WRITES.keys()|{'capabilities'})
                if operation=='capabilities':
                    identity=await rt.worker(rt.db.identity,actor)
                    user=await hass.auth.async_get_user(actor) if actor else None
                    if not user or not user.is_active or not identity or not identity.enabled:raise AccessDenied()
                    return dict(api_version='1',request_id=request_id,calculation_version='1',data=dict(subject=identity.subject,identity_kind=identity.kind,scopes=sorted(identity.scopes),operations=sorted(READS.keys()|WRITES.keys()),timezone=hass.config.time_zone))
                gate=(READS|WRITES)[operation]
                await rt.authorizer.authorize(hass,actor,subject,gate)
                # Authorization immediately precedes queued work and is rechecked in
                # the BEGIN IMMEDIATE transaction, including receipt replays.
                def work():
                    db=rt.db;c=db.get_connection()
                    def authorized():
                        identity=db.identity(actor);scope=OPERATIONS[gate]
                        if not identity or not identity.enabled or scope not in identity.scopes or not (identity.kind=='human' and identity.subject==subject or db.allows(actor,subject,scope,datetime.now(timezone.utc))):raise AccessDenied()
                        return identity
                    def dispatch(args):
                        if operation.startswith('foods/'):
                            op=operation.split('/')[1];args=dict(args)
                            if 'food_id' in args:args['food']=args.pop('food_id')
                            if op=='search':return db.catalog_search(subject,**args)
                            validate_request(op,args)
                            fn=getattr(db,'catalog_'+op)
                            return fn.__wrapped__(db,subject,**args) if hasattr(fn,'__wrapped__') else fn(subject,**args)
                        op=operation.split('/')[1]
                        if op in {'create_entry','update_entry'}:return db.diary_write(subject,actor,op,args,hass.config.time_zone)
                        if op=='delete_proposal':return db.diary_delete_proposal(subject,actor,**args)
                        if op=='confirm_delete':return db.diary_confirm_delete(subject,actor,**args)
                        return getattr(db,'diary_'+op)(subject,**args)
                    if operation in READS:
                        authorized()
                        return dispatch(payload)
                    args=dict(payload);key=args.pop('idempotency_key',None);text(key);require(len(key)<=200)
                    digest=hashlib.sha256(canonical(dict(subject=subject,payload=args)).encode()).hexdigest()
                    with transaction(c):
                        authorized()
                        receipt=c.execute('SELECT * FROM command_receipts WHERE actor_id=? AND operation=? AND idempotency_key=?',(actor,operation,key)).fetchone()
                        if receipt:
                            if receipt['canonical_request_id']!=digest:raise CatalogError('conflict')
                            return json.loads(receipt['result_reference'])
                        result=wire(dispatch(args))
                        c.execute('INSERT INTO command_receipts(actor_id,operation,idempotency_key,canonical_request_id,result_reference) VALUES(?,?,?,?,?)',(actor,operation,key,digest,canonical(result)))
                        return result
                result=wire(await rt.worker(work))
                return dict(api_version='1',request_id=request_id,calculation_version='1',data_revision=hashlib.sha256(canonical(result).encode()).hexdigest(),data=result)
            except AccessDenied:
                return dict(api_version='1',request_id=request_id,error={'code':'forbidden'})
            except (CatalogError,ValueError,TypeError) as error:
                # Shape errors only; unknown programming exceptions stay visible.
                codes={'validation_error','not_found','conflict','confirmation_expired','forbidden','stale_cursor','unavailable'}
                return dict(api_version='1',request_id=request_id,error={'code':str(error) if str(error) in codes else 'validation_error'})
