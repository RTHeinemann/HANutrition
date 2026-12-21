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
    with pytest.raises(ValueError):
        db.create_food(owner,'Synthetic',{'protein':nutrient(bad)})
    assert db.get_connection().execute('SELECT COUNT(*) FROM foods').fetchone()[0] == 0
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
