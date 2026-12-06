"""Base entity for Tap2Open gates."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import Tap2OpenGate
from .const import DOMAIN, MANUFACTURER
from .coordinator import Tap2OpenCoordinator


class Tap2OpenEntity(CoordinatorEntity[Tap2OpenCoordinator]):
    """An entity tied to one Tap2Open gate."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: Tap2OpenCoordinator, gate: Tap2OpenGate) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.gate_id = gate.gate_id
        self.gate_name = gate.name
        self._attr_unique_id = f"{coordinator.config_entry.unique_id}_{gate.gate_id}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(gate.gate_id))},
            name=gate.name,
            manufacturer=MANUFACTURER,
            model="Gate",
            serial_number=str(gate.gate_id),
        )

    @property
    def available(self) -> bool:
        """Return whether the gate is on the account and online."""
        gate = self.coordinator.data.get(self.gate_id)
        return super().available and gate is not None and gate.is_connected
