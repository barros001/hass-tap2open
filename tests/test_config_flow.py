"""Tests for the Tap2Open config flow."""

from collections.abc import Generator
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_USER
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tap2open.api import Tap2OpenAuthError, Tap2OpenConnectionError
from custom_components.tap2open.const import DOMAIN

from .conftest import FRONT_GATE, PASSWORD, USERNAME


@pytest.fixture
def mock_flow_client() -> Generator[AsyncMock]:
    """Patch the API client used by the config flow."""
    with patch(
        "custom_components.tap2open.config_flow.Tap2OpenClient", autospec=True
    ) as client_class:
        client = client_class.return_value
        client.async_list_gates.return_value = [FRONT_GATE]
        yield client


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Skip setting up the entry created by the flow."""
    with patch(
        "custom_components.tap2open.async_setup_entry", return_value=True
    ) as setup_entry:
        yield setup_entry


@pytest.mark.usefixtures("mock_setup_entry")
async def test_user_flow_success(
    hass: HomeAssistant, mock_flow_client: AsyncMock, caplog: pytest.LogCaptureFixture
) -> None:
    """Valid credentials create an entry for the account."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: " Me@Example.com ", CONF_PASSWORD: PASSWORD}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Me@Example.com"
    assert result["data"] == {
        CONF_USERNAME: "Me@Example.com",
        CONF_PASSWORD: PASSWORD,
    }
    assert result["result"].unique_id == "me@example.com"
    mock_flow_client.async_list_gates.assert_awaited_once()
    assert "closes the Home Assistant aiohttp session" not in caplog.text


@pytest.mark.usefixtures("mock_setup_entry")
@pytest.mark.parametrize(
    ("side_effect", "error"),
    [
        (Tap2OpenAuthError, "invalid_auth"),
        (Tap2OpenConnectionError, "cannot_connect"),
        (RuntimeError, "unknown"),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant,
    mock_flow_client: AsyncMock,
    side_effect: type[Exception],
    error: str,
) -> None:
    """Errors are shown on the form and the user can try again."""
    mock_flow_client.async_list_gates.side_effect = side_effect
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USERNAME, CONF_PASSWORD: "wrong"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    mock_flow_client.async_list_gates.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_duplicate(
    hass: HomeAssistant,
    mock_flow_client: AsyncMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """The same account cannot be added twice, whatever its case or spacing."""
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: " ME@example.com", CONF_PASSWORD: PASSWORD}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.usefixtures("mock_setup_entry")
async def test_reauth_flow(
    hass: HomeAssistant,
    mock_flow_client: AsyncMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Reauthentication stores the new password."""
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["description_placeholders"]["username"] == USERNAME

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "new-secret"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.data[CONF_PASSWORD] == "new-secret"
    assert mock_config_entry.data[CONF_USERNAME] == USERNAME


async def test_reauth_invalid_auth(
    hass: HomeAssistant,
    mock_flow_client: AsyncMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """A wrong password during reauthentication shows an error."""
    mock_flow_client.async_list_gates.side_effect = Tap2OpenAuthError
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reauth_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "still-wrong"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    assert mock_config_entry.data[CONF_PASSWORD] == PASSWORD


async def test_setup_auth_error_starts_reauth(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    """Rejected credentials during setup start a reauthentication flow."""
    mock_client.async_list_gates.side_effect = Tap2OpenAuthError
    mock_config_entry.add_to_hass(hass)

    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]


async def test_update_auth_error_starts_reauth(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_client: AsyncMock
) -> None:
    """A password change noticed while polling starts a reauthentication flow."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    mock_client.async_list_gates.side_effect = Tap2OpenAuthError
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]
