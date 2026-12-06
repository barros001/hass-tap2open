# Tap2Open Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A HACS-installable Home Assistant integration that exposes every Tap2Open gate on an account as an open-only gate cover.

**Architecture:** `api.py` ports the Homebridge client to aiohttp; a `DataUpdateCoordinator` polls the gate list; `cover.py` creates one entity per gate with Homebridge's simulated opening/open/closed timing; config flow handles setup and reauth.

**Tech Stack:** Python 3.14, Home Assistant 2026.10.4 (tests), `pytest-homeassistant-custom-component==0.13.375`, ruff, GitHub Actions (hassfest, HACS action, pytest).

**Spec:** `docs/superpowers/specs/2026-12-06-tap2open-integration-design.md`

## Global Constraints

- Domain `tap2open`; integration lives in `custom_components/tap2open/`.
- Base URL `https://tap2open.com/portal`; login `POST /login`, list `GET /gate-info/full/lockout-time?<ms timestamp>`, open `POST /open-gate`.
- Auth headers: `X-T2O-Login-Token: <login_token>`, `Cookie: JSESSIONID=<cookie>`.
- Token TTL 15 minutes. Poll interval 5 minutes. Opening 10 s, open 5 s, then closed.
- No third-party requirements in `manifest.json` (aiohttp from HA only).
- Each config entry gets its own `async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar())` so JSESSIONID cookies never leak between accounts.
- License MIT, copyright "2026 Carlos Barros". No Tap2Open logo bundled.
- `hacs.json` minimum HA `2025.1.0`.

## Review Focus

1. Session expires server-side before the 15-minute TTL (401/403 on list/open) → re-login once and retry transparently.
2. Password changed on Tap2Open → coordinator raises `ConfigEntryAuthFailed` so HA starts reauth instead of retrying forever.
3. User taps Open twice while gate is opening/open → second tap makes no API call.
4. Integration unloaded/reloaded while the opening/open timers are pending → timers cancelled, no state writes after removal.
5. Same account entered with different case/whitespace → aborted as `already_configured`.

---

### Task 1: API client

**Files:**
- Create: `custom_components/tap2open/__init__.py` (empty docstring for now), `custom_components/tap2open/const.py`, `custom_components/tap2open/api.py`, `custom_components/tap2open/manifest.json`
- Create: `pyproject.toml` (pytest `asyncio_mode = "auto"`, ruff config), `requirements_test.txt`, `.gitignore`, `tests/__init__.py`, `tests/conftest.py` (autouse `enable_custom_integrations`)
- Test: `tests/test_api.py`

**Interfaces:**
- Produces: `Tap2OpenClient(session: aiohttp.ClientSession, username: str, password: str)`; `async_login() -> None`; `async_list_gates() -> list[Tap2OpenGate]`; `async_open_gate(gate_id: int) -> None`; `logout() -> None`.
- Produces: `@dataclass(frozen=True) Tap2OpenGate(gate_id: int, name: str, is_connected: bool)`; name = `parameters.description`, fallback `f"Gate {gate_id}"`.
- Produces: `Tap2OpenError`, subclasses `Tap2OpenAuthError`, `Tap2OpenConnectionError`.
- Produces (const): `DOMAIN`, `BASE_URL`, `TOKEN_TTL = timedelta(minutes=15)`, `UPDATE_INTERVAL = timedelta(minutes=5)`, `OPENING_TIME = 10`, `OPEN_TIME = 5`, `MANUFACTURER = "Tap2Open"`.

