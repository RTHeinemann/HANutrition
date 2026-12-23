"""HAGym-parity auto-trust: first trusted contact provisions the caller's own lane.

Every active, non-read-only, non-system HA user gets exactly one deterministic
diary lane (subject = HA user id) on first write; foreign diaries stay grant-
protected and the P1.2 add_food lock only lifts under auto-trust.
"""
import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest


def make_hass(users):
    return NS(auth=NS(async_get_user=AsyncMock(side_effect=users.get)),
              config=NS(time_zone='Europe/Berlin'))


def call_for(user_id, data):
    return NS(data=data, context=NS(user_id=user_id))


async def fetchall(rt, sql, args=()):
    # The SQLite connection is thread-confined; every read goes through the
    # runtime's serialized worker, exactly like production code paths.
    # Rows are normalized to plain tuples so tests can compare shapes.
    rows = await rt.worker(
        lambda: [tuple(row) for row in rt.db.get_connection().execute(sql, args)])
    return rows


async def lane(rt, actor):
    return await fetchall(rt, "SELECT id, ha_user_id, status FROM subjects WHERE id=?", (actor,))


async def identities_of(rt, actor):
    return await fetchall(rt, "SELECT actor_id, kind, subject_id, enabled FROM identities WHERE actor_id=?", (actor,))


async def scopes_of(rt, actor):
    rows = await fetchall(rt, "SELECT scope FROM identity_scopes WHERE actor_id=?", (actor,))
    return {r[0] for r in rows}


async def audit_count(rt):
    rows = await fetchall(rt, "SELECT COUNT(*) FROM audit_events WHERE operation='identity:auto_trust'")
    return rows[0][0]


MEAL = {'subject': 'u1', 'meal_type': 'lunch', 'food_name': 'reis',
        'calories': 130, 'protein': 2.7, 'carbs': 28, 'fat': 0.3}


def test_first_write_provisions_own_lane(modules, tmp_path):
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'auto.db'), str(tmp_path))
        await rt.open()
        users = {'u1': NS(is_active=True, groups=[], name='User One')}
        hass = make_hass(users)
        hass.data = {'hanutrition': {'runtime': rt}}
        try:
            await modules.services._handle_log_meal(hass, call_for('u1', MEAL))
            assert await lane(rt, 'u1') == [('u1', 'u1', 'bound')]
            assert await identities_of(rt, 'u1') == [('u1', 'human', 'u1', 1)]
            assert await scopes_of(rt, 'u1') == set(modules.authorization.AUTO_TRUST_HUMAN_SCOPES)
            assert await audit_count(rt) == 1
            # The meal landed in the caller's own legacy lane.
            assert (await fetchall(rt, "SELECT COUNT(*) FROM food_entries"))[0][0] == 1
            assert (await fetchall(rt, "SELECT COUNT(*) FROM users WHERE name='User One'"))[0][0] == 1
        finally:
            await rt.close()
    asyncio.run(run())


def test_provisioning_is_idempotent_and_never_rebinds(modules, tmp_path):
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'idem.db'), str(tmp_path))
        await rt.open()
        users = {'u1': NS(is_active=True, groups=[], name='User One')}
        hass = make_hass(users)
        hass.data = {'hanutrition': {'runtime': rt}}
        try:
            for _ in range(3):
                await modules.services._handle_log_meal(hass, call_for('u1', MEAL))
            assert len(await lane(rt, 'u1')) == 1
            assert len(await identities_of(rt, 'u1')) == 1
            assert await audit_count(rt) == 1
            # A pre-existing custom identity is never overwritten by auto-trust.
            created = await rt.worker(rt.db.create_subject)
            await rt.worker(rt.db.configure_identity, 'u2', 'human', created, {'diary:read'})
            before = await identities_of(rt, 'u2')
            assert await rt.worker(rt.db.auto_provision_human, 'u2', 'User Two') is False
            assert await identities_of(rt, 'u2') == before
            assert await scopes_of(rt, 'u2') == {'diary:read'}
            assert await lane(rt, 'u2') == []
        finally:
            await rt.close()
    asyncio.run(run())


