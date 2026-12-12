"""Offline checks for the Fresco HA package: YAML parse, template compile, logic simulation.

Mimics the parts of Home Assistant's template environment the package uses. It is a
simulation, not Home Assistant: it proves syntax and logic, not integration behaviour.
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml
from jinja2.sandbox import ImmutableSandboxedEnvironment

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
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
env.filters["regex_replace"] = lambda v, find="", replace="", ignorecase=False: __import__("re").sub(find, replace, str(v), flags=__import__("re").I if ignorecase else 0)  # HA filter
env.filters["bool"] = _ha_bool  # HA adds this filter; plain Jinja2 doesn't have it
env.filters["timestamp_custom"] = lambda v, fmt="%d.%m.%Y %H:%M:%S", local=True: datetime.fromtimestamp(float(v), TZ if local else timezone.utc).strftime(fmt)  # HA filter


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
    def __init__(self, state, attributes=None, last_changed=None, last_reported=None):
        self.state, self.attributes, self.last_changed = state, attributes or {}, last_changed
        self.last_reported = last_reported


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
        e=2.718281828459045,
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
LUX = "sensor.your_lux_sensor"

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
check("motion comes from the configured motion placeholder", "binary_sensor.your_motion_sensor" in yaml.safe_dump(a["automation"]), True)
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
check("art gate is a top-level condition (not inside an if block)", any("DreamActivity" in yaml.safe_dump(x["if"]) for x in sp["sequence"] if x.get("if")), False)
gate_cond = next(x for x in sp["sequence"] if x.get("condition") == "template" and "DreamActivity" in x["value_template"])["value_template"]
ADBE = "media_player.your_tv_adb_player"
RESP = lambda act: State("idle", {"adb_response": f"    topResumedActivity=ActivityRecord{{e3 u0 {act} t1}}"})
for act, want in (("com.mk.tv.gallery/.ui.ImagePlayActivity", "True"),
                  ("com.google.android.apps.tv.dreamx/android.service.dreams.DreamActivity", "True"),
                  ("com.mk.tv.gallery/.ui.artist.ArtistGalleryActivity", "False"),
                  ("com.google.android.apps.tv.launcherx/.home.HomeActivity", "False"),
                  ("com.netflix.ninja/.MainActivity", "False")):
    check(f"art gate for {act.split('/')[-1]} (require_art)", render(gate_cond, {ADBE: RESP(act)}, at(12, 0), require_art=True), want)
check("no art needed -> always passes", render(gate_cond, {ADBE: RESP("com.netflix.ninja/.MainActivity")}, at(12, 0), require_art=False), "True")
check("require_art missing -> passes", render(gate_cond, {ADBE: RESP("com.netflix.ninja/.MainActivity")}, at(12, 0)), "True")
ok_if = next(x for x in sp["sequence"] if x.get("if") and "pq_reply" in x["if"][0]["value_template"])
mark_act = next(x for x in ok_if["then"] if str(x.get("action", "")).startswith("input_boolean.turn_"))["action"]
check("mark true -> flag on", render(mark_act, {}, at(12, 0), mark=True), "input_boolean.turn_on")
check("mark false -> flag off", render(mark_act, {}, at(12, 0), mark=False), "input_boolean.turn_off")
ap = a["script"]["fresco_apply_brightness"]["sequence"][-1]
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
check("restore automation gated on master switch and flag (and the backlight-control switch)", sorted(c["entity_id"] for c in rsa["conditions"] if "entity_id" in c),
      ["input_boolean.fresco_automation_enabled", "input_boolean.fresco_backlight_overridden"])
SA_CHOOSE = next(x for x in a["script"]["fresco_start_art"]["sequence"] if "choose" in x)["choose"]
art_m = {c["conditions"][0]["state"]: c for c in SA_CHOOSE}
for m_ in ("Screensaver",):
    check(f"{m_} applies the backlight", any(x.get("action") == "script.fresco_set_picture_backlight" for x in art_m[m_]["sequence"]), True)
rep = next(x["repeat"] for x in art_m["Screensaver"]["sequence"] if "repeat" in x)
for act, idx, want in (("com.google.android.apps.tv.dreamx/android.service.dreams.DreamActivity", 1, "True"),
                       ("com.google.android.apps.tv.launcherx/.home.HomeActivity", 1, "False"),
                       ("com.google.android.apps.tv.launcherx/.home.HomeActivity", 2, "False"),
                       ("com.google.android.apps.tv.launcherx/.home.HomeActivity", 3, "True")):
    check(f"ambient_back stops? {act.split('/')[-1]} press {idx}", render(rep["until"], {ADBE: RESP(act)}, at(12, 0), repeat={"index": idx}), want)
check("ambient_back presses a single BACK per round", [x["data"]["command"] for x in rep["sequence"] if x.get("action") == "androidtv.adb_command"][0].split(";")[0], "input keyevent 4")
not_home_if = next(x for x in art_m["Screensaver"]["sequence"] if x.get("if") and "not (home | select" in x["if"][0]["value_template"] and "'DreamActivity' not in r" not in x["if"][0]["value_template"])
not_home = not_home_if["if"][0]["value_template"]
check("screensaver: not on the home screen -> logs why and stops the whole run", ([x.get("action") for x in not_home_if["then"] if "action" in x], any("stop" in x for x in not_home_if["then"])),
      (["logbook.log"], True))
for act, want in (("com.google.android.apps.tv.launcherx/.home.HomeActivity", "False"),
                  ("com.google.android.apps.tv.dreamx/android.service.dreams.DreamActivity", "True"),
                  ("com.mk.tv.gallery/.ui.ImagePlayActivity", "True"),
                  ("com.netflix.ninja/.MainActivity", "True")):
    check(f"ambient_back sends BACK only from home (stops otherwise): {act.split('/')[-1]}", render(not_home, {ADBE: RESP(act)}, at(12, 0)), want)
go_home_if = next(x for x in art_m["Screensaver"]["sequence"] if x.get("if") and "gp in r" in x["if"][0]["value_template"])
go_home_t = go_home_if["if"][0]["value_template"]
# (activity, takeover, HOME first?)
for act, tko, want in (("com.mk.tv.gallery/.ui.artist.ArtistGalleryActivity", False, "True"),      # power-on landed in Gallery
                       ("com.google.android.apps.tv.launcherx/.home.HomeActivity", True, "False"),
                       ("com.google.android.apps.tv.launcherx/.home.HomeActivity", False, "False"),
                       ("com.netflix.ninja/.MainActivity", True, "True"),                         # takeover over an app (was silently skipped)
                       ("com.netflix.ninja/.MainActivity", False, "False"),                       # resume never leaves another app
                       ("com.realtek.tv/.MainActivity", True, "True"),                            # HDMI / AV input, takeover
                       ("com.realtek.tv/.MainActivity", False, "False"),
                       ("com.google.android.apps.tv.dreamx/android.service.dreams.DreamActivity", True, "False")):
    check(f"screensaver HOME first? {act.split('/')[-1]} takeover={tko}", render(go_home_t, {ADBE: RESP(act)}, at(12, 0), takeover=tko), want)
check("screensaver HOME + wait + re-ask is one ADB round trip",
      go_home_if["then"][0]["data"]["command"], "input keyevent 3; sleep 2.5; dumpsys activity activities | grep -m1 topResumedActivity")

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
art_front_t = next(x for x in ma["actions"] if "variables" in x and "art_front" in x["variables"])["variables"]["art_front"]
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
    check(f"manual mark for {act.split('/')[-1]}", render(mcall["data"]["mark"], {ADBE: RESP(act)}, at(12, 0), art_front=render(art_front_t, {ADBE: RESP(act)}, at(12, 0))), want)
check("manual mark false with no TV answer", render(mcall["data"]["mark"], {}, at(12, 0), art_front=render(art_front_t, {}, at(12, 0))), "False")
check("manual asks the TV before setting", any(x.get("action") == "androidtv.adb_command" and "topResumedActivity" in x["data"]["command"] for x in ma["actions"]), True)
rd = a["script"]["fresco_read_backlight"]["sequence"]
check("read script uses -1 and writes only the slider", ("fresco.Pq -1" in next(x for x in rd if x.get("action") == "androidtv.adb_command")["data"]["command"],
      [x["target"]["entity_id"] for x in rd if x.get("action") == "input_number.set_value"]), (True, ["input_number.fresco_manual_backlight"]))
parse = next(x for x in rd if "variables" in x)["variables"]["tv_level"]
okc = next(x for x in rd if x.get("condition") == "template" and "regex_match" in x["value_template"])["value_template"]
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
gal = next(c for c in sa["sequence"] if "choose" in c)["choose"]
gal = next(c for c in gal if "Gallery app" in yaml.safe_dump(c["conditions"]))
rep = next(x for x in gal["sequence"] if "repeat" in x)["repeat"]
screen_t = next(x for x in rep["sequence"] if "variables" in x)["variables"]["screen"]
until_t = rep["until"]
adb = "media_player.your_tv_adb_player"
R = lambda act: f"    topResumedActivity=ActivityRecord{{e354afd u0 {act} t147}}"
cases = {
    "com.mk.tv.gallery/.ui.ImagePlayActivity": "slideshow",
    "com.mk.tv.gallery/.ui.artist.ArtistGalleryActivity": "gallery_page",
    "com.mk.tv.gallery/.ui.main.MainActivity": "gallery_page",
    "com.mk.tv.gallery/.ui.artist.ArtistCategoryActivity": "gallery_page",   # Gallery 3.01
    "com.mk.tv.gallery/.ui.artist.ArtistFeaturedActivity": "gallery_page",   # Gallery 3.01
    "com.mk.tv.gallery/.ui.artist.ArtistCategoryDetailActivity": "gallery_page",
    "com.mk.tv.gallery/.ui.main.SplashActivity": "gallery_loading",
    "com.google.android.apps.tv.launcherx/.home.HomeActivity": "home",
    "com.realtek.tv/.MainActivity": "tv_input",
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
                            ("com.realtek.tv/.MainActivity", 1, False, "True"),                 # resume: never leaves an HDMI / AV input
                            ("com.realtek.tv/.MainActivity", 1, True, "False"),                 # takeover: HOME comes next
                            ("com.mk.tv.gallery/.ui.artist.ArtistFeaturedActivity", 7, False, "False"),
                            ("com.mk.tv.gallery/.ui.artist.ArtistFeaturedActivity", 8, False, "True")):  # round limit
    got = render(until_t, {adb: State("idle", {"adb_response": R(act)})}, now, repeat={"index": idx}, takeover=tko)
    check(f"stop? {act.split('/')[-1]} round {idx} takeover={tko}", got, want)
check("'Starting: Intent' reply after am start keeps going",
      render(until_t, {adb: State("idle", {"adb_response": "Starting: Intent { cmp=com.mk.tv.gallery/.ui.main.SplashActivity }"})}, now, repeat={"index": 1}, takeover=False), "False")
sa_rounds = next(x for x in gal["sequence"] if "repeat" in x)["repeat"]["sequence"]
sa_choose = next(x for x in sa_rounds if "choose" in x)["choose"]
tvi = next(c for c in sa_choose if "tv_input" in str(c["conditions"]))
gvars = next(x for x in gal["sequence"] if "variables" in x)["variables"]
step = lambda c: render(c["sequence"][0]["data"]["command"], {}, now, tv_before=gvars["tv_before"],
                        tv_after=render(gvars["tv_after"], {}, now, tv_settle=gvars["tv_settle"]))
check("Gallery: HDMI / AV input with takeover -> HOME key (ADB), only with takeover",
      ("; input keyevent 3; " in step(tvi), "takeover" in str(tvi["conditions"])), (True, True))
check("Gallery: only round 1 asks the TV first (later rounds use the step's own report)",
      render(rep["sequence"][0]["if"][0]["value_template"], {}, now, repeat={"index": 1}) + render(rep["sequence"][0]["if"][0]["value_template"], {}, now, repeat={"index": 2}),
      "TrueFalse")
check("Gallery: no fixed delays left in the launch rounds", "delay" in yaml.safe_dump(rep), False)
check("Gallery: tv_input + takeover renders true, without takeover false",
      (render(tvi["conditions"], {}, now, screen="tv_input", takeover=True),
       render(tvi["conditions"], {}, now, screen="tv_input", takeover=False)), ("True", "False"))
enter = next(c for c in sa_choose if "gallery_page" in str(c["conditions"]))
check("Gallery: Enter is sent over ADB (no dependence on the Remote entity)", (enter["sequence"][0]["action"], " input keyevent 23; " in step(enter)),
      ("androidtv.adb_command", True))
import shutil, subprocess
if shutil.which("sh"):
    def run_step(c, tops):
        # Fake TV: each T call prints the next top activity from the list (the last one repeats);
        # no sleeps, no keys. A file counts the calls ($(T) runs in a subshell).
        sh = step(c).replace("T(){ dumpsys activity activities | grep -m1 topResumedActivity; };",
                             "T(){ echo . >> \"$F\"; i=$(wc -l < \"$F\"); eval \"echo \\${t$i:-$LAST}\"; };")
        sh = sh.replace("input keyevent 23", "true").replace("input keyevent 3", "true")
        sh = __import__("re").sub(r"sleep [0-9.]+", "true", sh)
        sh = __import__("re").sub(r"am start -n \S+", "true", sh)
        import tempfile, os
        fd, f = tempfile.mkstemp(); os.close(fd)
        env = {"PATH": os.environ["PATH"], "F": f, "LAST": tops[-1], **{f"t{k + 1}": v for k, v in enumerate(tops)}}
        out = subprocess.run(["sh", "-c", sh], capture_output=True, text=True, env=env, timeout=20).stdout.strip()
        os.remove(f)
        return out
    home = next(c for c in sa_choose if "'home'" in str(c["conditions"]))
    load = next(c for c in sa_choose if "gallery_loading" in str(c["conditions"]))
    check("step shell: Enter on dashboard -> waits for the new page, prints it",
          run_step(enter, ["x/.ui.main.MainActivity", "x/.ui.main.MainActivity", "x/.ui.artist.ArtistCategoryActivity"]), "x/.ui.artist.ArtistCategoryActivity")
    check("step shell: launch from home skips the splash and prints the dashboard",
          run_step(home, ["launcherx/.Home", "x/.ui.main.SplashActivity", "x/.ui.main.SplashActivity", "x/.ui.main.MainActivity"]), "x/.ui.main.MainActivity")
    check("step shell: splash in front -> waits for it to go",
          run_step(load, ["x/.ui.main.SplashActivity", "x/.ui.main.MainActivity"]), "x/.ui.main.MainActivity")
check("start art never needs the Remote entity", "remote.send_command" in yaml.safe_dump(a["script"]["fresco_start_art"]), False)
sa_top = a["script"]["fresco_start_art"]["sequence"]
check("start art: ADB unavailable is a top-level gate that logs and stops", ([x.get("action") for x in sa_top[0]["then"] if "action" in x], any("stop" in x for x in sa_top[0]["then"]),
      render(sa_top[0]["if"][0]["value_template"], {ADBE: State("unavailable")}, now), render(sa_top[0]["if"][0]["value_template"], {ADBE: State("idle")}, now)),
      (["logbook.log"], True, "True", "False"))
sa_ends = {m: [x for x in art_m[m]["sequence"] if x.get("if") and any(y.get("action") == "logbook.log" for y in x["then"])] for m in art_m}
check("start art: every art method logs a reason when it gives up", {m: len(v) >= 1 for m, v in sa_ends.items()}, {"Screensaver": True, "Gallery app": True, "Custom app": True})
last_set = art_m["Gallery app"]["sequence"][-1]
check("Gallery: the backlight is set directly after the confirmed slideshow (no second ADB check)",
      (last_set["action"], last_set["data"]["require_art"], last_set["data"]["mark"]), ("script.fresco_set_picture_backlight", False, True))
gseq = art_m["Gallery app"]["sequence"]
noslide = next(x for x in gseq if x.get("if") and x["then"][-1] == {"stop": "no slideshow"})
check("Gallery: no slideshow -> log line and stop, backlight untouched", (gseq.index(noslide) < len(gseq) - 1,
      render(noslide["if"][0]["value_template"], {ADBE: State("idle", {"adb_response": R("com.mk.tv.gallery/.ui.ImagePlayActivity")})}, now),
      render(noslide["if"][0]["value_template"], {ADBE: State("idle", {"adb_response": R("com.netflix.ninja/.MainActivity")})}, now)),
      (True, "False", "True"))
# Gallery 3.01's auto power-off notice: after the slideshow is confirmed and before the backlight,
# one ADB command presses Enter (YES) only if the last ShutOff log line is a fresh PROMPT_SHOW.
prompt = gseq[gseq.index(noslide) + 1]
pcmd = prompt["data"]["command"]
check("Gallery: auto power-off notice step follows the slideshow check",
      (prompt["action"], "PROMPT_SHOW" in pcmd, "input keyevent 23" in pcmd, "-lt 60" in pcmd), ("androidtv.adb_command", True, True, True))
plog = gseq[gseq.index(noslide) + 2]
check("Gallery: a YES press is logged",
      (render(plog["if"][0]["value_template"], {ADBE: State("idle", {"adb_response": "fresco_prompt_yes"})}, now),
       render(plog["if"][0]["value_template"], {ADBE: State("idle", {"adb_response": ""})}, now), plog["then"][0]["action"]),
      ("True", "False", "logbook.log"))
import shutil, subprocess
if shutil.which("sh"):
    def run_prompt(line, age):
        # Swap the TV-only commands for fakes; the shell logic is what is tested.
        sh = pcmd.replace("sleep 0.7;", "").replace("sleep 0.3;", "").replace("logcat -d -v epoch -s ShutOff:*", f"printf '%s\\n' {line}") \
                 .replace("$(date +%s)", str(1765233200 + age)).replace("input keyevent 23", "true")
        return subprocess.run(["sh", "-c", sh], capture_output=True, text=True).stdout.strip()
    q = lambda *ls: " ".join("'" + l + "'" for l in ls)
    SHOW = "  1765233200.123  812  812 D ShutOff: PROMPT_SHOW page=ImagePlayActivity"
    SKIP = "  1765233200.213  812  812 D ShutOff: RESTORE_SKIP side=Gallery"   # seen live after PROMPT_SHOW, 2026-12-08
    YES = "  1765233203.000  812  812 D ShutOff: PROMPT_YES result=false"
    check("prompt shell: fresh PROMPT_SHOW (even with later lines) -> YES; old, answered, other or no log -> nothing",
          (run_prompt(q(SHOW), 5), run_prompt(q(SHOW, SKIP), 5), run_prompt(q(SHOW), 300),
           run_prompt(q(SHOW, SKIP, YES), 5), run_prompt(q(SKIP), 5), run_prompt("''", 5)),
          ("fresco_prompt_yes", "fresco_prompt_yes", "", "", "", ""))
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
res_if = next(x for x in res["actions"] if isinstance(x, dict) and x.get("if") and "app_id" in x["if"][0]["value_template"])
home = res_if["if"][0]["value_template"]
for app, want in (("com.google.android.apps.tv.launcherx", "True"), ("com.mk.tv.gallery", "True"),  # back in Gallery: one Enter
                  ("com.netflix.ninja", "False"), ("com.realtek.tv", "False"), (None, "False")):
    # the `if` is true when the resume must give up
    check(f"resume acts when {app} is in front", "False" if render(home, {"media_player.your_tv_remote_player": State("on", {"app_id": app} if app else {})}, now) == "True" else "True", want)
check("resume that gives up logs why and stops the run", ([x.get("action") for x in res_if["then"] if "action" in x], any("stop" in x for x in res_if["then"])), (["logbook.log"], True))

print("\n3h. Off automation reads the stay-on helper directly (15 min here)")
off = auto("Fresco - Off After Stay-On Time")
off_t = find_cond(off["conditions"], "last_changed")
for motion, mins, want in (("off", 14, "False"), ("off", 15, "True"), ("off", 40, "True"),
                           ("unavailable", 20, "True"),  # HomeKit drop must not keep the TV on
                           ("on", 40, "False")):
    s = {"binary_sensor.your_motion_sensor": State(motion, last_changed=now - timedelta(minutes=mins)),
         "input_number.fresco_stay_on": State("15")}
    check(f"motion {motion} for {mins} min", render(off_t, s, now), want)
for stay, mins, motion, want in (("30", 20, "off", "False"), ("30", 31, "off", "True"), ("1", 2, "off", "True"), ("240", 200, "off", "False"),
                                 ("unavailable", 14, "off", "False"), ("unavailable", 15, "off", "True")):  # unset helper -> 15
    s = {"binary_sensor.your_motion_sensor": State(motion, last_changed=now - timedelta(minutes=mins)), "input_number.fresco_stay_on": State(stay)}
    check(f"stay-on {stay}, motion {motion} for {mins} min", render(off_t, s, now), want)
check("off reads input_number.fresco_stay_on", "input_number.fresco_stay_on" in off_t, True)
off_choose = next(x for x in off["actions"] if "choose" in x)
check("off uses ADB SLEEP when ADB is up", render(off_choose["choose"][0]["sequence"][0]["data"]["command"], {}, now), "input keyevent 223")

print("\n3j. Showing-art and off-eligible guards")
ids = "com.mk.tv.gallery,com.google.android.apps.tv.dreamx,com.android.systemui"
art_t, elig_t = tmpl(a, "binary_sensor", "Fresco showing art"), tmpl(a, "binary_sensor", "Fresco off eligible")
for app, lst, want_art, want_elig in (("com.mk.tv.gallery", ids, "True", "True"),
                                      ("com.google.android.apps.tv.launcherx", ids, "False", "True"),
                                      ("com.netflix.ninja", ids, "False", "False"),
                                      (None, ids + ",", "False", "False"),     # trailing comma + no app_id
                                      (None, "", "False", "False")):          # empty list + no app_id
    s = {"media_player.your_tv_remote_player": State("on", {"app_id": app} if app else {}), "input_text.fresco_art_app_ids": State(lst)}
    got_art = render(art_t, s, now)
    s["binary_sensor.fresco_showing_art"] = State("on" if got_art == "True" else "off")
    check(f"app={app} list={'(empty)' if not lst else '...' + lst[-12:]}", (got_art, render(elig_t, s, now)), (want_art, want_elig))

print("\n3k. Motion-on: 'TV is off' condition and trigger")
mon = auto("Fresco - Motion On")
check("trigger ignores unavailable -> on", sorted(mon["triggers"][0].get("not_from", [])), ["unavailable", "unknown"])
tv_off = find_cond(mon["conditions"], "media_player.your_tv_adb_player")
TKO = lambda h1="off", h2="off", h3="off", oth="off", apps="off": {
    "input_boolean.fresco_takeover_hdmi1": State(h1), "input_boolean.fresco_takeover_hdmi2": State(h2), "input_boolean.fresco_takeover_hdmi3": State(h3),
    "input_boolean.fresco_takeover_other_input": State(oth), "input_boolean.fresco_takeover_apps": State(apps),
    "input_text.fresco_art_app_ids": State("com.mk.tv.gallery,com.google.android.apps.tv.dreamx,com.android.systemui")}
for tv, adb, want in (("off", "playing", "True"), ("unavailable", "playing", "False"), ("unavailable", "paused", "False"),
                      ("unknown", "off", "True"), ("unavailable", "standby", "True"),
                      ("on", "off", "False"), ("unavailable", "unavailable", "True")):
    s_ = {"media_player.your_tv_remote_player": State(tv), "media_player.your_tv_adb_player": State(adb), **TKO(h1="on", h2="on", h3="on", oth="on", apps="on")}
    check(f"tv={tv} adb={adb} (TV with no app_id and all switches on)", render(tv_off, s_, now), want)
# TV already on: only an input / app whose switch is on, never home or art
for app, sw, want in (("com.realtek.tv", dict(h2="on"), "True"), ("com.realtek.tv", dict(), "False"), ("com.realtek.tv", dict(apps="on"), "False"),
                      ("com.realtek.tv", dict(oth="on"), "True"),
                      ("com.netflix.ninja", dict(apps="on"), "True"), ("com.netflix.ninja", dict(h1="on", h2="on", h3="on", oth="on"), "False"),
                      ("com.google.android.apps.tv.launcherx", dict(h1="on", h2="on", h3="on", oth="on", apps="on"), "False"),
                      ("com.mk.tv.gallery", dict(h1="on", h2="on", h3="on", oth="on", apps="on"), "False"),
                      ("com.google.android.apps.tv.dreamx", dict(apps="on"), "False"), (None, dict(apps="on", h1="on"), "False")):
    s_ = {"media_player.your_tv_remote_player": State("on", {"app_id": app} if app else {}), "media_player.your_tv_adb_player": State("playing"), **TKO(**sw)}
    check(f"TV on, app_id={app}, switches {sw or 'all off'}", render(tv_off, s_, now), want)
check("Cast entity not used anywhere", "media_player.cast" in yaml.safe_dump(a), False)
check("brightness automation ignores restart", sorted(auto("Fresco - Apply Scheduled Backlight")["triggers"][0].get("not_from", [])), ["unavailable", "unknown"])
check("brightness automation ignores going unavailable too (template reload)", sorted(auto("Fresco - Apply Scheduled Backlight")["triggers"][0].get("not_to", [])), ["unavailable", "unknown"])

print("\n3i. Load-defaults script: render every action, check the values, never touch the master switch")
DEV_STEPS = a["script"]["fresco_load_device_defaults"]["sequence"]
check("load defaults calls the device-defaults script exactly once", [x["action"] for x in a["script"]["fresco_load_defaults"]["sequence"]].count("script.fresco_load_device_defaults"), 1)
ld = [y for x in a["script"]["fresco_load_defaults"]["sequence"] for y in (DEV_STEPS if x["action"] == "script.fresco_load_device_defaults" else [x])]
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
    "input_boolean.fresco_resume_enabled": True,
    "input_boolean.fresco_takeover_hdmi1": False, "input_boolean.fresco_takeover_hdmi2": False, "input_boolean.fresco_takeover_hdmi3": False,
    "input_boolean.fresco_takeover_other_input": True, "input_boolean.fresco_takeover_apps": False,
    "input_text.fresco_home_app_ids": "com.google.android.apps.tv.launcherx,com.google.android.tvlauncher", "input_text.fresco_gallery_package": "com.mk.tv.gallery",
    "input_text.fresco_gallery_launch": "com.mk.tv.gallery/.ui.main.SplashActivity", "input_text.fresco_screensaver_package": "com.google.android.apps.tv.dreamx",
    "input_text.fresco_input_app_id": "com.realtek.tv", "input_text.fresco_input_source_command": "settings get global current_source",
    "input_text.fresco_wake_command": "input keyevent 224", "input_text.fresco_sleep_command": "input keyevent 223",
    "input_boolean.fresco_health_alerts_enabled": True, "input_number.fresco_health_battery_low": 20.0,
    "input_number.fresco_health_battery_critical": 10.0, "input_number.fresco_health_silent_hours": 6.0,
    "input_number.fresco_pause_hours": 2.0, "input_boolean.fresco_pause_on_manual_off": True})
check("defaults script never touches the master switch", "fresco_automation_enabled" in yaml.safe_dump(a["script"]["fresco_load_defaults"]), False)
check("defaults script leaves the manual slider alone", "fresco_manual_backlight" in yaml.safe_dump(a["script"]["fresco_load_defaults"]), False)

print("\n3m. Removed entities are gone")
REMOVED = ["fresco_block", "fresco_sky", "fresco_room_dim", "fresco_room_dark", "fresco_overcast_lux", "fresco_dark_lux",
           "fresco_schedule_block", "fresco_stay_on_minutes", "fresco_load_default_schedule", "load default schedule",
           "start_today", "sky detection", "New-FrescoBlocks", "fresco_art_blocks"]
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
EXTERNAL = ("sensor.your_", "binary_sensor.your_", "media_player.your_", "remote.your_", "notify.your_", "script.turn_on", "automation.trigger")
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
first_run = [c for c in first if c.get("type") == "conditional" and c["conditions"][0].get("condition") == "numeric_state"]
check("Control view: first section starts with master, art method, manual slider, read button (a first-run hint card and the Show tips tile may sit after the heading)",
      [c.get("entity") for c in first if c.get("type") != "conditional" and c.get("entity") != "input_boolean.fresco_show_tips"][1:5],
      ["input_boolean.fresco_automation_enabled", "input_select.fresco_art_method", "input_number.fresco_manual_backlight", "script.fresco_read_backlight"])
check("Control view: one first-run hint, a conditional markdown card right after the heading",
      (len(first_run), first.index(first_run[0]) if first_run else None, first_run[0]["card"]["type"] if first_run else None), (1, 1, "markdown"))
fr_c = first_run[0]["conditions"] if first_run else []
check("first-run hint shows only while lux low and lux high both hold the unset minimum (numeric_state below 1.5)",
      sorted((c["condition"], c["entity"], c["below"]) for c in fr_c),
      [("numeric_state", "input_number.fresco_lux_high", 1.5), ("numeric_state", "input_number.fresco_lux_low", 1.5)])
check("first-run hint: unset helpers are at their minimum 1 (no initial), Load defaults sets lux 10 / 500 so the hint goes away",
      (a["input_number"]["fresco_lux_low"]["min"], a["input_number"]["fresco_lux_high"]["min"], "initial" in a["input_number"]["fresco_lux_low"], "initial" in a["input_number"]["fresco_lux_high"],
       got_vals["input_number.fresco_lux_low"] >= 1.5, got_vals["input_number.fresco_lux_high"] >= 1.5), (1, 1, False, False, True, True))
check("first-run hint names the button and the Status tab (and not a script id)",
      ("Load defaults" in first_run[0]["card"]["content"], "Status tab" in first_run[0]["card"]["content"], "fresco_load" in first_run[0]["card"]["content"]), (True, True, False))
btns = [c for c in all_cards(dd) if c.get("type") == "button"]
check("dashboard: exactly one button card, Load defaults, confirmed, at the end of the Status view (Debug uses tiles; only a tips card may follow it)",
      ([b["tap_action"]["perform_action"] for b in btns], all("confirmation" in b["tap_action"] for b in btns), [c for c in views[3]["sections"][-1]["cards"] if c.get("type") != "conditional"][-1] is btns[0] if btns else None),
      (["script.fresco_load_defaults"], True, True))
check("dashboard: load defaults is run from one card in the four everyday views",
      sum(1 for v in views[:4] for c in all_cards(v) if "fresco_load_defaults" in yaml.safe_dump(c)), 1)
def custom_cards(o):
    if isinstance(o, dict):
        if str(o.get("type", "")).startswith("custom:"):
            yield o["type"]
        for v in o.values():
            yield from custom_cards(v)
    elif isinstance(o, list):
        for v in o:
            yield from custom_cards(v)


check("dashboard: the only custom card is one apexcharts-card, on the Light tab",
      (list(custom_cards(dd)), list(custom_cards(views[1]))), (["custom:apexcharts-card"], ["custom:apexcharts-card"]))


def find_custom(o):
    if isinstance(o, dict):
        if o.get("type") == "custom:apexcharts-card":
            yield o
        for v in o.values():
            yield from find_custom(v)
    elif isinstance(o, list):
        for v in o:
            yield from find_custom(v)


chart = next(find_custom(dd))
check("chart: four series from the curve sensor, every data_generator guards missing attributes and maps into the time span (start/end)",
      ([x["entity"] for x in chart["series"]], all("|| []" in x["data_generator"] and "start.getTime()" in x["data_generator"] and "end.getTime()" in x["data_generator"] for x in chart["series"])),
      (["sensor.fresco_backlight_curve"] * 4, True))
check("chart: graph span 1 h, five ticks (one per decade of the 5-decade axis)", (chart["graph_span"], chart["apex_config"]["xaxis"]["tickAmount"]), ("1h", 5))
check("dashboard shows window enabled/start/end for both windows", sorted(e for e in used if "quiet" in e),
      sorted([f"input_boolean.fresco_quiet{n}_enabled" for n in (1, 2)] + [f"input_datetime.fresco_quiet{n}_{e}" for n in (1, 2) for e in ("start", "end")]))
pk = set(re.findall(r"\b(?:input_\w+|sensor|binary_sensor|script|automation)\.fresco_\w+", ART_RAW))
check("every fresco_ entity named in the package exists (quiet-window names are built in a loop)", sorted(e for e in pk if e not in known and not e.endswith(("fresco_quiet", "_"))), [])

print("\n3o. Debug tab and debug scripts")
dbg = views[4]
check("Debug view: title, path, sections", (dbg["title"], dbg["path"], dbg["type"]), ("Debug", "debug", "sections"))
DSCR = {k: v for k, v in a["script"].items() if k.startswith("fresco_debug_")}
check("debug scripts present", sorted(DSCR), sorted("fresco_debug_" + n for n in ("show_screen", "set_backlight", "wake", "sleep", "home", "back", "open_gallery", "health_test")))
check("debug helpers present, ids prefixed fresco_debug_ (level 0-100, screen text max 255)",
      (a["input_number"]["fresco_debug_level"]["min"], a["input_number"]["fresco_debug_level"]["max"], a["input_text"]["fresco_debug_screen"]["max"]), (0, 100, 255))
# Every template in every debug script renders without error.
dstore = {ADBE: State("idle", {"adb_response": R("com.mk.tv.gallery/.ui.ImagePlayActivity")}), "input_number.fresco_debug_level": State("40.0"),
          "media_player.your_tv_remote_player": State("on", {"app_id": "com.mk.tv.gallery"})}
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
check("wake is ADB keycode 224, sleep keycode 223, open Gallery is one am start (helpers empty: built-in defaults)",
      ([render(c, {}, at(12, 0)) for c in cmds["fresco_debug_wake"]], [render(c, {}, at(12, 0)) for c in cmds["fresco_debug_sleep"]],
       [render(c, {}, at(12, 0)) for c in cmds["fresco_debug_open_gallery"]]),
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
check("show-screen: dumpsys's 'Broken pipe' noise after the answer is not shown",
      shown("topResumedActivity=ActivityRecord{b4f0f92 u0 com.google.android.apps.tv.launcherx/.home.HomeActivity t562}\n"
            "Failed to write while dumping service activity: Broken pipe"),
      "12:00:00 topResumedActivity=ActivityRecord{b4f0f92 u0 com.google.android.apps.tv.launcherx/.home.HomeActivity t562}")
check("show-screen: only the noise is a missing answer", shown("Failed to write while dumping service activity: Broken pipe"),
      "12:00:00 (no answer from the TV)")
check("show-screen: a 1000 character reply is cut to 255", len(shown("x" * 1000)), 255)
check("show-screen: never longer than the helper's maximum", len(shown("ab\r\n" * 200)) <= a["input_text"]["fresco_debug_screen"]["max"], True)
check("show-screen: a short reply is not padded", len(shown("abc")), len("12:00:00 abc"))
# Nothing else uses the debug items.
check("no automation references a debug script or helper", "fresco_debug" in yaml.safe_dump(a["automation"]), False)
check("no non-debug script references a debug script or helper",
      [k for k, v in a["script"].items() if not k.startswith("fresco_debug_") and "fresco_debug" in yaml.safe_dump(v)], [])
check("no template sensor reads a debug helper", "fresco_debug" in yaml.safe_dump(a["template"]), False)
check("debug scripts touch only the two debug helpers (they only READ the device-setting helpers for wake, sleep and the Gallery launch; the sleep one also stamps the package-sleep time)",
      sorted({e for v in DSCR.values() for e in re.findall(r"\b(?:input_\w+|automation)\.fresco_\w+", yaml.safe_dump(v))}
             - {"input_text.fresco_wake_command", "input_text.fresco_sleep_command", "input_text.fresco_gallery_launch", "input_datetime.fresco_last_auto_off"}),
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
SCRIPTS_ON_TAB = {"script.fresco_" + n for n in ("start_art", "apply_brightness", "restore_backlight", "read_backlight", "load_defaults", "detect_input", "learn_check")} | {"script." + k for k in DSCR}
check("every script has a button on the Debug tab", sorted(SCRIPTS_ON_TAB - set(by_action)), [])
check("fresco_start_art has both takeover variants", sorted(str(t["data"]["takeover"]) for _, t in by_action["script.fresco_start_art"]), ["False", "True"])
AUTOS = ["automation.fresco_motion_on", "automation.fresco_off_after_stay_on_time", "automation.fresco_apply_scheduled_backlight",
         "automation.fresco_restore_normal_backlight_after_art", "automation.fresco_remember_gallery_at_shutdown",
         "automation.fresco_resume_gallery_on_power_on", "automation.fresco_set_manual_backlight", "automation.fresco_read_tv_input",
         "automation.fresco_sensor_health_alert", "automation.fresco_sensor_health_recovery", "automation.fresco_learning_poll"]
trig = {}
for card, t in by_action["automation.trigger"]:
    trig.setdefault(t["target"]["entity_id"], []).append(t["data"]["skip_condition"])
check("health automations have no Force button (a force would not skip the 'due' check, so it adds nothing)",
      [e for e in ("automation.fresco_sensor_health_alert", "automation.fresco_sensor_health_recovery") if True in trig.get(e, [])], [])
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
             or pa == "script.fresco_debug_health_test"
             or (pa == "script.fresco_start_art" and t["data"]["takeover"] is True)
             or (pa == "automation.trigger" and (t["data"]["skip_condition"] is True
                                                 or t["target"]["entity_id"] in ("automation.fresco_motion_on", "automation.fresco_off_after_stay_on_time",
                                                                                   "automation.fresco_sensor_health_alert", "automation.fresco_sensor_health_recovery"))))
    if risky and not t.get("confirmation", {}).get("text"):
        unconf.append((pa, card.get("name")))
check("sleep, wake, test backlight, load defaults, takeover start, every force and motion-on/off run have a confirmation", unconf, [])
check("every automation.trigger button sets skip_condition explicitly", [t for _, t in by_action["automation.trigger"] if not isinstance(t["data"].get("skip_condition"), bool)], [])
check("read-only tests come first on the tab",
      [c.get("entity") for c in dbg["sections"][0]["cards"] if c["type"] == "tile" and c.get("entity") != "input_boolean.fresco_show_tips"], ["script.fresco_debug_show_screen", "script.fresco_read_backlight", "script.fresco_detect_input"])
check("Debug tab has a 3 hour logbook and the traces note",
      ([c["hours_to_show"] for c in all_cards(dbg) if c["type"] == "logbook"], "Traces" in yaml.safe_dump(dbg)), ([3], True))
lb = next(c for c in all_cards(dbg) if c["type"] == "logbook")
check("logbook covers every script and automation on the tab", sorted((SCRIPTS_ON_TAB | set(AUTOS)) - set(lb["target"]["entity_id"])), [])
rows = [e for c in dbg["sections"][1]["cards"] if c["type"] == "entities" for e in c["entities"]]
check("live panel: every script and automation row shows last-triggered",
      sorted(e["entity"] for e in rows if e.get("secondary_info") != "last-triggered" and e["entity"].split(".")[0] in ("script", "automation")), [])
check("live panel lists all scripts and automations", sorted((SCRIPTS_ON_TAB | set(AUTOS)) - {e["entity"] for e in rows}), [])
check("live panel shows TV, motion, lux, smoothed lux, target, auto-on, showing art, overridden, resume pending, TV backlight slider",
      sorted({"media_player.your_tv_remote_player", "binary_sensor.your_motion_sensor", "sensor.your_lux_sensor", "sensor.fresco_lux_smoothed", "sensor.fresco_backlight_level",
              "binary_sensor.fresco_auto_on_allowed_now", "binary_sensor.fresco_showing_art", "input_boolean.fresco_backlight_overridden",
              "input_boolean.fresco_resume_pending", "input_number.fresco_manual_backlight", "sensor.fresco_current_input"} - {e["entity"] for e in rows}), [])
check("live panel shows the detected input with its takeover and source attributes",
      sorted((e.get("attribute") or "") for e in rows if e["entity"] == "sensor.fresco_current_input"), ["", "source", "takeover"])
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
                   "Wake TV", "Sleep TV", "HOME key", "Open Gallery", "The normal flow", "Traces", "Read TV input",
                   "Send test alert", "Sensor health alert", "Sensor health recovery", "Check the TV for a manual backlight change", "Learning poll") if not any(f"**{w}" in c["content"] for c in md_dbg)], [])
check("Debug tab uses built-in cards only", sorted({c["type"] for c in all_cards(dbg)} - {"heading", "markdown", "tile", "entities", "logbook", "attribute", "simple-entity"}), [])
check("Debug tab: only the load-defaults tile can overwrite settings",
      sorted(t["perform_action"] for _, t in dbg_taps if "load_defaults" in t["perform_action"]), ["script.fresco_load_defaults"])


print("\n3p. Sensor health: status sensor, alert triggers, reminders, messages, delivery, recovery")
import ast

HNOW = at(12, 0)
LUXE, MOT, BAT = "sensor.your_lux_sensor", "binary_sensor.your_motion_sensor", "sensor.your_battery_sensor"
HSTAT = "sensor.fresco_health_status"
status_ent = next(e for g in a["template"] for e in g.get("sensor", []) if e["name"] == "Fresco health status")
st_t = status_ent["state"]
ok_ent = next(e for g in a["template"] for e in g.get("binary_sensor", []) if e["name"] == "Fresco health ok")
KINDS = ("offline", "silent", "battery_low", "battery_critical")
KIND_OF = {"Offline": "offline", "Silent": "silent", "Battery low": "battery_low", "Battery critical": "battery_critical"}


def hstore(lux_age=0.1, mot_age=0.1, bat_age=0.1, batt="100.0", lux="21", mot="off", limit="6", low="20", crit="10"):
    """The sensor's three entities (ages in hours since last_reported) and the three threshold helpers."""
    s_ = {LUXE: State(lux, last_reported=HNOW - timedelta(hours=lux_age)),
          MOT: State(mot, last_reported=HNOW - timedelta(hours=mot_age)),
          BAT: State(batt, last_reported=HNOW - timedelta(hours=bat_age))}
    for k, v in (("silent_hours", limit), ("battery_low", low), ("battery_critical", crit)):
        if v is not None:
            s_[f"input_number.fresco_health_{k}"] = State(v)
    return s_


