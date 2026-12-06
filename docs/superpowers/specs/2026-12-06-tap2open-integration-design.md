# Tap2Open Home Assistant integration — design

## Intent

Port the `homebridge-tap2open` plugin (latest local version, `1.0.0-beta.3`) to a
Home Assistant custom integration so community gates managed by Tap2Open can be
opened from Home Assistant. It is published as open source and distributed
through HACS.

## Goals

- UI setup (config flow) asking for Tap2Open username and password, validated by
  logging in and listing gates before the entry is saved.
- Reauthentication flow when the password changes.
- Every gate on the account becomes a device with one cover entity
  (`device_class: gate`, open-only).
- Gate availability follows the API's `is_connected` flag; the gate list is
  polled every few minutes so new gates and offline state are picked up.
- HACS-ready repository: `hacs.json`, `manifest.json`, README, MIT license,
  GitHub Actions running hassfest, HACS validation and tests.

## Non-goals

- Closing gates (the API does not support it).
- Real gate state (the API does not report it).
- Homebridge's `reconnectInterval` option; Home Assistant's coordinator and
  config-entry retry handle reconnects.

## Constraints (from the API)

- Login: `POST https://tap2open.com/portal/login` with JSON
  `{username, password, chaff}` (chaff = 0–15 random printable chars). Response
  JSON holds `login_token`; the `JSESSIONID` cookie must be captured.
- List gates: `GET /portal/gate-info/full/lockout-time?<timestamp>` with headers
  `X-T2O-Login-Token` and `Cookie: JSESSIONID=…`; response `{gates: [...]}`,
  each gate with `gate_id`, `is_connected`, `parameters.description`.
- Open gate: `POST /portal/open-gate` with body `{gate_id}` and the same headers.
- The session is treated as valid for 15 minutes, then re-login.

## Approaches

1. **Coordinator + cover entities (chosen).** A `DataUpdateCoordinator` polls the
   gate list; each gate is a `CoverEntity` with only `OPEN`. Fits HA conventions,
   gives availability, and maps to a garage door when shared to Apple Home via
   HomeKit Bridge.
2. **Button entities.** Simpler, but loses the "garage door" model the user asked
   for and the HomeKit mapping.
3. **Discover once at startup (Homebridge parity).** No polling, so offline gates
   and newly added gates are never reflected. Rejected.

## Design

- `custom_components/tap2open/`
  - `api.py`: async aiohttp client (HA's shared session), `Tap2OpenAuthError`
    / `Tap2OpenConnectionError`, token cache with 15-minute TTL, one re-login
    retry on 401/403.
  - `coordinator.py`: polls `list_gates()` every 5 minutes; auth errors raise
    `ConfigEntryAuthFailed`, other errors `UpdateFailed`.
  - `config_flow.py`: user step + reauth step; unique ID = lower-cased username.
  - `cover.py`: one entity per gate. Opening shows `opening` for 10 s, `open`
    for 5 s, then `closed` (Homebridge timings). A repeat open while opening is
    ignored. Failures raise `HomeAssistantError`.
  - `diagnostics.py` with credentials redacted; `strings.json` + English
    translations.
- Gates that appear later are added on the next poll.

## Left to the builder

Exact HA/pytest versions, test layout, README wording, CI workflow details.
