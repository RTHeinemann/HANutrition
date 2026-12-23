import importlib
from contextlib import closing
from decimal import Decimal
import pytest


def n(value, code='protein', status='known'):
    return dict(value=value, unit='kcal' if code=='energy_kcal' else 'g', definition=code, status=status)


def owner(db, actor='alice'):
    s=db.create_subject()
    db.configure_identity(actor,'human',s,{'foods:write','foods:read','grants:manage'})
    return s


def test_f07_rename_preserves_portions_and_metadata(db):
    s=db.create_subject()
    f,r=db.create_food(s,'Quark',{'protein':n(16)},metadata={'barcode':'00123','brand':'Test'})
    c=db.get_connection()
    c.execute('INSERT INTO food_portions VALUES(?,?,?,?,?,?)',('p',r,'Becher',250000,'g','label evidence'));c.commit()
    new=db.revise_food(f,1,'Protein Quark',{'protein':n(16)})
    assert [tuple(x) for x in c.execute('SELECT label,mass_scaled,unit,conversion_source FROM food_portions WHERE food_revision_id=?',(new,))]==[('Becher',250000,'g','label evidence')]
    assert tuple(c.execute('SELECT barcode,brand FROM food_revisions WHERE id=?',(new,)).fetchone())==('00123','Test')


def test_f08_basis_confirmation_is_not_nutrient_verification(db):
    c=db.get_connection();r=c.execute("SELECT r.*,f.owner_subject_id FROM food_revisions r JOIN foods f ON f.id=r.food_id WHERE basis_status='legacy_unverified' LIMIT 1").fetchone()
    db.configure_identity('reviewer','human',r['owner_subject_id'],{'foods:write'})
    confirmed=db.confirm_food_basis(r['food_id'],1,100,'g','reviewer','Label explicitly states per 100 g')
    assert c.execute('SELECT status FROM food_nutrients WHERE food_revision_id=? LIMIT 1',(confirmed,)).fetchone()[0]=='legacy_unverified'
    reviewed=db.review_food_nutrients(r['food_id'],2,{'protein':n(16)},'reviewer','Protein label checked individually')
    db.book_snapshot(r['owner_subject_id'],'reviewer',reviewed,250,'2026-12-21')
    assert c.execute("SELECT consumed_scaled FROM diary_snapshot_nutrients WHERE code='protein'").fetchone()[0]==40000
    assert c.execute("SELECT status FROM food_nutrients WHERE food_revision_id=? AND code='protein'",(r['id'],)).fetchone()[0]=='legacy_unverified'


def portion(label, quantity, unit='g'):
    return dict(label=label,quantity=quantity,unit=unit,conversion_source='synthetic label')


def test_quark_search_revision_and_consumption(db):
    s=owner(db)
    values={k:n(v,k) for k,v in [('energy_kcal',112),('protein',16),('carbohydrate_available',7.5),('fat',2)]}
    f,r=db.catalog_create(s,'Mein Proteinquark',values,metadata={'brand':'Eigene Marke','barcode':'001234'},portions=[portion('100g',100),portion('Becher',250),portion('halber Becher',125),portion('Messlöffel',30),portion('Stück',182)])
    item=db.catalog_get(s,f);assert len(item['portions'])==5
    assert item['nutrients']['carbohydrate_total']['value'] is None
    for quantity,expected in [(250,(280000,40000,18750,5000)),(125,(140000,20000,9375,2500))]:
        entry=db.book_snapshot(s,'alice',r,quantity,'2026-12-21')
        rows=dict(db.get_connection().execute('SELECT n.code,n.consumed_scaled FROM diary_snapshot_nutrients n JOIN diary_entry_revisions r ON r.id=n.entry_revision_id WHERE r.entry_id=?',(entry,)))
        assert tuple(rows[k] for k in ('energy_kcal','protein','carbohydrate_available','fat'))==expected
    db.catalog_preferences(s,f,favorite=True,aliases=['Frühstücksquark'])
    assert db.catalog_search(s,'fruehstuecksquark')['count']==1
    assert db.catalog_search(s,'001234')['candidates'][0]['food_id']==f
    assert db.catalog_search(s,f)['count']==1
    assert db.catalog_search(s,'protein mark')['count']==1
    r2=db.catalog_update(s,f,1,name='Umbenannt')
    assert len(db.catalog_get(s,f)['portions'])==5
    assert db.catalog_get(s,f,r)['name']=='Mein Proteinquark'
    with pytest.raises(ValueError,match='conflict'):db.catalog_update(s,f,1,name='Lost update')
    db.catalog_update(s,f,2,portions=[])
    assert db.catalog_get(s,f)['portions']==[]
    assert db.catalog_get(s,f,r2)['portions']


