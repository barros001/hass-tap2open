"""Tests for the Tap2Open API client."""

import asyncio
from datetime import timedelta
from http import HTTPStatus
import json

import aiohttp
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

from custom_components.tap2open.api import (
    Tap2OpenAuthError,
    Tap2OpenClient,
    Tap2OpenConnectionError,
    Tap2OpenGate,
)
from custom_components.tap2open.const import BASE_URL

LOGIN_URL = f"{BASE_URL}/login"
GATES_URL = f"{BASE_URL}/gate-info/full/lockout-time"
OPEN_URL = f"{BASE_URL}/open-gate"

GATES_RESPONSE = {
    "gates": [
        {
            "gate_id": 7,
            "is_connected": True,
            "parameters": {"description": "Front Gate"},
        },
        {
            "gate_id": 8,
            "is_connected": False,
            "parameters": {"description": "Back Gate"},
        },
    ]
}


def mock_login(aioclient_mock: AiohttpClientMocker, **kwargs) -> None:
    """Register a login response."""
    kwargs.setdefault("json", {"login_token": "tok", "role": "user"})
    kwargs.setdefault("cookies", {"JSESSIONID": "sess"})
    aioclient_mock.post(LOGIN_URL, **kwargs)


def calls_to(aioclient_mock: AiohttpClientMocker, url: str) -> list:
    """Return the recorded calls whose path matches url."""
    return [call for call in aioclient_mock.mock_calls if str(call[1]).startswith(url)]


