"""P1.5a regular RED/GREEN regressions."""
import pytest
from test_catalog import n, owner


def test_f15_patch_preserves_and_explicit_missing(db):
    s=owner(db);f,r=db.catalog_create(s,'Patch',{'protein':n(16),'fat':n(2,'fat')})
    db.catalog_update(s,f,1,nutrients={'protein':n(20)})
    assert db.catalog_get(s,f)['nutrients']['fat']['value']==2
    db.catalog_update(s,f,2,nutrients={'fat':n(None,'fat','missing')})
    assert db.catalog_get(s,f)['nutrients']['fat']['status']=='missing'
    assert db.catalog_get(s,f)['nutrients']['protein']['value']==20
    assert db.catalog_get(s,f,r)['nutrients']['protein']['value']==16


def test_f15_full_form_readonly_evidence(db):
    s=owner(db);f,r=db.catalog_create(s,'Form',{'protein':n(16)})
    form=db.catalog_get(s,f)['nutrients'];form['protein']['value']=20
    db.catalog_update(s,f,1,nutrients=form)
    assert db.catalog_get(s,f)['nutrients']['protein']['value']==20
    form=db.catalog_get(s,f)['nutrients'];form['protein']['legacy_exact']='forged'
    with pytest.raises(ValueError):db.catalog_update(s,f,2,nutrients=form)


def test_f14_search_bounded_sql_and_private(db):
    s=owner(db);other=owner(db,'bob')
    for i in range(100):db.catalog_create(s,'Synthetic '+str(i),{})
    hidden,_=db.catalog_create(other,'Synthetic hidden',{})
    statements=[];c=db.get_connection();c.set_trace_callback(statements.append)
    try: result=db.catalog_search(s,'Synthetic',limit=10)
    finally:c.set_trace_callback(None)
    assert result['count']==100 and len(result['candidates'])==10
    assert hidden not in {x['food_id'] for x in result['candidates']}
    assert len(statements)<20
    plan=" ".join(row[3] for row in c.execute("EXPLAIN QUERY PLAN "+statements[0]))
    assert "catalog_barcode" in plan


def test_f15_real_readonly_evidence_and_basis_admission(db):
    s=owner(db);f,r=db.create_food(s,'Evidence',{'protein':{**n(16),'legacy_exact':'16.000'},'fat':n(2,'fat')})
    form=db.catalog_get(s,f)['nutrients'];form['protein']['value']=20
    db.catalog_update(s,f,1,nutrients=form)
    assert db.catalog_get(s,f)['nutrients']['protein']['legacy_exact']=='16.000'
    assert db.catalog_get(s,f,r)['nutrients']['protein']['value']==16
    before=tuple(db.get_connection().iterdump())
    with pytest.raises(ValueError):db.catalog_update(s,f,2,basis=200,nutrients={'protein':n(40)})
    assert before==tuple(db.get_connection().iterdump())
