# Fresco art-TV automation: project notes (the long README as it was)

> This is the original long README, moved here unchanged apart from this note and the fixed links, so that nothing the project learned while it was built is lost. It describes the setup of the one TV and sensor the project was built on (the onn Fresco R10G and a Sonoff SNZB-03PR2) and contains build-time checklists. It is **not** the install guide. For a new install start at the [README](../README.md) and [SETUP.md](SETUP.md); for day-to-day use see [USAGE.md](USAGE.md). Where the "Setup order" section below disagrees with SETUP.md, SETUP.md wins (for example, the Google Cast integration listed in step 2 below is not used by the package). Commands below that say "from this folder" mean the repository root.

Home Assistant turns the onn Fresco on when the Sonoff SNZB-03PR2 sensor sees motion, starts art, sets the backlight from the room light, and turns it off after the room has been empty. See [CHANGES.md](../CHANGES.md) for how this differs from the first plan.

## Layout
- `homeassistant/packages/fresco_art.yaml`: the one hand-written HA package (helpers, light and input sensors, scripts, automations)
- `homeassistant/dashboard_fresco.yaml`: the full dashboard (five tabs, built-in cards), hand-written; it is the live `/fresco-art` dashboard's whole configuration: Edit > three dots > Raw configuration editor, paste, save
- `PLAN.md`: status, next steps, risks and rollback
- `scripts/`: PC-side adb tests (read-only except the brightness test, which restores its changes)
- `tools/platform-tools/`: adb, extracted from the zip you supplied. `adb.exe` is Google-signed, and the scripts re-check that on every run

## Light, quiet windows and settings (in Home Assistant)
All of it is edited from the "Fresco art TV" dashboard (tabs Control, Light and backlight, Quiet windows, Status, Debug), defined in `homeassistant/dashboard_fresco.yaml`. There is no time schedule and no weather input.

**Debug tab.** For testing by hand: a button for every script and automation in the package (and small debug scripts for wake, sleep, HOME, BACK, open Gallery and "show what is in front now"), each with a line on what it does and when it normally runs, a live state panel (running or idle, last triggered, TV, app_id, motion, lux, flags), and a logbook of the last 3 hours so you can see what a press caused. Read-only tests come first. Everything acts on the real TV, and buttons that change its power or skip an automation's conditions ask first. The debug scripts (`script.fresco_debug_*`, helpers `input_number.fresco_debug_level` and `input_text.fresco_debug_screen`) are run only by those buttons; no automation uses them.

**What motion may take over (HDMI, AV, apps).** The TV is not always on its home screen. `sensor.fresco_current_input` shows what it is on: Off, Home, Art, HDMI 1/2/3, AV / Live TV, Unknown input or App. On the Control tab, under "What motion may take over", there is one switch per input (`input_boolean.fresco_takeover_hdmi1`, `_hdmi2`, `_hdmi3`, `_other_input` for AV / Live TV / any other input, and `_apps` for an app in front such as YouTube). When someone walks in while the TV is **already on** that input, **on** means motion presses HOME and starts art, **off** means it is left alone and a line says so in the logbook (Debug tab). Defaults (from "Load defaults"): AV / Live TV on, HDMI 1-3 and apps off; turn an HDMI input on if motion should take it over. A TV that motion wakes from **off** always gets art, whatever input it wakes into, because nobody was watching it. The off timer still only turns the TV off from art or the home screen, so a TV sitting on an HDMI input is never switched off by the timer, and resume after a power cycle still only acts from the home screen or Gallery. How the input is found: the Android TV Remote entity reports app_id `com.realtek.tv` while any HDMI / AV input is in front, and `settings get global current_source` (ADB, read-only) says which one. That setting keeps the last input after you leave it, so it only counts while `com.realtek.tv` is in front; it is read when the TV gets there, once a minute while it stays, and just before motion decides. Debug tab: "Read TV input" and the "TV input (detected)" rows.

