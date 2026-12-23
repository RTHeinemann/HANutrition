"""HANutrition services for manual meal logging."""

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv
import voluptuous as vol

from .const import DOMAIN, MEAL_TYPES
from .database import FOOD_DATABASE

# Service schemas
SERVICE_LOG_MEAL_SCHEMA = vol.Schema({
    vol.Required("subject"): cv.string,
    vol.Required("meal_type"): vol.In(MEAL_TYPES),
    vol.Optional("food_name"): cv.string,
    vol.Optional("calories", default=0): cv.positive_float,
    vol.Optional("protein", default=0): cv.positive_float,
    vol.Optional("carbs", default=0): cv.positive_float,
    vol.Optional("fat", default=0): cv.positive_float,
    vol.Optional("serving_g", default=100): cv.positive_float,
    vol.Optional("quantity", default=1): cv.positive_float,
    vol.Optional("notes"): cv.string,
})

SERVICE_ADD_FOOD_SCHEMA = vol.Schema({
    vol.Required("subject"): cv.string,
    vol.Required("food_name"): cv.string,
    vol.Required("calories"): cv.positive_float,
    vol.Required("protein"): cv.positive_float,
    vol.Required("carbs"): cv.positive_float,
    vol.Required("fat"): cv.positive_float,
    vol.Optional("serving_g", default=100): cv.positive_float,
})

SERVICE_LOG_QUICK_SCHEMA = vol.Schema({
    vol.Required("subject"): cv.string,
    vol.Required("food_name"): cv.string,
    vol.Optional("quantity", default=1): cv.positive_float,
})

# Service descriptors for frontend
SERVICE_DESCRIPTORS = [
    {
        "name": "log_meal",
        "description": "Log a meal with nutritional info",
        "fields": [
            {"name": "subject", "type": "text"},
            {"name": "meal_type", "type": "select", "options": MEAL_TYPES},
            {"name": "food_name", "type": "text"},
            {"name": "calories", "type": "number"},
            {"name": "protein", "type": "number"},
            {"name": "carbs", "type": "number"},
            {"name": "fat", "type": "number"},
            {"name": "serving_g", "type": "number"},
            {"name": "quantity", "type": "number"},
            {"name": "notes", "type": "text"},
        ],
    },
    {
        "name": "add_food",
        "description": "Add custom food to database",
        "fields": [
            {"name": "subject", "type": "text"},
            {"name": "food_name", "type": "text"},
            {"name": "calories", "type": "number"},
            {"name": "protein", "type": "number"},
            {"name": "carbs", "type": "number"},
            {"name": "fat", "type": "number"},
            {"name": "serving_g", "type": "number"},
        ],
    },
    {
        "name": "log_quick",
        "description": "Quick meal log using food database",
        "fields": [
            {"name": "subject", "type": "text"},
            {"name": "food_name", "type": "text"},
            {"name": "quantity", "type": "number"},
        ],
    },
]


def register_services(hass: HomeAssistant) -> None:
    """Register all HANutrition services."""
    if hass.data.get(DOMAIN, {}).get("services_registered"):
        return
    
    async def _log_meal_service(call):
        await _handle_log_meal(hass, call)

    async def _add_food_service(call):
        await _handle_add_food(hass, call)

    async def _log_quick_service(call):
        await _handle_log_quick(hass, call)
    
    hass.services.async_register(DOMAIN, "log_meal", _log_meal_service, SERVICE_LOG_MEAL_SCHEMA)
    hass.services.async_register(DOMAIN, "add_food", _add_food_service, SERVICE_ADD_FOOD_SCHEMA)
    hass.services.async_register(DOMAIN, "log_quick", _log_quick_service, SERVICE_LOG_QUICK_SCHEMA)
    
    hass.data[DOMAIN]["services_registered"] = True


async def _execute(hass, call, operation, fn):
    from .runtime import Unavailable
    runtime = hass.data.get(DOMAIN, {}).get("runtime")
    if runtime is None:
        raise Unavailable()
    return await runtime.execute(hass, call, operation, fn)


async def _handle_log_meal(hass, call):
    def work(db, row):
        data = call.data
        food_name = data.get("food_name", "Sonstiges")
        quantity = data.get("quantity", 1)
        food = FOOD_DATABASE.get(food_name.lower())
        scale = data.get("serving_g", 100) / 100 if food else 1
        values = {k: (food[k] if food else data.get(k, 0)) * scale * quantity
                  for k in ("calories", "protein", "carbs", "fat")}
        return db.log_meal(row, data["meal_type"], food_name, **values,
                           serving_g=data.get("serving_g", 100), quantity=quantity)
    await _execute(hass, call, "log_meal", work)


async def _handle_add_food(hass, call):
    # Legacy catalog has no ownership. Authorization alone cannot make it private.
    # HAGym parity: under auto-trust the caller is an authenticated, trusted
    # human, so add_food extends the shared persistent food_db catalog
    # (global, like the HAGym exercise database). Without auto-trust the
    # P1.2 lock stays.
    from .authorization import AccessDenied
    runtime = hass.data.get(DOMAIN, {}).get("runtime")
    trusted = runtime is not None and runtime.authorizer.auto_trust is not None
    def work(db, row):
        if not trusted:
            raise AccessDenied()
        data = call.data
        name = str(data.get("food_name", "")).strip()
        if not name:
            from homeassistant.exceptions import HomeAssistantError
            raise HomeAssistantError("HANutrition: food_name_required")
        serving_g = data.get("serving_g")
        return db.add_food_to_db(name, data.get("calories", 0), data.get("protein", 0),
                                 data.get("carbs", 0), data.get("fat", 0),
                                 serving_g=100 if serving_g is None else serving_g)
    await _execute(hass, call, "add_food", work)


async def _handle_log_quick(hass, call):
    await _execute(hass, call, "log_quick", lambda db, row: _book_quick(db, row, call.data))


def _book_quick(db, row, data):
    # Legacy exact lookup only. Portion/catalog revision changes belong to P1.4/5.
    food = FOOD_DATABASE.get(data["food_name"].lower())
    if food is None:
        from homeassistant.exceptions import HomeAssistantError
        raise HomeAssistantError("HANutrition: food_not_found")
    quantity = data.get("quantity", 1)
    return db.log_meal(row, "snack", food["name"],
                       **{k: food[k] * quantity for k in ("calories", "protein", "carbs", "fat")},
                       serving_g=food["serving_g"], quantity=quantity)
