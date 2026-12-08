"""Ready-made pages: one click on the Keys tab adds a whole page that already works (Streaming, Music, Smart home, ...).

`catalog(app)` lists them (with a note when a plugin still needs setting up); `build(app, tid, cols, rows)` returns a
page for that grid. Keys are listed most useful first, so a small pad (a 6-key Mini) gets the ones that matter.
Pages that need a service (OBS, Home Assistant / Hue, Discord) fill in your real scenes / lights where they can.
"""
from .actions import Context
from .log import LOG
from .migrate import new_id

MAX_NAME = 24


def _step(plugin, action, **params):
    return [{"plugin": plugin, "action": action, "params": params}]


def key(label, icon, color, tap=None, live=None):
    k = {"label": label[:32], "icon": icon, "color": list(color)}
    if tap:
        k["tap"] = tap
    if live:
        k["live"] = {"plugin": live[0], "widget": live[1], "params": live[2] if len(live) > 2 else {}}
    return k


RED, GREEN, BLUE, ORANGE, PURPLE, YELLOW, GREY = (255, 90, 90), (91, 214, 138), (90, 140, 255), (255, 170, 40), \
    (170, 120, 255), (255, 210, 80), (200, 200, 210)


def _configured(app, pid, *keys):
    s = app.store.plugin_settings(pid)
    return all(str(s.get(k) or "").strip() for k in keys)


def _api(app, pid, name, payload=None):
    p = app.plugins.get(pid)
    if p is None:
        return []
    try:
        got = p.api(name, payload or {}, Context(app, settings=app.store.plugin_settings(pid)))
        return got if isinstance(got, list) else []
    except Exception as e:   # not reachable right now: the page still works, without those keys
        LOG.info("ready-made page: %s %s: %s", pid, name, e)
        return []


# ---- the pages ----------------------------------------------------------------------------------
def streaming(app):
    keys = [key("Go live", "theme:broadcast", RED, _step("obs", "stream", do="toggle"), ("obs", "stream")),
            key("Record", "theme:record", RED, _step("obs", "record", do="toggle"), ("obs", "record")),
            key("Mic", "theme:microphone-slash", ORANGE, _step("obs", "mute", input="Mic/Aux", do="toggle"),
                ("obs", "mute", {"input": "Mic/Aux"}))]
    if "discord" in app.plugins and _configured(app, "discord", "client_id"):
        keys.append(key("Discord mic", "theme:microphone-slash", PURPLE, _step("discord", "mute", do="toggle"),
                        ("discord", "mute")))
    for s in _api(app, "obs", "scenes")[:6]:
        name = str(s.get("value") or "")
        if name:
            keys.append(key(name, "theme:monitor-play", BLUE, _step("obs", "scene", scene=name), ("obs", "scene", {"scene": name})))
    keys += [key("Replay", "theme:film-slate", PURPLE, _step("obs", "replay")),
             key("Virtual cam", "theme:video-camera", BLUE, _step("obs", "vcam")),
             key("Time", "theme:clock", YELLOW, live=("clock", "time")),
             key("CPU", "theme:cpu", GREEN, live=("sysinfo", "cpu"))]
    return keys


def music(app):
    keys = [key("Now playing", "theme:music-notes", GREEN, _step("nowplaying", "toggle", app=""), ("nowplaying", "now", {"app": ""})),
            key("Previous", "theme:skip-back", BLUE, _step("nowplaying", "prev", app="")),
            key("Play / pause", "theme:play-pause", GREEN, _step("nowplaying", "toggle", app="")),
            key("Next", "theme:skip-forward", BLUE, _step("nowplaying", "next", app="")),
            key("Vol -", "theme:speaker-low", BLUE, _step("system", "media", key="vol_down")),
            key("Mute", "theme:speaker-x", RED, _step("system", "media", key="mute")),
            key("Vol +", "theme:speaker-high", BLUE, _step("system", "media", key="vol_up"))]
    for k in keys[4:]:
        k["repeat"] = k["label"] != "Mute"   # hold to keep turning it up / down
    return keys


