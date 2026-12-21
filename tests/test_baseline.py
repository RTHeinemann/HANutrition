import asyncio
import ast
import json
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]

def test_python_sources_parse():
    for path in [*ROOT.glob("custom_components/**/*.py"), ROOT / "ha_integration.py"]:
        ast.parse(path.read_text(), filename=str(path))

def test_local_manifest():
    manifest = json.loads((ROOT / "custom_components/hanutrition/manifest.json").read_text())
    assert manifest["domain"] == "hanutrition"
    assert manifest["requirements"] == []
    assert "ha_fitness" not in manifest["dependencies"]

def test_isolated_database_and_food_search(db):
    assert db.db_path == ":memory:"
    assert db.add_food_to_db("Unique food", 120, 10, 15, 2)
    assert db.search_food("unique")[0]["calories"] == 120

def test_stored_values_survive_catalog_edit(db):
    db.log_meal(1, "lunch", "Unique food", 120, 10, 15, 2)
    db.add_food_to_db("Unique food", 999, 99, 99, 99)
    assert db.get_daily_totals()["calories"] == 120

def test_identity_fixture_is_explicit(identities):
    assert len({v["ha_user_id"] for v in identities.values()}) == 3
    assert identities["bob"]["is_admin"]
    assert identities["agent"]["grants"] == [
        {"subject": "test-alice", "scopes": ["diary:read"]}]

def test_handler_harness_executes_real_logging(modules, hass, db):
    asyncio.run(modules.services._handle_log_quick(
        hass, SimpleNamespace(data={"food_name": "reis", "quantity": 1})))
    assert db.get_daily_totals()["calories"] == 130
