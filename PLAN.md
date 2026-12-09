# Fresco art TV: project plan and status

Last updated: 2026-12-06 (lux-driven backlight and quiet windows replace the schedule). This is the single place to see where the project stands and what comes next. Details live in [README.md](README.md) (overview), [docs/SETUP.md](docs/SETUP.md) (install), [docs/USAGE.md](docs/USAGE.md) (use), [docs/PROJECT-NOTES.md](docs/PROJECT-NOTES.md) (the long original README), [CHANGES.md](CHANGES.md) (every deviation from the original plan, and why) and [BACKLIGHT-NOTES.md](BACKLIGHT-NOTES.md) (how the backlight really works).

## Goal
The onn Fresco 65" art TV in its room (model R10G, Android 14) should:
1. Turn on and show art when someone comes into the room, using the Sonoff SNZB-03PR2 motion sensor.
2. Show art from the Fresco's own Gallery app (Art Gallery slideshow).
3. Set its backlight from the room light (lux), with quiet windows that stop motion from waking it.
4. Turn off a set time after the room is empty, and only while it is showing art or sitting on the home screen.
5. Bring Gallery back if the TV is switched off while Gallery is running and later switched on again.

Home Assistant (HA) is the only hub.

## Status at a glance

| Area | State |
| --- | --- |
| HA package | **Live.** The repo version is deployed (config check valid). The master switch `input_boolean.fresco_automation_enabled` is **on**. |
| Integrations | **Android TV Remote** (`media_player.your_tv_remote_player`, `remote.your_tv_remote`) and **ADB** (`media_player.your_tv_adb_player`, port 5555) are set up and working. |
| ADB port 5555 after a TV reboot | **Survives.** The TV re-opens 5555 at boot (`service.adb.tcp.port=5555`), and HA reconnected on its own about 90 s after the reboot. |
| Start art from HA | **Verified.** It asks the TV which screen is in front and takes one step at a time. Art page: 1 Enter. Dashboard: 2 Enters. Home screen: launch. Another app: left alone for resume, replaced for motion-on. |
| Backlight from HA | **Verified (2026-12-02).** Sets the TV's picture backlight with a helper program on the TV: no key presses, nothing on screen, under Gallery and the screensaver. Only acts while art is in front. The normal backlight (default 70) is put back 20 s after art ends. The value survives a TV reboot. |
| Manual backlight slider | **Added 2026-12-06.** `input_number.fresco_manual_backlight` on the dashboard sets the TV's picture backlight at once, under either art method and outside art. The lux-driven apply may overwrite it whenever the target level changes. "Read backlight from TV" refreshes the slider. |
| Screensaver mode | **Verified from HA.** The "Screensaver" choice presses BACK on the home screen, one press at a time, until the screensaver is in front, then applies the lux-driven level. The old ambient_adb option was removed (it can't work on this TV). Pick Gallery app or Screensaver in "Fresco art app" on the dashboard. Resume after a power cycle is verified; the off timer qualifies it as art (a real shutdown is not yet waited out). |
| Sleep / wake | **Verified.** ADB SLEEP turns the TV off within about 3 s. Android TV Remote turn_on and the motion-on actions wake it. |
| Resume after power-on | **Verified.** It acts when the TV comes back to the home screen or into Gallery (the remote's power button often lands on Gallery's art page, which then needs one Enter). |
| Motion-on actions | **Verified** with the conditions skipped, because it was block 6 (no auto-on overnight). The TV went from asleep to the slideshow with the backlight at 35. |
| Off after stay-on time | **Verified live.** Motion cleared at 00:01:59, and at 00:07:00 (block 6's 5 min stay-on) the automation slept the TV with ADB SLEEP. Gallery was recorded for resume. |
| Lux backlight and quiet windows | **Replaced the six-block schedule and sky tiers (2026-12-06).** Backlight = log-scale curve of the smoothed room lux between lux low and lux high; two quiet windows only block motion-on. Offline checks pass; deployed and live-tested for the numbers (not yet watched on a real art evening). Lux thresholds are guesses until the sensor is placed. |
| Learning mode | **Added 2026-12-09.** Switch on the Control tab (`input_boolean.fresco_learning_enabled`). While on and art is in front, every 5 minutes HA reads the TV's backlight; a value more than 1 away from what HA last set, still the same 20 s later with steady lux, is saved as a keyframe in `input_text.fresco_learned_keyframes`. `sensor.fresco_backlight_level` = log curve + keyframe corrections. Undo / Forget nearest / Clear all. Off after 2 h and at HA start. Offline checks pass; deployed state and live results: see the live-test notes below. |
| Dashboard | **Hand-written, five tabs** (sections view, built-in cards) in the sidebar dashboard "Fresco art TV" (`/fresco-art`): Control, Light and backlight, Quiet windows, Status, Debug. Debug (added 2026-12-06) is for manual tests: a button, a short description and live state for every script, automation and basic TV action, plus a logbook; risky buttons ask first. Load defaults sits at the bottom of Status behind a confirmation. `homeassistant/dashboard_fresco.yaml` is the full definition of the live dashboard. |
| Sensor health alerts | **Added 2026-12-06.** The Sonoff sensor feeds both the TV wake and the backlight, so a dead sensor fails silently. `sensor.fresco_health_status` (OK / Offline / Silent / Battery low / Battery critical) drives two automations that send a persistent notification and a push to the phone (`notify.your_phone_notify`): offline = light or motion entity unavailable for 10 min; silent = nothing reported for 6 h (editable); battery below 20 % (and a stronger alert below 10 %). One alert per problem, a reminder at most every 24 h, one short "sensor is back" message. Silence them with `input_boolean.fresco_health_alerts_enabled` (Status tab); they never touch the TV and ignore the master switch. The Debug tab has a Send TEST alert button. The delivery path (push) was not exercised on purpose; the offline logic is covered by `tests/validate_ha.py`, a real outage was not simulated. |
| Input handling (HDMI, AV, apps) | **Added 2026-12-06.** `sensor.fresco_current_input` + five per-input switches (`input_boolean.fresco_takeover_*`) decide whether motion may take over a TV that is already on an input. Detection verified live on this TV (Remote app_id `com.realtek.tv` plus ADB `current_source`); the full path HDMI 3 to HOME to the screensaver was run once from HA (about 18 s). The Gallery method's new HOME-from-HDMI and ADB Enter steps are **not yet run live**. See CHANGES.md row 26. |
| Audit | **Done 2026-12-06** (section "Audit" below, CHANGES.md row 27). |
| Offline checks (`tests/validate_ha.py`) | **All pass.** |

## What is installed in Home Assistant
- `/config/packages/fresco_art.yaml`, matching this repo. (`fresco_art_blocks.yaml` was removed on 2026-12-06.)
- `configuration.yaml` has `homeassistant: packages: !include_dir_named packages`. The original is backed up as `configuration.yaml.bak-20261201-fresco`.
- **Integrations:**
  - Android TV Remote: "<TV name>".
  - Android Debug Bridge: "<TV_IP>". Options: screencap off; turn_on = `input keyevent 224`; turn_off = `input keyevent 223`.
- Dashboard "Fresco art TV" at `/fresco-art`.

## Entity map

| Role | Entity |
| --- | --- |
| Motion | `binary_sensor.your_motion_sensor` (ZHA) |
| Light (lux) | `sensor.your_lux_sensor`, smoothed into `sensor.fresco_lux_smoothed`, then `sensor.fresco_backlight_level` |
| Quiet windows | `input_boolean.fresco_quiet{1,2}_enabled`, `input_datetime.fresco_quiet{1,2}_start` / `_end`, giving `binary_sensor.fresco_auto_on_allowed_now` |
| Stay on | `input_number.fresco_stay_on` |
| TV input | `sensor.fresco_current_input` (state: Off / Home / Art / HDMI 1-3 / AV / Live TV / Unknown input / App; attribute `takeover`), switches `input_boolean.fresco_takeover_hdmi1` / `_hdmi2` / `_hdmi3` / `_other_input` / `_apps`, internal `input_text.fresco_input_source`, `script.fresco_detect_input`, `automation.fresco_read_tv_input` |
| Sensor health | `sensor.fresco_health_status`, `binary_sensor.fresco_health_ok`; thresholds `input_number.fresco_health_battery_low` / `_battery_critical` / `_silent_hours`; switch `input_boolean.fresco_health_alerts_enabled`; internal sent times `input_number.fresco_health_*_sent`; scripts `fresco_health_notify`, `fresco_debug_health_test`; automations `fresco_health_alert`, `fresco_health_recover` |
| Curve settings | `input_number.fresco_lux_low`, `fresco_lux_high`, `fresco_backlight_min`, `fresco_backlight_max`, `fresco_normal_backlight` |
| TV on/off and foreground app | `media_player.your_tv_remote_player` (Android TV Remote). Reports `on`/`off`; `app_id` is the Android package. |
| Key presses | `remote.your_tv_remote` |
| Shell commands, wake/sleep, backlight | `media_player.your_tv_adb_player` (ADB). Its own `off` state is unreliable: it reads "off" on the home screen. It is only used as a fallback signal. |
| Historical, not used | The Cast media player. Early versions looked at it, but it reads "off" while the TV plays an app, so Cast is no longer used and no placeholder exists for it. |

## Phases

### Phase 0: deploy the reviewed package. **Done.**

### Phase 1: TV integrations. **Done**, except:
- [x] **Reserved <TV_IP> for the TV in the router** (your router), done by the user 2026-12-02. Without it, a DHCP change would break ADB and the Remote integration.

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
- [x] Master switch on (the old six-block schedule was replaced by the lux curve on 2026-12-06).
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
  - lux low and lux high (read "Room light, smoothed" on a bright and a dim day, once the sensor is placed), and the minimum and maximum backlight;
  - the quiet windows;
  - stay-on minutes.

### Phase 4: later (decided, not started)
- **Light sensor and motion: live 2026-12-06.** The Sonoff SNZB-03PR2 (ZHA) replaced the ecobee for motion and the weather for sky tiers. To do: place the sensor, read it on a bright and a dim day, and set lux low and lux high (defaults 10 and 500 are guesses; it reads about 30 lx by day where it sits now). Not yet seen: a real walk-in waking the TV from this sensor.
- **Voice overrides (Alexa and Google):**
  - Expose a template light called "Art TV". On wakes the TV and starts Gallery. Off sleeps it and holds off motion. Brightness % sets a backlight override.
  - Also expose an "art automation" switch.
  - Route: Home Assistant Cloud (Nabu Casa) is easiest. Free manual Alexa and Google setups, or a Matter bridge, are the alternatives.
  - Still to decide: whether an override lasts until the next light change or for N hours.

## Rollback
- **Stop everything now:** switch off `input_boolean.fresco_automation_enabled`, from the "Fresco art TV" dashboard. This stops motion-on, the off timer, the lux-driven backlight and resume. The shutdown bookkeeping keeps running, and it never touches the TV.
- **Stop one part:** disable that automation in Settings > Automations.
- **Remove the package:**
  1. Delete `fresco_art.yaml` from `/config/packages/`.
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
- **Backlight is the TV's picture backlight, not Android brightness or Gallery's slider** (see CHANGES.md row 18).
- The backlight comes from the room light, not a schedule: a log-scale curve of the smoothed lux between lux low (minimum) and lux high (maximum), rounded to 5. Two quiet windows only stop motion from turning the TV on.
- Stay-on is one setting and counted from when the sensor stops reporting motion. The sensor waits 60 s (its own setting) before it reports clear.
- **Wake and sleep:** wake with Android TV Remote plus ADB WAKEUP; sleep with ADB SLEEP. Cast is not used.
- **Resume also fires after the off timer shut the TV down,** as you asked. Mitigations:
  - It runs only once per shutdown.
  - It waits up to 15 s for the TV to report its home screen or Gallery, and only acts from one of those (never over another app or an input).
  - It needs a real power-on, so it ignores HA restarts: the TV was `off` and the recorded shutdown is more than 6 s old, or it was `unavailable` for more than 120 s (deep standby).
  - Each Enter is re-checked.

  Revisit after the supervised check if it gets in the way.

## Audit (2026-12-06)

Scope: every script, automation, template sensor, helper and dashboard card in the package, checked for errors and unavailable states, reload and restart behaviour, races, fixed sleeps and duplicate ADB calls, silent failures, `mode:` and `max_exceeded`, and trigger timing. The offline suite covers each fix.

**Fixed**

| # | Severity | Finding | Fix |
| --- | --- | --- | --- |
| 1 | High | Start art with the Screensaver method and takeover did nothing (no log) when any app other than the home screen or Gallery was in front, so a TV woken into an app showed no art | HOME first when takeover is on and the home screen is not in front; also from an HDMI / AV input (verified live) |
| 2 | High | Start art, motion-on and resume could end without art and without a trace | A logbook line at every way out: ADB unavailable, home screen not in front, three BACKs did not start the screensaver, no slideshow, TV did not wake, resume skipped (another app or input), input left alone. They show on the Debug tab |
| 3 | Medium | Motion-on tried to wake the TV once, waited 45 s, then went on to start art whether or not the TV was up | A second wake after 20 s; still down at 45 s: log and stop |
| 4 | Medium | A fixed 8 s sleep after the TV reported "on" | Wait until the Remote reports an app (up to 15 s), then 3 s |
| 5 | Medium | The backlight script set the "at an art level" flag whatever the helper answered, so a failed restore could clear it while the TV stayed at the art level | The helper's reply (it prints the level) is checked; the flag never goes off on a failure; a failure is logged |
| 6 | Medium | The lux-apply automation fired when `sensor.fresco_backlight_level` went unavailable (a template reload did it twice, seen live), and an unavailable level was applied as 100 | The trigger ignores a change to unavailable / unknown; the fallback is 70 |
| 7 | Low | The lux-apply automation asked the TV (ADB) about the screen on every 5-point change even with the TV off | Skipped while the TV is not on |
| 8 | Low | Duplicate ADB calls in start art: HOME, a 3 s sleep and a separate re-read; a second art check just before the backlight | One round trip for HOME, wait and re-read; the backlight is set directly after the slideshow was confirmed |
| 9 | Low | Enter in Gallery went through the Remote entity, which is often unavailable when the TV is in standby | Sent over ADB (key 23, same key). Not yet run live |
| 10 | Low | The off timer's template raised if the motion entity was missing | A missing entity counts as "old" |
| 11 | Info | Resume gave up silently over another app | Logbook line (see 2) |

**Reviewed, left alone**
- **Backlight set script's 3 s trailing delay.** It holds start art for 3 s per set. It spaces queued runs (verified earlier), so kept.
- **Lux smoothing every minute.** The sensor rewrites each minute, but nothing downstream fires unless the 5-point level changes, and the apply is debounced 10 s (`restart`). No change.
- **Modes.** start art, restore, read backlight, detect input, motion-on and resume are `single` (`max_exceeded: silent`: a second run while one is going is dropped on purpose); set backlight is `queued` (5), apply `queued` (3), manual backlight `restart` (debounce), health `queued`. Checked against each script's job.
- **Gates inside blocks.** No condition inside `if` or `choose` is meant to stop a whole script; the new early exits use `stop`.
- **Motion on the home screen.** Motion with the TV on the home screen does not start art (someone may be browsing). A failed start leaves it there until the off timer turns the TV off.
- **Off timer on an HDMI / AV input.** Only art or the home screen is eligible, so the timer never turns off a TV sitting on an input. Kept: switching a TV off under someone's film is worse than leaving a blank input on.
- **Resume on an HDMI / AV input.** A power-on that lands on an input is not resumed ("never over something someone chose"). Kept; it now logs.
- **Health automations.** The status template guards missing and unavailable entities; the sweeps are cheap. No change.
- **Not the package's doing, in the HA system log:** ADB timeouts ("Reading from <TV_IP>:5555 timed out (9.0 seconds)", hundreds, mostly when the TV sleeps, from the ADB integration's own polling), and "Configuring the template integration under the sensor platform key is not supported" on every template reload (a `platform: template` entry elsewhere in the HA configuration).

## Input detection notes (2026-12-06, this TV)
- Inputs (`dumpsys tv_input`): HDMI 1-3 (hardware ids ...488 / ...744 / ...000), AV, antenna (ATSC). Nothing is plugged into HDMI 1-3 or AV right now.
- In front on any of them: `com.realtek.tv/.MainActivity`. The Remote entity's `app_id` becomes `com.realtek.tv` within a second. The ADB entity's `app_id` reads `Window}` and `hdmi_input` stays None, so it is not used.
- `settings get global current_source` reads HDMI1 / HDMI2 / HDMI3 / AV and keeps the last value after leaving the input (it read HDMI2 with YouTube in front). `com.realtek.tv_current_input_id` is the same data as a full input id.
- Switching, tried briefly over adb: `input keyevent 243/244/245` (HDMI 1/2/3) and 247 (AV) switch input; HOME (3) from an input reaches the launcher; key 170 (TV) from the home screen did nothing. Not tried: tuning the antenna (its `current_source` name is unknown, so it falls under "AV / Live TV").

## Risks and unknowns
- **The TV's 60-minute sleep timer** may switch art off in an occupied room. Continuous presence doesn't re-trigger motion-on (Phase 3 item).
- **Wake from standby depends on the TV's Energy mode being "Increased" (6 Dec 2026).** With "Optimized" the TV suspends 2 minutes after the sleep key and then ignores ADB and the Remote ports, so motion wakes fail (24 of 27 from `unavailable`, recorder 1-6 Dec). Measured with "Increased": after key 223 the TV is `Asleep`, screen off, and ping, ADB 5555 and Remote 6466 stay reachable for 7+ minutes (test ran 14:27 to 14:34, no drop); key 224 woke it to the launcher in 0.4 s. Not yet verified: an overnight sleep, a real motion wake through the automation from `Asleep`, HA's Remote entity state while asleep, and the power draw. The Wake-on-LAN approach was reverted (see POWER-NOTES.md). A panel fault (vertical bars, flicker) appeared on the TV on 6 Dec soon after repeated sleep and wake tests; cause unknown, treated as a possible hardware fault. See POWER-NOTES.md before running more sleep and wake tests.
- **The Gallery key sequence assumes the menu order** Playback Modes, Frame, Backlight. A Gallery update could change it. The slideshow check limits the damage to the slideshow's own menu.
- **The lux thresholds are guesses** until the sensor is placed and read on a bright and a dim day. A sensor in a dim spot would keep the backlight low all day.

- **Input handling, not yet run live:** the Gallery method from an HDMI input (HOME, launch, Enter over ADB) and the "left alone" path with a real motion event. The Screensaver method from HDMI 3 was run once. The antenna input's `current_source` name is unknown.

## Maintenance
- Everything is hand-written: the package and `homeassistant/dashboard_fresco.yaml`. `homeassistant/dashboard_fresco.yaml` is the full `views:` config of the live dashboard at `/fresco-art`; when it changes, apply it: Edit > three dots > Raw configuration editor (paste, save), or over the websocket with `lovelace/config/save` and `url_path: fresco-art`. Keep the two the same.
- Check before deploying: `tests/validate_ha.py` (setup in the README's "Developer check" section).
- Deploy:
  1. Copy `fresco_art.yaml` to `/config/packages/` on the HA host's `config` share.
  2. In Developer Tools > YAML, run Check configuration.
  3. Reload Automations, Scripts, Template entities and the input helpers, or restart.