def hstatus(**kw):
    return render(st_t, hstore(**kw), HNOW)


check("status: a fresh report, battery 100 -> OK", hstatus(), "OK")
check("status: the newest of the three reports counts (light 7 h old, motion 7 h, battery fresh) -> OK",
      hstatus(lux_age=7, mot_age=7, bat_age=0.5), "OK")
check("status: light 7 h, motion 9 h, battery 8 h old (all quiet) -> Silent", hstatus(lux_age=7, mot_age=9, bat_age=8), "Silent")
check("status: report 5.9 h old -> OK (limit 6 h)", hstatus(lux_age=5.9, mot_age=5.9, bat_age=5.9), "OK")
check("status: report 6.1 h old -> Silent", hstatus(lux_age=6.1, mot_age=6.1, bat_age=6.1), "Silent")
check("status: limit edited to 3 h, 4 h old -> Silent", hstatus(lux_age=4, mot_age=4, bat_age=4, limit="3"), "Silent")
check("status: limit edited to 12 h, 7 h old -> OK", hstatus(lux_age=7, mot_age=7, bat_age=7, limit="12"), "OK")
check("status: silent-hours helper unset -> 6 h default (7 h old is Silent)", hstatus(lux_age=7, mot_age=7, bat_age=7, limit=None), "Silent")
check("status: silent-hours helper unset -> 5 h old is OK", hstatus(lux_age=5, mot_age=5, bat_age=5, limit=None), "OK")
for b, want in (("25", "OK"), ("20", "OK"), ("19", "Battery low"), ("10", "Battery low"), ("9", "Battery critical"), ("0", "Battery critical"),
                ("100", "OK"), ("100.0", "OK"), ("unavailable", "OK"), ("unknown", "OK"), ("", "OK")):
    check(f"status: battery {b!r}, fresh reports", hstatus(batt=b), want)
