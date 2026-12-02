# Fresco art TV: project plan and status

Last updated: 2026-12-01 (after an independent review). This is the single place to see where the project stands and what comes next. Details live in [README.md](README.md) (setup and usage), [CHANGES.md](CHANGES.md) (every deviation from the original plan, and why) and [BACKLIGHT-NOTES.md](BACKLIGHT-NOTES.md) (how the backlight really works).

## Goal
The onn Fresco 65" art TV in the family room (model R10G, Android 14) should:
1. Turn on and show art when someone comes into the room, using the ecobee thermostat's motion sensor across the room.
2. Show art from the Fresco's own Gallery app (Art Gallery slideshow).
3. Set its backlight from a schedule: time of day, sunrise and sunset, and clear / overcast / rain.
4. Turn off a set time after the room is empty, and only while it is showing art or sitting on the home screen.
5. Bring Gallery back if the TV is switched off while Gallery is running and later switched on again.

Home Assistant (HA) is the only hub.

## Status at a glance

| Area | State |
| --- | --- |
| HA package in the repo | Reviewed and fixed (CHANGES.md row 15). Offline checks pass. |
| HA package installed in HA | **The pre-review version.** It is installed and loaded (77 entities, 5 automations, 3 scripts) with the default schedule. **Redeploy the reviewed version first (Phase 0).** |
| Master switch `input_boolean.fresco_automation_enabled` | **Off on purpose.** The TV integrations are missing (Phase 1). |
| Schedule: 6 blocks, sun-relative starts, 3 sky tiers | **Working in HA.** Today's computed starts are 07:48, 10:00, 15:03, 16:33, 18:03 and 23:00. |
| Sky detection from `weather.forecast_home` (Met.no) | **Working.** Cloud cover and conditions come through. |
| Motion sensor `binary_sensor.heat_commander_motion` | **Exists.** Thermostat in the Family Room area, via HomeKit Device. Assumed to be the sensor facing the TV. |
| Gallery launch (app, then Enter, then Enter) | **Tested over adb from a PC.** Not yet run from HA. |
| Backlight via the Gallery Menu slider | **Tested over adb from a PC:** levels 35, 0 and 100 confirmed in the logs. The new lock and slideshow check were tested on the TV with echo in place of keys. Not yet run from HA. |
| Android TV Remote integration | **Not set up.** |
| ADB integration | **Not set up.** It also has a compatibility problem (Phase 1). |
| Offline checks (`tests/validate_ha.py`) | **All pass.** They cover YAML parsing, template compiling and logic simulation, including the review's failure scenarios. |
| Dashboard card (`homeassistant/dashboard_fresco.yaml`) | Ready. Not yet added to a dashboard. |

## What is installed in Home Assistant
- `/config/packages/fresco_art.yaml` (hand-written logic) and `/config/packages/fresco_art_blocks.yaml` (generated schedule blocks). Both are the **pre-review** versions until Phase 0.
- `configuration.yaml` now has `homeassistant: packages: !include_dir_named packages`. The original is backed up as `configuration.yaml.bak-20261201-fresco`.
- The config check passed and HA was restarted. `script.fresco_load_default_schedule` has run.

## Entity map

| Role | Entity | Status |
| --- | --- | --- |
| Motion | `binary_sensor.heat_commander_motion` | Real |
| TV via Cast (used only as an on/off signal) | `media_player.googletv6032` | Real |
| Weather | `weather.forecast_home` | Real |
| TV via Android TV Remote | `media_player.fresco_tv` | **Placeholder** |
| Remote (key presses) | `remote.fresco_tv` | **Placeholder** |
| TV via ADB (shell commands, wake/sleep, backlight) | `media_player.fresco_tv_adb` | **Placeholder** |

## Next steps

### Phase 0: deploy the reviewed package
1. Run `tests/validate_ha.py`.
2. Copy both package files to `/config/packages/`.
3. In Developer Tools > YAML, run Check configuration.
4. Reload: Automations, Scripts, Template entities and Input text. Or restart.
5. Run `script.fresco_load_default_schedule` once. This sets the art app list, which no longer has an `initial:` value. Then confirm the master switch is still off.

