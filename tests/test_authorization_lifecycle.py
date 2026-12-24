import asyncio
import importlib.util
import sqlite3
import threading
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from conftest import ROOT
from test_catalog import portion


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
        hass.config_entries.async_unload_platforms.side_effect = ValueError('synthetic unload failure')
        with pytest.raises(ValueError, match='synthetic unload failure'):
            await integration.async_unload_entry(hass, NS())
        assert hass.data['hanutrition']['runtime'] is old
        assert old.loaded and not old.closed and not old.executor._shutdown
        assert await old.worker(lambda: old.db.get_connection().execute("SELECT 1").fetchone()[0]) == 1
        hass.config_entries.async_unload_platforms.side_effect = None
        hass.config_entries.async_unload_platforms.return_value = True
        assert await integration.async_unload_entry(hass, NS())
        assert not old.loaded and old.closed and old.db._conn is None
        assert old.executor._shutdown and all(not thread.is_alive() for thread in old.executor._threads)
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


def test_water_glasses_sensor(modules, tmp_path):
    async def run():
        from datetime import datetime
        from zoneinfo import ZoneInfo
        a, ids, grants, users, hass, auth = environment(modules)
        hass.config = NS(time_zone='Europe/Berlin')
        runtime = modules.runtime.Runtime(str(tmp_path/'db'), str(tmp_path))
        await runtime.open()
        runtime.authorizer = auth
        hass.data = {'hanutrition': {'runtime': runtime}}
        try:
            # Sensor resolves alice via the seeded legacy subject (legacy_user_id=1).
            subject = await runtime.worker(lambda: runtime.db.get_connection().execute(
                "SELECT id FROM subjects WHERE legacy_user_id=1").fetchone()[0])
            await runtime.worker(runtime.db.configure_identity, 'alice', 'human', subject,
                                 frozenset(a.OPERATIONS.values()))
            water = {'value': 100, 'unit': 'ml', 'definition': 'water_ml', 'status': 'known'}
            food, revision = await runtime.worker(
                lambda: runtime.db.catalog_create(
                    subject, 'Wasser', {'water_ml': dict(water)}, basis=100, unit='ml',
                    portions=[portion('1 Glas', 250, 'ml')]))
            today = datetime.now(ZoneInfo('Europe/Berlin')).date().isoformat()
            def book():
                return runtime.db.diary_write(
                    subject, 'alice', 'create_entry',
                    dict(food_id=food, food_revision=revision, quantity=250, unit='ml',
                         meal_type='snack', local_date=today),
                    'Europe/Berlin')
            await runtime.worker(book)
            entities = []
            def add(values, update):
                assert update is True
                entities.extend(values)
            await modules.sensor.async_setup_entry(hass, NS(options={
                'personal_sensors': True, 'acknowledge_global_visibility': True,
                'sensor_actor': 'alice', 'sensor_subject': 'alice'}), add)
            assert len(entities) == 2
            water_sensor = [e for e in entities if e._attr_unique_id.endswith('_water')][0]
            assert water_sensor.native_value is None and not water_sensor._attr_available
            await water_sensor.async_update()
            assert water_sensor.native_value == 1.0
            assert water_sensor._attr_extra_state_attributes == {
                'water_ml': 250, 'glass_ml': 250, 'entries': 1}
            await runtime.worker(book)
            await water_sensor.async_update()
            assert water_sensor.native_value == 2.0
            assert water_sensor._attr_extra_state_attributes['water_ml'] == 500
            assert water_sensor._attr_extra_state_attributes['entries'] == 2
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


