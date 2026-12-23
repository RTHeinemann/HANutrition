import base64
from pathlib import Path
import pytest


def n(value, code='protein', status='known'):
    return dict(value=value, unit='kcal' if code=='energy_kcal' else 'g', definition=code, status=status)


def owner(db, actor='alice'):
    s=db.create_subject()
    db.configure_identity(actor,'human',s,{'diary:read','diary:write','diary:delete','foods:read','foods:write','grants:manage'})
    return s


def test_foods_set_image_roundtrip(db, tmp_path):
    s=owner(db)
    food_id, revision = db.catalog_create(s, 'Käse', {'energy_kcal': n(335,'energy_kcal'), 'protein': n(24), 'fat': n(26,'fat')}, basis=100, unit='g')
    assert db.catalog_get(s, food_id)['image_url'] is None
    payload=base64.b64encode(b'\xff\xd8\xff\xe0fake-jpeg').decode()
    out=db.catalog_set_image(s, food_id, payload, 'image/jpeg')
    assert out['image_url']==f'/hanutrition-food-images/{food_id}.jpg'
    assert out['revision_id']==revision
    assert db.catalog_get(s, food_id)['image_url']==out['image_url']
    assert (Path(tmp_path) / 'food-images' / f'{food_id}.jpg').read_bytes()==base64.b64decode(payload)
    with pytest.raises(Exception):
        db.catalog_set_image(s, food_id, payload, 'image/gif')
    with pytest.raises(Exception):
        db.catalog_set_image(s, food_id, '!!!', 'image/png')