- [ ] Step 1: Write failing tests in `tests/test_api.py` using `aioclient_mock` and a session from `async_create_clientsession(hass)`:
  - `test_login_and_list_gates`: login returns JSON `{"login_token": "tok"}` + cookie `JSESSIONID=sess`; list returns two gates → two `Tap2OpenGate`s; list request carried headers `X-T2O-Login-Token: tok`, `Cookie: JSESSIONID=sess`; login body has `username`, `password`, `chaff` (len ≤ 15).
  - `test_token_reused_within_ttl`: two `async_list_gates()` calls → one login call.
  - `test_relogin_after_ttl`: freeze time, advance 16 minutes → second login.
  - `test_relogin_on_401`: list returns 401 once then 200 (use `side_effect`) → two logins, gates returned.
  - `test_login_invalid_auth` (401 and 403) → `Tap2OpenAuthError`; `test_login_missing_cookie` → `Tap2OpenConnectionError`; `test_login_missing_token` → `Tap2OpenAuthError`.
  - `test_server_error` (500) and `test_network_error` (`exc=aiohttp.ClientError`) → `Tap2OpenConnectionError`.
  - `test_open_gate`: body `{"gate_id": 7}` sent with auth headers.
  - `test_missing_description_fallback` → name `"Gate 7"`.