check("status: battery 15 with low 30 -> Battery low", hstatus(batt="15", low="30"), "Battery low")
check("status: battery 15 with critical 20 -> Battery critical", hstatus(batt="15", crit="20"), "Battery critical")
check("status: thresholds unset -> 20 / 10 defaults (19 low, 9 critical, 25 ok)",
      (hstatus(batt="19", low=None, crit=None), hstatus(batt="9", low=None, crit=None), hstatus(batt="25", low=None, crit=None)),
      ("Battery low", "Battery critical", "OK"))
check("status: silent beats a low battery", hstatus(lux_age=8, mot_age=8, bat_age=8, batt="5"), "Silent")
check("status: light unavailable -> Offline", hstatus(lux="unavailable"), "Offline")
check("status: motion unavailable -> Offline", hstatus(mot="unavailable"), "Offline")
check("status: offline beats silent and battery", hstatus(lux="unavailable", lux_age=9, mot_age=9, bat_age=9, batt="3"), "Offline")
check("status: motion 'on' (no report for hours otherwise) is fine", hstatus(mot="on"), "OK")
check("status: light 'unknown' is not offline (only unavailable is)", hstatus(lux="unknown"), "OK")
check("status: none of the three entities exist -> OK, no error", render(st_t, {}, HNOW), "OK")
check("status: battery entity missing, others fresh -> OK",
      render(st_t, {k: v for k, v in hstore().items() if k != BAT}, HNOW), "OK")
check("status: hours_since_report attribute", render(status_ent["attributes"]["hours_since_report"], hstore(lux_age=7, mot_age=9, bat_age=8), HNOW), "7.0")
check("status: hours_since_report with nothing known is 0", render(status_ent["attributes"]["hours_since_report"], {}, HNOW), "0")
check("status: battery attribute text", [render(status_ent["attributes"]["battery"], hstore(batt=b), HNOW) for b in ("100.0", "18.4", "unavailable")],
      ["100 %", "18 %", "n/a"])
check("health ok sensor is on only for OK", [render(ok_ent["state"], {HSTAT: State(v)}, HNOW) for v in ("OK", "Offline", "Silent", "Battery low", "Battery critical")],
      ["True", "False", "False", "False", "False"])
check("health sensors have unique ids", (status_ent["unique_id"], ok_ent["unique_id"]), ("fresco_health_status", "fresco_health_ok"))

# ---- helpers
HI = a["input_number"]
check("helpers: silent hours 1-72 h, battery low and critical 1-100 %, no initial",
      [(HI[k]["min"], HI[k]["max"], HI[k]["unit_of_measurement"], "initial" in HI[k]) for k in ("fresco_health_silent_hours", "fresco_health_battery_low", "fresco_health_battery_critical")],
      [(1, 72, "h", False), (1, 100, "%", False), (1, 100, "%", False)])
check("helpers: alerts switch exists with no initial", ("fresco_health_alerts_enabled" in a["input_boolean"], "initial" in a["input_boolean"]["fresco_health_alerts_enabled"]), (True, False))
check("helpers: four sent-time input_numbers (epoch seconds, minimum 0 = none, no initial), no health input_datetime",
      (sorted((k, v["min"], "initial" in v) for k, v in HI.items() if k.endswith("_sent")),
       [k for k in a["input_datetime"] if "health" in k]),
      (sorted((f"fresco_health_{k}_sent", 0, False) for k in KINDS), []))
check("the sent-time maximum is beyond year 2100 (epoch seconds fit)", [HI[f"fresco_health_{k}_sent"]["max"] > 4102444800 - 1 for k in KINDS], [True] * 4)
dflt = yaml.safe_dump(a["script"]["fresco_load_defaults"])
check("defaults script sets the alerts switch on and never turns it off",
      ("input_boolean.turn_on" in [s_["action"] for s_ in ld if s_["target"]["entity_id"] == "input_boolean.fresco_health_alerts_enabled"],
       [s_["action"] for s_ in ld if s_["target"]["entity_id"] == "input_boolean.fresco_health_alerts_enabled"]),
      (True, ["input_boolean.turn_on"]))
check("defaults script does NOT touch the four sent-time helpers (resetting could re-alert a problem that is still open)",
      ([k for k in got_vals if k.endswith("_sent")], "_sent" in dflt), ([], False))
check("defaults script still never touches the master switch", "fresco_automation_enabled" in dflt, False)

# ---- alert automation: triggers
al = auto("Fresco - Sensor Health Alert")
rc = auto("Fresco - Sensor Health Recovery")


def minutes(hms):
    h_, m_, s_ = (int(x) for x in hms.split(":"))
    return h_ * 60 + m_ + s_ / 60


offs = [t for t in al["triggers"] if t.get("id") == "offline"]
check("offline triggers: light and motion, state trigger to unavailable",
      sorted((t["trigger"], t["entity_id"], t["to"]) for t in offs),
      sorted([("state", LUXE, "unavailable"), ("state", MOT, "unavailable")]))
check("offline triggers wait at least 10 minutes (for:), so a ZHA blip or restart is no alert", [minutes(t["for"]) >= 10 for t in offs], [True, True])
check("offline triggers ignore a change from unavailable or unknown (restart / unavailable to unavailable)",
      [sorted(t["not_from"]) for t in offs], [["unavailable", "unknown"]] * 2)
check("other triggers: status change to Silent / Battery low / Battery critical, and a 5 minute sweep",
      [(t["trigger"], sorted(t["to"]) if "to" in t else t["minutes"]) for t in al["triggers"] if t.get("id") != "offline"],
      [("state", ["Battery critical", "Battery low", "Silent"]), ("time_pattern", "/5")])
check("every status value the trigger names is one the sensor can produce",
      sorted(set(next(t for t in al["triggers"] if t.get("id") == "status")["to"]) - {"Offline", "Silent", "Battery low", "Battery critical", "OK"}), [])
check("alert is gated on the alerts switch only (never on the master switch)",
      ([c["entity_id"] for c in al["conditions"]], "fresco_automation_enabled" in yaml.safe_dump([al, rc, a["script"]["fresco_health_notify"], a["script"]["fresco_debug_health_test"]])),
      (["input_boolean.fresco_health_alerts_enabled"], False))
check("recovery is not gated (resets and dismissals run even with alerts off)", "conditions" in rc, False)
check("health automations and scripts never touch the TV",
      [w for w in ("media_player", "androidtv", "remote.", "adb_command", "set_picture_backlight") if w in yaml.safe_dump([al, rc, a["script"]["fresco_health_notify"], a["script"]["fresco_debug_health_test"]])], [])
check("both health automations queue and ignore overflow", [(x["mode"], x["max_exceeded"]) for x in (al, rc)], [("queued", "silent")] * 2)


# ---- alert automation: which problem, and is an alert due (never alerted / 24 h reminder)
def evalvars(vars_, store, now_, **ctx0):
    ctx = dict(ctx0)
    for k, v in vars_.items():
        if isinstance(v, str) and ("{{" in v or "{%" in v):
            out = render(v, store, now_, **ctx)
            try:
                val = ast.literal_eval(out)
            except (ValueError, SyntaxError):
                val = out
        else:
            val = v
        ctx[k] = val
    return ctx


def dstore(**sent_hours_ago):
    """The four sent-time helpers: epoch seconds, 0.0 = never (a new input_number starts at its minimum, 0)."""
    d = {}
    for k in KINDS:
        h_ = sent_hours_ago.get(k)
        d[f"input_number.fresco_health_{k}_sent"] = State("0.0" if h_ is None else str(float(int(HNOW.timestamp() - h_ * 3600))))
    return d


def due(status, trig="sweep", status_age_min=60, batt="18", **sent):
    st_ = dstore(**sent)
    st_[HSTAT] = State(status, last_changed=HNOW - timedelta(minutes=status_age_min))
    st_[BAT] = State(batt)
    ctx = evalvars(al["actions"][0]["variables"], st_, HNOW, trigger={"id": trig})
    return ctx["kind"], ctx["due"]


check("OK status: no kind, nothing due", due("OK"), ("", False))
for status, kind in KIND_OF.items():
    check(f"{status}: first time -> due", due(status), (kind, True))
    check(f"{status}: alerted 1 h ago -> not due (never twice in a row)", due(status, **{kind: 1}), (kind, False))
    check(f"{status}: alerted 23.9 h ago -> not due", due(status, **{kind: 23.9}), (kind, False))
    check(f"{status}: alerted exactly 24 h ago -> reminder due", due(status, **{kind: 24}), (kind, True))
    check(f"{status}: alerted 30 h ago -> reminder due", due(status, **{kind: 30}), (kind, True))
check("a different problem is not blocked by an earlier alert (Silent after Offline 1 h ago)", due("Silent", offline=1), ("silent", True))
check("critical battery alerts even though the low alert went out 1 h ago", due("Battery critical", battery_low=1), ("battery_critical", True))
check("sweep finds Offline after 5 min only -> not yet (needs 10 min)", due("Offline", status_age_min=5), ("offline", False))
check("sweep finds Offline after 11 min -> due (catches an outage across an HA restart)", due("Offline", status_age_min=11), ("offline", True))
check("the 10 minute trigger itself is trusted even if the status is 9 s younger", due("Offline", trig="offline", status_age_min=0.15), ("offline", True))
check("the 10 minute trigger finding the sensor back (OK) does nothing", due("OK", trig="offline"), ("", False))
check("silent from the status trigger needs no age", due("Silent", trig="status", status_age_min=0.1), ("silent", True))
check("reminder interval is 24 hours", al["actions"][0]["variables"]["remind_hours"], 24)
check("the due check is a top-level condition (a gate, not inside an if)",
      [x for x in al["actions"][:3] if x.get("condition") == "template" and x["value_template"] == "{{ due }}"] != [], True)
# the Silent problem seen at HA start: the sensor 'last_reported' resets at start, so the clock restarts then (documented)

# ---- alert automation: messages and notification ids per alert type
vars2 = al["actions"][2]["variables"]
check("alert actions are: variables, due gate, variables (texts), notify", [next(iter(x)) for x in al["actions"]], ["variables", "condition", "variables", "action"])


def texts(kind, batt="18.4", hours="7.2", limit="6", low="20", crit="10"):
    st_ = hstore(batt=batt, limit=limit, low=low, crit=crit)
    st_[HSTAT] = State("x", {"hours_since_report": float(hours)})
    st_[BAT] = State(batt)
    return evalvars(vars2, st_, HNOW, kind=kind)


T = {k: texts(k) for k in KINDS}
T["battery_critical"] = texts("battery_critical", batt="8.2")
check("message templates render with no error and nothing is left unrendered",
      [(k, "{{" in v["message"] or "{%" in v["message"] or v["message"].strip() == "" or v["title"] == "") for k, v in T.items()],
      [(k, False) for k in KINDS])
check("titles", {k: v["title"] for k, v in T.items()},
      {"offline": "Fresco sensor OFFLINE", "silent": "Fresco sensor SILENT", "battery_low": "Fresco sensor battery low", "battery_critical": "Fresco sensor battery CRITICAL"})
check("offline message says what is affected and what to do",
      all(w in T["offline"]["message"] for w in ("over 10 minutes", "TV will not wake", "backlight", "Check the sensor's battery", "binary_sensor.your_motion_sensor")), True)
check("silent message: hours, limit, what is affected, what to do",
      all(w in T["silent"]["message"] for w in ("7.2 hours", "limit is 6", "still shows as available", "TV may not wake", "Press the sensor's button")), True)
check("battery low message: level, limit, what to do", all(w in T["battery_low"]["message"] for w in ("at 18 %", "below 20 %", "Replace the battery soon")), True)
check("battery critical message: stronger, level, limit, what to do",
      all(w in T["battery_critical"]["message"] for w in ("CRITICAL at 8 %", "below 10 %", "Replace the battery now")), True)
check("battery messages follow edited thresholds (low 30, critical 15)",
      ("below 30 %" in texts("battery_low", low="30")["message"], "below 15 %" in texts("battery_critical", batt="9", crit="15")["message"]), (True, True))
check("silent message follows the edited limit (12 h)", "limit is 12" in texts("silent", limit="12", hours="13.0")["message"], True)
check("the four messages are all different", len({v["message"] for v in T.values()}), 4)
check("notification ids are per alert type (battery critical has its own id, so it cannot linger under battery low)",
      {k: v["notification_id"] for k, v in T.items()},
      {"offline": "fresco_health_offline", "silent": "fresco_health_silent", "battery_low": "fresco_health_battery", "battery_critical": "fresco_health_battery_critical"})
check("offline, silent, both battery, back and test ids all differ",
      len({"fresco_health_offline", "fresco_health_silent", "fresco_health_battery", "fresco_health_battery_critical", "fresco_health_back", "fresco_health_test"}), 6)
call = al["actions"][3]
check("alert hands everything to the one delivery script", (call["action"], sorted(call["data"])), ("script.fresco_health_notify", ["kind", "message", "notification_id", "title"]))

# ---- delivery script
nt = a["script"]["fresco_health_notify"]
nseq = nt["sequence"]
pn = [x for x in nseq if x.get("action") == "persistent_notification.create"]
push = [x for x in nseq if str(x.get("action", "")).startswith("notify.")]
check("delivery: one persistent notification and one push", (len(pn), len(push)), (1, 1))
check("delivery: push goes through notify.your_phone_notify with continue_on_error", [(x["action"], x.get("continue_on_error")) for x in push],
      [("notify.your_phone_notify", True)])
check("delivery: the persistent notification is created before the push", nseq.index(pn[0]) < nseq.index(push[0]), True)
check("delivery: the persistent notification does not use continue_on_error (it is the one that must work)", "continue_on_error" in pn[0], False)
check("delivery: persistent notification id comes from notification_id; the push tag is the same id (a repeat replaces)",
      (render(pn[0]["data"]["notification_id"], {}, HNOW, notification_id="fresco_health_silent"),
       render(push[0]["data"]["data"]["tag"], {}, HNOW, notification_id="fresco_health_silent")), ("fresco_health_silent", "fresco_health_silent"))
check("delivery: title and message reach both",
      [(render(x["data"]["title"], {}, HNOW, title="T1"), render(x["data"]["message"], {}, HNOW, message="M1")) for x in (pn[0], push[0])],
      [("T1", "M1")] * 2)
check("delivery: queued so two alerts never interleave", (nt["mode"], nt["max"]), ("queued", 5))
mark = nseq[0]
check("delivery: first step records the send time, only for the four kinds",
      ([render(mark["if"][0]["value_template"], {}, HNOW, kind=k) for k in KINDS + ("", "test", "x")], render(mark["if"][0]["value_template"], {}, HNOW)),
      (["True"] * 4 + ["False"] * 3, "False"))
for k in KINDS:
    tgt = render(mark["then"][0]["target"]["entity_id"], {}, HNOW, kind=k)
    check(f"delivery: kind {k} records into an existing helper", (tgt, tgt.split(".", 1)[1] in a["input_number"]), (f"input_number.fresco_health_{k}_sent", True))
check("delivery: the recorded send time is 'now' in epoch seconds, within the helper's range",
      (mark["then"][0]["action"], render(mark["then"][0]["data"]["value"], {}, HNOW) == str(int(HNOW.timestamp()))), ("input_number.set_value", True))
check("delivery: a recorded send time is above 0, so 'open' reads true",
      float(render(mark["then"][0]["data"]["value"], {}, HNOW)) > 0, True)

# ---- recovery
rv = rc["actions"][0]["variables"]


def recov(status="OK", batt="100.0", low="20", crit="10", alerts="on", **sent):
    st_ = dstore(**sent)
    st_.update({HSTAT: State(status), BAT: State(batt), "input_number.fresco_health_battery_low": State(low),
                "input_number.fresco_health_battery_critical": State(crit), "input_boolean.fresco_health_alerts_enabled": State(alerts)})
    ctx = evalvars(rv, st_, HNOW)
    msg = render(rc["actions"][1]["if"][0]["value_template"], st_, HNOW, **ctx)
    return {k: ctx[k] for k in ("offline_clear", "silent_clear", "low_clear", "crit_clear")}, msg


NONE_ = {"offline_clear": False, "silent_clear": False, "low_clear": False, "crit_clear": False}
check("recovery: nothing open -> nothing to do", recov(), (NONE_, "False"))
check("recovery: offline alert open, status OK -> clears, one 'back' message", recov(offline=2), (dict(NONE_, offline_clear=True), "True"))
check("recovery: offline alert open, still Offline -> stays", recov(status="Offline", offline=2), (NONE_, "False"))
check("recovery: silent alert open, status OK -> clears, one 'back' message", recov(silent=2), (dict(NONE_, silent_clear=True), "True"))
check("recovery: silent alert open, still Silent -> stays", recov(status="Silent", silent=2), (NONE_, "False"))
check("recovery: offline alert open but status now Silent -> reset, but no 'back' message", recov(status="Silent", offline=2), (dict(NONE_, offline_clear=True), "False"))
check("recovery: back message not sent when alerts are switched off (the reset still happens)", recov(alerts="off", offline=2), (dict(NONE_, offline_clear=True), "False"))
check("recovery: both open and both clear -> still one message condition true", recov(offline=2, silent=2), (dict(NONE_, offline_clear=True, silent_clear=True), "True"))
check("recovery: battery low open, 24 % -> stays (hysteresis)", recov(batt="24", battery_low=3), (NONE_, "False"))
check("recovery: battery low open, 25 % -> clears quietly, no 'back' message", recov(batt="25", battery_low=3), (dict(NONE_, low_clear=True), "False"))
check("recovery: battery low open, battery replaced (100) -> clears", recov(batt="100.0", battery_low=3), (dict(NONE_, low_clear=True), "False"))
check("recovery: battery low open, battery unavailable -> stays", recov(batt="unavailable", battery_low=3), (NONE_, "False"))
check("recovery: low limit edited to 30 -> clears at 35, not 34", (recov(batt="34", low="30", battery_low=3)[0]["low_clear"], recov(batt="35", low="30", battery_low=3)[0]["low_clear"]), (False, True))
check("recovery: battery critical open, 14 % stays, 15 % clears", (recov(batt="14", battery_critical=3)[0]["crit_clear"], recov(batt="15", battery_critical=3)[0]["crit_clear"]), (False, True))
check("recovery: critical clears at 15 while low (still open) stays until 25", recov(batt="16", battery_low=3, battery_critical=3), (dict(NONE_, crit_clear=True), "False"))
acts = rc["actions"]
check("recovery: back message goes through the delivery script with its own id and no sent-time record",
      (acts[1]["then"][0]["action"], acts[1]["then"][0]["data"]["notification_id"], acts[1]["then"][0]["data"]["kind"], acts[1]["then"][0]["data"]["title"]),
      ("script.fresco_health_notify", "fresco_health_back", "", "Fresco sensor is back"))
check("recovery: back message is short (under 160 characters) and says what works again",
      (len(acts[1]["then"][0]["data"]["message"]) < 160, "TV wakes on motion" in acts[1]["then"][0]["data"]["message"]), (True, True))
