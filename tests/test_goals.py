import pytest


def owner(db, actor='alice'):
    s = db.create_subject()
    db.configure_identity(actor, 'human', s, {
        'diary:read', 'diary:write', 'diary:delete',
        'foods:read', 'foods:write', 'grants:manage',
        'goals:read', 'goals:write',
    })
    return s


def set_goal(db, subject, actor='alice', valid_from='2026-12-23', **kw):
    return db.goal_set(subject, actor, valid_from, kw.pop('values'), **kw)


def test_goal_set_get_list(db):
    s = owner(db)
    created = set_goal(db, s, values={
        'energy_kcal': {'mode': 'range', 'minimum': 1800, 'maximum': 2200},
        'protein': {'mode': 'minimum', 'minimum': 120},
        'fat': {'mode': 'maximum', 'maximum': 80},
        'carbohydrate_available': {'mode': 'target', 'minimum': 200},
    }, reason='Abnahmephase')
    assert created['valid_from'] == '2026-12-23'
    assert created['valid_until'] is None
    assert created['values']['energy_kcal'] == {'mode': 'range', 'minimum': 1800.0, 'maximum': 2200.0, 'unit': 'kcal'}
    assert created['values']['protein'] == {'mode': 'minimum', 'minimum': 120.0, 'maximum': None, 'unit': 'g'}
    assert created['values']['carbohydrate_available']['mode'] == 'target'

    got = db.goal_get(s, '2026-12-25')
    assert got['goal']['goal_revision_id'] == created['goal_revision_id']
    assert db.goal_get(s, '2026-12-22')['goal'] is None

    listed = db.goal_list(s)['goals']
    assert len(listed) == 1 and listed[0]['reason'] == 'Abnahmephase'


def test_goal_valid_until_exclusive(db):
    s = owner(db)
    set_goal(db, s, valid_from='2026-12-01', valid_until='2026-12-15',
             values={'energy_kcal': {'mode': 'target', 'minimum': 2000}})
    assert db.goal_get(s, '2026-12-14')['goal'] is not None
    assert db.goal_get(s, '2026-12-15')['goal'] is None
    # Nachfolger ab valid_until darf direkt anschließen (kein Overlap).
    set_goal(db, s, valid_from='2026-12-15',
             values={'energy_kcal': {'mode': 'target', 'minimum': 2100}})
    assert db.goal_get(s, '2026-12-15')['goal']['values']['energy_kcal']['minimum'] == 2100.0


def test_goal_overlap_conflict(db):
    s = owner(db)
    set_goal(db, s, values={'protein': {'mode': 'minimum', 'minimum': 100}})
    with pytest.raises(ValueError, match='conflict'):
        set_goal(db, s, valid_from='2027-01-01',
                 values={'protein': {'mode': 'minimum', 'minimum': 110}})


def test_goal_validation(db):
    s = owner(db)
    with pytest.raises(ValueError):
        set_goal(db, s, values={'unknown_metric': {'mode': 'target', 'minimum': 1}})
    with pytest.raises(ValueError):
        set_goal(db, s, values={'protein': {'mode': 'minimum'}})  # kein minimum
    with pytest.raises(ValueError):
        set_goal(db, s, values={'protein': {'mode': 'maximum', 'maximum': 50, 'minimum': 60}})
    with pytest.raises(ValueError):
        set_goal(db, s, values={'protein': {'mode': 'range', 'minimum': 60, 'maximum': 50}})
    with pytest.raises(ValueError):
        set_goal(db, s, values={'protein': {'mode': 'target', 'minimum': 50, 'maximum': 60}})
    with pytest.raises(ValueError):
        set_goal(db, s, valid_from='2026-12-23', valid_until='2026-12-23',
                 values={'protein': {'mode': 'target', 'minimum': 50}})
    with pytest.raises(ValueError):
        set_goal(db, s, valid_from='23.12.2026',
                 values={'protein': {'mode': 'target', 'minimum': 50}})
