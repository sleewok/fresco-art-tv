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
FILES = [PKG / "fresco_art.yaml", PKG / "fresco_art_blocks.yaml", ROOT / "homeassistant" / "dashboard_fresco.yaml"]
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

a, b = docs["fresco_art.yaml"], docs["fresco_art_blocks.yaml"]
print("  cross-package: dict domains must not define the same key twice")
for dom in set(a) & set(b):
    if isinstance(a[dom], dict) and isinstance(b[dom], dict):
        clash = set(a[dom]) & set(b[dom])
        check(f"no clash in {dom}", sorted(clash), [])
    elif isinstance(a[dom], list) and isinstance(b[dom], list):
        print(f"  [ok] {dom}: both lists, HA merges them")
    else:
        check(f"{dom} same type in both packages", type(a[dom]).__name__, type(b[dom]).__name__)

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
for name in ("fresco_art.yaml", "fresco_art_blocks.yaml"):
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


DEFAULTS = {it["n"]: it for it in b["script"]["fresco_load_default_schedule"]["sequence"][0]["repeat"]["for_each"]}
BLOCKS = len(DEFAULTS)


def base_store(sunrise, sunset, overrides=None):
    s = {"sun.sun": State("above_horizon", {"next_rising": iso(*sunrise), "next_setting": iso(*sunset), "elevation": 40})}
    for n, d in DEFAULTS.items():
        d = {**d, **(overrides or {}).get(n, {})}
        s[f"input_select.fresco_block{n}_start_mode"] = State(d["mode"])
        s[f"input_datetime.fresco_block{n}_start"] = State(d["time"])
        s[f"input_number.fresco_block{n}_offset"] = State(f"{float(d['offset'])}")
        s[f"input_number.fresco_block{n}_backlight"] = State(f"{float(d['level_clear'])}")
        s[f"input_number.fresco_block{n}_backlight_overcast"] = State(f"{float(d['level_overcast'])}")
        s[f"input_number.fresco_block{n}_backlight_rain"] = State(f"{float(d['level_rain'])}")
        s[f"input_number.fresco_block{n}_stay_on"] = State(f"{float(d['stay_minutes'])}")
        s[f"input_boolean.fresco_block{n}_enabled"] = State("on" if d["allowed"] else "off")
    s["input_select.fresco_sky_mode"] = State("Auto")
    s["input_number.fresco_overcast_lux"] = State("100.0")
    s["input_number.fresco_dark_lux"] = State("30.0")
    s["sensor.sonoff_snzb_03pr2_illuminance"] = State("500")
    return s


def evaluate(store, now):
    for n in range(1, BLOCKS + 1):
        store[f"sensor.fresco_block_{n}_start_today"] = State(render(tmpl(b, "sensor", f"Fresco block {n} start today"), store, now))
    store["sensor.fresco_schedule_block"] = State(render(tmpl(b, "sensor", "Fresco schedule block"), store, now))
    for nm, eid in (("Fresco room dim", "binary_sensor.fresco_room_dim"),
                    ("Fresco room dark", "binary_sensor.fresco_room_dark"),
                    ("Fresco auto-on allowed now", "binary_sensor.fresco_auto_on_allowed_now")):
        store[eid] = State("on" if render(tmpl(a, "binary_sensor", nm), store, now) == "True" else "off")
    store["sensor.fresco_sky"] = State(render(tmpl(a, "sensor", "Fresco sky"), store, now))
    store["sensor.fresco_backlight_level"] = State(render(tmpl(a, "sensor", "Fresco backlight level"), store, now))
    store["sensor.fresco_stay_on_minutes"] = State(render(tmpl(a, "sensor", "Fresco stay on minutes"), store, now))
    return store


def at(h, m):
    return datetime(2026, 12, 1, h, m, tzinfo=TZ)