def test_foreign_diary_stays_grant_protected(modules, tmp_path):
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'foreign.db'), str(tmp_path))
        await rt.open()
        users = {'u1': NS(is_active=True, groups=[], name='User One'),
                 'u2': NS(is_active=True, groups=[], name='User Two')}
        hass = make_hass(users)
        hass.data = {'hanutrition': {'runtime': rt}}
        try:
            await modules.services._handle_log_meal(hass, call_for('u1', MEAL))
            # u1 writes into u2's diary: no identity, no grant -> forbidden, no lane.
            with pytest.raises(modules.authorization.AccessDenied):
                await modules.services._handle_log_meal(
                    hass, call_for('u1', {**MEAL, 'subject': 'u2'}))
            assert await lane(rt, 'u2') == []
            assert await identities_of(rt, 'u2') == []
            assert await audit_count(rt) == 1  # only u1's own lane was created
        finally:
            await rt.close()
    asyncio.run(run())


@pytest.mark.parametrize('groups', [[NS(id='system-read-only')], []])
def test_inactive_and_readonly_users_are_not_trusted(modules, tmp_path, groups):
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'ineligible.db'), str(tmp_path))
        await rt.open()
        users = {'u1': NS(is_active=False, groups=groups, name='User One')}
        hass = make_hass(users)
        hass.data = {'hanutrition': {'runtime': rt}}
        try:
            with pytest.raises(modules.authorization.AccessDenied):
                await modules.services._handle_log_meal(hass, call_for('u1', MEAL))
            assert await lane(rt, 'u1') == []
            assert await identities_of(rt, 'u1') == []
            assert await audit_count(rt) == 0
        finally:
            await rt.close()
    asyncio.run(run())


def test_unknown_actor_is_denied_without_provisioning(modules, tmp_path):
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'unknown.db'), str(tmp_path))
        await rt.open()
        hass = make_hass({})
        hass.data = {'hanutrition': {'runtime': rt}}
        try:
            with pytest.raises(modules.authorization.AccessDenied):
                await modules.services._handle_log_meal(hass, call_for('ghost', MEAL))
            assert await identities_of(rt, 'ghost') == []
            assert await audit_count(rt) == 0
        finally:
            await rt.close()
    asyncio.run(run())


def test_add_food_unlocked_under_auto_trust_locked_without_it(modules, tmp_path):
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'food.db'), str(tmp_path))
        await rt.open()
        users = {'u1': NS(is_active=True, groups=[], name='User One')}
        hass = make_hass(users)
        hass.data = {'hanutrition': {'runtime': rt}}
        try:
            # Without auto-trust the P1.2 lock stays.
            strict = modules.authorization.Authorizer(
                modules.authorization.MemoryIdentities(), modules.authorization.MemoryGrants())
            rt.authorizer = strict
            with pytest.raises(modules.authorization.AccessDenied):
                await modules.services._handle_add_food(
                    hass, call_for('u1', {'subject': 'u1', 'food_name': 'Eigenbau',
                                          'calories': 10, 'protein': 1, 'carbs': 2, 'fat': 0}))
            assert await fetchall(rt, "SELECT COUNT(*) FROM food_db WHERE name='eigenbau'") == [(0,)]
            # Under auto-trust the shared persistent catalog grows.
            rt.authorizer = modules.authorization.Authorizer(
                modules.authorization.PersistentIdentities(rt),
                modules.authorization.PersistentGrants(rt),
                auto_trust=rt._auto_trust_identity)
            await modules.services._handle_add_food(
                hass, call_for('u1', {'subject': 'u1', 'food_name': 'Eigenbau',
                                      'calories': 10, 'protein': 1, 'carbs': 2, 'fat': 0}))
            # Re-adding updates in place (ON CONFLICT), never duplicates.
            await modules.services._handle_add_food(
                hass, call_for('u1', {'subject': 'u1', 'food_name': 'Eigenbau',
                                      'calories': 20, 'protein': 1, 'carbs': 2, 'fat': 0}))
            found = await fetchall(rt, "SELECT calories FROM food_db WHERE name='eigenbau'")
            assert found == [(20.0,)]
        finally:
            await rt.close()
    asyncio.run(run())


