import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest


def nutrient(value, status='known', definition='protein'):
    return dict(value=value,status=status,unit='g',definition=definition)


def subject(db):
    return db.create_subject()


def test_fresh_schema_owner_integrity_and_immutable_snapshots(db):
    alice, bob = subject(db), subject(db)
    food, revision = db.create_food(alice,'Synthetic',{'protein':nutrient(10),
        'carbohydrate_available':nutrient(None,'missing','available'),
        'carbohydrate_total':nutrient(0,'known','total')})
    entry = db.book_snapshot(alice,'synthetic-actor',revision,150,'2026-12-21',timezone_name='Europe/Berlin')
    c=db.get_connection()
    snapshot=[tuple(r) for r in c.execute('SELECT code,consumed_scaled,status FROM diary_snapshot_nutrients ORDER BY code')]
    assert snapshot == [('carbohydrate_available',None,'missing'),('carbohydrate_total',0,'known'),('protein',15000,'known')]
    db.revise_food(food,1,'New',{'protein':nutrient(999)})
    assert [tuple(r) for r in c.execute('SELECT code,consumed_scaled,status FROM diary_snapshot_nutrients ORDER BY code')] == snapshot
    assert tuple(c.execute('SELECT occurred_at,time_precision,actor_id FROM diary_entry_revisions').fetchone()) == (None,'date_only','synthetic-actor')
    meal=c.execute('SELECT meal_id FROM diary_entries WHERE id=?',(entry,)).fetchone()[0]
    with pytest.raises(sqlite3.IntegrityError):
        c.execute('INSERT INTO diary_entries(id,subject_id,meal_id) VALUES(?,?,?)',('cross-owner',bob,meal))
    c.rollback()
    with pytest.raises(sqlite3.IntegrityError,match='immutable'):
        c.execute("UPDATE diary_snapshot_nutrients SET consumed_scaled=999")
    c.rollback()
    with pytest.raises(ValueError,match='Version conflict'):
        db.revise_food(food,1,'Stale',{})
    assert not c.in_transaction


@pytest.mark.parametrize('bad',[float('nan'),float('inf'),-1,True,'NaN','Infinity',1000000001])
def test_invalid_numeric_values_rejected_atomically(db,bad):
    owner=subject(db)
    before=db.get_connection().execute('SELECT COUNT(*) FROM foods').fetchone()[0]
    with pytest.raises(ValueError):
        db.create_food(owner,'Synthetic',{'protein':nutrient(bad)})
    assert db.get_connection().execute('SELECT COUNT(*) FROM foods').fetchone()[0] == before
    assert not db.get_connection().in_transaction


def test_quantization_goals_and_portions(db,modules):
    from decimal import Decimal
    assert modules.database.scaled(Decimal('1.2345')) == 1234
    assert modules.database.scaled(Decimal('1.2355')) == 1236
    owner=subject(db)
    goal=db.add_goal(owner,'2026-01-01','2026-02-01',{'protein':{'mode':'minimum','minimum':10}},'synthetic')
    with pytest.raises(sqlite3.IntegrityError,match='overlapping'):
        db.add_goal(owner,'2026-01-15',None,{},'synthetic')
    db.add_goal(owner,'2026-02-01',None,{'protein':{'mode':'minimum','minimum':20}},'synthetic')
    assert db.get_connection().execute('SELECT minimum_scaled FROM goal_values WHERE goal_revision_id=?',(goal,)).fetchone()[0] == 10000
    food,revision=db.create_food(owner,'Synthetic',{})
    db.get_connection().execute('INSERT INTO food_portions VALUES(?,?,?,?,?,?)',('portion',revision,'piece',182000,'g','measured synthetic specimen'))
    db.get_connection().commit()
    with pytest.raises(ValueError):
        db.book_snapshot(owner,'synthetic',revision,0,'2026-12-21')
    with pytest.raises(ValueError):
        db.book_snapshot(owner,'synthetic',revision,1,'2026-12-21',occurred_at='2026-12-21T12:00:00')


