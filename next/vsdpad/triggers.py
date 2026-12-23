"""Incoming triggers: Home Assistant, a script or anything else on your network can flash a key, put text on a key,
or switch a pad to a page, with one web request.

Off until you switch it on in Settings -> Incoming triggers. Switching it on makes a random key, shown once on the
settings page. Every request sends it ("Authorization: Bearer <key>"); only a fingerprint (SHA-256) is saved, in
data/triggers.json (never in a backup or a shared pack). Switching off, or making a new key, stops the old key at once.
It's a separate key from AI access: a trigger key can't read or change the layout, it can only do the things below.

Where to send it:
  * on a PC: POST http://<this PC>:8791/trigger (a small listener on the home network, only while this is on)
  * on the VSD Pad server: POST http://<server>:<its port>/trigger (the server hands it to the PC with the pad)

The body is one command or a list of up to 20:
  {"do": "flash", "page": "Home", "key": 3, "seconds": 10, "color": "#ff0000"}
  {"do": "text",  "page": "Home", "key": "Doorbell", "label": "Someone's here", "value": "21°", "icon": "🔔",
                  "color": [0, 120, 255], "seconds": 60}
  {"do": "clear", "page": "Home", "key": 3}          (leave out key for the whole page, both for everything)
  {"do": "page",  "page": "Lights", "pad": "Stream Deck"}   (leave out pad for every pad that has that page)
"page" is a page's name or id. "key" is a key number (1 = top left) or a key's label; with a label you can leave out
the page, and every key with that label is used. Nothing here is saved to the layout: text and flashes are gone when
their seconds are up, when they're cleared, or when VSD Pad restarts. Pressing a flashing key stops the flash.
"""
import json, re, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import ai
from .log import LOG
from .schema import ICON_REF_RE

DEFAULT_PORT = 8791
MAX_BODY = 64_000
MAX_COMMANDS = 20
FLASH_S = 5             # a flash lasts this long unless seconds says otherwise
MAX_S = 86_400          # nothing lasts more than a day
FLASH_COLOR = [255, 170, 0]
BLINK_HZ = 2            # a flashing key swaps between its flash color and its own look this often a second
HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")
COMMANDS = ("flash", "text", "clear", "page")


def flashed(img, color):
    """A key's picture washed with the flash color: plain to see on every theme, and on an empty key too."""
    from PIL import Image, ImageDraw
    from .render import S
    base = img.convert("RGB") if img is not None else Image.new("RGB", (S, S), (0, 0, 0))
    out = Image.blend(base, Image.new("RGB", base.size, tuple(color)), 0.6)
    w = max(4, base.size[0] // 16)
    ImageDraw.Draw(out).rectangle((0, 0, base.size[0] - 1, base.size[1] - 1), outline=tuple(color), width=w)
    return out


class TriggerError(ValueError):
    """A problem with a trigger the sender can fix (unknown page, bad color...)."""


class _Server(ThreadingHTTPServer):
    allow_reuse_address = sys.platform != "win32"   # as server.py: on Windows it would let two copies share the port
    daemon_threads = True


# ---- reading a command ---------------------------------------------------------------------------------
def _seconds(v, default, what):
    if v is None:
        return default
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= MAX_S:
        raise TriggerError(f"{what}: seconds must be a number from 0 to {MAX_S} (0 = until cleared)")
    return float(v) or None


def _color(v, what):
    if v is None:
        return None
    if isinstance(v, str) and HEX_RE.match(v.strip()):
        h = HEX_RE.match(v.strip()).group(1)
        return [int(h[i:i + 2], 16) for i in (0, 2, 4)]
    if isinstance(v, list) and len(v) == 3 and all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 255 for x in v):
        return list(v)
    raise TriggerError(f'{what}: color must be "#rrggbb" or [r, g, b]')


def _text(v, n, what, field):
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        v = f"{v:g}" if isinstance(v, float) else str(v)   # a sensor's number is fine as it is
    if not isinstance(v, str) or len(v) > n:
        raise TriggerError(f"{what}: {field} must be text of up to {n} characters")
    return v


def all_pages(cfg):
    """(layout, page) for every page: the profile in use first, then the pages of the other profiles."""
    seen = set()
    layouts = list(cfg.get("layouts") or [])
    for prof in (cfg.get("layout_profiles") or {}).get("list", []):
        layouts += (prof.get("saved") or {}).get("layouts") or []
    for lay in layouts:
        for pg in lay.get("pages", []):
            if pg.get("id") not in seen:
                seen.add(pg.get("id"))
                yield lay, pg