**Backlight follows the room light.** The Sonoff SNZB-03PR2's lux (`sensor.your_lux_sensor`) is smoothed (`sensor.fresco_lux_smoothed`: each minute and each reading, new = old x 0.7 + lux x 0.3) and turned into a target level (`sensor.fresco_backlight_level`) on a log scale:
- At or below **lux low** (default 10): the **minimum backlight** (default 0).
- At or above **lux high** (default 500): the **maximum backlight** (default 100).
- In between: in proportion to the logarithm of the lux, so each doubling of light moves the level the same amount. The result is rounded to the nearest 5, so small changes cause no calls to the TV.
- Night follows the lux too: a dark room gives the minimum.
- If the light sensor is unavailable, the **normal backlight** is used.
- The level is applied after art starts, and again whenever it changes. It sets the TV's picture backlight (Settings > Picture > Backlight) with a small helper program that runs on the TV: no key presses, nothing on screen, and it works for Gallery and for the screensaver alike. It only acts while art is in front. When art ends, the **normal backlight** (default 70) is put back, because the TV keeps the last value.
- **Manual backlight:** the "Backlight now" slider (`input_number.fresco_manual_backlight`, 0-100) sets the TV's picture backlight within a few seconds, whichever art method is in use and outside art too. It is the same value as Gallery's slider and Settings > Picture > Backlight. If the TV shows art it is treated as an art level (the normal level is restored afterwards); otherwise it simply stays. The lux-driven apply can overwrite it whenever the target level changes. "Read backlight from TV" copies the current value into the slider without changing the TV.

**Sensor health alerts.** The Sonoff sensor provides both the motion that wakes the TV and the lux that sets the backlight, so if it dies the TV silently stops waking. `sensor.fresco_health_status` says OK, Offline, Silent, Battery low or Battery critical (`binary_sensor.fresco_health_ok` is on for OK; both show on the Control and Status tabs). What is watched, and when you are told:
- **Offline:** the light or the motion entity has been `unavailable` for 10 minutes (a short ZHA blip or an HA restart does not count).
- **Silent:** the entities still show as available, but none of motion, light and battery has *reported* for more than **Silent after (hours)** (default 6). It uses `last_reported`, so a constant lux at night still counts as a report.
- **Battery low** below 20 %, **critical** below 10 % (both editable). One alert per crossing; a battery alert clears 5 points above its limit.

Where alerts go: a **persistent notification** in HA (one per alert type, so a repeat replaces the earlier one; dismissed when the problem clears) and a **push to your phone** through `notify.your_phone_notify`. A failed push never blocks the persistent notification. A problem that is still open is repeated at most once every 24 hours, and one short "Fresco sensor is back" message follows when an offline or silent problem clears. **To silence everything:** turn off "Sensor alerts (notifications)" on the Status tab (`input_boolean.fresco_health_alerts_enabled`). The alerts only watch; they never act on the TV and work even with the master switch off. The thresholds are on the same Status group. The Debug tab has a **Send TEST alert** button (pushes to your phone, asks first). If HA restarts, the Silent clock starts again from the restart.

**Calibration.** The lux numbers depend on where the sensor sits, and the defaults are guesses (daytime reads about 30 lx where it sits now). Once it is placed, watch "Room light, smoothed" on a bright day and on a dim day (and at night with the lamps you normally use). Set **lux high** a little under the bright-day reading and **lux low** a little above the dim-day one. Raise the minimum backlight if the art is too dark in a dim room.

**Quiet windows.** Two windows, each with an on/off switch, a start and an end time. While the time is inside an enabled window, motion does **not** turn the TV on (`binary_sensor.fresco_auto_on_allowed_now` is off). A window may wrap past midnight (the default 23:00-07:00). Start equal to end is an empty window. Windows do not turn the TV off and do not set levels. Defaults: window 1 on, 23:00-07:00; window 2 off, 13:00-15:00.

**Stay on (minutes):** `input_number.fresco_stay_on`, how long the TV stays on after the sensor reports the room clear. The sensor itself waits a while after the last motion before reporting clear (its "occupied to unoccupied delay" setting, 60 s now), and the TV stays on that much longer. The check runs every minute.