def test_concurrent_distinct_owners_and_denied_requests_never_mix(modules, tmp_path):
    async def run():
        a, ids, grants, users, hass, auth = environment(modules)
        runtime = modules.runtime.Runtime(str(tmp_path/'db'), str(tmp_path))
        await runtime.open()
        hass.data = {'hanutrition': {'runtime': runtime}}
        hass.services = NS(async_call=AsyncMock())
        runtime.authorizer = auth
        try:
            bob_row = await runtime.worker(runtime.db.add_user, 'Synthetic second owner')
            assert bob_row == 2 and ids.rows == {'alice': 1, 'bob': bob_row}
            assert await runtime.worker(runtime.db.get_user_by_id, 1) is not None
            assert await runtime.worker(runtime.db.get_user_by_id, bob_row) is not None
            grants.grants.append(a.Grant('jarvis', 'alice', 'diary:read',
                                        datetime.now(timezone.utc)+timedelta(hours=1)))
            start = asyncio.Event()

            async def submit(actor, subject, calories, protein, denied=False):
                await start.wait()
                call = NS(data={'subject': subject, 'meal_type': 'snack',
                                'food_name': 'Synthetic concurrent manual entry',
                                'calories': calories, 'protein': protein,
                                'carbs': 0, 'fat': 0, 'quantity': 1, 'serving_g': 100},
                          context=NS(user_id=actor))
                if denied:
                    with pytest.raises(a.AccessDenied):
                        await modules.services._handle_log_meal(hass, call)
                    return 'denied'
                await modules.services._handle_log_meal(hass, call)
                return subject

            requests = []
            for _ in range(17):
                requests.extend([asyncio.create_task(submit('alice', 'alice', 7, 2)),
                                 asyncio.create_task(submit('jarvis', 'alice', 9000, 9000, True)),
                                 asyncio.create_task(submit('bob', 'alice', 8000, 8000, True))])
            for _ in range(13):
                requests.extend([asyncio.create_task(submit('bob', 'bob', 11, 3)),
                                 asyncio.create_task(submit('alice', 'bob', 7000, 7000, True)),
                                 asyncio.create_task(submit('jarvis', 'bob', 6000, 6000, True))])
            start.set()
            results = await asyncio.gather(*requests)
            assert results.count('alice') == 17
            assert results.count('bob') == 13
            assert results.count('denied') == 60

            def per_owner():
                return [tuple(row) for row in runtime.db.get_connection().execute(
                    "SELECT m.user_id, COUNT(*), SUM(e.calories), SUM(e.protein) "
                    "FROM meals m JOIN food_entries e ON e.meal_id=m.id "
                    "GROUP BY m.user_id ORDER BY m.user_id")]
            # Direct owner-filtered SQLite evidence, never get_active_user_id/totals.
            assert await runtime.worker(per_owner) == [(1, 17, 119, 34), (2, 13, 143, 39)]
            def snapshot_actors():
                return [tuple(row) for row in runtime.db.get_connection().execute(
                    "SELECT s.legacy_user_id,r.actor_id,COUNT(*) FROM diary_entry_revisions r "
                    "JOIN diary_entries e ON e.id=r.entry_id JOIN subjects s ON s.id=e.subject_id "
                    "GROUP BY s.legacy_user_id,r.actor_id ORDER BY s.legacy_user_id")]
            assert await runtime.worker(snapshot_actors) == [(1, 'alice', 17), (2, 'bob', 13)]
            hass.services.async_call.assert_not_awaited()
        finally:
            await runtime.close()
    asyncio.run(run())


