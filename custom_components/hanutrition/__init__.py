"""HANutrition integration lifecycle; actions outlive entry reloads."""
import asyncio

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .runtime import Runtime
from .services import register_services

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)
PLATFORMS = ["sensor"]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    state = hass.data.setdefault(DOMAIN, {})
    state.setdefault("lifecycle_lock", asyncio.Lock())
    register_services(hass)
    if getattr(hass,'http',None) and 'v1_registered' not in state:
        from .api import register_api
        await register_api(hass)
        state['v1_registered']=True
    if getattr(hass,'http',None) and 'panel_registered' not in state:
        from homeassistant.setup import async_setup_component
        if await async_setup_component(hass,'frontend',{}) and await async_setup_component(hass,'panel_custom',{}):
            from .api import register_panel
            await register_panel(hass)
            state['panel_registered']=True
    if "stop_unsub" not in state:
        async def shutdown(event):
            async with state["lifecycle_lock"]:
                runtime = state.pop("runtime", None)
                if runtime is not None:
                    await runtime.close()
        state["stop_unsub"] = hass.bus.async_listen_once("homeassistant_stop", shutdown)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    state = hass.data[DOMAIN]
    async with state["lifecycle_lock"]:
        if state.get("runtime") is not None:
            return False
        runtime = Runtime(hass.config.path(f"{DOMAIN}/hanutrition.db"), hass.config.path(DOMAIN))
        await runtime.open()
        state["runtime"] = runtime
        try:
            await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        except BaseException:
            state.pop("runtime", None)
            try:
                await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
            finally:
                await runtime.close()
            raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    state = hass.data[DOMAIN]
    async with state["lifecycle_lock"]:
        runtime = state.get("runtime")
        if runtime is None:
            return True
        if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
            return False
        state.pop("runtime", None)
        await runtime.close()
        return True
