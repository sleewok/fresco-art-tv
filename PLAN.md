# Fresco art TV: project plan and status

Last updated: 2026-12-02 (picture-backlight helper, screensaver mode, live-tested). This is the single place to see where the project stands and what comes next. Details live in [README.md](README.md) (setup and usage), [CHANGES.md](CHANGES.md) (every deviation from the original plan, and why) and [BACKLIGHT-NOTES.md](BACKLIGHT-NOTES.md) (how the backlight really works).

## Goal
The onn Fresco 65" art TV in the family room (model R10G, Android 14) should:
1. Turn on and show art when someone comes into the room, using the Sonoff SNZB-03PR2 motion sensor.
2. Show art from the Fresco's own Gallery app (Art Gallery slideshow).
3. Set its backlight from a schedule: time of day, sunrise and sunset, and clear / overcast / rain.
4. Turn off a set time after the room is empty, and only while it is showing art or sitting on the home screen.
5. Bring Gallery back if the TV is switched off while Gallery is running and later switched on again.

Home Assistant (HA) is the only hub.

## Status at a glance

| Area | State |
| --- | --- |
| HA package | **Live.** The repo version is deployed (config check valid). The master switch `input_boolean.fresco_automation_enabled` is **on**. |
| Integrations | **Android TV Remote** (`media_player.family_room`, `remote.family_room`) and **ADB** (`media_player.android_tv_192_168_0_133`, port 5555) are set up and working. |
| ADB port 5555 after a TV reboot | **Survives.** The TV re-opens 5555 at boot (`service.adb.tcp.port=5555`), and HA reconnected on its own about 90 s after the reboot. |
| Start art from HA | **Verified.** It asks the TV which screen is in front and takes one step at a time. Art page: 1 Enter. Dashboard: 2 Enters. Home screen: launch. Another app: left alone for resume, replaced for motion-on. |
| Backlight from HA | **Verified (2026-12-02).** Sets the TV's picture backlight with a helper program on the TV: no key presses, nothing on screen, under Gallery and the screensaver. Only acts while art is in front. The normal backlight (default 70) is put back 20 s after art ends. The value survives a TV reboot. |
| Manual backlight slider | **Added 2026-12-06.** `input_number.fresco_manual_backlight` on the dashboard sets the TV's picture backlight at once, under either art method and outside art. The scheduled apply may overwrite it at the next block or sky-tier change. "Read backlight from TV" refreshes the slider. |
| Screensaver mode | **Verified from HA.** The "Screensaver" choice presses BACK on the home screen, one press at a time, until the screensaver is in front, then applies the scheduled level. The old ambient_adb option was removed (it can't work on this TV). Pick Gallery app or Screensaver in "Fresco art app" on the dashboard. Resume after a power cycle is verified; the off timer qualifies it as art (a real shutdown is not yet waited out). |
| Sleep / wake | **Verified.** ADB SLEEP turns the TV off within about 3 s. Android TV Remote turn_on and the motion-on actions wake it. |
| Resume after power-on | **Verified.** It acts when the TV comes back to the home screen or into Gallery (the remote's power button often lands on Gallery's art page, which then needs one Enter). |
| Motion-on actions | **Verified** with the conditions skipped, because it was block 6 (no auto-on overnight). The TV went from asleep to the slideshow with the backlight at 35. |
| Off after stay-on time | **Verified live.** Motion cleared at 00:01:59, and at 00:07:00 (block 6's 5 min stay-on) the automation slept the TV with ADB SLEEP. Gallery was recorded for resume. |
| Schedule and sky tiers | **Working in HA.** Starts follow sunrise and sunset. The sky override switched the backlight target (rain 30, clear 35). |
| Dashboard | **Added** as a new sidebar dashboard, "Fresco art TV" (`/fresco-art`). The defaults button asks for confirmation. |
| Offline checks (`tests/validate_ha.py`) | **All pass.** |

## What is installed in Home Assistant
- `/config/packages/fresco_art.yaml` and `/config/packages/fresco_art_blocks.yaml`, matching this repo.
- `configuration.yaml` has `homeassistant: packages: !include_dir_named packages`. The original is backed up as `configuration.yaml.bak-20261201-fresco`.
- **Integrations:**
  - Android TV Remote: "Family Room".
  - Android Debug Bridge: "192.168.0.133". Options: screencap off; turn_on = `input keyevent 224`; turn_off = `input keyevent 223`.
- Dashboard "Fresco art TV" at `/fresco-art`.

## Entity map

| Role | Entity |
| --- | --- |
| Motion | `binary_sensor.sonoff_snzb_03pr2` (ZHA) |
| Light (lux) | `sensor.sonoff_snzb_03pr2_illuminance` |
| TV on/off and foreground app | `media_player.family_room` (Android TV Remote). Reports `on`/`off`; `app_id` is the Android package. |
| Key presses | `remote.family_room` |
| Shell commands, wake/sleep, backlight | `media_player.android_tv_192_168_0_133` (ADB). Its own `off` state is unreliable: it reads "off" on the home screen. It is only used as a fallback signal. |
| Not used | `media_player.googletv6032` (Cast). It reads "off" while the TV plays an app. |

## Phases

### Phase 0: deploy the reviewed package. **Done.**

### Phase 1: TV integrations. **Done**, except:
- [x] **Reserved 192.168.0.133 for the TV in the router** (Cudy), done by the user 2026-12-02. Without it, a DHCP change would break ADB and the Remote integration.

### Phase 2: live tests. **Done**, with these findings and fixes (CHANGES.md row 16):
- **`app_id` values:** `com.mk.tv.gallery` (Gallery), `com.google.android.apps.tv.launcherx` (home screen), the app's own package for others (for example `com.disney.disneyplus`).
- **Background commands:** HA's ADB integration kills a plain background child when its session closes, and cuts foreground commands off at about 10 s. The backlight command now uses a double fork.
- **Cast** reads "off" while the TV is on, so it was dropped.
- **Android TV Remote** re-reports "off" while the TV stays off, so resume now uses a recorded shutdown time.
- **TV timers:**
  - Display off after 10 min. Gallery holds a screen-on wake lock while the slideshow runs.
  - Sleep after 60 min without input.
  - The "turn off after inactivity" energy saver is disabled (`mAttentiveTimeoutSetting=-1`).
  - See the open item below.

### Phase 3: go live. **In progress.**
- [x] Dashboard added.
- [x] Master switch on, with the default schedule.
- [x] **First real off.** Seen 2026-12-02 00:07, exactly stay-on after motion cleared.
- [x] **First real morning** (2026-12-02, about 08:06): the TV woke from overnight standby and showed art at block 1's level, going by the TV's log.
- [x] **Screensaver mode** (2026-12-02): the Android TV Remote entity reports `com.google.android.apps.tv.dreamx` during the screensaver, which is in the art list, so the off timer treats it as art. Resume works: with Screensaver selected, a power off/on goes back to the screensaver in about 4 s (HOME first if the TV lands in Gallery, then BACK). Still to see: a real off-timer shutdown while the screensaver is showing (the rule is satisfied by the states above; not waited out).
- [ ] **60-minute sleep timer.** Check whether the TV sleeps by itself after an hour of slideshow in an occupied room (`sleep_timeout=3600000`). If it does, set it longer or to never in the TV's settings, or ask for it to be set over ADB.
- [ ] **Supervised check** (you, when home):
  - walk in: art;
  - walk out: TV off after stay-on;
  - watch a show while sitting still: never interrupted;
  - switch on from the remote to watch something: Gallery must not take over unless you stay on the home screen for 10 s after a Gallery shutdown.
- [ ] **Tune after a few days:**
  - levels per block and sky tier;
  - sun offsets, in case ridges hide the sun early;
  - stay-on minutes;
  - the two lux thresholds (overcast and dark).

### Phase 4: later (decided, not started)
- **Light sensor and motion: live 2026-12-06.** The Sonoff SNZB-03PR2 (ZHA) replaced the ecobee for motion and the weather for sky tiers. To do: place the sensor, read it on a clear and a grey day, and set "Overcast below" and "Dark below" (defaults 100 and 30 lx are guesses). Not yet seen: a real walk-in waking the TV from this sensor.
- **Voice overrides (Alexa and Google):**
  - Expose a template light called "Art TV". On wakes the TV and starts Gallery. Off sleeps it and holds off motion. Brightness % sets a backlight override.
  - Also expose an "art automation" switch.
  - Route: Home Assistant Cloud (Nabu Casa) is easiest. Free manual Alexa and Google setups, or a Matter bridge, are the alternatives.
  - Still to decide: whether an override lasts until the next block starts or for N hours.

## Rollback
- **Stop everything now:** switch off `input_boolean.fresco_automation_enabled`, from the "Fresco art TV" dashboard. This stops motion-on, the off timer, scheduled backlight and resume. The shutdown bookkeeping keeps running, and it never touches the TV.
- **Stop one part:** disable that automation in Settings > Automations.
- **Remove the package:**
  1. Delete both files from `/config/packages/`.
  2. Restore `configuration.yaml` from `configuration.yaml.bak-20261201-fresco`, or remove the `homeassistant: packages:` lines.
  3. Check configuration, then restart.
  4. Delete the "Fresco art TV" dashboard if you no longer want it.
- **TV side:**
  - Remove the two integrations.
  - Turn off Developer options to disable ADB.
  - A leftover lock directory (`/data/local/tmp/fresco_backlight.lock`) clears itself after 2 min.

## Decisions made
- HA only. Motion and light come from one Zigbee sensor (Sonoff SNZB-03PR2, ZHA). The ecobee and the weather are no longer used.
- Art comes from the native Gallery app. Google Ambient Mode is a fallback method.
- **Backlight uses the Gallery app's slider, not Android brightness.** The slider overrides the system setting while the slideshow runs. Slider 0 = 20% output and 100 = full output.
- The schedule has 6 blocks: fixed time, or sunrise / sunset Ã‚Â± offset. Each block has three sky tiers: clear, overcast and rain.
- Overcast and rain levels default lower than clear.
- Stay-on is set per block and counted from when the sensor stops reporting motion. The sensor waits 60 s (its own setting) before it reports clear.
- **Wake and sleep:** wake with Android TV Remote plus ADB WAKEUP; sleep with ADB SLEEP. Cast is not used.
- **Resume also fires after the off timer shut the TV down,** as you asked. Mitigations:
  - It runs only once per shutdown.
  - It waits 10 s and only acts from the home screen.
  - It needs a real shutdown more than 2 min earlier, so it ignores HA restarts.
  - Each Enter is re-checked.

  Revisit after the supervised check if it gets in the way.

## Risks and unknowns
- **The TV's 60-minute sleep timer** may switch art off in an occupied room. Continuous presence doesn't re-trigger motion-on (Phase 3 item).
- **Wake from overnight deep standby** is unverified until the first morning (Phase 3 item).
- **The Gallery key sequence assumes the menu order** Playback Modes, Frame, Backlight. A Gallery update could change it. The slideshow check limits the damage to the slideshow's own menu.
- **The lux thresholds are guesses** until the sensor is placed and read on a clear and a grey day. A sensor in a dim spot would read every day as overcast.
- **Sun-relative blocks can reorder with large offsets.** With the defaults at this latitude they stay in order.

## Maintenance
- Change the number of blocks or their defaults: edit the table in `scripts/New-FrescoBlocks.ps1`, then run it. This regenerates `fresco_art_blocks.yaml` and the dashboard YAML. The live dashboard at `/fresco-art` has to be updated by hand: paste the regenerated YAML.
- Check before deploying: `tests/validate_ha.py` (see README for setup).
- Deploy:
  1. Copy both package files to `/config/packages/` on the HA host's `config` share.
  2. In Developer Tools > YAML, run Check configuration.
  3. Reload Automations, Scripts, Template entities and the input helpers, or restart.
