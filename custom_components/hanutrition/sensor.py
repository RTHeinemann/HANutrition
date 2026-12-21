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
                row = await resolved(runtime.authorizer.identities.legacy_row(self.subject))
                if not isinstance(row, int) or row <= 0:
                    return
                def read():
                    from datetime import date
                    result = runtime.db.get_connection().execute(
                        "SELECT COALESCE(SUM(e.calories),0) FROM meals m "
                        "JOIN food_entries e ON e.meal_id=m.id WHERE m.user_id=? AND m.meal_date=?",
                        (row, date.today().isoformat())).fetchone()
                    return float(result[0])
                self._attr_native_value = await runtime.worker(read)
                self._attr_available = True
            except AccessDenied:
                return