@pytest.fixture
def client(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> Tap2OpenClient:
    """Return a client bound to the mocked session."""
    return Tap2OpenClient(async_create_clientsession(hass), "me@example.com", "secret")


async def test_login_and_list_gates(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """Logging in captures the token and cookie used by later requests."""
    mock_login(aioclient_mock)
    aioclient_mock.get(GATES_URL, json=GATES_RESPONSE)

    gates = await client.async_list_gates()

    assert gates == [
        Tap2OpenGate(gate_id=7, name="Front Gate", is_connected=True),
        Tap2OpenGate(gate_id=8, name="Back Gate", is_connected=False),
    ]

    (_, _, login_body, _) = calls_to(aioclient_mock, LOGIN_URL)[0]
    assert login_body["username"] == "me@example.com"
    assert login_body["password"] == "secret"
    assert len(login_body["chaff"]) <= 15
    assert all(32 <= ord(char) <= 126 for char in login_body["chaff"])

    (_, gates_url, _, headers) = calls_to(aioclient_mock, GATES_URL)[0]
    assert gates_url.query_string.isdigit()
    assert headers["X-T2O-Login-Token"] == "tok"
    assert headers["Cookie"] == "JSESSIONID=sess"


async def test_token_reused_within_ttl(
    client: Tap2OpenClient,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A second request within the token TTL does not log in again."""
    mock_login(aioclient_mock)
    aioclient_mock.get(GATES_URL, json=GATES_RESPONSE)

    await client.async_list_gates()
    freezer.tick(timedelta(minutes=14))
    await client.async_list_gates()

    assert len(calls_to(aioclient_mock, LOGIN_URL)) == 1


async def test_relogin_after_ttl(
    client: Tap2OpenClient,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The token expires after 15 minutes and the client logs in again."""
    mock_login(aioclient_mock)
    aioclient_mock.get(GATES_URL, json=GATES_RESPONSE)

    await client.async_list_gates()
    freezer.tick(timedelta(minutes=16))
    await client.async_list_gates()

    assert len(calls_to(aioclient_mock, LOGIN_URL)) == 2


@pytest.mark.parametrize("status", [HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN])
async def test_relogin_when_session_rejected(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker, status: HTTPStatus
) -> None:
    """A rejected session is renewed once and the request retried."""
    mock_login(aioclient_mock)
    responses = [status, HTTPStatus.OK]

    async def gates_side_effect(method, url, data):
        return AiohttpClientMockResponse(
            method, url, status=responses.pop(0), json=GATES_RESPONSE
        )

    aioclient_mock.get(GATES_URL, side_effect=gates_side_effect)

    gates = await client.async_list_gates()

    assert len(gates) == 2
    assert len(calls_to(aioclient_mock, LOGIN_URL)) == 2


async def test_session_rejected_twice(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """A session rejected right after a successful login is not a password problem."""
    mock_login(aioclient_mock)
    aioclient_mock.get(GATES_URL, status=HTTPStatus.UNAUTHORIZED)

    with pytest.raises(Tap2OpenConnectionError):
        await client.async_list_gates()

    assert len(calls_to(aioclient_mock, LOGIN_URL)) == 2


@pytest.mark.parametrize(
    "status",
    [HTTPStatus.BAD_REQUEST, HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN],
)
async def test_login_invalid_auth(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker, status: HTTPStatus
) -> None:
    """Rejected credentials raise an auth error."""
    aioclient_mock.post(LOGIN_URL, status=status)

    with pytest.raises(Tap2OpenAuthError):
        await client.async_login()


async def test_login_missing_token(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """A login response without a token is an auth error."""
    mock_login(aioclient_mock, json={"error": "nope"})

    with pytest.raises(Tap2OpenAuthError):
        await client.async_login()


async def test_login_missing_cookie(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """A login response without a session cookie is a connection error."""
    mock_login(aioclient_mock, cookies={})

    with pytest.raises(Tap2OpenConnectionError):
        await client.async_login()


async def test_server_error(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """Server errors raise a connection error."""
    mock_login(aioclient_mock)
    aioclient_mock.get(GATES_URL, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    with pytest.raises(Tap2OpenConnectionError):
        await client.async_list_gates()


async def test_login_server_error(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """A server error while logging in is a connection error, not an auth error."""
    aioclient_mock.post(LOGIN_URL, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    with pytest.raises(Tap2OpenConnectionError):
        await client.async_login()


@pytest.mark.parametrize("exc", [aiohttp.ClientError(), TimeoutError()])
async def test_network_error(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker, exc: Exception
) -> None:
    """Network failures raise a connection error."""
    aioclient_mock.post(LOGIN_URL, exc=exc)

    with pytest.raises(Tap2OpenConnectionError):
        await client.async_login()


async def test_invalid_gates_payload(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """An unexpected gate list payload is a connection error."""
    mock_login(aioclient_mock)
    aioclient_mock.get(GATES_URL, text="<html>maintenance</html>")

    with pytest.raises(Tap2OpenConnectionError):
        await client.async_list_gates()


async def test_open_gate(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """Opening a gate posts its ID with the session headers."""
    mock_login(aioclient_mock)
    aioclient_mock.post(OPEN_URL)

    await client.async_open_gate(7)

    (_, _, body, headers) = calls_to(aioclient_mock, OPEN_URL)[0]
    assert json.loads(body) == {"gate_id": 7}
    assert headers["X-T2O-Login-Token"] == "tok"
    assert headers["Cookie"] == "JSESSIONID=sess"


async def test_open_gate_failure(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """A failed open raises a connection error."""
    mock_login(aioclient_mock)
    aioclient_mock.post(OPEN_URL, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    with pytest.raises(Tap2OpenConnectionError):
        await client.async_open_gate(7)


async def test_missing_description_fallback(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """A gate without a description gets a generic name."""
    mock_login(aioclient_mock)
    aioclient_mock.get(
        GATES_URL, json={"gates": [{"gate_id": 7, "is_connected": True}]}
    )

    assert await client.async_list_gates() == [
        Tap2OpenGate(gate_id=7, name="Gate 7", is_connected=True)
    ]


async def test_logout_forces_login(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """Logging out drops the cached session."""
    mock_login(aioclient_mock)
    aioclient_mock.get(GATES_URL, json=GATES_RESPONSE)

    await client.async_list_gates()
    client.logout()
    await client.async_list_gates()

    assert len(calls_to(aioclient_mock, LOGIN_URL)) == 2


async def test_missing_is_connected_assumes_connected(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """A gate without connection info stays usable."""
    mock_login(aioclient_mock)
    aioclient_mock.get(
        GATES_URL,
        json={"gates": [{"gate_id": 7, "parameters": {"description": "Front"}}]},
    )

    assert await client.async_list_gates() == [
        Tap2OpenGate(gate_id=7, name="Front", is_connected=True)
    ]


async def test_concurrent_requests_share_one_login(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """A poll and an open that start together log in only once."""

    async def login_side_effect(method, url, data):
        await asyncio.sleep(0)
        return AiohttpClientMockResponse(
            method, url, json={"login_token": "tok"}, cookies={"JSESSIONID": "sess"}
        )

    aioclient_mock.post(LOGIN_URL, side_effect=login_side_effect)
    aioclient_mock.get(GATES_URL, json=GATES_RESPONSE)
    aioclient_mock.post(OPEN_URL)

    await asyncio.gather(client.async_list_gates(), client.async_open_gate(7))

    assert len(calls_to(aioclient_mock, LOGIN_URL)) == 1


async def test_stale_rejection_keeps_newer_session(
    client: Tap2OpenClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """A late rejection of an old session does not throw away a newer one."""
    tokens = iter(["tok1", "tok2", "tok3"])

    async def login_side_effect(method, url, data):
        return AiohttpClientMockResponse(
            method,
            url,
            json={"login_token": next(tokens)},
            cookies={"JSESSIONID": "sess"},
        )

    release = [asyncio.Event(), asyncio.Event()]
    both_sent = asyncio.Event()
    gate_calls = 0

    async def gates_side_effect(method, url, data):
        nonlocal gate_calls
        call = gate_calls
        gate_calls += 1
        if gate_calls == 2:
            both_sent.set()
        if call < 2:
            await release[call].wait()
            return AiohttpClientMockResponse(
                method, url, status=HTTPStatus.UNAUTHORIZED
            )
        return AiohttpClientMockResponse(method, url, json=GATES_RESPONSE)

    aioclient_mock.post(LOGIN_URL, side_effect=login_side_effect)
    aioclient_mock.get(GATES_URL, side_effect=gates_side_effect)

    await client.async_login()
    first = asyncio.create_task(client.async_list_gates())
    second = asyncio.create_task(client.async_list_gates())
    await both_sent.wait()

    release[0].set()
    await first
    release[1].set()
    await second

    assert len(calls_to(aioclient_mock, LOGIN_URL)) == 2
    (_, _, _, headers) = calls_to(aioclient_mock, GATES_URL)[-1]
    assert headers["X-T2O-Login-Token"] == "tok2"
