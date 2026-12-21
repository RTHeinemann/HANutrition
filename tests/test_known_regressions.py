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


def test_switch_selects_only_requested_user(db):
    bob = db.add_user("Bob")
    db.set_active_user(bob)
    assert db.get_active_user_id() == bob


def test_booking_while_unloaded_denied(modules, hass, db, identities):
    call = SimpleNamespace(data={"subject": "alice", "food_name": "reis"},
                           context=SimpleNamespace(user_id="test-bob"))
    with pytest.raises(modules.runtime.Unavailable):
        asyncio.run(modules.services._handle_log_quick(hass, call))
    assert db.get_daily_meal_count() == 0


@defect("REG-03 custom food absent from quick lookup; P1.4/P1.5")
def test_custom_food_can_be_booked(modules, hass, db):
    db.add_food_to_db("Unique custom", 123, 1, 2, 3)
    from homeassistant.exceptions import HomeAssistantError
    with pytest.raises(HomeAssistantError, match="^HANutrition: food_not_found$"):
        modules.services._book_quick(db, 1, {"food_name": "Unique custom", "quantity": 1})
    assert db.get_daily_totals()["calories"] == 123


def test_exact_quick_lookup_never_books_other_substring_match(modules, hass, db):
    modules.services._book_quick(db, 1, {"food_name": "ei", "quantity": 1})
    assert db.get_daily_totals()["calories"] == 155  # exact ei, never reis


def test_partial_quick_lookup_does_not_book(modules, db):
    # 'e' is contained in multiple seed keys; it is not an explicit selection.
    from homeassistant.exceptions import HomeAssistantError
    with pytest.raises(HomeAssistantError, match="^HANutrition: food_not_found$"):
        modules.services._book_quick(db, 1, {"food_name": "e", "quantity": 1})
    assert db.get_daily_meal_count() == 0
    assert db.get_connection().execute("SELECT COUNT(*) FROM food_entries").fetchone()[0] == 0


@defect("REG-05 portion mass omitted; P1.5")
def test_apple_portion_uses_182_grams(modules, hass, db):
    modules.services._book_quick(db, 1, {"food_name": "apfel", "quantity": 1})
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


def test_personal_sensors_default_off(modules, hass):
    entities = []
    asyncio.run(modules.sensor.async_setup_entry(hass, None, entities.extend))
    assert entities == []


@defect("REG-08 seed serving unit is numeric; P1.3/P1.4")
def test_seed_portion_unit_is_grams(db):
    row = db.get_connection().execute("SELECT serving_unit FROM food_db WHERE name='apfel'").fetchone()
    assert row[0] == "g"


def test_foreign_keys_enabled(db):
    assert db.get_connection().execute("PRAGMA foreign_keys").fetchone()[0] == 1