def test_explicit_binding_wins_over_auto_lane(modules, tmp_path):
    """configure_identity after auto-trust: the explicit binding wins and the
    provisional auto lane is released (no UNIQUE ha_user_id violation)."""
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'rebind.db'), str(tmp_path))
        await rt.open()
        users = {'u1': NS(is_active=True, groups=[], name='User One')}
        hass = make_hass(users)
        hass.data = {'hanutrition': {'runtime': rt}}
        try:
            # First trusted contact creates the deterministic auto lane.
            await modules.services._handle_log_meal(hass, call_for('u1', MEAL))
            assert await lane(rt, 'u1') == [('u1', 'u1', 'bound')]
            # Admin onboards u1 onto an explicit subject: must not collide.
            explicit = await rt.worker(rt.db.create_subject)
            await rt.worker(rt.db.configure_identity, 'u1', 'human', explicit,
                           {'diary:read', 'diary:write'})
            assert await identities_of(rt, 'u1') == [('u1', 'human', explicit, 1)]
            # The auto lane was released; the explicit binding is authoritative.
            released = await fetchall(rt, "SELECT ha_user_id, status FROM subjects WHERE id='u1'")
            assert released == [(None, 'legacy_unbound')]
            # Writes now land in the explicit subject's lane.
            await modules.services._handle_log_meal(
                hass, call_for('u1', {**MEAL, 'subject': explicit}))
            assert (await fetchall(rt, "SELECT COUNT(*) FROM food_entries"))[0][0] == 2
        finally:
            await rt.close()
    asyncio.run(run())


def test_non_auto_identity_still_requires_reviewed_migration(modules, tmp_path):
    """The old guard stays: an explicit human identity (subject != actor) may
    not be rebound, and technical identities never may."""
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'guard.db'), str(tmp_path))
        await rt.open()
        try:
            first = await rt.worker(rt.db.create_subject)
            second = await rt.worker(rt.db.create_subject)
            await rt.worker(rt.db.configure_identity, 'u1', 'human', first, {'diary:read'})
            with pytest.raises(ValueError, match='reviewed migration'):
                await rt.worker(rt.db.configure_identity, 'u1', 'human', second, {'diary:read'})
            # Failed rebinding rolled back: the first binding survives.
            assert await identities_of(rt, 'u1') == [('u1', 'human', first, 1)]
            await rt.worker(rt.db.configure_identity, 'tech1', 'technical', None, {'diary:read'})
            # A fresh unowned subject lets the call reach the identity guard:
            # technical identities may never be rebound.
            third = await rt.worker(rt.db.create_subject)
            with pytest.raises(ValueError, match='reviewed migration'):
                await rt.worker(rt.db.configure_identity, 'tech1', 'human', third, {'diary:read'})
            # Binding a subject another human already owns stays blocked too.
            with pytest.raises(ValueError, match='binding conflict'):
                await rt.worker(rt.db.configure_identity, 'tech1', 'human', first, {'diary:read'})
        finally:
            await rt.close()
    asyncio.run(run())


def test_capabilities_provisions_on_first_contact(modules, tmp_path):
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'caps.db'), str(tmp_path))
        await rt.open()
        users = {'u1': NS(is_active=True, groups=[], name='User One')}
        hass = make_hass(users)
        try:
            result = await rt.application.execute(hass, NS(user_id='u1'), None, 'capabilities')
            assert 'data' in result, result
            assert result['data']['subject'] == 'u1'
            # capabilities reports scopes that v1 operations actually map to;
            # grants:manage has no operation mapping, so it never appears here.
            assert set(result['data']['scopes']) == set(modules.authorization.AUTO_TRUST_HUMAN_SCOPES) - {'grants:manage'}
            assert 'goals_change' not in result['data']['operations']
            assert await lane(rt, 'u1') == [('u1', 'u1', 'bound')]
            # Unknown actors still get a non-disclosing error, no lane.
            result = await rt.application.execute(hass, NS(user_id='ghost'), None, 'capabilities')
            assert result['error']['code'] == 'forbidden'
            assert await lane(rt, 'ghost') == []
        finally:
            await rt.close()
    asyncio.run(run())

def test_capabilities_system_generated_actor_metadata_only(modules, tmp_path):
    """LIVE: ha-mcp's system-generated machine account gets the same
    metadata-only capabilities response as the None context, and no
    identity or lane is created for it."""
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'caps_sysgen.db'), str(tmp_path))
        await rt.open()
        users = {'mcp1': NS(is_active=True, groups=[], name='ha-mcp', system_generated=True)}
        hass = make_hass(users)
        try:
            result = await rt.application.execute(hass, NS(user_id='mcp1'), None, 'capabilities')
            assert 'data' in result, result
            assert set(result['data']) == {'supported_operations'}
            assert 'subject' not in result['data'] and 'scopes' not in result['data']
            assert await identities_of(rt, 'mcp1') == []
            assert await lane(rt, 'mcp1') == []
        finally:
            await rt.close()
    asyncio.run(run())