resets = {}
for blk in acts[2:]:
    cond = blk["if"][0]["value_template"]
    resets[cond] = ([x["data"]["notification_id"] for x in blk["then"] if x["action"] == "persistent_notification.dismiss"],
                    [(x["target"]["entity_id"], x["data"]["value"]) for x in blk["then"] if x["action"] == "input_number.set_value"],
                    [x.get("continue_on_error") for x in blk["then"] if x["action"] == "persistent_notification.dismiss"])
check("recovery: each clear dismisses its own notification and resets its own sent time to 0",
      resets,
      {"{{ offline_clear }}": (["fresco_health_offline"], [("input_number.fresco_health_offline_sent", 0)], [True]),
       "{{ silent_clear }}": (["fresco_health_silent"], [("input_number.fresco_health_silent_sent", 0)], [True]),
       "{{ crit_clear }}": (["fresco_health_battery_critical"], [("input_number.fresco_health_battery_critical_sent", 0)], [True]),
       "{{ low_clear }}": (["fresco_health_battery"], [("input_number.fresco_health_battery_low_sent", 0)], [True])})
check("recovery triggers: status change, battery change, 5 minute sweep",
      [(t["trigger"], t.get("entity_id", t.get("minutes"))) for t in rc["triggers"]],
      [("state", HSTAT), ("state", BAT), ("time_pattern", "/5")])

# ---- every template in the new items renders without error
hall = {**hstore(), **dstore(), HSTAT: State("Silent", {"hours_since_report": 7.2, "battery": "18 %"}, last_changed=HNOW - timedelta(minutes=30)),
        "input_boolean.fresco_health_alerts_enabled": State("on")}
bad_h = []
n_h = 0
for nm_, obj in (("alert", al), ("recovery", rc), ("notify", nt), ("test", a["script"]["fresco_debug_health_test"]), ("status", status_ent), ("ok", ok_ent)):
    for pth, src in walk(obj, nm_):
        try:
            render(src, hall, HNOW, trigger={"id": "sweep"}, kind="silent", status="Silent", batt="18", notification_id="x", title="t", message="m", silent_h=7.2,
                   battery_pct=18, sent=0, due=True, remind_hours=24, offline_old_enough=True, offline_clear=True, silent_clear=False, low_clear=False,
                   crit_clear=False, offline_open=True, silent_open=False, low_open=False, crit_open=False)
            n_h += 1
        except Exception as e:  # noqa: BLE001
            bad_h.append((pth, str(e)))
check("every template in the health items renders without error", bad_h, [])
print(f"  rendered {n_h} health templates")

# ---- the debug test script
ht = a["script"]["fresco_debug_health_test"]
hts = ht["sequence"][0]
check("test script goes through the same delivery script, with its own id and no sent-time record",
      (hts["action"], hts["data"]["notification_id"], hts["data"]["kind"]), ("script.fresco_health_notify", "fresco_health_test", ""))
check("test script: title and message are clearly labelled TEST",
      (hts["data"]["title"].startswith("TEST"), "TEST" in render(hts["data"]["message"], {}, HNOW), "nothing needs doing" in render(hts["data"]["message"], {}, HNOW)), (True, True, True))
check("test script is not referenced by any automation, template, or other script",
      ("fresco_debug_health_test" in yaml.safe_dump(a["automation"]), "fresco_debug_health_test" in yaml.safe_dump(a["template"]),
       [k for k, v in a["script"].items() if k != "fresco_debug_health_test" and "fresco_debug_health_test" in yaml.safe_dump(v)]),
      (False, False, []))
check("the delivery script is called only by the two health automations and the test script",
      sorted({"alert" if "script.fresco_health_notify" in yaml.safe_dump(al) else "-", "recovery" if "script.fresco_health_notify" in yaml.safe_dump(rc) else "-",
              "test" if "script.fresco_health_notify" in yaml.safe_dump(ht) else "-"}), ["alert", "recovery", "test"])
check("no other automation uses the health items",
      [x["alias"] for x in a["automation"] if x["alias"] not in (al["alias"], rc["alias"]) and ("fresco_health" in yaml.safe_dump(x))], [])
check("motion-on and off still gate on the master switch",
      all("input_boolean.fresco_automation_enabled" in yaml.safe_dump(auto(n_)) for n_ in ("Fresco - Motion On", "Fresco - Off After Stay-On Time")), True)

# ---- dashboard
ctl_now = next(sec for sec in views[0]["sections"] if any(c.get("heading") == "Right now" for c in sec["cards"]))["cards"]
stat_cards = [c for sec in views[3]["sections"] for c in sec["cards"]]
stat_ents = [e for c in stat_cards if c.get("type") == "entities" for e in c["entities"]]
check("dashboard Control, Right now: Sensor health tile shows state and battery",
      [(c["entity"], c["state_content"]) for c in ctl_now if c.get("entity") == HSTAT], [(HSTAT, ["state", "battery"])])
check("health sensor exposes the attributes the dashboard shows", sorted(status_ent["attributes"]), ["battery", "hours_since_report"])
check("dashboard Status: health row, battery row and hours-since-report row in the glance list",
      sorted(((e.get("entity"), e.get("attribute") or "") for e in stat_ents if e.get("entity") in (HSTAT, BAT))),
      sorted([(HSTAT, ""), (BAT, ""), (HSTAT, "hours_since_report")]))
sa = next(sec for sec in views[3]["sections"] if any(c.get("heading") == "Sensor alerts" for c in sec["cards"]))["cards"]
check("dashboard Status: Sensor alerts group has the switch and the three thresholds",
      ([c["entity"] for c in sa if c.get("type") == "tile"], [e["entity"] for c in sa if c.get("type") == "entities" for e in c["entities"]]),
      (["input_boolean.fresco_health_alerts_enabled"], ["input_number.fresco_health_battery_low", "input_number.fresco_health_battery_critical", "input_number.fresco_health_silent_hours"]))
tt = next(c for c in all_cards(dbg) if c.get("entity") == "script.fresco_debug_health_test" and c.get("type") == "tile")
check("dashboard Debug: Send test alert tile runs the test script behind a confirmation that says it pushes to the phone",
      (tt["tap_action"]["perform_action"], "phone" in tt["tap_action"]["confirmation"]["text"]), ("script.fresco_debug_health_test", True))
check("dashboard: the test script is only on the Debug tab", [v["title"] for v in views if "fresco_debug_health_test" in yaml.safe_dump(v)], ["Debug"])
check("dashboard: every health entity shown exists (also covered by the all-entities check above)",
      sorted(e for e in used if "health" in e and e not in known), [])

print("\n3q. Input handling: detection, per-input takeover, motion gate, audit fixes")
CUR = next(e for g in a["template"] for e in g.get("sensor", []) if e["name"] == "Fresco current input")
TV, DET = "media_player.your_tv_remote_player", "input_text.fresco_input_source"


def cur_store(tv="on", app="com.realtek.tv", src="HDMI2", **sw):
    st = {TV: State(tv, {"app_id": app} if app is not None else {}), DET: State(src), **TKO(**sw)}
    return st


def cur(tv="on", app="com.realtek.tv", src="HDMI2", **sw):
    st = cur_store(tv, app, src, **sw)
    return render(CUR["state"], st, now), render(CUR["attributes"]["takeover"], st, now)


check("current input sensor: unique id and attributes", (CUR["unique_id"], sorted(CUR["attributes"])), ("fresco_current_input", ["app_id", "source", "takeover"]))
# (tv, app_id, current_source, switches) -> (state, takeover attribute)
for args, want in (
        (dict(app="com.realtek.tv", src="HDMI1", h1="on"), ("HDMI 1", "yes")),
        (dict(app="com.realtek.tv", src="HDMI2"), ("HDMI 2", "no")),
        (dict(app="com.realtek.tv", src="hdmi3", h3="on"), ("HDMI 3", "yes")),
        (dict(app="com.realtek.tv", src="HDMI 3", h3="on"), ("HDMI 3", "yes")),           # spaces and case are normalised
        (dict(app="com.realtek.tv", src="AV", oth="on"), ("AV / Live TV", "yes")),
        (dict(app="com.realtek.tv", src="AV", h1="on", h2="on", h3="on"), ("AV / Live TV", "no")),
        (dict(app="com.realtek.tv", src="HDMI4", oth="on"), ("AV / Live TV", "yes")),    # any other input uses the "other" switch
        (dict(app="com.realtek.tv", src="DTV"), ("AV / Live TV", "no")),
        (dict(app="com.realtek.tv", src="", oth="on"), ("Unknown input", "yes")),
        (dict(app="com.realtek.tv", src="null"), ("Unknown input", "no")),
        (dict(app="com.realtek.tv", src="unknown"), ("Unknown input", "no")),
        (dict(app="com.google.android.apps.tv.launcherx", src="HDMI2", h2="on"), ("Home", "not needed")),   # a stale source is ignored off the TV app
        (dict(app="com.google.android.tvlauncher"), ("Home", "not needed")),
        (dict(app="com.mk.tv.gallery", h2="on"), ("Art", "not needed")),
        (dict(app="com.google.android.apps.tv.dreamx"), ("Art", "not needed")),
        (dict(app="com.google.android.youtube.tv", src="HDMI2", h2="on"), ("App", "no")),
        (dict(app="com.google.android.youtube.tv", apps="on"), ("App", "yes")),
        (dict(app=None), ("Not known", "not needed")),
        (dict(app="", src="HDMI1", h1="on"), ("Not known", "not needed")),
        (dict(tv="off", app="com.realtek.tv", src="HDMI1", h1="on"), ("Off", "not needed")),
        (dict(tv="unavailable", app=None), ("Off", "not needed")),
        (dict(tv="unknown", app="com.realtek.tv"), ("Off", "not needed"))):
    check(f"current input {args}", cur(**args), want)
# The helper may be missing entirely (first start): still renders
check("current input with no helper states at all", render(CUR["state"], {TV: State("on", {"app_id": "com.realtek.tv"})}, now), "Unknown input")
check("current input with no TV entity at all", render(CUR["state"], {}, now), "Off")
check("current input source attribute and app_id render", (render(CUR["attributes"]["source"], cur_store(), now), render(CUR["attributes"]["app_id"], cur_store(), now)),
      ("HDMI2", "com.realtek.tv"))
check("current input never reads the ADB entity (its app_id reads 'Window}' on an HDMI input)", "your_tv_adb_player" in yaml.safe_dump(CUR), False)

# The detect script
det = a["script"]["fresco_detect_input"]
check("detect: read-only ADB command (helper empty: built-in default)", [render(x["data"]["command"], {}, now) for x in det["sequence"] if x.get("action") == "androidtv.adb_command"], ["settings get global current_source"])
check("detect: top-level ADB gate, single mode", (det["sequence"][0]["condition"], det["mode"]), ("template", "single"))
raw_t = next(x for x in det["sequence"] if "variables" in x)["variables"]["raw"]
ok_t = next(x for x in det["sequence"] if x.get("if"))["if"][0]["value_template"]
for resp, want_raw, want_ok in (("HDMI2\n", "HDMI2", "True"), ("AV", "AV", "True"), ("null\n", "null", "True"), ("", "", "False"), (None, "", "False"),
                                ("cmd: Can't find service: settings", "cmd: Can't find service: settings", "False"),
                                ("Exception in thread main\n  at foo", "at foo", "False"), ("x" * 80, "x" * 80, "False")):
    st = {ADBE: State("idle", {} if resp is None else {"adb_response": resp})}
    got_raw = render(raw_t, st, now)
    check(f"detect reply {resp!r}: parsed, stored only if a short plain word", (got_raw[:40], render(ok_t, st, now, raw=got_raw)), (want_raw[:40], want_ok))

# Motion-on: the gate after reading the input
check("motion-on: the pause gate is the first action (the rest of the run starts after it)",
      ("fresco_paused_until" in mon["actions"][0].get("if", [{}])[0].get("value_template", ""), mon["actions"][1].get("variables", {}).keys() >= {"tv_was_off"}), (True, True))
mact = mon["actions"][1:]
check("motion-on: the TV-on branch reads the input first, then gates", [x.get("action") or ("if" if "if" in x else "?") for x in mact[1]["else"]], ["script.fresco_detect_input", "if"])
leave = mact[1]["else"][1]
leave_t = leave["if"][0]["value_template"]


def gate(app, src, **sw):
    st = {TV: State("on", {"app_id": app} if app else {}), DET: State(src), **TKO(**sw)}
    return render(leave_t, st, now), render(CUR["attributes"]["takeover"], st, now)


# The gate says "leave alone" (True) exactly when the sensor's takeover attribute is not "yes"; for home / art it also leaves alone.
for app, src, sw in (("com.realtek.tv", "HDMI1", dict(h1="on")), ("com.realtek.tv", "HDMI1", dict(h2="on", h3="on", oth="on", apps="on")),
                     ("com.realtek.tv", "HDMI2", dict(h2="on")), ("com.realtek.tv", "HDMI3", dict(h1="on", h2="on")), ("com.realtek.tv", "AV", dict(oth="on")),
                     ("com.realtek.tv", "AV", dict()), ("com.realtek.tv", "", dict(oth="on")), ("com.realtek.tv", "HDMI4", dict(oth="on")),
                     ("com.netflix.ninja", "HDMI1", dict(apps="on")), ("com.netflix.ninja", "HDMI1", dict(h1="on", oth="on")),
                     ("com.mk.tv.gallery", "HDMI1", dict(h1="on", apps="on")), ("com.google.android.apps.tv.launcherx", "HDMI1", dict(h1="on", apps="on")),
                     (None, "HDMI1", dict(h1="on", apps="on"))):
    g_, tk = gate(app, src, **sw)
    check(f"motion gate agrees with the sensor: {app} {src} {sw}", (g_.lower() == "true") == (tk != "yes"), True)
check("motion gate stops the whole run and says so in the logbook", ([x.get("action") for x in leave["then"] if "action" in x], any("stop" in x for x in leave["then"])), (["logbook.log"], True))
check("motion gate message renders", "left alone" in render(leave["then"][0]["data"]["message"], {**cur_store(), "sensor.fresco_current_input": State("HDMI 2")}, now), True)
check("motion-on takeover path: reads the input only when the TV was already on (the off path wakes without a read)",
      ("fresco_detect_input" in yaml.safe_dump(mact[1]["then"]), "fresco_detect_input" in yaml.safe_dump(mact[1]["else"])), (False, True))
wake_then = mact[1]["then"]
check("motion-on wakes with the Remote power-on and ADB WAKEUP, then retries once", [x.get("action") for x in wake_then if "action" in x].count("media_player.turn_on"), 1)
retry = next(x for x in wake_then if x.get("if") and "wait.completed" in x["if"][0]["value_template"])
check("motion-on wake retry: wakes again, waits 25 s, then logs and stops", ([x.get("action") for x in retry["then"] if "action" in x][:2],
      [x.get("timeout") for x in retry["then"] if "wait_template" in x], any("stop" in y for x in retry["then"] if x.get("if") for y in x["then"])),
      (["media_player.turn_on", "androidtv.adb_command"], ["00:00:25"], True))
check("motion-on: first wait is 20 s, the settle waits for an app_id (no fixed 8 s)", ([x.get("timeout") for x in wake_then if "wait_template" in x],
      [x["delay"]["seconds"] for x in wake_then if "delay" in x]), (["00:00:20", "00:00:15"], [3]))
check("motion-on: not-woken is false when the wait completed", (render(retry["if"][0]["value_template"], {}, now, wait={"completed": True}),
      render(retry["if"][0]["value_template"], {}, now, wait={"completed": False})), ("False", "True"))
check("motion-on tv_was_off variable", (render(mact[0]["variables"]["tv_was_off"], {TV: State("off")}, now), render(mact[0]["variables"]["tv_was_off"], {TV: State("on")}, now),
      render(mact[0]["variables"]["tv_was_off"], {TV: State("unavailable")}, now)), ("True", "False", "True"))

# read-input automation
rti = auto("Fresco - Read TV Input")
check("read-input automation: on reaching the TV app and every minute, only while it is there, not gated on the master switch",
      ([t["trigger"] for t in rti["triggers"]], "to" in rti["triggers"][0], rti["triggers"][0]["attribute"], rti["triggers"][1]["minutes"],
       "fresco_automation_enabled" in yaml.safe_dump(rti), rti["mode"]),
      (["state", "time_pattern"], False, "app_id", "/1", False, "single"))
check("read-input condition",
      (render(rti["conditions"][0]["value_template"], {TV: State("on", {"app_id": "com.realtek.tv"})}, now), render(rti["conditions"][0]["value_template"], {TV: State("on", {"app_id": "com.mk.tv.gallery"})}, now),
       render(rti["conditions"][0]["value_template"], {}, now)), ("True", "False", "False"))
check("read-input automation only reads (calls the detect script)", [x["action"] for x in rti["actions"]], ["script.fresco_detect_input"])

# helpers
for k, nm_ in (("fresco_takeover_hdmi1", "HDMI 1"), ("fresco_takeover_hdmi2", "HDMI 2"), ("fresco_takeover_hdmi3", "HDMI 3"),
               ("fresco_takeover_other_input", "AV / Live TV"), ("fresco_takeover_apps", "an app")):
    check(f"helper {k} exists without initial", (k in a["input_boolean"], "initial" in a["input_boolean"][k], nm_ in a["input_boolean"][k]["name"]), (True, False, True))
check("input source helper is an input_text, max 50, internal", (a["input_text"]["fresco_input_source"]["max"], "initial" in a["input_text"]["fresco_input_source"]), (50, False))
check("defaults script never switches the master switch on (still)", "fresco_automation_enabled" in yaml.safe_dump(a["script"]["fresco_load_defaults"]), False)
check("defaults script leaves the detected-input helper alone", "fresco_input_source" in yaml.safe_dump(a["script"]["fresco_load_defaults"]), False)

# audit fixes
sp_ok = next(x for x in sp["sequence"] if x.get("if") and "pq_reply" in x["if"][0]["value_template"])
pq_t = next(x for x in sp["sequence"] if "variables" in x and "pq_reply" in x["variables"])["variables"]["pq_reply"]
for resp, want in (("70", "True"), ("36\n", "True"), ("", "False"), ("Exception in thread main", "False"), ("bad\n7x", "False"), (None, "False")):
    st = {ADBE: State("idle", {} if resp is None else {"adb_response": resp})}
    pr = render(pq_t, st, now)
    check(f"backlight helper reply {resp!r} counts as applied: {want}", render(sp_ok["if"][0]["value_template"], st, now, pq_reply=pr), want)
check("failed backlight: flag goes ON only when marking, never OFF; always a logbook line",
      ([x.get("action") for x in sp_ok["else"] if "action" in x], sp_ok["else"][0]["then"][0]["action"]), (["logbook.log"], "input_boolean.turn_on"))
check("failed backlight message renders", "did not confirm level 35" in render(sp_ok["else"][1]["data"]["message"], {}, now, level=35, pq_reply="boom"), True)
ap_auto = auto("Fresco - Apply Scheduled Backlight")
check("lux-driven apply is skipped while the TV is not on (no wasted ADB call)",
      any(isinstance(c, dict) and c.get("entity_id") == "media_player.your_tv_remote_player" and c.get("state") == "on" for c in ap_auto["conditions"]), True)
off_a = auto("Fresco - Off After Stay-On Time")
off_c = find_cond(off_a["conditions"], "last_changed")
check("off timer: a missing motion entity does not break the template (counts as old)",
      render(off_c, {"input_number.fresco_stay_on": State("15")}, now), "True")
check("off timer is unchanged on an HDMI / AV input: only art or home is eligible",
      [render(tmpl(a, "binary_sensor", "Fresco off eligible"), {"media_player.your_tv_remote_player": State("on", {"app_id": app}), "input_text.fresco_art_app_ids": State("com.mk.tv.gallery"),
                                                                "binary_sensor.fresco_showing_art": State("off")}, now)
       for app in ("com.realtek.tv", "com.google.android.apps.tv.launcherx")], ["False", "True"])
for nm_, mode_ in (("fresco_set_picture_backlight", "queued"), ("fresco_apply_brightness", "queued"), ("fresco_restore_backlight", "single"), ("fresco_read_backlight", "single"),
                   ("fresco_start_art", "single"), ("fresco_detect_input", "single"), ("fresco_health_notify", "queued")):
    check(f"script {nm_} mode", a["script"][nm_]["mode"], mode_)
check("scripts that can be started twice at once say what happens (max_exceeded or a queue size)",
      sorted(k for k, v in a["script"].items() if k.startswith("fresco_") and not k.startswith("fresco_debug") and v["mode"] in ("single",) and "max_exceeded" not in v and k != "fresco_load_defaults"), [])

