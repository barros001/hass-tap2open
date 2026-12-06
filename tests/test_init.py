"""Tests for Tap2Open setup and unload."""

from unittest.mock import AsyncMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.tap2open.api import Tap2OpenAuthError, Tap2OpenConnectionError

from .conftest import BACK_GATE, FRONT_GATE


async def test_setup_and_unload(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    """The entry loads the gate list and unloads cleanly."""
    mock_config_entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert mock_config_entry.runtime_data.data == {7: FRONT_GATE, 8: BACK_GATE}
    assert mock_config_entry.runtime_data.client is mock_client

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED


async def test_setup_retry_on_connection_error(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    """An unreachable API makes Home Assistant retry setup later."""
    mock_client.async_list_gates.side_effect = Tap2OpenConnectionError
    mock_config_entry.add_to_hass(hass)

    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_auth_error(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    """Rejected credentials stop setup instead of retrying."""
    mock_client.async_list_gates.side_effect = Tap2OpenAuthError
    mock_config_entry.add_to_hass(hass)

    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR


async def remove_device(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    device_id: str,
    entry_id: str,
) -> dict:
    """Ask Home Assistant to remove a device, as the UI's Delete button does."""
    assert await async_setup_component(hass, "config", {})
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "config/device_registry/remove_config_entry",
            "config_entry_id": entry_id,
            "device_id": device_id,
        }
    )
    return await client.receive_json()


async def test_remove_device_of_gate_no_longer_on_account(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: AsyncMock,
) -> None:
    """A gate removed from the account can be deleted; a current gate cannot."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    front = entity_registry.async_get("cover.front_gate").device_id
    back = entity_registry.async_get("cover.back_gate").device_id

    mock_client.async_list_gates.return_value = [FRONT_GATE]
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    response = await remove_device(
        hass, hass_ws_client, front, mock_config_entry.entry_id
    )
    assert not response["success"]
    assert device_registry.async_get(front) is not None

    response = await remove_device(
        hass, hass_ws_client, back, mock_config_entry.entry_id
    )
    assert response["success"]
    assert device_registry.async_get(back) is None


async def test_deleted_gate_returns_when_back_on_account(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: AsyncMock,
) -> None:
    """A deleted gate is recreated if it is later added back to the account."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    back = entity_registry.async_get("cover.back_gate").device_id

    mock_client.async_list_gates.return_value = [FRONT_GATE]
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    response = await remove_device(
        hass, hass_ws_client, back, mock_config_entry.entry_id
    )
    assert response["success"]
    assert hass.states.get("cover.back_gate") is None

    mock_client.async_list_gates.return_value = [FRONT_GATE, BACK_GATE]
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get("cover.back_gate").state == "closed"
