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


def test_auto_provision_never_touches_custom_identity_scopes(db):
    subject = db.create_subject()
    db.configure_identity('u2', 'human', subject, {'diary:read'})
    assert db.auto_provision_human('u2', 'User Two') is False
    assert db.identity('u2').scopes == {'diary:read'}