# dashboard
ctl_sec = next(sec for sec in views[0]["sections"] if any(c.get("heading") == "What motion may take over" for c in sec["cards"]))["cards"]
tog_ents = [c["entity"] for c in ctl_sec if c.get("type") == "tile" and c.get("features")]
check("dashboard Control: a toggle per input and for apps, in a section of its own",
      (tog_ents, ctl_sec[2]["entity"], ctl_sec[2]["state_content"]),
      (["input_boolean.fresco_takeover_hdmi1", "input_boolean.fresco_takeover_hdmi2", "input_boolean.fresco_takeover_hdmi3",
        "input_boolean.fresco_takeover_other_input", "input_boolean.fresco_takeover_apps"], "sensor.fresco_current_input", ["state", "takeover"]))
check("dashboard Status shows the input and its takeover", sorted(((e.get("entity"), e.get("attribute") or "") for e in stat_ents if e.get("entity") == "sensor.fresco_current_input")),
      [("sensor.fresco_current_input", ""), ("sensor.fresco_current_input", "takeover")])
check("dashboard Debug has the Read TV input script tile and automation Run",
      ([t["perform_action"] for _, t in dbg_taps if "detect_input" in t["perform_action"]], sorted(t["target"]["entity_id"] for _, t in dbg_taps if t["perform_action"] == "automation.trigger" and "read_tv_input" in t["target"]["entity_id"])),
      (["script.fresco_detect_input"], ["automation.fresco_read_tv_input"]))
check("dashboard: the input toggles are on the Control tab only (not duplicated elsewhere)",
      [v["title"] for v in views if "fresco_takeover_hdmi1" in yaml.safe_dump(v)], ["Control"])

print("\n3r. Backlight control is optional (switch on = the TV's backlight is never touched; default = enabled, as built)")
BLG = "input_boolean.fresco_backlight_control_disabled"
check("helper exists, no initial, named DISABLED (a fresh helper is off, so control stays enabled)",
      ("fresco_backlight_control_disabled" in a["input_boolean"], "initial" in a["input_boolean"]["fresco_backlight_control_disabled"],
       "DISABLED" in a["input_boolean"]["fresco_backlight_control_disabled"]["name"]),
      (True, False, True))
gate_tpl = lambda c: isinstance(c, dict) and c.get("condition") == "template" and "fresco_backlight_control_disabled" in c.get("value_template", "")
gate_states = lambda src: [render(src, {BLG: State(v)} if v is not None else {}, now) for v in ("on", "off", "unknown", "unavailable", None)]
GATE_WANT = ["False", "True", "True", "True", "True"]
for nm_ in ("fresco_set_picture_backlight", "fresco_restore_backlight", "fresco_read_backlight"):
    seq_ = a["script"][nm_]["sequence"]
    check(f"{nm_}: the first step is a top-level gate", gate_tpl(seq_[0]), True)
    check(f"{nm_}: gate stops only when the switch is ON (off, missing or unknown = enabled, as before)", gate_states(seq_[0]["value_template"]), GATE_WANT)
for al_ in ("Fresco - Apply Scheduled Backlight", "Fresco - Restore Normal Backlight After Art", "Fresco - Set Manual Backlight"):
    g_ = [c for c in auto(al_)["conditions"] if gate_tpl(c)]
    check(f"automation {al_}: has the backlight gate condition", (len(g_), gate_states(g_[0]["value_template"]) if g_ else None), (1, GATE_WANT))
users = {}
for kind, items in (("script", a["script"]), ("automation", {x["id"]: x for x in a["automation"]})):
    for k, v in items.items():
        d_ = yaml.safe_dump(v)
        if "fresco.Pq" in d_ or "vendor.rtk" in d_:
            users[f"{kind}.{k}"] = True
check("only the set and read scripts run the Realtek helper (every other path reaches it through the set script and its gate)",
      sorted(users), ["script.fresco_learn_check", "script.fresco_read_backlight", "script.fresco_set_picture_backlight"])
check("start art reaches the backlight only through the set script",
      ("fresco.Pq" in yaml.safe_dump(a["script"]["fresco_start_art"]), "script.fresco_set_picture_backlight" in yaml.safe_dump(a["script"]["fresco_start_art"])), (False, True))
check("motion-on, off timer and resume conditions do not depend on the backlight switch or flag",
      [n_ for n_ in ("Fresco - Motion On", "Fresco - Off After Stay-On Time", "Fresco - Resume Gallery On Power-On") if "backlight" in yaml.safe_dump(auto(n_)["conditions"]).lower()], [])
check("start art does not read the backlight flag or switch",
      [w for w in ("fresco_backlight_overridden", "fresco_backlight_control_disabled") if w in yaml.safe_dump(a["script"]["fresco_start_art"])], [])
check("the on-TV command only runs inside the gated set script",
      sum(1 for x in a["script"]["fresco_set_picture_backlight"]["sequence"] if x.get("action") == "androidtv.adb_command" and "app_process" in x["data"]["command"]), 1)
check("dashboard has the switch next to the backlight controls", "input_boolean.fresco_backlight_control_disabled" in DASH_RAW, True)

print("\n3s. Device settings: empty / unknown / unavailable helpers use the built-in defaults, edited ones win")
DEVS = {"input_text.fresco_home_app_ids": "com.example.home", "input_text.fresco_gallery_package": "com.example.gal",
        "input_text.fresco_input_app_id": "com.example.tvapp"}
home_t = next(x for x in art_m["Screensaver"]["sequence"] if x.get("if") and "not (home | select" in x["if"][0]["value_template"]
              and "'DreamActivity' not in r" not in x["if"][0]["value_template"])["if"][0]["value_template"]
for v_ in ("", "unknown", "unavailable", "  "):
    check(f"home ids {v_!r} -> built-in launcher ids (the Google TV launcher is home)",
          render(home_t, {ADBE: RESP("com.google.android.apps.tv.launcherx/.home.HomeActivity"), "input_text.fresco_home_app_ids": State(v_)}, now), "False")
check("home ids edited -> the new launcher is home, the old one is not",
      (render(home_t, {ADBE: RESP("com.example.home/.Main"), "input_text.fresco_home_app_ids": State("com.example.home")}, now),
       render(home_t, {ADBE: RESP("com.google.android.apps.tv.launcherx/.Main"), "input_text.fresco_home_app_ids": State("com.example.home")}, now)), ("False", "True"))
for act_, want_ in (("com.example.gal/.ui.main.MainActivity", "gallery_page"), ("com.example.gal/.Other", "gallery_loading"), ("com.example.home/.Main", "home"),
                    ("com.example.tvapp/.Main", "tv_input"), ("com.mk.tv.gallery/.ui.main.SplashActivity", "other"), ("com.realtek.tv/.MainActivity", "other")):
    check(f"edited gallery / home / TV-app ids classify {act_}", render(screen_t, {ADBE: RESP(act_), **{k: State(v) for k, v in DEVS.items()}}, now), want_)
check("Gallery launch command uses the helper when set",
      render(a["script"]["fresco_debug_open_gallery"]["sequence"][-1]["data"]["command"], {"input_text.fresco_gallery_launch": State("com.example.gal/.Splash")}, now),
      "am start -n com.example.gal/.Splash")
check("wake and sleep commands use the helper when set",
      [render(a["script"][k]["sequence"][-1]["data"]["command"], {h: State("echo x")}, now) for k, h in (("fresco_debug_wake", "input_text.fresco_wake_command"), ("fresco_debug_sleep", "input_text.fresco_sleep_command"))],
      ["echo x", "echo x"])
check("current input sensor follows the edited TV-app id",
      (render(CUR["state"], {TV: State("on", {"app_id": "com.example.tvapp"}), DET: State("HDMI2"), "input_text.fresco_input_app_id": State("com.example.tvapp")}, now),
       render(CUR["state"], {TV: State("on", {"app_id": "com.realtek.tv"}), DET: State("HDMI2"), "input_text.fresco_input_app_id": State("com.example.tvapp")}, now)), ("HDMI 2", "App"))
check("read-input condition follows the edited TV-app id",
      render(rti["conditions"][0]["value_template"], {TV: State("on", {"app_id": "com.example.tvapp"}), "input_text.fresco_input_app_id": State("com.example.tvapp")}, now), "True")
DEVKEYS = ("fresco_home_app_ids", "fresco_gallery_package", "fresco_gallery_launch", "fresco_screensaver_package", "fresco_input_app_id",
           "fresco_input_source_command", "fresco_wake_command", "fresco_sleep_command", "fresco_custom_launch_command")
check("every device-setting helper is an input_text, max 255, no initial",
      sorted((k, v["max"], "initial" in v) for k, v in a["input_text"].items() if k in DEVKEYS), sorted((k, 255, False) for k in DEVKEYS))

print("\n3t. Custom art method (selectable, own launch command, art = an app id from the art list)")
check("art method options: Gallery app stays first (default), then Screensaver, Custom app", a["input_select"]["fresco_art_method"]["options"], ["Gallery app", "Screensaver", "Custom app"])
cu = art_m["Custom app"]["sequence"]
check("custom: empty / unset / unknown launch command logs and stops before touching the TV",
      ([x.get("action") for x in cu[0]["then"] if "action" in x], any("stop" in x for x in cu[0]["then"]),
       [render(cu[0]["if"][0]["value_template"], {"input_text.fresco_custom_launch_command": State(v)} if v is not None else {}, now) for v in ("", "  ", "unknown", "unavailable", None, "monkey -p x 1")]),
      (["logbook.log"], True, ["True", "True", "True", "True", "True", "False"]))
cu_launch = next(x for x in cu[2]["then"] if x.get("action") == "androidtv.adb_command" and "custom_launch" in x["data"]["command"])
check("custom: launches with the helper's command, continue_on_error",
      (render(cu_launch["data"]["command"], {"input_text.fresco_custom_launch_command": State(" monkey -p com.example.art 1 ")}, now), cu_launch.get("continue_on_error")),
      ("monkey -p com.example.art 1", True))
check("custom: the launch is skipped when art already shows", (cu[2]["if"][0]["entity_id"], cu[2]["if"][0]["state"]), ("binary_sensor.fresco_showing_art", "off"))
resume_if = cu[2]["then"][0]
resume_t = resume_if["if"][0]["value_template"]
for act_, tko, want in (("com.google.android.apps.tv.launcherx/.home.HomeActivity", False, "False"), ("com.netflix.ninja/.Main", False, "True"),
                        ("com.netflix.ninja/.Main", True, "False"), ("com.realtek.tv/.MainActivity", False, "True")):
    check(f"custom resume style gives up away from home: {act_.split('/')[0]} takeover={tko}", render(resume_t, {ADBE: RESP(act_)}, now, takeover=tko), want)
check("custom: resume-style give-up logs and stops", ([x.get("action") for x in resume_if["then"] if "action" in x], any("stop" in x for x in resume_if["then"])), (["logbook.log"], True))
home_if = cu[2]["then"][1]
for act_, tko, want in (("com.google.android.apps.tv.launcherx/.home.HomeActivity", True, "False"), ("com.netflix.ninja/.Main", True, "True"), ("com.netflix.ninja/.Main", False, "False")):
    check(f"custom: HOME first only with takeover away from home: {act_.split('/')[0]} takeover={tko}", render(home_if["if"][0]["value_template"], {ADBE: RESP(act_)}, now, takeover=tko), want)
check("custom: HOME is one ADB round trip", home_if["then"][0]["data"]["command"], "input keyevent 3; sleep 2.5; dumpsys activity activities | grep -m1 topResumedActivity")
cu_wait = next(x for x in cu[2]["then"] if "wait_template" in x)
check("custom: waits up to 20 s for the art app, then logs and stops", (cu_wait["timeout"], cu_wait["continue_on_timeout"],
      [x.get("action") for x in cu[2]["then"][-1]["then"] if "action" in x], any("stop" in x for x in cu[2]["then"][-1]["then"])), ("00:00:20", True, ["logbook.log"], True))
check("custom: ends by applying the backlight through the (gated) set script", (cu[-1]["action"], cu[-1]["data"]["mark"]), ("script.fresco_set_picture_backlight", True))
check("custom: no key press other than HOME and no Realtek command", [w for w in ("keyevent 23", "keyevent 4;", "fresco.Pq") if w in yaml.safe_dump(cu)], [])
rem_t = next(x["action"] for x in auto("Fresco - Remember Gallery At Shutdown")["actions"] if "input_boolean.turn_" in x["action"])
for method_, app_, want in (("Custom app", "com.example.art", "input_boolean.turn_on"), ("Custom app", "com.netflix.ninja", "input_boolean.turn_off"),
                            ("Gallery app", "com.example.art", "input_boolean.turn_off")):
    st_ = {"input_select.fresco_art_method": State(method_), "input_text.fresco_art_app_ids": State("com.example.art,com.mk.tv.gallery")}
    check(f"remember at shutdown: {method_}, app {app_}", render(rem_t, st_, now, trigger={"from_state": State("on", {"app_id": app_}), "to_state": State("off")}), want)

print("\n3u. Generalisation guards: no owner-specific content, placeholders in one documented place, config tooling")
import json, os, shutil, subprocess, tempfile

# Outside a git checkout there is no ignore list to ask, so skip what this repo's .gitignore names (your own config, adb tools, output, caches).
SKIP_DIRS = {".git", ".venv", "tools", "results", ".claude", "build", "__pycache__", "node_modules"}
SKIP_FILES = {"fresco_config.json"}
TEXT_EXT = {".md", ".yaml", ".yml", ".ps1", ".py", ".json", ".txt", ".gitignore"}


def _is_text(fp):
    return fp.suffix.lower() in TEXT_EXT or fp.name == ".gitignore"


def repo_text_files(root=ROOT):
    """Text files that belong to the repo: from git (tracked plus untracked-but-not-ignored, so git-ignored files such as your own
    fresco_config.json are never scanned); else a directory walk with an explicit skip list."""
    root = Path(root)
    listed = None
    if shutil.which("git"):
        try:
            r = subprocess.run(["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard", "-z"], capture_output=True, check=True)
            listed = [root / n for n in r.stdout.decode("utf-8", errors="replace").split("\0") if n]
            listed = [fp for fp in listed if fp.is_file()]
        except (subprocess.SubprocessError, OSError):
            listed = None
    if listed:
        return sorted(fp for fp in listed if _is_text(fp))
    found = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for fn in fns:
            fp = Path(dp) / fn
            if fn not in SKIP_FILES and _is_text(fp):
                found.append(fp)
    return sorted(found)


REPO_FILES = repo_text_files()
check("the scan sees the package, dashboard, validator, scripts and notes", sorted({f.name for f in REPO_FILES} & {"fresco_art.yaml", "dashboard_fresco.yaml", "validate_ha.py", "README.md", "Common.ps1", "send-wol.ps1"}),
      ["Common.ps1", "README.md", "dashboard_fresco.yaml", "fresco_art.yaml", "send-wol.ps1", "validate_ha.py"])

# ---- no IPv4 literals, no MAC addresses (documentation ranges and loopback are allowed)
IPV4 = re.compile(r"(?<![0-9.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![0-9.]*[0-9])")
DOC_NETS = (("192", "0", "2"), ("198", "51", "100"), ("203", "0", "113"))


def ip_ok(m):
    o = m.groups()
    return o[:3] in DOC_NETS or m.group(0) in ("0.0.0.0", "127.0.0.1", "255.255.255.255") or any(int(x) > 255 for x in o)


bad_ip = []
bad_mac = []
for f in REPO_FILES:
    txt = f.read_text(encoding="utf-8", errors="replace")
    for m in IPV4.finditer(txt):
        if not ip_ok(m):
            bad_ip.append((f.name, m.group(0)))
    for m in re.finditer(r"(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:])", txt):
        bad_mac.append((f.name, m.group(0)))
check("no IPv4 literal anywhere (only documentation ranges 192.0.2.x, 198.51.100.x, 203.0.113.x and loopback)", bad_ip, [])
check("no MAC address anywhere", bad_mac, [])

# ---- no known personal strings (built from pieces so this file does not contain them)
PERSONAL = ["s" + "leew" + "ok", "s" + "leew", "uber" + "active", "chicken" + "killer", "pixel_" + "9a", "pixel " + "9a", "n00" + "bs", "7c:01:" + "3e", "98:7a:" + "9b",
            "192.168." + "0.", "family_" + "room", "sonoff_" + "snzb", "googletv" + "6032", "android_tv_" + "192", "mobile_app_" + "pixel"]


def personal_hits(files):
    out = []
    for f in files:
        low = f.read_text(encoding="utf-8", errors="replace").lower()
        low = re.sub(r"github\.com/" + "s" + "leew" + r"ok/[\w.-]+", "", low)  # a link to the project's own repository is fine
        for t in PERSONAL:
            if t.lower() in low:
                out.append((f.name, t[:4] + "..."))
    return out


check("no personal string (owner handle, domain, phone, SSID, MAC, room, entity ids) in any tracked-style text file", personal_hits(REPO_FILES), [])
check("the scan never reads your own fresco_config.json (git-ignored, holds your real entity ids)", [f for f in REPO_FILES if f.name == "fresco_config.json"], [])
if shutil.which("git"):
    with tempfile.TemporaryDirectory() as td_:
        tdp = Path(td_)
        subprocess.run(["git", "-C", td_, "init", "-q"], check=True, capture_output=True)
        (tdp / ".gitignore").write_text("fresco_config.json\nbuild/\n", encoding="utf-8")
        (tdp / "README.md").write_text("clean\n", encoding="utf-8")
        real_looking = json.dumps({"motion": "binary_sensor." + "family_" + "room_motion", "notify": "notify." + "mobile_app_" + "pixel_" + "9a"})
        (tdp / "fresco_config.json").write_text(real_looking, encoding="utf-8")
        (tdp / "build").mkdir()
        (tdp / "build" / "fresco_art.yaml").write_text(real_looking, encoding="utf-8")
        scanned_ = repo_text_files(tdp)
        check("a git-ignored fresco_config.json (and build/) holding real-looking ids is not scanned and does not fail the personal-string check",
              ([f.name for f in scanned_], personal_hits(scanned_), bool(personal_hits([tdp / "fresco_config.json"]))), ([".gitignore", "README.md"], [], True))
        (tdp / "notes.md").write_text(real_looking, encoding="utf-8")
        check("a new, not-ignored file with those ids is still scanned and does fail it", personal_hits(repo_text_files(tdp)) != [], True)
with tempfile.TemporaryDirectory() as td_:
    tdp = Path(td_)  # not a git checkout: the walk fallback with its explicit skip list
    (tdp / "README.md").write_text("clean\n", encoding="utf-8")
    (tdp / "fresco_config.json").write_text(json.dumps({"motion": "binary_sensor." + "family_" + "room_motion"}), encoding="utf-8")
    (tdp / "build").mkdir()
    (tdp / "build" / "x.yaml").write_text("x: 1\n", encoding="utf-8")
    check("outside a git checkout the walk fallback skips fresco_config.json and build/", [f.name for f in repo_text_files(tdp)], ["README.md"])

# ---- placeholders: seven, documented once in the CONFIG block, no one is the start of another
PH = {"motion": "binary_sensor.your_motion_sensor", "lux": "sensor.your_lux_sensor", "battery": "sensor.your_battery_sensor",
      "tv_remote_player": "media_player.your_tv_remote_player", "tv_remote": "remote.your_tv_remote",
      "tv_adb_player": "media_player.your_tv_adb_player", "notify": "notify.your_phone_notify"}
check("seven placeholders", len(PH), 7)
check("no placeholder is a substring of another (plain find and replace is safe)",
      [(x, y) for x in PH.values() for y in PH.values() if x != y and x in y], [])
head = ART_RAW.split("\n# How it decides:")[0]
check("the CONFIG block at the top of the package documents every placeholder exactly once, as a line of its own",
      {k: len(re.findall(rf"(?m)^#\s+{re.escape(v)}\s{{2,}}\S", head)) for k, v in PH.items()}, {k: 1 for k in PH})
check("CONFIG block parts A, B and C are present", [x in head for x in ("# A. SEVEN ENTITY IDS", "# B. DEVICE SETTINGS", "# C. BACKLIGHT CONTROL")], [True] * 3)
check("every placeholder is used in the package", {k: v in ART_RAW.split("# How it decides:", 1)[1] for k, v in PH.items()}, {k: True for k in PH})
check("the dashboard uses only these placeholders for entities from outside the package",
      sorted(set(re.findall(r"\b(?:binary_sensor|sensor|media_player|remote|notify)\.(?!fresco_)[a-z0-9_]+", DASH_RAW)) - set(PH.values())), [])
SERVICE_OBJ = {"set_value", "set_datetime", "trigger", "send_command", "select_option"}
ENT_RE = re.compile(r"\b(binary_sensor|sensor|media_player|remote|notify|input_boolean|input_number|input_text|input_select|input_datetime|script|automation|switch|light|weather|sun|person|device_tracker|zone)\.([a-z0-9_]+)")
stray = {}
for nm_, raw in (("package", ART_RAW), ("dashboard", DASH_RAW)):
    for dom_, obj_ in ENT_RE.findall(raw):
        full = f"{dom_}.{obj_}"
        if obj_.startswith("fresco_") or full in PH.values() or obj_.startswith("turn_") or obj_ in SERVICE_OBJ:
            continue
        stray.setdefault(nm_, set()).add(full)
