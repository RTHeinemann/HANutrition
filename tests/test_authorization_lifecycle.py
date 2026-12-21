import asyncio
import importlib.util
import threading
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from conftest import ROOT


def environment(modules):
    a = modules.authorization
    ids, grants = a.MemoryIdentities(), a.MemoryGrants()
    scopes = frozenset(a.OPERATIONS.values())
    ids.identities.update({name: a.Identity(kind, subject, scopes)
                           for name, kind, subject in [("alice", "human", "alice"),
                            ("bob", "human", "bob"), ("jarvis", "technical", None)]})
    ids.rows.update(alice=1, bob=2)
    users = {name: NS(is_active=True, is_admin=name == "bob", groups=[])
             for name in ids.identities}
    hass = NS(auth=NS(async_get_user=AsyncMock(side_effect=lambda actor: users.get(actor))))
    return a, ids, grants, users, hass, a.Authorizer(ids, grants)


def test_authorization_matrix(modules):
    async def run():
        a, ids, grants, users, hass, auth = environment(modules)
        await auth.authorize(hass, "alice", "alice", "log_meal")
        for actor, subject, op in [("bob", "alice", "diary_list"), ("jarvis", "alice", "diary_list"),
                                    (None, "alice", "log_meal"), ("unknown", "alice", "diary_list"),
                                    ("alice", "bob", "log_meal"), ("alice", None, "log_meal"),
                                    ("alice", "alice", "unknown")]:
            with pytest.raises(a.AccessDenied):
                await auth.authorize(hass, actor, subject, op)
        grant = a.Grant("jarvis", "alice", "diary:read", datetime.now(timezone.utc)+timedelta(hours=1))
        grants.grants.append(grant)
        await auth.authorize(hass, "jarvis", "alice", "diary_list")
        with pytest.raises(a.AccessDenied):
            await auth.authorize(hass, "jarvis", "alice", "log_meal")
        grants.grants.append(replace(grant, scope="diary:write"))
        await auth.authorize(hass, "jarvis", "alice", "log_meal")
        for invalid in [replace(grant, revoked=True), replace(grant, expires_at=datetime.now(timezone.utc)-timedelta(seconds=1))]:
            grants.grants[:] = [invalid]
            with pytest.raises(a.AccessDenied):
                await auth.authorize(hass, "jarvis", "alice", "diary_list")
        for change in [{"enabled": False}, {"kind": "unknown"}, {"scopes": frozenset()}]:
            original = ids.identities["alice"]
            ids.identities["alice"] = replace(original, **change)
            with pytest.raises(a.AccessDenied):
                await auth.authorize(hass, "alice", "alice", "log_meal")
            ids.identities["alice"] = original
        users["alice"].is_active = False
        with pytest.raises(a.AccessDenied):
            await auth.authorize(hass, "alice", "alice", "diary_list")
        users["alice"].is_active = True
        users["alice"].groups = [NS(id="system-read-only")]
        await auth.authorize(hass, "alice", "alice", "diary_list")
        with pytest.raises(a.AccessDenied):
            await auth.authorize(hass, "alice", "alice", "log_meal")
    asyncio.run(run())


def test_runtime_concurrent_and_close(modules, tmp_path):
    async def run():
        a, ids, grants, users, hass, auth = environment(modules)
        runtime = modules.runtime.Runtime(str(tmp_path/'db'), str(tmp_path))
        await runtime.open()
        runtime.authorizer = auth
        call = NS(data={"subject": "alice"}, context=NS(user_id="alice"))
        def book(db, row):
            db.log_meal(row, 'snack', 'synthetic', 1, 0, 0, 0)
            return threading.get_ident()
        threads = await asyncio.gather(*(runtime.execute(hass, call, "log_meal", book) for _ in range(20)))
        assert len(set(threads)) == 1 and threads[0] != threading.get_ident()
        assert await runtime.worker(lambda: runtime.db.get_daily_totals()["calories"]) == 20
        await runtime.close()
        with pytest.raises(modules.runtime.Unavailable):
            await runtime.execute(hass, call, "log_meal", book)
    asyncio.run(run())


