"""Recipe repository. Worker-only; application owns transaction/auth.

A recipe is a named, owned composition of catalog foods (pinned food
revisions, quantities in the food's basis unit). Booking a recipe creates
one diary entry per component, each marked with a recipe snapshot
(recipe_id + recipe_name) so the badge survives recipe edits/deletes.
"""
from decimal import Decimal
from .catalog_validation import CatalogError, require, text, numeric
from .persistence import uid
from .storage import atomic

METRICS = ('energy_kcal', 'protein', 'fat', 'carbohydrate_available')


class RecipeRepository:
    def _resolve_components(self, subject, components):
        require(isinstance(components, list) and 1 <= len(components) <= 50)
        resolved = []
        for item in components:
            require(isinstance(item, dict) and set(item) <= {'food_id', 'quantity', 'unit'})
            require('food_id' in item and 'quantity' in item)
            text(item['food_id'])
            food = self.catalog_get(subject, item['food_id'])
            require(food['basis_status'] == 'known')
            unit = item.get('unit') or food['basis']['unit']
            require(unit == food['basis']['unit'])
            resolved.append(dict(
                food_id=item['food_id'],
                food_revision_id=food['revision_id'],
                name=food['name'],
                quantity_scaled=numeric(item['quantity'], positive=True, maximum='1000000'),
                unit=unit,
                basis_scaled=numeric(food['basis']['quantity'], positive=True, maximum='1000000'),
            ))
        return resolved

    def _component_view(self, comp, nutrients_by_code):
        def scaled(code):
            item = nutrients_by_code.get(code)
            if not item or item['value_scaled'] is None:
                return None
            return Decimal(item['value_scaled']) * Decimal(comp['quantity_scaled']) / (Decimal(comp['basis_scaled']) * 1000)
        view = dict(
            food_id=comp['food_id'],
            food_revision_id=comp['food_revision_id'],
            name=comp['name'],
            image_url=comp['image_url'],
            quantity=Decimal(comp['quantity_scaled']) / 1000,
            unit=comp['unit'],
        )
        for code in METRICS:
            view[code] = scaled(code)
        return view

    def recipe_get(self, subject, recipe_id):
        text(recipe_id)
        c = self.get_connection()
        row = c.execute('SELECT * FROM recipes WHERE id=? AND subject_id=?', (recipe_id, subject)).fetchone()
        if not row: raise CatalogError('not_found')
        components = []
        totals = {code: None for code in METRICS}
        for comp in c.execute('''SELECT rc.*, fr.food_id, fr.name, fr.basis_scaled, fr.basis_unit, fi.image_url
            FROM recipe_components rc JOIN food_revisions fr ON fr.id=rc.food_revision_id
            LEFT JOIN food_images fi ON fi.revision_id=rc.food_revision_id
            WHERE rc.recipe_id=? ORDER BY rc.position''', (recipe_id,)):
            nutrients = {n['code']: n for n in c.execute('SELECT code, value_scaled, status FROM food_nutrients WHERE food_revision_id=?', (comp['food_revision_id'],))}
            view = self._component_view(dict(comp), nutrients)
            components.append(view)
            for code in METRICS:
                if view[code] is not None:
                    totals[code] = (totals[code] or Decimal(0)) + view[code]
        return dict(
            recipe_id=row['id'], name=row['name'], servings=row['servings'],
            components=components,
            totals=totals,
            totals_per_serving={code: (value / row['servings'] if value is not None else None) for code, value in totals.items()},
            created_at=row['created_at'], updated_at=row['updated_at'],
        )

    def recipe_list(self, subject):
        rows = self.get_connection().execute('SELECT id FROM recipes WHERE subject_id=? ORDER BY name', (subject,)).fetchall()
        return dict(recipes=[self.recipe_get(subject, row[0]) for row in rows])

    @atomic
    def recipe_create(self, subject, name, servings, components):
        text(name); require(bool(name.strip()) and len(name) <= 200)
        require(type(servings) is int and 1 <= servings <= 20)
        resolved = self._resolve_components(subject, components)
        recipe_id = uid()
        c = self.get_connection()
        c.execute('INSERT INTO recipes(id,subject_id,name,servings) VALUES(?,?,?,?)', (recipe_id, subject, name.strip(), servings))
        for position, comp in enumerate(resolved):
            c.execute('INSERT INTO recipe_components(id,recipe_id,food_revision_id,quantity_scaled,unit,position) VALUES(?,?,?,?,?,?)',
                      (uid(), recipe_id, comp['food_revision_id'], comp['quantity_scaled'], comp['unit'], position))
        return self.recipe_get(subject, recipe_id)

    @atomic
    def recipe_update(self, subject, recipe_id, name, servings, components):
        text(recipe_id); text(name); require(bool(name.strip()) and len(name) <= 200)
        require(type(servings) is int and 1 <= servings <= 20)
        c = self.get_connection()
        if not c.execute('SELECT 1 FROM recipes WHERE id=? AND subject_id=?', (recipe_id, subject)).fetchone():
            raise CatalogError('not_found')
        resolved = self._resolve_components(subject, components)
        c.execute('UPDATE recipes SET name=?, servings=?, updated_at=CURRENT_TIMESTAMP WHERE id=? AND subject_id=?',
                  (name.strip(), servings, recipe_id, subject))
        c.execute('DELETE FROM recipe_components WHERE recipe_id=?', (recipe_id,))
        for position, comp in enumerate(resolved):
            c.execute('INSERT INTO recipe_components(id,recipe_id,food_revision_id,quantity_scaled,unit,position) VALUES(?,?,?,?,?,?)',
                      (uid(), recipe_id, comp['food_revision_id'], comp['quantity_scaled'], comp['unit'], position))
        return self.recipe_get(subject, recipe_id)

    @atomic
    def recipe_delete(self, subject, recipe_id):
        text(recipe_id)
        c = self.get_connection()
        if not c.execute('SELECT 1 FROM recipes WHERE id=? AND subject_id=?', (recipe_id, subject)).fetchone():
            raise CatalogError('not_found')
        c.execute('DELETE FROM recipe_components WHERE recipe_id=?', (recipe_id,))
        c.execute('DELETE FROM recipes WHERE id=? AND subject_id=?', (recipe_id, subject))
        return dict(deleted=True, recipe_id=recipe_id)

    @atomic
    def recipe_book(self, subject, actor, recipe_id, local_date, meal_type, timezone_name, *, multiplier=1, occurred_at=None, note=None):
        recipe = self.recipe_get(subject, recipe_id)
        factor = numeric(multiplier, positive=True, maximum='1000000')
        entry_ids = []
        for comp in recipe['components']:
            quantity = comp['quantity'] * Decimal(factor) / Decimal(1000)
            result = self.diary_write(subject, actor, 'create_entry', dict(
                food_id=comp['food_id'], food_revision=comp['food_revision_id'],
                quantity=quantity, unit=comp['unit'], local_date=local_date,
                meal_type=meal_type, occurred_at=occurred_at, note=note,
                recipe=dict(id=recipe_id, name=recipe['name'])), timezone_name)
            entry_ids.append(result['entry_id'])
        return dict(recipe_id=recipe_id, entry_ids=entry_ids, count=len(entry_ids))