check("no entity id from outside the package other than the seven placeholders (and service names) in the package or dashboard", {k: sorted(v) for k, v in stray.items()}, {})

# ---- device specifics sit in helpers or are labelled, not scattered as bare literals in actions
check("the Realtek helper class and jar are named only in the backlight scripts (set, read, and the learning check, which carries the same gate)",
      sorted(k for k, v in a["script"].items() if "vendor.rtk" in yaml.safe_dump(v)), ["fresco_learn_check", "fresco_read_backlight", "fresco_set_picture_backlight"])
check("no automation or template names a vendor package directly except through a fallback expression with its helper",
      [x["id"] for x in a["automation"] if re.search(r"'com\.(mk|realtek)\.[a-z.]+'", yaml.safe_dump(x)) and "input_text.fresco_" not in yaml.safe_dump(x)], [])

# ---- configured copies: the owner-style round trip with the tooling
FAKE = {"motion": "binary_sensor.t_motion", "lux": "sensor.t_lux", "battery": "sensor.t_batt", "tv_remote_player": "media_player.t_tv",
        "tv_remote": "remote.t_tv", "tv_adb_player": "media_player.t_tv_adb", "notify": "notify.t_phone"}
swapped = ART_RAW
for k, v in PH.items():
    swapped = swapped.replace(v, FAKE[k])
sw_doc = yaml.load(swapped, Loader=UniqueKeyLoader)
check("with every placeholder replaced the package still parses and has the same item counts",
      [(d, len(sw_doc[d])) for d in ("input_boolean", "input_text", "script", "automation", "template")], [(d, len(a[d])) for d in ("input_boolean", "input_text", "script", "automation", "template")])