def test_lifecycle_failures_reload(modules, tmp_path):
    spec = importlib.util.spec_from_file_location('hn_unit.integration', ROOT/'custom_components/hanutrition/__init__.py', submodule_search_locations=None)
    integration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(integration)
    async def run():
        calls = []
        hass = NS(data={}, bus=NS(async_listen_once=lambda *args: lambda: None), config=NS(path=lambda name: str(tmp_path/name)),
                  services=NS(async_register=lambda *args: calls.append(args)),
                  config_entries=NS(async_forward_entry_setups=AsyncMock(), async_unload_platforms=AsyncMock(return_value=True)))
        await integration.async_setup(hass, {})
        await integration.async_setup(hass, {})
        assert len(calls) == 3
        assert await integration.async_setup_entry(hass, NS())
        old = hass.data['hanutrition']['runtime']
        assert not await integration.async_setup_entry(hass, NS())
        hass.config_entries.async_unload_platforms.return_value = False
        assert not await integration.async_unload_entry(hass, NS())
        assert old.loaded
        hass.config_entries.async_unload_platforms.return_value = True
        assert await integration.async_unload_entry(hass, NS())
        assert not old.loaded
        hass.config_entries.async_forward_entry_setups.side_effect = ValueError('synthetic')
        with pytest.raises(ValueError):
            await integration.async_setup_entry(hass, NS())
        assert 'runtime' not in hass.data['hanutrition']
        hass.config_entries.async_forward_entry_setups.side_effect = None
        assert await integration.async_setup_entry(hass, NS())
        assert await integration.async_unload_entry(hass, NS())
    asyncio.run(run())


def test_legacy_actions_and_sensor_privacy(modules, tmp_path):
    async def run():
        a, ids, grants, users, hass, auth = environment(modules)
        hass.services = NS(async_call=AsyncMock())
        runtime = modules.runtime.Runtime(str(tmp_path/'db'), str(tmp_path))
        await runtime.open()
        runtime.authorizer = auth
        hass.data = {'hanutrition': {'runtime': runtime}}
        try:
            for name in ['log_meal', 'log_quick', 'add_food']:
                call = NS(data={'subject': 'alice', 'food_name':'reis', 'meal_type':'lunch',
                                'role':'admin', 'confirmed': True}, context=NS(user_id='bob'))
                with pytest.raises(a.AccessDenied):
                    await getattr(modules.services, '_handle_'+name)(hass, call)
            ids.rows.clear()
            call = NS(data={'subject':'alice', 'food_name':'reis'}, context=NS(user_id='alice'))
            with pytest.raises(a.AccessDenied):
                await modules.services._handle_log_quick(hass, call)
            ids.rows['alice'] = 1
            await modules.services._handle_log_quick(hass, call)
            hass.services.async_call.assert_not_awaited()
            entities=[]
            await modules.sensor.async_setup_entry(hass, NS(options={'personal_sensors':True}), entities.extend)
            assert not entities
            def add(values, update):
                assert update is True
                entities.extend(values)
            await modules.sensor.async_setup_entry(hass, NS(options={
                'personal_sensors':True, 'acknowledge_global_visibility':True,
                'sensor_actor':'alice','sensor_subject':'alice'}), add)
            sensor=entities[0]
            await sensor.async_update()
            assert sensor.native_value == 130
            # Properties only use cache: no SQLite call required.
            ids.identities['alice'] = replace(ids.identities['alice'], enabled=False)
            await sensor.async_update()
            assert sensor.native_value is None and not sensor._attr_available
            assert 'state' in modules.sensor.VISIBILITY_WARNING
        finally:
            await runtime.close()
    asyncio.run(run())


def test_payload_roles_rejected_by_schema(modules):
    import voluptuous as vol
    for schema, data in [
        (modules.services.SERVICE_LOG_QUICK_SCHEMA, {'food_name':'reis'}),
        (modules.services.SERVICE_LOG_MEAL_SCHEMA, {'meal_type':'lunch'}),
        (modules.services.SERVICE_ADD_FOOD_SCHEMA, dict(food_name='test',calories=1,protein=1,carbs=1,fat=1)),
    ]:
        with pytest.raises(vol.Invalid):
            schema(data)  # explicit subject mandatory
        with pytest.raises(vol.Invalid):
            schema(dict(data,subject='alice',role='admin'))
