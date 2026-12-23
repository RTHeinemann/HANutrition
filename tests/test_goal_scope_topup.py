def test_auto_provision_tops_up_missing_scopes_on_own_lane(db):
    # Simulate an identity provisioned before goals:read/goals:write existed.
    assert db.auto_provision_human('u1', 'User One') is True
    conn = db.get_connection()
    conn.execute("DELETE FROM identity_scopes WHERE actor_id='u1' AND scope LIKE 'goals:%'")
    conn.commit()
    assert 'goals:read' not in db.identity('u1').scopes

    assert db.auto_provision_human('u1', 'User One') is False
    scopes = db.identity('u1').scopes
    assert 'goals:read' in scopes
    assert 'goals:write' in scopes
    # No rebind: still exactly one bound lane for the actor.
    row = conn.execute(
        "SELECT COUNT(*) FROM subjects WHERE ha_user_id='u1' AND status='bound'").fetchone()
    assert row[0] == 1


def test_auto_provision_tops_up_onboarding_bound_lane(db):
    # Onboarding shapes: random subject id, bound via subjects.ha_user_id.
    subject = db.create_subject()
    db.configure_identity('u1', 'human', subject, {
        'diary:read', 'diary:write', 'diary:delete',
        'foods:read', 'foods:write', 'grants:manage'})
    assert 'goals:write' not in db.identity('u1').scopes
    assert db.auto_provision_human('u1', 'User One') is False
    assert 'goals:read' in db.identity('u1').scopes
    assert 'goals:write' in db.identity('u1').scopes
    # The explicit binding (subject id != actor) is untouched.
    assert db.identity('u1').subject == subject


def test_auto_provision_never_touches_foreign_or_technical_identities(db):
    # Human identity whose lane is bound to a DIFFERENT actor: no top-up.
    foreign = db.create_subject()
    db.configure_identity('owner', 'human', foreign, {'diary:read'})
    conn = db.get_connection()
    conn.execute('INSERT INTO identities VALUES(?,?,?,1)', ('u2', 'human', foreign))
    conn.execute('INSERT INTO identity_scopes VALUES(?,?)', ('u2', 'diary:read'))
    conn.commit()
    assert db.auto_provision_human('u2', 'User Two') is False
    # identity() hides foreign-bound lanes by design; read scopes via SQL.
    scopes = {r[0] for r in conn.execute(
        "SELECT scope FROM identity_scopes WHERE actor_id='u2'")}
    assert scopes == {'diary:read'}
    # Technical identities are never topped up.
    db.configure_identity('agent', 'technical', None, {'diary:read'})
    assert db.auto_provision_human('agent', 'Agent') is False
    assert db.identity('agent').scopes == {'diary:read'}