**Audit (2026-12-06).** Every script, automation, template and dashboard card was reviewed for errors, restart and reload behaviour, races, fixed sleeps, silent failures and trigger timing. The findings, what was fixed and what was left alone, are in PLAN.md under "Audit"; CHANGES.md rows 26 and 27 are the short version. In short: paths that used to do nothing silently (ADB unavailable, art not reached, TV not waking, resume skipped) now write a line to the logbook, which the Debug tab shows.

Global switches:
- **Automation enabled** is the master switch. Off stops everything that acts on the TV: motion-on, the off timer, the lux-driven backlight and resume. Only the "remember Gallery at shutdown" bookkeeping keeps running, and it never touches the TV.
- **Resume Gallery when TV turns on** is a separate switch for the resume feature.

First time: run `script.fresco_load_defaults` once to fill every setting (it also switches the sensor alerts on and sets their thresholds) (or press "Load defaults" on the dashboard), then edit them. Your edits survive restarts. The script never switches the master on; you do that yourself when you're ready (PLAN.md Phase 3).

**Resume Gallery:** when the TV shuts off, HA records whether Gallery was the foreground app. When the TV next turns on by any route other than the motion automation (the remote, for example), HA waits up to 15 seconds for the Remote media player to report the home screen or Gallery as the app in front (it goes on as soon as it does, and checks again after the wait either way). If the TV is on the home screen, it starts Gallery. If the TV came back into Gallery by itself (usually its art page with Play focused), it presses Enter once to start the slideshow. If another app or input is in front, it presses nothing and writes a line to the logbook.

## Checking the YAML offline
`tests/validate_ha.py` parses the YAML (duplicate keys and accidental `on`/`off` boolean keys are errors) and compiles every template. It then simulates the quiet windows, the lux curve and smoothing, the backlight command, resume and off-timer logic against known cases. It is a simulation, not Home Assistant: it proves syntax and logic, not integration behaviour. One-time setup, then run it after any edit:

```powershell
python -m venv .venv
```
```powershell
.\.venv\Scripts\python.exe -m pip install pyyaml jinja2
```
```powershell
.\.venv\Scripts\python.exe -I .\tests\validate_ha.py .
```

## Setup order
1. **Motion and light sensor:** a Sonoff SNZB-03PR2 on Zigbee. In HA's ZHA integration use Configure > Add device (or call `zha.permit`), hold the sensor's button about 5 seconds, and it joins as `binary_sensor.your_motion_sensor` (motion) and `sensor.your_lux_sensor` (lux). Put it where it sees the doorway and gets natural light.
2. **TV:** add **Android TV Remote** (pair with the on-screen code) for the TV. Do not add Google Cast: the package does not use it (it reads `off` while an app plays). Reserve the TV's IP in your router.
3. **Standby (REQUIRED): set the TV's Energy mode to "Increased".** On the TV: Settings > Device Preferences > Power & Energy > Energy mode > **Increased** ("always connected"). Do NOT leave it on "Optimized". Tested on this TV (6 Dec 2026): with Optimized the sleep key dropped the TV into a deep suspend after about 2 minutes (the Realtek S1 to S2 timeout of 120 s). From then on ADB (5555) and the Android TV Remote (6466/6467) did not answer, HA showed the TV `unavailable`, and 24 of 27 motion wakes from that state failed. With **Increased**, after the same sleep key (223) the TV was `Asleep` with the screen off, and ping, ADB 5555 and Remote 6466 all stayed up for 7+ minutes with no drop; the ADB wake key (224) then woke it in 0.4 s. So keep the sleep key as the "off" action and the existing Remote power-on plus `input keyevent 224` as the wake. Re-check this setting after a factory reset, a TV software update, or a TV swap, or motion wakes will quietly stop working. Do not use Wake-on-LAN: it was tried and reverted (see POWER-NOTES.md). If wake after hours is still unreliable, use Ethernet.
4. **ADB:** Settings > System > About, tap Build 7 times to enable Developer options. This TV offers **Wireless debugging** (pairing code, random port), which HA's **Android Debug Bridge** integration can't pair with. It needs the older ADB connection on port 5555. Enable it once from a PC that is paired over Wireless debugging (`adb tcpip 5555`). Then add the integration on port 5555, and on the TV tick "Always allow" on the key prompt. On this TV, port 5555 survives a full reboot: the TV re-opens it at boot. In the integration's options, turn screencap off, and set turn_on to `input keyevent 224` and turn_off to `input keyevent 223`.
5. **Ambient Mode:** set the art source and a 1-minute screensaver delay on the TV.
6. Run the PC tests below, then install the package (instructions at the top of the YAML).

