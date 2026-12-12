# Config points

Every place a new user edits or checks. Facts only; install and usage guides are separate. "Default" means what the package does if you change nothing. Everything not listed here is the same for every install.

Requirements: Home Assistant 2024.10 or newer (`triggers:` / `actions:` syntax, `last_reported`); the **Android TV Remote** integration and the **Android Debug Bridge** integration (port 5555, screencap off) for the same TV; a motion (or occupancy) sensor. A light sensor, a battery sensor and a phone notify action are optional.

## 1. Seven entity ids (find and replace, two files)

Home Assistant cannot take an entity id from a setting inside a trigger, so `homeassistant/packages/fresco_art.yaml` and `homeassistant/dashboard_fresco.yaml` contain seven placeholder ids. Replace every occurrence of each, in both files, either by hand (find and replace) or with `scripts/Apply-FrescoConfig.ps1` (reads `fresco_config.json`, writes `build/packages/fresco_art.yaml` and `build/dashboard_fresco.yaml`, changes nothing else; copy `fresco_config.example.json` to start). No placeholder is the start of another, so plain find and replace is safe. The same list is in the CONFIG block at the top of the package.

| Placeholder | What it is | Where to find the value | If missing |
| --- | --- | --- | --- |
| `binary_sensor.your_motion_sensor` | Motion or occupancy sensor, `on` = motion | Settings > Devices & services > Entities, filter `binary_sensor` | Required: nothing wakes the TV |
| `sensor.your_lux_sensor` | Light level in lux | Entities, filter `sensor`, device class illuminance | Optional: the backlight stays at the normal level; the health check ignores it |
| `sensor.your_battery_sensor` | Battery % of the same device | Entities, filter `sensor`, device class battery | Optional: battery alerts never fire |
| `media_player.your_tv_remote_player` | The Android TV Remote integration's media player for the TV. State `on`/`off`, attribute `app_id` | Settings > Devices & services > Android TV Remote > the device > its media player | Required |
| `remote.your_tv_remote` | The same integration's remote entity (used only by the Debug tab's HOME and BACK buttons) | same device page | Only those two debug buttons fail |
| `media_player.your_tv_adb_player` | The Android Debug Bridge integration's media player for the same TV (runs every shell command) | Settings > Devices & services > Android Debug Bridge > the device | Required |
| `notify.your_phone_notify` | A notify action for your phone | Developer tools > Actions, search `notify.` (the HA Companion app creates `notify.mobile_app_<phone>`) | Optional: only the phone push fails; the persistent notification still appears |

Not used on purpose: a Cast media player for the TV (on the TV this was built on it reads `off` while an app plays).

## 2. Device settings (helpers, edited on the dashboard)

Status tab, group "Device settings". All are `input_text` helpers with no `initial:`. An **empty** helper (or `unknown` / `unavailable`) uses the default below, so the onn Fresco needs nothing set, with two exceptions that have **no fallback**: `fresco_art_app_ids` (empty = nothing counts as art) and `fresco_custom_launch_command` (empty = the Custom app method starts nothing). `script.fresco_load_device_defaults` writes the defaults into the eight that have one (it touches nothing else, and not the art app ids or the custom launch command); `script.fresco_load_defaults` calls it and also fills the art app ids. To find a package id: the Remote media player's `app_id` attribute in Developer tools > States while the app is in front, or `scripts/Find-GalleryPackage.ps1 -TvIp <TV_IP>`.

| Helper | Meaning | Default |
| --- | --- | --- |
| `input_text.fresco_home_app_ids` | `app_id` values of the TV's home screen / launcher, comma separated | `com.google.android.apps.tv.launcherx,com.google.android.tvlauncher` |
| `input_text.fresco_art_app_ids` | `app_id` values that count as "art is showing" (also what the off timer and resume use). Empty means nothing counts as art, so fill it | set by `fresco_load_defaults`: `com.mk.tv.gallery,com.google.android.apps.tv.dreamx,com.android.systemui` |
| `input_text.fresco_gallery_package` | Package of the Gallery art app ("Gallery app" method) | `com.mk.tv.gallery` |
| `input_text.fresco_gallery_launch` | `package/activity` started to open it | `com.mk.tv.gallery/.ui.main.SplashActivity` |
| `input_text.fresco_screensaver_package` | `app_id` the TV reports while its screensaver runs (used to remember art at shutdown) | `com.google.android.apps.tv.dreamx` |
| `input_text.fresco_input_app_id` | `app_id` reported while an HDMI / AV input is in front | `com.realtek.tv` |
| `input_text.fresco_input_source_command` | ADB shell command that prints the current input (`HDMI1`, `HDMI2`, `HDMI3`, `AV` ...) | `settings get global current_source` |
| `input_text.fresco_wake_command` | ADB shell command that wakes the TV | `input keyevent 224` |
| `input_text.fresco_sleep_command` | ADB shell command that puts the TV to sleep (the off timer, Debug "Sleep TV") | `input keyevent 223` |
| `input_text.fresco_custom_launch_command` | ADB shell command that opens your art app, "Custom app" method only | none (the method logs "no launch command" and stops) |

