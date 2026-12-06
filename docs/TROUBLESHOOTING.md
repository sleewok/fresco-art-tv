# Troubleshooting setup problems

This page covers problems met while installing. It is not a usage guide ([USAGE.md](USAGE.md)) and it does not repeat the install steps ([SETUP.md](SETUP.md)). Each entry gives the symptom, the cause in the package or the integrations, and what to do. Causes marked "general HA" are ordinary Home Assistant behaviour rather than something specific to this package.

First tool for almost everything: the **logbook** at the bottom of the Dashboard's Debug tab ("What happened", last 3 hours). Start art, motion-on and resume write a line there for every way out without art.

## Check Configuration reports an error

| Symptom | Cause | What to do |
| --- | --- | --- |
| No error, but no `fresco_` entities exist after restart | Packages are not enabled, so the file is never read. `configuration.yaml` needs `homeassistant:` with `packages: !include_dir_named packages`, and the file must be in `<config>/packages/` | Add the lines (inside your existing `homeassistant:` block, not a second one), confirm the folder name is `packages`, check configuration, restart |
| An error mentioning `triggers`, `actions` or `trigger: state` | The package uses the `triggers:` / `actions:` syntax and `last_reported`, which need HA 2024.10 or newer (stated in the CONFIG block of `fresco_art.yaml`) | Update HA |
| A YAML parse error such as a duplicate key or a bad indentation | The file was edited by hand and a replacement broke it, or it was saved with another tool's formatting | Redo the replacement on a fresh copy (SETUP.md section 4). `scripts/Apply-FrescoConfig.ps1` writes both files itself and refuses a malformed id such as `Sensor.Bad Id` |
| An error that the same helper or entity is defined twice | The same `fresco_` helper exists elsewhere in your configuration, for example an earlier copy of the package under another file name in `packages/` (general HA) | Keep one copy of the package |
| An error from the template integration about the `sensor` platform key | Not from this package. The project's own audit saw it on every template reload and traced it to a `platform: template` entry elsewhere in that HA configuration (PLAN.md, Audit) | Look for `platform: template` in your own configuration |

Note that Check Configuration does **not** catch a placeholder entity id you forgot to replace (an unknown entity id is not a configuration error). That shows up as unavailable entities, below.

## Entities are unavailable, unknown or missing

| Symptom | Cause | What to do |
| --- | --- | --- |
| Dashboard cards show "entity not available" for sensors or media players | A placeholder (`binary_sensor.your_motion_sensor`, `media_player.your_tv_remote_player` ...) was not replaced, or replaced in only one of the two files | Developer tools > States, search `your_`. Replace every occurrence in **both** files (SETUP.md section 4), copy again, reload or restart, paste the dashboard again |
| Cards for an optional sensor are unavailable | You kept the placeholder for a lux or battery sensor you do not have | Expected. With no lux sensor the backlight stays at the normal level; with no battery sensor battery alerts never fire (CONFIG-POINTS.md). Delete the card if you like |
| `sensor.fresco_lux_smoothed` is `unavailable` | Its template yields `unavailable` whenever the lux sensor's state is not a number. `sensor.fresco_backlight_level` then falls back to the normal backlight | Fix the lux entity id, or wait for the sensor to report |
| The Remote media player goes `unavailable` a minute or two after the TV is put to sleep | The TV suspends and stops answering the Remote (6466/6467) and ADB (5555). On the Fresco this was Energy mode "Optimized" | Set the TV's Energy mode so it stays reachable (SETUP.md section 2.4; POWER-NOTES.md has the measurements). TV dependent |
| The ADB media player is `unavailable` | The ADB integration is not connected: wrong IP (use a router reservation), port 5555 not open, or the TV has not accepted the key | See "ADB will not authorize" below. While it is unavailable the package's scripts log "ADB is unavailable" and do not touch the TV |
| ADB timeout lines in the HA log ("Reading from ... timed out") | The project's audit saw hundreds of these, mostly while the TV sleeps, from the ADB integration's own polling. Not caused by the package (PLAN.md, Audit) | Usually safe to ignore if the entity recovers |

