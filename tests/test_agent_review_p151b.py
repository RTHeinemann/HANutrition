"""F32/F33 regression contracts, initially run against 9bddb124 (RED)."""
import pytest

from test_agent_review_p151a import run_case
from test_catalog import n, portion


EVIDENCE = dict(kind='label', source='Synthetic review label', captured_at='2026-12-22')
MEAL = dict(meal_type='lunch', local_date='2026-12-22')


async def counts(rt):
    return await rt.worker(lambda: tuple(
        rt.db.get_connection().execute('SELECT count(*) FROM ' + table).fetchone()[0]
        for table in ('foods', 'diary_entries', 'diary_entry_revisions')
    ))


async def personal_pizza(rt, subject, call):
    spec = dict(name='Pizza Peragia', variant={'diameter_cm': 24},
                nutrients={'energy_kcal': n(250, 'energy_kcal')})
    created = await call('foods/ensure', **spec, idempotency_key='pizza')
    food = created['data']['food']
    await rt.worker(lambda: rt.db.catalog_preferences(
        subject, food['food_id'], portions=[portion('Ganze Pizza', 400)]))
    food = await rt.worker(lambda: rt.db.catalog_get(subject, food['food_id']))
    assert food['portions'] == []
    return spec, food


@pytest.mark.parametrize('quantity,unit', [(650, 'g'), (400, 'ml')])
def test_f32_personal_product_conflict_no_booking(modules, tmp_path, quantity, unit):
    async def check(rt, subject, call, unused, workflow):
        spec, food = await personal_pizza(rt, subject, call)
        requested = {**spec, 'portions': [portion('Ganze Pizza', quantity, unit)]}
        before = await counts(rt)
        # Both entry points must make the same central identity decision.
        ensured = await call('foods/ensure', **requested, idempotency_key='conflict')
        captured = await workflow.capture(subject, requested, EVIDENCE,
                                          {**MEAL, 'portion_label': 'Ganze Pizza'}, 'capture')
        for result in (ensured['data'], captured):
            assert result['status'] == 'needs_selection', result
            candidate = next(c for c in result['candidates'] if c['food_id'] == food['food_id'])
            assert 'personal_portion_conflict' in candidate['differences']
            assert candidate['product_portions'] == []
            assert candidate['personal_portions'][0]['id'] == food['personal']['portions'][0]['id']
            assert candidate['personal_portions'][0]['selectable'] is True
            assert candidate['requested_portions'][0]['quantity'] == quantity
            assert candidate['requested_portions'][0]['unit'] == unit
        assert await counts(rt) == before
        assert await rt.worker(lambda: rt.db.catalog_get(subject, food['food_id'])) == food
    run_case(modules, tmp_path, check)


@pytest.mark.parametrize('multiplier,expected', [(1, 400), (.5, 200)])
def test_f32_compatible_personal_portion_and_multiplier(modules, tmp_path, multiplier, expected):
    async def check(rt, subject, call, unused, workflow):
        spec, food = await personal_pizza(rt, subject, call)
        result = await workflow.capture(subject, {**spec, 'portions': [portion('Ganze Pizza', 400)]},
                                        EVIDENCE, {**MEAL, 'portion_label': 'Ganze Pizza',
                                                   'multiplier': multiplier}, 'compatible')
        assert result['status'] == 'booked', result
        assert result['food']['food_id'] == food['food_id']
        entry = (await call('diary/get_entry', entry_id=result['entry']['entry_id']))['data']
        assert (entry['quantity'], entry['multiplier']) == (expected, multiplier)
        assert entry['portion_id'] == food['personal']['portions'][0]['id']
        assert entry['nutrients']['energy_kcal']['value'] == expected * 2.5
        fresh=await rt.worker(lambda: rt.db.catalog_get(subject, food['food_id']))
        # Booking flips the derived 'used' flag; everything else is snapshot-identical.
        assert fresh.pop('used') is True and food.pop('used') is False
        assert fresh == food
    run_case(modules, tmp_path, check)


def test_f32_different_labels_do_not_conflict(modules, tmp_path):
    async def check(rt, subject, call, unused, workflow):
        spec, food = await personal_pizza(rt, subject, call)
        result = (await call('foods/ensure', **{**spec, 'portions': [portion('Familienpizza', 650)]},
                             idempotency_key='different-label'))['data']
        assert result['status'] == 'reused' and result['food']['food_id'] == food['food_id']
        assert await rt.worker(lambda: rt.db.catalog_get(subject, food['food_id'])) == food
    run_case(modules, tmp_path, check)


