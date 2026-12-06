"""Coordinator that polls the Tap2Open gate list."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    Tap2OpenAuthError,
    Tap2OpenClient,
    Tap2OpenConnectionError,
    Tap2OpenGate,
)
from .const import DOMAIN, RETRY_INTERVAL, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)

type Tap2OpenConfigEntry = ConfigEntry[Tap2OpenCoordinator]


class Tap2OpenCoordinator(DataUpdateCoordinator[dict[int, Tap2OpenGate]]):
    """Keep the account's gates, keyed by gate ID, up to date."""

    config_entry: Tap2OpenConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: Tap2OpenConfigEntry,
        client: Tap2OpenClient,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client

    async def _async_update_data(self) -> dict[int, Tap2OpenGate]:
        """Fetch the gate list."""
        try:
            gates = await self.client.async_list_gates()
        except Tap2OpenAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except Tap2OpenConnectionError as err:
            self.update_interval = RETRY_INTERVAL
            raise UpdateFailed(str(err)) from err
        self.update_interval = UPDATE_INTERVAL
        return {gate.gate_id: gate for gate in gates}
