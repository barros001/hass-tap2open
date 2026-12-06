"""Tests for the Tap2Open gate covers."""

from datetime import timedelta
from unittest.mock import AsyncMock

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.cover import (
    DOMAIN as COVER_DOMAIN,
    SERVICE_OPEN_COVER,
    CoverEntityFeature,
    CoverState,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.tap2open.api import Tap2OpenConnectionError, Tap2OpenGate
from custom_components.tap2open.const import DOMAIN

from .conftest import BACK_GATE, FRONT_GATE, USERNAME

FRONT = "cover.front_gate"
BACK = "cover.back_gate"


async def setup_integration(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set up the integration."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def open_gate(hass: HomeAssistant, entity_id: str = FRONT) -> None:
    """Call the open_cover service."""
    await hass.services.async_call(
        COVER_DOMAIN, SERVICE_OPEN_COVER, {ATTR_ENTITY_ID: entity_id}, blocking=True
    )


async def advance(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: float
) -> None:
    """Move time forward and run the timers that came due."""
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_entities_created(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: AsyncMock,
) -> None:
    """Each gate becomes a closed, open-only gate cover on its own device."""
    await setup_integration(hass, mock_config_entry)

    for entity_id in (FRONT, BACK):
        state = hass.states.get(entity_id)
        assert state.state == CoverState.CLOSED
        assert state.attributes["device_class"] == "gate"
        assert state.attributes["supported_features"] == CoverEntityFeature.OPEN

    entry = entity_registry.async_get(FRONT)
    assert entry.unique_id == f"{USERNAME}_7"

    device = device_registry.async_get(entry.device_id)
    assert device.identifiers == {(DOMAIN, "7")}
    assert device.name == "Front Gate"
    assert device.manufacturer == "Tap2Open"
    assert device.model == "Gate"
    assert device.serial_number == "7"


async def test_open_sequence(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_client: AsyncMock,
) -> None:
    """Opening shows opening for 10 s, open for 5 s, then closed."""
    await setup_integration(hass, mock_config_entry)

    await open_gate(hass)

    mock_client.async_open_gate.assert_awaited_once_with(7)
    assert hass.states.get(FRONT).state == CoverState.OPENING
    assert hass.states.get(BACK).state == CoverState.CLOSED

    await advance(hass, freezer, 9)
    assert hass.states.get(FRONT).state == CoverState.OPENING

    await advance(hass, freezer, 1)
    assert hass.states.get(FRONT).state == CoverState.OPEN

    await advance(hass, freezer, 5)
    assert hass.states.get(FRONT).state == CoverState.CLOSED


async def test_open_ignored_until_closed(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_client: AsyncMock,
) -> None:
    """Repeated opens while opening or open send no extra commands."""
    await setup_integration(hass, mock_config_entry)

    await open_gate(hass)
    await open_gate(hass)
    await advance(hass, freezer, 10)
    await open_gate(hass)

    assert mock_client.async_open_gate.await_count == 1

    await advance(hass, freezer, 5)
    await open_gate(hass)

    assert mock_client.async_open_gate.await_count == 2


async def test_open_failure(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    """A failed open reports an error and leaves the gate closed."""
    await setup_integration(hass, mock_config_entry)
    mock_client.async_open_gate.side_effect = Tap2OpenConnectionError("boom")

    with pytest.raises(HomeAssistantError, match=r"Front Gate.*boom"):
        await open_gate(hass)

    assert hass.states.get(FRONT).state == CoverState.CLOSED


async def test_unavailable_when_disconnected(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    """A gate Tap2Open reports as disconnected is unavailable."""
    mock_client.async_list_gates.return_value = [
        FRONT_GATE,
        Tap2OpenGate(gate_id=8, name="Back Gate", is_connected=False),
    ]
    await setup_integration(hass, mock_config_entry)

    assert hass.states.get(FRONT).state == CoverState.CLOSED
    assert hass.states.get(BACK).state == STATE_UNAVAILABLE


async def test_unavailable_when_removed_from_account(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    """A gate that disappears from the account becomes unavailable."""
    await setup_integration(hass, mock_config_entry)

    mock_client.async_list_gates.return_value = [FRONT_GATE]
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(FRONT).state == CoverState.CLOSED
    assert hass.states.get(BACK).state == STATE_UNAVAILABLE


async def test_unavailable_when_api_unreachable(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    """All gates become unavailable while the API cannot be reached."""
    await setup_integration(hass, mock_config_entry)

    mock_client.async_list_gates.side_effect = Tap2OpenConnectionError
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(FRONT).state == STATE_UNAVAILABLE


async def test_retry_soon_after_failed_poll(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_client: AsyncMock,
) -> None:
    """After a failed poll the gate list is retried in 30 s, not 5 minutes."""
    await setup_integration(hass, mock_config_entry)

    mock_client.async_list_gates.side_effect = Tap2OpenConnectionError
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(FRONT).state == STATE_UNAVAILABLE

    mock_client.async_list_gates.side_effect = None
    await advance(hass, freezer, 30)
    assert hass.states.get(FRONT).state == CoverState.CLOSED

    calls = mock_client.async_list_gates.await_count
    await advance(hass, freezer, 30)
    assert mock_client.async_list_gates.await_count == calls


async def test_new_gate_added_on_refresh(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    """A gate added to the account later shows up after the next poll."""
    await setup_integration(hass, mock_config_entry)

    mock_client.async_list_gates.return_value = [
        FRONT_GATE,
        BACK_GATE,
        Tap2OpenGate(gate_id=9, name="Side Gate", is_connected=True),
    ]
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get("cover.side_gate").state == CoverState.CLOSED
    assert len(hass.states.async_entity_ids(COVER_DOMAIN)) == 3


async def test_unload_while_opening(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_client: AsyncMock,
) -> None:
    """Unloading mid-sequence cancels the pending state changes."""
    await setup_integration(hass, mock_config_entry)
    await open_gate(hass)

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    await advance(hass, freezer, 20)

    assert hass.states.get(FRONT).state == STATE_UNAVAILABLE
