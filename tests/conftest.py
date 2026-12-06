"""Fixtures for Tap2Open tests."""

from collections.abc import Generator
from unittest.mock import AsyncMock, patch

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tap2open.api import Tap2OpenGate
from custom_components.tap2open.const import DOMAIN

USERNAME = "me@example.com"
PASSWORD = "secret"

FRONT_GATE = Tap2OpenGate(gate_id=7, name="Front Gate", is_connected=True)
BACK_GATE = Tap2OpenGate(gate_id=8, name="Back Gate", is_connected=True)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom integrations in all tests."""
    return


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a Tap2Open config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=USERNAME,
        unique_id=USERNAME,
        data={CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD},
    )


@pytest.fixture
def mock_client() -> Generator[AsyncMock]:
    """Patch the API client used by the integration setup."""
    with patch(
        "custom_components.tap2open.Tap2OpenClient", autospec=True
    ) as client_class:
        client = client_class.return_value
        client.async_list_gates.return_value = [FRONT_GATE, BACK_GATE]
        yield client