def test_persistent_identity_grants_reload_and_new_ha_id(modules,tmp_path):
    async def run():
        path=str(tmp_path/'db')
        r=modules.runtime.Runtime(path,str(tmp_path))
        await r.open()
        alice=await r.worker(r.db.create_subject)
        bob=await r.worker(r.db.create_subject)
        scopes={'diary:read','diary:write'}
        for actor,kind,owner in [('ha-alice','human',alice),('ha-bob','human',bob),('ha-jarvis','technical',None)]:
            await r.worker(r.db.configure_identity,actor,kind,owner,scopes)
        read=await r.worker(r.db.grant,'ha-jarvis',alice,'diary:read',datetime.now(timezone.utc)+timedelta(days=1))
        write=await r.worker(r.db.grant,'ha-jarvis',alice,'diary:write',datetime.now(timezone.utc)+timedelta(days=1))
        await r.worker(r.db.revoke,write)
        await r.worker(r.db.grant,'ha-bob',alice,'diary:read',datetime.now(timezone.utc)-timedelta(days=1))
        users={a:NS(is_active=True,groups=[],name='Same display name',is_admin=True) for a in ['ha-alice','ha-bob','ha-jarvis','ha-new-alice']}
        hass=NS(auth=NS(async_get_user=AsyncMock(side_effect=lambda a:users.get(a))))
        await r.close()
        r=modules.runtime.Runtime(path,str(tmp_path))
        await r.open()
        try:
            await r.authorizer.authorize(hass,'ha-alice',alice,'diary_list')
            await r.authorizer.authorize(hass,'ha-jarvis',alice,'diary_list')
            for actor,op in [('ha-bob','diary_list'),('ha-jarvis','log_meal'),('ha-new-alice','diary_list')]:
                with pytest.raises(modules.authorization.AccessDenied):
                    await r.authorizer.authorize(hass,actor,alice,op)
            users['ha-alice'].is_active=False
            with pytest.raises(modules.authorization.AccessDenied):
                await r.authorizer.authorize(hass,'ha-alice',alice,'diary_list')
            del users['ha-alice']
            with pytest.raises(modules.authorization.AccessDenied):
                await r.authorizer.authorize(hass,'ha-alice',alice,'diary_list')
            await r.worker(r.db.revoke,read)
        finally:
            await r.close()
    asyncio.run(run())


@pytest.mark.parametrize('bad',[0,-1,float('nan'),float('inf'),'NaN',0.0000001,1000001])
def test_invalid_quantities_leave_no_partial_diary(db,bad):
    owner=subject(db)
    food,revision=db.create_food(owner,'Synthetic',{'protein':nutrient(10)})
    with pytest.raises(ValueError):
        db.book_snapshot(owner,'synthetic',revision,bad,'2026-12-21')
    assert db.get_connection().execute('SELECT COUNT(*) FROM diary_entries').fetchone()[0]==0
    assert db.get_connection().execute('SELECT COUNT(*) FROM diary_meals').fetchone()[0]==0
    assert not db.get_connection().in_transaction


def test_legacy_seed_cannot_be_silently_normalized(db):
    revision=db.get_connection().execute("SELECT id FROM food_revisions WHERE basis_status='legacy_unverified' LIMIT 1").fetchone()[0]
    owner=db.get_connection().execute('SELECT f.owner_subject_id FROM foods f JOIN food_revisions r ON r.food_id=f.id WHERE r.id=?',(revision,)).fetchone()[0]
    with pytest.raises(ValueError,match='Unverified legacy food basis'):
        db.book_snapshot(owner,'synthetic',revision,100,'2026-12-21')
    assert db.get_connection().execute('SELECT COUNT(*) FROM diary_entries').fetchone()[0]==0


def test_concurrent_expected_version_allows_only_one_revision(modules,tmp_path):
    async def run():
        r=modules.runtime.Runtime(str(tmp_path/'db'),str(tmp_path))
        await r.open()
        try:
            owner=await r.worker(r.db.create_subject)
            food,revision=await r.worker(r.db.create_food,owner,'Synthetic',{'protein':nutrient(10)})
            results=await asyncio.gather(
                r.worker(r.db.revise_food,food,1,'Revision A',{'protein':nutrient(20)}),
                r.worker(r.db.revise_food,food,1,'Revision B',{'protein':nutrient(30)}),return_exceptions=True)
            assert sum(isinstance(result,str) for result in results)==1
            errors=[result for result in results if isinstance(result,Exception)]
            assert len(errors)==1 and isinstance(errors[0],ValueError) and str(errors[0])=='Version conflict'
            assert await r.worker(lambda:r.db.get_connection().execute('SELECT current_revision FROM foods WHERE id=?',(food,)).fetchone()[0])==2
            assert await r.worker(lambda:r.db.get_connection().execute('SELECT COUNT(*) FROM food_revisions WHERE food_id=?',(food,)).fetchone()[0])==2
        finally:
            await r.close()
    asyncio.run(run())


def test_provenance_fields_survive_revisions_without_altering_old_source(db):
    owner=subject(db)
    metadata=dict(external_id='synthetic-id',source_revision='source-1',source_url='https://example.invalid/synthetic',
                  retrieved_at='2026-12-21T00:00:00+00:00',brand='Synthetic',barcode='synthetic-not-real',normalization_version='1')
    food,old=db.create_food(owner,'Synthetic',{'protein':nutrient(10)},provider='synthetic-local-fixture',license='test-only',provenance='synthetic fixture',metadata=metadata)
    new=db.revise_food(food,1,'Renamed synthetic',{'protein':nutrient(11)})
    c=db.get_connection()
    for identifier in (old,new):
        row=c.execute('SELECT * FROM food_revisions WHERE id=?',(identifier,)).fetchone()
        assert {field:row[field] for field in metadata}==metadata
        assert (row['provider'],row['license'],row['provenance'])==('synthetic-local-fixture','test-only','synthetic fixture')
    assert c.execute('SELECT name FROM food_revisions WHERE id=?',(old,)).fetchone()[0]=='Synthetic'
