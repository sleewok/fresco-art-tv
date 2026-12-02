# Fresco backlight: what the logs show (2026-12-01)

Measured over adb with `logcat -b all` while moving the Gallery app's Backlight slider (Menu key during the slideshow; 0-100, 1 per Left/Right press).

## The slider's path
`com.mk.tv.gallery` (app) -> `com.mk.tv.systemserver` (vendor service; logs `Method Name : setBackLight`, `args[0]: N`) -> `tvservice` `PQControl::setBackLight` -> `RHAL_Panel_setPwmDutyCycle`.

| Slider | PWM `halVal` |
| ---: | ---: |
| 0 | 50 |
| 1 | 50 |
| 2-3 | 51 |
| 4-5 | 52 |
| 6-7 | 53 |
| 8 | 54 |
| 9-10 | 55 |

Full measured curve (slider -> `halVal`, out of 255): 20 -> 61, 30 -> 76, 40 -> 102, 50 -> 128, 60 -> 155, 70 -> 182, 80 -> 207, 90 -> 231, **100 -> 255**. Slider 0 is the floor (50/255, about 20% output), flat to about slider 1 and shallow to about 20. Above about 40 it is close to the percentage of full output.

**Confirmed by the user:** this slider is the control that matters. It overrides the Android system brightness while the Gallery app is running.

## Android brightness is a separate path
- Moving the slider changed none of `settings list system/global/secure`, and nothing in `dumpsys display`. It does not go through Android brightness.
- `settings put system screen_brightness 30` made `DisplayPowerController2` log a manual brightness of 0.114. It produced **no** `PQControl` or PWM log lines at all (125 log lines total, none from the panel path).
- So the two controls are independent in software. Whether the Android value also dims the panel through some other, unlogged path is **not proven**: it needs a visual check (set 30 while watching the TV).

## Open
- A way to set the slider value without key presses (a binder call into `com.mk.tv.systemserver` or the `vendor.rtk.tv.IAidlRtkTvService` HAL) is unknown. `com.mk.tv.systemserver` exports no backlight receiver, service or provider. Guessing `service call` transaction codes could misconfigure the display, so don't.
- Whether the slider value persists across relaunching Gallery is untested.
- Key-press method, **tested over adb on this TV**: Menu, Up x4 (top row), Down x2 (Backlight; rows are Playback Modes, Frame, Backlight, Background Music, ...), Left x100 (to 0), Right x N. Run as `nohup sh -c '...' >/dev/null 2>&1 &` so the command returns in 0.2 s. Verified from the logs: N=35 ended at slider 35, then the same command with N=0 ended at 0. The whole sequence takes about 4-7 s. The slideshow must be in the foreground, and BACK must not be pressed (it ends the slideshow); let the overlay time out. This is what `script.fresco_apply_brightness` sends.
## Reading the current value (2026-12-02)
- **Gallery logs every slider value it applies,** including the stored value it re-applies at each slideshow start: `D/SystemMethod(<gallery pid>): …setBackLight:N called`. `logcat -d -b main -s SystemMethod:D` is enough to read it.
- **The TV's own picture backlight is never logged here.** It shows up only as `PQControl … input=70`, so reading `SystemMethod` gives the Gallery slider value.
- **The backlight script uses this to press only the difference.** If the slider is already at the target, it presses nothing at all.

## Running it from Home Assistant (verified 2026-12-01/02)
- **HA's Android Debug Bridge integration kills a plain `nohup … &` child when its ADB session closes.** Four launch styles were tested through `androidtv.adb_command`, each writing a marker file. Only the double fork `( nohup sh -c '…' >/dev/null 2>&1 </dev/null & ); sleep 1` survived. `setsid` and `setsid -f` did not.
- **Foreground commands are cut off at about 10 s**, which is too short for the full key sequence.
- **Verified from HA with the double fork:**
  - the slider reaches the scheduled level (35 in block 6);
  - two queued runs (rain 30, then clear 35) ran strictly one after the other and ended at 35;
  - with Gallery's art page in front instead of the slideshow, the on-TV check sent no keys at all.
- **Leaving the slideshow hands the backlight back to the TV's own picture setting.** The log showed `input=70, halVal=18` when BACK left the slideshow. The Gallery slider only applies while the slideshow runs, and each new slideshow start re-applies the slider's stored value.
- **The slider value survives a Gallery relaunch and a TV reboot.** After a reboot and a fresh start, the next run started from 35.
