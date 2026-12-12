# Usage reference

Lookup tables that back [USAGE.md](USAGE.md): the Debug tab button by button, what each sensor state means, what each automation needs, and the logbook messages. Sources: `homeassistant/packages/fresco_art.yaml` and `homeassistant/dashboard_fresco.yaml`.

## Sensor states

| Entity | State | Meaning |
| --- | --- | --- |
| `sensor.fresco_current_input` | `Off` | The Remote entity is `off`, `unavailable` or `unknown` |
| | `Home` | The foreground app is in the home screen ids (checked before `Art`) |
| | `Art` | The foreground app is in the art app ids |
| | `HDMI 1`, `HDMI 2`, `HDMI 3` | The TV app (`com.realtek.tv`) is in front and the last-read input is HDMI1, HDMI2 or HDMI3 (case and spaces ignored) |
| | `AV / Live TV` | The TV app is in front and the input is anything else: AV, antenna, HDMI 4 |
| | `Unknown input` | The TV app is in front but the input was never read or reads empty / `null` / `unknown` |
| | `App` | Any other app |
| | `Not known` | The TV is on but reports no app id |
| `sensor.fresco_current_input` attribute `takeover` | `yes` / `no` | For an input or an app: is the matching "motion may take over" switch on. Unknown input and AV / Live TV use the AV / Live TV switch. |
| | `not needed` | For Off, Home, Art and Not known |
| attributes `app_id`, `source` | | The Remote's `app_id`, and the last `current_source` read from the TV (only meaningful while the TV app is in front) |
| `sensor.fresco_health_status` | `OK`, `Offline`, `Silent`, `Battery low`, `Battery critical` | See USAGE.md section 4. Attributes `hours_since_report` and `battery` ("n/a" when unreadable). |
| `binary_sensor.fresco_health_ok` | on / off | On when the health status is `OK` |
| `binary_sensor.fresco_auto_on_allowed_now` | on / off | Off while an enabled quiet window is running |
| `binary_sensor.fresco_showing_art` | on / off | On when the Remote's `app_id` is in the art app ids. An empty list or a missing app id is never art. With Gallery, all of Gallery's screens count, not only the slideshow. |
| `binary_sensor.fresco_art_paused` | on / off | On while `input_datetime.fresco_paused_until` is a time in the future; an unset, unknown, unavailable or past value is off. Re-checks every minute, so it can show "paused" up to a minute after the end time; it is for the dashboard (Motion On reads the helper directly). Attribute `until`: the end time as HH:MM while paused, else empty. |
| `input_datetime.fresco_paused_until` | date and time | End of the current pause. A cleared pause holds a time in the past (an input_datetime cannot be emptied) |
| `input_datetime.fresco_last_auto_off` | date and time | Internal: when the package last sent the TV to sleep (off timer, Pause art now, Debug Sleep TV). An off within 45 s of it is not "by hand" |
| `input_number.fresco_pause_hours` | 0.5 to 12 | Length of a pause; Load defaults sets 2 |
| `input_boolean.fresco_pause_on_manual_off` | on / off | A TV switched off by hand starts a pause; Load defaults sets on |
| `input_boolean.fresco_show_tips` | on / off | Dashboard only: shows the tips cards (the notes behind the short card names) on Control, Light and backlight, Status and Debug. Nothing else reads it; Load defaults never changes it; no initial value, so it keeps its state across restarts |
| `binary_sensor.fresco_off_eligible` | on / off | Art showing, or the home screen in front. The off timer needs this. (Not on the dashboard.) |
| `sensor.fresco_lux_smoothed` | lx, or `unavailable` | Running average of the raw lux; `unavailable` when the light sensor gives no number |
| `sensor.fresco_backlight_level` | 0 to 100 | Target level (log curve, rounded to 5, plus the learned keyframe corrections, rounded to 1, when there are keyframes); the normal backlight when the smoothed lux is unavailable |
| `input_boolean.fresco_learning_enabled` | on / off | Learning mode: record manual backlight changes as keyframes. Off after 2 h and at HA start |
| `input_text.fresco_learned_keyframes` | `lux:level;...` | The saved keyframes, sorted by lux, at most 20 |
| `sensor.fresco_backlight_curve` | number of keyframes | Chart data only: attributes `curve` (41 points from 1 to 100000 lx: lux, plain level, learned level), `points`, `now` |
| `input_text.fresco_learned_keyframes_prev` | `=` + the same | One-level undo snapshot. Internal |
| `input_text.fresco_learn_last` / `fresco_learn_status` | text | Last learning action (kept across restarts) / what the 5-minute check is doing |
| `input_number.fresco_last_set_backlight` | -1 to 100 | The level HA last wrote and the helper confirmed; learning compares the TV with this. -1 = unknown. Internal |
| `input_boolean.fresco_backlight_overridden` | on / off | The TV's backlight is at an art level and has not been put back |
| `input_boolean.fresco_resume_pending` | on / off | Art was in front at the last shutdown and no resume has happened since |
| `input_text.fresco_input_source` | text | Last `current_source` read (HDMI1, HDMI2, HDMI3, AV ...). Internal. |

