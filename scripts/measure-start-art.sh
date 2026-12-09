#!/system/bin/sh
# Times the Gallery start-art steps exactly as HA's script.fresco_start_art sends them
# (2026-12-09 version), from the home screen to the slideshow, on the TV itself.
# Usage: adb push measure-start-art.sh /data/local/tmp/ && adb shell sh /data/local/tmp/measure-start-art.sh [settle_s] [takeover]
# Without "takeover" it presses HOME first and starts from the home screen (resume style stops on
# any other app). With "takeover" it starts from whatever is in front, as motion-on does: another
# app gets Gallery launched over it, an HDMI / AV input (com.realtek.tv) gets HOME first.
SETTLE=${1:-0.5}
TAKEOVER=$2
GP=com.mk.tv.gallery
up(){ cut -d' ' -f1 /proc/uptime; }
T(){ dumpsys activity activities | grep -m1 topResumedActivity; }
after(){ E=$(($(date +%s)+6)); while [ $(date +%s) -lt $E ]; do sleep 0.3; R=$(T);
  case "$R" in "$B"|*SplashActivity*) ;; *) break;; esac; done; sleep $SETTLE; T; }
[ "$TAKEOVER" = takeover ] || { input keyevent 3; sleep 3; }
S0=$(up); R=$(T); n=0; echo "start $S0 (settle $SETTLE s${TAKEOVER:+, takeover}) in front: ${R##* u0 }"
while [ $n -lt 8 ]; do n=$((n+1))
  case "$R" in
    *ImagePlayActivity*) break;;
    *"$GP/.ui.artist."*|*"$GP/.ui.main.MainActivity"*) B=$(T); input keyevent 23; R=$(after); what=enter;;
    *"$GP/"*) B=$(T); R=$(after); what=wait;;
    *launcher*) B=$(T); am start -n $GP/.ui.main.SplashActivity >/dev/null; R=$(after); what=launch;;
    *com.realtek.tv/*) [ "$TAKEOVER" = takeover ] || { echo "stopped on: $R"; exit 1; }; B=$(T); input keyevent 3; R=$(after); what=home;;
    *) [ "$TAKEOVER" = takeover ] || { echo "stopped on: $R"; exit 1; }
       B=$(T); am start -n $GP/.ui.main.SplashActivity >/dev/null; R=$(after); what=launch_over;;
  esac
  echo "round $n $what  +$(echo "$(up) $S0" | awk '{printf "%.1f", $1-$2}')s  ${R##* u0 }"
done
echo "slideshow +$(echo "$(up) $S0" | awk '{printf "%.1f", $1-$2}')s"
n=0; while [ $n -lt 12 ]; do n=$((n+1));
  L=$(logcat -d -v epoch -s ShutOff:* | tail -n 20 | grep PROMPT_ | tail -n 1);
  case "$L" in *PROMPT_SHOW*) set -- $L; S=${1%%.*};
  if [ $(( $(date +%s) - S )) -lt 60 ]; then sleep 0.7; input keyevent 23; echo fresco_prompt_yes; break; fi;; esac;
  sleep 0.3; done
echo "prompt done +$(echo "$(up) $S0" | awk '{printf "%.1f", $1-$2}')s"
sleep 2; echo "now: $(T)"; logcat -d -v epoch -s ShutOff:* | tail -n 4
