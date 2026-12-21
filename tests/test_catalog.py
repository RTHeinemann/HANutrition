import importlib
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