def test_private_shares_revoke_history_and_personal_separation(db):
    a,b=owner(db),owner(db,'bob')
    f,r=db.catalog_create(a,'Same',{'protein':n(0)})
    db.catalog_create(a,'Same',{},metadata={'barcode':'0001'})
    db.catalog_create(a,'Same',{},metadata={'barcode':'0001'})
    assert db.catalog_search(a,'0001')['count']==2
    assert db.catalog_search(b,'Same')['count']==0
    for unknown in [f,'does-not-exist']:
        with pytest.raises(ValueError,match='not_found'):db.catalog_get(b,unknown)
    db.catalog_share(a,f,1,b)
    assert db.catalog_get(b,f)['nutrients']['protein']['value']==0
    for method in [lambda:db.catalog_update(b,f,1,name='attack'),lambda:db.catalog_duplicate(b,f)]:
        with pytest.raises(ValueError,match='not_found'):method()
    db.catalog_preferences(b,f,favorite=True,aliases=['Meins'])
    assert db.catalog_get(a,f)['personal']['aliases']==[]
    db.book_snapshot(b,'bob',r,100,'2026-12-21')
    db.catalog_share(a,f,2,b,revoke=True)
    assert db.catalog_search(b,'Meins')['count']==0
    assert db.get_connection().execute('SELECT COUNT(*) FROM diary_entry_revisions').fetchone()[0]==1
    source=db.catalog_get(a,f)['revision_id']
    duplicate,dr=db.catalog_duplicate(a,f)
    assert duplicate!=f and dr!=r
    assert db.catalog_get(a,duplicate)['origin']['origin_revision_id']==source
    db.catalog_archive(a,f,3)
    with pytest.raises(ValueError):db.catalog_get(a,f)
    db.catalog_archive(a,f,4,False)
    assert db.catalog_get(a,f)['version']==5


@pytest.mark.parametrize('bad',[0,-1,'NaN','Infinity',True,0.00001])
def test_catalog_invalid_basis_atomic(db,bad):
    s=owner(db);before=db.get_connection().execute('SELECT COUNT(*) FROM foods').fetchone()[0]
    with pytest.raises(ValueError):db.catalog_create(s,'Bad',{},basis=bad)
    assert db.get_connection().execute('SELECT COUNT(*) FROM foods').fetchone()[0]==before


def test_volume_portion_basis_and_missing(db):
    s=owner(db)
    f,r=db.catalog_create(s,'Drink',{'protein':n(0),'energy_kcal':n(40,'energy_kcal')},unit='ml',portions=[portion('Glas',250,'ml')])
    db.book_snapshot(s,'alice',r,250,'2026-12-21')
    assert db.get_connection().execute("SELECT consumed_scaled FROM diary_snapshot_nutrients WHERE code='energy_kcal'").fetchone()[0]==100000
    with pytest.raises(ValueError):db.catalog_update(s,f,1,unit='g')
    assert db.catalog_get(s,f)['version']==1
    with pytest.raises(ValueError):db.catalog_create(s,'bad',{},portions=[portion('ml',1,'ml')])
    with pytest.raises(ValueError):db.catalog_create(s,'bad',{},metadata={'barcode':123})
    assert db.catalog_get(s,f)['nutrients']['fat']['status']=='missing'


def test_shared_copy_explicit_permission(db):
    a,b=owner(db),owner(db,'bob');f,r=db.catalog_create(a,'Copy',{})
    db.catalog_share(a,f,1,b,allow_copy=True)
    source=db.catalog_get(b,f)['revision_id']
    copy,_=db.catalog_duplicate(b,f)
    db.catalog_share(a,f,2,b,revoke=True)
    assert db.catalog_get(b,copy)['origin']['origin_revision_id']==source
    with pytest.raises(ValueError):db.catalog_duplicate(b,f)