print("\n3a. Block start times and active block (summer-like: sunrise 06:00, sunset 20:30)")
s = base_store((6, 0), (20, 30))
evaluate(s, at(12, 0))
check("start times", [s[f"sensor.fresco_block_{n}_start_today"].state for n in range(1, 7)],
      ["06:30", "10:00", "18:30", "20:00", "21:30", "23:00"])
for (h, m), want in [((0, 30), "6"), ((6, 29), "6"), ((6, 30), "1"), ((12, 0), "2"), ((19, 0), "3"),
                     ((20, 15), "4"), ((22, 0), "5"), ((23, 30), "6")]:
    check(f"block at {h:02d}:{m:02d}", evaluate(base_store((6, 0), (20, 30)), at(h, m))["sensor.fresco_schedule_block"].state, want)

print("\n3b. Winter-like (sunrise 07:30, sunset 17:00)")
s = evaluate(base_store((7, 30), (17, 0)), at(16, 45))
check("start times", [s[f"sensor.fresco_block_{n}_start_today"].state for n in range(1, 7)],
      ["08:00", "10:00", "15:00", "16:30", "18:00", "23:00"])
check("block at 16:45", s["sensor.fresco_schedule_block"].state, "4")
check("auto-on allowed at 16:45", s["binary_sensor.fresco_auto_on_allowed_now"].state, "on")
s = evaluate(base_store((7, 30), (17, 0)), at(23, 15))
check("auto-on blocked at 23:15 (block 6)", s["binary_sensor.fresco_auto_on_allowed_now"].state, "off")

print("\n3c. Offset that wraps past midnight (block 5 = sunset + 300 min = 01:30)")
ov = {5: {"offset": 300}}
s = evaluate(base_store((6, 0), (20, 30), ov), at(1, 0))
check("block 5 start", s["sensor.fresco_block_5_start_today"].state, "01:30")
check("block at 01:00 (still block 6 from 23:00)", s["sensor.fresco_schedule_block"].state, "6")
check("block at 01:45", evaluate(base_store((6, 0), (20, 30), ov), at(1, 45))["sensor.fresco_schedule_block"].state, "5")

print("\n3d. Never configured (HA first start: mode 'Fixed time', time 00:00:00, booleans off)")
s = base_store((6, 0), (20, 30), {n: {"mode": "Fixed time", "time": "00:00:00", "offset": 0, "allowed": False} for n in range(1, 7)})
evaluate(s, at(14, 0))
check("auto-on allowed", s["binary_sensor.fresco_auto_on_allowed_now"].state, "off")

print("\n3e. Sky tiers from the room light sensor, and the backlight level (block 2 at 12:00: clear 100 / overcast 80 / rain 65)")
LUX = "sensor.sonoff_snzb_03pr2_illuminance"
# dim below 100 lx, dark below 30 lx, judged only with the sun above 8 degrees
for lux, elev, mode, want_sky, want_lvl in [
        ("500", 40, "Auto", "clear", "100"),
        ("100", 40, "Auto", "clear", "100"),        # at the threshold is not below it
        ("60", 40, "Auto", "overcast", "80"),
        ("29", 40, "Auto", "rain", "65"),           # very dim: third tier
        ("0", -20, "Auto", "clear", "100"),         # night is never read as overcast
        ("40", 5, "Auto", "clear", "100"),          # sun barely up: not judged
        ("unavailable", 40, "Auto", "clear", "100"),  # sensor gone: clear
        ("unknown", 40, "Auto", "clear", "100"),
        ("500", 40, "Always rain", "rain", "65"),
        ("0", 40, "Always clear", "clear", "100"),
        ("500", 40, "Always overcast", "overcast", "80")]:
    s = base_store((6, 0), (20, 30))
    s["sun.sun"] = State("above_horizon", {**s["sun.sun"].attributes, "elevation": elev})
    s["input_select.fresco_sky_mode"] = State(mode)
    s[LUX] = State(lux)
    evaluate(s, at(12, 0))   # the binary sensors are taken as settled: HA's delays are not simulated
    check(f"lux={lux} sun={elev} mode={mode}", (s["sensor.fresco_sky"].state, s["sensor.fresco_backlight_level"].state), (want_sky, want_lvl))
