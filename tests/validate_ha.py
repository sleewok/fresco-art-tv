"""Offline checks for the Fresco HA package: YAML parse, template compile, logic simulation.

Mimics the parts of Home Assistant's template environment the package uses. It is a
simulation, not Home Assistant: it proves syntax and logic, not integration behaviour.
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml
from jinja2.sandbox import ImmutableSandboxedEnvironment

ROOT = Path(sys.argv[1])
PKG = ROOT / "homeassistant" / "packages"
FILES = [PKG / "fresco_art.yaml", ROOT / "homeassistant" / "dashboard_fresco.yaml"]
TZ = timezone(timedelta(hours=-5))  # fixed local offset for the simulation
failures = []


def check(name, got, want):
    ok = got == want
    print(f"  [{'ok' if ok else 'FAIL'}] {name}: got {got!r}" + ("" if ok else f", want {want!r}"))
    if not ok:
        failures.append(name)


# ---------------------------------------------------------------- 1. YAML parse
class UniqueKeyLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        seen = set()
        for k, _ in node.value:
            key = self.construct_object(k, deep=deep)
            if key in seen:
                raise yaml.constructor.ConstructorError(None, None, f"duplicate key {key!r}", k.start_mark)
            seen.add(key)
        return super().construct_mapping(node, deep)


print("1. YAML parse (duplicate keys are errors)")
docs = {}
for f in FILES:
    try:
        docs[f.name] = yaml.load(f.read_text(encoding="utf-8"), Loader=UniqueKeyLoader)
        print(f"  [ok] {f.name}")
    except yaml.YAMLError as e:
        print(f"  [FAIL] {f.name}: {e}")
        failures.append(f"parse {f.name}")
if failures:
    sys.exit(1)

print("  no mapping key parsed as a boolean (on/off/yes/no unquoted)")


def bool_keys(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            if isinstance(k, bool):
                yield f"{path}.{k}"
            yield from bool_keys(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from bool_keys(v, f"{path}[{i}]")


for name, doc in docs.items():
    check(f"boolean keys in {name}", list(bool_keys(doc)), [])

# ---------------------------------------------------------------- 2. compile templates
env = ImmutableSandboxedEnvironment()


def _ha_bool(value, default=False):
    """Home Assistant's `bool` filter: true/false/on/off/yes/no/1/0 and real booleans."""
    if isinstance(value, bool):
        return value
    s = str(value).strip().lower()
    if s in ("true", "on", "yes", "1", "enable"):
        return True
    if s in ("false", "off", "no", "0", "disable", "none", ""):
        return False
    return default


def _is_number(x):
    try:
        float(x)
        return True
    except (TypeError, ValueError):
        return False


env.filters["is_number"] = _is_number  # HA filter
env.filters["regex_match"] = lambda v, pat, ignorecase=False: __import__("re").match(pat, str(v), __import__("re").I if ignorecase else 0) is not None  # HA filter
env.filters["log"] = lambda v, base=2.718281828459045: __import__("math").log(float(v), base)  # HA filter (natural log by default)
env.filters["bool"] = _ha_bool  # HA adds this filter; plain Jinja2 doesn't have it


