"""The Tap2Open integration."""

from __future__ import annotations

import aiohttp
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.device_registry import DeviceEntry

from .api import Tap2OpenClient
from .const import DOMAIN
from .coordinator import Tap2OpenConfigEntry, Tap2OpenCoordinator

PLATFORMS: list[Platform] = [Platform.COVER]


async def async_setup_entry(hass: HomeAssistant, entry: Tap2OpenConfigEntry) -> bool:
    """Set up Tap2Open from a config entry."""
    # A dedicated session without a cookie jar keeps each account's JSESSIONID
    # to itself; the client sends the cookie explicitly.
    session = async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar())
    client = Tap2OpenClient(
        session, entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD]
    )

    coordinator = Tap2OpenCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: Tap2OpenConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: Tap2OpenConfigEntry, device: DeviceEntry
) -> bool:
    """Allow deleting a gate's device once the gate is no longer on the account."""
    current_gate_ids = {str(gate_id) for gate_id in entry.runtime_data.data}
    return not any(
        domain == DOMAIN and identifier in current_gate_ids
        for domain, identifier in device.identifiers
    )
