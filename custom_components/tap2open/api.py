"""Client for the Tap2Open cloud API."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from http import HTTPStatus
import json
import random
import time
from typing import Any

import aiohttp
from homeassistant.util import dt as dt_util

from .const import BASE_URL, TOKEN_TTL

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)

_SESSION_REJECTED = (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN)
_LOGIN_REJECTED = (HTTPStatus.BAD_REQUEST, *_SESSION_REJECTED)


class Tap2OpenError(Exception):
    """Base error for the Tap2Open API."""


class Tap2OpenAuthError(Tap2OpenError):
    """The credentials or the session were rejected."""


class Tap2OpenConnectionError(Tap2OpenError):
    """The API could not be reached or answered unexpectedly."""


class _SessionRejectedError(Exception):
    """The API rejected the current session."""


@dataclass(frozen=True, slots=True)
class Tap2OpenGate:
    """A gate the account can open."""

    gate_id: int
    name: str
    is_connected: bool

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Tap2OpenGate:
        """Build a gate from an API payload."""
        gate_id = int(data["gate_id"])
        description = (data.get("parameters") or {}).get("description")
        return cls(
            gate_id=gate_id,
            name=description or f"Gate {gate_id}",
            is_connected=bool(data.get("is_connected", True)),
        )


@dataclass(frozen=True, slots=True)
class _Auth:
    login_token: str
    cookie: str
    expires_at: datetime


class Tap2OpenClient:
    """Talk to the Tap2Open portal API on behalf of one account."""

    def __init__(
        self, session: aiohttp.ClientSession, username: str, password: str
    ) -> None:
        """Initialize the client."""
        self._session = session
        self._username = username
        self._password = password
        self._auth: _Auth | None = None
        # Polls and gate opens share one session; the lock makes concurrent
        # requests wait for a login in progress instead of starting their own.
        self._login_lock = asyncio.Lock()

    async def async_login(self) -> None:
        """Log in unless the current session is still fresh."""
        async with self._login_lock:
            if self._auth and self._auth.expires_at > dt_util.utcnow():
                return
            self._auth = await self._async_create_session()

    async def _async_create_session(self) -> _Auth:
        """Log in and return the new session."""
        payload = {
            "username": self._username,
            "password": self._password,
            "chaff": _generate_chaff(),
        }
        try:
            async with self._session.post(
                f"{BASE_URL}/login", json=payload, timeout=REQUEST_TIMEOUT
            ) as response:
                if response.status in _LOGIN_REJECTED:
                    raise Tap2OpenAuthError("Invalid username or password")
                if response.status >= HTTPStatus.BAD_REQUEST:
                    raise Tap2OpenConnectionError(
                        f"Login failed with HTTP {response.status}"
                    )
                data = await response.json(content_type=None)
                cookie = response.cookies.get("JSESSIONID")
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise Tap2OpenConnectionError(f"Login failed: {err!r}") from err

        token = data.get("login_token") if isinstance(data, dict) else None
        if not token:
            raise Tap2OpenAuthError("Login response did not include a token")
        if cookie is None:
            raise Tap2OpenConnectionError("Login response did not set JSESSIONID")

        return _Auth(
            login_token=token,
            cookie=cookie.value,
            expires_at=dt_util.utcnow() + TOKEN_TTL,
        )

    def logout(self) -> None:
        """Forget the current session."""
        self._auth = None

    async def async_list_gates(self) -> list[Tap2OpenGate]:
        """Return the gates available to the account."""
        url = f"{BASE_URL}/gate-info/full/lockout-time?{int(time.time() * 1000)}"
        data = await self._async_authorized_request("GET", url, parse_json=True)
        try:
            return [Tap2OpenGate.from_api(gate) for gate in data["gates"]]
        except (KeyError, TypeError, ValueError) as err:
            raise Tap2OpenConnectionError("Unexpected gate list response") from err

    async def async_open_gate(self, gate_id: int) -> None:
        """Send the open command to a gate."""
        await self._async_authorized_request(
            "POST", f"{BASE_URL}/open-gate", data=json.dumps({"gate_id": gate_id})
        )

    async def _async_authorized_request(
        self,
        method: str,
        url: str,
        *,
        data: str | None = None,
        parse_json: bool = False,
    ) -> Any:
        """Run a request, renewing the session once if the API rejects it."""
        for _ in range(2):
            await self.async_login()
            auth = self._auth
            assert auth is not None
            try:
                return await self._async_request(
                    auth, method, url, data=data, parse_json=parse_json
                )
            except _SessionRejectedError:
                # Another request may already have replaced the session.
                if self._auth is auth:
                    self.logout()
        # The credentials were just accepted, so this is not a password problem.
        raise Tap2OpenConnectionError("Tap2Open rejected a freshly created session")

    async def _async_request(
        self,
        auth: _Auth,
        method: str,
        url: str,
        *,
        data: str | None,
        parse_json: bool,
    ) -> Any:
        headers = {
            "X-T2O-Login-Token": auth.login_token,
            "Cookie": f"JSESSIONID={auth.cookie}",
        }
        if data is not None:
            # Matches what the Tap2Open web client sends.
            headers["Content-Type"] = "text/plain;charset=UTF-8"

        try:
            async with self._session.request(
                method, url, headers=headers, data=data, timeout=REQUEST_TIMEOUT
            ) as response:
                if response.status in _SESSION_REJECTED:
                    raise _SessionRejectedError
                if response.status >= HTTPStatus.BAD_REQUEST:
                    raise Tap2OpenConnectionError(
                        f"{method} {url} failed with HTTP {response.status}"
                    )
                if parse_json:
                    return await response.json(content_type=None)
                return None
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise Tap2OpenConnectionError(f"{method} {url} failed: {err!r}") from err


def _generate_chaff() -> str:
    """Return 0-15 random printable characters, like the Tap2Open web client."""
    return "".join(chr(random.randint(32, 126)) for _ in range(random.randrange(16)))
