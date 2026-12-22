"""stdio MCP entry point. Install separately; never imported by HA."""
import os
from mcp.server.fastmcp import FastMCP
from .client import Client
from .workflow import Workflow

server=FastMCP('HANutrition agent')
client=Client(os.environ['HN_HA_URL'],os.environ['HN_HA_TOKEN'],os.environ.get('HN_SUBJECTS','').split(','),os.environ.get('HN_FOOD_WRITES')=='true',os.environ.get('HN_DIARY_WRITES')=='true')
workflow=Workflow(client)

@server.tool()
async def nutrition_capabilities(subject:str):
    """FIRST call for the explicit subject: get current effective scopes and operations.
    Visible tools do not imply write permission. Check this response before work;
    foods:read/diary:read do NOT permit creating foods or booking meals.
    """
    return await client.request(subject,'capabilities',{})
@server.tool()
async def nutrition_search_foods(subject:str,queries:list[str]):
    """Exhaustive visible food search, requires foods:read. queries is a string list,
    e.g. ["", "Peragia", "restaurant", "barcode"]. Includes all pages; only
    data.complete=true is a completed search. Errors are NOT an empty catalog.
    Returns candidate food_id/revision_id, not authorization to book fuzzy matches.
    """
    return await workflow.search(subject,queries)
@server.tool()
async def nutrition_get_food(subject:str,food_id:str,revision:str):
    """Read exact food_id and revision from a search result, requires foods:read.
    revision is the concrete revision_id STRING, not a revision number or 'current'.
    Returns basis, nutrients, product portions and personal portions with selectable
    status. Compare product type even when barcode/brand match (F34).
    """
    return await client.request(subject,'foods/get',dict(food_id=food_id,revision=revision))
@server.tool()
async def nutrition_create_food(subject:str,spec:dict,evidence:dict,command_id:str):
    """Ensure a private food after full search; requires foods:read+foods:write and
    enabled adapter food writes. spec requires name and nutrients, for example:
    {"name":"Example","nutrients":{"energy_kcal":{"value":120,"status":"known",
    "unit":"kcal","definition":"energy_kcal"}}}. Optional basis=100, unit=g|ml,
    metadata={brand?,barcode?}; barcode belongs in metadata and remains a string.
    Other nutrient codes protein/fat/carbohydrate_available use unit g and matching
    definition. Unknown values: status missing, value null; never fabricate zero.
    evidence REQUIRES {kind:label|estimate,source:short text,captured_at:YYYY-MM-DD};
    optional method/uncertainty. Estimated nutrients require status estimated AND
    method on EACH value. No image/base64/unknown evidence fields. command_id is a
    stable nonblank ID for this intent; retries keep identical ID and payload.
    Returns data.status created/reused/needs_selection. Never overwrite a conflict.
    All nutrient values are per spec.basis in spec.unit (defaults: 100 g), NOT
    per requested meal. Whole-pizza estimate 820 kcal for 400 g: set basis=400,
    unit=g and energy_kcal.value=820. Do NOT store 820 with basis=100 then book
    400 g. HANutrition normalizes and computes consumed nutrients. Read back the
    food basis/normalized_nutrients before booking; never silently rescale values.
    """
    return await workflow.create(subject,spec,evidence,command_id)
@server.tool()
async def nutrition_add_personal_portion(subject:str,food_id:str,portion:dict,idempotency_key:str):
    """Append a personal portion without replacing existing portions, foods:read+write.
    food_id is an existing food. portion requires {label,quantity,unit:g|ml,
    conversion_source}, e.g. {label:"Schale",quantity:250,unit:"g",
    conversion_source:"gemessen"}. Requires nonblank stable idempotency_key.
    Returns data.portion (including id) and food_revision. A diameter is not mass.
    """
    return await client.request(subject,'foods/add_portion',dict(food_id=food_id,portion=portion,idempotency_key=idempotency_key))
@server.tool()
async def nutrition_food_preferences(subject:str,payload:dict):
    """Set personal favorites/aliases, requires foods:write. payload requires food_id
    and stable idempotency_key, optional favorite:boolean, aliases:list[str],
    portions:list[portion]. IMPORTANT: portions REPLACES active personal portions;
    use nutrition_add_personal_portion to append without retiring existing ones.
    """
    return await client.request(subject,'foods/preferences',payload)
@server.tool()
async def nutrition_portion_quantity(subject:str,payload:dict):
    """Server-side portion arithmetic, requires foods:read. payload requires
    {food_id,revision,portion_id}, optional multiplier (default 1, e.g. 0.5).
    revision is a concrete revision_id string. Returns data.quantity, unit and
    food_revision_id. Never convert g to ml or diameter to mass yourself.
    """
    return await client.request(subject,'foods/portion_quantity',payload)
