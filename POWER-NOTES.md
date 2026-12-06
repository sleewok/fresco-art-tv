# Power-off / wake notes (2026-12-06)

Investigation plus live WoL test (user authorised) and the resulting change (CHANGES.md row 28).

## What the HA recorder shows (2026-12-01 to 12-06)
- Remote entity `media_player.your_tv_remote_player`, 851 state changes. When the TV was dark (not `on`) it flapped `off` <-> `unavailable`, with the ADB entity and the Cast entity flapping in lockstep (all three lose the network together). So the TV is not powered down: its network comes and goes.
- Two regimes. Until about 12-03 14:00 the dark TV was `unavailable` only 3-30 % of the time (overnight 3 %). From 12-03 14:49 it was `unavailable` 55-82 % of the time, 100 % for 13.5 h on 12-05 20:15 to 12-06 09:41 (ended by the physical remote, TV log says cold boot, powerkey).
- motion_on, state of the Remote entity at the trigger: from `off` 28 of 29 woke (0-3 s, one 15 s). From `unavailable` only 3 of 27 woke (the ones that landed in a short reachable window); 24 failed (10 in a row on 12-03 14:59-16:13, 10 in a row on 12-05 20:21-22:17).
- After a motion_off sleep (ADB key 223) the TV is `off` for ~1-3 s then `unavailable` within ~20-25 s (e.g. 12-03 14:06:02 off, 14:06:26 unavailable; then reachable windows of ~60-70 s every ~2 min).
- Cause of the regime change is unknown (no HA or TV setting change is logged); the user's "keep network connection when powered off" setting may have been changed around then.

## What the TV does in standby (read over adb, TV awake)
- The TV is on **Wi-Fi only**. wlan0 MAC `<TV_WIFI_MAC>` (Realtek RTL88x2EU USB adapter, driver 88x2eu, 5 GHz, SSID <SSID>, IP <TV_IP> reserved). eth0 `<TV_ETH_MAC>` has no carrier.
- Realtek power service (`dumpsys com.realtek.power.ILowPower/default`): "Auto Low Power Mode", **Low Power Timeout (S1 to S2): 120 s**. After SLEEP the TV sits in S1 (network up) for about 2 minutes, then drops to S2 (suspended). This matches the ~25 s to 3 min `unavailable` delays and the repeating 2-minute reachable windows.
- `dumpsys com.realtek.power.IEnergyMode/default` ("Energy Mode"): standby wake ports TCP **8008** (Cast), **8010**, **6465** (local, flags 0x2) and remote 5228 (Google push); `WOL: flags=29`, `WOW: flags=29`.
- The Wi-Fi driver has WoWLAN patterns installed (`/proc/net/rtl88x2eu/wlan0/wow_pattern_info`, 10 patterns): magic-packet patterns for the wlan MAC (idx 0, 1) and the eth MAC (idx 2-5), and TCP-destination-port patterns for 6465, 5228, 8010, 8008 (idx 6-9). `wow_enable` reads "disable" while the TV is awake; the power service arms it at suspend. `wowlan_last_wake_reason` (readable over adb, currently 0x0) will say what woke it after a test. Wired WoL (`/sys/etn/wol_enable`) is disabled, irrelevant here.
- So S2 is a **WoWLAN standby**, not a dead TV: a Wake-on-LAN magic packet to the Wi-Fi MAC and a TCP connect to 8008 / 8010 / 6465 should wake it. Ports 5555 (adb), 6466 / 6467 (Remote) and 8009 are NOT wake ports: Remote and ADB in S2 cannot wake it, which is exactly the observed failure.
- HDMI-CEC: `mIsCecAvailable=false`, TV is the CEC root with nothing attached; HA has no CEC path. Not usable.
- Other settings seen: `low_power_standby_enabled=1` (Android 14 Low Power Standby, `mIsActive=false` while awake, allowlist includes the Cast uid), `hdmi_control_auto_device_off_enabled=1`, `sleep_timeout=3600000`, `screen_off_timeout=600000`, `wifi_sleep_policy=2`, `wifi_wakeup_enabled=0`. No Android-level "quick start" key found. `persist.sys.boot.reason.history` shows `shutdown,userrequested` and `ro.boot.bootreason=cold,powerkey` for the last boot.
- HA has no `wake_on_lan`, `rest_command` or `shell_command` loaded; it does have androidtv adb_command.