@pytest.mark.parametrize('state', ['stale', 'retired'])
def test_f32_unselectable_portions_not_used_or_changed(modules, tmp_path, state):
    async def check(rt, subject, call, unused, workflow):
        spec, food = await personal_pizza(rt, subject, call)
        # A previous diary snapshot must survive a basis change or retirement.
        booked = await workflow.capture(subject, spec, EVIDENCE,
                                        {**MEAL, 'portion_label': 'Ganze Pizza'}, 'historic')
        assert booked['status'] == 'booked'
        historical = (await call('diary/get_entry', entry_id=booked['entry']['entry_id']))['data']
        if state == 'stale':
            await rt.worker(lambda: rt.db.catalog_update(subject, food['food_id'], 1, basis=200,
                                                         nutrients={'energy_kcal': n(500, 'energy_kcal')}))
            spec = {**spec, 'basis': 200, 'nutrients': {'energy_kcal': n(500, 'energy_kcal')}}
            old = await rt.worker(lambda: rt.db.catalog_get(subject, food['food_id'], food['revision_id']))
            assert old['personal']['portions'][0]['selectable'] is True
        else:
            await rt.worker(lambda: rt.db.catalog_preferences(subject, food['food_id'], portions=[]))
        current = await rt.worker(lambda: rt.db.catalog_get(subject, food['food_id']))
        assert current['personal']['portions'][0]['status'] == state
        before = await counts(rt)
        request = {**spec, 'portions': [portion('Ganze Pizza', 650)]}
        ensured = (await call('foods/ensure', **request, idempotency_key='not-selectable'))['data']
        assert ensured['status'] == 'reused', ensured
        result = await workflow.capture(subject, request, EVIDENCE,
                                        {**MEAL, 'portion_label': 'Ganze Pizza'}, 'not-selectable')
        assert result['status'] == 'food_ready_needs_portion', result
        assert await counts(rt) == before
        assert await rt.worker(lambda: rt.db.catalog_get(subject, food['food_id'])) == current
        assert (await call('diary/get_entry', entry_id=booked['entry']['entry_id']))['data'] == historical
    run_case(modules, tmp_path, check)


def test_f32_compatible_revision_carries_personal_conflict(modules, tmp_path):
    async def check(rt, subject, call, unused, workflow):
        spec, food = await personal_pizza(rt, subject, call)
        await rt.worker(lambda: rt.db.catalog_update(subject, food['food_id'], 1, name='Pizza Peragia neu'))
        result = (await call('foods/ensure', **{**spec, 'name': 'Pizza Peragia neu',
                                               'portions': [portion('Ganze Pizza', 650)]},
                             idempotency_key='carried'))['data']
        assert result['status'] == 'needs_selection', result
        assert 'personal_portion_conflict' in result['candidates'][0]['differences']
    run_case(modules, tmp_path, check)


@pytest.mark.parametrize('requested_name', ['Orangensaft', 'Haferdrink'])
def test_f33_barcode_brand_conflict_no_booking_or_create(modules, tmp_path, requested_name):
    async def check(rt, subject, call, unused, workflow):
        spec = dict(name='Haferdrink', unit='ml', metadata={'brand': 'Marke A', 'barcode': '00111111'},
                    nutrients={'energy_kcal': n(40, 'energy_kcal')})
        food = (await call('foods/ensure', **spec, idempotency_key='oat'))['data']['food']
        requested = {**spec, 'name': requested_name, 'metadata': {'brand': 'Marke B', 'barcode': '00111111'},
                     'nutrients': {'energy_kcal': n(50, 'energy_kcal')}}
        before = await counts(rt)
        ensured = (await call('foods/ensure', **requested, idempotency_key='juice'))['data']
        captured = await workflow.capture(subject, requested, EVIDENCE,
                                          {**MEAL, 'quantity': 250, 'unit': 'ml'}, 'juice')
        for result in (ensured, captured):
            assert result['status'] == 'needs_selection', result
            candidate = result['candidates'][0]
            assert 'brand_conflict' in candidate['differences']
            assert candidate['brand'] == 'Marke A'
            assert candidate['requested_identity'] == dict(name=requested_name, brand='Marke B', barcode='00111111')
        assert await counts(rt) == before
        assert await rt.worker(lambda: rt.db.catalog_get(subject, food['food_id'])) == food
    run_case(modules, tmp_path, check)


@pytest.mark.parametrize('existing_brand,requested_brand,requested_name', [
    ('Marke A', None, 'Hafer Drink'),
    (None, 'Marke B', 'Haferdrink Barista'),
    (None, None, 'Hafer-Drink'),
    ('Marke A', 'MARKE-A', 'Hafer Drink Original'),
    ('Marke A', 'Marke A', 'Mein Frühstücksdrink'),
])
def test_f33_barcode_tolerates_missing_brand_and_name_variants(
        modules, tmp_path, existing_brand, requested_brand, requested_name):
    async def check(rt, subject, call, unused, workflow):
        spec = dict(name='Haferdrink', unit='ml', metadata={'brand': existing_brand, 'barcode': '00111111'},
                    nutrients={'energy_kcal': n(40, 'energy_kcal')})
        food = (await call('foods/ensure', **spec, idempotency_key='oat'))['data']['food']
        await rt.worker(lambda: rt.db.catalog_preferences(subject, food['food_id'], aliases=['Mein Frühstücksdrink']))
        before = await counts(rt)
        result = await workflow.capture(subject, {**spec, 'name': requested_name,
                                                   'metadata': {'brand': requested_brand, 'barcode': '00111111'}},
                                        EVIDENCE, {**MEAL, 'quantity': 250, 'unit': 'ml'}, 'compatible')
        assert result['status'] == 'booked', result
        assert result['food']['food_id'] == food['food_id']
        entry = (await call('diary/get_entry', entry_id=result['entry']['entry_id']))['data']
        assert (entry['quantity'], entry['unit'], entry['nutrients']['energy_kcal']['value']) == (250, 'ml', 100)
        assert (await counts(rt))[0] == before[0]
    run_case(modules, tmp_path, check)