def test_loaded_booking_uses_authenticated_bob_row_and_requires_mapping(modules, tmp_path):
    async def run():
        a, ids, grants, users, hass, auth = environment(modules)
        runtime = modules.runtime.Runtime(str(tmp_path/'db'), str(tmp_path))
        await runtime.open()
        runtime.authorizer = auth
        hass.data = {'hanutrition': {'runtime': runtime}}
        hass.services = NS(async_call=AsyncMock())
        try:
            bob_row = await runtime.worker(runtime.db.add_user, 'Bob display name is not identity')
            assert bob_row == 2
            ids.rows['bob'] = bob_row
            call = NS(data={'subject': 'bob', 'food_name': 'reis', 'quantity': 2},
                      context=NS(user_id='bob'))
            await modules.services._handle_log_quick(hass, call)
            del ids.rows['bob']
            with pytest.raises(a.AccessDenied):
                await modules.services._handle_log_quick(hass, call)
            ids.rows['bob'] = 9999  # Mapping to a missing person must not create data.
            with pytest.raises(a.AccessDenied):
                await modules.services._handle_log_quick(hass, call)
            def rows():
                return [tuple(row) for row in runtime.db.get_connection().execute(
                    "SELECT m.user_id, COUNT(*), SUM(e.calories) FROM meals m "
                    "JOIN food_entries e ON e.meal_id=m.id GROUP BY m.user_id")]
            assert await runtime.worker(rows) == [(bob_row, 1, 260)]
            hass.services.async_call.assert_not_awaited()
        finally:
            await runtime.close()
    asyncio.run(run())


def test_setup_database_initialize_failure_closes_resources_and_allows_retry(modules, tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('hn_unit.integration',
        ROOT/'custom_components/hanutrition/__init__.py', submodule_search_locations=None)
    integration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(integration)
    created = []

    def record_runtime(*args):
        runtime = modules.runtime.Runtime(*args)
        created.append(runtime)
        return runtime

    monkeypatch.setattr(integration, 'Runtime', record_runtime)

    async def run():
        directory = tmp_path/'hanutrition'
        directory.mkdir()
        path = directory/'hanutrition.db'
        # Real SQLite initialize failure after connection creation, not a mocked error.
        path.write_bytes(b'Not a SQLite database; synthetic corrupt test input.\n' * 20)
        hass = NS(data={}, bus=NS(async_listen_once=lambda *args: lambda: None),
                  config=NS(path=lambda name: str(tmp_path/name)),
                  services=NS(async_register=lambda *args: None),
                  config_entries=NS(async_forward_entry_setups=AsyncMock(),
                                    async_unload_platforms=AsyncMock(return_value=True)))
        await integration.async_setup(hass, {})
        with pytest.raises(sqlite3.DatabaseError):
            await integration.async_setup_entry(hass, NS())
        assert 'runtime' not in hass.data['hanutrition']
        failed = created[0]
        assert not failed.loaded and failed.db._conn is None
        assert failed.executor._shutdown
        assert all(not thread.is_alive() for thread in failed.executor._threads)
        hass.config_entries.async_forward_entry_setups.assert_not_awaited()
        hass.config_entries.async_unload_platforms.assert_not_awaited()
        path.unlink()  # Remove only this test's synthetic corrupt input for retry.
        try:
            assert await integration.async_setup_entry(hass, NS())
            assert hass.data['hanutrition']['runtime'] is created[1]
            assert created[1].loaded
        finally:
            await integration.async_unload_entry(hass, NS())
        assert created[1].db._conn is None and created[1].executor._shutdown
    asyncio.run(run())


def test_loaded_unknown_quick_food_is_explicit_error_and_never_success(modules,tmp_path):
    from homeassistant.exceptions import HomeAssistantError
    async def run():
        a, ids, grants, users, hass, auth=environment(modules)
        r=modules.runtime.Runtime(str(tmp_path/'db'),str(tmp_path))
        await r.open()
        r.authorizer=auth
        hass.data={'hanutrition':{'runtime':r}}
        hass.services=NS(async_call=AsyncMock())
        try:
            call=NS(data={'subject':'alice','food_name':'synthetic unknown food'},context=NS(user_id='alice'))
            with pytest.raises(HomeAssistantError,match='^HANutrition: food_not_found$'):
                await modules.services._handle_log_quick(hass,call)
            assert await r.worker(lambda:r.db.get_connection().execute('SELECT COUNT(*) FROM meals').fetchone()[0])==0
            assert await r.worker(lambda:r.db.get_connection().execute('SELECT COUNT(*) FROM diary_entries').fetchone()[0])==0
            hass.services.async_call.assert_not_awaited()
        finally:
            await r.close()
    asyncio.run(run())