def _find_page(cfg, page, what):
    if not isinstance(page, str) or not page.strip():
        raise TriggerError(f"{what}: page must be a page's name or id")
    want = page.strip()
    pages = list(all_pages(cfg))
    hit = [(lay, pg) for lay, pg in pages if pg["id"] == want]
    if not hit:
        hit = [(lay, pg) for lay, pg in pages if pg.get("name", "").strip().lower() == want.lower()]
    if len(hit) > 1:
        raise TriggerError(f"{what}: more than one page is called {page!r}; use its id: " + ", ".join(p["id"] for _, p in hit))
    if not hit:
        raise TriggerError(f"{what}: no page {page!r}. Pages: " + ", ".join(f"{p.get('name')} ({p['id']})" for _, p in pages))
    return hit[0]


def _targets(cfg, c, what, need_key=True):
    """[(page id, slot)] for a command's page and key."""
    page, key = c.get("page"), c.get("key", c.get("slot"))
    if key is None:
        if need_key:
            raise TriggerError(f"{what}: say which key (its number, or its label)")
        return [(_find_page(cfg, page, what)[1]["id"], None)] if page is not None else [(None, None)]
    number = None
    if isinstance(key, int) and not isinstance(key, bool):
        number = key
    elif isinstance(key, str) and key.strip().isdigit():
        number = int(key.strip())
    elif not isinstance(key, str) or not key.strip():
        raise TriggerError(f"{what}: key must be a key number (1 = top left) or a key's label")
    if number is not None:
        if page is None:
            raise TriggerError(f"{what}: say which page key {number} is on")
        lay, pg = _find_page(cfg, page, what)
        n = lay.get("cols", 5) * lay.get("rows", 3)
        if not 1 <= number <= n:
            raise TriggerError(f"{what}: key must be 1-{n} on {pg.get('name')!r}")
        return [(pg["id"], number)]
    label = key.strip().lower()
    pages = [_find_page(cfg, page, what)] if page is not None else list(all_pages(cfg))
    out = [(pg["id"], int(s)) for _, pg in pages for s, k in pg.get("keys", {}).items()
           if isinstance(k, dict) and str(k.get("label") or "").strip().lower() == label]
    if not out:
        raise TriggerError(f"{what}: no key labelled {key!r}" + (f" on {pages[0][1].get('name')!r}" if page is not None else ""))
    return sorted(out)


def parse(cfg, body):
    """Check a request's commands against the layout and turn them into ops (page ids and key numbers)."""
    cmds = body if isinstance(body, list) else [body]
    if not cmds or len(cmds) > MAX_COMMANDS:
        raise TriggerError(f"send 1-{MAX_COMMANDS} commands")
    ops = []
    for i, c in enumerate(cmds, 1):
        what = f"command {i}" if len(cmds) > 1 else "trigger"
        if not isinstance(c, dict):
            raise TriggerError(f"{what}: must be an object like {{\"do\": \"flash\", ...}}")
        do = c.get("do")
        do = "text" if do == "set" else do
        if do not in COMMANDS:
            raise TriggerError(f"{what}: do must be one of " + ", ".join(COMMANDS))
        if do == "flash":
            secs = _seconds(c.get("seconds"), FLASH_S, what)
            color = _color(c.get("color"), what) or FLASH_COLOR
            ops += [{"op": "flash", "page": p, "slot": s, "seconds": secs, "color": color} for p, s in _targets(cfg, c, what)]
        elif do == "text":
            fields = {"label": _text(c.get("label", c.get("text")), 32, what, "label"),
                      "text": _text(c.get("value"), 32, what, "value"),
                      "icon": _text(c.get("icon"), 64, what, "icon"), "color": _color(c.get("color"), what)}
            if fields["icon"] and len(fields["icon"]) > 8 and not ICON_REF_RE.match(fields["icon"]):
                raise TriggerError(f'{what}: icon must be an emoji or symbol (up to 8 characters) or a pack icon like "outline:house"')
            fields = {k: v for k, v in fields.items() if v is not None}
            if not fields:
                raise TriggerError(f"{what}: give label, value, icon or color")
            secs = _seconds(c.get("seconds"), None, what)
            ops += [{"op": "text", "page": p, "slot": s, "fields": fields, "seconds": secs} for p, s in _targets(cfg, c, what)]
        elif do == "clear":
            ops += [{"op": "clear", "page": p, "slot": s} for p, s in _targets(cfg, c, what, need_key=False)]
        else:
            if c.get("page") is None:
                raise TriggerError(f"{what}: say which page")
            pad = c.get("pad")
            if pad is not None and (not isinstance(pad, str) or not pad.strip()):
                raise TriggerError(f"{what}: pad must be a pad's name or id")
            ops.append({"op": "page", "page": _find_page(cfg, c["page"], what)[1]["id"], "pad": pad and pad.strip()})
    return ops


