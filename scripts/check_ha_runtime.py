"""Fresh synthetic HA container only; second process proves real restart persistence."""
import asyncio
import json
from pathlib import Path
import subprocess
import sys
sys.path.insert(0, '/config')
sys.path.insert(0, '/checks')
from homeassistant.core import HomeAssistant, Context
from homeassistant.setup import async_setup_component
from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import HomeAssistantError


async def main(restart=False):
    from homeassistant import loader
    from homeassistant.bootstrap import async_from_config_dict
    from datetime import datetime, timedelta, timezone
    hass=HomeAssistant('/config')
    hass.config.skip_pip=True
    loader.async_setup(hass)
    assert await async_from_config_dict({'homeassistant':{'name':'Synthetic','latitude':0,'longitude':0,'elevation':0,'unit_system':'metric','time_zone':'UTC'}},hass)
    assert await async_setup_component(hass,'hanutrition',{})
    await hass.async_start()
    if not restart:
        entry=ConfigEntry(version=1,minor_version=1,domain='hanutrition',title='Synthetic',data={},source='user',unique_id='synthetic',options={},discovery_keys={},subentries_data=[])
        await hass.config_entries.async_add(entry)
    else:
        entry=hass.config_entries.async_entries('hanutrition')[0]
        if entry.state.value == 'not_loaded':
            assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state.value == 'loaded'
    runtime=hass.data['hanutrition']['runtime']

    async def call(actor,subject):
        await hass.services.async_call('hanutrition','log_quick',{'subject':subject,'food_name':'reis'},blocking=True,context=Context(user_id=actor))

    async def denied(actor,subject):
        try:
            await call(actor,subject)
        except HomeAssistantError:
            return
        raise AssertionError('unauthorized write accepted')

    if not restart:
        alice=await hass.auth.async_create_user('Synthetic same name',group_ids=['system-users'])
        bob=await hass.auth.async_create_user('Synthetic admin',group_ids=['system-admin'])
        jarvis=await hass.auth.async_create_user('Synthetic technical',group_ids=['system-users'])
        new_alice=await hass.auth.async_create_user('Synthetic same name',group_ids=['system-users'])
        for actor in [alice.id,bob.id,jarvis.id,None]:
            await denied(actor,'unbound-target')
        owner=await runtime.worker(lambda:runtime.db.get_connection().execute('SELECT id FROM subjects WHERE legacy_user_id=1').fetchone()[0])
        bob_owner=await runtime.worker(runtime.db.create_subject)
        scopes={'diary:read','diary:write','foods:read','foods:write','grants:manage'}
        for actor,kind,subject in [(alice.id,'human',owner),(bob.id,'human',bob_owner),(jarvis.id,'technical',None)]:
            await runtime.worker(runtime.db.configure_identity,actor,kind,subject,scopes)
        await call(alice.id,owner)
        await denied(bob.id,owner)
        await denied(jarvis.id,owner)
        await denied(new_alice.id,owner)
        await runtime.worker(runtime.db.grant,jarvis.id,owner,'diary:read',datetime.now(timezone.utc)+timedelta(days=1))
        write=await runtime.worker(runtime.db.grant,jarvis.id,owner,'diary:write',datetime.now(timezone.utc)+timedelta(days=1))
        await runtime.worker(runtime.db.grant,bob.id,owner,'diary:read',datetime.now(timezone.utc)-timedelta(days=1))
        await call(jarvis.id,owner)
        assert await hass.config_entries.async_reload(entry.entry_id)
        assert not runtime.loaded and runtime.closed
        runtime=hass.data['hanutrition']['runtime']
        await call(alice.id,owner)
        await runtime.worker(runtime.db.revoke,write)
        await denied(jarvis.id,owner)
        from custom_components.hanutrition.catalog import CatalogService
        catalog=CatalogService(runtime)
        result=await catalog.execute(hass,Context(user_id=alice.id),owner,'create',name='Synthetic Proteinquark',nutrients={'protein':{'value':16,'unit':'g','status':'known','definition':'protein'}},portions=[{'label':'Becher','quantity':250,'unit':'g','conversion_source':'synthetic label'}])
        food,revision=result['data']
        await catalog.execute(hass,Context(user_id=alice.id),owner,'preferences',food=food,portions=[{'label':'Mein Becher','quantity':250,'unit':'g','conversion_source':'synthetic personal label'}])
        personal=(await catalog.execute(hass,Context(user_id=alice.id),owner,'get',food=food))['data']['personal']['portions'][0]['id']
        assert (await catalog.execute(hass,Context(user_id=alice.id),owner,'create',name='Invalid shape',nutrients=None))['error']['code']=='validation_error'
        basis_food,basis_original=(await catalog.execute(hass,Context(user_id=alice.id),owner,'create',name='Basis regression',nutrients={}))['data']
        await catalog.execute(hass,Context(user_id=alice.id),owner,'preferences',food=basis_food,portions=[{'label':'Personal old g','quantity':250,'unit':'g','conversion_source':'synthetic personal label'}])
        basis_personal=(await catalog.execute(hass,Context(user_id=alice.id),owner,'get',food=basis_food))['data']['personal']['portions'][0]['id']
        basis_renamed=(await catalog.execute(hass,Context(user_id=alice.id),owner,'update',food=basis_food,expected_version=1,name='Renamed basis'))['data']
        assert (await catalog.execute(hass,Context(user_id=alice.id),owner,'portion_quantity',food=basis_food,revision=basis_renamed,portion_id=basis_personal))['data']['quantity']==250
        basis_changed=(await catalog.execute(hass,Context(user_id=alice.id),owner,'update',food=basis_food,expected_version=2,unit='ml',nutrients={'protein':{'value':5,'unit':'g','status':'known','definition':'protein'}},portions=[]))['data']
        assert (await catalog.execute(hass,Context(user_id=alice.id),owner,'portion_quantity',food=basis_food,revision=basis_changed,portion_id=basis_personal))['error']['code']=='not_found'
        assert (await catalog.execute(hass,Context(user_id=bob.id),bob_owner,'search',query=food))['data']['count']==0
        await catalog.execute(hass,Context(user_id=alice.id),owner,'share',food=food,expected_version=1,recipient=bob_owner)
        assert (await catalog.execute(hass,Context(user_id=bob.id),bob_owner,'get',food=food))['data']['name']=='Synthetic Proteinquark'
        await runtime.worker(runtime.db.book_snapshot,bob_owner,bob.id,revision,250,'2026-12-21')
        await catalog.execute(hass,Context(user_id=alice.id),owner,'share',food=food,expected_version=2,recipient=bob_owner,revoke=True)
        assert (await catalog.execute(hass,Context(user_id=bob.id),bob_owner,'get',food=food))['error']['code']=='not_found'
        revision=(await catalog.execute(hass,Context(user_id=alice.id),owner,'get',food=food))['data']['revision_id']
        assert await hass.config_entries.async_reload(entry.entry_id)
        runtime=hass.data['hanutrition']['runtime']
        catalog=CatalogService(runtime)
        assert (await catalog.execute(hass,Context(user_id=alice.id),owner,'get',food=food))['data']['portions'][0]['quantity']==250
        assert (await catalog.execute(hass,Context(user_id=alice.id),owner,'portion_quantity',food=food,revision=revision,portion_id=personal))['data']['quantity']==250
        import check_p14e_runtime as p14e
        safety=await p14e.create(hass,runtime,alice.id,owner,bob.id,bob_owner,jarvis.id)
        assert await hass.config_entries.async_reload(entry.entry_id)
        runtime=hass.data['hanutrition']['runtime']
        await p14e.verify(hass,runtime,safety,alice.id,owner,bob.id,jarvis.id)
        expected={'p14e':safety,'personal':personal,'basis_food':basis_food,'basis_original':basis_original,'basis_renamed':basis_renamed,'basis_changed':basis_changed,'basis_personal':basis_personal,'food':food,'revision':revision,'alice':alice.id,'bob':bob.id,'jarvis':jarvis.id,'new_alice':new_alice.id,'subject':owner}
        Path('/config/synthetic-expectations.json').write_text(json.dumps(expected))
    else:
        expected=json.loads(Path('/config/synthetic-expectations.json').read_text())
        owner=expected['subject']
        import check_p14e_runtime as p14e
        await p14e.verify(hass,runtime,expected['p14e'],expected['alice'],owner,expected['bob'],expected['jarvis'])
        from custom_components.hanutrition.catalog import CatalogService
        item=(await CatalogService(runtime).execute(hass,Context(user_id=expected['alice']),owner,'get',food=expected['food']))['data']
        assert item['revision_id']==expected['revision'] and item['portions'][0]['quantity']==250
        assert item['nutrients']['protein']['value']==16
        assert item['personal']['portions'][0]['id']==expected['personal'] and item['personal']['portions'][0]['selectable']
        assert item['owner']=={'subject_id':owner,'is_self':True}
        catalog=CatalogService(runtime)
        changed=(await catalog.execute(hass,Context(user_id=expected['alice']),owner,'get',food=expected['basis_food']))['data']
        assert changed['personal']['portions'][0]['status']=='stale'
        assert changed['personal']['portions'][0]['bound_revision_ids']==[expected['basis_original'],expected['basis_renamed']]
        assert (await catalog.execute(hass,Context(user_id=expected['alice']),owner,'portion_quantity',food=expected['basis_food'],revision=expected['basis_changed'],portion_id=expected['basis_personal']))['error']['code']=='not_found'
        assert (await catalog.execute(hass,Context(user_id=expected['alice']),owner,'portion_quantity',food=expected['basis_food'],revision=expected['basis_renamed'],portion_id=expected['basis_personal']))['data']['unit']=='g'
        assert await runtime.worker(lambda:runtime.db.get_connection().execute("SELECT COUNT(*) FROM diary_snapshot_nutrients WHERE code='protein' AND consumed_scaled=40000").fetchone()[0])==1
        await runtime.authorizer.authorize(hass,expected['jarvis'],owner,'diary_list')
        for actor in [expected['jarvis'],expected['bob'],expected['new_alice']]:
            await denied(actor,owner)
        # System context (actor=None) may write to an explicit existing lane
        # (HAGym parity, Lucas 23.12.): unbound subjects stay denied above.
        await call(None,owner)
        try:
            await runtime.authorizer.authorize(hass,expected['bob'],owner,'diary_list')
        except HomeAssistantError:
            pass
        else:
            raise AssertionError('expired grant accepted after restart')
        await call(expected['alice'],owner)
    total=await runtime.worker(lambda:runtime.db.get_connection().execute('SELECT SUM(calories) FROM food_entries').fetchone()[0])
    assert total == (650 if restart else 390),total
    assert not any(entity.startswith('sensor.hanutrition_') for entity in hass.states.async_entity_ids('sensor'))
    assert await hass.config_entries.async_unload(entry.entry_id)
    await denied(expected['alice'],owner)
    assert await hass.config_entries.async_setup(entry.entry_id)
    final_runtime=hass.data['hanutrition']['runtime']
    await hass.async_stop()
    assert final_runtime.closed
    print('REAL_HA_P14_PASS personal-portions/binding/stale/validation/owner/catalog/private/share/revoke/snapshot/reload '+('restart persistent IDs/read/revoked/expired/same-name' if restart else 'setup/reload/unload/context/deny/technical-grant/stop'))


if __name__ == '__main__':
    restart='restart' in sys.argv
    asyncio.run(main(restart))
    if not restart:
        subprocess.run([sys.executable,__file__,'restart'],check=True)