def test_public_catalog_never_exposes_importer_or_preferences(db):
    a,b=owner(db),owner(db,'bob')
    f,r=db.create_food(None,'Public',{},visibility='public_import',provider='synthetic',license='test-only')
    db.catalog_preferences(a,f,aliases=['Private alias'],favorite=True,portions=[portion('Meins',10)])
    item=db.catalog_get(b,f)
    assert not {'owner_subject_id','actor_id','importer','origin'} & set(item)
    assert item['personal']==dict(favorite=False,aliases=[],portions=[])
    copy,_=db.catalog_duplicate(b,f)
    assert db.catalog_get(b,copy)['visibility']=='private'


def test_v4_frozen_upgrade_backup_restore(modules,tmp_path):
    import sqlite3
    from pathlib import Path
    integrity=importlib.import_module('hn_unit.integrity')
    path=tmp_path/'v4.db'
    with closing(sqlite3.connect(path)) as c:
        integrity.execute_sql(c,Path(modules.database.__file__).with_name('schema_history').joinpath('v4.sql').read_text())
        c.executemany('INSERT INTO schema_migrations(version) VALUES(?)',[(1,),(2,),(3,),(4,)])
        c.execute('PRAGMA user_version=4');c.commit()
    database=modules.database.NutritionDatabase(str(path),str(tmp_path))
    try:
        database.initialize()
        assert database.get_connection().execute('PRAGMA user_version').fetchone()[0]==5
        backup=list(tmp_path.glob('*.backup'));assert len(backup)==1
        restored=tmp_path/'restored.db';modules.database.migration.restore_backup(backup[0],restored)
        with closing(sqlite3.connect(restored)) as c:assert c.execute('PRAGMA user_version').fetchone()[0]==4
        database.close();database.initialize()
        assert database.get_connection().execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    finally:database.close()


