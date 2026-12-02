# Fresco art-TV automation

Home Assistant turns the onn Fresco on when the ecobee sees motion, starts art, sets brightness by time of day, and turns it off after the room has been empty. See [CHANGES.md](CHANGES.md) for how this differs from the first plan.

## Layout
- `homeassistant/packages/fresco_art.yaml`: the whole HA package (helpers, brightness script, 3 automations)
- `scripts/`: PC-side adb tests (read-only except the brightness test, which restores its changes)
- `tools/platform-tools/`: adb, extracted from the zip you supplied. `adb.exe` is Google-signed, and the scripts re-check that on every run

## Schedule and settings (in Home Assistant)
Six time blocks, edited from a dashboard card (`homeassistant/dashboard_fresco.yaml`). Each block runs until the next block starts, wrapping past midnight. Each block has:
- **Start:** a fixed time, or sunrise / sunset plus or minus an offset in minutes. Sun times come from Home Assistant's home location, so the schedule follows the seasons. "Starts today at" shows the computed time. Sunrise and sunset assume a flat horizon; if a ridge hides the sun earlier, use a negative offset (a light sensor will handle this properly later).
- **Auto-on allowed:** may motion turn the TV on during this block? A block with this off is your "off hours" (the default block 6, from 23:00).
- **Backlight, three levels (0-100):** clear, overcast and rain. The level for the current sky tier is applied after the slideshow starts, and again whenever the block, the sky tier or a value changes.
- **Stay on (minutes):** how long the TV stays on after the ecobee reports the room clear. The ecobee itself reports "clear" about 4 minutes after the last motion, so the TV stays on about that much longer. The check runs every minute.

**Sky tiers** come from the weather entity (`weather.forecast_home` placeholder):
- **Rain:** any precipitation condition (rain, pouring, storms, snow, hail). It must hold for 5 minutes to switch in and be gone for 20 minutes to switch out.
- **Overcast:** cloud cover at or above the threshold (default 70%), or a cloudy or fog condition. It switches after 10 minutes in and 15 minutes out.
- **Clear:** otherwise.
- "Sky detection" can force any tier, for testing or when the forecast is plainly wrong.

Weather data is forecast-model or nearby-station data, not your house. Expect it to be right about sunny versus grey or rainy days, and often wrong hour to hour with valley fog, ridge clouds and pop-up storms. A light sensor will fix that later.

To change the number of blocks or their default values, edit the DEFAULTS table in `scripts/New-FrescoBlocks.ps1` and run it. It regenerates `packages/fresco_art_blocks.yaml` and the dashboard card. Don't hand-edit those two files.

Global switches: **automation enabled** (turns the whole thing off) and **resume Gallery when TV turns on**. First time: run `script.fresco_load_default_schedule` once to fill the blocks, then edit them. Your edits survive restarts.

**Resume Gallery:** when the TV shuts off, HA records whether Gallery was the foreground app. When the TV next turns on by any route other than the motion automation (remote, Cast), HA waits 10 seconds and, if the TV settled on its home screen, starts Gallery. If the TV already comes back into Gallery by itself, nothing is pressed.

## Checking the YAML offline
`tests/validate_ha.py` parses the YAML (duplicate keys and accidental `on`/`off` boolean keys are errors) and compiles every template. It then simulates the schedule, sky tiers, backlight command, resume and off-timer logic against known cases. It is a simulation, not Home Assistant: it proves syntax and logic, not integration behaviour. One-time setup, then run it after any edit or regeneration:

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
1. **ecobee, fast path:** keep the cloud integration. On the thermostat, enable HomeKit pairing and note the code. In HA add **HomeKit Device** and enter it. Pick the entity that flips within seconds of motion (it may be named *motion* or *occupancy*). Use it, not the cloud occupancy sensor.
2. **TV:** add **Android TV Remote** (pair with the on-screen code) and **Google Cast** for the same TV. Reserve the TV's IP in your router.
3. **Standby:** enable Network standby / Wake on WLAN if offered. If wake after hours is unreliable, use Ethernet.
4. **ADB:** Settings > System > About, tap Build 7 times, then enable Network debugging. Add **Android Debug Bridge** in HA.
5. **Ambient Mode:** set the art source and a 1-minute screensaver delay on the TV.
6. Run the PC tests below, then install the package (instructions at the top of the YAML).

## PC tests (run in PowerShell from this folder)
Find the TV's IP first. Use `-TvIp` with the current address, because 192.168.0.133 from the photos may be stale.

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
Motion reaches HA in roughly 1-5 s, but the Fresco (2 GB RAM) then needs time to wake and settle. Expect tens of seconds, not the 1-2 s of a TV with a built-in presence sensor. Brightness follows the clock, since the TV has no light sensor. The ecobee's own clear delay is about 4 minutes, plus the 15-minute timer.

## Checklist (record answers here)
| # | Question | Answer |
| --- | --- | --- |
| 1 | Motion entity ID, and thermostat or SmartSensor? | |
| 2 | Entity IDs: Android TV Remote, remote, ADB, Cast | |
| 3 | TV on Wi-Fi or Ethernet; current IP; reservation set? | |
| 4 | Does ADB brightness visibly dim the panel? (`Test-FrescoBrightness.ps1`) | |
| 5 | Gallery package/activity (`Find-GalleryPackage.ps1`) | |
| 6 | States and `app_id` when off / in art / playing video (HA Developer Tools > States) | |
| 7 | Does `turn_on` wake it after several hours off? | |
| 8 | Ambient Mode configured, 1-minute delay set? | |

Item 4 is answered, differently: Android's brightness setting is not the control that matters on this TV. The Gallery app's own Backlight slider is, and the YAML now drives it with key presses (`BACKLIGHT-NOTES.md` has the measurements). That works only while Gallery is playing, so brightness is skipped for the Ambient fallback methods. `Test-FrescoBrightness.ps1` tests the Android setting, so it isn't useful for the automation.

Item 5 is answered: Gallery is `com.mk.tv.gallery`. Its slideshow activity isn't exported, so `gallery_native` (the default) launches the app, waits, and presses Enter twice (dashboard, then Play). Tested by hand over adb, not yet from HA. Once 6 is known, update `input_text.fresco_art_app_ids`. If the TV ever wakes straight into Gallery, the Enter presses could land on the wrong screen; switch `input_select.fresco_art_method` to `ambient_adb`.
