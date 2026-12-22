"""Explicit personal-state publication; never restore private historic state."""
from homeassistant.components.sensor import SensorEntity
from .const import DOMAIN
from .authorization import AccessDenied, resolved

VISIBILITY_WARNING = (
    "Personal sensor values are published into HA state and history and may be "
    "visible to other HA users, integrations, dashboards and recorders. "
    "Revocation cannot erase previously recorded copies."
)


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Trusted config only, opt-in and explicit warning acknowledgement required.

    No UI identity binding in P1.2: an unbound configured actor still fails closed.
    """
    options = getattr(config_entry, "options", {}) if config_entry else {}
    if (options.get("personal_sensors") is not True
            or options.get("acknowledge_global_visibility") is not True):
        async_add_entities([])
        return
    actor, subject = options.get("sensor_actor"), options.get("sensor_subject")
    if not isinstance(actor, str) or not isinstance(subject, str):
        async_add_entities([])
        return
    async_add_entities([PersonalCaloriesSensor(hass, actor, subject)], True)


class PersonalCaloriesSensor(SensorEntity):
    """Cached value only; authorization and SQLite happen during async update."""
    _attr_native_unit_of_measurement = "kcal"
    _attr_name = "HANutrition personal calories"
    _attr_native_value = None
    _attr_available = False

    def __init__(self, hass, actor, subject):
        self.hass = hass
        self.actor, self.subject = actor, subject
        self._attr_unique_id = f"{DOMAIN}_{subject}_calories"

    @property
    def native_value(self):
        return self._attr_native_value

    async def async_update(self):
        self._attr_available = False
        self._attr_native_value = None
        runtime = self.hass.data.get(DOMAIN, {}).get("runtime")
        if runtime is None:
            return
        async with runtime.lock:
            if not runtime.loaded:
                return
            try:
                identity = await runtime.authorizer.authorize(
                    self.hass, self.actor, self.subject, "diary_list")
                # State publication is human opt-in only, not an agent grant.
                if identity.kind != "human" or identity.subject != self.subject:
                    return
                legacy_row = await resolved(runtime.authorizer.identities.legacy_row(self.subject))
                def read():
                    from datetime import datetime
                    from zoneinfo import ZoneInfo
                    zone=getattr(getattr(self.hass,'config',None),'time_zone','UTC')
                    day=datetime.now(ZoneInfo(zone)).date().isoformat()
                    db=runtime.db;c=db.get_connection()
                    subject=self.subject
                    if not c.execute('SELECT 1 FROM subjects WHERE id=?',(subject,)).fetchone():
                        # Trusted legacy identity adapter supplies the bound row; never
                        # accept a display name as a binding.
                        row=legacy_row
                        target=c.execute('SELECT id FROM subjects WHERE legacy_user_id=?',(row,)).fetchone()
                        if not target:return None
                        subject=target[0]
                    metric=db.diary_day_summary(subject,day)['metrics']['energy_kcal']
                    self._attr_extra_state_attributes={'quality':'known_partial' if metric['known_sum'] is not None else 'legacy_unverified','complete':metric['complete']}
                    if metric['known_sum'] is not None:return metric['known_sum']
                    # Compatibility evidence only, explicitly unverified; never
                    # promoted to the application's known_sum or used in new entries.
                    values=c.execute("SELECT n.consumed_exact FROM diary_entries e JOIN diary_entry_revisions r ON r.entry_id=e.id AND r.revision=e.current_revision JOIN diary_snapshot_nutrients n ON n.entry_revision_id=r.id WHERE e.subject_id=? AND r.local_date=? AND e.deleted_at IS NULL AND n.code='energy_kcal' AND n.status='legacy_unverified' AND n.consumed_exact IS NOT NULL",(subject,day)).fetchall()
                    from decimal import Decimal
                    return sum(Decimal(r[0]) for r in values) if values else None
                self._attr_native_value = await runtime.worker(read)
                self._attr_available = True
            except AccessDenied:
                return