## ADB will not authorize or connect

| Symptom | Cause | What to do |
| --- | --- | --- |
| A script stops with "TV state is 'unauthorized'" | The TV has not accepted this PC's key (`scripts/Common.ps1`) | Accept the "Allow USB debugging" prompt on the TV and run the script again |
| A script stops with "adb connect failed ... Is Network debugging on, and is the IP current?" | Port 5555 is closed, or the IP is stale | Enable ADB over the network, check the TV's current IP, pass it with `-TvIp`; add `-Port` if you connect on another port |
| A script stops with "adb.exe not found at ..." or "signature check failed" | `Common.ps1` only runs `tools\platform-tools\adb.exe` and only if it carries a valid Google signature | Extract Google's platform-tools to `tools\platform-tools\` (SETUP.md section 1) |
| `Pair-Fresco.ps1` says "Pairing failed" | The pairing code and port are single-use and expire when the pairing dialog closes | Reopen "Pair device with pairing code" on the TV and use the fresh address and code. The script also rejects an address that is not `<TV_IP>:<pairing-port>` and a code that is not 6 digits |
| HA's ADB integration cannot connect to a TV that only has Wireless debugging | HA's integration cannot pair with Wireless debugging; it needs the port 5555 connection | Do the one-time `adb tcpip 5555` step from a paired PC (SETUP.md section 2.2) |
| The ADB entity works, then is `unavailable` after a TV reboot | On the Fresco port 5555 survives a reboot. On other TVs it may not (unverified) | Repeat the `adb tcpip 5555` step |
| The key prompt appears on the TV for HA's connection | HA's integration needs its own authorization | Tick "Always allow" on the prompt |

## Helpers are unknown after a reload or restart

| Symptom | Cause | What to do |
| --- | --- | --- |
| `script.fresco_load_defaults` fails, or a helper such as `input_boolean.fresco_quiet1_enabled` does not exist | The helpers are created when HA loads the package. A new package needs a restart (the package header says so) | Check configuration and restart, then run the script again |
| Number, date and switch helpers show `unknown` or `unavailable` before the first run | The helpers have no `initial:` on purpose, so your edits survive restarts. They have no value until `script.fresco_load_defaults` is run | Run it once (SETUP.md section 8). Until then the package uses built-in fallbacks (stay-on 15 minutes, normal backlight 70) and treats an unset quiet window as "not in a window" |
| Text helpers (device settings) are empty | Intended: an empty device setting falls back to the Fresco's built-in default, except `input_text.fresco_art_app_ids` and `input_text.fresco_custom_launch_command`, which have none | Run `script.fresco_load_defaults` (it also sets the art app ids), or fill them in |
| The values you set vanish | `script.fresco_load_defaults` was run again, and it overwrites everything it sets, including the device settings | Do not re-run it after editing; to write only the eight device settings use `script.fresco_load_device_defaults` |
| After an update a new helper is missing | Helpers added by a new package version need a restart, not just a script reload | Restart |

## `input_select.fresco_art_method` shows an unknown or invalid option

The select has exactly three options: `Gallery app`, `Screensaver`, `Custom app`. `script.fresco_start_art` matches those exact texts in a `choose` that has no default branch.

| Symptom | Cause | What to do |
| --- | --- | --- |
| The select shows `unknown`, or an option that is not one of the three | A stored value from an earlier version of the package no longer exists. CHANGES.md row 19 notes that an old stored value falls back to the first option, `Gallery app`, after the helpers are reloaded | Reload the input helpers or restart, then pick an option on the Control tab |
| Start art does nothing and writes no logbook line | If the select holds none of the three texts, no branch of `script.fresco_start_art` matches and the script ends silently | Pick one of the three options. Do not rename the options in the YAML |

