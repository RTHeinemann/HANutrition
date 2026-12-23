import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest


def test_top_up_auto_trust_scopes_restores_missing_scopes(db):
    assert db.auto_provision_human('u1', 'User One') is True
    conn = db.get_connection()
    conn.execute("DELETE FROM identity_scopes WHERE actor_id='u1' AND scope LIKE 'goals:%'")
    conn.commit()
    assert 'goals:read' not in db.identity('u1').scopes

    assert db.top_up_auto_trust_scopes('u1') is True
    assert 'goals:read' in db.identity('u1').scopes
    assert 'goals:write' in db.identity('u1').scopes


def test_top_up_ignores_non_own_lanes(db):
    # Subject bound to a different actor: no top-up.
    foreign = db.create_subject()
    db.configure_identity('owner', 'human', foreign, {'diary:read'})
    conn = db.get_connection()
    conn.execute('INSERT INTO identities VALUES(?,?,?,1)', ('u2', 'human', foreign))
    conn.execute('INSERT INTO identity_scopes VALUES(?,?)', ('u2', 'diary:read'))
    conn.commit()
    assert db.top_up_auto_trust_scopes('u2') is False
    # identity() hides foreign-bound lanes by design; read scopes via SQL.
    scopes = {r[0] for r in conn.execute(
        "SELECT scope FROM identity_scopes WHERE actor_id='u2'")}
    assert scopes == {'diary:read'}
    # Technical identities and unknown actors: no top-up.
    db.configure_identity('agent', 'technical', None, {'diary:read'})
    assert db.top_up_auto_trust_scopes('agent') is False
    assert db.top_up_auto_trust_scopes('unknown') is False


def test_top_up_applies_to_onboarding_bound_lane(db):
    subject = db.create_subject()
    db.configure_identity('u1', 'human', subject, {
        'diary:read', 'diary:write', 'diary:delete',
        'foods:read', 'foods:write', 'grants:manage'})
    assert db.top_up_auto_trust_scopes('u1') is True
    assert 'goals:write' in db.identity('u1').scopes
    assert db.identity('u1').subject == subject


def test_authorize_refreshes_auto_trust_scopes_on_existing_identity(modules, tmp_path):
    async def run():
        rt = modules.runtime.Runtime(str(tmp_path / 'topup.db'), str(tmp_path))
        await rt.open()
        try:
            await rt.worker(rt.db.auto_provision_human, 'u1', 'User One')
            # Simulate a lane provisioned before goals scopes existed.
            await rt.worker(lambda: rt.db.get_connection().execute(
                "DELETE FROM identity_scopes WHERE actor_id='u1' AND scope LIKE 'goals:%'"))
            await rt.worker(lambda: rt.db.get_connection().commit())
            assert 'goals:write' not in (await rt.worker(rt.db.identity, 'u1')).scopes
            users = {'u1': NS(is_active=True, groups=[], name='User One')}
            hass = NS(auth=NS(async_get_user=AsyncMock(side_effect=users.get)),
                      config=NS(time_zone='Europe/Berlin'))
            # The identity exists, so the provisioning hook would not fire;
            # authorize() must top the scopes up additively instead.
            identity = await rt.authorizer.authorize(hass, 'u1', 'u1', 'goals_change')
            assert 'goals:write' in identity.scopes
            assert 'goals:read' in (await rt.worker(rt.db.identity, 'u1')).scopes
        finally:
            await rt.close()
    asyncio.run(run())