## 3. Art method

`input_select.fresco_art_method` (the "Art method" tile on the Control tab; the helper's own name is "Fresco art app"). Options, in this order (the first is the default for a new helper):
- **Gallery app**: onn Fresco's Gallery. Uses the Gallery package and launch component above; the activity names inside it (`ImagePlayActivity`, `.ui.main.MainActivity` and any `.ui.artist.` page: `ArtistCategoryActivity` and `ArtistFeaturedActivity` since Gallery 3.01, `ArtistGalleryActivity` before) and the Enter key sequence are fixed in the package. Only meaningful on a TV with that app.
- **Screensaver**: HOME, then BACK one press at a time until `DreamActivity` is in front (verified on the TV this was built on). Needs the home screen ids and art ids to match your TV.
- **Custom app**: runs `fresco_custom_launch_command`, then waits up to 20 s for the Remote entity to report an `app_id` in `fresco_art_app_ids`. Not run on a real TV yet.

## 4. Backlight control (Realtek TVs only)

- Switch `input_boolean.fresco_backlight_control_disabled` ("Backlight control DISABLED", top of the Light and backlight tab). **Off (default) = backlight control on**, as built. **On** = the TV's backlight is never read or set (set, apply, restore, manual slider and read all stop at a gate); everything else runs unchanged.
- It needs the Realtek vendor service: `scripts/Test-BacklightSupport.ps1 -TvIp <TV_IP>` does a read-only check (the framework jar and the `vendor.rtk.tv.IAidlRtkTvService` service exist).
- The helper program (`scripts/pq_helper/build_pq_dex.py`, embedded in the package, installs itself at `/data/local/tmp/fresco_pq.jar`) is Realtek-specific. Nothing needs pushing by hand.

## 5. Settings loaded by `script.fresco_load_defaults`

Run once after installing (the Control tab shows a hint until you do); running it again overwrites your edits. It never switches the master switch on and does not touch the backlight-control switch, the art method, the custom launch command, the manual backlight slider, the pause end time (`input_datetime.fresco_paused_until`; a pause in progress stays), the package-sleep stamp (`input_datetime.fresco_last_auto_off`) or the four alert "sent" records (`input_number.fresco_health_*_sent`: resetting them could re-alert a problem that is still open; the recovery automation resets them when the problem clears). Edited on the dashboard afterwards.

| Setting | Default |
| --- | --- |
| Quiet window 1 | on, 23:00 to 07:00 (may wrap midnight) |
| Quiet window 2 | off, 13:00 to 15:00 |
| `input_number.fresco_stay_on` (minutes after the sensor clears) | 15 |
| `input_number.fresco_lux_low` / `fresco_lux_high` | 10 / 500 lx. Depend on where the sensor sits: read the smoothed light on a dim and a bright day, then set them |
| `input_number.fresco_backlight_min` / `fresco_backlight_max` | 0 / 100 |
| `input_number.fresco_normal_backlight` (outside art, and when the light sensor is unavailable) | 70 |
| Resume Gallery switch | on |
| Takeover switches (motion may take over a TV already on that input) | HDMI 1, 2, 3: off; AV / Live TV: on; an app: off |
| Sensor alerts | on; battery low 20 %, critical 10 %, silent after 6 h |
| `input_number.fresco_pause_hours` (length of a pause, 0.5 to 12) | 2 |
| `input_boolean.fresco_pause_on_manual_off` (a TV switched off by hand starts a pause) | on |
| Art app ids (`input_text.fresco_art_app_ids`) | `com.mk.tv.gallery,com.google.android.apps.tv.dreamx,com.android.systemui` |
| The eight device settings with a default (section 2) | the defaults listed there |

The master switch `input_boolean.fresco_automation_enabled` starts off and is switched on by you. The dashboard's "Show tips" switch (`input_boolean.fresco_show_tips`, off until you switch it on) is also never touched by Load defaults and has no setting to edit: it only shows or hides the tips cards.

**Before you press Load defaults on a fresh install** the numeric helpers hold their minimums: stay-on 1 minute and lux low / lux high both 1, which turns the backlight curve into a step. Press it once. The dashboard Control tab shows a "First run" hint (lux low and lux high both still at 1) until you have; edits to lux low or high make it disappear.

## 5b. Pause art (helpers, no entity ids to replace)

Nothing here needs editing to install. On an existing install the new helpers start at pause length 0.5 h and the manual-off pause switch OFF until `fresco_load_defaults` is run (2 h, on) or you set them by hand. New helpers (`input_boolean`, `input_number`, `input_datetime`) need a helper reload or an HA restart the first time (SETUP.md sections 6 and 11).

| Entity | Meaning | Default |
| --- | --- | --- |
| `input_number.fresco_pause_hours` | How long a pause lasts: "Pause art now" and a pause after a hand switch-off set the end time to now + this | 2 (set by `fresco_load_defaults`) |
| `input_boolean.fresco_pause_on_manual_off` | A TV that goes off without the package sending it to sleep starts a pause | on (set by `fresco_load_defaults`) |
| `input_datetime.fresco_paused_until` | End of the current pause (date and time). A time in the past, or never set, means not paused | never set |
| `input_datetime.fresco_last_auto_off` | Internal: stamped by the off timer, Pause art now and the Debug Sleep TV button just before they sleep the TV; an off within 45 s of it is not "by hand" | never set |
| `binary_sensor.fresco_art_paused` | On while the end time is in the future (template sensor, re-checks every minute) | |
| `script.fresco_pause_art` / `script.fresco_resume_art_now` | The two buttons on the Control tab | |

If you change which TV-off paths the package has (a new script that sleeps the TV), stamp `input_datetime.fresco_last_auto_off` first, or its off starts a pause.

## 6. Scripts (PC side, PowerShell, TV address always a parameter)

| Script | Parameters |
| --- | --- |
| `Get-FrescoInfo.ps1`, `Find-GalleryPackage.ps1`, `Test-FrescoBrightness.ps1`, `Test-BacklightSupport.ps1` | `-TvIp <TV_IP>` (required), `-Port` (default 5555) |
| `Pair-Fresco.ps1` | `-PairAddress <TV_IP>:<pairing-port>`, `-Code <6 digits>` (both required) |
| `Apply-FrescoConfig.ps1` | `-ConfigPath` (default `fresco_config.json`), `-OutDir` (default `build`) |
| `Deploy-Fresco.ps1` | `-ConfigPath` (default `fresco_config.json`), `-HaConfigDir` (default: `ha_config_dir` in that file), `-HaUrl` (default: `ha_url` there), `-NoReload`. Runs `Apply-FrescoConfig.ps1`, copies the package into `<config>\packages\`, then checks and reloads through the HA API (token in `FRESCO_HA_TOKEN`). Talks to HA, not to the TV |
| `measure-wake.ps1`, `send-wol.ps1`, `standby-probe.ps1` | research tools: `-Ip` / `-Mac` / `-Bcast` / `-Out` are required where they apply; no built-in addresses |

`scripts/Common.ps1` looks for `adb.exe` in `tools/platform-tools/` (git-ignored; download Google's platform-tools and extract there) and checks its Google signature.

## 7. TV-side facts, not editable in this repo

- The TV's Energy mode must stay awake for ADB and the Remote after the sleep key (on the TV this was built on: Settings > Device Preferences > Power & Energy > Energy mode > Increased). Other TVs: check that ADB (5555) and the Remote (6466) still answer a few minutes after the sleep command. Details of the measurement are in POWER-NOTES.md.
- ADB integration options on that TV: screencap off; its own turn_on / turn_off are not used by the package (the package sends the wake and sleep commands above).
- Android keycodes used as built-in fallbacks: 3 HOME, 4 BACK, 23 DPAD_CENTER, 223 SLEEP, 224 WAKEUP.
- `adb` over the network must be enabled on the TV (Developer options; `adb tcpip 5555` once on TVs that only offer Wireless debugging).
- Time zone and language come from Home Assistant; the package has no time zone or locale setting.
