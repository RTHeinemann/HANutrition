"""Config flow for HANutrition."""

from homeassistant import config_entries
from homeassistant.core import callback
import voluptuous as vol

from .const import DOMAIN

OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required("personal_sensors", default=False): bool,
        vol.Required("acknowledge_global_visibility", default=False): bool,
        vol.Optional("sensor_actor", default=""): str,
        vol.Optional("sensor_subject", default=""): str,
    }
)


class HANutritionConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for HANutrition."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Create the options flow."""
        return HANutritionOptionsFlow()

    async def async_step_user(self, user_input=None):
        """Handle the initial step."""
        if self._async_current_entries():
            return self.async_abort(reason="already_configured")

        return self.async_create_entry(title="HANutrition", data={})


class HANutritionOptionsFlow(config_entries.OptionsFlowWithReload):
    """Opt-in personal sensors: values are published into HA state/history.

    The sensor platform reads these options on setup; WithReload re-runs it
    as soon as the options are saved.
    """

    async def async_step_init(self, user_input=None):
        """Manage the personal-sensor opt-in options."""
        if user_input is not None:
            data = dict(user_input)
            if not data.get("sensor_actor"):
                data.pop("sensor_actor", None)
            if not data.get("sensor_subject"):
                data.pop("sensor_subject", None)
            return self.async_create_entry(title="", data=data)

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
            description_placeholders={},
        )
