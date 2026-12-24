"""Config flow: initial setup plus personal-sensor opt-in options flow."""
import asyncio
from types import SimpleNamespace as NS


def test_config_flow_user_creates_entry(modules):
    flow = modules.config_flow.HANutritionConfigFlow()
    result = asyncio.run(flow.async_step_user())
    assert result == {"type": "create_entry", "title": "HANutrition", "data": {}}


def test_config_flow_aborts_when_already_configured(modules):
    flow = modules.config_flow.HANutritionConfigFlow()
    flow._async_current_entries = lambda: [NS(entry_id="x")]
    result = asyncio.run(flow.async_step_user())
    assert result == {"type": "abort", "reason": "already_configured"}


def test_options_flow_shows_form(modules):
    flow = modules.config_flow.HANutritionConfigFlow.async_get_options_flow(NS(options={}))
    flow.config_entry = NS(options={})  # injected by the HA flow manager
    result = asyncio.run(flow.async_step_init())
    assert result["type"] == "form"
    assert result["step_id"] == "init"
    assert result["data_schema"] is modules.config_flow.OPTIONS_SCHEMA


def test_options_flow_saves_and_drops_empty_actor_subject(modules):
    flow = modules.config_flow.HANutritionConfigFlow.async_get_options_flow(NS(options={}))
    flow.config_entry = NS(options={})  # injected by the HA flow manager
    result = asyncio.run(flow.async_step_init({
        "personal_sensors": True, "acknowledge_global_visibility": True,
        "sensor_actor": "", "sensor_subject": "abc"}))
    assert result["type"] == "create_entry"
    assert result["data"] == {"personal_sensors": True,
                              "acknowledge_global_visibility": True,
                              "sensor_subject": "abc"}


def test_options_schema_accepts_full_opt_in(modules):
    schema = modules.config_flow.OPTIONS_SCHEMA
    data = schema({"personal_sensors": True, "acknowledge_global_visibility": True,
                   "sensor_actor": "actor-1", "sensor_subject": "subject-1"})
    assert data["sensor_actor"] == "actor-1"
    assert data["sensor_subject"] == "subject-1"