# ---- the switch, the marks on the keys, the listener ------------------------------------------------
class Triggers:
    def __init__(self, app, port=DEFAULT_PORT):
        self.app, self.default_port = app, port
        self.access = ai.AIAccess(app.data_dir, "triggers.json", "vsdpad-trigger-")
        self._lock = threading.RLock()
        self.marks = {}          # (page id, slot) -> {"fields": {...}, "until": t, "flash": t, "flash_color": [...]}
        self.version = 0
        self.httpd, self.port, self.problem = None, None, ""
        self.last = None         # what the last trigger did, for the settings page

    # ---- on / off ----
    @property
    def on_server(self):
        return self.app.hub is not None   # the VSD Pad server takes triggers on its own port (server.py)

    def start(self):
        if self.access.info()["enabled"] and not self.on_server:
            self._serve()

    def _serve(self):
        with self._lock:
            if self.httpd:
                return
            for port in range(self.default_port, self.default_port + 10):
                try:
                    self.httpd = _Server(("0.0.0.0", port), self._handler())
                    self.port = port
                    break
                except OSError as e:
                    self.problem = f"Couldn't listen on the network: {e}"
            else:
                LOG.warning("triggers: %s", self.problem)
                return
            self.problem = ""
            threading.Thread(target=self.httpd.serve_forever, name="triggers-http", daemon=True).start()
            LOG.info("incoming triggers on port %s", self.port)

    def stop(self):
        with self._lock:
            httpd, self.httpd = self.httpd, None
        if httpd:
            httpd.shutdown()
            httpd.server_close()

    def set_enabled(self, on):
        info = self.access.set_enabled(on)
        if not on:
            self.stop()
            self.clear_all()
        elif not self.on_server:
            self._serve()
        return info

    def new_key(self):
        info = self.access.new_key()
        if not self.on_server:
            self._serve()
        return info

    # ---- a request ----
    def request(self, auth_header, body):
        """(HTTP status, answer) for POST /trigger, from either listener."""
        if not self.access.check(auth_header or ""):
            time.sleep(0.3)   # slow down guessing
            if not self.access.info()["enabled"]:
                return 401, {"error": "Incoming triggers are off. Switch them on in VSD Pad: Settings & backup, Incoming triggers."}
            return 401, {"error": "Wrong trigger key. Make a new one in VSD Pad: Settings & backup, Incoming triggers."}
        try:
            ops = parse(self.app.store.get(), body)
            done = self.send(ops)
        except TriggerError as e:
            return 400, {"error": str(e)}
        self.last = {"time": time.time(), "did": done}
        return 200, {"ok": True, "did": done}

    def send(self, ops):
        """Do the ops here, or on the server hand them to every connected PC."""
        if self.on_server:
            if not self.app.hub.broadcast({"do": "trigger", "ops": ops}):
                raise TriggerError("No PC is connected to the VSD Pad server, so no pad can show it.")
            return describe(ops)
        return self.apply(ops)

    def apply(self, ops):
        """Do ops (already checked by parse, here or on the server). Returns what was done, in words."""
        now = time.monotonic()
        done = []
        with self._lock:
            for op in ops if isinstance(ops, list) else []:
                if not isinstance(op, dict):
                    continue
                kind, page, slot = op.get("op"), op.get("page"), op.get("slot")
                if kind in ("flash", "text") and isinstance(page, str) and isinstance(slot, int):
                    m = self.marks.setdefault((page, slot), {})
                    secs = op.get("seconds")
                    secs = min(float(secs), MAX_S) if isinstance(secs, (int, float)) and secs > 0 else None
                    if kind == "flash":
                        m["flash"] = now + (secs or MAX_S)
                        m["flash_color"] = op.get("color") or FLASH_COLOR
                    else:
                        m["fields"] = dict(op.get("fields") or {})
                        m["until"] = now + secs if secs else None
                elif kind == "clear":
                    for k in [k for k in self.marks if (page is None or k[0] == page) and (slot is None or k[1] == slot)]:
                        del self.marks[k]
                elif kind == "page" and isinstance(page, str):
                    n = self._goto(page, op.get("pad"))
                    if not n and not self.app.follower:
                        raise TriggerError("No connected pad shows the profile that page is in." if not op.get("pad")
                                           else f"No connected pad {op['pad']!r} has that page.")
                done.append(describe([op])[0])
            self.version += 1
        return done

    def _goto(self, page_id, pad):
        n = 0
        for r in self.app.runners():
            if pad and pad.lower() not in (r.info.id.lower(), str(r.dcfg().get("name", "")).lower()):
                continue
            pages = r.layout()["pages"]
            if any(p["id"] == page_id for p in pages):
                r.nav.configure(pages)
                r.nav.goto_id(page_id)
                n += 1
        return n

    def clear_all(self):
        with self._lock:
            if self.marks:
                self.marks.clear()
                self.version += 1

    def pressed(self, page_id, slot):
        """A key was pressed on the pad: stop its flash (its text stays)."""
        with self._lock:
            m = self.marks.get((page_id, slot))
            if m and m.pop("flash", None) is not None:
                self.version += 1
                if not m.get("fields"):
                    del self.marks[(page_id, slot)]

    # ---- drawing (DeviceRunner) ----
    def draw_state(self, now):
        """Something hashable that changes whenever a pad has to redraw: a change, an expiry, a blink."""
        with self._lock:
            if not self.marks:
                return self.version, None
            changed, flashing = False, False
            for k, m in list(self.marks.items()):
                if m.get("until") and m["until"] <= now:
                    m.pop("fields", None), m.pop("until", None)
                    changed = True
                if m.get("flash") and m["flash"] <= now:
                    m.pop("flash", None)
                    changed = True
                if not m.get("fields") and not m.get("flash"):
                    del self.marks[k]
                flashing = flashing or bool(m.get("flash"))
            if changed:
                self.version += 1
            return self.version, int(now * BLINK_HZ * 2) % 2 if flashing else None

    def overlay(self, page_id, slot, live, now):
        """The live content a key shows with a trigger's text on top."""
        m = self.marks.get((page_id, slot)) if self.marks else None
        if not m or not m.get("fields"):
            return live
        return {**(live or {}), **m["fields"]}

    def flash_color(self, page_id, slot, now):
        """The color to wash a flashing key with right now (None between blinks, or if it isn't flashing)."""
        m = self.marks.get((page_id, slot)) if self.marks else None
        if m and m.get("flash") and m["flash"] > now and int(now * BLINK_HZ * 2) % 2 == 0:
            return m.get("flash_color") or FLASH_COLOR
        return None

    # ---- settings page ----
    def info(self, server_url=None):
        """server_url: the VSD Pad server's own address (it takes triggers there, see server.py)."""
        from .remote import lan_addresses
        if self.on_server and server_url:
            url = server_url.rstrip("/") + "/trigger"
        else:
            url = f"http://{(lan_addresses() or ['127.0.0.1'])[0]}:{self.port or self.default_port}/trigger"
        return {**self.access.info(), "url": url, "server": self.on_server, "listening": bool(self.httpd) or self.on_server,
                "problem": self.problem, "follower": bool(self.app.follower), "last": self.last,
                "pages": [{"id": pg["id"], "name": pg.get("name", "")} for _, pg in all_pages(self.app.store.get())]}

    # ---- the listener (PCs) ----
    def _handler(self):
        trig = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, obj, code=200, extra=()):
                data = json.dumps(obj, ensure_ascii=False).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                for k, v in extra:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path.split("?")[0] == "/trigger":
                    return self._json({"error": "Send triggers with POST (JSON)."}, 405, [("Allow", "POST")])
                self._json({"error": "not found"}, 404)

            def do_POST(self):
                code, obj = read_post(self.path, self.headers, self.rfile)
                if code is None:
                    code, obj = trig.request(self.headers.get("Authorization", ""), obj)
                self._json(obj, code, [("WWW-Authenticate", 'Bearer realm="VSD Pad"')] if code == 401 else ())

        return Handler