### Phase 1: TV integrations (blocking)
1. **Reserve the TV's IP** (192.168.0.133) in the router, so the ADB and Remote integrations don't break after a DHCP change.
2. **Android TV Remote:**
   - Add the integration in HA and enter the pairing code shown on the TV. Do this when nobody is watching.
   - Note the new `media_player.*` and `remote.*` IDs.
3. **ADB:**
   - HA's Android Debug Bridge integration can't pair with Android 14 Wireless debugging. It needs the older ADB connection on port 5555.
   - Enable it from the PC over the existing wireless connection with `adb tcpip 5555`.
   - Add the HA Android Debug Bridge integration on port 5555.
   - On the TV, accept the key prompt and **tick "Always allow from this computer"**.
   - In the integration's options, **turn screencap off**. The TV only has 2 GB of RAM.
   - **Risk:** port 5555 may not survive a full TV reboot. Test standby and then a real power cycle.
   - If it doesn't survive, re-enabling 5555 always needs an existing ADB connection: HA can't do it on its own. Realistic fallbacks:
     - **(a)** Re-run `adb tcpip 5555` from the PC after each reboot (the TV rarely reboots).
     - **(b)** Pair an always-on adb host, such as an ADB server add-on, with Wireless debugging. Uncertain: Wireless debugging uses a random port, so this only works if adb's mDNS auto-connect finds it.
     - **(c)** Drop ADB and use Android TV Remote only. Gallery would then be launched through the Remote integration. Backlight keys would come from `remote.send_command` without the slideshow check, which needs a redesign.
4. Put the real IDs in place of the three placeholders in `fresco_art.yaml`, then repeat Phase 0 steps 1-4.

### Phase 2: live tests in HA (master switch still off; run scripts by hand)
1. **`app_id`:** check what the Android TV Remote entity reports in each state:
   - Gallery slideshow running: expected `com.mk.tv.gallery`.
   - Home screen: expected `com.google.android.apps.tv.launcherx`.
   - Netflix or YouTube.
   - TV off.

   Starting Gallery, the off check, resume and the "already in Gallery" check all depend on these values. A wrong value makes those steps do nothing, which is safe, but they won't work. On the Cast entity, `app_id` is `AndroidNativeApp`, which is no use here.
2. **Cast state:** record what `media_player.googletv6032` reports when the TV is off, in standby and in use. Motion-on trusts it while the Android TV Remote entity is unavailable.
3. **Start art:** run `script.fresco_start_art` from the home screen. Gallery should reach the slideshow. Then try it with ADB disconnected: it must stop without pressing Enter.
4. **Backlight:** run `script.fresco_apply_brightness` during the slideshow and watch the slider value. Run it twice quickly: the second run must wait for the first. Run it from Gallery's dashboard: nothing may be pressed.
5. **Sky override:** set "Sky detection" to Always overcast, then Always rain. About 10 s later the backlight should follow. Then set it back to Auto.
6. **Wake and sleep:** after the TV has been off for several hours, test ADB WAKEUP (`input keyevent 224`) and Android TV Remote turn_on. Test ADB SLEEP (`input keyevent 223`).
7. **Resume:**
   - Switch the TV off while Gallery runs, wait more than 2 minutes, then switch it on with the remote. Gallery should come back.
   - Also find out whether the TV does this by itself.
   - Then switch the TV on and open Netflix within 10 s. Gallery must not take over.
8. **TV's own power-off timer:** check Google TV's "turn off display" / energy-saver timer. It would switch art off in an occupied room. Disable it or set it longer than any stay-on time.

### Phase 3: go live
1. Add the dashboard card to a dashboard.
2. **Supervised day:**
   - Set every block's stay-on to 2 minutes and turn the master switch on.
   - Check these cases:
     - walk in: the TV wakes and shows art;
     - walk out: the TV is off a few minutes later;
     - watch a show while sitting still: the TV is never turned off or taken over;
     - restart HA while a show plays: nothing happens on the TV.
3. Set normal stay-on times. Then watch for a few days and tune:
   - backlight levels per block and sky tier;
   - sunset offsets, in case ridges hide the sun early;
   - stay-on minutes;
   - the overcast threshold.

