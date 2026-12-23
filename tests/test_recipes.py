import pytest


def n(value, code='protein', status='known'):
    return dict(value=value, unit='kcal' if code=='energy_kcal' else 'g', definition=code, status=status)


def owner(db, actor='alice'):
    s=db.create_subject()
    db.configure_identity(actor,'human',s,{'diary:read','diary:write','diary:delete','foods:read','foods:write','grants:manage'})
    return s


def make_food(db, subject, name, values, basis=100, unit='g'):
    return db.catalog_create(subject, name, {k: n(v, k) for k, v in values.items()}, basis=basis, unit=unit)


def test_recipe_create_get_list_totals(db):
    s=owner(db)
    brot,_=make_food(db, s, 'Brot', {'energy_kcal':241,'protein':7.7,'fat':4.9,'carbohydrate_available':38})
    butter,_=make_food(db, s, 'Butter', {'energy_kcal':750,'protein':0.9,'fat':82,'carbohydrate_available':0.1})
    recipe=db.recipe_create(s, 'Frühstücks-Teller', 2, [
        {'food_id': brot, 'quantity': 112},
        {'food_id': butter, 'quantity': 10},
    ])
    assert recipe['name']=='Frühstücks-Teller' and recipe['servings']==2
    assert len(recipe['components'])==2
    # Gesamt: Brot 112 g -> 269.92 kcal, Butter 10 g -> 75 kcal
    assert float(recipe['totals']['energy_kcal'])==pytest.approx(344.92, abs=0.01)
    assert float(recipe['totals_per_serving']['energy_kcal'])==pytest.approx(172.46, abs=0.01)
    assert float(recipe['totals']['protein'])==pytest.approx(8.624+0.09, abs=0.001)
    listed=db.recipe_list(s)['recipes']
    assert [r['name'] for r in listed]==['Frühstücks-Teller']
    fetched=db.recipe_get(s, recipe['recipe_id'])
    assert fetched['components'][0]['food_id']==brot


def test_recipe_update_and_delete(db):
    s=owner(db)
    brot,_=make_food(db, s, 'Brot', {'energy_kcal':241,'protein':7.7})
    recipe=db.recipe_create(s, 'Alt', 1, [{'food_id': brot, 'quantity': 50}])
    updated=db.recipe_update(s, recipe['recipe_id'], 'Neu', 3, [{'food_id': brot, 'quantity': 60}])
    assert updated['name']=='Neu' and updated['servings']==3
    assert float(updated['totals']['energy_kcal'])==pytest.approx(144.6, abs=0.01)
    assert db.recipe_delete(s, recipe['recipe_id'])=={'deleted':True,'recipe_id':recipe['recipe_id']}
    assert db.recipe_list(s)['recipes']==[]
    with pytest.raises(ValueError, match='not_found'):
        db.recipe_get(s, recipe['recipe_id'])


def test_recipe_book_creates_badged_entries(db):
    s=owner(db)
    brot, brot_rev=make_food(db, s, 'Brot', {'energy_kcal':241,'protein':7.7,'fat':4.9,'carbohydrate_available':38})
    butter, butter_rev=make_food(db, s, 'Butter', {'energy_kcal':750,'protein':0.9,'fat':82,'carbohydrate_available':0.1})
    recipe=db.recipe_create(s, 'Frühstücks-Teller', 1, [
        {'food_id': brot, 'quantity': 112},
        {'food_id': butter, 'quantity': 10},
    ])
    result=db.recipe_book(s, 'alice', recipe['recipe_id'], '2026-12-23', 'breakfast', 'Europe/Berlin', multiplier=2)
    assert result['count']==2 and len(result['entry_ids'])==2
    listing=db.diary_list(s, '2026-12-23', '2026-12-24')
    assert len(listing['entries'])==2
    for entry in listing['entries']:
        assert entry['recipe']=={'id': recipe['recipe_id'], 'name': 'Frühstücks-Teller'}
    brot_entry=[e for e in listing['entries'] if e['name']=='Brot'][0]
    # 112 g × 2 = 224 g -> 539.84 kcal
    assert float(brot_entry['nutrients']['energy_kcal']['value'])==pytest.approx(539.84, abs=0.01)


def test_recipe_validation(db):
    s=owner(db)
    with pytest.raises(ValueError):
        db.recipe_create(s, 'Leer', 1, [])
    with pytest.raises(ValueError):
        db.recipe_create(s, 'Unbekannt', 1, [{'food_id': 'nope', 'quantity': 10}])
    brot,_=make_food(db, s, 'Brot', {'energy_kcal':241})
    with pytest.raises(ValueError):
        db.recipe_create(s, 'Negativ', 1, [{'food_id': brot, 'quantity': -5}])
    with pytest.raises(ValueError):
        db.recipe_create(s, 'Portionen', 0, [{'food_id': brot, 'quantity': 10}])


