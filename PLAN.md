# Fresco art TV: project plan and status

Last updated: 2026-12-01. This is the single place to see where the project stands and what comes next. Details live in [README.md](README.md) (setup and usage), [CHANGES.md](CHANGES.md) (every deviation from the original plan, and why) and [BACKLIGHT-NOTES.md](BACKLIGHT-NOTES.md) (how the backlight really works).

## Goal
The onn Fresco 65" art TV in the family room (model R10G, Android 14) should:
1. Turn on and show art when someone comes into the room, using the ecobee thermostat's motion sensor across the room.
2. Show art from the Fresco's own Gallery app (Art Gallery slideshow).
3. Set its backlight from a schedule: time of day, sunrise and sunset, and clear / overcast / rain.
4. Turn off a set time after the room is empty, and only while it is showing art.
5. Bring Gallery back if the TV is switched off while Gallery is running and later switched on again.

Home Assistant (HA) is the only hub.

## Status at a glance

| Area | State |
| --- | --- |
| HA package (`homeassistant/packages/*.yaml`) | **Installed in HA** and loaded after a restart: 77 entities, 5 automations, 3 scripts. The default schedule is loaded. |
| Master switch `input_boolean.fresco_automation_enabled` | **Off on purpose.** The TV integrations are missing (see Phase 1). |
| Schedule: 6 blocks, sun-relative starts, 3 sky tiers | **Working in HA.** Today's computed starts are 07:48, 10:00, 15:03, 16:33, 18:03 and 23:00. |
| Sky detection from `weather.forecast_home` (Met.no) | **Working.** Reported cloud cover and conditions come through. |
| Motion sensor `binary_sensor.heat_commander_motion` | **Exists.** Thermostat in the Family Room area, via HomeKit Device. Assumed to be the sensor facing the TV. |
| Gallery launch (app, then Enter, then Enter) | **Tested over adb from a PC.** Not yet run from HA. |
| Backlight via the Gallery Menu slider (key presses) | **Tested over adb from a PC:** levels 35, 0 and 100 confirmed in the logs. Not yet run from HA. |
| Android TV Remote integration | **Not set up.** |
| ADB integration | **Not set up.** It also has a compatibility problem (see Phase 1). |
| Offline checks (`tests/validate_ha.py`) | **All pass.** They cover YAML parsing, template compiling and logic simulation. |
| Dashboard card (`homeassistant/dashboard_fresco.yaml`) | Ready. Not yet added to a dashboard. |

## What is installed in Home Assistant
- `/config/packages/fresco_art.yaml` (hand-written logic) and `/config/packages/fresco_art_blocks.yaml` (generated schedule blocks).
- `configuration.yaml` now has `homeassistant: packages: !include_dir_named packages`. The original is backed up as `configuration.yaml.bak-20261201-fresco`.
- The config check passed and HA was restarted. `script.fresco_load_default_schedule` has run.

## Entity map

| Role | Entity | Status |
| --- | --- | --- |
| Motion | `binary_sensor.heat_commander_motion` | Real |
| TV via Cast (wake helper) | `media_player.googletv6032` | Real |
| Weather | `weather.forecast_home` | Real |
| TV via Android TV Remote | `media_player.fresco_tv` | **Placeholder** |
| Remote (key presses) | `remote.fresco_tv` | **Placeholder** |
| TV via ADB (shell commands) | `media_player.fresco_tv_adb` | **Placeholder** |

## Next steps

### Phase 1: TV integrations (blocking)
1. **Android TV Remote:** add the integration in HA and enter the pairing code shown on the TV. Do this when nobody is watching. Note the new `media_player.*` and `remote.*` IDs.
2. **ADB:**
   - The TV uses Android 14 Wireless debugging (pairing code, random port). HA's ADB integration can't pair that way; it needs the older ADB connection on port 5555.
   - Plan: from the PC, run `adb tcpip 5555` over the existing wireless connection, then add HA's Android Debug Bridge integration on port 5555 and accept the key prompt on the TV.
   - **Risk:** port 5555 may not survive a full TV reboot. Test standby and a power cycle. If it doesn't survive, options are:
     - an HA automation that re-enables it;
     - the ADB server add-on;
     - giving up ADB and using the Android TV Remote integration's key commands only. That loses the background backlight command, which would need rework.