## PC tests (run in PowerShell from this folder)
Find the TV's IP first. Use `-TvIp` with the TV's current address (a stale one is the usual reason a script cannot connect).

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\Get-FrescoInfo.ps1 -TvIp <TV_IP>
```
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\Find-GalleryPackage.ps1 -TvIp <TV_IP>
```
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\Test-FrescoBrightness.ps1 -TvIp <TV_IP>
```

If the TV uses Wireless debugging (pairing code) instead of Network debugging, pair once with `scripts\Pair-Fresco.ps1 -PairAddress <ip:pairing-port> -Code <6 digits>`, then add `-Port <connect-port>` (from the main Wireless debugging screen) to each command above.

The first run asks the TV to accept this PC's key on screen. Gallery discovery saves to `results/`. Run it on the home screen and again while Gallery Mode is showing.

## Expectations
Motion reaches HA in roughly 1-5 s, but the Fresco (2 GB RAM) then needs time to wake and settle. Expect tens of seconds, not the 1-2 s of a TV with a built-in presence sensor. The backlight follows the room light sensor. The sensor's own clear delay is 60 seconds, plus the stay-on timer.

## Checklist (record answers here)
| # | Question | Answer |
| --- | --- | --- |
| 1 | Motion entity ID, and thermostat or SmartSensor? | |
| 2 | Entity IDs: Android TV Remote (media player and remote), ADB (Cast is not used) | |
| 3 | TV on Wi-Fi or Ethernet; current IP; reservation set? | |
| 4 | Does ADB brightness visibly dim the panel? (`Test-FrescoBrightness.ps1`) | |
| 5 | Gallery package/activity (`Find-GalleryPackage.ps1`) | |
| 6 | States and `app_id` when off / in art / playing video (HA Developer Tools > States) | |
| 7 | Does `turn_on` wake it after several hours off? | |
| 8 | Ambient Mode configured, 1-minute delay set? | |

Item 4 is answered, differently: Android's brightness setting is not the control that matters on this TV. The TV's own picture backlight is (the same setting as the Gallery slider, which only writes it when a slideshow starts), and the YAML sets it with a helper program that runs on the TV (`scripts/pq_helper/`; `BACKLIGHT-NOTES.md` has the measurements and the story). The helper is embedded in the package and installs itself on the TV, so there is nothing to push by hand. `Test-FrescoBrightness.ps1` tests the Android setting, so it isn't useful for the automation.

Item 5 is answered: Gallery is `com.mk.tv.gallery`. Its slideshow activity isn't exported, so "Gallery app" (the default) launches the app and then asks the TV which Gallery screen is in front before every step, for up to 8 rounds. It presses Enter (DPAD_CENTER over ADB) on the Gallery dashboard and on any `.ui.artist.` page, and never on any other screen. Since Gallery 3.01 (Play Store update, 2 Dec 2026) a cold start is three Enters: dashboard, category grid (`ArtistCategoryActivity`), image grid (`ArtistFeaturedActivity`). Before that it was two (dashboard, then `ArtistGalleryActivity`). It was first tested by hand over adb; SETUP.md lists it as verified on the Fresco. Once 6 is known, update `input_text.fresco_art_app_ids`. `input_select.fresco_art_method` (dashboard: "Fresco art app") picks Gallery app, Screensaver or Custom app (runs `input_text.fresco_custom_launch_command`; written for other TVs and not yet run on a real one). Screensaver presses BACK on the home screen, one press at a time, until the screensaver is in front (verified from HA 2026-12-02; the lux-driven backlight applies to it too). The old `ambient_adb` option was removed: its launch activity doesn't exist here and `cmd dreams` needs root. Its default (`gallery_native`) is now called "Gallery app".
