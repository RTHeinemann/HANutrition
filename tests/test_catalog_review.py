"""Parent review regressions; malformed input must never become partial state."""
import asyncio
import importlib
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import pytest
from test_catalog import n, owner, portion


def test_personal_portion_bound_identity_rename_and_basis_change(db):
    s=owner(db);f,r=db.catalog_create(s,'Original',{'protein':n(16)})
    db.catalog_preferences(s,f,portions=[portion('Mein Becher',250)])
    p=db.catalog_get(s,f)['personal']['portions'][0]
    assert p['food_revision_id']==r and p['selectable']
    assert db.catalog_portion_quantity(s,f,r,p['id'])['quantity']==250
    renamed=db.catalog_update(s,f,1,name='Rename')
    current=db.catalog_get(s,f)['personal']['portions'][0]
    assert current['id']==p['id'] and current['food_revision_id']==renamed
    assert db.catalog_portion_quantity(s,f,renamed,p['id'])['unit']=='g'
    changed=db.catalog_update(s,f,2,unit='ml',nutrients={'protein':n(5)},portions=[])
    stale=db.catalog_get(s,f)['personal']['portions'][0]
    assert not stale['selectable'] and stale['status']=='stale'
    assert stale['unit']=='g' and stale['food_revision_id']==r
    assert stale['bound_revision_ids']==[r,renamed]
    with pytest.raises(ValueError):db.catalog_portion_quantity(s,f,changed,p['id'])
    assert db.catalog_portion_quantity(s,f,r,p['id'])['quantity']==250
    assert db.catalog_portion_quantity(s,f,renamed,p['id'])['quantity']==250


def test_owner_representation_private_shared_not_public(db):
    a,b=owner(db),owner(db,'bob');f,_=db.catalog_create(a,'Private',{})
    assert db.catalog_get(a,f)['owner']=={'subject_id':a,'is_self':True}
    db.catalog_share(a,f,1,b)
    assert db.catalog_get(b,f)['owner']=={'subject_id':a,'is_self':False}
    public,_=db.create_food(None,'Public',{},visibility='public_import',provider='synthetic',license='test-only')
    assert 'owner' not in db.catalog_get(a,public)


BAD_PAYLOADS=[
    ('create',{'name':'Invalid','nutrients':[]}),
    ('create',{'name':'Invalid','nutrients':None}),
    ('create',{'name':'Invalid','nutrients':{'protein':None}}),
    ('create',{'name':'Invalid','nutrients':{'protein':{}}}),
    ('create',{'name':'Invalid','nutrients':{},'metadata':'bad'}),
    ('create',{'name':'Invalid','nutrients':{},'portions':[None]}),
    ('create',{'name':'Invalid','nutrients':{},'category':[]}),
    ('get',{'archived':1}),
    ('get',{'revision':[]}),
    ('search',{'favorites':'false'}),
    ('search',{'limit':True}),
    ('update',{'expected_version':True,'name':'Bad'}),
    ('update',{'expected_version':1.0,'name':'Bad'}),
    ('update',{'expected_version':0,'name':'Bad'}),
    ('update',{'expected_version':'1','name':'Bad'}),
    ('update',{'expected_version':1,'metadata':'bad'}),
    ('update',{'expected_version':1,'nutrients':None}),
    ('update',{'expected_version':1,'portions':[None]}),
    ('archive',{'expected_version':1,'archived':'false'}),
    ('share',{'expected_version':1,'recipient':'recipient','revoke':1}),
    ('share',{'expected_version':1,'recipient':'recipient','allow_copy':'yes'}),
    ('preferences',{'aliases':'abc'}),
    ('preferences',{'portions':None}),
    ('preferences',{'portions':[None]}),
    ('preferences',{'favorite':1}),
    ('duplicate',{'food':[]}),
    ('review',{'expected_version':1,'values':None,'evidence':'label checked'}),
    ('review',{'expected_version':1,'values':{'protein':None},'evidence':'label checked'}),
    ('review',{'expected_version':1,'values':{},'evidence':[]}),
]


@pytest.mark.parametrize('operation,payload',BAD_PAYLOADS)
def test_service_explicit_shapes_atomic(modules,tmp_path,operation,payload):
    async def run():
        rt=modules.runtime.Runtime(str(tmp_path/'shapes.db'),str(tmp_path));await rt.open()
        try:
            s=await rt.worker(rt.db.create_subject)
            await rt.worker(rt.db.configure_identity,'alice','human',s,{'foods:read','foods:write','grants:manage'})
            f,_=await rt.worker(lambda:rt.db.catalog_create(s,'Valid',{}))
            user=NS(is_active=True,groups=[]);hass=NS(auth=NS(async_get_user=AsyncMock(return_value=user)))
            args={} if operation in {'search','create'} else {'food':f};args.update(payload)
            before=await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))
            result=await rt.catalog.execute(hass,NS(user_id='alice'),s,operation,**args)
            assert result['error']['code']=='validation_error'
            assert await rt.worker(lambda:tuple(rt.db.get_connection().iterdump()))==before
        finally:await rt.close()
    asyncio.run(run())