def test_system_generated_actor_v1_create_food_and_diary_entry(modules, tmp_path):
    """LIVE path: ha-mcp's system-generated account books via WS v1
    operations (foods/create + diary/create_entry). The inner
    authorized() recheck must mirror the system branch of authorize()."""
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'v1_sysgen.db'), str(tmp_path))
        await rt.open()
        users = {
            'u1': NS(is_active=True, groups=[], name='User One'),
            'mcp1': NS(is_active=True, groups=[], name='ha-mcp', system_generated=True),
        }
        hass = make_hass(users)
        hass.data = {'hanutrition': {'runtime': rt}}
        nutrients = {
            'energy_kcal': {'value': 241, 'status': 'known', 'unit': 'kcal', 'definition': 'energy_kcal'},
            'protein': {'value': 7.7, 'status': 'known', 'unit': 'g', 'definition': 'protein'},
            'fat': {'value': 4.9, 'status': 'known', 'unit': 'g', 'definition': 'fat'},
            'carbohydrate_available': {'value': 38, 'status': 'known', 'unit': 'g', 'definition': 'carbohydrate_available'},
            'carbohydrate_total': {'value': 38, 'status': 'known', 'unit': 'g', 'definition': 'carbohydrate_total'},
        }
        try:
            # Lane exists (human first contact).
            await modules.services._handle_log_meal(hass, call_for('u1', MEAL))
            created = await rt.application.execute(
                hass, NS(user_id='mcp1'), 'u1', 'foods/create',
                name='Malzmehl-Kornbrot', basis=100, unit='g', nutrients=nutrients,
                idempotency_key='v1-brot')
            assert 'data' in created, created
            food_id, revision_id = created['data']
            entry = await rt.application.execute(
                hass, NS(user_id='mcp1'), 'u1', 'diary/create_entry',
                food_id=food_id, food_revision=revision_id, quantity=112, unit='g',
                local_date='2026-12-23', meal_type='breakfast',
                idempotency_key='v1-entry-brot')
            assert 'data' in entry, entry
            assert entry['data']['entry_id']
            # No identity/lane was created for the machine account.
            assert await identities_of(rt, 'mcp1') == []
            assert await lane(rt, 'mcp1') == []
            # Reads stay identity-bound for system callers.
            result = await rt.application.execute(hass, NS(user_id='mcp1'), 'u1', 'diary/day_summary', local_date='2026-12-23')
            assert result['error']['code'] == 'forbidden'
            # Unknown subject: rejected by the catalog's bound-subject check
            # (no lane is created); not_found, not a silent success.
            result = await rt.application.execute(
                hass, NS(user_id='mcp1'), 'nope', 'foods/create',
                name='X', basis=100, unit='g', nutrients=nutrients, idempotency_key='v1-nope')
            assert result['error']['code'] == 'not_found'
        finally:
            await rt.close()
    asyncio.run(run())


def test_system_context_writes_with_explicit_subject(modules, tmp_path):
    """ha-mcp/automations call services with context.user_id=None (system
    context). HAGym parity: write operations with an explicit subject work
    against an already-provisioned lane, without creating any identity."""
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'sys.db'), str(tmp_path))
        await rt.open()
        users = {'u1': NS(is_active=True, groups=[], name='User One')}
        hass = make_hass(users)
        hass.data = {'hanutrition': {'runtime': rt}}
        try:
            # Lane exists (human first contact).
            await modules.services._handle_log_meal(hass, call_for('u1', MEAL))
            # System call writes into the explicit subject.
            await modules.services._handle_log_meal(hass, call_for(None, {**MEAL, 'food_name': 'brot'}))
            await modules.services._handle_add_food(
                hass, call_for(None, {'subject': 'u1', 'food_name': 'Systembrot',
                                      'calories': 10, 'protein': 1, 'carbs': 2, 'fat': 0}))
            assert (await fetchall(rt, "SELECT COUNT(*) FROM food_entries"))[0][0] == 2
            assert await fetchall(rt, "SELECT calories FROM food_db WHERE name='systembrot'") == [(10.0,)]
            # No identity/lane was created for the system caller.
            assert await audit_count(rt) == 1
            assert await identities_of(rt, 'u1') == [('u1', 'human', 'u1', 1)]
        finally:
            await rt.close()
    asyncio.run(run())


