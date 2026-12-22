"""LLM-facing tool contracts must explain otherwise opaque dictionary payloads."""
import ast
from pathlib import Path

import pytest


TOOLS = {
    'nutrition_capabilities': ('subject', 'scopes', 'operations'),
    'nutrition_search_foods': ('queries', 'complete', 'foods:read'),
    'nutrition_get_food': ('food_id', 'revision', 'foods:read'),
    'nutrition_create_food': ('spec', 'nutrients', 'definition', 'captured_at', 'command_id', 'foods:write'),
    'nutrition_add_personal_portion': ('food_id', 'portion', 'conversion_source', 'idempotency_key'),
    'nutrition_food_preferences': ('payload', 'food_id', 'idempotency_key', 'aliases'),
    'nutrition_portion_quantity': ('payload', 'food_id', 'revision', 'portion_id', 'multiplier'),
    'nutrition_log_meal': ('payload', 'food_revision', 'quantity', 'local_date', 'idempotency_key'),
    'nutrition_update_entry': ('payload', 'entry_id', 'expected_version', 'changes', 'idempotency_key'),
    'nutrition_list_entries': ('payload', 'start_date', 'end_date_exclusive', 'diary:read'),
    'nutrition_get_entry': ('entry_id', 'diary:read'),
    'nutrition_get_day_summary': ('local_date', 'diary:read'),
    'nutrition_capture_meal': ('spec', 'nutrients', 'evidence', 'captured_at', 'meal', 'command_id', 'needs_selection'),
}


@pytest.mark.parametrize('name', TOOLS)
def test_mcp_tool_documents_required_payload_and_permissions(name):
    source = Path(__file__).parents[1] / 'agent_adapter/hanutrition_agent/server.py'
    functions = {node.name: node for node in ast.parse(source.read_text()).body
                 if isinstance(node, ast.AsyncFunctionDef)}
    assert set(functions) == set(TOOLS), 'Keep exactly the existing 13 nutrition tools'
    description = ast.get_docstring(functions[name])
    assert description, f'{name} exposes an opaque payload without an LLM-facing contract'
    assert all(field in description for field in TOOLS[name]), description


@pytest.mark.parametrize('name', ['nutrition_create_food', 'nutrition_capture_meal'])
def test_mcp_nutrient_contract_states_reference_basis(name):
    source = Path(__file__).parents[1] / 'agent_adapter/hanutrition_agent/server.py'
    function = next(node for node in ast.parse(source.read_text()).body
                    if isinstance(node, ast.AsyncFunctionDef) and node.name == name)
    description = ast.get_docstring(function)
    assert 'per spec.basis' in description
    assert 'basis=400' in description
