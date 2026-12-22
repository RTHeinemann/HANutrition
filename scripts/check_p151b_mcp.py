"""F32/F33 through the official MCP stdio client and disposable HA fixture."""
import json


async def check_conflicts(tool, control, fixture):
    evidence = dict(kind='label', source='Synthetic F32/F33 label', captured_at='2026-12-22')
    meal = dict(meal_type='lunch', local_date='2026-12-22')
    personal = dict(label='Ganze Pizza', quantity=400, unit='g', conversion_source='Synthetic personal portion')
    pizza_spec = dict(name='F32Persönlich', metadata={'brand': 'ReviewF32'},
                      variant={'diameter_cm': 24},
                      nutrients={'energy_kcal': dict(value=250, status='known', unit='kcal', definition='energy_kcal')})
    created = await tool('nutrition_create_food', spec=pizza_spec, evidence=evidence, command_id='f32-food')
    assert created['data']['status'] == 'created', created
    food = created['data']['food']
    added = await tool('nutrition_add_personal_portion', food_id=food['food_id'], portion=personal,
                       idempotency_key='f32-personal')
    assert 'data' in added, added
    original = await tool('nutrition_get_food', food_id=food['food_id'], revision=food['revision_id'])
    assert original['data']['portions'] == []
    before_personal = await control('p151_counts')
    conflict = await tool('nutrition_capture_meal',
                          spec={**pizza_spec, 'portions': [{**personal, 'quantity': 650}]},
                          evidence=evidence, meal={**meal, 'portion_label': personal['label']}, command_id='f32-conflict')
    assert conflict['status'] == 'needs_selection', conflict
    candidate = next(c for c in conflict['candidates'] if c['food_id'] == food['food_id'])
    assert 'personal_portion_conflict' in candidate['differences']
    assert candidate['product_portions'] == []
    assert candidate['personal_portions'][0]['quantity'] == 400
    assert candidate['personal_portions'][0]['selectable'] is True
    assert candidate['requested_portions'][0]['quantity'] == 650
    after_personal = await control('p151_counts')
    assert after_personal == before_personal
    unchanged = await tool('nutrition_get_food', food_id=food['food_id'], revision=food['revision_id'])
    assert unchanged['data'] == original['data']

    oat = dict(name='F33Haferdrink', unit='ml', metadata={'brand': 'Marke A', 'barcode': '00111111'},
               nutrients={'energy_kcal': dict(value=40, status='known', unit='kcal', definition='energy_kcal')})
    created_oat = await tool('nutrition_create_food', spec=oat, evidence=evidence, command_id='f33-food')
    assert created_oat['data']['status'] == 'created', created_oat
    saved_oat = created_oat['data']['food']
    before_brand = await control('p151_counts')
    brand_conflict = await tool('nutrition_capture_meal',
                                spec={**oat, 'name': 'F33Orangensaft',
                                      'metadata': {'brand': 'Marke B', 'barcode': '00111111'},
                                      'nutrients': {'energy_kcal': {**oat['nutrients']['energy_kcal'], 'value': 50}}},
                                evidence=evidence, meal={**meal, 'quantity': 250, 'unit': 'ml'}, command_id='f33-conflict')
    assert brand_conflict['status'] == 'needs_selection', brand_conflict
    candidate = brand_conflict['candidates'][0]
    assert candidate['differences'] == ['brand_conflict']
    assert candidate['brand'] == 'Marke A' and candidate['requested_identity']['brand'] == 'Marke B'
    after_brand = await control('p151_counts')
    assert after_brand == before_brand
    unchanged_oat = await tool('nutrition_get_food', food_id=saved_oat['food_id'], revision=saved_oat['revision_id'])
    assert unchanged_oat['data'] == saved_oat

    half = await tool('nutrition_capture_meal', spec={**pizza_spec, 'portions': [personal]}, evidence=evidence,
                      meal={**meal, 'portion_label': personal['label'], 'multiplier': .5}, command_id='f32-compatible-half')
    assert half['status'] == 'booked', half
    entry = await tool('nutrition_get_entry', entry_id=half['entry']['entry_id'])
    assert entry['data']['quantity'] == 200 and entry['data']['nutrients']['energy_kcal']['value'] == 500
    assert entry['data']['portion_id'] == added['data']['portion']['id']
    (fixture / 'p151b-proof.json').write_text(json.dumps(dict(
        personal_conflict=conflict, personal_counts=dict(before=before_personal, after=after_personal),
        brand_conflict=brand_conflict, brand_counts=dict(before=before_brand, after=after_brand),
        compatible_half=dict(quantity=entry['data']['quantity'], energy_kcal=entry['data']['nutrients']['energy_kcal']['value'])
    ), ensure_ascii=False, indent=2))
    print('REAL_MCP_P151B_PERSONAL_PRODUCT_AND_BARCODE_BRAND_CONFLICT_NO_WRITES_PASS')
    print('REAL_MCP_P151B_COMPATIBLE_PERSONAL_HALF_PASS')
