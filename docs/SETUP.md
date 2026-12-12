# Setup guide

This guide installs the Fresco art-TV automation into Home Assistant (HA). It assumes you know HA basics (integrations, the file editor or a file share, Developer tools) but not this project.

Read [Before you start](#0-before-you-start) first. Everything here was built and tested on one TV (the onn Fresco R10G, Android 14) with one Zigbee sensor. Anything that depends on the TV is marked as such, and a list of what is unverified is at the [end](#13-what-this-guide-has-not-verified).

Other documents: [README](../README.md) (overview), [USAGE.md](USAGE.md) (day-to-day use), [CONFIG-POINTS.md](CONFIG-POINTS.md) (every setting in one reference), [TROUBLESHOOTING.md](TROUBLESHOOTING.md) (setup problems).

Contents: [0 Before you start](#0-before-you-start), [1 What you get and what you need](#1-what-you-get-and-what-you-need), [2 Prepare the TV](#2-prepare-the-tv), [3 Add the integrations and find the entity ids](#3-add-the-integrations-and-find-the-entity-ids), [4 Edit the seven placeholders](#4-edit-the-seven-placeholders), [5 Enable packages and copy the files](#5-enable-packages-and-copy-the-files), [6 Check Configuration and restart](#6-check-configuration-and-restart), [7 Add the dashboard](#7-add-the-dashboard), [8 First run: load the defaults](#8-first-run-load-the-defaults), [9 TV-specific settings](#9-tv-specific-settings), [10 Verification checklist](#10-verification-checklist), [11 Update](#11-update), [12 Uninstall](#12-uninstall), [13 What this guide has not verified](#13-what-this-guide-has-not-verified), [14 Developer check](#14-developer-check-optional)

## 0. Before you start

- The package sends real commands to your TV over ADB (key presses, `am start`, and on a Realtek TV a backlight helper). It does nothing until you switch on its master switch (`input_boolean.fresco_automation_enabled`), which is off after install and which `script.fresco_load_defaults` never turns on.
- Power-state behaviour (sleep, wake, standby networking) is TV dependent. On the TV this was built on, the TV's Energy mode decided whether wake-from-sleep worked at all (section 2.4). Deep sleep and wake may be unreliable on other TVs.
- The project once experimented with Wake-on-LAN and removed it. The record is in [POWER-NOTES.md](../POWER-NOTES.md). The package does not use it and this guide does not ask you to. Keep sleep and wake tests to a minimum.
- Tested hardware: onn Fresco R10G only. Other Android TVs may work with the "Screensaver" or "Custom app" art methods, but that is untested.
- The PC-side scripts in `scripts/` are Windows PowerShell scripts (they check `adb.exe` with `Get-AuthenticodeSignature`). They are optional helpers. On another operating system you would run the equivalent `adb` commands by hand; this was not tried.

## 1. What you get and what you need

### What you get

- Motion wakes the TV and starts art (outside your quiet windows), and the TV is put to sleep after the room has been clear for the "stay on" time.
- The TV's picture backlight follows the room light (lux sensor), on a log scale. This part needs a Realtek TV and can be switched off.
- Two quiet windows during which motion does not turn the TV on.
- Per-input rules for what motion may take over when the TV is already on an HDMI or AV input, or an app.
- Resume of the Gallery art app after the TV is switched on again.
- Sensor-health alerts (offline, silent, low battery) as a persistent notification and a phone push.
- A five-tab dashboard (Control, Light and backlight, Quiet windows, Status, Debug).

### What you need

| Need | Detail |
| --- | --- |
| Home Assistant | 2024.10 or newer (the package uses `triggers:` / `actions:` syntax and `last_reported`; stated in the CONFIG block of `homeassistant/packages/fresco_art.yaml`) |
| Android TV Remote integration | For the same TV. Gives a media player (state `on`/`off`, attribute `app_id`) and a remote entity |
| Android Debug Bridge integration | For the same TV, port 5555. Runs every shell command |
| Motion or occupancy sensor | Required. `on` = motion. Tested: a Sonoff SNZB-03PR2 on Zigbee (ZHA) |
| Light sensor (lux) | Optional. Without it the backlight stays at the normal level |
| Battery sensor | Optional. Without it the battery alerts never fire |
| Phone notify action | Optional. Without it only the phone push fails; the persistent notification still appears |
| A PC with Windows PowerShell | Optional. Only for the discovery and config scripts, and for the one-time `adb tcpip 5555` step if your TV only offers Wireless debugging |
| Google's platform-tools (`adb.exe`) | Only for those scripts. Download Google's Android SDK Platform-Tools and extract them to `tools\platform-tools\` in this repository (the folder is git-ignored). `scripts/Common.ps1` refuses to run an `adb.exe` that does not carry a valid Google signature |

The Google Cast integration is **not** used. On the TV this was built on it reads `off` while an app is playing, so the package ignores it.

## 2. Prepare the TV

### 2.1 Developer options

On the Fresco: Settings > System > About, tap Build 7 times. Menu paths on other TVs differ.

### 2.2 Give HA an ADB connection on port 5555

HA's Android Debug Bridge integration needs ADB over the network on port 5555.

- If your TV offers **Network debugging** (the older option, fixed port 5555), turn it on and go to 2.3.
- The Fresco offers only **Wireless debugging** (a pairing code and a random port), which HA's integration cannot pair with. It needs the older port 5555 connection, enabled once from a PC that is paired over Wireless debugging. The steps below follow the README of the original project; the `adb connect` and `adb tcpip` commands are not wrapped by any script in this repository, so check them against your own TV.

1. Download Google's platform-tools and extract them to `tools\platform-tools\` (see section 1).
2. On the TV open Developer options > Wireless debugging, switch it on, and choose "Pair device with pairing code". It shows `<TV_IP>:<pairing-port>` and a 6-digit code. The code is single-use and expires when the dialog closes.
3. In PowerShell from the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\Pair-Fresco.ps1 -PairAddress <TV_IP>:<pairing-port> -Code <6 digits>
```

   It prints the `adb pair` result and, on success, "Paired. Now use the connect port from the main Wireless debugging screen with -Port."
4. On the main Wireless debugging screen note the `<TV_IP>:<connect-port>` (a different port from the pairing one). Using the adb you extracted:

```powershell
.\tools\platform-tools\adb.exe connect <TV_IP>:<connect-port>
.\tools\platform-tools\adb.exe -s <TV_IP>:<connect-port> tcpip 5555
```

5. Check that port 5555 now answers. This read-only script prints the model, Android version, screensaver settings and foreground app. The first run makes the TV ask whether to accept this PC's key; accept it.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\Get-FrescoInfo.ps1 -TvIp <TV_IP>
```

Reserve the TV's IP address in your router. A changed address breaks both integrations and every script.

On the Fresco, port 5555 survived a full reboot (the TV re-opens it at boot). That is unverified on other TVs. If HA's ADB entity goes `unavailable` after a TV reboot and stays that way, repeat step 4.

### 2.3 Ambient mode / art source

- For the **Gallery app** method the TV needs the Gallery app (`com.mk.tv.gallery`, present on the Fresco) with its Art Gallery content set up.
- For the **Screensaver** method the TV's own screensaver (ambient mode) must show the art you want. The original notes say to set the art source and a 1-minute screensaver delay on the TV.

Which method to use on a different TV is covered in section 9.

### 2.4 Energy mode (required on the Fresco)

On the Fresco: Settings > Device Preferences > Power & Energy > Energy mode > **Increased** ("always connected"). Do **not** leave it on "Optimized".

Why, as measured on the Fresco on 6 December 2026 (details in [POWER-NOTES.md](../POWER-NOTES.md)):

- With **Optimized**, about 2 minutes after the sleep key the TV dropped into a deep suspend (the Realtek S1 to S2 timeout was 120 s). From then on ADB (5555) and the Android TV Remote (6466/6467) did not answer, HA showed the TV `unavailable`, and 24 of 27 motion wakes from that state failed (recorder, 1 to 6 December).
- With **Increased**, after the sleep key the TV was asleep with the screen off, and ping, ADB 5555 and Remote 6466 stayed up for 7+ minutes with no drop. The ADB wake key then woke it in 0.4 s.

How this differs by TV: the setting name and menu path are specific to this TV's firmware, and other TVs may have no such setting or a different one. What matters is the behaviour. After the sleep command (`input keyevent 223`), ADB on 5555 and the Remote on 6466 must keep answering for several minutes. This was verified only on the onn Fresco. Not tested even there: an overnight sleep, HA's Remote entity state while asleep, a real motion wake from sleep through the automation, and power draw (a TV kept "always connected" may draw more in standby; that was not measured).

A way to check a TV: do one sleep from the Debug tab (section 10) and watch the Remote and ADB entities in HA, or log ping and ports from the PC with the research script:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\standby-probe.ps1 -Ip <TV_IP> -Out <logfile>
```

It logs when the TV answers ping and ports 5555, 6466, 6467, 8008 and 8009 (default run time 4 hours; `-Seconds` shortens it). Re-check this setting after a factory reset, a TV software update or a TV swap, or motion wakes will quietly stop working. If wake after hours is still unreliable, the original notes recommend Ethernet instead of Wi-Fi.

On the Fresco a panel fault (vertical bars, flicker) appeared on 6 December soon after repeated sleep and wake cycles. The cause is unknown and is not claimed to be related to anything. Keep your own sleep and wake tests few.

## 3. Add the integrations and find the entity ids

### 3.1 Add the integrations

1. **Android TV Remote**: Settings > Devices & services. HA may discover the TV; otherwise add the integration by hand. Pair with the code shown on the TV screen.
2. **Android Debug Bridge**: add it with the TV's IP and port 5555. On the TV tick "Always allow" on the key prompt. In the integration's options, turn **screencap off**. The original setup also set the integration's `turn_on` to `input keyevent 224` and `turn_off` to `input keyevent 223`; the package does not use those two options (it sends its own wake and sleep commands, which are settings in section 9), so they are optional.
3. Your motion sensor (and optionally lux and battery). Tested: Sonoff SNZB-03PR2 through ZHA (Configure > Add device, hold the sensor's button about 5 seconds). Put it where it sees the doorway and gets natural light.

### 3.2 Find the seven entity ids

The package cannot take an entity id from a setting inside a trigger, so seven placeholder ids are written into the package and the dashboard. You will replace each with yours.

| Placeholder | What it is | Where to find your value |
| --- | --- | --- |
| `binary_sensor.your_motion_sensor` | Motion or occupancy sensor, `on` = motion. Required | Settings > Devices & services > Entities, filter `binary_sensor` |
| `sensor.your_lux_sensor` | Light level in lux. Optional | Entities, filter `sensor`, device class illuminance |
| `sensor.your_battery_sensor` | Battery % of the same device. Optional | Entities, filter `sensor`, device class battery |
| `media_player.your_tv_remote_player` | The Android TV Remote integration's media player for the TV. State `on`/`off`, attribute `app_id`. Required | Settings > Devices & services > Android TV Remote > the device > its media player |
| `remote.your_tv_remote` | The same integration's remote entity. Used only by the Debug tab's HOME and BACK buttons | Same device page |
| `media_player.your_tv_adb_player` | The Android Debug Bridge integration's media player for the same TV. Runs every shell command. Required | Settings > Devices & services > Android Debug Bridge > the device |
| `notify.your_phone_notify` | A notify action for your phone. Optional | Developer tools > Actions, search `notify.` (the HA Companion app creates `notify.mobile_app_<phone>`) |

Two media players exist for the same TV, one from each integration. Do not mix them up: the **Remote** one has the `app_id` attribute, the **ADB** one runs commands. To check, open Developer tools > States, find your Remote media player while the TV is on, and look for `app_id` in its attributes.

If you do not have an optional sensor, leave its placeholder as it is. [CONFIG-POINTS.md](CONFIG-POINTS.md) lists what happens when each is missing: no lux sensor means the backlight stays at the normal level and the health check ignores it; no battery sensor means battery alerts never fire; no notify action means only the phone push fails. (This is as documented; it was not tried live without the sensors.)

## 4. Edit the seven placeholders

Do this in **both** `homeassistant/packages/fresco_art.yaml` and `homeassistant/dashboard_fresco.yaml`. Every occurrence of each placeholder must be replaced. No placeholder is the start of another, so a plain find and replace is safe.

### Route A: find and replace by hand

1. Open both files in an editor with "replace all".
2. For each of the seven placeholders in the table above, replace all occurrences with your own id.
3. Search both files for `your_`. There must be no match left, except for any optional placeholder you chose to keep. (The text `your.package` in a comment is unrelated.)

### Route B: `scripts/Apply-FrescoConfig.ps1`

The script reads a small JSON file, writes configured copies of the two files, and changes nothing else. It is offline: it never contacts HA or the TV and does not touch the files under `homeassistant\`.

1. Copy the example and edit the ids in it. `fresco_config.json` is git-ignored, so it survives updates.

```powershell
Copy-Item fresco_config.example.json fresco_config.json
```

   The example, [fresco_config.example.json](../fresco_config.example.json):

```json
{
  "motion": "binary_sensor.my_room_motion",
  "lux": "sensor.my_room_illuminance",
  "battery": "sensor.my_room_battery",
  "tv_remote_player": "media_player.my_tv",
  "tv_remote": "remote.my_tv",
  "tv_adb_player": "media_player.my_tv_adb",
  "notify": "notify.mobile_app_my_phone"
}
```

2. Run it from the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\Apply-FrescoConfig.ps1
```

   It writes `build\packages\fresco_art.yaml` and `build\dashboard_fresco.yaml` (`build\` is git-ignored). Parameters: `-ConfigPath` (default `fresco_config.json`) and `-OutDir` (default `build`).
3. A key left out of the JSON keeps its placeholder, with a warning. A value that is not of the form `<domain>.<lower_case_name>` (for example `Sensor.Bad Id`) makes the script stop with an error and write nothing.
4. The script deploys nothing. In the next steps use the files under `build\` instead of the originals.

## 5. Enable packages and copy the files

1. In your HA `configuration.yaml`, make sure this is present (add the `packages:` line to your existing `homeassistant:` block if you already have one; do not create a second `homeassistant:` block):

```yaml
homeassistant:
  packages: !include_dir_named packages
```

   Back up `configuration.yaml` first.
2. Copy the configured `fresco_art.yaml` to `<config>/packages/fresco_art.yaml` (create the `packages` folder if needed). `<config>` is your HA configuration directory, for example the `config` share of the HA host. The package is one file; helpers, scripts, automations and template sensors are all in it.
3. Keep the configured `dashboard_fresco.yaml` for section 7. It is not copied into the config folder.

## 6. Check Configuration and restart

1. Developer tools > YAML > **Check configuration**. Fix any error first; see [TROUBLESHOOTING.md](TROUBLESHOOTING.md).
2. **Restart** Home Assistant. The package header says new helpers need a restart on first install. (Later edits can usually use reloads; see section 11.)
3. After the restart, open Developer tools > States and search `fresco_`. You should see the helpers (`input_boolean.fresco_*`, `input_number.fresco_*`, `input_text.fresco_*`, `input_select.fresco_art_method`, `input_datetime.fresco_*`), the template sensors (`sensor.fresco_current_input`, `sensor.fresco_lux_smoothed`, `sensor.fresco_backlight_level`, `sensor.fresco_health_status`, ...), the scripts (`script.fresco_*`) and the automations (`automation.fresco_*`).

Until you load the defaults (section 8) the number and date helpers have no value yet; the package falls back to built-in values in the places that matter (for example stay-on 15 minutes, normal backlight 70) and counts an unset quiet window as "not in a window".

## 7. Add the dashboard

The repo keeps the dashboard as the full `views:` configuration of a dashboard, in `homeassistant/dashboard_fresco.yaml`. It uses built-in cards only, except one chart on the Light tab (the learned backlight curve) that needs the **apexcharts-card** custom card (HACS > Frontend > search "ApexCharts Card"). The chart is optional: without the card only that one card shows an error and everything else, including the table of learned keyframes, works. It carries the same placeholder ids as the package, so the configured copy (section 4) is the one to use.

1. Settings > Dashboards > Add dashboard. Create a new, empty dashboard (title "Fresco art TV"; the original install uses the URL path `fresco-art`, but the file does not depend on it). This step is ordinary HA and is not described in the repo.
2. Open the new dashboard > pencil (Edit) > three dots > **Raw configuration editor**.
3. Replace everything with the contents of your configured `dashboard_fresco.yaml` and Save.
4. Tabs: Control, Light and backlight, Quiet windows, Status, Debug. Cards for sensors you do not have show as unavailable; delete such a card in the editor if it bothers you (every `fresco_` entity it names is created by the package).

The same raw-editor method is used to apply later changes to the file.

## 8. First run: load the defaults

Two scripts write starting values into the helpers. Helpers have no `initial:`, so values you edit later survive restarts.

| Script | What it does |
| --- | --- |
| `script.fresco_load_defaults` | Fills every setting: quiet window 1 on, 23:00 to 07:00; window 2 off, 13:00 to 15:00; stay on 15 minutes; lux low 10 and high 500; backlight minimum 0, maximum 100, normal 70; the art app ids; resume switch on; pause length 2 hours and the "pause when I turn the TV off by hand" switch on; the takeover switches (HDMI 1 to 3 off, AV / Live TV on, apps off); sensor alerts on with battery low 20 %, critical 10 % and silent after 6 hours; and it also calls `script.fresco_load_device_defaults`. It leaves the four internal alert "sent" times alone |
| `script.fresco_load_device_defaults` | Writes only the eight device-setting text helpers (home screen ids, Gallery package and launch component, screensaver package, TV-input app id and read command, wake and sleep commands) with the onn Fresco's values. It touches nothing else and does not set `input_text.fresco_art_app_ids` |

Neither script switches on the master switch, and neither touches `input_boolean.fresco_backlight_control_disabled`.

1. Run `script.fresco_load_defaults` once: Developer tools > Actions > `script.fresco_load_defaults` > Perform action; or press "Load defaults" on the Status tab of the dashboard (it asks for confirmation).
2. **Do this before** you edit any device setting for a non-Fresco TV (section 9). Running `fresco_load_defaults` again overwrites your edits, including the device settings, with the Fresco's values.
3. On a fresh install the Control tab shows a hint to press "Load defaults" once until you have; it disappears afterwards. (The hint arrives with PR #4, `fix-doc-code-mismatches`; without that PR the dashboard shows no hint, and the step above is still needed.)
4. Leave the master switch (`input_boolean.fresco_automation_enabled`, the "Automation (master switch)" tile on the Control tab) **off** until you have worked through sections 9 and 10. You switch it on yourself.

Then adjust the settings on the dashboard. What each one does is explained in [USAGE.md](USAGE.md). In particular the lux low and high values are guesses until you place the sensor and read "Room light, smoothed" on a bright and a dim day.

## 9. TV-specific settings

### 9.1 Choose the art method

`input_select.fresco_art_method` ("Art method" on the Control tab). The first option is the default for a new helper.

| Method | What it does | Status |
| --- | --- | --- |
| **Gallery app** | The onn Fresco's Gallery app. Launches it from the home screen, then asks the TV which Gallery screen is in front before each step (up to 8 rounds) and presses Enter on the Gallery dashboard and its art pages until the slideshow plays: three Enters from a cold start since Gallery 3.01 (dashboard, category grid, image grid), fewer if the TV is already on one of those pages. The activity names inside the app are fixed in the package | Verified on the Fresco. Only meaningful on a TV with that app |
| **Screensaver** | Presses HOME, then BACK one press at a time until the TV's screensaver (`DreamActivity`) is in front | Verified on the Fresco. Needs your TV's home-screen ids and art ids to match |
| **Custom app** | Runs `input_text.fresco_custom_launch_command`, then waits up to 20 s for the Remote entity to report an `app_id` that is in `input_text.fresco_art_app_ids` | Written for other TVs; **not run on a real TV yet** |

If your TV is not a Fresco, choose "Screensaver" or "Custom app" **before** switching on the master switch. The default "Gallery app" would try to launch the Fresco's Gallery app and, on another TV, log "no slideshow".

### 9.2 Device settings

Dashboard: Status tab, "Device settings". An empty box (or `unknown` / `unavailable`) uses the default below, so the Fresco needs nothing set. The exception is the art app ids: empty means nothing counts as art, so fill it (`fresco_load_defaults` does).

| Helper | Meaning | Default |
| --- | --- | --- |
| `input_text.fresco_home_app_ids` | `app_id` values of the TV's home screen / launcher, comma separated | `com.google.android.apps.tv.launcherx,com.google.android.tvlauncher` |
| `input_text.fresco_art_app_ids` | `app_id` values that count as "art is showing" (also used by the off timer and resume) | set by `fresco_load_defaults`: `com.mk.tv.gallery,com.google.android.apps.tv.dreamx,com.android.systemui` |
| `input_text.fresco_gallery_package` | Package of the Gallery art app | `com.mk.tv.gallery` |
| `input_text.fresco_gallery_launch` | `package/activity` started to open it | `com.mk.tv.gallery/.ui.main.SplashActivity` |
| `input_text.fresco_screensaver_package` | `app_id` the TV reports while its screensaver runs | `com.google.android.apps.tv.dreamx` |
| `input_text.fresco_input_app_id` | `app_id` reported while an HDMI / AV input is in front | `com.realtek.tv` |
| `input_text.fresco_input_source_command` | ADB shell command that prints the current input (`HDMI1`, `HDMI2`, `HDMI3`, `AV` ...) | `settings get global current_source` |
| `input_text.fresco_wake_command` | ADB shell command that wakes the TV | `input keyevent 224` |
| `input_text.fresco_sleep_command` | ADB shell command that puts the TV to sleep | `input keyevent 223` |
| `input_text.fresco_custom_launch_command` | ADB shell command that opens your art app ("Custom app" only) | none (the method logs "no launch command" and stops) |

How to find a package id:

- Developer tools > States > your Remote media player, attribute `app_id`, while the app is in front (home screen, art, an app); or
- the read-only script, which lists packages matching `gallery|art|onn|ambient|dream|screensaver` with each one's launcher activity (printed as `-> am start -n <package/activity>`), plus the screensaver settings, and saves the report to `results\gallery-packages-<timestamp>.txt` (git-ignored). Run it once on the home screen and once while the art is showing; `-Pattern` changes the search:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\Find-GalleryPackage.ps1 -TvIp <TV_IP>
```

Add `-Port <connect-port>` to this and the other scripts if you connect on a port other than 5555. `scripts\Get-FrescoInfo.ps1 -TvIp <TV_IP>` also prints the foreground window.

A "Custom app" example from the package comments: `monkey -p your.package -c android.intent.category.LAUNCHER 1` as the launch command, and your app's `app_id` added to `input_text.fresco_art_app_ids`. One limit, read from the code and untested: on a Realtek TV the lux-driven backlight steps only act while Gallery's slideshow (`ImagePlayActivity`) or the screensaver (`DreamActivity`) is in front, so with a custom art app the backlight is set once when art starts and later changes may not follow. Consider switching backlight control off (below).

### 9.3 Backlight control (Realtek TVs only)

The backlight part uses a small helper program that runs on the TV and talks to the Realtek vendor service (`vendor.rtk.tv`). It installs itself at `/data/local/tmp/fresco_pq.jar` on first use; nothing needs pushing by hand.

1. Check whether your TV has the pieces. Read-only, changes nothing:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\Test-BacklightSupport.ps1 -TvIp <TV_IP>
```

   It checks for `/system/framework/vendor.rtk.tv-V1-java.jar` and the `vendor.rtk.tv.IAidlRtkTvService` service, and prints `RESULT: LIKELY SUPPORTED` or `RESULT: NOT SUPPORTED`. "Supported" only means the pieces exist.
2. If it says NOT SUPPORTED, switch `input_boolean.fresco_backlight_control_disabled` **on** ("Backlight control DISABLED" at the top of the Light and backlight tab). Off (the default) means backlight control is on. When on, the backlight is never read or set (set, apply, restore, the manual slider and the read button all stop at a gate) and everything else runs unchanged. Do this before you touch any backlight control, because the manual slider works even with the master switch off.
3. `scripts\Test-FrescoBrightness.ps1` (it changes Android's `screen_brightness` temporarily and restores it) is not needed. On the Fresco Android's brightness setting is not the control that matters; the picture backlight is.

## 10. Verification checklist

Work down this list with the master switch **off** until step 8. The Debug tab's buttons act on the real TV. Read-only ones are listed first, and buttons that change power or skip conditions ask for confirmation. After each press, read "What happened (last 3 hours)" (the logbook) at the bottom of the Debug tab: every way out of start art, motion-on and resume without art writes a line there.

1. **Entities**: Developer tools > States, search `your_`: none should be left (except optional ones you kept). The Remote media player shows `on` or `off`, and `app_id` while on.
2. **ADB path** (read-only): Debug tab > "Show what is in front now". "Screen in front" shows the top activity with the time. "No answer: ADB is unavailable" means the ADB entity is unavailable (see [TROUBLESHOOTING.md](TROUBLESHOOTING.md)).
3. **TV input** (read-only): Debug > "Read TV input". "TV input (detected)" shows Off, Home, Art, HDMI 1/2/3, AV / Live TV, Unknown input or App. The input names rely on the Realtek `com.realtek.tv` app and `settings get global current_source`; on another TV an input may show as App or Unknown input.
4. **Sensors**: wave at the motion sensor; "Motion" turns on. Status tab: "Room light" and "Room light, smoothed" show numbers, "Target backlight" shows a level, "Sensor health" says OK. "Motion may turn TV on" shows off inside an enabled quiet window.
5. **Backlight** (only if backlight control is on): note the TV's current Settings > Picture > Backlight value first. Move "Backlight now" on the Control tab; the TV's backlight changes within a few seconds (the first call installs the helper, about 2.5 s). Move it back. "Read backlight from TV" only works after a first set has installed the helper. A failure writes "Backlight helper did not confirm level ..." to the logbook.
6. **Sleep and wake** (once only): Debug > "Sleep TV" (asks first), then watch the Remote and ADB media players in HA for a few minutes; they must not go `unavailable` (section 2.4). Then Debug > "Wake TV" (asks first). Do not loop this.
7. **Art start**: with the TV on its home screen, Debug > "Start art (takeover off)". It acts only from the home screen or a Gallery screen. Check the logbook if no art appears. "Start art (takeover ON)" replaces whatever is in front and asks first.
8. **Wake and art on motion**: switch the master switch on (Control tab). With the TV off and outside your quiet windows, walk past the sensor. Expect tens of seconds, not one or two. As an alternative to walking, Debug > Automations > "Motion on" > "Run (conditions apply)" (asks first). Do **not** use the "Force" buttons for a first test; they skip the conditions.
9. **Off timer**: on the Control tab set "Stays on after room clears" to 1 minute, leave art showing and the sensor clear. The check runs every minute; the TV is put to sleep about the stay-on time after the sensor reports clear (the sensor has its own clear delay on top). Set the value back afterwards. "Off after stay-on time" > "Run (conditions apply)" (asks first) sleeps the TV now only if its conditions already pass.
10. **Alert**: Debug > "Send TEST alert" (asks first; it pushes to your phone). A persistent notification `fresco_health_test` appears in HA (bell icon) and a push goes to your phone. If the push fails, check the `notify.` action name; the persistent notification still appears. Nothing is recorded, so real alerts are unaffected. Simulating a real sensor outage is not described anywhere in the repository.
11. **Pause art**: with the TV on art (or the home screen), press "Pause art now" on the Control tab. Expect: "Art paused" turns on with an end time, the TV goes to sleep within a few seconds, and the logbook (Debug tab) says "Pause: art paused until HH:MM, TV turned off". Walk past the sensor: Debug logbook shows "Motion on: art is paused until HH:MM, so nothing was done" and the TV stays off. Press "Resume art now": the paused tile turns off and the next motion wakes the TV. Then, with the pause-on-manual-off switch on, turn the TV on and off with the remote and leave it off: after 15 s a pause starts ("Pause: TV turned off by hand ..."; an off that is undone within 15 s starts nothing), and switching the TV on by hand ends it ("Pause: the TV was switched on by hand ..."). Put an app in front and press "Pause art now": the TV is left on and the logbook says so. Do not repeat the sleep part in a loop (item 6).

Avoid while testing: "Load defaults" again (overwrites your settings), the "Force" buttons, and repeated sleep and wake cycles.

## 11. Update

1. Pull or copy the new repository files. Your `fresco_config.json` is git-ignored and is kept.
2. Re-apply your ids: run `Apply-FrescoConfig.ps1` again (section 4, Route B) or repeat the find and replace on the new files. Read [CHANGES.md](../CHANGES.md) for what changed.
3. Copy the configured package over `<config>/packages/fresco_art.yaml`.
4. Check configuration, then reload Automations, Scripts, Template entities and the input helpers, or restart (the maintenance steps in [PLAN.md](../PLAN.md)). Restart if a new helper was added, or reload the helpers (Developer tools > YAML > Input booleans, Input numbers, Input date and time) and then Template entities, Scripts and Automations: the pause feature added `input_boolean.fresco_pause_on_manual_off`, `input_number.fresco_pause_hours` and `input_datetime.fresco_paused_until` / `fresco_last_auto_off`, and on an existing install they start at pause length 0.5 h and the "pause when I turn the TV off by hand" switch OFF until you run `Fresco - load defaults` (it writes 2 h and on, and never touches the master switch) or set them by hand. The dashboard's "Show tips" switch added `input_boolean.fresco_show_tips`: reload the input booleans (or restart) before pasting the new dashboard, otherwise the "Show tips" tiles show "Entity not available" until you do. It starts off, and `fresco_load_defaults` never changes it.
5. Paste the new configured dashboard into the Raw configuration editor.

   Steps 2 to 4 and the clipboard copy for step 5 can be done in one command with `scripts\Deploy-Fresco.ps1` (options in its header: the HA config path and URL go in `fresco_config.json`, the API token in `$env:FRESCO_HA_TOKEN`).
6. Your settings are kept (helpers have no `initial:`). Do **not** run `script.fresco_load_defaults` again unless you want to overwrite them. If the update adds new device helpers, empty ones use their defaults; `script.fresco_load_device_defaults` writes them out and leaves every other setting alone.

## 12. Uninstall

1. Stop everything first: switch off `input_boolean.fresco_automation_enabled`.
2. Delete `<config>/packages/fresco_art.yaml`.
3. Remove the `packages:` line from `configuration.yaml`, or restore your backup of it, unless other packages use it.
4. Check configuration, then restart.
5. Delete the "Fresco art TV" dashboard.
6. Optionally remove the Android TV Remote and Android Debug Bridge integrations, and turn Developer options off on the TV to disable ADB.
7. The TV keeps its last picture backlight value after a restart, so set Settings > Picture > Backlight the way you want it.
8. Leftovers: the backlight helper file `/data/local/tmp/fresco_pq.jar` stays on the TV unless you delete it (`adb shell rm /data/local/tmp/fresco_pq.jar`; not tried). Persistent notifications with ids starting `fresco_health_` can be dismissed by hand (with PR #4 the battery critical alert has its own id, `fresco_health_battery_critical`; before it, low and critical share `fresco_health_battery`). Entities of the removed helpers may linger in HA's entity registry until deleted (ordinary HA behaviour, not specific to this package).

## 13. What this guide has not verified

- Everything about TVs other than the onn Fresco R10G, including the "Custom app" method (the package says it was not run on a real TV), the Screensaver method on another TV, input detection, and Energy mode behaviour.
- The `adb connect` and `adb tcpip 5555` commands in section 2.2 come from the original README text; no script runs them.
- Wake after an overnight sleep, HA's Remote entity state while asleep, a real motion wake from sleep through the automation, and standby power draw (listed as not tested in POWER-NOTES.md and PLAN.md).
- That port 5555 survives a reboot on any TV other than the Fresco.
- Running the package without the optional sensors (as documented, not tried).
- Creating the dashboard in HA (section 7, step 1), the `homeassistant:` merge advice, and the platform-tools download are general HA and Android practice, not taken from the repository.
- The scripts were not run while writing this guide.

## 14. Developer check (optional)

`tests/validate_ha.py` parses the YAML and simulates the logic. It is for the unedited repository: it asserts that the seven placeholders are still present, so run it on the repository, not on the configured copies. One-time setup, then run it after any edit:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pyyaml jinja2
.\.venv\Scripts\python.exe -I .\tests\validate_ha.py .
```

It ends with `ALL CHECKS PASSED` when everything is fine.