def test_concurrent_expected_version(modules,tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    path=str(tmp_path/'concurrent.db');db=modules.database.NutritionDatabase(path,str(tmp_path));db.initialize()
    s=owner(db);f,_=db.catalog_create(s,'Concurrent',{});db.close()
    def write(name):
        d=modules.database.NutritionDatabase(path,str(tmp_path));d.initialize()
        try:
            try:d.catalog_update(s,f,1,name=name);return 'ok'
            except ValueError:return 'conflict'
        finally:d.close()
    with ThreadPoolExecutor(2) as pool: assert sorted(pool.map(write,['one','two']))==['conflict','ok']


def test_explicit_serving_normalization_and_definitions(db):
    s=owner(db)
    f,r=db.catalog_create(s,'Portion measured',{'protein':n(40),'carbohydrate_available':n(18.75,'carbohydrate_available'),'sodium':dict(value=.1,unit='g',definition='sodium',status='known'),'salt':dict(value=None,unit='g',definition='salt',status='missing')},basis=250,portions=[portion('Serving',250)])
    item=db.catalog_get(s,f)
    assert item['basis']['quantity']==250
    assert item['normalized_nutrients']['protein']['value']==16
    assert item['normalized_nutrients']['carbohydrate_available']['value']==Decimal('7.500')
    assert item['nutrients']['carbohydrate_total']['value'] is None
    assert item['nutrients']['salt']['value'] is None
    assert item['nutrients']['sodium']['value']==Decimal('.1')
    db.book_snapshot(s,'alice',r,125,'2026-12-21')
    assert db.get_connection().execute("SELECT consumed_scaled FROM diary_snapshot_nutrients WHERE code='protein'").fetchone()[0]==20000


def test_catalog_service_auth_scope_context_lifecycle(modules,tmp_path):
    import asyncio
    from types import SimpleNamespace as NS
    from unittest.mock import AsyncMock
    async def run():
        runtime=modules.runtime.Runtime(str(tmp_path/'service.db'),str(tmp_path));await runtime.open()
        try:
            a=await runtime.worker(runtime.db.create_subject)
            await runtime.worker(runtime.db.configure_identity,'alice','human',a,{'foods:read','foods:write','grants:manage'})
            user=NS(is_active=True,groups=[])
            hass=NS(auth=NS(async_get_user=AsyncMock(side_effect=lambda actor:user if actor=='alice' else None)))
            service=importlib.import_module('hn_unit.catalog').CatalogService(runtime)
            for actor in [None,'jarvis','unknown']:
                with pytest.raises(modules.authorization.AccessDenied):await service.execute(hass,NS(user_id=actor),a,'search')
            result=await service.execute(hass,NS(user_id='alice'),a,'create',name='Context',nutrients={})
            assert result['api_version']=='1' and result['data_revision']
            f,r=result['data']
            user.groups=[NS(id='system-read-only')]
            with pytest.raises(modules.authorization.AccessDenied):await service.execute(hass,NS(user_id='alice'),a,'update',food=f,expected_version=1,name='No')
            assert (await service.execute(hass,NS(user_id='alice'),a,'get',food=f))['data']['revision_id']==r
            user.groups=[]
            assert (await service.execute(hass,NS(user_id='alice'),a,'search',actor='spoof'))['error']['code']=='validation_error'
            user.is_active=False
            with pytest.raises(modules.authorization.AccessDenied):await service.execute(hass,NS(user_id='alice'),a,'search')
        finally:await runtime.close()
        with pytest.raises(modules.runtime.Unavailable):await service.execute(hass,NS(user_id='alice'),a,'search')
    asyncio.run(run())


def test_legacy_adoption_single_private_unverified_copy(db):
    s=owner(db)
    old=db.get_connection().execute("SELECT f.id,f.owner_subject_id FROM foods f JOIN subjects s ON s.id=f.owner_subject_id WHERE s.status='legacy_unbound' LIMIT 1").fetchone()
    assert db.catalog_search(s,old['id'])['count']==0
    f,r=db.catalog_adopt_legacy('alice',old['id'],'Explicit selection of synthetic legacy item')
    assert f!=old['id'] and db.catalog_get(s,f)['basis_status']=='legacy_unverified'
    with pytest.raises(ValueError,match='Unverified legacy'):db.book_snapshot(s,'alice',r,100,'2026-12-21')
    assert db.get_connection().execute('SELECT status FROM subjects WHERE id=?',(old['owner_subject_id'],)).fetchone()[0]=='legacy_unbound'
    with pytest.raises(ValueError):db.catalog_adopt_legacy('jarvis',old['id'],'not authorized')


def test_portion_selection_revision_bound_and_category_preserved(db):
    s=owner(db);f,r=db.catalog_create(s,'Portion',{'protein':n(16)},category='Milchprodukt',portions=[portion('Becher',250)])
    p=db.catalog_get(s,f)['portions'][0]
    assert db.catalog_portion_quantity(s,f,r,p['id'],'.5')['quantity']==125
    r2=db.catalog_update(s,f,1,name='Rename')
    assert db.catalog_get(s,f)['category']=='Milchprodukt'
    with pytest.raises(ValueError):db.catalog_portion_quantity(s,f,r2,p['id'])
    r3=db.catalog_update(s,f,2,category='Eigene Kategorie')
    assert db.catalog_get(s,f,r2)['category']=='Milchprodukt'
    assert db.catalog_get(s,f,r3)['category']=='Eigene Kategorie'


def test_f01_laundered_legacy_cannot_normalize_or_duplicate_as_verified(db):
    c=db.get_connection();old=c.execute("SELECT * FROM food_revisions WHERE basis_status='legacy_unverified' LIMIT 1").fetchone()
    subject=c.execute('SELECT owner_subject_id FROM foods WHERE id=?',(old['food_id'],)).fetchone()[0]
    db.configure_identity('reviewer','human',subject,{'foods:write','foods:read'})
    row=dict(old);row.update(id='old-laundered',revision=2,basis_status='known')
    c.execute('INSERT INTO food_revisions('+','.join(row)+') VALUES('+','.join('?' for _ in row)+')',tuple(row.values()))
    c.execute("INSERT INTO food_nutrients(food_revision_id,code,unit,definition,value_scaled,status) VALUES('old-laundered','protein','g','protein',16000,'known')")
    c.execute('UPDATE foods SET current_revision=2 WHERE id=?',(old['food_id'],));c.commit()
    assert db.catalog_get(subject,old['food_id'])['normalized_nutrients']['protein']['value'] is None
    with pytest.raises(ValueError,match='basis confirmation'):db.review_food_nutrients(old['food_id'],2,{'protein':n(16)},'reviewer','review attempted')
    f,r=db.catalog_duplicate(subject,old['food_id'])
    assert db.catalog_get(subject,f)['basis_status']=='legacy_unverified'
    with pytest.raises(ValueError):db.book_snapshot(subject,'reviewer',r,100,'2026-12-21')


def test_f08_unreviewed_numeric_legacy_value_has_no_consumption(db):
    s=owner(db);f,r=db.create_food(s,'Numeric legacy',{'protein':n(16,status='legacy_unverified')})
    db.book_snapshot(s,'alice',r,250,'2026-12-21')
    assert tuple(db.get_connection().execute('SELECT consumed_scaled,status FROM diary_snapshot_nutrients').fetchone())==(None,'legacy_unverified')


def test_image_url_and_micronutrients_roundtrip(db):
    s = owner(db)
    values = {
        'energy_kcal': n(107, 'energy_kcal'),
        'protein': n(20, 'protein'),
        'fiber': n(0.5, 'fiber'),
        'sodium': dict(value=904, unit='mg', definition='sodium', status='estimated', method='Open Food Facts (public API)'),
        'vitamin_c': dict(value=12, unit='mg', definition='vitamin_c', status='estimated', method='Open Food Facts (public API)'),
        'calcium': dict(value=120, unit='mg', definition='calcium', status='estimated', method='Open Food Facts (public API)'),
    }
    f, r = db.catalog_create(s, 'Testschinken', values,
                             metadata={'barcode': '4000582309993', 'brand': 'Herta',
                                       'image_url': 'https://images.example.invalid/front.jpg'},
                             provenance='open_food_facts')
    item = db.catalog_get(s, f)
    assert item['image_url'] == 'https://images.example.invalid/front.jpg'
    assert item['nutrients']['vitamin_c'] == dict(value=Decimal('12'), unit='mg', status='estimated',
                                                  definition='vitamin_c', method='Open Food Facts (public API)', legacy_exact=None)
    assert item['nutrients']['sodium']['value'] == Decimal('904')
    assert item['nutrients']['sodium']['unit'] == 'mg'
    # Revision ohne Metadata übergibt image_url weiter
    new = db.revise_food(f, 1, 'Testschinken', values)
    row = db.get_connection().execute('SELECT image_url FROM food_images WHERE revision_id=?', (new,)).fetchone()
    assert row[0] == 'https://images.example.invalid/front.jpg'
    # Suche liefert Thumbnail-URL mit
    result = db.catalog_search(s, 'Testschinken')
    assert result['candidates'][0]['image_url'] == 'https://images.example.invalid/front.jpg'


def test_search_preview_normalized_per_100g(db):
    s = owner(db)
    values = {k: n(v, k) for k, v in [('energy_kcal', 56), ('protein', 8), ('fat', 1), ('carbohydrate_available', 3.75)]}
    f, _ = db.catalog_create(s, 'Preview Quark', values, basis=50, unit='g')
    preview = db.catalog_search(s, 'Preview Quark')['candidates'][0]['preview']
    assert preview == {'unit': 'g', 'energy_kcal': 112.0, 'protein': 16.0, 'fat': 2.0, 'carbohydrate_available': 7.5}
    # Lebensmittel ohne Nährwerte: preview mit None, kein Crash
    f2, _ = db.catalog_create(s, 'Leere Basis', {})
    preview2 = db.catalog_search(s, 'Leere Basis')['candidates'][0]['preview']
    assert preview2 == {'unit': 'g', 'energy_kcal': None, 'protein': None, 'fat': None, 'carbohydrate_available': None}



def test_catalog_used_flag_and_archive_hides_from_search(db):
    s=owner(db)
    f,r=db.catalog_create(s,'InRezept',{'protein':n(5)},basis=100,unit='g')
    assert db.catalog_get(s,f)['used'] is False
    db.recipe_create(s,'MitRezept',1,[{'food_id':f,'quantity':50}])
    assert db.catalog_get(s,f)['used'] is True
    # Archive hides from search but keeps the revision history intact.
    db.catalog_archive(s,f,1)
    assert db.catalog_search(s,'InRezept')['count']==0
    assert db.catalog_search(s,'InRezept',archived=True)['count']==1
    assert db.catalog_get(s,f,archived=True)['archived'] is True
    db.catalog_archive(s,f,2,False)
    assert db.catalog_search(s,'InRezept')['count']==1