- [ ] Step 2: Run `.venv/bin/pytest tests/test_api.py -q` → fails (module missing).
- [ ] Step 3: Implement `api.py`. Chaff: 0–15 random chars in `chr(32..126)`. 401/403 on any call after a successful login → `logout()`, re-login, retry once; second failure → `Tap2OpenAuthError`. Login 400/401/403 → `Tap2OpenAuthError`. Open-gate body sent as `json.dumps(...)` with `Content-Type: text/plain;charset=UTF-8` (what Homebridge's fetch sent). Request timeout 30 s.
- [ ] Step 4: Run tests → pass; `ruff check` clean.
- [ ] Step 5: Commit `feat: add Tap2Open API client`.

### Task 2: Coordinator and entry setup

**Files:**
- Create: `custom_components/tap2open/coordinator.py`; Modify: `custom_components/tap2open/__init__.py`
- Test: `tests/test_init.py`, fixtures in `tests/conftest.py` (`mock_config_entry`, `mock_client` patching `custom_components.tap2open.Tap2OpenClient`)

**Interfaces:**
- Consumes: Task 1 client/gate/errors.
- Produces: `type Tap2OpenConfigEntry = ConfigEntry[Tap2OpenCoordinator]`; `Tap2OpenCoordinator(hass, entry, client)` with `data: dict[int, Tap2OpenGate]` and attribute `client`. `PLATFORMS = [Platform.COVER]`.

- [ ] Step 1: Tests: `test_setup_and_unload` (state LOADED then NOT_LOADED); `test_setup_retry_on_connection_error` (SETUP_RETRY); `test_setup_auth_error_starts_reauth` (SETUP_ERROR + a reauth flow in progress); `test_update_auth_error_starts_reauth` after a successful setup.
- [ ] Step 2: Run → fail.
- [ ] Step 3: Implement coordinator (`Tap2OpenAuthError` → `ConfigEntryAuthFailed`, `Tap2OpenConnectionError` → `UpdateFailed`) and `async_setup_entry`/`async_unload_entry` (first refresh via `async_config_entry_first_refresh`, store in `entry.runtime_data`).
- [ ] Step 4: Run → pass.
- [ ] Step 5: Commit `feat: add coordinator and entry setup`.

### Task 3: Gate cover entities

**Files:**
- Create: `custom_components/tap2open/cover.py`, `custom_components/tap2open/entity.py`
- Test: `tests/test_cover.py`

**Interfaces:**
- Consumes: Task 2 coordinator.
- Produces: entity unique ID `f"{entry.unique_id}_{gate_id}"`; device identifiers `{(DOMAIN, str(gate_id))}`, name = gate name, manufacturer `Tap2Open`, model `Gate`, serial `str(gate_id)`; `has_entity_name=True`, `name=None` → entity id `cover.<gate_name>`.

- [ ] Step 1: Tests (use `freezer` + `async_fire_time_changed`):
  - `test_entities_created`: two gates → two covers, state `closed`, `device_class: gate`, `supported_features == CoverEntityFeature.OPEN`.
  - `test_open_sequence`: `cover.open_cover` → client called with gate id; state `opening`; +10 s → `open`; +5 s → `closed`.
  - `test_open_ignored_while_opening`: second `open_cover` while opening → client called once.
  - `test_open_failure`: client raises `Tap2OpenConnectionError` → `HomeAssistantError`, state back to `closed`.
  - `test_unavailable_when_disconnected`: gate `is_connected=False` → `unavailable`; gate missing from refreshed data → `unavailable`.
  - `test_new_gate_added_on_refresh`: refresh returns a third gate → third entity appears.
  - `test_unload_cancels_timers`: open, unload entry, advance 20 s → no errors and entity gone/unavailable.
- [ ] Step 2: Run → fail.
- [ ] Step 3: Implement. `entity.py`: `Tap2OpenEntity(CoordinatorEntity[Tap2OpenCoordinator])` with device info + `available` = super and gate present and `is_connected`. `cover.py`: internal state `closed|opening|open`; timers via `async_call_later`, both stored and cancelled in `async_will_remove_from_hass`; listener adds entities for unseen gate IDs.
- [ ] Step 4: Run all tests → pass.
- [ ] Step 5: Commit `feat: expose gates as cover entities`.

### Task 4: Config flow

**Files:**
- Create: `custom_components/tap2open/config_flow.py`, `custom_components/tap2open/strings.json`, `custom_components/tap2open/translations/en.json` (copy of strings.json)
- Modify: `manifest.json` (`config_flow: true`)
- Test: `tests/test_config_flow.py`

**Interfaces:**
- Consumes: Task 1 client. Errors keys: `invalid_auth`, `cannot_connect`, `unknown`. Aborts: `already_configured`, `reauth_successful`.

- [ ] Step 1: Tests: `test_user_flow_success` (title = username as entered, data has username/password, unique id = `username.strip().lower()`); `test_user_flow_errors` parametrized over the three error types then recovers; `test_user_flow_duplicate` (`" Me@Example.com "` vs existing `me@example.com`) → abort; `test_reauth_flow` updates password, aborts `reauth_successful`; `test_reauth_invalid_auth` shows error.
- [ ] Step 2: Run → fail.
- [ ] Step 3: Implement user step (username text, password `TextSelector(type=PASSWORD)`) and `reauth`/`reauth_confirm` (password only; username in description placeholder; `async_update_reload_and_abort(..., data_updates=...)`). Validation = login + list gates via a dedicated `DummyCookieJar` session.
- [ ] Step 4: Run all tests → pass.
- [ ] Step 5: Commit `feat: add config and reauth flows`.

### Task 5: Diagnostics

**Files:** Create `custom_components/tap2open/diagnostics.py`; Test `tests/test_diagnostics.py`.

- [ ] Step 1: Test: diagnostics output has `entry.data.password == "**REDACTED**"`, username redacted, and a `gates` list with `gate_id`, `name`, `is_connected`.
- [ ] Step 2: Run → fail. Step 3: implement with `async_redact_data`. Step 4: pass. Step 5: commit `feat: add diagnostics`.

### Task 6: Publishing files

**Files:** `LICENSE` (MIT), `README.md`, `hacs.json`, `.github/workflows/validate.yml` (hassfest + `hacs/action` category integration, `ignore: brands`), `.github/workflows/tests.yml` (ruff + pytest on Python 3.14), `.github/ISSUE_TEMPLATE/bug_report.md`.

- [ ] Step 1: Write files. README: install via HACS custom repository + manual, setup steps, how state is simulated, HomeKit Bridge note, diagnostics, disclaimer (not affiliated with Tap2Open), license.
- [ ] Step 2: `ruff check . && ruff format --check . && pytest -q` all green; `python -m json.tool` on every JSON file.
- [ ] Step 3: Commit `docs: add README, license, HACS metadata and CI`.
- [ ] Step 4: Push `main`, set repo description/topics required by HACS, confirm both workflows pass.