def walk(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from walk(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from walk(v, f"{path}[{i}]")
    elif isinstance(o, str) and ("{{" in o or "{%" in o):
        yield path, o


print("\n2. Compile every Jinja template")
count = 0
for name in ("fresco_art.yaml",):
    for path, src in walk(docs[name]):
        count += 1
        try:
            env.from_string(src)
        except Exception as e:  # noqa: BLE001
            print(f"  [FAIL] {name}{path}: {e}")
            failures.append(f"compile {path}")
print(f"  compiled {count} templates, {sum(1 for x in failures if x.startswith('compile'))} failed")


# ---------------------------------------------------------------- 3. simulate
class State:
    def __init__(self, state, attributes=None, last_changed=None):
        self.state, self.attributes, self.last_changed = state, attributes or {}, last_changed


class StatesProxy:
    """Supports states('x.y') and states.x.y attribute access."""
    def __init__(self, store):
        self._s = store

    def __call__(self, eid):
        st = self._s.get(eid)
        return st.state if st else "unknown"

    def __getattr__(self, domain):
        # The sandbox probes these markers; answering them would mark the proxy unsafe.
        if domain.startswith("_") or domain in ("unsafe_callable", "alters_data"):
            raise AttributeError(domain)
        s = self._s

        class D:
            def __getattr__(self, obj):
                return s.get(f"{domain}.{obj}")
        return D()


def render(src, store, now, **extra):
    st = StatesProxy(store)
    g = dict(
        states=st,
        state_attr=lambda e, a: (store[e].attributes.get(a) if e in store else None),
        is_state=lambda e, v: st(e) == v,
        now=lambda: now,
        as_datetime=lambda s: datetime.fromisoformat(s),
        as_local=lambda d: d.astimezone(TZ),
        none=None,
    )
    g.update(extra)
    return env.from_string(src).render(**g).strip()


def tmpl(doc, kind, name):
    for group in doc["template"]:
        for ent in group.get(kind, []):
            if ent["name"] == name:
                return ent["state"]
    raise KeyError(name)


def iso(h, m, day=2):
    return datetime(2026, 12, day, h, m, tzinfo=TZ).astimezone(timezone.utc).isoformat()


def at(h, m):
    return datetime(2026, 12, 1, h, m, tzinfo=TZ)


a = docs["fresco_art.yaml"]
ART_RAW = (PKG / "fresco_art.yaml").read_text(encoding="utf-8")
DASH_RAW = (ROOT / "homeassistant" / "dashboard_fresco.yaml").read_text(encoding="utf-8")
LUX = "sensor.sonoff_snzb_03pr2_illuminance"

print("\n3a. Quiet windows: auto-on allowed (window 1 = 23:00-07:00 enabled, window 2 = 13:00-15:00 disabled)")
allowed_t = tmpl(a, "binary_sensor", "Fresco auto-on allowed now")


def qstore(e1="on", s1="23:00:00", n1="07:00:00", e2="off", s2="13:00:00", n2="15:00:00"):
    return {"input_boolean.fresco_quiet1_enabled": State(e1), "input_datetime.fresco_quiet1_start": State(s1),
            "input_datetime.fresco_quiet1_end": State(n1), "input_boolean.fresco_quiet2_enabled": State(e2),
            "input_datetime.fresco_quiet2_start": State(s2), "input_datetime.fresco_quiet2_end": State(n2)}


def allowed(store, h, m):
    return render(allowed_t, store, at(h, m))


# (hour, minute, expected "allowed")
for h, m, want in ((12, 0, "True"), (22, 59, "True"), (23, 0, "False"), (23, 59, "False"), (0, 0, "False"),
                   (2, 0, "False"), (6, 59, "False"), (7, 0, "True"), (7, 1, "True")):
    check(f"window 1 wraps midnight, at {h:02d}:{m:02d}", allowed(qstore(), h, m), want)
for h, m, want in ((12, 59, "True"), (13, 0, "False"), (14, 30, "False"), (15, 0, "True")):
    check(f"window 2 enabled (same day), at {h:02d}:{m:02d}", allowed(qstore(e1="off", e2="on"), h, m), want)
check("both disabled, 02:00", allowed(qstore(e1="off", e2="off"), 2, 0), "True")
check("window 1 disabled, 02:00", allowed(qstore(e1="off"), 2, 0), "True")
check("two windows: 14:00 blocked by window 2", allowed(qstore(e2="on"), 14, 0), "False")
check("two windows: 02:00 blocked by window 1", allowed(qstore(e2="on"), 2, 0), "False")
check("two windows: 10:00 free", allowed(qstore(e2="on"), 10, 0), "True")
check("start == end is empty, at the start time", allowed(qstore(s1="08:00:00", n1="08:00:00"), 8, 0), "True")
check("start == end is empty, an hour later", allowed(qstore(s1="08:00:00", n1="08:00:00"), 9, 0), "True")
for what, bad in (("unset (unknown)", "unknown"), ("unavailable", "unavailable"), ("empty", "")):
    check(f"start {what}, window enabled, 02:00", allowed(qstore(s1=bad), 2, 0), "True")
    check(f"end {what}, window enabled, 02:00", allowed(qstore(n1=bad), 2, 0), "True")
check("enabled boolean unavailable, 02:00", allowed(qstore(e1="unavailable"), 2, 0), "True")
check("helpers missing entirely, 02:00", allowed({}, 2, 0), "True")
check("HH:MM without seconds is read", allowed(qstore(s1="23:00", n1="07:00"), 2, 0), "False")
motion_on = next(x for x in a["automation"] if x["alias"] == "Fresco - Motion On")
check("motion-on requires the allowed sensor to be on", any(isinstance(c, dict) and c.get("entity_id") == "binary_sensor.fresco_auto_on_allowed_now" and c.get("state") == "on"
                                                            for c in motion_on["conditions"]), True)
check("the off automation does not use the quiet-window sensor (windows never turn the TV off)",
      "fresco_auto_on_allowed_now" in yaml.safe_dump(next(x for x in a["automation"] if x["alias"] == "Fresco - Off After Stay-On Time")), False)

print("\n3b. Smoothed lux (trigger-based sensor: this.state * 0.7 + lux * 0.3)")
lt = next(g for g in a["template"] if "trigger" in g)
check("triggers: lux sensor change + every minute",
      ([t["trigger"] for t in lt["trigger"]], lt["trigger"][0]["entity_id"], lt["trigger"][1]["minutes"]),
      (["state", "time_pattern"], LUX, "/1"))
sm_t = lt["sensor"][0]["state"]
check("sensor is named fresco_lux_smoothed", lt["sensor"][0]["name"], "Fresco lux smoothed")


def smooth(prev, lux):
    # `this` is only defined for trigger-based template entities: the stub carries the previous state.
    return render(sm_t, {LUX: State(lux)}, at(12, 0), this=State(prev))


for prev, lux, want in (("10.0", "20", "13.0"), ("100.0", "0", "70.0"), ("0.0", "100", "30.0"), ("30", "30", "30.0"),
                        ("13.0", "20", "15.1"),
                        ("unknown", "20", "20.0"), ("unavailable", "42.5", "42.5"), ("", "7", "7.0"), ("abc", "9", "9.0"),
                        ("10.0", "unavailable", "unavailable"), ("10.0", "unknown", "unavailable")):
    check(f"previous {prev!r}, lux {lux!r}", smooth(prev, lux), want)
x = 0.0
for _ in range(40):  # converges on a constant reading
    x = float(smooth(str(x), "200"))
check("40 steps at a constant 200 lx converge", round(x), 200)

print("\n3c. Lux to backlight (defaults: low 10, high 500, min 0, max 100, normal 70)")
lvl_t = tmpl(a, "sensor", "Fresco backlight level")


def level(lux, low="10", high="500", mn="0", mx="100", normal="70"):
    s = {"sensor.fresco_lux_smoothed": State(lux), "input_number.fresco_lux_low": State(low),
         "input_number.fresco_lux_high": State(high), "input_number.fresco_backlight_min": State(mn),
         "input_number.fresco_backlight_max": State(mx), "input_number.fresco_normal_backlight": State(normal)}
    return render(lvl_t, s, at(12, 0))


for lux, want in (("0", "0"), ("1", "0"), ("5", "0"), ("10", "0"), ("15", "10"), ("20", "20"), ("30", "30"), ("50", "40"),
                  ("70.7", "50"), ("100", "60"), ("200", "75"), ("300", "85"), ("500", "100"), ("501", "100"), ("100000", "100"),
                  ("-3", "0"), ("0.2", "0")):
    check(f"lux {lux}", level(lux), want)
check("levels are multiples of 5", all(int(level(str(v))) % 5 == 0 for v in range(0, 700, 7)), True)
check("level never decreases as lux rises", [int(level(str(v))) for v in range(0, 700, 7)] ==
      sorted(int(level(str(v))) for v in range(0, 700, 7)), True)
check("custom min 20 / max 80: low end", level("5", mn="20", mx="80"), "20")
check("custom min 20 / max 80: high end", level("900", mn="20", mx="80"), "80")
check("custom min 20 / max 80: midpoint", level("70.7", mn="20", mx="80"), "50")
check("custom low 100 / high 1000: at 100", level("100", low="100", high="1000"), "0")
check("custom low 100 / high 1000: at 1000", level("1000", low="100", high="1000"), "100")
check("lux low 0 is held at 1 (no ln(0))", level("5", low="0", high="100"), "35")
check("high == low: below is min", level("99", low="100", high="100"), "0")
check("high == low: at it is max", level("100", low="100", high="100"), "100")
check("high < low: below high is min", level("50", low="500", high="100"), "0")
check("high < low: at high is max", level("100", low="500", high="100"), "100")
check("min 30, max 30: always 30", (level("1", mn="30", mx="30"), level("1000", mn="30", mx="30")), ("30", "30"))
for bad in ("unavailable", "unknown", "", "abc"):
    check(f"smoothed lux {bad!r} -> normal backlight", level(bad), "70")
check("sensor gone, normal 55 -> 55", level("unavailable", normal="55"), "55")
check("helpers missing -> defaults still work", render(lvl_t, {"sensor.fresco_lux_smoothed": State("500")}, at(12, 0)), "100")
check("level sensor uses the smoothed lux, not the raw sensor", LUX in lvl_t, False)
check("night follows lux too: no sun entity used", "sun." in ART_RAW, False)
check("no weather entity is used", "weather." in ART_RAW, False)
check("motion comes from the Sonoff sensor", "binary_sensor.sonoff_snzb_03pr2" in yaml.safe_dump(a["automation"]) and "heat_commander" not in yaml.safe_dump(a), True)
print("  sample curve:", {v: level(str(v)) for v in (0, 5, 10, 20, 30, 70, 100, 300, 500, 800)})

print("\n3d. Helpers")
for hid, mn_, mx_ in (("fresco_stay_on", 1, 240), ("fresco_backlight_min", 0, 100), ("fresco_backlight_max", 0, 100)):
    check(f"{hid} range", (a["input_number"][hid]["min"], a["input_number"][hid]["max"]), (mn_, mx_))
check("stay-on is a box in minutes", (a["input_number"]["fresco_stay_on"]["mode"], a["input_number"]["fresco_stay_on"]["unit_of_measurement"]), ("box", "min"))
check("no helper has an initial: value (edits survive restarts)", [(d, k) for d in ("input_number", "input_boolean", "input_datetime", "input_select", "input_text")
                                                                  for k, v in a[d].items() if "initial" in (v or {})], [])
check("quiet window datetimes are time only", sorted((k, v["has_date"], v["has_time"]) for k, v in a["input_datetime"].items() if "quiet" in k),
      sorted((f"fresco_quiet{n}_{e}", False, True) for n in (1, 2) for e in ("start", "end")))


def auto(alias):
    """Find an automation by alias, so reordering the file doesn't break the checks."""
    for x in a["automation"]:
        if x["alias"] == alias:
            return x
    raise KeyError(alias)


def find_cond(conds, needle):
    """First template condition whose text contains needle."""
    for c in conds:
        src = c if isinstance(c, str) else c.get("value_template", "")
        if needle in src:
            return src
    raise KeyError(needle)

print("\n3f. Backlight scripts (helper on the TV, art gate, restore)")
import base64, hashlib, importlib.util, io, re, zipfile, zlib
sp = a["script"]["fresco_set_picture_backlight"]
check("set script mode is queued", sp["mode"], "queued")
check("set script ends with a delay (serialises runs)", "delay" in sp["sequence"][-1], True)
helper_act = next(x for x in sp["sequence"] if x.get("action") == "androidtv.adb_command" and "app_process" in x["data"]["command"])
cmd_src = helper_act["data"]["command"]
for lvl, want_t in ((35, 35), (0, 0), (100, 100), (150, 100), (-5, 0)):
    out = render(cmd_src, {}, at(12, 0), level=lvl)
    check(f"level {lvl}: helper called with {want_t}", out.endswith(f"app_process /system/bin fresco.Pq {want_t}"), True)
check("level missing -> 70", render(cmd_src, {}, at(12, 0)).endswith("fresco.Pq 70"), True)
check("only the two quotes around the embedded jar", out.count("'"), 2)
check("helper file recreated only if missing", "[ -s $J ] ||" in out, True)
check("no key presses anywhere in the backlight command", "keyevent" in out, False)
# The jar embedded in the YAML must be exactly what scripts/pq_helper builds.
spec = importlib.util.spec_from_file_location("pqb", ROOT / "scripts" / "pq_helper" / "build_pq_dex.py")
pqb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pqb)
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
    zf.writestr(zipfile.ZipInfo("classes.dex", (2026, 1, 1, 0, 0, 0)), pqb.build())
check("embedded jar equals the pq_helper build", base64.b64decode(re.search(r"echo '([A-Za-z0-9+/=]+)'", out).group(1)) == buf.getvalue(), True)
dex = zipfile.ZipFile(io.BytesIO(buf.getvalue())).read("classes.dex")
check("dex checksum and signature are consistent",
      (zlib.adler32(dex[12:]) & 0xffffffff == int.from_bytes(dex[8:12], "little"), hashlib.sha1(dex[32:]).digest() == dex[12:32]), (True, True))
check("art gate is a top-level condition (not inside an if block)", any(x.get("if") for x in sp["sequence"]), False)
gate_cond = next(x for x in sp["sequence"] if x.get("condition") == "template" and "DreamActivity" in x["value_template"])["value_template"]
ADBE = "media_player.android_tv_192_168_0_133"
RESP = lambda act: State("idle", {"adb_response": f"    topResumedActivity=ActivityRecord{{e3 u0 {act} t1}}"})
for act, want in (("com.mk.tv.gallery/.ui.ImagePlayActivity", "True"),
                  ("com.google.android.apps.tv.dreamx/android.service.dreams.DreamActivity", "True"),
                  ("com.mk.tv.gallery/.ui.artist.ArtistGalleryActivity", "False"),
                  ("com.google.android.apps.tv.launcherx/.home.HomeActivity", "False"),
                  ("com.netflix.ninja/.MainActivity", "False")):
    check(f"art gate for {act.split('/')[-1]} (require_art)", render(gate_cond, {ADBE: RESP(act)}, at(12, 0), require_art=True), want)
check("no art needed -> always passes", render(gate_cond, {ADBE: RESP("com.netflix.ninja/.MainActivity")}, at(12, 0), require_art=False), "True")
check("require_art missing -> passes", render(gate_cond, {ADBE: RESP("com.netflix.ninja/.MainActivity")}, at(12, 0)), "True")
mark_act = next(x for x in sp["sequence"] if str(x.get("action", "")).startswith("input_boolean.turn_"))["action"]
check("mark true -> flag on", render(mark_act, {}, at(12, 0), mark=True), "input_boolean.turn_on")
check("mark false -> flag off", render(mark_act, {}, at(12, 0), mark=False), "input_boolean.turn_off")
ap = a["script"]["fresco_apply_brightness"]["sequence"][0]
check("scheduled apply needs art in front and marks the flag", (ap["action"], ap["data"]["require_art"], ap["data"]["mark"]),
      ("script.fresco_set_picture_backlight", True, True))
for lvl in ("35", "0", "100"):
    check(f"scheduled level {lvl} passed on", render(ap["data"]["level"], {"sensor.fresco_backlight_level": State(lvl)}, at(12, 0)), lvl)
rs = a["script"]["fresco_restore_backlight"]["sequence"]
last = rs[-1]
check("restore sets the normal level, not art, unmarked", (last["data"]["require_art"], last["data"]["mark"]), (False, False))
check("restore level from the helper", render(last["data"]["level"], {"input_number.fresco_normal_backlight": State("70.0")}, at(12, 0)), "70")
check("restore needs the flag", any(isinstance(c, dict) and c.get("entity_id") == "input_boolean.fresco_backlight_overridden" for c in rs), True)
check("restore waits out an art start", any(isinstance(c, dict) and c.get("entity_id") == "script.fresco_start_art" and c.get("state") == "off" for c in rs), True)
busy = find_cond(rs, "fresco_motion_on")
for m_cur, r_cur, want in ((0, 0, "True"), (1, 0, "False"), (0, 1, "False")):
    s_ = {"automation.fresco_motion_on": State("on", {"current": m_cur}),
          "automation.fresco_resume_gallery_on_power_on": State("on", {"current": r_cur})}
    check(f"restore with motion-on running={m_cur} resume running={r_cur}", render(busy, s_, at(12, 0)), want)
not_art = rs[-2]["value_template"]
for act, want in (("com.mk.tv.gallery/.ui.ImagePlayActivity", "False"),
                  ("com.google.android.apps.tv.dreamx/android.service.dreams.DreamActivity", "False"),
                  ("com.netflix.ninja/.MainActivity", "True"),
                  ("com.google.android.apps.tv.launcherx/.home.HomeActivity", "True")):
    check(f"restore when {act.split('/')[-1]} is in front", render(not_art, {ADBE: RESP(act)}, at(12, 0)), want)
rsa = auto("Fresco - Restore Normal Backlight After Art")
check("restore triggers wait 20 s", sorted(t["for"] for t in rsa["triggers"]), ["00:00:20", "00:00:20"])
check("restore automation gated on master switch and flag", sorted(c["entity_id"] for c in rsa["conditions"]),
      ["input_boolean.fresco_automation_enabled", "input_boolean.fresco_backlight_overridden"])
art_m = {c["conditions"][0]["state"]: c for c in a["script"]["fresco_start_art"]["sequence"][0]["choose"]}
for m_ in ("Screensaver",):
    check(f"{m_} applies the backlight", any(x.get("action") == "script.fresco_set_picture_backlight" for x in art_m[m_]["sequence"]), True)
rep = next(x["repeat"] for x in art_m["Screensaver"]["sequence"] if "repeat" in x)
for act, idx, want in (("com.google.android.apps.tv.dreamx/android.service.dreams.DreamActivity", 1, "True"),
                       ("com.google.android.apps.tv.launcherx/.home.HomeActivity", 1, "False"),
                       ("com.google.android.apps.tv.launcherx/.home.HomeActivity", 2, "False"),
                       ("com.google.android.apps.tv.launcherx/.home.HomeActivity", 3, "True")):
    check(f"ambient_back stops? {act.split('/')[-1]} press {idx}", render(rep["until"], {ADBE: RESP(act)}, at(12, 0), repeat={"index": idx}), want)
check("ambient_back presses a single BACK per round", [x["data"]["command"] for x in rep["sequence"] if x.get("action") == "androidtv.adb_command"][0].split(";")[0], "input keyevent 4")
home_only = next(x["value_template"] for x in art_m["Screensaver"]["sequence"] if x.get("condition") == "template" and "launcherx" in x.get("value_template", ""))
for act, want in (("com.google.android.apps.tv.launcherx/.home.HomeActivity", "True"),
                  ("com.google.android.apps.tv.dreamx/android.service.dreams.DreamActivity", "False"),
                  ("com.mk.tv.gallery/.ui.ImagePlayActivity", "False"),
                  ("com.netflix.ninja/.MainActivity", "False")):
    check(f"ambient_back sends BACK only from home: {act.split('/')[-1]}", render(home_only, {ADBE: RESP(act)}, at(12, 0)), want)

print("\n3k. Manual backlight slider")
mn = a["input_number"]["fresco_manual_backlight"]
check("slider 0-100 step 1, slider mode, no initial", (mn["min"], mn["max"], mn["step"], mn["mode"], "initial" in mn), (0, 100, 1, "slider", False))
ma = auto("Fresco - Set Manual Backlight")
mt = ma["triggers"][0]
check("manual trigger watches the slider and ignores unavailable/unknown", (mt["entity_id"], sorted(mt["not_from"])),
      ("input_number.fresco_manual_backlight", ["unavailable", "unknown"]))
check("manual set is not gated on the master switch", "input_boolean.fresco_automation_enabled" in yaml.safe_dump(ma["conditions"]), False)
check("manual set ignored while the read script runs", any(isinstance(c, dict) and c.get("entity_id") == "script.fresco_read_backlight" and c.get("state") == "off" for c in ma["conditions"]), True)
mcall = next(x for x in ma["actions"] if x.get("action") == "script.fresco_set_picture_backlight")
check("manual calls the set script with require_art false", mcall["data"]["require_art"], False)
class T:  # stand-in for trigger.to_state
    def __init__(self, s): self.state = s
for v in ("50", "0", "100"):
    check(f"manual level {v} passed on", render(mcall["data"]["level"], {}, at(12, 0), trigger={"to_state": T(v)}), v)
for act, want in (("com.mk.tv.gallery/.ui.ImagePlayActivity", "True"),
                  ("com.google.android.apps.tv.dreamx/android.service.dreams.DreamActivity", "True"),
                  ("com.mk.tv.gallery/.ui.artist.ArtistGalleryActivity", "False"),
                  ("com.google.android.apps.tv.launcherx/.home.HomeActivity", "False"),
                  ("com.netflix.ninja/.MainActivity", "False")):
    check(f"manual mark for {act.split('/')[-1]}", render(mcall["data"]["mark"], {ADBE: RESP(act)}, at(12, 0)), want)
check("manual mark false with no TV answer", render(mcall["data"]["mark"], {}, at(12, 0)), "False")
check("manual asks the TV before setting", any(x.get("action") == "androidtv.adb_command" and "topResumedActivity" in x["data"]["command"] for x in ma["actions"]), True)
rd = a["script"]["fresco_read_backlight"]["sequence"]
check("read script uses -1 and writes only the slider", ("fresco.Pq -1" in next(x for x in rd if x.get("action") == "androidtv.adb_command")["data"]["command"],
      [x["target"]["entity_id"] for x in rd if x.get("action") == "input_number.set_value"]), (True, ["input_number.fresco_manual_backlight"]))
parse = rd[2]["variables"]["tv_level"]
okc = rd[3]["value_template"]
for resp, want in (("70", "70"), ("70\n", "70"), ("ok\n45\n", "45"), ("", ""), ("Exception foo", "Exception foo")):
    got = render(parse, {ADBE: State("idle", {"adb_response": resp})}, at(12, 0))
    check(f"read parse {resp!r}", got, want)
for lv, want in (("70", "True"), ("100", "True"), ("101", "False"), ("", "False"), ("abc", "False")):
    check(f"read accepts {lv!r}", render(okc, {}, at(12, 0), tv_level=lv), want)
dash = (ROOT / "homeassistant" / "dashboard_fresco.yaml").read_text(encoding="utf-8")
check("dashboard has the manual backlight slider and the normal backlight slider", ("input_number.fresco_manual_backlight" in dash, "input_number.fresco_normal_backlight" in dash), (True, True))

print("\n3l. Start art: TV screen classification and stop rule")
now = at(12, 0)
sa =a["script"]["fresco_start_art"]
gal = next(c for c in sa["sequence"][0]["choose"] if "Gallery app" in yaml.safe_dump(c["conditions"]))
rep = next(x for x in gal["sequence"] if "repeat" in x)["repeat"]
screen_t = next(x for x in rep["sequence"] if "variables" in x)["variables"]["screen"]
until_t = rep["until"]
adb = "media_player.android_tv_192_168_0_133"
R = lambda act: f"    topResumedActivity=ActivityRecord{{e354afd u0 {act} t147}}"
cases = {
    "com.mk.tv.gallery/.ui.ImagePlayActivity": "slideshow",
    "com.mk.tv.gallery/.ui.artist.ArtistGalleryActivity": "gallery_page",
    "com.mk.tv.gallery/.ui.main.MainActivity": "gallery_page",
    "com.mk.tv.gallery/.ui.main.SplashActivity": "gallery_loading",
    "com.google.android.apps.tv.launcherx/.home.HomeActivity": "home",
    "com.disney.disneyplus/com.bamtechmedia.dominguez.player.ui.playback.PlaybackActivity": "other",
}
for act, want in cases.items():
    check(f"screen for {act.split('/')[-1]}", render(screen_t, {adb: State("idle", {"adb_response": R(act)})}, now), want)
check("screen with no response yet", render(screen_t, {adb: State("idle", {})}, now), "other")
# (activity, round, takeover, expected stop)
for act, idx, tko, want in (("com.mk.tv.gallery/.ui.ImagePlayActivity", 1, False, "True"),
                            ("com.mk.tv.gallery/.ui.artist.ArtistGalleryActivity", 1, False, "False"),
                            ("com.google.android.apps.tv.launcherx/.home.HomeActivity", 1, False, "False"),
                            ("com.disney.disneyplus/x.PlaybackActivity", 1, False, "True"),   # resume: never over another app
                            ("com.disney.disneyplus/x.PlaybackActivity", 1, True, "False"),   # motion-on: may take over
                            ("com.mk.tv.gallery/.ui.artist.ArtistGalleryActivity", 6, False, "True")):  # round limit
    got = render(until_t, {adb: State("idle", {"adb_response": R(act)})}, now, repeat={"index": idx}, takeover=tko)
    check(f"stop? {act.split('/')[-1]} round {idx} takeover={tko}", got, want)
check("'Starting: Intent' reply after am start keeps going",
      render(until_t, {adb: State("idle", {"adb_response": "Starting: Intent { cmp=com.mk.tv.gallery/.ui.main.SplashActivity }"})}, now, repeat={"index": 1}, takeover=False), "False")
check("motion-on starts art with takeover", next(x for x in auto("Fresco - Motion On")["actions"] if x.get("action") == "script.fresco_start_art")["data"]["takeover"], True)
check("resume starts art without takeover", next(x for x in auto("Fresco - Resume Gallery On Power-On")["actions"] if x.get("action") == "script.fresco_start_art")["data"]["takeover"], False)

print("\n3g. Remember-Gallery action and resume conditions")
rem = auto("Fresco - Remember Gallery At Shutdown")
act = next(x["action"] for x in rem["actions"] if "input_boolean.turn_" in x["action"])
for app, want in (("com.mk.tv.gallery", "input_boolean.turn_on"), ("com.netflix.ninja", "input_boolean.turn_off"), (None, "input_boolean.turn_off")):
    trig = {"from_state": State("on", {"app_id": app} if app else {}), "to_state": State("off")}
    check(f"shutdown from {app}", render(act, {}, at(12, 0), trigger=trig), want)
cond = rem["conditions"][0]["value_template"]
check("off -> unavailable ignored", render(cond, {}, at(12, 0), trigger={"from_state": State("off"), "to_state": State("unavailable")}), "False")
res = auto("Fresco - Resume Gallery On Power-On")
check("resume gated on master switch", any(isinstance(c, dict) and c.get("entity_id") == "input_boolean.fresco_automation_enabled" for c in res["conditions"]), True)
c0 = find_cond(res["conditions"], "trigger.from_state.state in")
now = at(12, 0)
# (from state, seconds in that state, to state, seconds since recorded shutdown or None, expected)
for frm, ago, to, shut_ago, want in (
        ("off", 600, "on", 600, "True"),
        ("off", 32, "on", 140, "True"),          # entity re-reported "off" 32 s ago; real shutdown 140 s ago
        ("off", 600, "on", 3, "False"),          # shut down only 3 s ago (a blip)
        ("off", 600, "on", 8, "True"),           # quick power cycle by hand
        ("off", 600, "on", None, "False"),       # no shutdown ever recorded
        ("unavailable", 3600, "idle", None, "True"),   # wake from deep standby
        ("unavailable", 30, "on", 3600, "False"),      # HA restart, not a power-on
        ("on", 600, "playing", 600, "False"), ("off", 600, "unavailable", 600, "False")):
    trig = {"from_state": State(frm, last_changed=now - timedelta(seconds=ago)), "to_state": State(to)}
    s = {"input_datetime.fresco_tv_last_shutdown": State("x", {"timestamp": (now - timedelta(seconds=shut_ago)).timestamp()} if shut_ago is not None else {})}
    check(f"resume {frm} ({ago}s) -> {to}, shutdown {shut_ago}s ago", render(c0, s, now, trigger=trig), want)
check("resume clears pending first", res["actions"][0]["action"], "input_boolean.turn_off")
home = find_cond([x for x in res["actions"] if isinstance(x, dict) and x.get("condition") == "template"], "app_id")
for app, want in (("com.google.android.apps.tv.launcherx", "True"), ("com.mk.tv.gallery", "True"),  # back in Gallery: one Enter
                  ("com.netflix.ninja", "False"), (None, "False")):
    check(f"resume acts when {app} is in front", render(home, {"media_player.family_room": State("on", {"app_id": app} if app else {})}, now), want)

print("\n3h. Off automation reads the stay-on helper directly (15 min here)")
off = auto("Fresco - Off After Stay-On Time")
off_t = find_cond(off["conditions"], "last_changed")
for motion, mins, want in (("off", 14, "False"), ("off", 15, "True"), ("off", 40, "True"),
                           ("unavailable", 20, "True"),  # HomeKit drop must not keep the TV on
                           ("on", 40, "False")):
    s = {"binary_sensor.sonoff_snzb_03pr2": State(motion, last_changed=now - timedelta(minutes=mins)),
         "input_number.fresco_stay_on": State("15")}
    check(f"motion {motion} for {mins} min", render(off_t, s, now), want)
for stay, mins, motion, want in (("30", 20, "off", "False"), ("30", 31, "off", "True"), ("1", 2, "off", "True"), ("240", 200, "off", "False"),
                                 ("unavailable", 14, "off", "False"), ("unavailable", 15, "off", "True")):  # unset helper -> 15
    s = {"binary_sensor.sonoff_snzb_03pr2": State(motion, last_changed=now - timedelta(minutes=mins)), "input_number.fresco_stay_on": State(stay)}
    check(f"stay-on {stay}, motion {motion} for {mins} min", render(off_t, s, now), want)
check("off reads input_number.fresco_stay_on", "input_number.fresco_stay_on" in off_t, True)
check("off uses ADB SLEEP when ADB is up", off["actions"][0]["choose"][0]["sequence"][0]["data"]["command"], "input keyevent 223")

print("\n3j. Showing-art and off-eligible guards")
ids = "com.mk.tv.gallery,com.google.android.apps.tv.dreamx,com.android.systemui"
art_t, elig_t = tmpl(a, "binary_sensor", "Fresco showing art"), tmpl(a, "binary_sensor", "Fresco off eligible")
for app, lst, want_art, want_elig in (("com.mk.tv.gallery", ids, "True", "True"),
                                      ("com.google.android.apps.tv.launcherx", ids, "False", "True"),
                                      ("com.netflix.ninja", ids, "False", "False"),
                                      (None, ids + ",", "False", "False"),     # trailing comma + no app_id
                                      (None, "", "False", "False")):          # empty list + no app_id
    s = {"media_player.family_room": State("on", {"app_id": app} if app else {}), "input_text.fresco_art_app_ids": State(lst)}
    got_art = render(art_t, s, now)
    s["binary_sensor.fresco_showing_art"] = State("on" if got_art == "True" else "off")
    check(f"app={app} list={'(empty)' if not lst else '...' + lst[-12:]}", (got_art, render(elig_t, s, now)), (want_art, want_elig))

print("\n3k. Motion-on: 'TV is off' condition and trigger")
mon = auto("Fresco - Motion On")
check("trigger ignores unavailable -> on", sorted(mon["triggers"][0].get("not_from", [])), ["unavailable", "unknown"])
tv_off = find_cond(mon["conditions"], "media_player.android_tv_192_168_0_133")
for tv, adb, want in (("off", "playing", "True"), ("unavailable", "playing", "False"), ("unavailable", "paused", "False"),
                      ("unknown", "off", "True"), ("unavailable", "standby", "True"),
                      ("on", "off", "False"), ("unavailable", "unavailable", "True")):
    s = {"media_player.family_room": State(tv), "media_player.android_tv_192_168_0_133": State(adb)}
    check(f"tv={tv} adb={adb}", render(tv_off, s, now), want)
check("Cast entity not used anywhere", "googletv6032" in yaml.safe_dump(a), False)
check("brightness automation ignores restart", sorted(auto("Fresco - Apply Lux-Driven Backlight")["triggers"][0].get("not_from", [])), ["unavailable", "unknown"])

print("\n3i. Load-defaults script: render every action, check the values, never touch the master switch")
ld = a["script"]["fresco_load_defaults"]["sequence"]
got_vals = {}
bad = []
for step in ld:
    action = render(step["action"], {}, at(12, 0))
    eid = render(step["target"]["entity_id"], {}, at(12, 0))
    data = {k: render(str(v), {}, at(12, 0)) for k, v in step.get("data", {}).items()}
    domain, _, obj = eid.partition(".")
    ok = action.startswith(domain + ".") and obj in a.get(domain, {})
    if action == "input_number.set_value":
        h = a["input_number"][obj]
        ok = ok and h["min"] <= float(data["value"]) <= h["max"]
        got_vals[eid] = float(data["value"])
    elif action == "input_datetime.set_datetime":
        ok = ok and set(data) == {"time"} and re.fullmatch(r"[0-2][0-9]:[0-5][0-9]:[0-5][0-9]", data["time"]) is not None
        got_vals[eid] = data["time"]
    elif action in ("input_boolean.turn_on", "input_boolean.turn_off"):
        got_vals[eid] = action.endswith("on")
    elif action == "input_text.set_value":
        ok = ok and len(data["value"]) <= a["input_text"][obj]["max"]
        got_vals[eid] = data["value"]
    else:
        ok = False
    if not ok:
        bad.append((action, eid, data))
check("every action is valid and targets an existing helper", bad, [])
print(f"  rendered {len(ld)} actions")
check("values set", got_vals, {
    "input_boolean.fresco_quiet1_enabled": True, "input_datetime.fresco_quiet1_start": "23:00:00", "input_datetime.fresco_quiet1_end": "07:00:00",
    "input_boolean.fresco_quiet2_enabled": False, "input_datetime.fresco_quiet2_start": "13:00:00", "input_datetime.fresco_quiet2_end": "15:00:00",
    "input_number.fresco_stay_on": 15.0, "input_number.fresco_lux_low": 10.0, "input_number.fresco_lux_high": 500.0,
    "input_number.fresco_backlight_min": 0.0, "input_number.fresco_backlight_max": 100.0, "input_number.fresco_normal_backlight": 70.0,
    "input_text.fresco_art_app_ids": "com.mk.tv.gallery,com.google.android.apps.tv.dreamx,com.android.systemui",
    "input_boolean.fresco_resume_enabled": True})
check("defaults script never touches the master switch", "fresco_automation_enabled" in yaml.safe_dump(a["script"]["fresco_load_defaults"]), False)
check("defaults script leaves the manual slider alone", "fresco_manual_backlight" in yaml.safe_dump(a["script"]["fresco_load_defaults"]), False)

print("\n3m. Removed entities are gone")
REMOVED = ["fresco_block", "fresco_sky", "fresco_room_dim", "fresco_room_dark", "fresco_overcast_lux", "fresco_dark_lux",
           "fresco_schedule_block", "fresco_stay_on_minutes", "fresco_load_default_schedule", "load default schedule",
           "scheduled backlight", "start_today", "sky detection", "New-FrescoBlocks", "fresco_art_blocks"]
for nm, raw in (("fresco_art.yaml", ART_RAW), ("dashboard_fresco.yaml", DASH_RAW)):
    check(f"{nm}: no removed entity or alias", [r for r in REMOVED if r.lower() in raw.lower()], [])
check("blocks file and generator are deleted", [p for p in ("homeassistant/packages/fresco_art_blocks.yaml", "scripts/New-FrescoBlocks.ps1") if (ROOT / p).exists()], [])
check("kept: manual slider and read button", ("fresco_manual_backlight" in a["input_number"], "fresco_read_backlight" in a["script"]), (True, True))

print("\n3n. Every entity the dashboard shows exists")


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


known = set()
for dom in ("input_boolean", "input_datetime", "input_number", "input_select", "input_text", "script"):
    known |= {f"{dom}.{k}" for k in a.get(dom, {})}
for g in a["template"]:
    for kind in ("sensor", "binary_sensor"):
        known |= {f"{kind}.{slug(e['name'])}" for e in g.get(kind, [])}
known |= {f"automation.{slug(x['alias'])}" for x in a["automation"]}
# The apply automation was created under an older alias ("Apply Scheduled Backlight"), so its
# live entity id is still automation.fresco_apply_scheduled_backlight (the entity id does not
# follow later alias changes). The Debug tab uses the live id.
known.add("automation.fresco_apply_scheduled_backlight")


def dash_entities(o):
    if isinstance(o, dict):
        if isinstance(o.get("entity"), str):
            yield o["entity"]
        if o.get("perform_action"):
            yield o["perform_action"]
        if isinstance(o.get("entity_id"), str):
            yield o["entity_id"]
        for v in o.values():
            yield from dash_entities(v)
    elif isinstance(o, list):
        for v in o:
            if isinstance(v, str):
                if re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", v):
                    yield v
            else:
                yield from dash_entities(v)


used = sorted(set(dash_entities(docs["dashboard_fresco.yaml"])))
EXTERNAL = ("sensor.sonoff_", "binary_sensor.sonoff_", "media_player.family_room", "script.turn_on", "automation.trigger")
missing = [e for e in used if e not in known and not e.startswith(EXTERNAL)]
check("dashboard entities all exist in the package (or are allowed externals)", missing, [])
print(f"  dashboard references {len(used)} entities")
dd = docs["dashboard_fresco.yaml"]
views = dd["views"]
check("dashboard: five sections views Control, Light, Quiet windows, Status, Debug",
      ([v["title"] for v in views], {v["type"] for v in views}),
      (["Control", "Light and backlight", "Quiet windows", "Status", "Debug"], {"sections"}))
check("dashboard has 5 views", len(views), 5)


def all_cards(o):
    if isinstance(o, dict):
        if "type" in o and ("entity" in o or "entities" in o or o["type"] in ("heading", "markdown", "button", "logbook")):
            yield o
        for v in o.values():
            yield from all_cards(v)
    elif isinstance(o, list):
        for v in o:
            yield from all_cards(v)


first = views[0]["sections"][0]["cards"]
check("Control view: first section starts with master, art method, manual slider, read button",
      [c.get("entity") for c in first[1:5]],
      ["input_boolean.fresco_automation_enabled", "input_select.fresco_art_method", "input_number.fresco_manual_backlight", "script.fresco_read_backlight"])
btns = [c for c in all_cards(dd) if c.get("type") == "button"]
check("dashboard: exactly one button card, Load defaults, confirmed, at the end of the Status view (Debug uses tiles)",
      ([b["tap_action"]["perform_action"] for b in btns], all("confirmation" in b["tap_action"] for b in btns), views[3]["sections"][-1]["cards"][-1] is btns[0] if btns else None),
      (["script.fresco_load_defaults"], True, True))
check("dashboard: load defaults is run from one card in the four everyday views",
      sum(1 for v in views[:4] for c in all_cards(v) if "fresco_load_defaults" in yaml.safe_dump(c)), 1)
check("dashboard: custom cards are not used", [c["type"] for c in all_cards(dd) if str(c.get("type", "")).startswith("custom:")], [])
check("dashboard shows window enabled/start/end for both windows", sorted(e for e in used if "quiet" in e),
      sorted([f"input_boolean.fresco_quiet{n}_enabled" for n in (1, 2)] + [f"input_datetime.fresco_quiet{n}_{e}" for n in (1, 2) for e in ("start", "end")]))
pk = set(re.findall(r"\b(?:input_\w+|sensor|binary_sensor|script|automation)\.fresco_\w+", ART_RAW))
check("every fresco_ entity named in the package exists (quiet-window names are built in a loop)", sorted(e for e in pk if e not in known and not e.endswith("fresco_quiet")), [])

print("\n3o. Debug tab and debug scripts")
dbg = views[4]
check("Debug view: title, path, sections", (dbg["title"], dbg["path"], dbg["type"]), ("Debug", "debug", "sections"))
DSCR = {k: v for k, v in a["script"].items() if k.startswith("fresco_debug_")}
check("debug scripts present", sorted(DSCR), sorted("fresco_debug_" + n for n in ("show_screen", "set_backlight", "wake", "sleep", "home", "back", "open_gallery")))
check("debug helpers present, ids prefixed fresco_debug_ (level 0-100, screen text max 255)",
      (a["input_number"]["fresco_debug_level"]["min"], a["input_number"]["fresco_debug_level"]["max"], a["input_text"]["fresco_debug_screen"]["max"]), (0, 100, 255))
# Every template in every debug script renders without error.
dstore = {ADBE: State("idle", {"adb_response": R("com.mk.tv.gallery/.ui.ImagePlayActivity")}), "input_number.fresco_debug_level": State("40.0"),
          "media_player.family_room": State("on", {"app_id": "com.mk.tv.gallery"})}
rendered = 0
bad_t = []
for name, scr in DSCR.items():
    for path, src in walk(scr, name):
        try:
            render(src, dstore, at(12, 0))
            rendered += 1
        except Exception as e:  # noqa: BLE001
            bad_t.append((path, str(e)))
check("every debug script template renders", bad_t, [])
print(f"  rendered {rendered} debug script templates")
dsl = DSCR["fresco_debug_set_backlight"]["sequence"][0]
check("set-backlight script: sends the test level, require_art false, to the set script",
      (dsl["action"], render(dsl["data"]["level"], dstore, at(12, 0)), dsl["data"]["require_art"]), ("script.fresco_set_picture_backlight", "40", False))
check("set-backlight script: level unset -> 70", render(dsl["data"]["level"], {}, at(12, 0)), "70")
cmds = {k: [x["data"]["command"] for x in v["sequence"] if x.get("action") == "androidtv.adb_command"] for k, v in DSCR.items()}
check("wake is ADB keycode 224, sleep keycode 223, open Gallery is one am start",
      (cmds["fresco_debug_wake"], cmds["fresco_debug_sleep"], cmds["fresco_debug_open_gallery"]),
      (["input keyevent 224"], ["input keyevent 223"], ["am start -n com.mk.tv.gallery/.ui.main.SplashActivity"]))
check("HOME and BACK are single Remote key presses",
      [(x["action"], x["data"]["command"]) for k in ("fresco_debug_home", "fresco_debug_back") for x in DSCR[k]["sequence"]],
      [("remote.send_command", "HOME"), ("remote.send_command", "BACK")])
# show-screen: reply handling.
ss = DSCR["fresco_debug_show_screen"]["sequence"]
check("show-screen asks the TV with the topResumedActivity command",
      [x["data"]["command"] for x in ss if x.get("action") == "androidtv.adb_command"], ["dumpsys activity activities | grep -m1 topResumedActivity"])
check("show-screen tolerates a failed ADB call", [x.get("continue_on_error") for x in ss if x.get("action") == "androidtv.adb_command"], [True])
guard = ss[0]
gt = guard["if"][0]["value_template"]
check("show-screen: ADB unavailable writes a message and stops",
      (render(gt, {ADBE: State("unavailable")}, at(12, 0)), render(gt, {ADBE: State("idle")}, at(12, 0)),
       [x.get("action") for x in guard["then"] if "action" in x], any("stop" in x for x in guard["then"])),
      ("True", "False", ["input_text.set_value"], True))
check("show-screen: unavailable message says why", render(guard["then"][0]["data"]["value"], {}, at(12, 0)), "12:00:00 No answer: ADB is unavailable")
setv = next(x for x in ss if x.get("action") == "input_text.set_value" and x is not guard["then"][0])["data"]["value"]


def shown(resp):
    st = {ADBE: State("idle", {} if resp is None else {"adb_response": resp})}
    return render(setv, st, at(12, 0))


check("show-screen: missing reply", shown(None), "12:00:00 (no answer from the TV)")
check("show-screen: empty reply", shown(""), "12:00:00 (no answer from the TV)")
check("show-screen: blank reply", shown("  \n \r\n"), "12:00:00 (no answer from the TV)")
check("show-screen: normal reply is trimmed and kept", shown(R("com.mk.tv.gallery/.ui.ImagePlayActivity")),
      "12:00:00 " + R("com.mk.tv.gallery/.ui.ImagePlayActivity").strip())
check("show-screen: multi-line reply on one line", shown("a\nb\r\nc"), "12:00:00 a b c")
check("show-screen: a 1000 character reply is cut to 255", len(shown("x" * 1000)), 255)
check("show-screen: never longer than the helper's maximum", len(shown("ab\r\n" * 200)) <= a["input_text"]["fresco_debug_screen"]["max"], True)
check("show-screen: a short reply is not padded", len(shown("abc")), len("12:00:00 abc"))
# Nothing else uses the debug items.
check("no automation references a debug script or helper", "fresco_debug" in yaml.safe_dump(a["automation"]), False)
check("no non-debug script references a debug script or helper",
      [k for k, v in a["script"].items() if not k.startswith("fresco_debug_") and "fresco_debug" in yaml.safe_dump(v)], [])
check("no template sensor reads a debug helper", "fresco_debug" in yaml.safe_dump(a["template"]), False)
check("debug scripts touch only the two debug helpers",
      sorted({e for v in DSCR.values() for e in re.findall(r"\b(?:input_\w+|automation)\.fresco_\w+", yaml.safe_dump(v))}),
      ["input_number.fresco_debug_level", "input_text.fresco_debug_screen"])
check("no debug script is referenced anywhere else in the package (comments aside)",
      [m for m in re.findall(r"script\.fresco_debug_\w+", re.sub(r"(?m)^\s*#.*$", "", ART_RAW))], [])


# Dashboard: buttons and confirmations.
def taps(o):
    if isinstance(o, dict):
        t = o.get("tap_action")
        if isinstance(t, dict) and t.get("action") == "perform-action":
            yield o, t
        for v in o.values():
            yield from taps(v)
    elif isinstance(o, list):
        for v in o:
            yield from taps(v)


dbg_taps = list(taps(dbg))
by_action = {}
for card, t in dbg_taps:
    by_action.setdefault(t["perform_action"], []).append((card, t))
SCRIPTS_ON_TAB = {"script.fresco_" + n for n in ("start_art", "apply_brightness", "restore_backlight", "read_backlight", "load_defaults")} | {"script." + k for k in DSCR}
check("every script has a button on the Debug tab", sorted(SCRIPTS_ON_TAB - set(by_action)), [])
check("fresco_start_art has both takeover variants", sorted(str(t["data"]["takeover"]) for _, t in by_action["script.fresco_start_art"]), ["False", "True"])
AUTOS = ["automation.fresco_motion_on", "automation.fresco_off_after_stay_on_time", "automation.fresco_apply_scheduled_backlight",
         "automation.fresco_restore_normal_backlight_after_art", "automation.fresco_remember_gallery_at_shutdown",
         "automation.fresco_resume_gallery_on_power_on", "automation.fresco_set_manual_backlight"]
trig = {}
for card, t in by_action["automation.trigger"]:
    trig.setdefault(t["target"]["entity_id"], []).append(t["data"]["skip_condition"])
check("every automation has a Run button (skip_condition false)", sorted(e for e in AUTOS if False not in trig.get(e, [])), [])
check("only these automations have a Force button", sorted(e for e, v in trig.items() if True in v),
      sorted(["automation.fresco_motion_on", "automation.fresco_apply_scheduled_backlight",
              "automation.fresco_restore_normal_backlight_after_art", "automation.fresco_resume_gallery_on_power_on"]))
check("no force button for off-after-stay-on, remember-Gallery or manual-backlight (sleep the TV / corrupt state / no trigger value)",
      [e for e in ("automation.fresco_off_after_stay_on_time", "automation.fresco_remember_gallery_at_shutdown", "automation.fresco_set_manual_backlight") if True in trig.get(e, [])], [])
check("automation buttons trigger known automations", sorted(set(trig) - known), [])
unconf = []
for card, t in dbg_taps:
    pa = t["perform_action"]
    risky = (pa in ("script.fresco_debug_sleep", "script.fresco_debug_wake", "script.fresco_debug_set_backlight", "script.fresco_load_defaults")
             or (pa == "script.fresco_start_art" and t["data"]["takeover"] is True)
             or (pa == "automation.trigger" and (t["data"]["skip_condition"] is True
                                                 or t["target"]["entity_id"] in ("automation.fresco_motion_on", "automation.fresco_off_after_stay_on_time"))))
    if risky and not t.get("confirmation", {}).get("text"):
        unconf.append((pa, card.get("name")))
check("sleep, wake, test backlight, load defaults, takeover start, every force and motion-on/off run have a confirmation", unconf, [])
check("every automation.trigger button sets skip_condition explicitly", [t for _, t in by_action["automation.trigger"] if not isinstance(t["data"].get("skip_condition"), bool)], [])
check("read-only tests come first on the tab",
      [c.get("entity") for c in dbg["sections"][0]["cards"] if c["type"] == "tile"], ["script.fresco_debug_show_screen", "script.fresco_read_backlight"])
check("Debug tab has a 3 hour logbook and the traces note",
      ([c["hours_to_show"] for c in all_cards(dbg) if c["type"] == "logbook"], "Traces" in yaml.safe_dump(dbg)), ([3], True))
lb = next(c for c in all_cards(dbg) if c["type"] == "logbook")
check("logbook covers every script and automation on the tab", sorted((SCRIPTS_ON_TAB | set(AUTOS)) - set(lb["target"]["entity_id"])), [])
rows = [e for c in dbg["sections"][1]["cards"] if c["type"] == "entities" for e in c["entities"]]
check("live panel: every script and automation row shows last-triggered",
      sorted(e["entity"] for e in rows if e.get("secondary_info") != "last-triggered" and e["entity"].split(".")[0] in ("script", "automation")), [])
check("live panel lists all scripts and automations", sorted((SCRIPTS_ON_TAB | set(AUTOS)) - {e["entity"] for e in rows}), [])
check("live panel shows TV, motion, lux, smoothed lux, target, auto-on, showing art, overridden, resume pending, TV backlight slider",
      sorted({"media_player.family_room", "binary_sensor.sonoff_snzb_03pr2", "sensor.sonoff_snzb_03pr2_illuminance", "sensor.fresco_lux_smoothed", "sensor.fresco_backlight_level",
              "binary_sensor.fresco_auto_on_allowed_now", "binary_sensor.fresco_showing_art", "input_boolean.fresco_backlight_overridden",
              "input_boolean.fresco_resume_pending", "input_number.fresco_manual_backlight"} - {e["entity"] for e in rows}), [])
check("live panel has the app_id attribute row", any(e.get("attribute") == "app_id" for e in rows), True)
check("live panel rows for scripts, automations, booleans and numbers are read-only (simple-entity: no run button or toggle)",
      [e["entity"] for e in rows if e["entity"].split(".")[0] in ("script", "automation", "input_boolean", "input_number") and e.get("type") != "simple-entity"], [])
md_dbg = [c for c in all_cards(dbg) if c["type"] == "markdown"]
for c in md_dbg:
    if "{{" in c["content"]:
        env.from_string(c["content"])
        check("screen-in-front markdown: placeholder when empty", "not asked yet" in render(c["content"], {"input_text.fresco_debug_screen": State("")}, at(12, 0)), True)
        for blank in ("unknown", "unavailable"):
            check(f"screen-in-front markdown: placeholder when {blank}", "not asked yet" in render(c["content"], {"input_text.fresco_debug_screen": State(blank)}, at(12, 0)), True)
        check("screen-in-front markdown: shows the text", render(c["content"], {"input_text.fresco_debug_screen": State("12:00:00 hello")}, at(12, 0)), "12:00:00 hello")
check("screen-in-front markdown uses the debug helper", any("input_text.fresco_debug_screen" in c["content"] for c in md_dbg), True)
check("every procedure has a description (markdown) on the Debug tab",
      [w for w in ("Show what is in front now", "Read backlight from TV", "Start art, resume style", "Start art, takeover on", "Apply lux-driven backlight",
                   "Set picture backlight to a test level", "Restore normal backlight", "Load defaults", "Motion on", "Off after stay-on time",
                   "Restore normal backlight after art", "Set manual backlight", "Remember Gallery at shutdown", "Resume Gallery on power-on",
                   "Wake TV", "Sleep TV", "HOME key", "Open Gallery", "The normal flow", "Traces") if not any(f"**{w}" in c["content"] for c in md_dbg)], [])
check("Debug tab uses built-in cards only", sorted({c["type"] for c in all_cards(dbg)} - {"heading", "markdown", "tile", "entities", "logbook", "attribute", "simple-entity"}), [])
check("Debug tab: only the load-defaults tile can overwrite settings",
      sorted(t["perform_action"] for _, t in dbg_taps if "load_defaults" in t["perform_action"]), ["script.fresco_load_defaults"])

print("\n" + ("ALL CHECKS PASSED" if not failures else f"{len(failures)} FAILED: {failures}"))
sys.exit(1 if failures else 0)
