# Power-off / wake notes (2026-12-06)

Investigation only: the automation was not changed. Live sleep/wake tests were NOT run, see "Not yet measured".

## What the HA recorder shows (2026-12-01 to 12-06)
- Remote entity `media_player.family_room`, 851 state changes. When the TV was dark (not `on`) it flapped `off` <-> `unavailable`, with the ADB entity and the Cast entity flapping in lockstep (all three lose the network together). So the TV is not powered down: its network comes and goes.
- Two regimes. Until about 12-03 14:00 the dark TV was `unavailable` only 3-30 % of the time (overnight 3 %). From 12-03 14:49 it was `unavailable` 55-82 % of the time, 100 % for 13.5 h on 12-05 20:15 to 12-06 09:41 (ended by the physical remote, TV log says cold boot, powerkey).
- motion_on, state of the Remote entity at the trigger: from `off` 28 of 29 woke (0-3 s, one 15 s). From `unavailable` only 3 of 27 woke (the ones that landed in a short reachable window); 24 failed (10 in a row on 12-03 14:59-16:13, 10 in a row on 12-05 20:21-22:17).
- After a motion_off sleep (ADB key 223) the TV is `off` for ~1-3 s then `unavailable` within ~20-25 s (e.g. 12-03 14:06:02 off, 14:06:26 unavailable; then reachable windows of ~60-70 s every ~2 min).
- Cause of the regime change is unknown (no HA or TV setting change is logged); the user's "keep network connection when powered off" setting may have been changed around then.

## What the TV does in standby (read over adb, TV awake)
- The TV is on **Wi-Fi only**. wlan0 MAC `7c:01:3e:a8:a5:3e` (Realtek RTL88x2EU USB adapter, driver 88x2eu, 5 GHz, SSID n00bs, IP 192.168.0.133 reserved). eth0 `98:7a:9b:75:da:20` has no carrier.
- Realtek power service (`dumpsys com.realtek.power.ILowPower/default`): "Auto Low Power Mode", **Low Power Timeout (S1 to S2): 120 s**. After SLEEP the TV sits in S1 (network up) for about 2 minutes, then drops to S2 (suspended). This matches the ~25 s to 3 min `unavailable` delays and the repeating 2-minute reachable windows.
- `dumpsys com.realtek.power.IEnergyMode/default` ("Energy Mode"): standby wake ports TCP **8008** (Cast), **8010**, **6465** (local, flags 0x2) and remote 5228 (Google push); `WOL: flags=29`, `WOW: flags=29`.
- The Wi-Fi driver has WoWLAN patterns installed (`/proc/net/rtl88x2eu/wlan0/wow_pattern_info`, 10 patterns): magic-packet patterns for the wlan MAC (idx 0, 1) and the eth MAC (idx 2-5), and TCP-destination-port patterns for 6465, 5228, 8010, 8008 (idx 6-9). `wow_enable` reads "disable" while the TV is awake; the power service arms it at suspend. `wowlan_last_wake_reason` (readable over adb, currently 0x0) will say what woke it after a test. Wired WoL (`/sys/etn/wol_enable`) is disabled, irrelevant here.
- So S2 is a **WoWLAN standby**, not a dead TV: a Wake-on-LAN magic packet to the Wi-Fi MAC and a TCP connect to 8008 / 8010 / 6465 should wake it. Ports 5555 (adb), 6466 / 6467 (Remote) and 8009 are NOT wake ports: Remote and ADB in S2 cannot wake it, which is exactly the observed failure.
- HDMI-CEC: `mIsCecAvailable=false`, TV is the CEC root with nothing attached; HA has no CEC path. Not usable.
- Other settings seen: `low_power_standby_enabled=1` (Android 14 Low Power Standby, `mIsActive=false` while awake, allowlist includes the Cast uid), `hdmi_control_auto_device_off_enabled=1`, `sleep_timeout=3600000`, `screen_off_timeout=600000`, `wifi_sleep_policy=2`, `wifi_wakeup_enabled=0`. No Android-level "quick start" key found. `persist.sys.boot.reason.history` shows `shutdown,userrequested` and `ro.boot.bootreason=cold,powerkey` for the last boot.
- HA has no `wake_on_lan`, `rest_command` or `shell_command` loaded; it does have androidtv adb_command.

## Not yet measured (TV was in use)
At 13:02 the TV was playing YouTube on Sunday with motion `on` since 12:32, so no sleep test was run. A passive logger is running instead: `scripts/standby-probe.ps1` (ping plus ports 5555 / 6466 / 6467 / 8008 / 8009 every 2 s, to a CSV) started 13:04, 6 h, so the next natural sleep will show when each port drops. Still to measure when the room is empty:
1. SLEEP (223) then probe: time to ping loss / each port loss (expect ping and ports survive ~120 s, then drop).
2. Once in S2 (after >3 min): `scripts/send-wol.ps1` (broadcast, then unicast if needed) and time to ping, 5555, Remote `on`, launcher; read `wowlan_last_wake_reason`.
3. Same from S2 with a TCP connect to 8008 (`Test-NetConnection 192.168.0.133 -Port 8008`) as the fallback.
4. Optional S1-avoidance: `cmd display power-off 0` / `power-on 0` (screen off, SoC awake, ADB stays up) and key 26 vs 223.

## Recommendation (to be confirmed by the tests above)
- **Power off: keep ADB SLEEP (223).** It is the only method that gives the deep-standby power saving, and S2 is wake-armed, so deep standby is not the problem; the wake path is. If tests show WoL does not wake S2, fall back to `cmd display power-off 0` (screen off, TV stays reachable) at the cost of idle power.
- **Wake: Wake-on-LAN magic packet to 7c:01:3e:a8:a5:3e (broadcast 192.168.0.255, port 9), sent first and repeated about every 5 s until the Remote entity is `on` or ADB answers; then the existing Remote turn_on plus ADB 224.** Fallback: TCP connect to 8008.

## Proposed HA changes (not made)
1. Add the Wake on LAN integration (UI, no restart) or `wake_on_lan:` in the package plus a restart; MAC `7c:01:3e:a8:a5:3e`, broadcast 192.168.0.255.
2. In `fresco_motion_on` (and any wake script), before the Remote turn_on: if `media_player.family_room` is `unavailable` or `off`, call `wake_on_lan.send_magic_packet` (mac, broadcast_address 192.168.0.255), then wait for the Remote entity `on` (up to ~15 s), resending every 5 s; then the existing Remote power-on plus `input keyevent 224`.
3. Lengthen the wake wait (today 45 s) only if measured resume time from S2 needs it.
4. Optionally add a Debug-tab button for the WoL send.
