# Tap2Open for Home Assistant

<p align="center">
  <img src="https://about.tap2open.com/wp-content/uploads/2021/09/logo.svg" alt="Tap2Open logo" width="300">
</p>

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories/)
[![Validate](https://github.com/barros001/hass-tap2open/actions/workflows/validate.yml/badge.svg)](https://github.com/barros001/hass-tap2open/actions/workflows/validate.yml)
[![Tests](https://github.com/barros001/hass-tap2open/actions/workflows/tests.yml/badge.svg)](https://github.com/barros001/hass-tap2open/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Open your community's [Tap2Open](https://about.tap2open.com) gates from Home Assistant.

Sign in with the same username and password you use in the Tap2Open app. Every gate on
your account shows up as a gate you can open from dashboards, automations, scripts, voice
assistants, and Apple Home (through Home Assistant's HomeKit Bridge).

## Features

- Set up entirely from the UI. No YAML.
- One device per gate, each with a gate cover entity.
- Gates added to your account later appear automatically.
- A gate shows as unavailable when Tap2Open reports it offline or it is removed from
  your account.
- A gate that is removed from your account can be deleted from its device page
  (⋮ → **Delete**). If it is added back later, it reappears on its own.
- If your password changes, Home Assistant asks you to re-enter it.
- Diagnostics download with your credentials removed.

### What it cannot do

Tap2Open can only *open* gates. It cannot close them, and it does not report whether a
gate is open. After you open a gate, the integration shows it as **opening** for 10
seconds, **open** for 5 seconds, and then **closed** again. Opening a gate that is
already opening or open does nothing.

## Installation

### HACS (recommended)

1. In Home Assistant, open **HACS**.
2. Open the menu (⋮) in the top right and choose **Custom repositories**.
3. Add `https://github.com/barros001/hass-tap2open` with the type **Integration**.
4. Search for **Tap2Open**, open it, and select **Download**.
5. Restart Home Assistant.

### Manual

1. Download the [latest release](https://github.com/barros001/hass-tap2open/releases).
2. Copy the `custom_components/tap2open` folder into the `custom_components` folder of
   your Home Assistant configuration directory.
3. Restart Home Assistant.

## Setup

1. Go to **Settings → Devices & services**.
2. Select **Add integration** and search for **Tap2Open**.
3. Enter your Tap2Open username and password.

You can add more than one Tap2Open account. Each is added once; usernames are compared
without regard to case.

## Entities

Each gate gets a device named after the gate (for example, *Front Gate*) with one cover
entity, such as `cover.front_gate`. The entity uses the `gate` device class and supports
only **Open**.

Home Assistant checks the gate list every 5 minutes, and every 30 seconds after a failed
check until Tap2Open answers again.

### Example automation

Open the front gate when you arrive home:

```yaml
automation:
  - alias: Open the front gate when arriving
    triggers:
      - trigger: zone
        entity_id: person.you
        zone: zone.home
        event: enter
    actions:
      - action: cover.open_cover
        target:
          entity_id: cover.front_gate
```

### Apple Home

If you share the gates to Apple Home with the
[HomeKit Bridge](https://www.home-assistant.io/integrations/homekit/) integration, they
appear as garage doors, the same way the Homebridge plugin showed them.

## Coming from Homebridge

This integration replaces the
[`homebridge-tap2open`](https://github.com/barros001/homebridge-tap2open) plugin. It talks
to the same Tap2Open API, uses the same opening timings, and drops the
`reconnectInterval` option, because Home Assistant retries on its own.

## Troubleshooting

To turn on debug logging, open **Settings → Devices & services → Tap2Open** and select
**Enable debug logging**. Reproduce the problem, then disable debug logging to download
the log. You can also add this to `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.tap2open: debug
```

When you [open an issue](https://github.com/barros001/hass-tap2open/issues), attach the
diagnostics file from the integration's menu (⋮ → **Download diagnostics**). Your username
and password are removed from it automatically.

## Development

```bash
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python -r requirements_test.txt
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest
```

## Disclaimer

This project is not affiliated with or endorsed by Tap2Open. Tap2Open is a trademark of
its respective owner. The integration uses the same web API as the Tap2Open app and may
stop working if Tap2Open changes it.

## License

[MIT](LICENSE)
