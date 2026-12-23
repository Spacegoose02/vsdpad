"""AI access: an MCP server so an assistant like Claude can see and drive your pads.

Off until you switch it on in Settings -> AI access. Switching it on makes a random key, shown once on the settings
page. The assistant sends it with every request ("Authorization: Bearer <key>"); only a fingerprint (SHA-256) is
saved, in data/ai.json (not in config.json, so it's never in a backup or a shared pack). Switching off, or making a
new key, stops the old key at once.

The MCP endpoint is POST /mcp on the settings server (Streamable HTTP, JSON answers only). It uses the same guards as
the settings page (localhost only, Host and Origin checked); on the VSD Pad server it's on the network like the rest.

What the assistant can do: see the pads and pages, read keys, list what keys can do (from the plugins), change a key,
add a page, press a key, try steps, switch page, undo, and look at a picture of a page or a key. It can't read or change
plugin settings or secrets (Home Assistant token, Hue key...), the server password, or paired phones.
"""
import base64, copy, hashlib, io, json, os, secrets, threading, time

from . import __version__
from .log import LOG
from .schema import ConfigError, GESTURES, validate_key, validate_step

PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_STEPS = 20          # like the Try button


def _hash(key):
    return hashlib.sha256(key.encode()).hexdigest()


class AIAccess:
    """The on/off switch and the key (Settings -> AI access). Incoming triggers (triggers.py) use one of these too,
    with their own file and key."""

    def __init__(self, data_dir, filename="ai.json", prefix="vsdpad-ai-"):
        self.path = os.path.join(data_dir, filename)
        self.prefix = prefix
        self._lock = threading.Lock()
        try:
            with open(self.path, encoding="utf-8") as f:
                st = json.load(f)
            self.state = {"enabled": bool(st.get("enabled")), "key_hash": str(st.get("key_hash") or ""),
                          "made": float(st.get("made") or 0), "used": float(st.get("used") or 0)}
        except (OSError, ValueError, AttributeError, TypeError):
            self.state = {"enabled": False, "key_hash": "", "made": 0, "used": 0}
        self._saved_used = self.state["used"]

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f)
        os.replace(tmp, self.path)

    def info(self):
        with self._lock:
            return {"enabled": self.state["enabled"], "has_key": bool(self.state["key_hash"]),
                    "made": self.state["made"] or None, "used": self.state["used"] or None}

    def set_enabled(self, on):
        """Switching on the first time (or after a new key was asked for) returns the key, once."""
        with self._lock:
            self.state["enabled"] = bool(on)
            key = None
            if on and not self.state["key_hash"]:
                key = self._new_key()
            self._save()
        return {**self.info(), "key": key}

    def new_key(self):
        with self._lock:
            key = self._new_key()
            self.state["enabled"] = True
            self._save()
        return {**self.info(), "key": key}

    def _new_key(self):
        key = self.prefix + secrets.token_urlsafe(32)
        self.state.update(key_hash=_hash(key), made=time.time(), used=0)
        return key

    def check(self, auth_header):
        """True if AI access is on and the request carries the key."""
        if not auth_header.startswith("Bearer "):
            return False
        given = auth_header[7:].strip()
        with self._lock:
            if not (self.state["enabled"] and self.state["key_hash"]) or len(given) > 200:
                return False
            ok = secrets.compare_digest(_hash(given), self.state["key_hash"])
            if ok:
                now = time.time()
                self.state["used"] = now
                if now - self._saved_used > 600:   # "last used" on the settings page, without a write per request
                    self._saved_used = now
                    try:
                        self._save()
                    except OSError:
                        pass
            return ok


# ---- the tools ---------------------------------------------------------------------------------------
KEY_HELP = (
    'A key is a JSON object: {"label": "up to 32 chars", "icon": "an emoji or symbol (up to 8 chars), or an icon '
    'like \\"outline:house\\"", "color": [r, g, b], "tap": [steps], "hold": [steps], "double": [steps], '
    '"repeat": true/false (repeat tap while held), "live": {"plugin", "widget", "params"} (content that updates by '
    'itself)}. All fields are optional. A step is {"plugin": "<plugin id>", "action": "<action id>", "params": {...}}, '
    'or {"wait": seconds (0-60)}, or {"loop": times (0 = until the key is pressed again)}. Use list_actions to see the '
    'plugins, their actions and widgets, and the params each one takes. Page and folder keys use the "pages" plugin.')