## Art does not start

Work through these in order. Start by looking at the logbook line.

| Logbook line or symptom | Cause | What to do |
| --- | --- | --- |
| Nothing happens on motion and there is no line at all | A condition of `automation.fresco_motion_on` failed: the master switch (`input_boolean.fresco_automation_enabled`) is off (it is off after install), you are inside an enabled quiet window (`binary_sensor.fresco_auto_on_allowed_now` is off), the motion entity placeholder was not replaced, or the TV is on an input or app that no takeover switch allows | Check each of those on the Status tab. Open the automation's trace in HA to see which condition stopped it |
| "Start art: ADB is unavailable, so the TV was not touched" | The ADB media player is `unavailable` or `unknown` | See the ADB section above |
| "Motion on: the TV did not wake after two attempts (45 s), so no art was started" | The TV did not wake from the Remote power-on plus the wake command. On the Fresco the usual cause was a deep suspend with Energy mode "Optimized" | SETUP.md section 2.4; TV dependent. If the wake command is wrong for your TV, change `input_text.fresco_wake_command` |
| "Motion on: the TV is on ... and either motion may not take that over or there is nothing to take over, so it was left alone" | The TV was already on an HDMI or AV input or an app, and its takeover switch is off (defaults: HDMI 1 to 3 and apps off, AV / Live TV on) | Turn on the matching `input_boolean.fresco_takeover_*` switch if motion should take it over |
| "Start art (Gallery ...): no slideshow, stopped. In front: ..." | The Gallery steps did not reach `ImagePlayActivity`: the TV has no such app, or `input_text.fresco_gallery_package` / `input_text.fresco_gallery_launch` do not match it | Find the package and launcher with `scripts/Find-GalleryPackage.ps1`, or choose "Screensaver" or "Custom app" (SETUP.md section 9). The Gallery method is only meaningful on a TV with the Fresco's Gallery app |
| "Start art (screensaver): the home screen is not in front, so BACK was not sent" | BACK is only sent from the home screen. `input_text.fresco_home_app_ids` does not contain your TV's launcher `app_id`, or another app is in front | Read the real `app_id` on the Remote media player while on the home screen and put it in the home screen ids |
| "Start art (screensaver): three BACK presses did not start it" | The TV's screensaver did not start after three BACK presses from the home screen: no screensaver configured, or this TV behaves differently | Set up the TV's screensaver or ambient mode (SETUP.md section 2.3). TV dependent |
| "Start art (custom app): no launch command is set" | `input_text.fresco_custom_launch_command` is empty | Fill it in (example in SETUP.md section 9.2) |
| "Start art (custom app): ... did not report an art app id within 20 s" | The launch command ran, but the Remote entity's `app_id` is not in `input_text.fresco_art_app_ids` | Put your art app's `app_id` (read from the Remote media player's attributes) into the art app ids |
| `binary_sensor.fresco_showing_art` stays off while art plays | `input_text.fresco_art_app_ids` is empty, or does not list the `app_id` your TV reports. An empty list means nothing counts as art, and then the off timer and the Custom app check cannot work | Run `script.fresco_load_defaults` or fill the list |
| "Backlight helper did not confirm level N. TV said: ..." | The backlight helper failed: the TV is not a Realtek TV with the vendor service, or ADB was cut off | Run `scripts/Test-BacklightSupport.ps1`. If it says NOT SUPPORTED, switch `input_boolean.fresco_backlight_control_disabled` on (SETUP.md section 9.3). Art itself is not affected |
| The art shows but the TV never turns off | The off timer only acts from art or the home screen, never from an HDMI or AV input or another app, and needs the master switch on and no motion for the stay-on time | Check `binary_sensor.fresco_off_eligible`, the art app ids and `input_number.fresco_stay_on` |

If you still cannot see why, press Debug > "Show what is in front now" and compare "Screen in front" and "TV app_id" with the ids in the Device settings.
