"""Regression: a failed second INSERT must never leak into another actor's commit."""
import sqlite3
import pytest


def test_failed_second_insert_cannot_be_committed_by_bob(db):
    bob = db.add_user('Synthetic Bob')
    conn = db.get_connection()
    conn.execute("CREATE TRIGGER reject_alice BEFORE INSERT ON food_entries WHEN NEW.food_name='reject' BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        db.log_meal(1, 'lunch', 'reject', 100, 1, 2, 3)
    was_open = conn.in_transaction
    db.log_meal(bob, 'lunch', 'Bob success', 200, 1, 2, 3)
    leaked = conn.execute('SELECT COUNT(*) FROM meals WHERE user_id=1').fetchone()[0]
    assert (was_open, leaked) == (False, 0), f'open={was_open}, Alice meals committed by Bob={leaked}'


def test_commit_failure_rolls_back_and_reopen_is_clean(modules, tmp_path):
    path = str(tmp_path/'db')
    db = modules.database.NutritionDatabase(path, str(tmp_path))
    db.initialize()
    conn = db.get_connection()
    conn.set_authorizer(lambda action, arg, *rest: sqlite3.SQLITE_DENY
                        if action == sqlite3.SQLITE_TRANSACTION and arg == 'COMMIT' else sqlite3.SQLITE_OK)
    with pytest.raises(sqlite3.DatabaseError):
        db.log_meal(1, 'lunch', 'synthetic', 1, 0, 0, 0)
    assert not conn.in_transaction
    conn.set_authorizer(None)
    db.close()
    db.initialize()
    assert db.get_connection().execute('SELECT COUNT(*) FROM meals').fetchone()[0] == 0
    db.close()


def test_rollback_failure_poisons_connection(db):
    conn = db.get_connection()
    conn.set_authorizer(lambda action, arg, *rest: sqlite3.SQLITE_DENY
                        if action == sqlite3.SQLITE_TRANSACTION and arg in {'COMMIT','ROLLBACK'} else sqlite3.SQLITE_OK)
    with pytest.raises(sqlite3.DatabaseError):
        db.log_meal(1, 'lunch', 'synthetic', 1, 0, 0, 0)
    with pytest.raises(sqlite3.ProgrammingError, match='closed'):
        conn.execute('SELECT 1')
    # close() is idempotent on a poisoned sqlite connection.


def test_cancellation_drains_worker_before_unload_and_reopen(modules, tmp_path):
    import asyncio
    import threading
    from types import SimpleNamespace as NS
    from unittest.mock import AsyncMock
    async def run():
        runtime = modules.runtime.Runtime(str(tmp_path/'db'), str(tmp_path))
        await runtime.open()
        runtime.authorizer = modules.authorization.Authorizer(modules.authorization.MemoryIdentities(), modules.authorization.MemoryGrants())
        ids = runtime.authorizer.identities
        ids.identities['alice'] = modules.authorization.Identity('human','alice',frozenset({'diary:write'}))
        ids.rows['alice'] = 1
        hass = NS(auth=NS(async_get_user=AsyncMock(return_value=NS(is_active=True,groups=[]))))
        entered, release = threading.Event(), threading.Event()
        def book(db, row):
            entered.set()
            assert release.wait(5)
            db.log_meal(row,'snack','synthetic',3,0,0,0)
        task = asyncio.create_task(runtime.execute(hass,NS(data={'subject':'alice'},context=NS(user_id='alice')), 'log_meal', book))
        while not entered.is_set():
            await asyncio.sleep(.001)
        task.cancel()
        await asyncio.sleep(.01)
        task.cancel()  # Repeated cancellation must not release ownership early.
        close = asyncio.create_task(runtime.close())
        await asyncio.sleep(.01)
        assert not close.done() and not task.done()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        await close
        reopened = modules.runtime.Runtime(str(tmp_path/'db'), str(tmp_path))
        await reopened.open()
        try:
            assert await reopened.worker(lambda: reopened.db.get_connection().execute('SELECT SUM(calories) FROM food_entries').fetchone()[0]) == 3
        finally:
            await reopened.close()
    asyncio.run(run())


@pytest.mark.parametrize('version', [999, 7])
def test_future_version_rejected_before_any_write(modules, tmp_path, version):
    path = tmp_path/'future.db'
    conn = sqlite3.connect(path)
    conn.execute(f'PRAGMA user_version={version}')
    conn.close()
    before = path.read_bytes()
    db = modules.database.NutritionDatabase(str(path), str(tmp_path))
    with pytest.raises(ValueError, match='version'):
        db.initialize()
    assert path.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ['future.db']


def test_worker_itself_cancelled_rolls_back_without_hanging(modules,tmp_path):
    import asyncio
    async def run():
        r=modules.runtime.Runtime(str(tmp_path/'db'),str(tmp_path))
        await r.open()
        def aborted():
            c=r.db.get_connection()
            with modules.database.transaction(c):
                c.execute("INSERT INTO meals(user_id,meal_type,meal_date) VALUES(1,'snack','2026-12-21')")
                raise asyncio.CancelledError()
        try:
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(r.worker(aborted),timeout=2)
            assert await r.worker(lambda:r.db.get_connection().in_transaction) is False
            assert await r.worker(lambda:r.db.get_connection().execute('SELECT COUNT(*) FROM meals').fetchone()[0])==0
        finally:
            await r.close()
    asyncio.run(run())