check("after replacement no placeholder remains and every fake id is used", ([v for v in PH.values() if v in swapped], [v for v in FAKE.values() if v not in swapped]), ([], []))
ps = shutil.which("powershell.exe") or shutil.which("pwsh")
if ps:
    with tempfile.TemporaryDirectory() as td:
        cfgp = Path(td) / "cfg.json"
        cfgp.write_text(json.dumps(FAKE), encoding="utf-8")
        outp = Path(td) / "out"
        r_ = subprocess.run([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts" / "Apply-FrescoConfig.ps1"), "-ConfigPath", str(cfgp), "-OutDir", str(outp)],
                            capture_output=True, text=True)
        got_pkg = (outp / "packages" / "fresco_art.yaml").read_text(encoding="utf-8") if (outp / "packages" / "fresco_art.yaml").exists() else ""
        dash_sw = DASH_RAW
        for k, v in PH.items():
            dash_sw = dash_sw.replace(v, FAKE[k])
        got_dash = (outp / "dashboard_fresco.yaml").read_text(encoding="utf-8") if (outp / "dashboard_fresco.yaml").exists() else ""
        check("Apply-FrescoConfig.ps1 (run offline into a temp folder) writes exactly the replaced package and dashboard", (r_.returncode, got_pkg == swapped, got_dash == dash_sw), (0, True, True))
        bad_cfg = Path(td) / "bad.json"
        bad_cfg.write_text(json.dumps({**FAKE, "motion": "Sensor.Bad Id"}), encoding="utf-8")
        r2_ = subprocess.run([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts" / "Apply-FrescoConfig.ps1"), "-ConfigPath", str(bad_cfg), "-OutDir", str(Path(td) / "out2")],
                             capture_output=True, text=True)
        check("Apply-FrescoConfig.ps1 refuses a malformed entity id", (r2_.returncode != 0, (Path(td) / "out2").exists()), (True, False))
        up_cfg = Path(td) / "upper.json"
        up_cfg.write_text(json.dumps({**FAKE, "motion": "binary_sensor.T_Motion"}), encoding="utf-8")
        r3_ = subprocess.run([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts" / "Apply-FrescoConfig.ps1"), "-ConfigPath", str(up_cfg), "-OutDir", str(Path(td) / "out3")],
                             capture_output=True, text=True)
        check("Apply-FrescoConfig.ps1 refuses an id with upper-case letters, with the lower-case message", (r3_.returncode != 0, "lower case" in r3_.stderr + r3_.stdout, (Path(td) / "out3").exists()), (True, True, False))
else:
    print("  [skip] no PowerShell found: Apply-FrescoConfig.ps1 not exercised")
check("example config has all seven keys", sorted(json.loads((ROOT / "fresco_config.example.json").read_text(encoding="utf-8"))), sorted(PH))
gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
check("your own config and the build output are git-ignored", ("fresco_config.json" in gi.split(), "build/" in gi.split()), (True, True))
check("scripts take the TV address as a parameter: every script that talks to a TV has a mandatory -TvIp or -Ip",
      sorted(f.name for f in (ROOT / "scripts").glob("*.ps1")
             if f.name not in ("Common.ps1", "Apply-FrescoConfig.ps1", "Deploy-Fresco.ps1", "send-wol.ps1", "Pair-Fresco.ps1")
             and not re.search(r"Mandatory\)\]\[string\]\$(TvIp|Ip)\b", f.read_text(encoding="utf-8"))), [])
check("send-wol and pair scripts have no built-in address (send-wol: mandatory MAC; pair: mandatory pairing address)",
      (bool(re.search(r"Mandatory\)\]\[string\]\$Mac", (ROOT / "scripts" / "send-wol.ps1").read_text(encoding="utf-8"))),
       bool(re.search(r"Mandatory\)\]\[string\]\$PairAddress", (ROOT / "scripts" / "Pair-Fresco.ps1").read_text(encoding="utf-8")))), (True, True))

print("\n3v. docs/CONFIG-POINTS.md lists every config point")
CP = (ROOT / "docs" / "CONFIG-POINTS.md").read_text(encoding="utf-8")
check("lists the seven placeholders", [v for v in PH.values() if f"`{v}`" not in CP], [])
check("lists every device-setting helper", [k for k in DEVKEYS + ("fresco_art_app_ids",) if f"input_text.{k}" not in CP], [])
check("lists the backlight switch, the art method select, the master switch and both defaults scripts",
      [w for w in ("input_boolean.fresco_backlight_control_disabled", "input_select.fresco_art_method", "input_boolean.fresco_automation_enabled",
                   "script.fresco_load_defaults", "script.fresco_load_device_defaults") if w not in CP], [])
check("lists every script under scripts/ that takes a parameter",
      [f.name for f in (ROOT / "scripts").glob("*.ps1") if f.name != "Common.ps1" and f.name not in CP], [])
check("the documented defaults match the defaults script (device helpers)",
      [(k, v) for k, v in {s_["target"]["entity_id"].split(".")[1]: s_["data"]["value"] for s_ in a["script"]["fresco_load_device_defaults"]["sequence"]}.items() if f"`{v}`" not in CP], [])


# ---------------------------------------------------------------- 3q. Learning mode (keyframes)
print("\n3q. Learning mode: keyframes, interpolation, record / forget / undo, the poll")


def klevel(lux, kf, **kw):
    low, high, mn, mx, normal = (kw.get(k, d) for k, d in (("low", "10"), ("high", "500"), ("mn", "0"), ("mx", "100"), ("normal", "70")))
    st = {"sensor.fresco_lux_smoothed": State(lux), "input_number.fresco_lux_low": State(low),
          "input_number.fresco_lux_high": State(high), "input_number.fresco_backlight_min": State(mn),
          "input_number.fresco_backlight_max": State(mx), "input_number.fresco_normal_backlight": State(normal),
          "input_text.fresco_learned_keyframes": State(kf)}
    return render(lvl_t, st, at(12, 0))


for kf in ("", "unknown", "unavailable", "garbage", ";;", "5:", ":5", "a:b", "1:2:3"):
    check(f"no usable keyframes ({kf!r}): same as the plain curve (rounded to 5)",
          [klevel(str(v), kf) for v in (0, 10, 20, 50, 100, 300, 500)], [level(str(v)) for v in (0, 10, 20, 50, 100, 300, 500)])
check("a keyframe is reproduced exactly (100 lx -> 45)", klevel("100", "100:45"), "45")
check("one keyframe shifts the whole curve (50 lx: curve 41.1 + offset -13.9)", klevel("50", "100:45"), "27")
check("one keyframe: offset is held below it", klevel("20", "100:45"), "4")
check("one keyframe: offset is held above it (curve 100 - 13.9)", klevel("500", "100:45"), "86")
check("two keyframes: exact at the first", klevel("20", "20:10;100:45"), "10")
check("two keyframes: exact at the second", klevel("100", "20:10;100:45"), "45")
check("two keyframes: worked example from the plan, 50 lx -> 30", klevel("50", "20:10;100:45"), "30")
check("keyframes may be listed unsorted", klevel("50", "100:45;20:10"), "30")
check("a bad pair between good ones is skipped", klevel("50", "20:10;oops;100:45;3"), "30")
check("learned value below the minimum is allowed (min 30, keyframe 5)", klevel("100", "100:5", mn="30"), "5")
check("learned value above 100 is clamped", klevel("100", "100:250"), "100")
check("negative learned value is clamped to 0", klevel("100", "100:-20"), "0")
check("keyframe still exact after editing low/high/min/max (100 lx -> 45)",
      [klevel("100", "100:45", low="5", high="2000", mn="20", mx="90"), klevel("100", "100:45", low="50", high="300")], ["45", "45"])
check("keyframe lux below 1 is held at 1", klevel("1", "0.2:33"), "33")
check("lux sensor unavailable -> normal backlight even with keyframes", klevel("unavailable", "100:45"), "70")
check("with keyframes the level is rounded to 1 (not 5)", len({klevel(str(v), "20:10;100:45") for v in range(20, 100)}) > 16, True)
check("level stays within 0-100 for any lux with keyframes", all(0 <= int(klevel(str(v), "5:0;40:100;900:3")) <= 100 for v in range(0, 3000, 13)), True)
check("duplicate lux in the text does not divide by zero", klevel("30", "20:10;20:40;100:45") in {str(i) for i in range(0, 101)}, True)

# record
rec = a["script"]["fresco_learn_record"]
check("record: queued, max 3", (rec["mode"], rec["max"]), ("queued", 3))
rvars = [x["variables"] for x in rec["sequence"] if "variables" in x]
new_t = rvars[1]["new_text"]


def rec_text(lux, lvl, old):
    return render(new_t, {}, at(12, 0), lux=float(lux), lvl=lvl, old=old)


check("record into an empty list", rec_text(100, 45, ""), "100:45")
check("record into 'unknown'", rec_text(100, 45, "unknown"), "100:45")
check("record keeps the list sorted by lux (insert in the middle)", rec_text(50, 30, "20:10;100:45"), "20:10;50:30;100:45")
check("record keeps the list sorted (insert at the start)", rec_text(5, 0, "20:10;100:45"), "5:0;20:10;100:45")
check("record within 15% of an existing point replaces it", rec_text(105, 50, "20:10;100:45"), "20:10;105:50")
check("record 25% away adds a new point", rec_text(125, 50, "20:10;100:45"), "20:10;100:45;125:50")
check("record just inside the near rule (ln 1.16 = 0.148) replaces", rec_text(116, 50, "100:45"), "116:50")
check("record just outside (ln 1.17 = 0.157) adds", rec_text(117, 50, "100:45"), "100:45;117:50")
check("lux below 10 is kept with one decimal", rec_text(4.26, 12, "100:45"), "4.3:12;100:45")
twenty = ";".join(f"{int(10 * 1.5 ** i)}:{10 + i}" for i in range(20))
out20 = rec_text(40, 99, twenty)
check("record with 20 points replaces the nearest, never adds a 21st", (len(out20.split(";")), "99" in out20), (20, True))
check("the saved text never exceeds the helper's 250 characters (20 points of the longest kind)",
      len(";".join(f"{100000 - i * 1000}:100" for i in range(20))) <= a["input_text"]["fresco_learned_keyframes"]["max"], True)
check("record malformed old text: bad pairs dropped", rec_text(100, 45, "x;5:;20:10"), "20:10;100:45")
check("keyframe helpers: text max 250 so the undo snapshot ('=' + text) fits the 255 of the snapshot helper", (a["input_text"]["fresco_learned_keyframes"]["max"], a["input_text"]["fresco_learned_keyframes_prev"]["max"]), (250, 255))
check("record snapshots before it writes, and writes the last-set and the last-change line",
      [x["target"]["entity_id"] for x in rec["sequence"] if x.get("action") in ("input_text.set_value", "input_number.set_value")],
      ["input_text.fresco_learned_keyframes_prev", "input_text.fresco_learned_keyframes", "input_number.fresco_last_set_backlight", "input_text.fresco_learn_last"])
check("record never touches the TV", "adb_command" in yaml.safe_dump(rec) or "set_picture_backlight" in yaml.safe_dump(rec), False)
check("record needs a numeric smoothed lux", "is_number" in rec["sequence"][0]["value_template"], True)
check("learn last line text", render(next(x for x in rec["sequence"] if x.get("target", {}).get("entity_id") == "input_text.fresco_learn_last")["data"]["value"], {}, at(14, 32), lvl=45, lux=100.0), "Learned 45 at 100 lx, 14:32")
check("learn last line text, dark room", render(next(x for x in rec["sequence"] if x.get("target", {}).get("entity_id") == "input_text.fresco_learn_last")["data"]["value"], {}, at(9, 5), lvl=5, lux=3.46), "Learned 5 at 3.5 lx, 09:05")
check("snapshot is stored with a leading '='", next(x for x in rec["sequence"] if x.get("target", {}).get("entity_id") == "input_text.fresco_learned_keyframes_prev")["data"]["value"].startswith("="), True)

# forget nearest
fg = a["script"]["fresco_learn_forget_nearest"]
res_t = next(x for x in fg["sequence"] if "variables" in x and "res" in x["variables"])["variables"]["res"]


def forget(lux, old):
    r = render(res_t, {}, at(12, 0), lux=float(lux), old=old)
    return r.split("|")[0], r.split("|")[1]


check("forget removes the nearest in log-lux", forget(60, "20:10;50:30;100:45"), ("50:30", "20:10;100:45"))
check("forget at a lux far above removes the top point", forget(900, "20:10;50:30;100:45"), ("100:45", "20:10;50:30"))
check("forget the only point leaves an empty list", forget(100, "100:45"), ("100:45", ""))
check("forget with nothing saved finds nothing", forget(100, ""), ("", ""))
check("forget stops when there is nothing to forget", any("gone != ''" in str(x.get("value_template", "")) for x in fg["sequence"]), True)

# undo / clear
ud = a["script"]["fresco_learn_undo"]
undo_if = next(x for x in ud["sequence"] if "if" in x)
check("undo restores text after the '=' and empties the snapshot",
      (render(undo_if["then"][0]["data"]["value"], {}, at(12, 0), prev="=20:10;100:45"), render(undo_if["then"][0]["data"]["value"], {}, at(12, 0), prev="="),
       undo_if["then"][1]["data"]["value"]), ("20:10;100:45", "", ""))
check("undo only acts when a snapshot exists (starts with '=')",
      (render(undo_if["if"][0]["value_template"], {}, at(12, 0), prev="=a"), render(undo_if["if"][0]["value_template"], {}, at(12, 0), prev=""),
       render(undo_if["if"][0]["value_template"], {}, at(12, 0), prev="unknown")), ("True", "False", "False"))
check("undo says when there is nothing to undo", "Nothing to undo" in yaml.safe_dump(undo_if["else"]), True)
cl = a["script"]["fresco_learn_clear"]
check("clear snapshots the list, then empties it",
      [(x["target"]["entity_id"], x["data"]["value"]) for x in cl["sequence"] if x.get("action") == "input_text.set_value"][:2],
      [("input_text.fresco_learned_keyframes_prev", "={{ states('input_text.fresco_learned_keyframes') }}"), ("input_text.fresco_learned_keyframes", "")])

# set script remembers the confirmed level; apply deadband
spl = a["script"]["fresco_set_picture_backlight"]["sequence"]
succ = next(x for x in spl if "if" in x)["then"]
check("set script records the confirmed level as last-set", [x["target"]["entity_id"] for x in succ if x.get("action") == "input_number.set_value"], ["input_number.fresco_last_set_backlight"])
check("last-set value is the helper's reply, at most 100", (render(succ[1]["data"]["value"], {}, at(12, 0), pq_reply="45"), render(succ[1]["data"]["value"], {}, at(12, 0), pq_reply="150")), ("45", "100"))
dead = a["script"]["fresco_apply_brightness"]["sequence"][0]["value_template"]


def deadband(last, tgt, force=None, mn="0", mx="100"):
    st = {"input_number.fresco_last_set_backlight": State(last), "sensor.fresco_backlight_level": State(tgt),
          "input_number.fresco_backlight_min": State(mn), "input_number.fresco_backlight_max": State(mx)}
    return render(dead, st, at(12, 0), **({} if force is None else {"force": force}))


check("apply deadband: last-set unknown (-1) applies", deadband("-1", "40"), "True")
check("apply deadband: change of 2 is skipped", (deadband("40", "42"), deadband("40", "38")), ("False", "False"))
check("apply deadband: change of 3 or more applies (and 5, the old step, always does)", (deadband("40", "43"), deadband("40", "35"), deadband("70", "75")), ("True", "True", "True"))
check("apply deadband: unset helper (unknown) applies", deadband("unknown", "40"), "True")
check("apply deadband: end stops always go through (98 -> 100, 2 -> 0)", (deadband("98", "100"), deadband("2", "0"), deadband("100", "100")), ("True", "True", "False"))
check("apply deadband: custom min / max are end stops too (28 -> 30 at min 30, 82 -> 80 at max 80)", (deadband("28", "30", mn="30"), deadband("82", "80", mx="80")), ("True", "True"))
check("apply deadband: force skips the check", (deadband("40", "41", force=True), deadband("40", "41", force=False)), ("True", "False"))
check("Debug apply button passes force", yaml.safe_dump(dd).count("force: true") >= 1, True)

# the check script
lc = a["script"]["fresco_learn_check"]
gate = lc["sequence"][0]["if"][0]["value_template"]  # true = blocked
GST = {"input_boolean.fresco_learning_enabled": State("on"), "input_boolean.fresco_automation_enabled": State("on"),
       "input_boolean.fresco_backlight_control_disabled": State("off"), "input_boolean.fresco_backlight_overridden": State("on"),
       "script.fresco_start_art": State("off"), "script.fresco_set_picture_backlight": State("off", {"last_triggered": at(11, 55)}),
       "script.fresco_read_backlight": State("off"), "media_player.your_tv_remote_player": State("on"),
       "media_player.your_tv_adb_player": State("idle"), "automation.fresco_motion_on": State("on", {"current": 0}),
       "automation.fresco_resume_gallery_on_power_on": State("on", {"current": 0}),
       "automation.fresco_apply_scheduled_backlight": State("on", {"current": 0})}


def gated(**ch):
    st = dict(GST)
    for k, v in ch.items():
        st[k.replace("__", ".")] = v
    return "False" if render(gate, st, at(12, 0)) == "True" else "True"  # gate open?


check("check gate: all conditions met passes", gated(), "True")
for name, ch in (("learning off", {"input_boolean__fresco_learning_enabled": State("off")}),
                 ("master switch off", {"input_boolean__fresco_automation_enabled": State("off")}),
                 ("backlight control disabled (non-Realtek TV)", {"input_boolean__fresco_backlight_control_disabled": State("on")}),
                 ("art level not set by HA (flag off)", {"input_boolean__fresco_backlight_overridden": State("off")}),
                 ("art start running", {"script__fresco_start_art": State("on")}),
                 ("set script running", {"script__fresco_set_picture_backlight": State("on", {"last_triggered": at(11, 55)})}),
                 ("read script running", {"script__fresco_read_backlight": State("on")}),
                 ("TV off", {"media_player__your_tv_remote_player": State("off")}),
                 ("ADB unavailable", {"media_player__your_tv_adb_player": State("unavailable")}),
                 ("motion-on running", {"automation__fresco_motion_on": State("on", {"current": 1})}),
                 ("resume running", {"automation__fresco_resume_gallery_on_power_on": State("on", {"current": 1})}),
                 ("lux apply waiting its 10 s", {"automation__fresco_apply_scheduled_backlight": State("on", {"current": 1})}),
                 ("HA set the level 30 s ago (Gallery may still re-apply its slider)", {"script__fresco_set_picture_backlight": State("off", {"last_triggered": at(11, 59) + timedelta(seconds=30)})})):
    check(f"check gate blocks: {name}", gated(**ch), "False")
check("check gate: never set before (no last_triggered) passes", gated(script__fresco_set_picture_backlight=State("off", {})), "True")
tv1_t = next(x for x in lc["sequence"] if "variables" in x and "tv1" in x["variables"])["variables"]["tv1"]
for resp, want in (("70", "70"), ("ok\n45\n", "45"), ("", "-1"), ("Exception foo", "-1"), ("101\n", "101"), ("1234", "-1")):
    check(f"check parses TV reply {resp!r}", render(tv1_t, {ADBE: State("idle", {"adb_response": resp})}, at(12, 0)), want)
st_t = next(x for x in lc["sequence"] if "variables" in x and "steady" in x["variables"])["variables"]["steady"]


def steady(raw, sm):
    return render(st_t, {LUX: State(raw), "sensor.fresco_lux_smoothed": State(sm)}, at(12, 0))


check("lux steady: raw within 28% of smoothed", (steady("100", "90"), steady("100", "100"), steady("0", "0.5")), ("True", "True", "True"))
check("lux not steady: a lamp just came on / a shadow", (steady("300", "100"), steady("20", "100")), ("False", "False"))
check("lux steady needs both sensors", (steady("unavailable", "100"), steady("100", "unavailable")), ("False", "False"))
check("check: re-reads after 20 s before recording", any(x.get("delay", {}).get("seconds") == 20 for x in lc["sequence"]), True)
check("check: records through fresco_learn_record with the second read", any(x.get("action") == "script.fresco_learn_record" and x["data"]["level"] == "{{ tv2 }}" for x in lc["sequence"]), True)
gate_if = lc["sequence"][0]
check("check: a closed gate sets the status ('Off' when learning is off, else 'Waiting for art to start') and stops",
      (render(gate_if["then"][0]["data"]["value"], {"input_boolean.fresco_learning_enabled": State("off")}, at(12, 0)),
       render(gate_if["then"][0]["data"]["value"], {"input_boolean.fresco_learning_enabled": State("on")}, at(12, 0)), "stop" in gate_if["then"][1]),
      ("Off", "Waiting for art to start", True))
check("check: every ADB call continues on error (a dropped connection must not raise every 5 minutes)",
      [x.get("continue_on_error") for x in lc["sequence"] if x.get("action") == "androidtv.adb_command"], [True] * 4)
check("check: art is asked again after the 20 s wait and must still be in front (with the flag on) before the second read",
      [i for i, x in enumerate(lc["sequence"]) if x.get("delay")][0] < [i for i, x in enumerate(lc["sequence"]) if "variables" in x and "art2" in x["variables"]][0]
      < [i for i, x in enumerate(lc["sequence"]) if "variables" in x and "tv2" in x["variables"]][0], True)
art2_t = next(x for x in lc["sequence"] if "variables" in x and "art2" in x["variables"])["variables"]["art2"]
check("check: art2 is true for the slideshow and the screensaver only",
      [render(art2_t, {ADBE: RESP(act)}, at(12, 0)) for act in ("com.mk.tv.gallery/.ui.ImagePlayActivity", "android.service.dreams.DreamActivity", "com.netflix.ninja/.MainActivity")], ["True", "True", "False"])
check("check script is single-run and silent on overlap", (lc["mode"], lc["max_exceeded"]), ("single", "silent"))
diff = next(x for x in lc["sequence"] if "if" in x and "last < 0" in str(x["if"]))["if"][0]["value_template"]
check("check: difference of 1 or less (or no last-set) is not a change, 2 or more is",
      [render(diff, {}, at(12, 0), last=l, tv1=t) for l, t in ((40.0, 40), (40.0, 41), (40.0, 39), (40.0, 42), (40.0, 30), (-1.0, 50))], ["True", "True", "True", "False", "False", "True"])

# automations
poll = auto("Fresco - Learning Poll")
check("poll: every 5 minutes, only while learning is on, runs the check",
      (poll["triggers"][0]["trigger"], poll["triggers"][0]["minutes"], poll["conditions"][0]["entity_id"], poll["actions"][0]["action"]),
      ("time_pattern", "/5", "input_boolean.fresco_learning_enabled", "script.fresco_learn_check"))
sw = auto("Fresco - Learning Switch")
check("switch automation: on, off, on for 2 h, HA start",
      [(t["trigger"], t.get("id"), t.get("for"), t.get("event")) for t in sw["triggers"]],
      [("state", "on", None, None), ("state", "off", None, None), ("state", "timeout", "02:00:00", None), ("homeassistant", "start", None, "start")])
check("switch automation: timeout and start turn learning off",
      [(x["conditions"][0]["id"], x["sequence"][0]["action"]) for x in sw["actions"][0]["choose"]][-1], (["timeout", "start"], "input_boolean.turn_off"))
check("learning switch has no initial and the status helpers exist",
      ("initial" in a["input_boolean"]["fresco_learning_enabled"], sorted(k for k in a["input_text"] if k.startswith("fresco_learn")),
       a["input_number"]["fresco_last_set_backlight"]["min"]),
      (False, ["fresco_learn_last", "fresco_learn_status", "fresco_learned_keyframes", "fresco_learned_keyframes_prev"], -1))
class TS:
    def __init__(self, s): self.state = s


m3 = auto("Fresco - Set Manual Backlight")
hook = next(x for x in m3["actions"] if "if" in x)
check("manual slider: learns only with learning on, art in front and the level confirmed as last set",
      ([c.get("entity_id") for c in hook["if"] if c["condition"] == "state"], hook["then"][0]["action"],
       render(hook["if"][1]["value_template"], {"input_number.fresco_last_set_backlight": State("40.0")}, at(12, 0), art_front=True, trigger={"to_state": TS("40")}),
       render(hook["if"][1]["value_template"], {"input_number.fresco_last_set_backlight": State("40.0")}, at(12, 0), art_front=False, trigger={"to_state": TS("40")}),
       render(hook["if"][1]["value_template"], {"input_number.fresco_last_set_backlight": State("70.0")}, at(12, 0), art_front=True, trigger={"to_state": TS("40")})),
      (["input_boolean.fresco_learning_enabled"], "script.fresco_learn_record", "True", "False", "False"))
check("load-defaults does not touch the keyframes or the learning switch",
      [e for e in ("fresco_learned_keyframes", "fresco_learning_enabled", "fresco_learn_last") if e in yaml.safe_dump(a["script"]["fresco_load_defaults"])], [])

kmd = next(c for c in all_cards(dd) if c.get("title") == "Learned keyframes")["content"]
kst = {"input_text.fresco_learned_keyframes": State("20:10;100:45"), "sensor.fresco_lux_smoothed": State("55.2"), "sensor.fresco_backlight_level": State("31")}
check("keyframe table card: rows for each point and the current target",
      render(kmd, kst, at(12, 0)).splitlines(), ["| Room light | Backlight |", "|---:|---:|", "| 20 lx | 10 % |", "| 100 lx | 45 % |", "", "", "Now: 55.2 lx gives a target of 31 %."])
check("keyframe table card: empty list says so", "No keyframes yet" in render(kmd, {"input_text.fresco_learned_keyframes": State("")}, at(12, 0)), True)


# curve sensor for the chart
cv = next(e for g in a["template"] for e in g.get("sensor", []) if e["name"] == "Fresco backlight curve")


def curve_attr(kf, lux="55.2", target="31", low="10", high="500", mn="0", mx="100", name="curve"):
    st = {"sensor.fresco_lux_smoothed": State(lux), "sensor.fresco_backlight_level": State(target),
          "input_number.fresco_lux_low": State(low), "input_number.fresco_lux_high": State(high),
          "input_number.fresco_backlight_min": State(mn), "input_number.fresco_backlight_max": State(mx),
          "input_text.fresco_learned_keyframes": State(kf)}
    return ast.literal_eval(render(cv["attributes"][name], st, at(12, 0))), st


cur, _ = curve_attr("")
check("curve sensor: 41 points on the chart's fixed 1 to 100000 lx axis, 8 per decade", (len(cur), cur[0][0], cur[-1][0], cur[8][0], cur[16][0]), (41, 1.0, 100000.0, 10.0, 100.0))
check("curve sensor: without keyframes the learned curve equals the plain curve", all(r[1] == r[2] for r in cur), True)
check("curve sensor: plain curve is 0 at/below lux low and 100 at/above lux high", ([r[1] for r in cur if r[0] <= 10][-1], [r[1] for r in cur if r[0] >= 500][0]), (0.0, 100.0))
cur, st = curve_attr("20:10;100:45")
check("curve sensor with keyframes: same fixed grid", (len(cur), cur[-1][0]), (41, 100000.0))
check("curve sensor: learned values stay 0-100 and agree with the level sensor to within rounding (+-1)",
      all(0 <= r[2] <= 100 and abs(r[2] - int(klevel(str(r[0]), "20:10;100:45"))) <= 1.0 for r in cur), True)
check("curve sensor: learned differs from the plain curve", any(r[1] != r[2] for r in cur), True)
pts, _ = curve_attr("100:45;20:10;bad", name="points")
check("curve sensor: points sorted, bad pairs dropped", pts, [[20.0, 10.0], [100.0, 45.0]])
now_, _ = curve_attr("")
check("curve sensor: now", curve_attr("", name="now")[0], [[55.2, 31.0]])
check("curve sensor: now is empty when the lux is unavailable", curve_attr("", lux="unavailable", name="now")[0], [])
check("curve sensor state counts the usable keyframes", render(cv["state"], {"input_text.fresco_learned_keyframes": State("20:10;x;100:45")}, at(12, 0)), "2")
check("curve sensor: no keyframes and a missing text helper both give an empty points list",
      (curve_attr("", name="points")[0], ast.literal_eval(render(cv["attributes"]["points"], {}, at(12, 0)))), ([], []))
check("curve sensor: grid does not depend on the keyframes", curve_attr("3000:60")[0][-1][0], 100000.0)

# ---------------------------------------------------------------- 3w. Pause art
print("\n3w. Pause art: helpers, paused sensor, pause / resume scripts, manual-off decision, end on power-on, motion-on gate, dashboard")
P_UNTIL, P_LAST = "input_datetime.fresco_paused_until", "input_datetime.fresco_last_auto_off"
P_HOURS, P_MANUAL = "input_number.fresco_pause_hours", "input_boolean.fresco_pause_on_manual_off"
RP, ELIG, PAUSED = "media_player.your_tv_remote_player", "binary_sensor.fresco_off_eligible", "binary_sensor.fresco_art_paused"
pnow = at(12, 0)
NOWTS = pnow.timestamp()
check("pause helpers: date + time datetimes, number 0.5 to 12 step 0.5, boolean; none has initial:",
      ([(a["input_datetime"][k]["has_date"], a["input_datetime"][k]["has_time"]) for k in ("fresco_paused_until", "fresco_last_auto_off")],
       (a["input_number"]["fresco_pause_hours"]["min"], a["input_number"]["fresco_pause_hours"]["max"], a["input_number"]["fresco_pause_hours"]["step"]),
       "fresco_pause_on_manual_off" in a["input_boolean"],
       [k for dom, k in (("input_datetime", "fresco_paused_until"), ("input_datetime", "fresco_last_auto_off"), ("input_number", "fresco_pause_hours"),
                         ("input_boolean", "fresco_pause_on_manual_off")) if "initial" in a[dom][k]]),
      ([(True, True), (True, True)], (0.5, 12, 0.5), True, []))


def dt(ts_ago=None, ahead=None, state="2026-12-01 14:20:00"):
    """An input_datetime state: ts_ago / ahead in seconds relative to pnow; neither = no timestamp attribute."""
    if ts_ago is not None:
        return State(state, {"timestamp": NOWTS - ts_ago})
    if ahead is not None:
        return State(state, {"timestamp": NOWTS + ahead})
    return State(state)


# --- binary_sensor.fresco_art_paused
pause_ent = next(e for g in a["template"] for e in g.get("binary_sensor", []) if e["name"] == "Fresco art paused")
check("paused sensor: unique id and slug", (pause_ent["unique_id"], slug(pause_ent["name"])), ("fresco_art_paused", "fresco_art_paused"))
for label, st, want_state, want_until in (
        ("future (+2 h)", dt(ahead=7200), "True", "14:00"),
        ("future (+30 s)", dt(ahead=30), "True", "12:00"),
        ("exactly now", dt(ahead=0), "False", ""),
        ("past (-1 min)", dt(ts_ago=60), "False", ""),
        ("long past", dt(ts_ago=86400 * 30), "False", ""),
        ("helper unknown (no timestamp)", State("unknown"), "False", ""),
        ("helper unavailable", State("unavailable"), "False", ""),
        ("helper state empty", State(""), "False", ""),
        ("helper missing", None, "False", ""),
        ("timestamp attribute is text", State("x", {"timestamp": "soon"}), "False", ""),
        ("timestamp attribute is None", State("x", {"timestamp": None}), "False", "")):
    s_ = {P_UNTIL: st} if st is not None else {}
    check(f"paused sensor, {label}", (render(pause_ent["state"], s_, pnow), render(pause_ent["attributes"]["until"], s_, pnow)), (want_state, want_until))
check("paused sensor uses now() (re-renders every minute, so a pause runs out by itself)", "now()" in pause_ent["state"], True)

# --- script.fresco_pause_art
pa = a["script"]["fresco_pause_art"]
check("pause script: alias, single mode, no top-level condition (every path logs)", (pa["alias"], pa["mode"], any("condition" in x for x in pa["sequence"])), ("Fresco - pause art", "single", False))


def pause_vars(hours="2.0", **extra):
    s_ = {P_HOURS: State(hours), ELIG: State("on"), RP: State("on"), **extra}
    vs = pa["sequence"][0]["variables"]
    ts = float(render(vs["until_ts"], s_, pnow))
    return s_, ts, render(vs["until_text"], s_, pnow, until_ts=ts), render(vs["sleep_tv"], s_, pnow)


for hours, want_h in (("2.0", 2), ("0.5", 0.5), ("12.0", 12), ("unknown", 2), ("unavailable", 2), ("", 2)):
    _, ts, txt, _ = pause_vars(hours)
    check(f"pause length {hours!r}: ends {want_h} h from now ({txt})", ts - NOWTS, want_h * 3600)
check("pause script: end time text is HH:MM", pause_vars("2.0")[2], "14:00")
for elig, tv, want in (("on", "on", "True"), ("on", "playing", "True"), ("off", "on", "False"), ("on", "off", "False"), ("on", "unavailable", "False"),
                       ("on", "unknown", "False"), ("off", "off", "False")):
    s_, _, _, sleep_tv = pause_vars(**{ELIG: State(elig), RP: State(tv)})
    check(f"pause script sleeps the TV: off-eligible {elig}, TV {tv}", sleep_tv, want)
pseq = pa["sequence"]
check("pause script: the pause is set first, from the computed end time",
      (pseq[1]["action"], pseq[1]["target"]["entity_id"], pseq[1]["data"]["timestamp"]), ("input_datetime.set_datetime", P_UNTIL, "{{ until_ts }}"))
p_if = pseq[2]
check("pause script: the TV is touched only inside the sleep_tv branch", ("if" in p_if, p_if["if"][0]["value_template"]), (True, "{{ sleep_tv }}"))
then_acts = [x for x in p_if["then"]]
check("pause script, sleep branch: stamp the package sleep BEFORE the sleep command, then log",
      ([x.get("action") or ("choose" if "choose" in x else "?") for x in then_acts],
       then_acts[0]["target"]["entity_id"], then_acts[0]["data"]["timestamp"]),
      (["input_datetime.set_datetime", "choose", "logbook.log"], P_LAST, "{{ now().timestamp() }}"))
ch = then_acts[1]
check("pause script, sleep branch: ADB sleep command when ADB is up (built-in default key 223), the Remote's turn_off only as the fallback",
      (ch["choose"][0]["sequence"][0]["action"], render(ch["choose"][0]["sequence"][0]["data"]["command"], {}, pnow),
       render(ch["choose"][0]["conditions"][0]["value_template"], {ADBE: State("idle")}, pnow), render(ch["choose"][0]["conditions"][0]["value_template"], {ADBE: State("unavailable")}, pnow),
       [x["action"] for x in ch["default"]]),
      ("androidtv.adb_command", "input keyevent 223", "True", "False", ["media_player.turn_off"]))
check("pause script: logbook lines for the three outcomes",
      (render(then_acts[2]["data"]["message"], {}, pnow, until_text="14:00"),
       render(p_if["else"][0]["data"]["message"], {RP: State("on")}, pnow, until_text="14:00"),
       render(p_if["else"][0]["data"]["message"], {RP: State("off")}, pnow, until_text="14:00"),
       render(p_if["else"][0]["data"]["message"], {RP: State("unavailable")}, pnow, until_text="14:00"),
       then_acts[2]["data"]["name"]),
      ("Pause: art paused until 14:00, TV turned off", "Pause: art paused until 14:00, TV left on (an app is in front)",
       "Pause: art paused until 14:00, TV was already off", "Pause: art paused until 14:00, TV was already off", "Fresco"))

# --- script.fresco_resume_art_now
ra = a["script"]["fresco_resume_art_now"]
r_set = next(x for x in ra["sequence"] if x.get("action") == "input_datetime.set_datetime")
check("resume-now script: writes a time in the past to the end-time helper (an input_datetime cannot be emptied)",
      (r_set["target"]["entity_id"], float(render(r_set["data"]["timestamp"], {}, pnow)) < NOWTS), (P_UNTIL, True))
r_msg = next(x for x in ra["sequence"] if x.get("action") == "logbook.log")["data"]["message"]
check("resume-now script: logs whether a pause was running",
      [render(r_msg, {}, pnow, was_paused=w) for w in (True, False)], ["Pause: ended by hand, motion works again", "Pause: resume pressed, but no pause was running"])
check("resume-now script: was_paused is read from the end-time helper, before the helper is changed",
      (render(ra["sequence"][0]["variables"]["was_paused"], {P_UNTIL: dt(ahead=600)}, pnow), render(ra["sequence"][0]["variables"]["was_paused"], {P_UNTIL: dt(ts_ago=600)}, pnow),
       render(ra["sequence"][0]["variables"]["was_paused"], {P_UNTIL: State("unknown")}, pnow), ra["sequence"][0] is not r_set),
      ("True", "False", "False", True))
# the cleared pause really reads as "not paused"
cleared = State("x", {"timestamp": float(render(r_set["data"]["timestamp"], {}, pnow))})
check("a cleared pause reads as not paused", render(pause_ent["state"], {P_UNTIL: cleared}, pnow), "False")
check("pause scripts are not gated on the master switch (manual controls)",
      [k for k in ("fresco_pause_art", "fresco_resume_art_now") if "fresco_automation_enabled" in yaml.safe_dump(a["script"][k])], [])

# --- automation: Pause After Manual Off
pm = auto("Fresco - Pause After Manual Off")
check("manual-off trigger: the Remote player going to off, and ONLY off (a network drop to unavailable must not start a pause)",
      (pm["triggers"][0]["entity_id"], pm["triggers"][0]["to"], pm["triggers"][0].get("from")), (RP, "off", None))
check("manual-off: the switch is a condition, and the automation is not gated on the master switch (bookkeeping)",
      (pm["conditions"][0]["entity_id"], pm["conditions"][0]["state"], "fresco_automation_enabled" in yaml.safe_dump(pm)), (P_MANUAL, "on", False))
m_from = find_cond(pm["conditions"], "trigger.from_state")
m_stamp = find_cond(pm["conditions"], "fresco_last_auto_off")


def would_pause(frm, stamp_ago=None, stamp_state=None, switch="on"):
    """True if every condition of the automation passes for a Remote player going frm -> off."""
    trig = {"from_state": State(frm) if frm is not None else None, "to_state": State("off")}
    s_ = {P_MANUAL: State(switch)}
    if stamp_ago is not None:
        s_[P_LAST] = dt(ts_ago=stamp_ago)
    elif stamp_state is not None:
        s_[P_LAST] = stamp_state
    conds = [switch == "on", render(m_from, s_, pnow, trigger=trig) == "True", render(m_stamp, s_, pnow, trigger=trig) == "True"]
    return all(conds)


for label, kw, want in (
        ("TV on -> off, no package sleep ever recorded (helper never stamped)", dict(frm="on"), True),
        ("TV playing -> off", dict(frm="playing"), True),
        ("package stamped its sleep 10 s ago", dict(frm="on", stamp_ago=10), False),
        ("package stamped its sleep 3 s ago", dict(frm="on", stamp_ago=3), False),
        ("package stamped its sleep 44 s ago", dict(frm="on", stamp_ago=44), False),
        ("package stamped its sleep 46 s ago", dict(frm="on", stamp_ago=46), True),
        ("package stamped its sleep 5 min ago", dict(frm="on", stamp_ago=300), True),
        ("package stamped its sleep yesterday", dict(frm="on", stamp_ago=86400), True),
        ("stamp helper unknown", dict(frm="on", stamp_state=State("unknown")), True),
        ("stamp helper unavailable", dict(frm="on", stamp_state=State("unavailable")), True),
        ("Remote entity re-reports off while already off", dict(frm="off"), False),
        ("unavailable -> off (HA restart, TV back on the network, already off)", dict(frm="unavailable"), False),
        ("unknown -> off", dict(frm="unknown"), False),
        ("no from_state (entity just created)", dict(frm=None), False),
        ("switch off", dict(frm="on", switch="off"), False)):
    check(f"manual off: {label}", would_pause(**kw), want)
mv = next(x for x in pm["actions"] if "variables" in x)["variables"]


def manual_end(hours="2.0", existing=None):
    s_ = {P_HOURS: State(hours)}
    if existing is not None:
        s_[P_UNTIL] = dt(ahead=existing)
    ts = float(render(mv["until_ts"], s_, pnow))
    return ts - NOWTS, render(mv["until_text"], s_, pnow, until_ts=ts)


check("manual-off pause: now + pause length, text HH:MM", manual_end(), (7200.0, "14:00"))
check("manual-off pause: unset length falls back to 2 h", manual_end("unknown")[0], 7200.0)
check("manual-off pause: a pause that ended already is replaced", manual_end(existing=-600)[0], 7200.0)
check("manual-off pause: a longer pause already running is not shortened", manual_end("2.0", existing=3 * 3600)[0], 3 * 3600)
check("manual-off pause: a shorter one running is extended", manual_end("2.0", existing=600)[0], 7200.0)
check("manual-off pause: the helper without a timestamp is ignored", float(render(mv["until_ts"], {P_HOURS: State("1.0"), P_UNTIL: State("unknown")}, pnow)) - NOWTS, 3600.0)
# blip guard: wait 15 s, then re-check the TV is still off, then work out the end time
m_acts = pm["actions"]
i_delay = next(i for i, x in enumerate(m_acts) if "delay" in x)
i_cond = next(i for i, x in enumerate(m_acts) if x.get("condition") == "state")
i_vars = next(i for i, x in enumerate(m_acts) if "variables" in x)
i_set = next(i for i, x in enumerate(m_acts) if x.get("action") == "input_datetime.set_datetime")
check("manual-off: 15 s delay, then a top-level state re-check (TV still off), then the end time is computed, then it is written",
      (m_acts[i_delay]["delay"], m_acts[i_cond]["entity_id"], m_acts[i_cond]["state"], i_delay < i_cond < i_vars < i_set, i_delay == 0), ("00:00:15", RP, "off", True, True))
for label, tv_after, want in (("TV still off after 15 s (a real switch-off)", "off", True), ("TV back on after a 4 s blip", "on", False),
                              ("TV back on after 10 s", "playing", False), ("TV dropped off the network meanwhile", "unavailable", False), ("TV unknown", "unknown", False)):
    check(f"manual-off blip guard: {label}", State(tv_after).state == m_acts[i_cond]["state"], want)
check("manual-off: the end time is computed after the delay (now + 15 s + pause length)",
      float(render(mv["until_ts"], {P_HOURS: State("2.0")}, pnow + timedelta(seconds=15))) - NOWTS, 7215.0)
m_log = next(x for x in pm["actions"] if x.get("action") == "logbook.log")["data"]["message"]
check("manual-off log line", render(m_log, {}, pnow, until_text="14:00"), "Pause: TV turned off by hand, art paused until 14:00")
check("manual-off automation only writes the end time and a log line; it never acts on the TV",
      sorted(x["action"] for x in pm["actions"] if "action" in x), ["input_datetime.set_datetime", "logbook.log"])

# --- every way the package puts the TV to sleep stamps first
def walk_actions(o):
    if isinstance(o, dict):
        if "action" in o:
            yield o
        for v in o.values():
            yield from walk_actions(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk_actions(v)


SLEEP_KEYS = re.compile(r"keyevent\s+(223|26|KEYCODE_SLEEP|KEYCODE_POWER|SLEEP|POWER)\b", re.I)


def is_sleep(x):
    """Anything that can put the TV to sleep or toggle its power."""
    act, data = x.get("action", ""), x.get("data") or {}
    cmd = str(data.get("command", ""))
    return (act in ("media_player.turn_off", "media_player.toggle", "remote.turn_off", "remote.toggle", "homeassistant.turn_off", "homeassistant.toggle")
            or (act == "remote.send_command" and re.search(r"\b(POWER|SLEEP)\b", cmd, re.I) is not None)
            or (act == "androidtv.adb_command" and (SLEEP_KEYS.search(cmd) is not None or "fresco_sleep_command" in cmd or "223" in cmd))
            or (act == "androidtv.turn_off"))


def is_stamp(x):
    return x.get("action") == "input_datetime.set_datetime" and x.get("target", {}).get("entity_id") == P_LAST


def child_seqs(step):
    out = []
    for k in ("then", "else", "default", "sequence"):
        if isinstance(step.get(k), list):
            out.append(step[k])
    for c in step.get("choose", []) or []:
        out.append(c.get("sequence", []))
    if isinstance(step.get("repeat"), dict):
        out.append(step["repeat"].get("sequence", []))
    if isinstance(step.get("parallel"), list):
        out.append(step["parallel"])
    return out


def unstamped_sleeps(seq, stamped=False):
    """Sleep steps with no stamp EARLIER IN THE SAME SEQUENCE (or an enclosing one, before the branch). A stamp in a sibling branch does not count."""
    bad = []
    for step in seq:
        if not isinstance(step, dict):
            continue
        if is_stamp(step):
            stamped = True
        elif is_sleep(step) and not stamped:
            bad.append(step.get("action"))
        for cs in child_seqs(step):
            bad += unstamped_sleeps(cs, stamped)
    return bad


S_STAMP = {"action": "input_datetime.set_datetime", "target": {"entity_id": P_LAST}, "data": {"timestamp": "{{ now().timestamp() }}"}}
S_ADB = {"action": "androidtv.adb_command", "data": {"command": "input keyevent 223"}}
check("sleep scanner self-test: unstamped sleep, hard-coded 223 / 26, remote POWER, turn_off, toggle are all caught; stamped-first and stamp-before-branch pass; a stamp in a sibling branch does not count",
      ([len(unstamped_sleeps([x])) for x in (S_ADB, {"action": "androidtv.adb_command", "data": {"command": "input keyevent 26"}},
                                              {"action": "androidtv.adb_command", "data": {"command": "input keyevent KEYCODE_POWER"}},
                                              {"action": "remote.send_command", "data": {"command": "POWER"}}, {"action": "media_player.turn_off"}, {"action": "media_player.toggle"},
                                              {"action": "androidtv.adb_command", "data": {"command": "{{ states('input_text.fresco_sleep_command') }}"}})],
       len(unstamped_sleeps([S_STAMP, S_ADB])), len(unstamped_sleeps([S_STAMP, {"choose": [{"sequence": [S_ADB]}], "default": [{"action": "media_player.turn_off"}]}])),
       len(unstamped_sleeps([{"if": [], "then": [S_STAMP], "else": [S_ADB]}])), len(unstamped_sleeps([{"if": [], "then": [S_STAMP, S_ADB]}, S_ADB])),
       [len(unstamped_sleeps([{"action": "remote.send_command", "data": {"command": c}}])) for c in ("HOME", "BACK", "DPAD_CENTER")],
       [len(unstamped_sleeps([{"action": "androidtv.adb_command", "data": {"command": c}}])) for c in ("input keyevent 224", "input keyevent 3", "input keyevent 23; sleep 1")]),
      ([1] * 7, 0, 0, 1, 1, [0, 0, 0], [0, 0, 0]))
unstamped, sleepers = [], []
for kind, items in (("automation", {x["alias"]: x for x in a["automation"]}), ("script", a["script"])):
    for nm, it in items.items():
        seq = it.get("actions", it.get("sequence"))
        if any(is_sleep(x) for x in walk_actions(seq)):
            sleepers.append(f"{kind}:{nm}")
        if unstamped_sleeps(seq):
            unstamped.append(f"{kind}:{nm}")
check("every sleep / turn-off in the package is stamped first (so none starts a manual-off pause)", unstamped, [])
check("the TV-sleeping paths are exactly the off timer, Pause art and the Debug sleep button",
      sorted(sleepers), ["automation:Fresco - Off After Stay-On Time", "script:fresco_debug_sleep", "script:fresco_pause_art"])
off_acts = auto("Fresco - Off After Stay-On Time")["actions"]
check("off timer: the stamp is its first action", (off_acts[0]["action"], off_acts[0]["target"]["entity_id"]), ("input_datetime.set_datetime", P_LAST))

# --- automation: End Pause On Power-On
pe = auto("Fresco - End Pause On Power-On")
e_cond = find_cond(pe["conditions"], "trigger.from_state.state in")
norm = lambda s: " ".join(s.split())
check("end-pause uses the SAME real power-on test as resume Gallery (text identical)", norm(e_cond), norm(find_cond(res["conditions"], "trigger.from_state.state in")))
check("end-pause runs only while a pause is on, is not gated on the master switch, and skips the package's own wake",
      ("fresco_paused_until" in pe["conditions"][0]["value_template"] and PAUSED not in pe["conditions"][0]["value_template"], "now().timestamp()" in pe["conditions"][0]["value_template"], "fresco_automation_enabled" in yaml.safe_dump(pe),
       "automation.fresco_motion_on" in pe["conditions"][2]["value_template"] and "script.fresco_start_art" in pe["conditions"][2]["value_template"]),
      (True, True, False, True))
e_busy = pe["conditions"][2]["value_template"]
for label, mon_cur, art_state, want in (("idle", 0, "off", "True"), ("motion-on running", 1, "off", "False"), ("start art running", 0, "on", "False")):
    s_ = {"automation.fresco_motion_on": State("on", {"current": mon_cur}), "script.fresco_start_art": State(art_state)}
    check(f"end-pause skipped for the package's own wake: {label}", render(e_busy, s_, pnow), want)
for frm, ago, to, shut_ago, want in (
        ("off", 600, "on", 600, "True"), ("off", 600, "on", 3, "False"), ("off", 600, "on", 8, "True"), ("off", 600, "on", None, "False"),
        ("unavailable", 3600, "idle", None, "True"), ("unavailable", 30, "on", 3600, "False"), ("on", 600, "playing", 600, "False"), ("off", 600, "unavailable", 600, "False")):
    trig = {"from_state": State(frm, last_changed=pnow - timedelta(seconds=ago)), "to_state": State(to)}
    s_ = {"input_datetime.fresco_tv_last_shutdown": State("x", {"timestamp": (pnow - timedelta(seconds=shut_ago)).timestamp()} if shut_ago is not None else {})}
    check(f"end-pause on {frm} ({ago}s) -> {to}, shutdown {shut_ago}s ago", render(e_cond, s_, pnow, trigger=trig), want)
e_set = next(x for x in pe["actions"] if x.get("action") == "input_datetime.set_datetime")
check("end-pause writes a past time to the end-time helper and a log line",
      (e_set["target"]["entity_id"], float(render(e_set["data"]["timestamp"], {}, pnow)) < NOWTS, [x["action"] for x in pe["actions"]]),
      (P_UNTIL, True, ["input_datetime.set_datetime", "logbook.log"]))
check("resume Gallery is unchanged by the pause (still no pause entity in it)", "pause" in yaml.safe_dump(res).lower(), False)

# --- motion-on: the first action
mfirst = mon["actions"][0]
gate_t = mfirst["if"][0]["value_template"]
check("motion-on first action: an `if` on a template that reads the end-time helper (not the once-a-minute sensor), logs then stops the whole run",
      (mfirst["if"][0]["condition"], "fresco_paused_until" in gate_t, PAUSED in gate_t, [x.get("action", "stop" if "stop" in x else "?") for x in mfirst["then"]], "else" in mfirst),
      ("template", True, False, ["logbook.log", "stop"], False))
check("motion-on pause log line: end time HH:MM comes from the helper, not the sensor attribute",
      (render(mfirst["then"][0]["data"]["message"], {P_UNTIL: dt(ahead=8400)}, pnow), "binary_sensor" in mfirst["then"][0]["data"]["message"]), ("Motion on: art is paused until 14:20, so nothing was done", False))
# The gate must follow the helper at once. The sensor lags up to a minute: simulate the helper ended 30 s ago while the sensor still says on.
stale = {PAUSED: State("on", {"until": "14:20"})}
for label, st, want in (("future", dt(ahead=600), "True"), ("ended 30 s ago while the sensor still says on", dt(ts_ago=30), "False"), ("exactly now", dt(ahead=0), "False"),
                        ("unknown", State("unknown"), "False"), ("unavailable", State("unavailable"), "False"), ("no timestamp", State(""), "False"), ("cleared", cleared, "False")):
    check(f"motion-on gate, helper {label}", render(gate_t, {**stale, P_UNTIL: st}, pnow), want)
# the second gate, right before start art
mlast = mon["actions"]
i_start = next(i for i, x in enumerate(mlast) if x.get("action") == "script.fresco_start_art")
gate2 = mlast[i_start - 1]
check("motion-on: the same pause gate again immediately before start art (a run lasts up to ~90 s; a pause started meanwhile must stop it)",
      ("if" in gate2, gate2["if"][0]["value_template"] == gate_t, [x.get("action", "stop" if "stop" in x else "?") for x in gate2["then"]], "else" in gate2),
      (True, True, ["logbook.log", "stop"], False))
check("motion-on second gate log line names the end time from the helper",
      render(gate2["then"][0]["data"]["message"], {P_UNTIL: dt(ahead=8400)}, pnow), "Motion on: art was paused while this ran (until 14:20), so art was not started")
check("motion-on: no wake, key press or start action between the second gate and start art (they are adjacent)", [x for x in mlast[i_start - 1:i_start + 1] if "action" in x and x is not mlast[i_start]], [])
check("motion-on: gate twice only: before the wake and before start art; the wake actions sit between them",
      ([i for i, x in enumerate(mlast) if "if" in x and "fresco_paused_until" in x["if"][0].get("value_template", "")],
       [i for i, x in enumerate(mlast) if "if" in x and "tv_was_off" in str(x["if"])]),
      ([0, i_start - 1], [2]))
check("motion-on: the gate is an action, not a condition (a failed condition would log nothing)", [c for c in mon["conditions"] if PAUSED in yaml.safe_dump(c) or "fresco_paused_until" in yaml.safe_dump(c)], [])
callers = sorted([f"automation:{x['alias']}" for x in a["automation"] if any(y.get("action") == "script.fresco_start_art" for y in walk_actions(x["actions"]))]
                 + [f"script:{k}" for k, v in a["script"].items() if any(y.get("action") == "script.fresco_start_art" for y in walk_actions(v["sequence"]))])
check("only two things start art by themselves: Motion On (gated) and Resume Gallery (a manual power-on that ends the pause)",
      callers, ["automation:Fresco - Motion On", "automation:Fresco - Resume Gallery On Power-On"])
check("nothing else wakes the TV: the wake command and media_player.turn_on appear only in Motion On and the Debug wake script",
      sorted({f"automation:{x['alias']}" for x in a["automation"] if any(("fresco_wake_command" in str(y.get("data")) or y["action"] == "media_player.turn_on") for y in walk_actions(x["actions"]))}
             | {f"script:{k}" for k, v in a["script"].items() if any(("fresco_wake_command" in str(y.get("data")) or y["action"] == "media_player.turn_on") for y in walk_actions(v["sequence"]))}),
      ["automation:Fresco - Motion On", "script:fresco_debug_wake"])

# --- defaults, ids, the stale comment, dashboard
dflt = yaml.safe_dump(a["script"]["fresco_load_defaults"])
check("defaults script leaves the pause end time and the package-sleep stamp alone", ("fresco_paused_until" in dflt, "fresco_last_auto_off" in dflt, "fresco_automation_enabled" in dflt), (False, False, False))
ids_ = [x["id"] for x in a["automation"]]
check("automation ids are unique and the two new ones exist", (len(ids_) == len(set(ids_)), "fresco_pause_after_manual_off" in ids_, "fresco_end_pause_on_power_on" in ids_), (True, True, True))
uids_ = [e["unique_id"] for g in a["template"] for kind in ("sensor", "binary_sensor") for e in g.get(kind, []) if "unique_id" in e]
check("template unique ids are unique", len(uids_) == len(set(uids_)), True)
check("the Remember-Gallery comment names the screensaver app_id the Remote really reports (dreamx, verified 2026-12-12), not 'not known'",
      "Backdrop" in ART_RAW and "2026-12-12" in ART_RAW and "is not known" not in ART_RAW, True)
ctl, sta = {e for e in dash_entities(views[0])}, {e for e in dash_entities(views[3])}
check("Control tab: the Pause art group (paused state, both buttons, length, manual-off switch)",
      sorted({PAUSED, "script.fresco_pause_art", "script.fresco_resume_art_now", P_HOURS, P_MANUAL} - ctl), [])
check("Control tab: the two buttons run their scripts", sorted(t["perform_action"] for c_, t in taps(views[0]) if "pause" in t["perform_action"] or "resume_art" in t["perform_action"]),
      ["script.fresco_pause_art", "script.fresco_resume_art_now"])
check("Status tab shows the paused state", PAUSED in sta, True)
check("Pause art helpers are in the dashboard's known entities (3n checks they all exist)", sorted({PAUSED, "script.fresco_pause_art", "script.fresco_resume_art_now", P_HOURS, P_MANUAL} - known), [])

print("\n3x. Show tips: one helper, one tile per tab with tips, conditional tips cards, no bracketed explanations left in card names")
TIPS = "input_boolean.fresco_show_tips"
def conditionals(o):
    if isinstance(o, dict):
        if o.get("type") == "conditional":
            yield o
        for v in o.values():
            yield from conditionals(v)
    elif isinstance(o, list):
        for v in o:
            yield from conditionals(v)


def tiles(o):
    if isinstance(o, dict):
        if o.get("type") == "tile":
            yield o
        for v in o.values():
            yield from tiles(v)
    elif isinstance(o, list):
        for v in o:
            yield from tiles(v)


tipc = [c for c in conditionals(dd) if any(x.get("entity") == TIPS for x in c["conditions"])]
check("helper exists, has no initial (the choice survives restarts)", (TIPS.split(".")[1] in a["input_boolean"], "initial" in a["input_boolean"]["fresco_show_tips"]), (True, False))
check("nothing in the package uses the helper but its own definition (no automation or script switches it or reads it), and the defaults script never touches it",
      (ART_RAW.count("fresco_show_tips"), "fresco_show_tips" in yaml.safe_dump(a["script"]["fresco_load_defaults"])), (1, False))
check("every tips card is a conditional on that helper being exactly 'on', wrapping one markdown card, full width",
      sorted({(c["conditions"][0]["condition"], c["conditions"][0]["state"], len(c["conditions"]), c["card"]["type"], c["grid_options"]["columns"]) for c in tipc}),
      [("state", "on", 1, "markdown", "full")])
check("every tips card lists its tips as '**Label**: text' paragraphs (every paragraph starts with a bold label and a colon)",
      [c["card"]["content"] for c in tipc if not all(re.match(r"\*\*[^*]+\*\*: \S", para) for para in c["card"]["content"].split("\n\n"))], [])
check("tab -> tips cards -> Show tips tiles: Control 3 / 1, Light 1 / 1, Quiet windows 0 / 0, Status 2 / 1, Debug 5 / 1",
      [(v["title"], len([c for c in conditionals(v) if c in tipc]), len([t for t in tiles(v) if t.get("entity") == TIPS])) for v in views],
      [("Control", 3, 1), ("Light and backlight", 1, 1), ("Quiet windows", 0, 0), ("Status", 2, 1), ("Debug", 5, 1)])
check("the Show tips tile is a toggle named 'Show tips' with the information icon",
      sorted({(t["name"], t["icon"], t["features"][0]["type"]) for v in views for t in tiles(v) if t.get("entity") == TIPS}),
      [("Show tips", "mdi:information-outline", "toggle")])
check("the only conditional cards are the first-run hint and the tips cards", sum(1 for _ in conditionals(dd)) - len(tipc), 1)
# A name with an explanatory note in brackets is cut off on a one-line tile. These brackets are deliberate (a unit, a format, which tile of a pair,
# or a short qualifier); everything else was moved into the tips cards.
KEPT_BRACKETS = {
    "Automation (master switch)", "Art paused (until)", "Pause length (hours)", "Sensor health (battery)", "Stays on after room clears (min)",
    "Sensor alerts (notifications)", "Silent after (hours)", "Read current input (ADB)", "Wake command (ADB)", "Sleep command (ADB)",
    "Art app ids (comma separated)", "Custom art app launch command (ADB)", "TV input (detected)", "Learned keyframes (lux:level)",
    "Send health alert (delivery)", "Start art (takeover off)", "Start art (takeover ON)", "Run (conditions apply)", "Force (skip conditions)"}


def names(o):
    if isinstance(o, dict):
        if isinstance(o.get("name"), str):
            yield o["name"]
        for v in o.values():
            yield from names(v)
    elif isinstance(o, list):
        for v in o:
            yield from names(v)


check("no card or row name has a bracketed note other than the deliberate short ones", sorted({n for n in names(dd) if "(" in n} - KEPT_BRACKETS), [])
check("every deliberate bracket is still used (no stale entry in the list above)", sorted(KEPT_BRACKETS - {n for n in names(dd)}), [])
check("dashboard header comment mentions the Show tips switch", ("Show tips" in DASH_RAW.split("\nviews:\n")[0], TIPS in DASH_RAW.split("\nviews:\n")[0]), (True, True))


print("\n" + ("ALL CHECKS PASSED" if not failures else f"{len(failures)} FAILED: {failures}"))
sys.exit(1 if failures else 0)
