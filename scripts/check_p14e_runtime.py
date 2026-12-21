"""Synthetic P1.4e checks, imported by the real HA lifecycle runner."""
from datetime import datetime,timedelta,timezone
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError


def value(number):
    return dict(value=number,unit='g',definition='protein',status='known')


async def denied(call):
    try:await call
    except HomeAssistantError:return
    raise AssertionError('non-owner share management accepted')


async def create(hass,rt,alice,a,bob,b,technical):
    api=rt.catalog
    async def call(actor,subject,operation,**payload):return await api.execute(hass,Context(user_id=actor),subject,operation,**payload)
    for scope in ['foods:write','grants:manage']:
        await rt.worker(rt.db.grant,technical,a,scope,datetime.now(timezone.utc)+timedelta(days=1))
    f,r=(await call(alice,a,'create',name='P14e private',nutrients={'protein':value(7)}))['data']
    await denied(call(technical,a,'share',food=f,expected_version=1,recipient=b,allow_copy=True))
    await call(alice,a,'share',food=f,expected_version=1,recipient=b,allow_copy=True)
    await rt.worker(rt.db.book_snapshot,b,bob,r,100,'2026-12-21')
    def status(state):
        c=rt.db.get_connection();c.execute('UPDATE subjects SET status=? WHERE id=?',(state,b));c.commit()
    await rt.worker(status,'disabled')
    assert 'error' not in await call(alice,a,'share',food=f,expected_version=2,recipient=b,revoke=True)
    await rt.worker(status,'bound')
    assert (await call(bob,b,'get',food=f))['error']['code']=='not_found'
    source=await rt.worker(lambda:rt.db.get_connection().execute("SELECT f.id FROM foods f JOIN subjects s ON s.id=f.owner_subject_id WHERE s.status='legacy_unbound' LIMIT 1").fetchone()[0])
    original,_=await rt.worker(rt.db.catalog_adopt_legacy,alice,source,'synthetic explicit adoption')
    basis=await rt.worker(rt.db.confirm_food_basis,original,1,100,'g',alice,'synthetic explicit basis')
    copied,_=(await call(technical,a,'duplicate',food=original))['data']
    assert (await call(technical,a,'update',food=copied,expected_version=1,nutrients={'protein':value(99)}))['error']['code']=='validation_error'
    await call(alice,a,'review',food=copied,expected_version=1,values={'protein':value(12)},evidence='synthetic protein human review')
    descendant,_=(await call(technical,a,'duplicate',food=copied))['data']
    item=(await call(alice,a,'get',food=descendant))['data']
    same=await call(technical,a,'update',food=descendant,expected_version=1,name='P14e full form',basis=100.0,unit='g',nutrients=item['nutrients'],portions=[])
    assert 'error' not in same
    await call(technical,a,'archive',food=descendant,expected_version=2)
    await call(technical,a,'archive',food=descendant,expected_version=3,archived=False)
    current=(await call(alice,a,'get',food=descendant))['data']
    await rt.worker(rt.db.book_snapshot,a,alice,current['revision_id'],100,'2026-12-21')
    return dict(private=f,descendant=descendant,basis_origin=basis,bob_subject=b)


async def verify(hass,rt,state,alice,a,bob,technical):
    async def call(actor,subject,operation,**payload):return await rt.catalog.execute(hass,Context(user_id=actor),subject,operation,**payload)
    b=state['bob_subject']
    assert (await call(bob,b,'get',food=state['private']))['error']['code']=='not_found'
    await denied(call(technical,a,'share',food=state['private'],expected_version=3,recipient=b,allow_copy=True))
    assert await rt.worker(lambda:rt.db.get_connection().execute('SELECT COUNT(*) FROM food_copy_permissions WHERE food_id=?',(state['private'],)).fetchone()[0])==0
    current=(await call(alice,a,'get',food=state['descendant']))['data']
    assert current['nutrients']['protein']['status']=='known' and current['nutrients']['protein']['value']==12
    assert any(n['status']=='legacy_unverified' for n in current['nutrients'].values())
    assert await rt.worker(rt.db._basis_trusted,current['revision_id'])
    proof=await rt.worker(lambda:rt.db.get_connection().execute('SELECT origin_revision FROM basis_confirmations WHERE revision_id=?',(current['revision_id'],)).fetchone()[0])
    assert proof==state['basis_origin']
    assert (await call(technical,a,'update',food=state['descendant'],expected_version=current['version'],nutrients={'protein':value(99)}))['error']['code']=='validation_error'
    assert await rt.worker(lambda:rt.db.get_connection().execute("SELECT COUNT(*) FROM nutrient_reviews WHERE revision_id=? AND code='protein' AND evidence='synthetic protein human review'",(current['revision_id'],)).fetchone()[0])==1
    for amount in [7000,12000]:
        assert await rt.worker(lambda:rt.db.get_connection().execute("SELECT COUNT(*) FROM diary_snapshot_nutrients WHERE code='protein' AND consumed_scaled=?",(amount,)).fetchone()[0])==1
    print('REAL_HA_P14E_PASS owner-only/revoke-disabled/legacy-copy/review-evidence/equal-basis/persistence')
