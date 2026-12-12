# Usage guide

How to live with the Fresco art-TV automation once it is installed and working. For installation see [SETUP.md](SETUP.md); for something that does not work see [TROUBLESHOOTING.md](TROUBLESHOOTING.md); every place you edit the package is listed in [CONFIG-POINTS.md](CONFIG-POINTS.md). Exact entity states, the Debug tab button by button and the logbook messages are in [USAGE-REFERENCE.md](USAGE-REFERENCE.md).

Everything here is taken from the package (`homeassistant/packages/fresco_art.yaml`), the dashboard (`homeassistant/dashboard_fresco.yaml`) and the offline test (`tests/validate_ha.py`). Where something has not been verified on a real TV, this guide says so.

Contents
1. [How a day works](#1-how-a-day-works)
2. [The dashboard, tab by tab](#2-the-dashboard-tab-by-tab)
3. [Concepts](#3-concepts)
4. [Sensor-health alerts](#4-sensor-health-alerts)
5. [Recipes](#5-recipes)
6. [Limits and what not to do](#6-limits-and-what-not-to-do)
7. [Glossary and cheat sheet](#7-glossary-and-cheat-sheet)

---

## 1. How a day works

The automation reacts to one motion sensor and (optionally) one light sensor. It never looks at a clock except for the quiet windows. The dashboard is called "Fresco art TV".

### The chain

1. **Motion.** The sensor reports motion. Home Assistant sees it within roughly 1 to 5 seconds (README). A sensor coming back from `unavailable` or `unknown` is not treated as motion.
2. **Checks.** `Fresco - Motion On` runs only if the master switch is on, the time is outside an enabled quiet window, the art is not paused (section 3, "Pause art") and the TV is either off or already on an input or app that you allowed motion to take over (section 3).
3. **Wake.** If the TV is off, the automation sends the Android TV Remote power-on and the ADB wake command (default `input keyevent 224`). It waits up to 20 s for the TV to leave `off` / `unavailable`; if it has not, it wakes it a second time and waits up to 25 s more. After 45 s without a wake it writes a line to the logbook and stops. Once awake it waits until the TV reports an app (up to 15 s) and pauses 3 s.
4. **Art.** It runs `script.fresco_start_art` with takeover on: whatever is in front is replaced. What happens depends on the art method (Gallery app, Screensaver or Custom app, section 3). Every way out without art writes a reason to the logbook.
5. **Backlight.** When art is confirmed in front, the TV's picture backlight is set to `sensor.fresco_backlight_level`, which comes from the room light. From then on, when the target level changes (steps of 5), the automation waits 10 s and applies it, but only while art is in front.
6. **Room empty.** The sensor reports no motion (the sensor has its own delay before it does that; it is a setting on the sensor, 60 s on the TV this was built for).
7. **Stay-on timer.** Every minute `Fresco - Off After Stay-On Time` checks: master switch on, the motion sensor not `on` and last changed at least "stay on" minutes ago (default 15), the TV on, and art or the home screen in front.
8. **Off.** It sends the ADB sleep command (default `input keyevent 223`). If ADB is unavailable it falls back to the Remote's `turn_off`, which is a power toggle.
9. **Next time the TV is on and art is gone** (for example you start a film), about 20 s after the foreground app changes the normal backlight (default 70 %) is put back, because the TV keeps the last value.

### Where each timing is changed

| Timing | Default | Changed where |
| --- | --- | --- |
| Quiet window 1 | 23:00 to 07:00, on | Quiet windows tab |
| Quiet window 2 | 13:00 to 15:00, off | Quiet windows tab |
| Stay on after the room clears | 15 min (1 to 240) | Control tab, "Stays on after room clears" |
| Sensor clear delay | sensor's own setting | on the sensor (Zigbee configuration), not in this package |
| Off check | every minute | fixed in the package |
| Lux smoothing | new = old x 0.7 + lux x 0.3, every reading and every minute | fixed in the package |
| Backlight apply delay | 10 s after the target changes | fixed in the package |
| Restore normal backlight | 20 s after the app changes or the TV turns on | fixed in the package |
| Wake attempts | 20 s, then 25 s | fixed in the package |
| Alert delays | offline 10 min, silent 6 h, reminder 24 h | Status tab ("Silent after (hours)"); the 10 min and 24 h are fixed |

"Default" means the value `script.fresco_load_defaults` writes. If you never ran it, the helpers start at their minimum values (for example stay-on 1 minute), so run it once.

### Example timeline

Illustrative only: Gallery method, defaults, sensor clear delay 60 s, TV asleep, outside the quiet windows. Real wake and art start times depend on the TV; the README says to expect tens of seconds. The only measured figures in the project notes ([POWER-NOTES.md](../POWER-NOTES.md)) are an ADB wake to the launcher in 0.4 s and, in one test run while the TV's network happened to be up, "TV on" after 0.8 s and screensaver art after about 8 s.

```
09:00:00  someone walks in            motion sensor: on
09:00:02  Home Assistant sees it      Motion On passes its checks, wake sent
09:00:05  TV reports on               waits for an app id, pauses 3 s
09:00:10  start art                   asks the TV which screen is in front,
                                      launches Gallery, presses Enter as needed
09:00:40  slideshow in front          backlight set from the room light (say 60 %)
12:30     sun comes round             target level rises 60 -> 65, applied 10 s later
14:10:00  last motion                 sensor reports clear at 14:11:00
14:26:00  15 min after the clear      next minute check: sleep key sent
14:26:03  TV off
```

If the room is empty at 23:30 and you walk in, nothing happens (quiet window 1). If you switch the TV on by hand and it lands on the home screen, resume may start art (section 3).

---

## 2. The dashboard, tab by tab

Labels below are the real ones from `dashboard_fresco.yaml`. On a phone the first section of each tab is shown first.

**Show tips.** Card names are kept short so they are not cut off. The Control, Light and backlight, Status and Debug tabs each have a "Show tips" switch near the top (`input_boolean.fresco_show_tips`; it is the same switch on every tab). Switch it on and a card of tips appears at the end of each section that has notes: the explanations that used to sit in brackets in the names (what "Backlight now" does, that "Sleep TV" turns the TV off, and so on). It is off after install and your choice is kept across restarts. Nothing in the package reads it, and Load defaults never changes it. The tables below describe what each card does; the tips cards say the same in a line each.

### Control

The everyday tab.

**Controls**

| Label | What it does | Sensible values |
| --- | --- | --- |
| Automation (master switch) | `input_boolean.fresco_automation_enabled`. Off stops every part that acts on the TV: wake on motion, the off timer, the lux-driven backlight, restore after art, resume. Not stopped: the manual backlight slider, the shutdown record, the input read, the sensor alerts. It starts off after install and is never switched by Load defaults. | On for normal use |
| Art method | `input_select.fresco_art_method` (its helper name is "Fresco art app"): Gallery app, Screensaver, Custom app. The change applies the next time art starts. | See section 3 |
| Backlight now | `input_number.fresco_manual_backlight`, 0 to 100. Moving it sets the TV's picture backlight after 2 s, under any app. The lux-driven apply may overwrite it later when the target level changes. | Any |
| Read backlight from TV into the slider | Reads the TV's current backlight into the slider without changing the TV. | Use after changing the backlight on the TV itself |
| Show tips | `input_boolean.fresco_show_tips`. On: the tips cards (see "Show tips" above) are shown. The same switch is near the top of the Light and backlight, Status and Debug tabs. | Off, or on while you learn the dashboard |
| Learn backlight | `input_boolean.fresco_learning_enabled`. On: changes you make to the backlight while art is showing become keyframes (see "Learning mode" in section 3). Switches itself off after 2 hours and when HA starts. | Off, except while teaching |
| Last learned / Learning status | Read-only lines: what the last learning action was (kept across restarts), and what the 5-minute check is doing. | |
| Undo last keyframe change | `script.fresco_learn_undo`. One level: undoes the last learn, forget or clear. | |
| Resume Gallery when TV turns on | `input_boolean.fresco_resume_enabled`. Off disables resume (section 3). | On (default) |

**Pause art** (a snooze for the motion wake; section 3 explains it)

| Label | What it does | Sensible values |
| --- | --- | --- |
| Art paused (until) | `binary_sensor.fresco_art_paused`: On while the pause end time is in the future, with the end time (HH:MM) | |
| Pause art now | `script.fresco_pause_art`. Sets the end time to now plus the pause length. If art or the home screen is in front and the TV is on, it also sends the TV to sleep (the same sleep command as the off timer). An app or input in front is left alone: only the pause is set. A line in the logbook says which. | Press when you do not want art |
| Resume art now | `script.fresco_resume_art_now`. Ends the pause at once. It does not start art; the next motion does. | |
| Pause length (hours) | `input_number.fresco_pause_hours`, 0.5 to 12 in steps of 0.5. Used by Pause art now and by the pause after a hand switch-off. | 2 (default) |
| Pause art when I turn the TV off by hand | `input_boolean.fresco_pause_on_manual_off`. On: when the TV goes off and the package did not do it, a pause starts. | On (default) |

**Right now** (read-only, except the last tile)

| Label | Shows |
| --- | --- |
| TV | The Android TV Remote player's state and `app_id` |
| Art showing | `binary_sensor.fresco_showing_art`: the foreground app is in the art app id list |
| Motion | The motion sensor |
| Motion may turn TV on | `binary_sensor.fresco_auto_on_allowed_now`: off while inside an enabled quiet window |
| Sensor health (battery) | `sensor.fresco_health_status` and the battery percentage |
| Stays on after room clears | `input_number.fresco_stay_on`, with plus and minus buttons. 1 to 240 minutes |

**Light**: gauges "Room light" (0 to 1000 lx) and "Target backlight", and "Room light, smoothed".

**What motion may take over**: "The TV is on" shows `sensor.fresco_current_input` and its takeover answer (yes / no / not needed). Then five switches:

- "HDMI 1: motion may take over", "HDMI 2: ...", "HDMI 3: ..."
- "AV / Live TV: motion may take over" (also used for any other input, and for an input that could not be read)
- "An app in front: motion may take over" (covers any app, such as YouTube)

### Light and backlight

| Label | What it does |
| --- | --- |
| Backlight control DISABLED | `input_boolean.fresco_backlight_control_disabled`. Turn it on if this is not a Realtek TV. On: the TV's backlight is never read or set. Off (default): backlight control on. |
| Backlight now | Same slider as on Control |
| Read backlight from TV into the slider | Same button as on Control |
| Learning (switch, last learned, status, Undo) | Same as on Control |
| Forget the keyframe nearest the current light | `script.fresco_learn_forget_nearest`. Removes the one saved keyframe whose room light is closest to now. |
| Clear ALL keyframes | `script.fresco_learn_clear`, with a confirmation. Undo brings them back once. |
| Backlight against room light (chart) | Needs the ApexCharts Card from HACS. Learned curve, plain curve (dashed), your keyframes and the current light and target. Data from `sensor.fresco_backlight_curve`. |
| Learned keyframes | A table of the saved points (room light, backlight) and what the target is now. |
| Normal backlight | `input_number.fresco_normal_backlight`, default 70: the level outside art. Put back after art; also the level used while the light sensor is unavailable. Changing it does not move the TV by itself. |
| Lux low | Room light at or below this gives the minimum backlight. Default 10 |
| Lux high | Room light at or above this gives the maximum backlight. Default 500 |
| Min backlight | Dark-end level. Default 0 |
| Max backlight | Bright-end level. Default 100 |

Below them, "Last 24 hours" graphs: room light with the smoothed value, the target backlight with the manual slider, and motion, TV and art showing.

### Quiet windows

Window 1 and Window 2, each with "Window n enabled" and "From" / "To" times. Below: "Motion may turn TV on" and "Motion" so you can see at once whether a window is active. A window may cross midnight; the same time in both fields makes an empty window. Details in section 3.

### Status

Read-mostly. "Everything at a glance" lists the TV, the detected input and whether motion may take it over, art showing, motion, whether auto-on is allowed, whether art is paused and until when, stay-on, room light (raw and smoothed), target backlight, the manual slider, "Backlight is at an art level", "Gallery was running at last shutdown", sensor health, sensor battery and "Hours since the sensor last reported". Then 48-hour history graphs.

Editable on this tab:

- **Sensor alerts**: "Sensor alerts (notifications)" switch, "Battery low below", "Battery critical below", "Silent after (hours)" (section 4).
- **Device settings**: text boxes for the TV-specific values (home screen app ids, TV-input app id, read-input command, wake command, sleep command, Gallery package and launch component, screensaver package, "Art app ids (comma separated)", "Custom art app launch command (ADB)"). An empty box means the built-in default (the onn Fresco's). Defaults and meanings: [CONFIG-POINTS.md](CONFIG-POINTS.md) section 2.
- **Maintenance**: "Load defaults" (it overwrites your settings), behind a confirmation. See the warning in section 3.

### Debug

Manual tests. **Every button acts on the real TV.** Read-only tests come first (show what is in front, read backlight, read TV input), then live state, scripts, one Run button per automation (and Force buttons for four of them), single TV actions (Wake TV, Sleep TV, HOME, BACK, Open Gallery), the sensor-alert test, and a 3-hour logbook "What happened". Buttons that change power, skip conditions or push to your phone ask first. Full table: [USAGE-REFERENCE.md](USAGE-REFERENCE.md#debug-tab-button-by-button). Normal use needs none of it, except the logbook when art did not start.

---

## 3. Concepts

### Master switch

`Automation (master switch)` is the safety switch. Off: nothing wakes the TV, nothing turns it off, nothing changes the backlight automatically, resume does nothing. It is the right thing to switch off for a film night or while testing. It is not switched by Load defaults, and it starts off. The sensor alerts, the manual backlight slider and the pause controls (Pause art now, Resume art now, the pause after a hand switch-off) ignore it.

### Pause art

A snooze. Without it the only way to stop art waking the TV is the master switch, which stops everything. While art is **paused** (`binary_sensor.fresco_art_paused` is on), `Fresco - Motion On` does nothing except write one line to the logbook ("Motion on: art is paused until 14:20, so nothing was done"). Nothing else changes: the off timer, the backlight, the manual slider and the alerts keep working, and a TV that is on stays on until the timer sleeps it.

A pause is a time: `input_datetime.fresco_paused_until`. It is on while that time is in the future; an unset, empty or past value is "not paused". It starts three ways:

- **Pause art now** (Control): end time = now + "Pause length". If art or the home screen is in front (the same rule as the off timer) and the TV is on, the TV is sent to sleep with the sleep command; with another app or input in front the TV is not touched. Either way the logbook says what happened ("Pause: art paused until 14:20, TV turned off", "... TV left on (an app is in front)" or "... TV was already off").
- **You turn the TV off by hand** (remote, the TV's own button, voice) with "Pause art when I turn the TV off by hand" on: `Fresco - Pause After Manual Off` sets the same end time and logs "Pause: TV turned off by hand, art paused until 14:20", but only if the TV is still off 15 seconds later, so a short off and on blip or a quick power cycle by hand starts nothing. It tells your off from the package's by a stamp, `input_datetime.fresco_last_auto_off`: the off timer, Pause art now and the Debug Sleep TV button all write the time into it just before they send the sleep command, and an off within 45 seconds of it is not manual. A TV that drops off the network (`unavailable`), the Remote entity repeating "off" while the TV is already off, and an off that follows `unavailable` or `unknown` never start a pause. A pause that is already running is never shortened by a later hand switch-off. The TV's own scheduled power-off cannot be told from you pressing the button, so it also starts a pause.
- By hand: set the end time helper yourself.

It **ends** when the time passes (motion is allowed again from the second the end time is reached; the dashboard tile can show "paused" for up to a minute longer), with **Resume art now**, or when you **switch the TV on by hand** (`Fresco - End Pause On Power-On`: the same power-on test as resume, and not while the motion automation or start art is running, so the package's own wake is never mistaken for you). "Resume Gallery when TV turns on" still works as before after such a power-on. None of the pause controls look at the master switch (they only record when motion may act); with the master switch off, motion does nothing anyway.

On an existing install the new helpers start at pause length 0.5 h and the "pause when I turn the TV off by hand" switch OFF until you run `Fresco - load defaults` (it writes 2 h and on) or set them by hand. Load defaults never touches the master switch.

### Quiet windows

Two windows, each enabled / start / end, compared in whole minutes in Home Assistant's local time. While the time is inside an enabled window, `binary_sensor.fresco_auto_on_allowed_now` is off and **motion does not turn the TV on**. That is all a window does:

- It does not turn the TV off (the stay-on timer still runs) and it does not set a level.
- It does not stop resume: if you switch the TV on by hand inside a window, resume can still start art.
- It does not stop a TV that is already on from staying on.
- Windows repeat every day; there is no weekday setting and no calendar link.
- Motion starts art only when the sensor changes to `on`. If someone is in the room when a window ends and the sensor stays `on`, nothing happens until it clears and triggers again.

An unset or unavailable time counts as "not in a window".

### Art methods

Set on Control, "Art method". All three then set the lux-driven backlight (unless backlight control is disabled).

| Method | What it does | Suits | Notes |
| --- | --- | --- | --- |
| Gallery app | Launches the Gallery app (`input_text.fresco_gallery_launch`), then asks the TV which screen is in front each round and takes one step: Enter on Gallery's dashboard or art page, wait on the splash, launch from the home screen. Done when the slideshow is in front; at most 8 rounds. | The onn Fresco, which ships the Gallery app (`com.mk.tv.gallery`) | Fixed key sequence and activity names; only meaningful with that app. A Gallery update could change its menus (PLAN.md risk). |
| Screensaver | Goes HOME if needed, then sends BACK one press at a time (up to 3, each followed by a check) until the TV's screensaver is in front. If the home screen is not in front it does not press BACK, and logs why. | A Google TV whose screensaver (ambient mode) shows your art and starts from BACK on the home screen. Verified on the TV this was built on only. | The art itself is chosen in the TV's own screensaver settings, not here. Needs the home-screen and art app ids to match your TV. |
| Custom app | Runs `input_text.fresco_custom_launch_command` over ADB (HOME first when taking over), then waits up to 20 s for the Remote entity to report an `app_id` that is in the art app id list. | Any other art app | **Not run on a real TV yet.** With no launch command it logs and stops. Add your app's package to "Art app ids", or the app never counts as art, art is reported as not showing, and the off timer will never turn the TV off while it is in front. |

### Backlight

The TV's picture backlight (Settings > Picture > Backlight, 0 to 100) is set by a small helper program that the package installs on the TV itself. It needs a Realtek TV. On any other TV switch on "Backlight control DISABLED": the backlight is then never read or set and everything else works unchanged.

**Room light to level.** Raw lux is smoothed (`sensor.fresco_lux_smoothed`) so a shadow or a passing lamp does not move the picture. The smoothed value is mapped on a log scale between "Lux low" and "Lux high" to a level between "Min backlight" and "Max backlight", rounded to the nearest 5:

| Lux (defaults) | 5 | 10 | 15 | 20 | 30 | 50 | 100 | 200 | 300 | 500 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Backlight % | 0 | 0 | 10 | 20 | 30 | 40 | 60 | 75 | 85 | 100 |

(These are the values the offline test checks.) At or below Lux low you get the minimum, at or above Lux high the maximum. If high is not above low the curve becomes a step at high. If the light sensor is unavailable the level is the normal backlight. There is no schedule and no sun or weather input: night follows lux like day. The defaults (10 and 500) are guesses; the lux numbers depend on where the sensor sits. Read "Room light, smoothed" on a bright day and a dim day (and at night with your usual lamps), put Lux high a little under the bright reading and Lux low a little above the dim one.

The panel at backlight 0 is not dark: on the TV this was built on slider 0 gave about 20 % light output (BACKLIGHT-NOTES.md). Raise "Min backlight" if the art looks too dark in a dim room.

**Normal backlight and restore.** Art levels change the same setting the TV uses for everything, and the TV keeps it. So after art, the "normal backlight" is put back: about 20 s after the foreground app changes or the TV turns on, if "Backlight is at an art level" is on, art is no longer in front and art is not starting. It does not run while the TV is off, so after a timed shutdown from art the panel keeps the art level until the TV is next on and not showing art.

**Learning mode.** Switch on "Learn backlight", then set the backlight the way you want it while art is showing: the "Backlight now" slider, Gallery's own slider, or Settings > Picture > Backlight on the TV. Every 5 minutes HA reads the TV's backlight. If it is more than 1 away from the level HA last set (not from a fresh run of the curve, so a drifting room light is never mistaken for you), HA looks again 20 s later and, if it is the same and the room light is steady, saves a **keyframe**: the smoothed room light and the level. The dashboard slider is saved at once. Nothing is saved unless art is in front and HA set an art level at least 45 s earlier, so Gallery re-applying its own slider at the start of a slideshow, or a start in progress, is ignored. The switch turns itself off after 2 hours and when HA starts, so a stray remote press later never trains the TV.

Keyframes are stored in `input_text.fresco_learned_keyframes` (`lux:level;lux:level`, at most 20, kept across restarts) and are used whether or not learning is on. Each keyframe is a correction to the curve: its level minus what the curve gives at its lux. Corrections are blended smoothly over the logarithm of the lux between keyframes, held flat beyond the first and last, and added to the curve, so every keyframe is reproduced exactly and the curve's shape is kept everywhere else. With one keyframe the whole curve shifts. With keyframes the level is rounded to 1 instead of 5 and may go below "Min backlight" or above "Max backlight" (always 0 to 100). A new keyframe within about 16 % of an existing one's lux replaces it. Undo restores the list as it was before the last learn, forget or clear (one level); "Forget" removes the keyframe nearest the current light; "Clear ALL" empties the list. HA only writes a level to the TV when it differs from the last one by 3 or more.

**Manual slider.** "Backlight now" sets the TV within a few seconds. If the TV is showing art, the level counts as an art level (the normal level is restored afterwards); otherwise it simply stays. The lux-driven apply can overwrite it whenever the target level changes.

### Stay-on time

`Stays on after room clears` (Control). The count starts when the motion entity stops being `on` (the sensor's own delay comes first), checked every minute, so allow up to a minute extra. Maximum 240. Only art or the home screen is eligible: a TV on an HDMI input or in an app (a film, YouTube) is never switched off by the timer.

### Resume

When the TV shuts off, Home Assistant records whether art was in front (Gallery by app id, the screensaver, or a Custom-app id) and when. If you later switch the TV on by any route except the motion automation, "Resume Gallery when TV turns on" is on, and a real shutdown was recorded, it waits until the TV shows the home screen or Gallery (up to 15 s), then starts art without takeover: from Gallery's page or from the home screen only. If another app or an input is in front it writes a line to the logbook and leaves it alone. One resume per shutdown. This also applies after a timed shutdown, so if you switch the TV on by hand to watch something and land on the home screen, art may start; switch resume off if you do not want that. The name says Gallery but it follows the chosen art method.

### Per-input takeover

The TV is not always on its home screen. `sensor.fresco_current_input` names what it is on, and five switches say whether motion may take that over **when the TV is already on it**:

- On: motion presses HOME and starts art.
- Off: left alone; a line in the logbook says so.

Defaults: AV / Live TV on; HDMI 1, 2, 3 and "An app in front" off. HDMI inputs default off because the likeliest thing on an HDMI port is a console, a streaming box or a film someone is watching, and interrupting it is worse than leaving it. The "AV / Live TV" switch also covers any input the TV reports other than HDMI 1 to 3 (HDMI 4, antenna) and the case where the input could not be read.

**A TV woken from off always gets art**, whatever input it wakes into: nobody was watching it, so the switches are not consulted.

Motion does nothing when the TV is on the home screen (someone may be browsing) or already showing art. The off timer never switches off an input or an app. Resume never acts over an input or an app.

How the input is found: the Remote entity reports app id `com.realtek.tv` while any HDMI / AV input is in front, and `settings get global current_source` over ADB says which one. That setting keeps the last input after you leave it, so it is trusted only while that app id is in front. It is read when the TV gets there, once a minute while it stays, and just before motion decides.

### Status and Debug sensor states

`sensor.fresco_current_input` states: `Off`, `Home`, `Art`, `HDMI 1`, `HDMI 2`, `HDMI 3`, `AV / Live TV`, `Unknown input`, `App`, `Not known`. `sensor.fresco_health_status` states: `OK`, `Offline`, `Silent`, `Battery low`, `Battery critical`. What each means, the attributes, and the other sensors: [USAGE-REFERENCE.md](USAGE-REFERENCE.md#sensor-states).

### Load defaults: what it overwrites

The Status tab text only names some of it. `script.fresco_load_defaults` resets: both quiet windows (window 1 on 23:00 to 07:00, window 2 off 13:00 to 15:00), stay-on 15, lux 10 and 500, backlight min 0 and max 100, normal backlight 70, "Art app ids", the resume switch (on), all five takeover switches, the sensor-alert switch (on) and its three thresholds (20, 10, 6 h), the pause length (2 h) and the "pause when I turn the TV off by hand" switch (on), and every Device setting except the custom launch command. It does not touch the master switch, the manual slider, "Backlight control DISABLED", the "Show tips" switch, the art method, the custom launch command, the pause end time (a pause in progress stays) or the four internal alert "sent" times.

---

## 4. Sensor-health alerts

The one motion and light sensor decides both when the TV wakes and what the backlight does, so if it dies the TV silently stops waking. `sensor.fresco_health_status` summarises it, most serious first:

| Status | Meaning | Alert |
| --- | --- | --- |
| `Offline` | The light entity or the motion entity is `unavailable`. Shown at once. | After 10 minutes of it |
| `Silent` | Still available, but none of motion, light and battery has reported for longer than "Silent after (hours)" (default 6, range 1 to 72). It uses the newest report of the three, so a steady lux at night still counts as a report. | When the status turns Silent |
| `Battery critical` | Battery below "Battery critical below" (default 10 %) | When the status turns this |
| `Battery low` | Battery below "Battery low below" (default 20 %) | When the status turns this |
| `OK` | None of the above. An unavailable battery reading is not a problem by itself. | none |

Because the status is one word, a higher problem hides a lower one (while it says `Silent`, a low battery is not alerted until the sensor reports again). With no battery sensor configured, battery alerts never fire; with no light sensor, the check ignores it ([CONFIG-POINTS.md](CONFIG-POINTS.md)).

**Where alerts go.** A persistent notification in Home Assistant (bell icon in the sidebar; one per alert type, so a repeat replaces the earlier one) and a push to your phone through the notify action you configured. A failed push never blocks the persistent notification.

**How often.** One alert per problem. If the problem is still there, a reminder at most every 24 hours (checked every 5 minutes). A recovered problem alerts again if it comes back. An HA restart restarts the Silent clock, and a short outage or restart is not an alert because of the 10-minute rule.

**Recovery.** When an Offline or Silent problem clears, you get one short message, "Fresco sensor is back", and the alert is dismissed and reset. Battery alerts clear quietly once the battery is 5 points above their limit (25 % and 15 % with the defaults), so a reading bouncing around 20 % cannot alert repeatedly.

**Silence or tune.**

- Switch off "Sensor alerts (notifications)" on the Status tab to silence everything, including the "is back" message. The TV automation is unaffected, and the alerts work with the master switch off. Resets and dismissals still happen.
- Change the three thresholds in the same group. Setting both battery thresholds to 1 effectively disables battery alerts (the status needs a battery below that).
- The 10-minute offline delay and the 24-hour reminder are fixed in the automation `Fresco - Sensor Health Alert`.
- Debug tab, "Send TEST alert" (it pushes to your phone), sends one clearly labelled test through the real path. It records nothing and also works with alerts off.

---

## 5. Recipes

**Ignore the movie input.** Control tab, "What motion may take over": leave the switch for that input off (HDMI 1, 2, 3 and apps are off by default). Check "The TV is on": it should read the input and "no". Two limits: this protects a TV that is already on that input; a TV that is off is woken by motion and takes over whatever it wakes into. For a film night where the TV may be off, add a quiet window or switch the master switch off. If a streaming box on the TV's own AV or antenna input must also be left alone, turn "AV / Live TV" off too.

**Brighter in the evening.** The backlight follows lux, not the clock, so evenings are dim because the room is. Pick one:
- Raise "Min backlight" (Light and backlight), for example to 30: the level is then never below 30 at any hour.
- Move the curve down so the same lamplight gives more. With Lux low 5 and Lux high 300 a 30 lx evening gives 45 % instead of 30 %, and 100 lx gives 75 % instead of 60 %.
- For tonight only, drag "Backlight now". The next target change during art may overwrite it.

**Quiet during meetings.** Use window 2 (Quiet windows tab): enable it and set From / To to the meeting hours. It repeats every day and has no weekday option; there is no calendar link. Remember it blocks only auto-on. If the TV is already showing art and should go now, press Sleep TV on the Debug tab, or use a short stay-on time. For an unplanned meeting, switch the master switch off and back on afterwards.

**TV never turns off while I am home.** The package has no presence input, so it cannot know. The closest settings: set "Stays on after room clears" to 240 (four hours after the sensor clears; any motion restarts the count), or switch the master switch off (then nothing turns the TV on or off automatically). A TV on an HDMI input or in an app is never switched off by the timer anyway. The TV's own sleep timers are outside the package: PLAN.md notes a 60-minute TV sleep timer as an open item that may end art in an occupied room.

**Art starts but the picture is dim.** In order:
1. Status tab: compare "Room light" and "Room light, smoothed" with "Target backlight". A sensor in a shaded spot reads low all day.
2. Lower Lux low / Lux high or raise "Min backlight" (see the table in section 3; slider 0 is not black).
3. Control: tap "Read backlight from TV into the slider" to see what the TV really has, or drag "Backlight now" as a test.
4. Check "Backlight control DISABLED" is off, and the logbook (Debug) for "Backlight helper did not confirm level ...".
5. If the light sensor is unavailable the level is the normal backlight (default 70).

**Art never starts when I walk in.** Control, "Right now": is "Motion may turn TV on" on? Is the master switch on? Is "The TV is on" something that allows takeover? Then open Debug, "What happened (last 3 hours)": every way out without art writes a line (list in [USAGE-REFERENCE.md](USAGE-REFERENCE.md#logbook-messages)). More in [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

**Turn off sooner.** Set "Stays on after room clears" to 5. The real delay is the sensor's own clear delay plus this plus up to a minute.

**Switch art app.** Control, "Art method". Takes effect at the next art start. Switching to Custom app needs the launch command and the app's package in "Art app ids" first.

**Stop art waking the TV for a while.** Control, "Pause art now". Motion is ignored until the pause length has passed (default 2 hours) or you press "Resume art now" or switch the TV on yourself. If you would rather the TV were left alone, turn it off by hand: with "Pause art when I turn the TV off by hand" on, that starts the same pause.

**Stop art coming back after I switch the TV on by hand.** Control, switch off "Resume Gallery when TV turns on".

**A TV that is not a Realtek.** Light and backlight: switch "Backlight control DISABLED" on. The art methods and everything else keep working; the backlight controls then do nothing.

**Silence alerts for a trip.** Status, "Sensor alerts (notifications)" off. Switch it on again afterwards; a problem that is open is caught by the next 5-minute sweep if an alert is due.

---

## 6. Limits and what not to do

**The automation depends on the TV's power state.** It reads "off", "on" and the foreground app from the Android TV Remote entity, and runs commands through ADB. If the TV is `unavailable`, motion counts it as off only when the ADB entity also reads off, standby or unavailable. A TV that is not reachable cannot be woken by this package.

**Wake from deep sleep can be slow or fail, and depends on the TV.** On the TV this was built on, the Remote and ADB stop answering a couple of minutes after the sleep key when the TV is in a power-saving mode, and motion wakes then failed (24 of 27 from `unavailable`, [POWER-NOTES.md](../POWER-NOTES.md)). Expect tens of seconds from motion to art, not the 1 to 2 s of a TV with a built-in presence sensor.

**Required: the TV's Energy mode must keep it reachable.** On the original TV that is Settings > Device Preferences > Power & Energy > Energy mode > Increased ("always connected"); the default "Optimized" lets it suspend and drop off the network. With Increased, the TV stayed reachable for 7+ minutes after the sleep key and the ADB wake key woke it in 0.4 s. Not verified: an overnight sleep, a real motion wake through the automation from that state, the Remote entity's state while asleep, power draw. Set it up per [SETUP.md](SETUP.md), and re-check after a factory reset, a TV software update or a TV swap, or motion wakes will quietly stop. Other TVs: check that ADB (5555) and the Remote (6466) still answer a few minutes after the sleep command ([CONFIG-POINTS.md](CONFIG-POINTS.md) section 7).

**Wake-on-LAN was tried and removed.** It woke the suspended TV in testing, was deployed briefly and then reverted at the owner's request after the TV developed a panel fault that appeared after waking from sleep. The cause is unknown and is not established either way. The package does not use it; details in [POWER-NOTES.md](../POWER-NOTES.md). The same notes advise keeping repeated sleep and wake tests to a minimum, so do not hammer the Debug tab's Wake TV and Sleep TV buttons.

**Not tested beyond the onn Fresco (R10G).** Backlight control needs a Realtek TV. Screensaver was verified on one TV. Custom app was never run on a real TV. Per [PLAN.md](../PLAN.md) the Gallery method from an HDMI input and the "left alone" path with a real motion event had not been run live when it was written.

**Other behaviour to know:**
- Motion with the TV on the home screen does nothing. Continuous presence does not re-trigger the wake.
- The off timer only switches off from art or the home screen. A TV left on a blank HDMI input stays on.
- If ADB is unavailable the off timer uses the Remote's `turn_off`, a power toggle that could turn a TV on if Home Assistant's view of it is stale.
- Quiet windows block auto-on only.
- A pause stops motion from waking the TV or starting art; it does not stop the off timer, and it does not turn off a TV on an app. Motion is allowed again as soon as the end time passes; only the "Art paused" tile on the dashboard re-checks once a minute. A pause started while Motion On is already running (it can take up to about 90 s to wake the TV) still stops it before art starts.
- Load defaults overwrites your edits (section 3).
- Helpers have no initial values: edits survive restarts, but a helper you never set starts at its minimum.

**Quick manual overrides.**
- Master switch off: nothing automatic happens until you switch it on.
- Pause art now / Resume art now: snooze or restore the motion wake without touching the master switch.
- TV remote: switch the TV on or off as normal; with resume on, a power-on after an art shutdown may start art again.
- "Backlight now": set the picture level directly.
- Debug, Sleep TV: turns the TV off through the same key the timer uses.
- Quiet window on: stops auto-on for those hours.

---

## 7. Glossary and cheat sheet

**Glossary**

| Term | Meaning |
| --- | --- |
| Master switch | `input_boolean.fresco_automation_enabled`. Gates everything that acts on the TV. |
| Helper | A Home Assistant `input_*` entity that stores a setting. No initial value, so edits persist. |
| Remote entity | The Android TV Remote integration's media player: reports `on` / `off` and the foreground `app_id`. |
| ADB entity | The Android Debug Bridge media player: used only to run shell commands on the TV. |
| `app_id` | The package name of the app in front, for example the home screen launcher or a streaming app. |
| Art app ids | The `app_id` values that count as "art is showing" (`input_text.fresco_art_app_ids`). |
| Home screen ids | The `app_id` values of the launcher. |
| Takeover | Motion replacing what is in front (HOME, then art). Per input, only when the TV is already on it. |
| TV app | `com.realtek.tv`, reported while any HDMI / AV input is in front. |
| Lux | Room light as reported by the sensor, in lx. |
| Smoothed lux | A running average of the lux: new = old x 0.7 + lux x 0.3. |
| Target backlight | `sensor.fresco_backlight_level`: what the light says the backlight should be. |
| Art level | A backlight value set for art; flagged by `input_boolean.fresco_backlight_overridden`. |
| Normal backlight | The level for everything that is not art, put back after art. |
| Stay-on | Minutes without motion before the TV is switched off. |
| Pause | A snooze: until its end time (`input_datetime.fresco_paused_until`) motion does not wake the TV or start art. `binary_sensor.fresco_art_paused` says whether one is running. |
| Resume | Starting art again after a hand power-on, if art was running at the last shutdown. |
| Logbook | The Debug tab's 3-hour "What happened" list: the place that says why art did not start. |
| Trace | Per-run detail in Settings > Automations & Scenes, "Traces". |

**Cheat sheet**

| Setting | Where | Default | Effect |
| --- | --- | --- | --- |
| Automation (master switch) | Control | off until you switch it on | Gates wake, off timer, lux backlight, restore, resume |
| Art method | Control | Gallery app | Which app shows the art |
| Backlight now | Control, Light and backlight | none | Sets the TV's picture backlight at once |
| Resume Gallery when TV turns on | Control | on | Art returns after a hand power-on |
| Stays on after room clears | Control | 15 min | Minutes of no motion before sleep |
| Pause art now / Resume art now | Control | n/a | Start or end a pause; Pause art now also sleeps the TV if art or home is showing |
| Pause length (hours) | Control | 2 | Length of a pause (0.5 to 12) |
| Pause art when I turn the TV off by hand | Control | on | A hand switch-off starts a pause |
| HDMI 1, 2, 3: motion may take over | Control | off | Whether motion replaces that input when the TV is already on it |
| AV / Live TV: motion may take over | Control | on | Same, for AV, antenna and unread inputs |
| An app in front: motion may take over | Control | off | Same, for apps |
| Show tips | Control, Light and backlight, Status, Debug | off | Shows the tips cards (the notes behind the short card names) |
| Backlight control DISABLED | Light and backlight | off | On: never touch the TV's backlight |
| Normal backlight | Light and backlight | 70 | Level outside art; fallback with no light reading |
| Lux low / Lux high | Light and backlight | 10 / 500 lx | Ends of the light-to-backlight curve |
| Min / Max backlight | Light and backlight | 0 / 100 | Levels at the dark / bright end |
| Window 1 enabled, From, To | Quiet windows | on, 23:00 to 07:00 | Motion cannot turn the TV on |
| Window 2 enabled, From, To | Quiet windows | off, 13:00 to 15:00 | Same |
| Sensor alerts (notifications) | Status | on | Silences or enables alerts |
| Battery low below / critical below | Status | 20 % / 10 % | Alert thresholds |
| Silent after (hours) | Status | 6 | No-report limit |
| Device settings | Status | built-in (onn Fresco) | App ids and ADB commands for a different TV |
| Load defaults | Status (Maintenance), Debug | n/a | Overwrites the settings above and more (section 3) |