## What each automation needs

| Automation (entity id) | Runs when | Needs |
| --- | --- | --- |
| `automation.fresco_motion_on` | Motion sensor changes to `on` (not from `unavailable` / `unknown`) | Master on; auto-on allowed; TV off, or on an input / app whose takeover switch is on. Then, as its first action and again right before art starts, art not paused (a paused run writes one logbook line and stops) |
| `automation.fresco_off_after_stay_on_time` | Every minute | Master on; motion not `on` for at least the stay-on time; TV not off / unavailable / unknown; art or home screen in front. Stamps `fresco_last_auto_off` before it sleeps the TV |
| `automation.fresco_apply_scheduled_backlight` | `sensor.fresco_backlight_level` changes (not to or from unavailable) | Master on; backlight control not disabled; TV `on`. Waits 10 s, then the script acts only while the slideshow or screensaver is in front. (The id keeps an older name.) |
| `automation.fresco_restore_normal_backlight_after_art` | Foreground app changes, or TV turns `on`, and stays so for 20 s | Master on; "Backlight is at an art level" on; backlight control not disabled. The script then needs: art not starting, no motion-on or resume running, TV on, art not in front |
| `automation.fresco_set_manual_backlight` | The "Backlight now" slider moves | Backlight control not disabled; the Read script not running. Not gated on the master switch. |
| `automation.fresco_learning_poll` | Every 5 minutes | Learning switch on. The script `fresco_learn_check` then needs: master on, backlight control not disabled, art level set by HA, TV on, art in front, no start / set / read / motion / lux-apply running, HA's last set more than 45 s ago |
| `automation.fresco_learning_switch` | Learning switch on / off, on for 2 h, HA start | Writes the status line; turns learning off after 2 h and at HA start |
| `automation.fresco_remember_gallery_at_shutdown` | TV goes from on to off / unavailable | none (bookkeeping, runs with the master off) |
| `automation.fresco_resume_gallery_on_power_on` | The Remote entity changes state | Master on; a real power-on (from off with the recorded shutdown more than 6 s old, or from unavailable for more than 2 minutes); resume on; resume pending; no motion-on or start in progress |
| `automation.fresco_pause_after_manual_off` | The Remote entity changes to `off` (not to `unavailable`) | "Pause when I turn the TV off by hand" on; the TV was not `off` / `unavailable` / `unknown` before; no package sleep stamped in the last 45 s; then it waits 15 s and the TV must still be `off` (a short off / on blip starts no pause). Not gated on the master switch; never acts on the TV |
| `automation.fresco_end_pause_on_power_on` | The Remote entity changes state | Art paused; the same real power-on as resume (from off with the recorded shutdown more than 6 s old, or from unavailable for more than 2 minutes); no motion-on or start in progress. Not gated on the master switch |
| `automation.fresco_read_tv_input` | App id changes, and every minute | Only while the TV app is in front. Read-only. Not gated on the master switch. |
| `automation.fresco_sensor_health_alert` | Light or motion unavailable 10 min; status turns Silent / Battery low / Battery critical; every 5 min | Alerts switch on |
| `automation.fresco_sensor_health_recovery` | Status or battery changes; every 5 min | none |

## Debug tab, button by button

Every button acts on the real TV unless noted. "Asks" means a confirmation dialog. The short names carry no warnings: switch on "Show tips" (near the top of the tab) for a tips card at the end of each section, which repeats what the brackets in the names used to say (for example that Sleep TV turns the TV off).