def smart_home(app):
    keys = []
    if _configured(app, "homeassistant", "url", "token"):
        for e in _api(app, "homeassistant", "entities", {"domains": ["light", "switch", "fan", "scene"]})[:14]:
            eid, label = e.get("value", ""), str(e.get("label", "")).split(" (")[0]
            dom = eid.split(".")[0]
            if dom == "scene":
                keys.append(key(label, "theme:sparkle", PURPLE, _step("homeassistant", "scene", entity=eid)))
            else:
                icon = {"light": "theme:lightbulb", "fan": "theme:fan"}.get(dom, "theme:power")
                keys.append(key(label, icon, YELLOW if dom == "light" else BLUE,
                                _step("homeassistant", "toggle", entity=eid), ("homeassistant", "state", {"entity": eid})))
    if _configured(app, "hue", "bridge_ip", "app_key"):
        for r in _api(app, "hue", "rooms")[:6]:
            keys.append(key(str(r.get("label", "Room")), "theme:house", YELLOW, _step("hue", "toggle_room", room=r.get("value")),
                            ("hue", "room", {"room": r.get("value")})))
        for li in _api(app, "hue", "lights")[:8]:
            keys.append(key(str(li.get("label", "Light")), "theme:lightbulb", YELLOW, _step("hue", "toggle_light", light=li.get("value")),
                            ("hue", "light", {"light": li.get("value")})))
    if not keys:
        raise ValueError("Set up Home Assistant or Philips Hue on the Plugins tab first, so this page can use your lights.")
    keys.append(key("Weather", "theme:cloud-sun", BLUE, live=("weather", "now")))
    return keys


def desk(app):
    keys = [key("Time", "theme:clock", YELLOW, live=("clock", "time")),
            key("Date", "theme:calendar-blank", BLUE, live=("clock", "date"))]
    if _configured(app, "calendar", "ics_url"):
        keys.append(key("Next event", "theme:calendar", BLUE, _step("calendar", "open"), ("calendar", "next")))
    if _configured(app, "weather", "place"):
        keys.append(key("Weather", "theme:cloud-sun", BLUE, live=("weather", "now")))
    keys += [key("Focus 25", "theme:timer", ORANGE, _step("timer", "toggle", name="focus", minutes=25), ("timer", "countdown", {"name": "focus"})),
             key("Break 5", "theme:coffee", GREEN, _step("timer", "toggle", name="break", minutes=5), ("timer", "countdown", {"name": "break"})),
             key("CPU", "theme:cpu", GREEN, live=("sysinfo", "cpu")),
             key("Memory", "theme:memory", PURPLE, live=("sysinfo", "ram")),
             key("Screenshot", "theme:selection", BLUE, _step("system", "hotkey", keys="win+shift+s")),
             key("Task Manager", "theme:list-checks", GREY, _step("system", "hotkey", keys="ctrl+shift+esc")),
             key("Lock PC", "theme:lock", RED, _step("system", "hotkey", keys="win+l"))]
    return keys


def discord_page(app):
    return [key("Mute", "theme:microphone-slash", RED, _step("discord", "mute", do="toggle"), ("discord", "mute")),
            key("Deafen", "theme:headphones", RED, _step("discord", "deafen", do="toggle"), ("discord", "deafen")),
            key("Vol -", "theme:speaker-low", BLUE, _step("system", "media", key="vol_down")),
            key("Vol +", "theme:speaker-high", BLUE, _step("system", "media", key="vol_up")),
            key("Time", "theme:clock", YELLOW, live=("clock", "time"))]


# id: (name, description, builder, (plugin id, setting keys needed) or None)
TEMPLATES = {
    "streaming": ("Streaming", "Go live, record, mic, your OBS scenes, replay, virtual cam.", streaming, ("obs", ())),
    "music": ("Music", "Now playing, previous / play / next, volume (any player on this PC).", music, None),
    "smarthome": ("Smart home", "Your lights and switches from Home Assistant or Hue, lit when on.", smart_home, None),
    "desk": ("Desk", "Clock, next meeting, focus timer, CPU, screenshot, lock.", desk, None),
    "discord": ("Discord", "Mute and deafen with your real voice state.", discord_page, ("discord", ("client_id",))),
}


def catalog(app):
    out = []
    for tid, (name, desc, _fn, need) in TEMPLATES.items():
        note = ""
        if need and need[0] not in app.plugins:
            continue
        if need and not _configured(app, need[0], *need[1]):
            note = f"Set up {app.plugins[need[0]].name} on the Plugins tab first."
        elif tid == "smarthome" and not (_configured(app, "homeassistant", "url", "token") or _configured(app, "hue", "bridge_ip", "app_key")):
            note = "Set up Home Assistant or Hue on the Plugins tab first."
        out.append({"id": tid, "name": name, "description": desc, "note": note})
    return out


def build(app, tid, cols, rows, used_ids=()):
    """A new page {id, name, keys} for a cols x rows grid. Keys that aren't installed are left out."""
    if tid not in TEMPLATES:
        raise ValueError("unknown ready-made page")
    name, _desc, fn, _need = TEMPLATES[tid]
    keys = [k for k in fn(app) if all(s["plugin"] in app.plugins for s in k.get("tap", []))
            and (not k.get("live") or k["live"]["plugin"] in app.plugins)]
    n = max(1, int(cols) * int(rows))
    used = set(used_ids)
    pid = new_id(used)
    return {"id": pid, "name": name[:MAX_NAME], "folder": False,
            "keys": {str(i + 1): k for i, k in enumerate(keys[:n])}}