def _obj(props, required=()):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


PAGE = {"type": "string", "description": "Page id or page name (see get_status)"}
DEVICE = {"type": "string", "description": "Pad id from get_status. Leave out to use the pad that shows this page's layout"}
TOOLS = [
    {"name": "get_status", "title": "See the pads and pages",
     "description": "The pads (connected or not, which page they show), every page (id, name, layout, grid size), "
                    "the theme and whether this is a PC or the VSD Pad server. Start here.",
     "inputSchema": _obj({}), "annotations": {"readOnlyHint": True}},
    {"name": "list_actions", "title": "List what keys can do",
     "description": "What a key can do, from the plugins (open apps, keyboard shortcuts, Home Assistant, Hue, OBS, "
                    "media, pages...). Without plugin: every plugin with its action and widget names. With plugin: "
                    "the full params of each action and widget. " + KEY_HELP,
     "inputSchema": _obj({"plugin": {"type": "string", "description": "Plugin id for full details"}}),
     "annotations": {"readOnlyHint": True}},
    {"name": "get_page", "title": "Read a page's keys",
     "description": "The keys on one page, by slot number (1 = top left, counting along each row).",
     "inputSchema": _obj({"page": PAGE}, ["page"]), "annotations": {"readOnlyHint": True}},
    {"name": "set_key", "title": "Change a key",
     "description": "Save a key on a page (replaces what's in that slot), or clear the slot with key = null. "
                    "Saved at once and kept in the history, so undo can take it back. " + KEY_HELP,
     "inputSchema": _obj({"page": PAGE, "slot": {"type": "integer", "minimum": 1, "description": "Key number, 1 = top left"},
                          "key": {"type": ["object", "null"], "description": "The key, or null to clear the slot"}},
                         ["page", "slot", "key"]),
     "annotations": {"destructiveHint": True, "idempotentHint": True}},
    {"name": "add_page", "title": "Add a page",
     "description": "Add an empty page (or folder) to a layout. Returns its id. Folders are opened from a key "
                    "(pages plugin, action open) and skipped by Next/Previous.",
     "inputSchema": _obj({"name": {"type": "string", "maxLength": 24},
                          "layout": {"type": "string", "description": "Layout id (default: the first)"},
                          "folder": {"type": "boolean"}}, ["name"]),
     "annotations": {"destructiveHint": False}},
    {"name": "press_key", "title": "Press a key",
     "description": "Do what a key does, as if it were pressed on the pad (this really happens: apps open, lights "
                    "switch...). Leave out page to press the key on the page the pad shows now.",
     "inputSchema": _obj({"slot": {"type": "integer", "minimum": 1}, "page": PAGE, "device": DEVICE,
                          "gesture": {"type": "string", "enum": list(GESTURES), "description": "Default tap"}}, ["slot"]),
     "annotations": {"destructiveHint": True, "openWorldHint": True}},
    {"name": "run_steps", "title": "Try steps",
     "description": f"Run up to {MAX_STEPS} steps without saving them to a key, like the Try button. Steps are "
                    "checked the same way as a saved key's. " + KEY_HELP,
     "inputSchema": _obj({"steps": {"type": "array", "items": {"type": "object"}, "maxItems": MAX_STEPS}, "device": DEVICE}, ["steps"]),
     "annotations": {"destructiveHint": True, "openWorldHint": True}},
    {"name": "go_to_page", "title": "Show a page on the pad",
     "inputSchema": _obj({"page": PAGE, "device": DEVICE}, ["page"]),
     "description": "Switch a pad to a page.", "annotations": {"destructiveHint": False, "idempotentHint": True}},
    {"name": "preview_page", "title": "Picture of a page",
     "description": "A picture of a whole page as the pad draws it (live keys show their current or sample values).",
     "inputSchema": _obj({"page": PAGE, "theme": {"type": "string", "description": "Theme id (default: the page's)"}}, ["page"]),
     "annotations": {"readOnlyHint": True}},
    {"name": "preview_key", "title": "Picture of a key",
     "description": "A picture of one key: a saved one (page + slot), or a key object you're designing (key), "
                    "to check how it looks before set_key.",
     "inputSchema": _obj({"page": PAGE, "slot": {"type": "integer", "minimum": 1}, "key": {"type": "object"},
                          "theme": {"type": "string"}}),
     "annotations": {"readOnlyHint": True}},
    {"name": "undo", "title": "Undo the last change",
     "description": "Put the layout back as it was before the last saved change (from here or the settings page).",
     "inputSchema": _obj({}), "annotations": {"destructiveHint": True}},
]