@server.tool()
async def nutrition_log_meal(subject:str,payload:dict):
    """Book an exact selected food, requires diary:write and adapter diary writes.
    payload REQUIRES {food_id,food_revision,quantity,unit:g|ml,local_date:YYYY-MM-DD,
    meal_type:breakfast|lunch|dinner|snack,idempotency_key}. food_revision must be
    the concrete revision_id STRING returned by get/search, never a number.
    Optional portion_id,multiplier,occurred_at,note. Explicit portion_id is
    authoritative; the server computes amount from it and multiplier (default 1).
    Same idempotency_key+same payload replays; changed intent needs a new key.
    Only data.entry_id confirms success. No implicit food creation here.
    """
    return await client.request(subject,'diary/create_entry',payload)
@server.tool()
async def nutrition_update_entry(subject:str,payload:dict):
    """Correct an existing entry, requires diary:write. FIRST get the current entry.
    payload REQUIRES {entry_id,expected_version:positive integer,changes:object,
    idempotency_key}. changes may include quantity,unit,portion_id,multiplier,
    local_date,meal_type,note,occurred_at. Use explicit portion_id+multiplier for
    a portion change; free quantity changes remove a prior portion binding.
    A food change REQUIRES both food_id AND concrete food_revision. History stays
    immutable; version conflict requires rereading, not inserting another entry.
    """
    return await client.request(subject,'diary/update_entry',payload)
@server.tool()
async def nutrition_list_entries(subject:str,payload:dict):
    """Read diary entries, requires diary:read. payload REQUIRES start_date and
    end_date_exclusive in YYYY-MM-DD (half-open, max 366 days), optional limit<=200
    and cursor for the next page. Returns entries with entry_id, version,
    food_revision, copied name, quantity, nutrients and portion binding.
    """
    return await client.request(subject,'diary/list',payload)
@server.tool()
async def nutrition_get_entry(subject:str,entry_id:str):
    """Read the current entry by entry_id, requires diary:read. Returns data.version
    for update_entry.expected_version, saved food_revision, quantity, portion_id,
    multiplier and the historical nutrient snapshot. No new booking is made.
    """
    return await client.request(subject,'diary/get_entry',dict(entry_id=entry_id))
@server.tool()
async def nutrition_get_day_summary(subject:str,local_date:str):
    """Read server-calculated daily totals, requires diary:read. local_date must be
    YYYY-MM-DD in the HA timezone. Returns known_sum, complete, missing_count,
    estimated_count for calories and macros. Missing does not mean zero.
    """
    return await client.request(subject,'diary/day_summary',dict(local_date=local_date))
@server.tool()
async def nutrition_capture_meal(subject:str,spec:dict,evidence:dict,meal:dict,command_id:str,queries:list[str]|None=None):
    """Search/reuse/ensure food and book with persistent whole-command idempotency.
    Requires foods:read+diary:write; creation additionally foods:write and food
    switch, booking diary switch. FIRST check capabilities and product identity.
    spec REQUIRES name,nutrients. Nutrient example: {energy_kcal:{value:250,
    status:estimated,unit:kcal,definition:energy_kcal,method:"explicit estimate"}}.
    Optional metadata={brand?,barcode?}, unit=g|ml, basis=100,
    portions=[{label,quantity,unit,conversion_source}], variant={diameter_cm?}.
    evidence REQUIRES {kind:label|estimate,source:short text,captured_at:YYYY-MM-DD};
    optional method,uncertainty. Every estimated nutrient needs its own method.
    meal REQUIRES local_date:YYYY-MM-DD,meal_type:breakfast|lunch|dinner|snack
    AND either quantity+unit or an exact portion_label; multiplier optional.
    command_id is one stable nonblank ID per intent. Retry with IDENTICAL payload
    and command_id; new meal/changed decision uses a NEW ID. queries optional list.
    needs_selection means ASK, no booking. food_ready_diary_failed means food
    exists: retry returned resume.payload via nutrition_log_meal, not new food.
    Report success only with entry reference. Never ignore semantic conflicts (F34).
    Nutrient values are per spec.basis in spec.unit, never implicitly per portion.
    Example: total 820 kcal estimated for 400 g means basis=400, unit=g, value=820;
    with basis=100 the value would instead be per 100 g. Let HANutrition perform
    normalization/consumption arithmetic, then read nutrition_get_entry and report
    its actual stored nutrients. A stored result mismatch is not a success.
    """
    return await workflow.capture(subject,spec,evidence,meal,command_id,queries)

def main():server.run(transport='stdio')
if __name__=='__main__':main()
