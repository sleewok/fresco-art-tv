# Fresco art-TV automation

A Home Assistant (HA) package that wakes an Android TV art display on motion, starts art, sets the picture backlight from the room light, and puts the TV to sleep after the room has been empty. It was built for the onn Fresco R10G (Android 14) and a Zigbee motion and light sensor, and has been generalized so you can point it at your own TV and sensors.

## Features

- **Motion wakes the TV and starts art.** Two quiet windows (each with a start and end time, may wrap midnight) stop motion from turning the TV on.
- **Off timer.** The TV is put to sleep after the sensor has reported the room clear for the "stay on" time, but only while art or the home screen is showing.
- **Backlight follows the room light.** The lux reading is smoothed and mapped on a log scale to the TV's picture backlight. This part needs a Realtek TV and can be switched off.
- **Per-input rules.** For a TV that is already on an HDMI input, AV or an app, one switch per input decides whether motion may take it over.
- **Art methods.** "Gallery app" (the Fresco's own app), "Screensaver", or "Custom app".
- **Resume.** If the TV is switched off while Gallery runs and later switched on by hand, Gallery is brought back.
- **Pause art.** A snooze: motion does not wake the TV or start art until the pause ends. Start it with a button, or by turning the TV off by hand; switching the TV on by hand ends it.
- **Sensor-health alerts.** Offline, silent (nothing reported for hours) and low or critical battery, as a persistent notification and a phone push. They only watch and never touch the TV.
- **A five-tab dashboard**, including a Debug tab with a button for every script and automation.

## What to expect: the dashboard, tab by tab

Everything is run from one five-tab Home Assistant dashboard called "Fresco art TV". It works on a phone too: the everyday controls come first.

### Control: the everyday tab

![Control tab](docs/screenshots/control.png)

- One **master switch** stops everything that acts on the TV, so you can pause the automation at any time.
- Choose the **art method** (Gallery app, Screensaver or Custom app) and nudge the **backlight** with a slider.
- A **"Right now"** panel shows the TV, whether art is showing, motion, whether motion may wake the TV, and sensor health.
- Change how long the TV **stays on after the room clears** with plus and minus buttons.
- Gauges for **room light** and the **target backlight**.
- **Per-input switches** decide whether motion may take over HDMI 1, 2 and 3, AV / Live TV, or an app that is in front.

### Light and backlight: tune how bright the art looks

![Light and backlight tab](docs/screenshots/light-and-backlight.png)

- Set the **lux range** (dark end and bright end) and the **backlight range** it maps to. Brightness follows the room on a smooth log curve, day and night, with no schedule to maintain.
- Set a **normal backlight** that is restored when art ends.
- Switch backlight control **off** for a TV that is not Realtek.
- **24-hour graphs** of room light, target backlight, motion and TV state show what the automation has been doing.

### Quiet windows: no surprise wake-ups

![Quiet windows tab](docs/screenshots/quiet-windows.png)

- Two independent **windows** (a start and end time each) stop motion from turning the TV on. They can cross midnight.
- A live **"Motion may turn TV on"** tile shows at a glance whether a window is active right now.
- Quiet windows only block motion from waking the TV. They never turn it off or change the brightness.

### Status: everything at a glance

[![Status tab (top part; click for the whole tab)](docs/screenshots/status-preview.png)](docs/screenshots/status.png)

*Top of the tab only. Click the picture to see the whole tab.*

- A single **overview** of the TV, the detected input, art, motion, stay-on time, room light and backlight.
- **48-hour history graphs.**
- **Sensor-health alerts:** set the battery-low and battery-critical levels and how long the sensor may stay silent before you get a notification and a phone push.
- **Device settings:** the app ids and commands for your TV, as text boxes. Leave one empty to use the built-in default.
- **Load defaults** (behind a confirmation) to start from a sensible baseline.

### Debug: test every part by hand

[![Debug tab (top part; click for the whole tab)](docs/screenshots/debug-preview.png)](docs/screenshots/debug.png)

*Top of the tab only. Click the picture to see the whole tab.*

- A **button for every script and automation**, so you can check each step without waiting for motion.
- Read-only tests first: what is on screen, the current input, the current backlight.
- Single TV actions: Wake, Sleep, HOME, BACK, Open Gallery.
- A **3-hour logbook** ("What happened") that shows why art did or did not start.
- Buttons that change power or push to your phone ask for confirmation first.

## Supported and tested hardware

**Tested on the onn Fresco R10G only**, with a Sonoff SNZB-03PR2 sensor on Zigbee (ZHA). Other Android TVs may work with the "Screensaver" or "Custom app" art methods, but that is untested. The backlight control needs a Realtek TV (`scripts/Test-BacklightSupport.ps1` checks). Power-state behaviour (sleep, wake) is TV dependent; on the Fresco the TV's Energy mode must be set to "Increased" or wake from sleep fails (see [docs/SETUP.md](docs/SETUP.md), section 2.4). Deep sleep and wake may be unreliable on other TVs.

## Requirements

- Home Assistant 2024.10 or newer.
- The **Android TV Remote** and **Android Debug Bridge** integrations, both for the same TV (ADB on port 5555, screencap off).
- A motion or occupancy sensor. A lux sensor, a battery sensor and a phone notify action are optional.
- Optional: a Windows PC with PowerShell and Google's platform-tools, for the helper scripts in `scripts/`.

## Quick start

The full steps are in [docs/SETUP.md](docs/SETUP.md). In short:

1. On the TV: enable Developer options and ADB on port 5555 (pair with `scripts/Pair-Fresco.ps1` if the TV only offers Wireless debugging), and set Energy mode to "Increased".
2. In HA add the Android TV Remote and Android Debug Bridge integrations for the TV.
3. Find your seven entity ids (the table in SETUP.md section 3).
4. Replace the seven placeholders in `homeassistant/packages/fresco_art.yaml` and `homeassistant/dashboard_fresco.yaml`: find and replace, or `scripts/Apply-FrescoConfig.ps1` with a `fresco_config.json` copied from `fresco_config.example.json`.
5. Enable packages (`homeassistant: packages: !include_dir_named packages`) and copy the package to `<config>/packages/`.
6. Developer tools > YAML > Check configuration, then restart.
7. Paste the dashboard into a new dashboard's Raw configuration editor.
8. Run `script.fresco_load_defaults` once. The master switch stays off.
9. Set the art method and device settings for your TV; run `scripts/Test-BacklightSupport.ps1` and switch backlight control off if it is not supported.
10. Work through the verification checklist (SETUP.md section 10), then switch on `input_boolean.fresco_automation_enabled`.

## Documentation

| Document | What it is |
| --- | --- |
| [docs/SETUP.md](docs/SETUP.md) | Install guide, step by step |
| [docs/USAGE.md](docs/USAGE.md) | Day-to-day use: every setting and tab |
| [docs/CONFIG-POINTS.md](docs/CONFIG-POINTS.md) | Every place you edit or check, in one reference |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Setup problems and their causes |
| [docs/PROJECT-NOTES.md](docs/PROJECT-NOTES.md) | The original long README: behaviour details, build-time setup and checklists |
| [PLAN.md](PLAN.md) | Status, risks, rollback, audit |
| [CHANGES.md](CHANGES.md) | Every change from the original plan, and why |
| [POWER-NOTES.md](POWER-NOTES.md) | Standby and wake research, the Energy mode result, the Wake-on-LAN experiment that was removed |
| [BACKLIGHT-NOTES.md](BACKLIGHT-NOTES.md) | How the TV's backlight really works and how it is set |

## Repository layout

- `homeassistant/packages/fresco_art.yaml`: the one hand-written HA package (helpers, sensors, scripts, automations). The CONFIG block at its top lists what you edit.
- `homeassistant/dashboard_fresco.yaml`: the full dashboard definition.
- `scripts/`: PowerShell tools for the PC. The discovery and check scripts are read-only on the TV; `Test-FrescoBrightness.ps1` changes Android brightness temporarily and restores it. `measure-wake.ps1`, `send-wol.ps1` and `standby-probe.ps1` are research tools. `scripts/pq_helper/` builds the backlight helper that the package embeds.
- `tests/validate_ha.py`: offline checks.
- `fresco_config.example.json`: the seven entity ids for `Apply-FrescoConfig.ps1`.

## Developer check

`tests/validate_ha.py` parses the YAML (duplicate keys and accidental `on`/`off` boolean keys are errors), compiles every template and simulates the quiet windows, the lux curve, the backlight command, resume and the off timer. It is a simulation, not Home Assistant: it proves syntax and logic, not integration behaviour. It also guards against personal data (IP and MAC addresses, owner-specific names) in the repository. Run it on the unedited repository (it expects the placeholders to be present). One-time setup, then run it after any edit:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pyyaml jinja2
.\.venv\Scripts\python.exe -I .\tests\validate_ha.py .
```

## License

MIT. See [LICENSE](LICENSE).
