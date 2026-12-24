"""Offline unit harness, not a Home Assistant compatibility substitute."""
import importlib
import socket
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock

import pytest

ROOT = Path(__file__).resolve().parents[1]

class NetworkForbidden(RuntimeError):
    """Infrastructure violation, never an expected domain assertion."""


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*args, **kwargs):
        raise NetworkForbidden("Network forbidden in unit tests")
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket, "create_connection", deny)

@pytest.fixture
def modules(monkeypatch):
    # Import the real files without executing integration __init__.py.
    package = ModuleType("hn_unit")
    package.__path__ = [str(ROOT / "custom_components/hanutrition")]
    monkeypatch.setitem(sys.modules, "hn_unit", package)
    names = ["homeassistant", "homeassistant.core", "homeassistant.exceptions", "homeassistant.config_entries",
             "homeassistant.helpers", "homeassistant.helpers.config_validation",
             "homeassistant.helpers.entity_platform", "homeassistant.helpers.restore_state",
             "homeassistant.components", "homeassistant.components.sensor"]
    for name in names:
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    sys.modules["homeassistant.exceptions"].HomeAssistantError = type("HomeAssistantError", (Exception,), {})
    sys.modules["homeassistant.helpers.config_validation"].empty_config_schema = lambda domain: {}
    sys.modules["homeassistant.core"].HomeAssistant = object
    sys.modules["homeassistant.core"].ServiceCall = object
    sys.modules["homeassistant.config_entries"].ConfigEntry = object
    class _FlowBase:
        def __init_subclass__(cls, **kwargs):
            super().__init_subclass__()
        def _async_current_entries(self):
            return []
        def async_create_entry(self, **kwargs):
            return {"type": "create_entry", **kwargs}
        def async_show_form(self, **kwargs):
            return {"type": "form", **kwargs}
        def async_abort(self, **kwargs):
            return {"type": "abort", **kwargs}
        def add_suggested_values_to_schema(self, schema, suggested_values):
            return schema
    sys.modules["homeassistant.config_entries"].ConfigFlow = _FlowBase
    sys.modules["homeassistant.config_entries"].OptionsFlowWithReload = _FlowBase
    sys.modules["homeassistant.core"].callback = lambda fn: fn
    sys.modules["homeassistant.helpers.entity_platform"].AddEntitiesCallback = object
    sys.modules["homeassistant.components.sensor"].SensorEntity = type("SensorEntity", (), {})
    sys.modules["homeassistant.helpers.restore_state"].RestoreEntity = type("RestoreEntity", (), {})
    cv = sys.modules["homeassistant.helpers.config_validation"]
    cv.string = str
    cv.positive_float = float  # Validation semantics are NOT tested by this double.
    result = SimpleNamespace(**{name: importlib.import_module("hn_unit." + name)
                               for name in ["const", "database", "authorization", "runtime", "services", "sensor", "config_flow"]})
    yield result
    for name in list(sys.modules):
        if name.startswith("hn_unit."):
            del sys.modules[name]

@pytest.fixture
def db(modules, tmp_path):
    database = modules.database.NutritionDatabase(":memory:", str(tmp_path))
    database.initialize()
    yield database
    database.close()

@pytest.fixture
def identities():
    return {
        "alice": {"ha_user_id": "test-alice", "is_admin": False},
        "bob": {"ha_user_id": "test-bob", "is_admin": True},
        "agent": {"ha_user_id": "test-agent", "is_admin": False,
                  "grants": [{"subject": "test-alice", "scopes": ["diary:read"]}]},
    }

@pytest.fixture
def hass(db):
    return SimpleNamespace(data={"hanutrition": {"database": db}},
                           services=SimpleNamespace(async_call=AsyncMock()))