3. Put the real IDs in place of the three placeholders in `fresco_art.yaml`, run `tests/validate_ha.py`, copy the file to `/config/packages/`, and reload (or restart).

### Phase 2: live tests in HA (master switch still off)
1. **`app_id`:** check what the Android TV Remote entity reports while the Gallery slideshow runs. It is expected to be `com.mk.tv.gallery`. The backlight script, the resume automation and the "already in Gallery" check all depend on it. On the Cast entity, `app_id` is `AndroidNativeApp`, which is no use here.
2. **Start art:** run `script.fresco_start_art` with the TV on the home screen. Gallery should reach the slideshow.
3. **Backlight:** run `script.fresco_apply_brightness` during the slideshow and watch the slider value.
4. **Sky override:** set "Sky detection" to Always overcast or Always rain and confirm the backlight changes. Then set it back to Auto.
5. **Wake:** test wake from standby after the TV has been off for several hours, through Android TV Remote and through Cast.
6. **Resume:** switch the TV off while Gallery runs, switch it on with the remote, and confirm Gallery comes back. Also find out whether the TV does this by itself.

### Phase 3: go live
1. Add the dashboard card to a dashboard.
2. Turn on the master switch.
3. Watch it for a few days, then tune:
   - backlight levels per block and sky tier;
   - sunset offsets, in case ridges hide the sun early;
   - stay-on minutes;
   - the overcast threshold.

### Phase 4: later (decided, not started)
- **Light sensor:** a Zigbee illuminance sensor, to replace or refine the weather-based sky tiers and handle terrain shading. The design is to drive the tiers, or a continuous backlight curve, from measured light, with weather as a fallback.
- **Voice overrides (Alexa and Google):**
  - Expose a template light called "Art TV". On wakes the TV and starts Gallery. Off turns the TV off and holds off motion for a while. Brightness % sets a backlight override.
  - Also expose an "art automation" switch.
  - Route: Home Assistant Cloud (Nabu Casa) is easiest. Free manual Alexa and Google setups, or a Matter bridge, are the alternatives.
  - Still to decide: whether an override lasts until the next block starts or for N hours.

## Decisions made
- HA only. The ecobee comes in over HomeKit Device for fast local motion.
- Art comes from the native Gallery app. Google Ambient Mode is a fallback method.
- **Backlight uses the Gallery app's slider, not Android brightness.** Confirmed on the TV: the slider overrides the system setting while Gallery runs. The logs show it drives the panel PWM; slider 0 = 20% output and 100 = full output.
- The schedule has 6 blocks. Each starts at a fixed time, at sunrise ± offset, or at sunset ± offset.
- There are three sky tiers per block: clear, overcast and rain.
- Overcast and rain levels default lower than clear, because a darker room needs less backlight.
- Stay-on time is set per block and counted from when the sensor reports the room clear. The ecobee adds about 4 minutes before it reports clear.

## Risks and unknowns
- ADB on port 5555 may not survive a TV reboot (Phase 1).
- `app_id` reporting is unverified (Phase 2).
- Wake from deep standby over Wi-Fi is unverified.
- The Gallery key sequence assumes the menu order Playback Modes, Frame, Backlight. A Gallery app update could change it.
- Weather data is not local. Expect hour-to-hour misses from valley fog, ridge clouds and pop-up storms until the light sensor arrives.

## Maintenance
- Change the number of blocks or their defaults: edit the table in `scripts/New-FrescoBlocks.ps1`, then run it.
- Check before deploying: `tests/validate_ha.py` (see README for setup).
- Deploy: copy both package files to `/config/packages/` on the HA host's `config` share, then use Developer Tools > YAML to check the configuration and reload, or restart.