## Live measurements (13:18-13:38, user said "Sleep it now", YouTube was in front, room occupied)
All times are PC or HA clock times on 2026-12-06. TV was put to sleep with ADB keyevent 223 four times in all (13:18:34, 13:28:02, 13:34:56, plus the test below).
1. **Sleep, 13:18:34 (key 223):** Remote entity `off` at +5 s (13:18:39), ping and ports 5555/6466/8008/8009 gone by about +16 s (13:18:50), Remote `unavailable` at +26 s (13:19:00), ADB entity `unavailable` at +21 s. HA clients had already been flapping before the key (the PC probe also saw single-packet losses while the TV was awake).
2. **Standby cycle:** the suspended TV is NOT stably unreachable. With no traffic from us it wakes its network about every 100-120 s for exactly ~60 s (RTC wake: `Energy Mode RTC enabled=1`; PC saw 5555 up 13:30:04-13:31:04 after the 13:28:02 sleep, again 13:36:22-13:37:23). That is why the recorder shows the Remote flapping `off`/`unavailable` and why motion wakes sometimes work. Android stays `Asleep` through these windows.
3. **Wake on LAN from the gap, PC sender (scripts/measure-wake.ps1, broadcast + unicast, UDP 9):** sent 13:22:00 (24 s into a gap) and 13:23:28 (25 s into a gap, natural gaps are ~100 s): ports 5555/6466/8008/8009 all open **1.4 s** after the packet, both times. `wowlan_last_wake_reason` read 0x21 afterwards (0x0 before sleep). Android stayed `Asleep` after the packet in the first run (mWakefulness=Asleep at 13:22:10): the packet brings the network up, nothing more. (Ping was not recorded in these runs.)
4. **Full chain through HA (13:31:32, 26 s into a gap):** HA `wake_on_lan.send_magic_packet` at 13:31:31.99; PC saw 5555 up at 13:31:35.2 (+3.2 s); HA Remote entity `off` at 13:31:37.6 (+5.6 s); `media_player.turn_on` (Remote) sent immediately; Remote entity `on` with app_id `com.google.android.apps.tv.dreamx` (screensaver) at 13:31:39.5 (**+7.5 s from the packet**); TV Awake, then home screen. The ADB entity was still `unavailable` in HA for that whole time (the ADB integration reconnects slowly), so the ADB 224 call did nothing: the Remote power-on alone woke the TV. Wake therefore must not depend on ADB.
5. **Real automation path after the change (13:37:50, TV already in a network window so the WoL script returned at once):** motion_on triggered from the Debug route: TV `on` +0.8 s, art (screensaver) on at +8 s.
6. **Not run:** the TCP 8008/8010/6465 fallback (WoL worked), key 26 vs 223, `cmd display power-off`.
7. The TV was left on, on art/screensaver, after the 13:37:50 test. At 13:25:19 an unrelated real motion event had already woken it once through the automation (before WoL existed): from an `off` window.

## Outcome
WoL works and is implemented: see "Live measurements" and CHANGES.md row 28. Sleep stays ADB 223. Remaining recommendation text below is the original proposal.

## Recommendation (to be confirmed by the tests above)
- **Power off: keep ADB SLEEP (223).** It is the only method that gives the deep-standby power saving, and S2 is wake-armed, so deep standby is not the problem; the wake path is. If tests show WoL does not wake S2, fall back to `cmd display power-off 0` (screen off, TV stays reachable) at the cost of idle power.
- **Wake: Wake-on-LAN magic packet to <TV_WIFI_MAC> (broadcast <BROADCAST_ADDR>, port 9), sent first and repeated about every 5 s until the Remote entity is `on` or ADB answers; then the existing Remote turn_on plus ADB 224.** Fallback: TCP connect to 8008.

## Proposed HA changes (not made)
1. Add the Wake on LAN integration (UI, no restart) or `wake_on_lan:` in the package plus a restart; MAC `<TV_WIFI_MAC>`, broadcast <BROADCAST_ADDR>.
2. In `fresco_motion_on` (and any wake script), before the Remote turn_on: if `media_player.your_tv_remote_player` is `unavailable` or `off`, call `wake_on_lan.send_magic_packet` (mac, broadcast_address <BROADCAST_ADDR>), then wait for the Remote entity `on` (up to ~15 s), resending every 5 s; then the existing Remote power-on plus `input keyevent 224`.
3. Lengthen the wake wait (today 45 s) only if measured resume time from S2 needs it.
4. Optionally add a Debug-tab button for the WoL send.

> **Status (6 Dec, later):** the Wake-on-LAN wake described here was deployed briefly and then REVERTED at the user's request after the TV developed a panel fault that appeared after waking from sleep. Cause unknown. The package does not use WoL; the app keeps the TV in a higher power state instead. Keep this file as research only.

## Result: Energy mode "Increased" keeps the TV reachable (6 Dec 2026, 14:27 to 14:34)
The user set Settings > Power > Energy mode from Optimized to **Increased** ("always connected"). One sleep and wake cycle, no Wake-on-LAN:
- Settings read with Increased already on: `dumpsys com.realtek.power.IEnergyMode/default` showed Stay awake enabled=1, Force suspend enabled=0, RTC enabled=1; ILowPower "Low Power Mode: disabled", S1 to S2 timeout 120 s. (The Optimized values were not recorded this way, so which of these changed is not known.)
- ADB key 223 at 14:27:07: `mWakefulness=Asleep`, `mCurrentFocus=null` (screen off).
- Probe every ~1.2 s from the PC for 161 s, then again for 254 s: ping, ADB 5555, Remote 6466 and Cast 8009 were up the whole time (7+ minutes, no drop; under Optimized they dropped by +16 s and the Remote went unavailable at +26 s).
- ADB key 224 at about 14:34: `Awake` after 0.4 s, launcher in front.
- Conclusion: with Increased, the sleep key (223) is a safe "off" and the Remote power-on plus key 224 wakes it. Wake-on-LAN is not needed.
- Not tested: overnight, the HA Remote entity's state while asleep, power draw, key 26 against 223, and a real motion event through the automation.
- Reminder: the TV showed a panel fault (vertical bars, flicker) on 6 Dec soon after repeated sleep and wake cycles with the Optimized mode and WoL packets. Cause unknown. Keep sleep and wake tests to a minimum.