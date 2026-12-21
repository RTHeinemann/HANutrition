"""Fresh synthetic HA container only; second process proves real restart persistence."""
import asyncio
import json
from pathlib import Path
import subprocess
import sys
sys.path.insert(0, '/config')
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
        scopes={'diary:read','diary:write'}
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
        expected={'alice':alice.id,'bob':bob.id,'jarvis':jarvis.id,'new_alice':new_alice.id,'subject':owner}
        Path('/config/synthetic-expectations.json').write_text(json.dumps(expected))
    else:
        expected=json.loads(Path('/config/synthetic-expectations.json').read_text())
        owner=expected['subject']
        await runtime.authorizer.authorize(hass,expected['jarvis'],owner,'diary_list')
        for actor in [expected['jarvis'],expected['bob'],expected['new_alice'],None]:
            await denied(actor,owner)
        try:
            await runtime.authorizer.authorize(hass,expected['bob'],owner,'diary_list')
        except HomeAssistantError:
            pass
        else:
            raise AssertionError('expired grant accepted after restart')
        await call(expected['alice'],owner)
    total=await runtime.worker(lambda:runtime.db.get_connection().execute('SELECT SUM(calories) FROM food_entries').fetchone()[0])
    assert total == (520 if restart else 390),total
    assert not any(entity.startswith('sensor.hanutrition_') for entity in hass.states.async_entity_ids('sensor'))
    assert await hass.config_entries.async_unload(entry.entry_id)
    await denied(expected['alice'],owner)
    assert await hass.config_entries.async_setup(entry.entry_id)
    final_runtime=hass.data['hanutrition']['runtime']
    await hass.async_stop()
    assert final_runtime.closed
    print('REAL_HA_P13_PASS '+('restart persistent IDs/read/revoked/expired/same-name' if restart else 'setup/reload/unload/context/deny/technical-grant/stop'))


if __name__ == '__main__':
    restart='restart' in sys.argv
    asyncio.run(main(restart))
    if not restart:
        subprocess.run([sys.executable,__file__,'restart'],check=True)