### Phase 4: later (decided, not started)
- **Light sensor:** a Zigbee illuminance sensor, to replace or refine the weather-based sky tiers and handle terrain shading.
- **Voice overrides (Alexa and Google):**
  - Expose a template light called "Art TV". On wakes the TV and starts Gallery. Off turns the TV off and holds off motion for a while. Brightness % sets a backlight override.
  - Also expose an "art automation" switch.
  - Route: Home Assistant Cloud (Nabu Casa) is easiest. Free manual Alexa and Google setups, or a Matter bridge, are the alternatives.
  - Still to decide: whether an override lasts until the next block starts or for N hours.

## Rollback
- **Stop everything now:** switch off `input_boolean.fresco_automation_enabled`. This stops motion-on, the off timer, scheduled backlight and resume. Only the "remember Gallery at shutdown" bookkeeping keeps running, and it never touches the TV.
- **Stop one part:** disable that automation in Settings > Automations.
- **Remove the package:**
  1. Delete both files from `/config/packages/`.
  2. Restore `configuration.yaml` from `configuration.yaml.bak-20261201-fresco`, or remove the `homeassistant: packages:` lines.
  3. Check configuration, then restart.
- **TV side:**
  - Delete the lock directory if it is left over: `adb shell rmdir /data/local/tmp/fresco_backlight.lock`. A stale lock clears itself after 2 minutes anyway.
  - Turn off Developer options to disable ADB.

## Decisions made
- HA only. The ecobee comes in over HomeKit Device for fast local motion.
- Art comes from the native Gallery app. Google Ambient Mode is a fallback method.
- **Backlight uses the Gallery app's slider, not Android brightness.** Confirmed on the TV: the slider overrides the system setting while Gallery runs. The logs show it drives the panel PWM; slider 0 = 20% output and 100 = full output.
- The schedule has 6 blocks. Each starts at a fixed time, at sunrise ± offset, or at sunset ± offset.
- There are three sky tiers per block: clear, overcast and rain.
- Overcast and rain levels default lower than clear, because a darker room needs less backlight.
- Stay-on time is set per block and counted from when the sensor stops reporting motion. The ecobee adds about 4 minutes before it reports clear.
- **Wake and sleep:** wake with Android TV Remote plus ADB WAKEUP, and sleep with ADB SLEEP. Cast is used only as a state signal: its turn_on can bring up the Cast receiver screen.
- **Resume also fires after the off timer shut the TV down.** You asked for this: "when the tv is shut off with the gallery running the gallery will auto-run when the tv turns on again". The review flagged that it can surprise someone who switches on the TV to watch something. Mitigations:
  - It runs only once per shutdown.
  - It waits 10 s and only acts from the home screen.
  - It ignores HA restarts.
  - Each Enter is re-checked.

  **Revisit after Phase 2 step 7** if it still gets in the way.

## Risks and unknowns
- ADB on port 5555 may not survive a TV reboot (Phase 1). Every ADB-dependent step stops safely if ADB is down, but then art, backlight and sleep don't happen.
- `app_id` reporting is unverified (Phase 2.1). Wrong values make the guarded steps do nothing.
- Wake from deep standby over Wi-Fi is unverified.
- The Gallery key sequence assumes the menu order Playback Modes, Frame, Backlight. A Gallery app update could change it. The slideshow check limits the damage to the slideshow's own menu.
- Google TV's own display-off timer could switch art off in an occupied room (Phase 2.8).
- Weather data is not local. Expect hour-to-hour misses from valley fog, ridge clouds and pop-up storms until the light sensor arrives.
- Sun-relative blocks can reorder with large offsets. With the defaults at this latitude, block 5 (sunset + 1 h) is at its latest around 21:45, so it stays before block 6 at 23:00. Recheck if you change offsets.

## Maintenance
- Change the number of blocks or their defaults: edit the table in `scripts/New-FrescoBlocks.ps1`, then run it.
- Check before deploying: `tests/validate_ha.py` (see README for setup).
- Deploy: see Phase 0.