class ToolError(Exception):
    """A problem the assistant should see and can fix (bad page name, invalid key...)."""


class MCP:
    """JSON-RPC for the Model Context Protocol (tools only)."""

    def __init__(self, server):
        self.srv, self.app = server, server.app

    # ---- JSON-RPC ------------------------------------------------------------------------------
    def handle(self, msg):
        """One message or a batch (list). Returns the reply, or None for notifications."""
        if isinstance(msg, list):
            out = [r for r in (self._one(m) for m in msg) if r is not None]
            return out or None
        return self._one(msg)

    def _one(self, msg):
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method", ""), str):
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
        if "id" not in msg:
            return None   # a notification (initialized, cancelled...): nothing to answer
        mid, method, params = msg["id"], msg.get("method"), msg.get("params") or {}
        try:
            if method == "initialize":
                asked = params.get("protocolVersion")
                result = {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                          "capabilities": {"tools": {"listChanged": False}},
                          "serverInfo": {"name": "vsdpad", "title": "VSD Pad", "version": __version__},
                          "instructions": "VSD Pad drives VSD M18 and Stream Deck pads. Call get_status first, then "
                                          "get_page / list_actions before changing keys. preview_page shows the result."}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = self.call(str(params.get("name", "")), params.get("arguments") or {})
            else:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}
        except Exception as e:   # noqa: BLE001
            LOG.exception("MCP %s", method)
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}}
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def call(self, name, args):
        fn = getattr(self, "t_" + name, None)
        if fn is None or not any(t["name"] == name for t in TOOLS):
            return _error(f"Unknown tool {name!r}")
        if not isinstance(args, dict):
            return _error("arguments must be an object")
        try:
            out = fn(**args)
        except TypeError as e:
            return _error(f"Bad arguments: {e}")
        except (ToolError, ConfigError, ValueError, KeyError, LookupError) as e:
            return _error(str(e).strip("'\""))
        if isinstance(out, dict) and "_image" in out:
            buf = io.BytesIO()
            out["_image"].save(buf, "PNG")
            return {"content": [{"type": "image", "data": base64.b64encode(buf.getvalue()).decode(), "mimeType": "image/png"},
                                {"type": "text", "text": out.get("text", "")}]}
        return {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}], "structuredContent": out}

    # ---- helpers -------------------------------------------------------------------------------
    def _cfg(self):
        return self.app.store.get()

    def _find(self, cfg, page):
        """(layout, page) by page id or name."""
        if not isinstance(page, str) or not page.strip():
            raise ToolError("Say which page (its id or name; get_status lists them).")
        want = page.strip()
        for lay in cfg["layouts"]:
            for pg in lay["pages"]:
                if pg["id"] == want:
                    return lay, pg
        hits = [(lay, pg) for lay in cfg["layouts"] for pg in lay["pages"] if pg["name"].strip().lower() == want.lower()]
        if len(hits) == 1:
            return hits[0]
        if hits:
            raise ToolError(f"More than one page is called {page!r}; use its id: " + ", ".join(p["id"] for _, p in hits))
        raise ToolError(f"No page {page!r}. Pages: " + ", ".join(f"{p['name']} ({p['id']})" for lay in cfg["layouts"] for p in lay["pages"]))

    def _editable(self):
        if self.app.follower:
            raise ToolError(f"This PC gets its layout from the VSD Pad server. Connect the assistant to the server "
                            f"({self.app.follower.url}) to change keys.")

    def _devices(self):
        return self.app.status().get("devices", [])

    def _pick_device(self, device, layout_id):
        devs = self._devices()
        if device:
            if not any(d.get("id") == device for d in devs):
                raise ToolError(f"No pad {device!r}. Pads: " + (", ".join(d["id"] for d in devs) or "none connected"))
            return device
        for d in devs:
            if d.get("connected") and d.get("layout") == layout_id:
                return d["id"]
        return next((d["id"] for d in devs if d.get("connected")), None)

    @staticmethod
    def _slot(lay, slot):
        n = lay["cols"] * lay["rows"]
        if isinstance(slot, bool) or not isinstance(slot, int) or not 1 <= slot <= n:
            raise ToolError(f"slot must be 1-{n} on this {lay['cols']}x{lay['rows']} layout")
        return str(slot)

    # ---- tools ---------------------------------------------------------------------------------
    def t_get_status(self):
        cfg = self._cfg()
        from . import layoutprofiles
        prof = layoutprofiles.active(cfg)
        return {
            "mode": "server" if self.app.hub else ("follower" if self.app.follower else "pc"),
            "theme": cfg.get("theme", "modern"),
            "editing_profile": prof,
            "pads": [{k: d.get(k) for k in ("id", "name", "model", "connected", "cols", "rows", "layout", "page_id", "profile_name")}
                     for d in self._devices()],
            "layouts": [{"id": lay["id"], "name": lay["name"], "cols": lay["cols"], "rows": lay["rows"],
                         "pages": [{"id": p["id"], "name": p["name"], "folder": bool(p.get("folder")), "keys": len(p["keys"])}
                                   for p in lay["pages"]]} for lay in cfg["layouts"]],
        }

    def t_list_actions(self, plugin=None):
        if plugin:
            p = self.app.plugins.get(plugin)
            if not p:
                raise ToolError(f"No plugin {plugin!r}. Plugins: " + ", ".join(self.app.plugins))
            d = p.describe()
            return {"id": d["id"], "name": d["name"], "description": d["description"],
                    "actions": d["actions"], "widgets": {w: {k: v for k, v in spec.items() if k != "sample"}
                                                         for w, spec in d["widgets"].items()}}
        return {"plugins": [{"id": p.id, "name": p.name, "description": p.description,
                             "actions": {a: s.get("label", a) for a, s in p.actions.items()},
                             "widgets": {w: s.get("label", w) for w, s in p.widgets.items()}}
                            for p in self.app.plugins.values() if p.actions or p.widgets],
                "key_format": KEY_HELP}

    def t_get_page(self, page):
        lay, pg = self._find(self._cfg(), page)
        return {"layout": lay["id"], "cols": lay["cols"], "rows": lay["rows"], "id": pg["id"], "name": pg["name"],
                "folder": bool(pg.get("folder")), "theme": pg.get("theme") or None,
                "keys": {s: pg["keys"][s] for s in sorted(pg["keys"], key=int)}}

    def t_set_key(self, page, slot, key):
        self._editable()
        lay, pg = self._find(self._cfg(), page)
        s = self._slot(lay, slot)
        if key is not None:
            validate_key(key, f"{pg['name']} key {s}")
        pid = pg["id"]

        def apply(cfg):
            for lay2 in cfg["layouts"]:
                for pg2 in lay2["pages"]:
                    if pg2["id"] == pid:
                        if key is None:
                            pg2["keys"].pop(s, None)
                        else:
                            pg2["keys"][s] = copy.deepcopy(key)
                        return
            raise ToolError("That page was just removed.")
        self.app.store.update(apply)
        return {"ok": True, "page": pid, "slot": int(s), "key": key}

    def t_add_page(self, name, layout=None, folder=False):
        self._editable()
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 24:
            raise ToolError("name must be 1-24 characters")
        cfg = self._cfg()
        lay_id = layout or cfg["layouts"][0]["id"]
        if not any(lay["id"] == lay_id for lay in cfg["layouts"]):
            raise ToolError(f"No layout {layout!r}. Layouts: " + ", ".join(lay["id"] for lay in cfg["layouts"]))
        used = {p["id"] for lay in cfg["layouts"] for p in lay["pages"]}
        for prof in (cfg.get("layout_profiles") or {}).get("list", []):   # ids are unique across every profile
            for lay in (prof.get("saved") or {}).get("layouts") or []:
                used |= {p.get("id") for p in lay.get("pages", [])}
        pid = next(i for i in ("p" + secrets.token_hex(4) for _ in range(100)) if i not in used)

        def apply(cfg):
            lay = next(lay for lay in cfg["layouts"] if lay["id"] == lay_id)
            lay["pages"].append({"id": pid, "name": name.strip(), "folder": bool(folder), "keys": {}})
        self.app.store.update(apply)
        return {"ok": True, "id": pid, "layout": lay_id}

    def _run(self, steps, device, layout_id):
        if not isinstance(steps, list) or not steps:
            raise ToolError("Nothing to run.")
        if len(steps) > MAX_STEPS:
            raise ToolError(f"Up to {MAX_STEPS} steps at a time.")
        for i, st in enumerate(steps, 1):
            validate_step(st, f"step {i}")
        dev = self._pick_device(device, layout_id)
        r = self.srv.run({"steps": steps, "device": dev, "layout": layout_id})
        return {"ok": True, "device": dev, "sent_to_pc": bool(r.get("sent")),
                "note": "Steps after a wait run in the background; errors from them show on the pad and in the settings page."
                if any("wait" in s for s in steps) else None}

    def t_press_key(self, slot, page=None, device=None, gesture="tap"):
        if gesture not in GESTURES:
            raise ToolError("gesture must be tap, hold or double")
        cfg = self._cfg()
        if page:
            lay, pg = self._find(cfg, page)
        else:
            dev = self._pick_device(device, None)
            d = next((d for d in self._devices() if d["id"] == dev), None)
            if not d or not d.get("page_id"):
                raise ToolError("No pad is connected; say which page.")
            lay, pg = self._find(cfg, d["page_id"])
            device = dev
        s = self._slot(lay, slot)
        key = pg["keys"].get(s)
        if not key:
            raise ToolError(f"Key {s} on {pg['name']} is empty.")
        steps = key.get(gesture) or []
        if not steps:
            raise ToolError(f"Key {s} on {pg['name']} has nothing to do on {gesture}"
                            + (f" (it has: {', '.join(g for g in GESTURES if key.get(g))})" if any(key.get(g) for g in GESTURES) else "") + ".")
        dev = self._pick_device(device, lay["id"])
        return {**self._run(steps, dev, lay["id"]), "pressed": f"{pg['name']} key {s} ({gesture})"}

    def t_run_steps(self, steps, device=None):
        lay_id = None
        if device:
            d = next((d for d in self._devices() if d.get("id") == device), None)
            lay_id = d.get("layout") if d else None
        return self._run(steps, device and self._pick_device(device, lay_id), lay_id or self._cfg()["layouts"][0]["id"])

    def t_go_to_page(self, page, device=None):
        lay, pg = self._find(self._cfg(), page)
        dev = self._pick_device(device, lay["id"])
        if not dev:
            raise ToolError("No pad is connected.")
        self.srv.goto({"device": dev, "layout": lay["id"], "page": pg["id"]})
        return {"ok": True, "device": dev, "page": pg["id"]}

    def t_preview_page(self, page, theme=None):
        cfg = self._cfg()
        lay, pg = self._find(cfg, page)
        th = theme or pg.get("theme") or cfg.get("theme", "modern")
        live = {s: self.app.live_content(k, True) for s, k in pg["keys"].items() if k.get("live")}
        img = self.app.renderer.grid(th, pg["keys"], lay["cols"], lay["rows"], live)
        return {"_image": img, "text": f"{pg['name']} ({lay['cols']}x{lay['rows']}, theme {th})"}

    def t_preview_key(self, page=None, slot=None, key=None, theme=None):
        cfg = self._cfg()
        cols, rows, th = 5, 3, theme or cfg.get("theme", "modern")
        if page:
            lay, pg = self._find(cfg, page)
            cols, rows, th = lay["cols"], lay["rows"], theme or pg.get("theme") or th
        if key is None:
            if not page or slot is None:
                raise ToolError("Give page and slot, or a key object.")
            key = pg["keys"].get(self._slot(lay, slot))
            if not key:
                raise ToolError("That key is empty.")
        validate_key(key, "key")
        s = slot if isinstance(slot, int) and not isinstance(slot, bool) and 1 <= slot <= cols * rows else 1
        img = self.srv.preview({"key": key, "cols": cols, "rows": rows, "slot": s, "theme": th})
        if img is None:
            raise ToolError("That key draws nothing.")
        return {"_image": img, "text": f"theme {th}"}

    def t_undo(self):
        self._editable()
        self.app.store.undo()
        return {"ok": True}


def _error(text):
    return {"content": [{"type": "text", "text": text}], "isError": True}