def test_recipe_isolation_other_subject(db):
    s=owner(db)
    other=owner(db, actor='bob')
    brot,_=make_food(db, s, 'Brot', {'energy_kcal':241})
    recipe=db.recipe_create(s, 'Geheim', 1, [{'food_id': brot, 'quantity': 50}])
    assert db.recipe_list(other)['recipes']==[]
    with pytest.raises(ValueError, match='not_found'):
        db.recipe_get(other, recipe['recipe_id'])


def test_recipe_set_image_roundtrip_and_validation(db, tmp_path):
    import base64
    from pathlib import Path
    s=owner(db)
    brot,_=make_food(db, s, 'Brot', {'energy_kcal':241,'protein':7.7,'fat':4.9,'carbohydrate_available':38})
    recipe=db.recipe_create(s, 'Teller', 1, [{'food_id': brot, 'quantity': 50}])
    assert db.recipe_get(s, recipe['recipe_id'])['image_url'] is None
    payload=base64.b64encode(b'\xff\xd8\xff\xe0fake-jpeg').decode()
    out=db.recipe_set_image(s, recipe['recipe_id'], payload, 'image/jpeg')
    assert out['image_url']==f"/hanutrition-recipe-images/{recipe['recipe_id']}.jpg"
    assert db.recipe_get(s, recipe['recipe_id'])['image_url']==out['image_url']
    assert (Path(tmp_path) / 'recipe-images' / f"{recipe['recipe_id']}.jpg").read_bytes()==base64.b64decode(payload)
    # PNG replaces JPG (old file removed)
    out=db.recipe_set_image(s, recipe['recipe_id'], base64.b64encode(b'\x89PNG').decode(), 'image/png')
    assert out['image_url'].endswith('.png')
    assert not (Path(tmp_path) / 'recipe-images' / f"{recipe['recipe_id']}.jpg").exists()
    with pytest.raises(Exception):
        db.recipe_set_image(s, recipe['recipe_id'], payload, 'image/gif')
    with pytest.raises(Exception):
        db.recipe_set_image(s, recipe['recipe_id'], '!!!not-base64!!!', 'image/png')
    other=db.create_subject()
    with pytest.raises(Exception):
        db.recipe_set_image(other, recipe['recipe_id'], payload, 'image/png')


def test_recipe_archive_hides_from_list_and_unarchive_restores(db):
    s=owner(db)
    brot,_=make_food(db, s, 'Brot', {'energy_kcal':241,'protein':7.7})
    recipe=db.recipe_create(s, 'Teller', 1, [{'food_id': brot, 'quantity': 50}])
    assert db.recipe_archive(s, recipe['recipe_id'])=={'recipe_id': recipe['recipe_id'], 'archived': True}
    # Idempotent: archiving twice is a no-op, not an error.
    assert db.recipe_archive(s, recipe['recipe_id'])=={'recipe_id': recipe['recipe_id'], 'archived': True}
    assert db.recipe_list(s)['recipes']==[]
    assert db.recipe_list(s, archived=True)['recipes'][0]['archived'] is True
    with pytest.raises(ValueError, match='not_found'):
        db.recipe_get(s, recipe['recipe_id'])
    assert db.recipe_get(s, recipe['recipe_id'], archived=True)['name']=='Teller'
    with pytest.raises(ValueError, match='not_found'):
        db.recipe_update(s, recipe['recipe_id'], 'Neu', 1, [{'food_id': brot, 'quantity': 50}])
    assert db.recipe_archive(s, recipe['recipe_id'], archived=False)=={'recipe_id': recipe['recipe_id'], 'archived': False}
    assert [r['name'] for r in db.recipe_list(s)['recipes']]==['Teller']


def test_recipe_delete_refused_when_booked_allowed_when_unused(db):
    s=owner(db)
    brot,_=make_food(db, s, 'Brot', {'energy_kcal':241,'protein':7.7})
    booked=db.recipe_create(s, 'Gebucht', 1, [{'food_id': brot, 'quantity': 50}])
    db.recipe_book(s, 'alice', booked['recipe_id'], '2026-12-23', 'breakfast', 'Europe/Berlin')
    assert db.recipe_get(s, booked['recipe_id'])['used']>=1
    with pytest.raises(ValueError, match='in_use'):
        db.recipe_delete(s, booked['recipe_id'])
    # Archiving a booked recipe is the way out and keeps the definition.
    db.recipe_archive(s, booked['recipe_id'])
    assert db.recipe_get(s, booked['recipe_id'], archived=True)['used']>=1
    unused=db.recipe_create(s, 'Ungenutzt', 1, [{'food_id': brot, 'quantity': 50}])
    assert db.recipe_get(s, unused['recipe_id'])['used']==0
    assert db.recipe_delete(s, unused['recipe_id'])=={'deleted': True, 'recipe_id': unused['recipe_id']}
