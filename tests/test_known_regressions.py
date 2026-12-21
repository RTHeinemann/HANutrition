"""Desired behavior; strict expected failures track unmodified legacy defects.

Only assertion failures are expected: import/harness errors must fail normally.
"""
import asyncio
from datetime import datetime
from numbers import Real
from types import SimpleNamespace

import pytest


def defect(identifier):
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason=identifier)


@defect("REG-01 active user selection; P1.2/P1.3")
def test_switch_selects_only_requested_user(db):
    bob = db.add_user("Bob")
    db.set_active_user(bob)
    assert db.get_active_user_id() == bob


@defect("REG-02 caller identity ignored; P1.2")
def test_booking_uses_authenticated_caller(modules, hass, db, identities):
    bob = db.add_user("Bob")
    call = SimpleNamespace(data={"food_name": "reis", "quantity": 1},
                           context=SimpleNamespace(user_id=identities["bob"]["ha_user_id"]))
    asyncio.run(modules.services._handle_log_quick(hass, call))
    # Fixture mapping: legacy Bob row corresponds to test-bob. No mapping is implemented yet.
    assert db.get_connection().execute("SELECT user_id FROM meals").fetchone()[0] == bob


@defect("REG-03 custom food absent from quick lookup; P1.4/P1.5")
def test_custom_food_can_be_booked(modules, hass, db):
    db.add_food_to_db("Unique custom", 123, 1, 2, 3)
    asyncio.run(modules.services._handle_log_quick(
        hass, SimpleNamespace(data={"food_name": "Unique custom", "quantity": 1})))
    assert db.get_daily_totals()["calories"] == 123


@defect("REG-04 substring must not silently book; P1.4/P1.5")
def test_ambiguous_search_does_not_book(modules, hass, db):
    asyncio.run(modules.services._handle_log_quick(
        hass, SimpleNamespace(data={"food_name": "ei", "quantity": 1})))
    assert db.get_daily_meal_count() == 0  # 'ei' also matches 'reis'; selection required.


@defect("REG-05 portion mass omitted; P1.5")
def test_apple_portion_uses_182_grams(modules, hass, db):
    asyncio.run(modules.services._handle_log_quick(
        hass, SimpleNamespace(data={"food_name": "apfel", "quantity": 1})))
    assert db.get_daily_totals()["calories"] == pytest.approx(94.6)


@defect("REG-06 seven-day window includes eighth day; P1.7")
@pytest.mark.parametrize("metric", ["calories", "protein"])
def test_weekly_window_excludes_eighth_day(modules, db, monkeypatch, metric):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 21, 12)
    monkeypatch.setattr(modules.database, "datetime", Frozen)
    conn = db.get_connection()
    for day, value in [("2026-12-14", 900), ("2026-12-21", 100)]:
        meal = conn.execute("INSERT INTO meals(user_id,meal_type,meal_date) VALUES(1,'lunch',?)", (day,)).lastrowid
        conn.execute("INSERT INTO food_entries(meal_id,food_name,calories,protein,carbs,fat) VALUES(?,'test',?,?,0,0)", (meal, value, value))
    conn.commit()
    assert getattr(db, "get_weekly_avg_" + metric)() == 100


@defect("REG-07 calorie sensor returns dictionary; P1.2/P1.7")
def test_calorie_sensor_is_numeric(modules, hass):
    entities = []
    asyncio.run(modules.sensor.async_setup_entry(hass, None, entities.extend))
    assert isinstance(entities[0].native_value, Real)


@defect("REG-08 seed serving unit is numeric; P1.3/P1.4")
def test_seed_portion_unit_is_grams(db):
    row = db.get_connection().execute("SELECT serving_unit FROM food_db WHERE name='apfel'").fetchone()
    assert row[0] == "g"


@defect("REG-09 foreign keys disabled; P1.3")
def test_foreign_keys_enabled(db):
    assert db.get_connection().execute("PRAGMA foreign_keys").fetchone()[0] == 1