| Label | What it does | Asks |
| --- | --- | --- |
| Show what is in front now | Asks the TV (ADB) which screen is in front and writes it, with the time, to "Screen in front". Read-only. | no |
| Read backlight from TV | Same as on Control: copies the TV's backlight into the slider | no |
| Read TV input | Reads `current_source` and stores it | no |
| Start art (takeover off) | Resume-style start: acts only from the home screen or a Gallery screen | no |
| Start art (takeover ON) | Motion-style start: replaces the app in front | yes |
| Apply lux-driven backlight | Acts only while art is in front: sends "Target backlight" to the TV if art is in front | no |
| Test level + Set TV backlight to the test level | Sends the test level to the TV whatever is in front and marks it as away from normal | yes |
| Restore normal backlight | Puts the normal level back if the conditions hold | no |
| Check the TV for a manual backlight change | One learning check now (same as the 5-minute one; stops silently unless every learning condition holds) | no |
| Load defaults | Overwrites your settings. See USAGE.md section 3 | yes |
| Motion on: Run (conditions apply) | Runs the automation; if its checks pass it wakes the TV and starts art | yes |
| Motion on: Force (skip conditions) | Skips the checks: wakes the TV and replaces what is in front | yes |
| Off after stay-on time: Run | If its checks pass, the TV goes to sleep now. No Force button on purpose | yes |
| Apply lux-driven backlight: Run / Force | Force skips the master-switch check | Force asks |
| Restore normal backlight after art: Run / Force | Force skips the master and flag checks | Force asks |
| Learning poll: Run | Runs the 5-minute poll once; stops at its condition unless learning is on | no |
| Set manual backlight: Run, and "Backlight now" | Moving the slider really sets the TV. Run normally stops at its condition (it needs the slider's new value); move the slider to test | no |
| Remember Gallery at shutdown: Run | Normally stops at its condition. No Force (it would overwrite the shutdown time) | no |
| Read TV input: Run | Runs the read-only read | no |
| Resume Gallery on power-on: Run / Force | Force clears the pending flag and starts art (only from the home screen or Gallery) | Force asks |
| Wake TV | Turns the TV on: the wake command (default ADB key 224) | yes |
| Sleep TV | Turns the TV OFF: the sleep command (default ADB key 223), the key the timer uses | yes |
| HOME key, BACK key | One key through the Android TV Remote | no |
| Open Gallery | Leaves the current app: launches Gallery's first screen over ADB | no |
| Send TEST alert | Pushes to your phone: one labelled test through the real alert path; records nothing | yes |
| Sensor health alert: Run | If a real problem is open and due, sends a real alert | yes |
| Sensor health recovery: Run | If an alert has cleared, sends the "is back" message | yes |

The Pause art controls are on the Control tab, not the Debug tab: `script.fresco_pause_art` and `script.fresco_resume_art_now` have their own tiles there, and the two pause automations have no Run or Force buttons. Their logbook lines do show in "What happened" on the Debug tab, and their traces are in Settings > Automations & Scenes > Traces.

The "Live state" panel lists the TV, its `app_id`, the detected input, motion, light, flags and the sensor health, then every script ("On" = running) and every automation ("On" = enabled) with its last-triggered time. The logbook "What happened (last 3 hours)" and Settings > Automations & Scenes > Traces show what a press caused and why.

## Logbook messages

These are written under "Fresco" (the package's own entries) and show in the Debug logbook.

| Message starts | Meaning and what to check |
| --- | --- |
| `Start art: ADB is unavailable, so the TV was not touched` | The ADB integration is not connected |
| `Start art (screensaver): the home screen is not in front, so BACK was not sent` | BACK is only sent from the home screen. Check the home screen ids |
| `Start art (screensaver): three BACK presses did not start it` | The screensaver did not appear; check the TV's screensaver setting |
| `Start art (Gallery, resume style` / `takeover): no slideshow, stopped` | The slideshow was never reached; the message ends with what was in front |
| `Start art (custom app): no launch command is set` | Fill in the Custom art app launch command |
| `Start art (custom app, resume style): the home screen is not in front` | A resume-style custom start only acts from the home screen |
| `Start art (custom app): the launch command ran but the Remote entity did not report an art app id within 20 s` | Add the app's package to the art app ids, or fix the command |
| `Motion on: art was paused while this ran (until ...), so art was not started` | A pause started while Motion On was waking the TV; the TV may have been woken |
| `Motion on: art is paused until ..., so nothing was done` | Art is paused: press Resume art now on the Control tab, or wait for the end time |
| `Pause: art paused until ..., TV turned off` / `TV left on (an app is in front)` / `TV was already off` | Pause art now ran. The TV is only turned off when art or the home screen was in front and it was on |
| `Pause: TV turned off by hand, art paused until ...` | The TV went off and the package did not do it (no stamp in the last 45 s). Switch "Pause art when I turn the TV off by hand" off to stop this |
| `Pause: ended by hand, motion works again` / `Pause: resume pressed, but no pause was running` | Resume art now |
| `Pause: the TV was switched on by hand, so the pause is over` | End Pause On Power-On |
| `Motion on: the TV did not wake after two attempts (45 s)` | Wake failed; see the power-mode notes in USAGE.md section 6 |
| `Motion on: the TV is on ... so it was left alone` | The takeover switch for that input is off, or the TV was on home or art |
| `Resume: the TV is on ..., not the home screen or Gallery, so art was not resumed` | Resume never acts over an app or an input |
| `Backlight helper did not confirm level ...` | The backlight command on the TV gave no number; on a non-Realtek TV switch backlight control off |
