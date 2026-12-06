"""Gate covers for Tap2Open."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from enum import StrEnum
import logging
from typing import Any

from homeassistant.components.cover import (
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later

from .api import Tap2OpenError, Tap2OpenGate
from .const import DOMAIN, OPEN_TIME, OPENING_TIME
from .coordinator import Tap2OpenConfigEntry, Tap2OpenCoordinator
from .entity import Tap2OpenEntity

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Tap2OpenConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a cover for every gate, including gates added to the account later."""
    coordinator = entry.runtime_data
    known_gate_ids: set[int] = set()

    @callback
    def _async_add_new_gates() -> None:
        new_gates = [
            gate
            for gate_id, gate in coordinator.data.items()
            if gate_id not in known_gate_ids
        ]
        if not new_gates:
            return
        entities = []
        for gate in new_gates:
            known_gate_ids.add(gate.gate_id)
            entity = Tap2OpenGateCover(coordinator, gate)
            # If the user deletes the gate's device, forget the gate so it is
            # recreated should it come back to the account.
            entity.async_on_remove(
                lambda gate_id=gate.gate_id: known_gate_ids.discard(gate_id)
            )
            entities.append(entity)
        async_add_entities(entities)

    _async_add_new_gates()
    entry.async_on_unload(coordinator.async_add_listener(_async_add_new_gates))


class _GateState(StrEnum):
    CLOSED = "closed"
    OPENING = "opening"
    OPEN = "open"


class Tap2OpenGateCover(Tap2OpenEntity, CoverEntity):
    """An open-only gate.

    Tap2Open cannot report whether a gate is open, so after an open command
    the state is simulated: opening, then open, then closed.
    """

    _attr_name = None
    _attr_device_class = CoverDeviceClass.GATE
    _attr_supported_features = CoverEntityFeature.OPEN
    _attr_is_closing = False

    def __init__(self, coordinator: Tap2OpenCoordinator, gate: Tap2OpenGate) -> None:
        """Initialize the cover."""
        super().__init__(coordinator, gate)
        self._state = _GateState.CLOSED
        self._cancel_timer: CALLBACK_TYPE | None = None

    @property
    def is_closed(self) -> bool:
        """Return whether the gate is closed."""
        return self._state is _GateState.CLOSED

    @property
    def is_opening(self) -> bool:
        """Return whether the gate is opening."""
        return self._state is _GateState.OPENING

    async def async_open_cover(self, **kwargs: Any) -> None:
        """Open the gate."""
        if self._state is not _GateState.CLOSED:
            _LOGGER.debug("%s is already opening or open", self.gate_name)
            return

        self._set_state(_GateState.OPENING)
        try:
            await self.coordinator.client.async_open_gate(self.gate_id)
        except Tap2OpenError as err:
            self._set_state(_GateState.CLOSED)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="open_failed",
                translation_placeholders={"gate": self.gate_name, "error": str(err)},
            ) from err

        self._schedule(OPENING_TIME, self._async_opened)

    @callback
    def _async_opened(self, _now: datetime) -> None:
        self._set_state(_GateState.OPEN)
        self._schedule(OPEN_TIME, self._async_closed)

    @callback
    def _async_closed(self, _now: datetime) -> None:
        self._cancel_timer = None
        self._set_state(_GateState.CLOSED)

    @callback
    def _schedule(self, delay: float, action: Callable[[datetime], None]) -> None:
        self._cancel_timer = async_call_later(self.hass, delay, action)

    @callback
    def _set_state(self, state: _GateState) -> None:
        self._state = state
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self) -> None:
        """Cancel the pending state change."""
        await super().async_will_remove_from_hass()
        if self._cancel_timer:
            self._cancel_timer()
            self._cancel_timer = None