sd = [x for x in a["template"][0]["binary_sensor"] if x["name"] in ("Fresco room dim", "Fresco room dark")]
check("sky sensors delay in 10 min, out 5 min", sorted((x["delay_on"], x["delay_off"]) for x in sd), [("00:10:00", "00:05:00")] * 2)
check("no weather entity is used", "weather." in yaml.safe_dump(a), False)
check("motion comes from the Sonoff sensor", "binary_sensor.sonoff_snzb_03pr2" in yaml.safe_dump(a["automation"]) and "heat_commander" not in yaml.safe_dump(a), True)
s = evaluate(base_store((6, 0), (20, 30)), at(12, 0))
check("stay-on minutes in block 2", s["sensor.fresco_stay_on_minutes"].state, "15")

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
check("dashboard has the slider after normal backlight", dash.index("input_number.fresco_normal_backlight") < dash.index("input_number.fresco_manual_backlight"), True)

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

print("\n3h. Off automation stay-on timing (stay 15 min)")
off = auto("Fresco - Off After Stay-On Time")
off_t = find_cond(off["conditions"], "last_changed")
for motion, mins, want in (("off", 14, "False"), ("off", 15, "True"), ("off", 40, "True"),
                           ("unavailable", 20, "True"),  # HomeKit drop must not keep the TV on
                           ("on", 40, "False")):
    s = {"binary_sensor.sonoff_snzb_03pr2": State(motion, last_changed=now - timedelta(minutes=mins)),
         "sensor.fresco_stay_on_minutes": State("15")}
    check(f"motion {motion} for {mins} min", render(off_t, s, now), want)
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
check("brightness automation ignores restart", sorted(auto("Fresco - Apply Scheduled Backlight")["triggers"][0].get("not_from", [])), ["unavailable", "unknown"])
check("defaults script never switches the master on", "fresco_automation_enabled" in yaml.safe_dump(b["script"]["fresco_load_default_schedule"]), False)

print("\n3i. Load-defaults script: render every action for every block (as HA's repeat would)")
rep = b["script"]["fresco_load_default_schedule"]["sequence"][0]["repeat"]
expect_entity = {
    "input_select.select_option": ("option", None),
    "input_datetime.set_datetime": ("time", None),
}
for item in rep["for_each"]:
    n = item["n"]
    for step in rep["sequence"]:
        action = render(step["action"], {}, at(12, 0), repeat={"item": item})
        eid = render(step["target"]["entity_id"], {}, at(12, 0), repeat={"item": item})
        data = {k: render(str(v), {}, at(12, 0), repeat={"item": item}) for k, v in step.get("data", {}).items()}
        ok_eid = eid.startswith(("input_", )) and f"fresco_block{n}_" in eid
        if action == "input_number.set_value":
            try:
                float(data["value"])
                ok_val = True
            except ValueError:
                ok_val = False
        elif action == "input_select.select_option":
            ok_val = data["option"] in ("Fixed time", "Sunrise", "Sunset")
        elif action == "input_datetime.set_datetime":
            ok_val = len(data["time"]) == 8 and data["time"][2] == ":"
        else:
            ok_val = action in ("input_boolean.turn_on", "input_boolean.turn_off")
        if not (ok_eid and ok_val):
            check(f"block {n} {action} {eid} {data}", False, True)
print(f"  rendered {len(rep['for_each']) * len(rep['sequence'])} actions; failures above if any")
check("block 1 backlight value", render(rep["sequence"][3]["data"]["value"], {}, at(12, 0), repeat={"item": rep["for_each"][0]}), "85")

print("\n" + ("ALL CHECKS PASSED" if not failures else f"{len(failures)} FAILED: {failures}"))
sys.exit(1 if failures else 0)
