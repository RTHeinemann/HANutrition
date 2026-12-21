"""Run only inside a fresh isolated HA 2026.12.1 container, no existing config.

Uses native HA bootstrap, auth users, service registry and ConfigEntries manager.
No external accounts, tokens, credentials or published ports required.
"""
import asyncio
import sys
sys.path.insert(0, '/config')
from homeassistant.core import HomeAssistant, Context
from homeassistant.setup import async_setup_component
from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import HomeAssistantError

async def main():
    hass = HomeAssistant('/config')
    from homeassistant.bootstrap import async_from_config_dict
    hass.config.skip_pip = True
    from homeassistant import loader
    loader.async_setup(hass)
    assert await async_from_config_dict({"homeassistant": {"name":"Synthetic", "latitude":0, "longitude":0, "elevation":0, "unit_system":"metric", "time_zone":"UTC"}}, hass)
    assert await async_setup_component(hass, 'hanutrition', {})
    entry = ConfigEntry(version=1, minor_version=1, domain='hanutrition', title='Synthetic', data={}, source='user', unique_id='synthetic', options={}, discovery_keys={}, subentries_data=[])
    await hass.config_entries.async_add(entry)
    assert entry.state.value == "loaded"
    from custom_components.hanutrition.authorization import Identity, Grant
    from datetime import datetime, timedelta, timezone
    runtime = hass.data['hanutrition']['runtime']
    alice = await hass.auth.async_create_user('Synthetic Alice', group_ids=['system-users'])
    bob = await hass.auth.async_create_user('Synthetic Bob', group_ids=['system-admin'])
    jarvis = await hass.auth.async_create_user('Synthetic Jarvis', group_ids=['system-users'])
    async def call(user, subject='alice'):
        await hass.services.async_call('hanutrition', 'log_quick', {'subject':subject, 'food_name':'reis'}, blocking=True, context=Context(user_id=user.id if user else None))
    for user in [alice,bob,jarvis,None]:
        try: await call(user)
        except HomeAssistantError: pass
        else: raise AssertionError('unbound actor accepted')
    ids = runtime.authorizer.identities
    scopes=frozenset({'diary:read','diary:write'})
    for user, kind, subject in [(alice,'human','alice'), (bob,'human','bob'), (jarvis,'technical',None)]:
        ids.identities[user.id] = Identity(kind,subject,scopes)
    ids.rows['alice']=1
    await call(alice)
    for user in [bob,jarvis]:
        try: await call(user)
        except HomeAssistantError: pass
        else: raise AssertionError('foreign accepted')
    runtime.authorizer.grants.grants.append(Grant(jarvis.id,'alice','diary:write',datetime.now(timezone.utc)+timedelta(minutes=1)))
    await call(jarvis)
    assert await runtime.worker(lambda: runtime.db.get_daily_totals()['calories']) == 260
    assert not hass.states.async_entity_ids('sensor')
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert not runtime.loaded
    try: await call(alice)
    except HomeAssistantError: pass
    else: raise AssertionError('binding unexpectedly persisted')
    assert await hass.config_entries.async_unload(entry.entry_id)
    try: await call(alice)
    except HomeAssistantError: pass
    else: raise AssertionError('unloaded accepted')
    print('REAL_HA_P12_PASS setup/reload/unload/context/deny/admin/technical/write/no-sensors')
    await hass.async_stop()

asyncio.run(main())