def read_post(path, headers, rfile):
    """(None, body) for a well-formed POST /trigger, else (status, error answer)."""
    if path.split("?")[0] != "/trigger":
        return 404, {"error": "not found"}
    if headers.get("Origin") is not None:   # a web page in someone's browser: never (scripts and Home Assistant send none)
        return 403, {"error": "bad origin"}
    if not headers.get("Content-Type", "").startswith("application/json"):
        return 415, {"error": "Send JSON (Content-Type: application/json)."}
    try:
        n = int(headers.get("Content-Length") or 0)
    except ValueError:
        n = -1
    if not 0 < n <= MAX_BODY:
        return 413 if n > MAX_BODY else 400, {"error": "empty or too big"}
    try:
        return None, json.loads(rfile.read(n).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return 400, {"error": "That isn't valid JSON."}


def describe(ops):
    out = []
    for op in ops:
        where = (f"key {op.get('slot')} on " if op.get("slot") else "") + (f"page {op.get('page')}" if op.get("page") else "every page")
        out.append({"flash": f"flashing {where}", "text": f"text on {where}", "clear": f"cleared {where}",
                    "page": f"showing page {op.get('page')}" + (f" on {op.get('pad')}" if op.get("pad") else "")}.get(op.get("op"), "?"))
    return out