def test_system_context_unknown_subject_and_reads_denied(modules, tmp_path):
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'sysdeny.db'), str(tmp_path))
        await rt.open()
        hass = make_hass({})
        hass.data = {'hanutrition': {'runtime': rt}}
        try:
            # Unknown subject: Gate B requires the user row to exist.
            with pytest.raises(modules.authorization.AccessDenied):
                await modules.services._handle_log_meal(hass, call_for(None, {**MEAL, 'subject': 'nope'}))
            # Reads stay identity-bound for system calls.
            result = await rt.application.execute(hass, NS(user_id=None), 'u1', 'diary/list')
            assert result['error']['code'] == 'forbidden'
        finally:
            await rt.close()
    asyncio.run(run())


def test_system_generated_actor_writes_with_explicit_subject(modules, tmp_path):
    """LIVE: ha-mcp authenticates as its own system-generated machine
    account instead of context.user_id=None. Writes with an explicit
    subject must work exactly like the None context, without creating
    any identity for the machine account."""
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'sysgen.db'), str(tmp_path))
        await rt.open()
        users = {
            'u1': NS(is_active=True, groups=[], name='User One'),
            'mcp1': NS(is_active=True, groups=[], name='ha-mcp', system_generated=True),
        }
        hass = make_hass(users)
        hass.data = {'hanutrition': {'runtime': rt}}
        try:
            await modules.services._handle_log_meal(hass, call_for('u1', MEAL))
            await modules.services._handle_log_meal(hass, call_for('mcp1', {**MEAL, 'food_name': 'mcpbrot'}))
            await modules.services._handle_add_food(
                hass, call_for('mcp1', {'subject': 'u1', 'food_name': 'MCPbrot',
                                        'calories': 10, 'protein': 1, 'carbs': 2, 'fat': 0}))
            assert (await fetchall(rt, "SELECT COUNT(*) FROM food_entries"))[0][0] == 2
            assert await fetchall(rt, "SELECT calories FROM food_db WHERE name='mcpbrot'") == [(10.0,)]
            # No identity/lane was created for the machine account.
            assert await identities_of(rt, 'mcp1') == []
            assert await lane(rt, 'mcp1') == []
            assert await audit_count(rt) == 1
        finally:
            await rt.close()
    asyncio.run(run())


def test_system_generated_actor_reads_and_unknown_subject_denied(modules, tmp_path):
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'sysgendeny.db'), str(tmp_path))
        await rt.open()
        users = {'mcp1': NS(is_active=True, groups=[], name='ha-mcp', system_generated=True)}
        hass = make_hass(users)
        hass.data = {'hanutrition': {'runtime': rt}}
        try:
            with pytest.raises(modules.authorization.AccessDenied):
                await modules.services._handle_log_meal(hass, call_for('mcp1', {**MEAL, 'subject': 'nope'}))
            result = await rt.application.execute(hass, NS(user_id='mcp1'), 'u1', 'diary/list')
            assert result['error']['code'] == 'forbidden'
        finally:
            await rt.close()
    asyncio.run(run())


def test_system_context_denied_without_auto_trust(modules, tmp_path):
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'sysstrict.db'), str(tmp_path))
        await rt.open()
        users = {'u1': NS(is_active=True, groups=[], name='User One')}
        hass = make_hass(users)
        hass.data = {'hanutrition': {'runtime': rt}}
        try:
            # Lane exists, but a strict Authorizer (no auto-trust) also
            # denies system-context calls.
            await modules.services._handle_log_meal(hass, call_for('u1', MEAL))
            rt.authorizer = modules.authorization.Authorizer(
                modules.authorization.MemoryIdentities(), modules.authorization.MemoryGrants())
            with pytest.raises(modules.authorization.AccessDenied):
                await modules.services._handle_log_meal(hass, call_for(None, MEAL))
            with pytest.raises(modules.authorization.AccessDenied):
                await modules.services._handle_add_food(
                    hass, call_for(None, {'subject': 'u1', 'food_name': 'X',
                                          'calories': 1, 'protein': 1, 'carbs': 1, 'fat': 1}))
        finally:
            await rt.close()
    asyncio.run(run())
