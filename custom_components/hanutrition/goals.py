"""Goals repository. Worker-only; application owns transaction/auth.

Goal revisions are immutable, non-overlapping date ranges per subject
(DB trigger ``goals_no_overlap``). A revision carries one value per metric:
mode ``minimum`` / ``maximum`` / ``range`` / ``target`` with scaled
min/max bounds. ``target`` stores its value in ``minimum_scaled`` (schema
CHECK allows no maximum for targets). Values are stored in the metric's
canonical unit: kcal for energy_kcal, g otherwise — matching the catalog.
"""
import sqlite3
from decimal import Decimal

from .catalog_validation import CatalogError, require, text, numeric
from .integrity import canonical_date
from .persistence import uid, scaled
from .storage import atomic

# metric -> canonical unit. Kept to nutrient codes the catalog already
# supports; a goal metric must scale the same way as diary consumption.
METRIC_UNITS = {
    'energy_kcal': 'kcal',
    'protein': 'g',
    'fat': 'g',
    'carbohydrate_available': 'g',
    'carbohydrate_total': 'g',
    'fiber': 'g',
    'sugars': 'g',
    'saturated_fat': 'g',
    'salt': 'g',
    'sodium': 'g',
    'alcohol': 'g',
}
MODES = ('minimum', 'maximum', 'range', 'target')


def _decode(value_scaled):
    return None if value_scaled is None else float(Decimal(value_scaled) / 1000)


class GoalsRepository:
    def _goal_view(self, row, values):
        return dict(
            goal_revision_id=row['id'],
            valid_from=row['valid_from'],
            valid_until=row['valid_until'],
            actor_id=row['actor_id'],
            reason=row['reason'],
            values={
                metric: dict(
                    mode=item['mode'],
                    minimum=_decode(item['minimum_scaled']),
                    maximum=_decode(item['maximum_scaled']),
                    unit=METRIC_UNITS[metric],
                )
                for metric, item in values.items()
            },
        )

    def _values_for(self, goal_revision_id):
        c = self.get_connection()
        return {
            row['metric']: dict(row)
            for row in c.execute(
                'SELECT metric, mode, minimum_scaled, maximum_scaled FROM goal_values WHERE goal_revision_id=?',
                (goal_revision_id,))
        }

    def _bound(self, subject):
        if not self.get_connection().execute(
                "SELECT 1 FROM subjects WHERE id=? AND status='bound'", (subject,)).fetchone():
            raise CatalogError('not_found')

    @atomic
    def goal_set(self, subject, actor, valid_from, values, valid_until=None, reason=None):
        canonical_date(valid_from)
        if valid_until is not None:
            canonical_date(valid_until)
            require(valid_until > valid_from)
        require(isinstance(values, dict) and 1 <= len(values) <= len(METRIC_UNITS))
        normalized = {}
        for metric, item in values.items():
            require(metric in METRIC_UNITS)
            require(isinstance(item, dict) and set(item) <= {'mode', 'minimum', 'maximum'})
            mode = item.get('mode')
            require(mode in MODES)
            minimum = item.get('minimum')
            maximum = item.get('maximum')
            if minimum is not None:
                numeric(minimum)
            if maximum is not None:
                numeric(maximum)
            if mode in ('minimum', 'target'):
                require(minimum is not None)
            if mode in ('maximum', 'range'):
                require(maximum is not None)
            if mode == 'target':
                require(maximum is None)
            if mode == 'range':
                require(minimum is not None and maximum is not None and minimum <= maximum)
            normalized[metric] = dict(
                mode=mode,
                minimum=None if minimum is None else scaled(minimum),
                maximum=None if maximum is None else scaled(maximum),
            )
        if reason is not None:
            text(reason)
        self._bound(subject)
        identifier = uid()
        c = self.get_connection()
        try:
            c.execute('INSERT INTO goal_revisions VALUES(?,?,?,?,?,?)',
                      (identifier, subject, valid_from, valid_until, actor,
                       reason or 'Ziel gesetzt'))
            for metric, item in normalized.items():
                c.execute('INSERT INTO goal_values VALUES(?,?,?,?,?)',
                          (identifier, metric, item['mode'], item['minimum'], item['maximum']))
        except sqlite3.IntegrityError as error:
            # goals_no_overlap trigger (or duplicate valid_from) -> conflict.
            raise CatalogError('conflict') from error
        row = c.execute('SELECT * FROM goal_revisions WHERE id=?', (identifier,)).fetchone()
        return self._goal_view(row, self._values_for(identifier))

    def goal_get(self, subject, local_date):
        canonical_date(local_date)
        self._bound(subject)
        row = self.get_connection().execute(
            '''SELECT * FROM goal_revisions WHERE subject_id=? AND valid_from<=?
               AND (valid_until IS NULL OR ?<valid_until)''',
            (subject, local_date, local_date)).fetchone()
        return dict(local_date=local_date,
                    goal=None if row is None else self._goal_view(row, self._values_for(row['id'])))

    def goal_list(self, subject):
        self._bound(subject)
        c = self.get_connection()
        return dict(goals=[
            self._goal_view(row, self._values_for(row['id']))
            for row in c.execute(
                'SELECT * FROM goal_revisions WHERE subject_id=? ORDER BY valid_from DESC',
                (subject,))
        ])
