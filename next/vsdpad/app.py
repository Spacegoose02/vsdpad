"""The running app: finds devices, keeps each one drawn and responsive, runs actions, live keys and app rules."""
import collections, dataclasses, json, os, re, threading, time
from concurrent.futures import ThreadPoolExecutor

from . import devices as devmod
from .actions import Context, Gestures
from .daynight import DayNight
from .live import LiveEngine
from .log import LOG
from .navigator import Navigator
from .plugins import load_plugins
from .profiles import Profiles
from . import layoutprofiles, triggers
from . import iconpacks
from .render import ANIM_FPS, Renderer, black
from .schema import ID_RE, layout as find_layout
from .store import Store

BLACK = black()        # one shared empty key (drivers only read it), so its encoding is cached like any other
KEEPALIVE_S = 5
ERROR_FLASH_S = 2.5    # a key whose action failed shows a warning this long
SCAN_S = 2
STATUS_GRACE_S = 5
PREFETCH_PAGES = 6     # pages drawn ahead of time after a flip (next, previous, folders opened from this page)     # a quick reconnect doesn't show "disconnected" in the settings page
IMAGE_RE_LOCAL = re.compile(r"^[0-9a-f]{16,64}\.(png|jpg|jpeg|gif|webp)$")


def dial_defaults():
    """What the Stream Deck + dials do out of the box: volume, pages, brightness, music; swipes flip pages."""
    from .devices.streamdeck import PLUS_LEFT, PLUS_PUSH, PLUS_RIGHT, PLUS_SWIPE_LEFT, PLUS_SWIPE_RIGHT
    step = lambda plugin, action, **params: [{"plugin": plugin, "action": action, "params": params}]  # noqa: E731
    dials = [("Volume", "theme:speaker-high", [90, 140, 255], step("system", "media", key="vol_down"), step("system", "media", key="mute"),
              step("system", "media", key="vol_up")),
             ("Pages", "theme:list", [255, 170, 40], step("pages", "previous"), step("pages", "home"), step("pages", "next")),
             ("Brightness", "theme:sun", [255, 210, 80], step("pages", "brightness", step=-10), step("pages", "brightness_set", value=80),
              step("pages", "brightness", step=10)),
             ("Music", "theme:music-notes", [91, 214, 138], step("system", "media", key="prev"), step("system", "media", key="play"),
              step("system", "media", key="next"))]
    out = {}
    for i, (label, icon, color, left, press, right) in enumerate(dials):
        out[str(PLUS_LEFT + i)] = {"label": label + " -", "tap": left}
        out[str(PLUS_PUSH + i)] = {"label": label, "icon": icon, "color": color, "tap": press}
        out[str(PLUS_RIGHT + i)] = {"label": label + " +", "tap": right}
    out[str(PLUS_SWIPE_LEFT)] = {"label": "Previous page", "tap": step("pages", "previous")}
    out[str(PLUS_SWIPE_RIGHT)] = {"label": "Next page", "tap": step("pages", "next")}
    return out


class DeviceRunner(threading.Thread):
    """Keeps one device drawn and turns its presses into actions. Reconnects by itself."""

    def __init__(self, app, info, factory):
        super().__init__(name=f"device-{info.id}", daemon=True)
        self.app, self.info, self.factory = app, info, factory
        self.nav = Navigator()
        self.gestures = Gestures(app, info.id, self.nav, self.lookup, on_error=self.flash_error)
        self.flash = {}           # slot -> until (monotonic): show "didn't work" on that key
        self.stop_event = threading.Event()
        self.connected = False
        self.disconnected_at = time.monotonic()
        self.sent = {}            # slot -> signature of what the device shows
        self.seen = None          # versions at the last draw
        self.cfg = None
        self.last_press, self.press_seq = None, 0
        self.last_input = time.monotonic()
        self.dimmed = False
        self.brightness = None
        self.dev = None
        self.ever_connected = False
        self._wake_swallow = None
        self.doing, self.connected_at, self.last_ping, self.last_draw = "opening", 0, 0, 0
        self._prefetched = None   # (config, nav) versions the neighbour pages were prepared for
        self.animating = False    # the page on show has an animated picture: redraw ANIM_FPS times a second

    # ---- config views ---------------------------------------------------------------------
    def dcfg(self, cfg=None):
        cfg = cfg or self.cfg or self.app.store.get()
        return cfg["devices"].get(self.info.id) or {"layout": cfg["layouts"][0]["id"]}

    def view(self, cfg=None):
        """The profile this pad shows and its pages / theme / app rules (each pad can show its own profile)."""
        cfg = cfg or self.cfg or self.app.store.get()
        if self.info.id not in cfg.get("devices", {}):
            return {"profile": None, "name": "", "layout": find_layout(cfg, self.dcfg(cfg)["layout"]),
                    "theme": cfg.get("theme", "modern"), "rules": cfg.get("profiles", {})}
        return layoutprofiles.view(cfg, self.info.id, self.info.cols, self.info.rows)

    def layout(self, cfg=None):
        return self.view(cfg)["layout"]

    def page(self):
        lay = self.layout()
        return lay["pages"][min(self.nav.current, len(lay["pages"]) - 1)]

    def lookup(self, button):
        """The key spec for a press on this device: screen keys from the current page, plain buttons global."""
        lay = self.layout()
        if button <= self.info.key_count:
            return self.page()["keys"].get(str(button))
        return lay.get("buttons", {}).get(str(button))

    # ---- thread ---------------------------------------------------------------------------
    def run(self):
        backoff = 2
        while not self.stop_event.is_set():
            try:
                self.doing = "opening"
                self.dev = self.factory(self.info)
                self.dev.open()
                self.session()
                backoff = 2
            except Exception as e:
                if self.connected or backoff == 2:
                    now = time.monotonic()
                    ago = lambda t: f"{now - t:.0f}s" if t else "never"  # noqa: E731
                    LOG.warning("%s: %s: %s during %s (connected %s, last press %s ago, last keep-alive %s ago, "
                                "last key drawn %s ago) - retrying", self.info.model, type(e).__name__, e, self.doing,
                                ago(self.connected_at), ago(self.last_input), ago(self.last_ping), ago(self.last_draw))
            finally:
                self.gestures.cancel_all()  # never leave a repeat key running on a dead connection
                if self.connected:
                    self.disconnected_at = time.monotonic()
                self.connected = False
                if self.dev:
                    self.dev.close()
            if self.stop_event.wait(backoff):
                break
            backoff = min(10, backoff + 2)
            if not self.app.device_present(self.info):
                LOG.info("%s unplugged", self.info.model)
                break
        self.app.runner_finished(self)

    def stop(self):
        self.stop_event.set()

    def session(self):
        dev = self.dev
        self.doing = "first draw"
        if getattr(dev, "rotation", None) is not None:
            dev.rotation = self.dcfg(self.app.store.get()).get("rotation", 0)
        if not self.ever_connected:
            dev.clear()  # first connect after start: wipe the vendor/old images once
        self.sent, self.seen, self.brightness = {}, None, None
        self.connected, self.ever_connected = True, True
        self.last_input = time.monotonic()
        self.dimmed = False
        self.connected_at = time.monotonic()
        LOG.info("%s connected", self.info.model)
        self.draw()
        self.last_ping = time.monotonic()
        while not self.stop_event.is_set():
            self.doing = "reading presses"
            for button, pressed in dev.read_events():
                self.on_event(button, pressed)
            now = time.monotonic()
            if now - self.last_ping > KEEPALIVE_S:
                self.doing = "keep-alive"
                dev.keepalive()
                self.last_ping = now
            self.check_idle(now)
            self.doing = "drawing"
            self.draw()

    # ---- input ----------------------------------------------------------------------------
    def on_event(self, button, pressed):
        self.last_input = time.monotonic()
        if pressed:
            self.last_press, self.press_seq = button, self.press_seq + 1
            if self.app.sleeping:  # pads off: the first press turns them back on, and does nothing else
                self.app.set_sleeping(False)
                self.dimmed = False
                self._wake_swallow = button
                return
            if self.dimmed:  # the first press only wakes the pad
                self.dimmed = False
                self._wake_swallow = button
                return
        elif self._wake_swallow == button:
            self._wake_swallow = None
            return
        if pressed:
            if button <= self.info.key_count:
                try:
                    self.app.triggers.pressed(self.page()["id"], button)
                except Exception:
                    LOG.debug("trigger press", exc_info=True)
            self.gestures.press(button)
        else:
            self.gestures.release(button)

    def check_idle(self, now):
        idle = (self.cfg or {}).get("idle", {})
        mins = idle.get("dim_after_min", 0)
        if mins and not self.dimmed and now - self.last_input > mins * 60 and not self.gestures.held_count():
            self.dimmed = True

    def flash_error(self, key):
        """Show a warning on the key that was pressed when its action fails, so a failure is never silent."""
        try:
            keys = self.page()["keys"]
        except Exception:
            return
        until = time.monotonic() + ERROR_FLASH_S
        for slot, k in keys.items():
            if k is key:
                self.flash[int(slot)] = until

    # ---- drawing --------------------------------------------------------------------------
    def draw(self, force=False):
        store, live = self.app.store, self.app.live
        now = time.monotonic()
        flashing = tuple(sorted(s for s, t in list(self.flash.items()) if t > now))
        if not flashing and self.flash:
            self.flash.clear()
        if self.cfg is None:
            self.cfg = store.get()
        dn = self.app.daynight.state(self.cfg)
        trig = self.app.triggers.draw_state(now)   # text and flashes from incoming triggers (triggers.py)
        tick = int(now * ANIM_FPS) if self.animating and not self.dimmed and not self.app.sleeping else None  # animations pause while dimmed
        versions = (store.version, self.nav.version, live.version, self.dimmed, flashing, dn["theme"], dn["brightness"], tick,
                    self.app.sleeping, trig)
        if versions == self.seen and not force:
            return False
        if self.seen is None or versions[0] != self.seen[0]:
            self.cfg = store.get()
            self.app.ensure_device(self.info)
            self.cfg = store.get()
            self.nav.configure(self.layout()["pages"])
            dn = self.app.daynight.state(self.cfg)
            versions = (store.version, self.nav.version, live.version, self.dimmed, flashing, dn["theme"], dn["brightness"], tick,
                        self.app.sleeping, trig)
        if self.seen is None or self.seen[:2] != versions[:2]:
            self.app.live.wake()   # other keys on screen now: fetch their live content right away
        self.seen = versions
        cfg, dcfg, view = self.cfg, self.dcfg(), self.view()
        bright = dcfg.get("brightness")  # a pad's own brightness wins; then day/night; then the normal one
        if bright is None:
            bright = cfg.get("brightness", 80) if dn["brightness"] is None else dn["brightness"]
        if self.dimmed:
            bright = min(bright, cfg.get("idle", {}).get("dim_to", 10))
        if self.app.sleeping:
            bright = 0
        if bright != self.brightness:
            self.dev.set_brightness(bright)
            self.brightness = bright
        if getattr(self.dev, "rotation", None) is not None:
            self.dev.rotation = dcfg.get("rotation", 0)
        page = self.page()
        changed = False
        animating = False
        for slot, key, sig, img, anim in self._page_images(page, view, dcfg, dn, flashing, now):
            animating = animating or anim
            if self.sent.get(slot) != sig:
                self.dev.set_key(slot, img if img is not None else BLACK)
                self.sent[slot] = sig
                changed = True
        self.animating = animating
        if self.info.strip:
            changed = self._draw_strip(view, dn, page) or changed
        if changed:
            self.dev.flush()
            self.last_draw = time.monotonic()
        if (self.app.store.version, self.nav.version) != self._prefetched:   # a flip or an edit: prepare the neighbours
            self._prefetched = (self.app.store.version, self.nav.version)
            self.app.prefetch(self)
        return changed

    def strip_sections(self, view=None):
        """(key, live) per dial for the touch strip: the dial's press key, else its turn or strip-tap key."""
        from .devices.streamdeck import PLUS_DIALS, PLUS_LEFT, PLUS_PUSH, PLUS_RIGHT, PLUS_TOUCH
        buttons = (view or self.view())["layout"].get("buttons", {})
        out = []
        for i in range(PLUS_DIALS):
            keys = [buttons.get(str(b + i)) for b in (PLUS_PUSH, PLUS_RIGHT, PLUS_LEFT, PLUS_TOUCH)]
            key = next((k for k in keys if k and (k.get("label") or k.get("icon") or k.get("live"))), None)
            out.append((key, self.app.live_content(key)))
        return out

    def _draw_strip(self, view, dn, page):
        theme = page.get("theme") or dn["theme"] or view["theme"]
        sections = self.strip_sections(view)
        sig = json.dumps([theme, sections], sort_keys=True, default=str)
        if self.sent.get("strip") == sig:
            return False
        self.dev.set_strip(self.app.renderer.strip(theme, sections, self.info.strip))
        self.sent["strip"] = sig
        return True

    def _page_images(self, page, view, dcfg, dn, flashing=(), now=None):
        """(slot, key, signature, image, animated) for every key of a page, as this pad would show it."""
        theme = page.get("theme") or dn["theme"] or view["theme"]  # a page's own theme wins
        backdrop = page.get("backdrop")
        offsets = dcfg.get("row_offset", [])
        animating = False
        for slot in range(1, self.info.key_count + 1):
            key = page["keys"].get(str(slot))
            row = (slot - 1) // self.info.cols
            dy = offsets[row] if row < len(offsets) else 0
            lv = self.app.live_content(key)
            if lv and key["live"].get("plugin") == "profiles":   # "profile in use": this pad's own
                lv = {**lv, "text": view["name"] or lv.get("text")}
            t_now = now if now is not None else time.monotonic()
            lv = self.app.triggers.overlay(page["id"], slot, lv, t_now)
            if slot in flashing:
                lv = {"icon": "⚠", "label": "Didn't work", "color": [255, 80, 80]}
            if key and not animating and self.app.renderer.is_animated(key, lv):
                animating = True
            sig, img = self.app.renderer.render(theme, key, lv, slot, self.info.cols, self.info.rows, dy, backdrop,
                                                now if animating else None)
            fc = None if slot in flashing else self.app.triggers.flash_color(page["id"], slot, t_now)
            if fc:   # an incoming trigger flashes this key (triggers.py)
                sig, img = f"{sig}|flash{fc}", triggers.flashed(img, fc)
            yield slot, key, f"{sig}|{dcfg.get('rotation', 0)}", img, animating

    def prefetch(self):
        """Draw and encode the pages a press would most likely open next (next/previous page, folders on this page),
        so the flip only has to send pictures. Runs on the app's prefetch thread."""
        if not self.connected or self.dev is None:
            return
        try:
            cfg = self.cfg or self.app.store.get()
            view, dcfg, dn = self.view(cfg), self.dcfg(cfg), self.app.daynight.state(cfg)
            pages = view["layout"]["pages"]
            cur = min(self.nav.current, len(pages) - 1)
            want = [(cur + 1) % len(pages), (cur - 1) % len(pages)]
            ids = [p["id"] for p in pages]
            for k in pages[cur]["keys"].values():
                for st in (k or {}).get("tap") or []:
                    target = (st.get("params") or {}).get("page")
                    if st.get("plugin") == "pages" and target in ids:
                        want.append(ids.index(target))
            seen = {cur}
            for i in want:
                if i in seen or len(seen) > PREFETCH_PAGES:
                    continue
                seen.add(i)
                for _slot, _key, _sig, img, _anim in self._page_images(pages[i], view, dcfg, dn):
                    if self.stop_event.is_set() or not self.connected:
                        return
                    self.dev.prepare(img if img is not None else BLACK)
        except Exception:
            LOG.debug("prefetch", exc_info=True)

    def status(self):
        view = self.view()
        lay = view["layout"]
        shown = self.connected or (time.monotonic() - self.disconnected_at) < STATUS_GRACE_S
        return {"id": self.info.id, "model": self.info.model, "name": self.dcfg().get("name", self.info.model),
                "connected": self.connected, "status": "connected" if self.connected else ("reconnecting" if shown else "disconnected"),
                "cols": self.info.cols, "rows": self.info.rows, "buttons": self.info.buttons,
                "button_names": {str(k): v for k, v in self.info.button_names.items()}, "strip": list(self.info.strip), "layout": lay["id"],
                "page": self.nav.current, "page_id": self.nav.current_id, "last_press": self.last_press,
                "press_seq": self.press_seq, "dimmed": self.dimmed or self.app.sleeping, "profile": view["profile"], "profile_name": view["name"]}


class App:
    def __init__(self, data_dir, fake_devices=None, hid_module=None):
        self.data_dir = data_dir
        self.images_dir = os.path.join(data_dir, "images")
        os.makedirs(self.images_dir, exist_ok=True)
        iconpacks.set_user_dir(os.path.join(data_dir, "iconpacks"))
        self.plugins = load_plugins()
        secret_fields = {pid: p.secret_keys() for pid, p in self.plugins.items() if p.secret_keys()}
        self.store = Store(data_dir, secret_fields)
        self.renderer = Renderer(self.image_path)
        self.daynight = DayNight(self)
        self.live = LiveEngine(self)
        self.profiles = Profiles(self)
        self.profile_schedule = layoutprofiles.Scheduler(self)
        from .remote import Remote
        self.remote = Remote(self)        # phone / tablet remote (off until switched on in Settings)
        from .triggers import Triggers
        self.triggers = Triggers(self)    # incoming triggers from Home Assistant or scripts (off until switched on)
        self.hid = hid_module
        self.fake = fake_devices          # list of FakeDevice to use instead of USB
        self._runners, self._lock = {}, threading.RLock()
        self._stop = threading.Event()
        self.notes = []
        self.warnings = []                # shown on the settings page until VSD Pad restarts (e.g. a weak server password)
        self.errors = collections.deque(maxlen=20)
        self.preview_nav = {}             # layout id -> Navigator for page actions run from the settings page
        self._lost = {}                   # device id -> when it went missing (for the log)
        self.hub = None                   # sync.Hub when this is the server (run.py --server)
        self.follower = None              # sync.Follower when this PC follows a server (run.py --connect)
        self.sleeping = False             # "Pads off" from the tray: screens dark until a key is pressed
        self._prefetch_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="prefetch")
        self._prefetch_pending = set()

    # ---- lifecycle ------------------------------------------------------------------------
    def start(self):
        self.live.start()
        self.profiles.start()
        self.profile_schedule.start()
        self.remote.start()
        self.triggers.start()
        threading.Thread(target=self._scan_loop, name="scan", daemon=True).start()

    def stop(self):
        self._stop.set()
        self.live.stop()
        self.profiles.stop()
        self.profile_schedule.stop()
        self.remote.stop()
        self.triggers.stop()
        self._prefetch_pool.shutdown(wait=False, cancel_futures=True)
        for r in self.runners():
            r.stop()
        for r in self.runners():
            r.join(timeout=2)

    def _scan_loop(self):
        while not self._stop.is_set():
            try:
                self.scan()
            except Exception:
                LOG.exception("device scan")
            self._stop.wait(SCAN_S)

    def scan(self):
        if self.fake is not None:
            infos = [d.info for d in self.fake]
            self.notes = []
        else:
            infos, self.notes = devmod.discover(self.hid)
        infos = self.qualify(infos)
        for info in infos:
            with self._lock:
                if info.id in self._runners:
                    continue
                r = DeviceRunner(self, info, self._factory)
                self._runners[info.id] = r
            lost = self._lost.pop(info.id, None)
            LOG.info("found %s%s", info.model, f" (back after {time.monotonic() - lost:.0f}s)" if lost else "")
            r.start()

    def qualify(self, infos):
        """On a PC that follows a server, a pad without a serial number (the M18) gets the PC's name in its id, so
        the M18 on your PC and the one on another PC are two pads there, each with its own pages and profile."""
        if self.follower is None:
            return infos
        from .sync import pc_device_id
        out = []
        for info in infos:
            new = pc_device_id(info.id)
            if new != info.id:
                base = getattr(info, "base_id", info.id)
                info = dataclasses.replace(info, id=new)
                info.base_id = base
            out.append(info)
        return out

    def _factory(self, info):
        if self.fake is not None:
            return next(d for d in self.fake if d.info.id == getattr(info, "base_id", info.id))
        return devmod.open_device(info, self.hid)

    def device_present(self, info):
        if self.fake is not None:
            return any(i.id == info.id for i in self.qualify([d.info for d in self.fake]))
        try:
            infos, _ = devmod.discover(self.hid)
            infos = self.qualify(infos)
        except Exception:
            return True
        return any(i.id == info.id for i in infos)

    def set_sleeping(self, on):
        """Turn every pad's screen off (on=True); the next press on any pad turns them back on."""
        self.sleeping = bool(on)
        LOG.info("pads %s", "off" if on else "on")

    def prefetch(self, runner):
        """Queue runner.prefetch() once (a burst of flips doesn't pile up work)."""
        with self._lock:
            if runner.info.id in self._prefetch_pending or self._stop.is_set():
                return
            self._prefetch_pending.add(runner.info.id)

        def job():
            with self._lock:
                self._prefetch_pending.discard(runner.info.id)
            runner.prefetch()
        try:
            self._prefetch_pool.submit(job)
        except RuntimeError:   # shutting down
            pass

    def runner_finished(self, runner):
        with self._lock:
            if self._runners.get(runner.info.id) is runner:
                del self._runners[runner.info.id]
                self._lost[runner.info.id] = runner.disconnected_at

    def runners(self):
        with self._lock:
            return list(self._runners.values())

    def runners_snapshot(self):
        with self._lock:
            return list(self._runners.items())

    def runner(self, device_id):
        with self._lock:
            return self._runners.get(device_id)

    # ---- config helpers -------------------------------------------------------------------
    def ensure_device(self, info):
        """Give a newly seen device a config entry. A pad the size of an existing layout shares those pages;
        other sizes get their own, starting as a copy of the main pages packed onto the smaller (or bigger) grid."""
        cfg = self.store.get()
        if info.id in cfg["devices"]:
            return

        def add(cfg):
            if info.id in cfg["devices"]:
                return
            lay = next((l for l in cfg["layouts"] if l["cols"] == info.cols and l["rows"] == info.rows), None)
            if lay is None:
                existing = {l["id"] for l in cfg["layouts"]}
                lid = "".join(c for c in info.model.lower() if c.isalnum())[:12] or "deck"
                while lid in existing or not ID_RE.match(lid):
                    lid = (lid[:10] + os.urandom(2).hex())[:16]
                from .fitlayout import starter_layout
                lay = starter_layout(cfg["layouts"], lid, info.model, info.cols, info.rows)
                cfg["layouts"].append(lay)
            if info.strip and not any(str(b) in lay.get("buttons", {}) for b in info.buttons):
                lay.setdefault("buttons", {}).update(dial_defaults())
            entry = {"name": info.model, "layout": lay["id"], "rotation": 0, "row_offset": [0] * info.rows}
            if info.buttons:
                entry["button_order"] = list(info.buttons)
            cfg["devices"][info.id] = entry
        self.store.update(add, snapshot=False)

    def image_path(self, ref):
        if not ref or ":" not in ref:
            return None
        scheme, rest = ref.split(":", 1)
        if scheme == "img":
            if not IMAGE_RE_LOCAL.match(rest):
                return None
            p = os.path.join(self.images_dir, rest)
            return p if os.path.exists(p) else None
        plugin = self.plugins.get(scheme)
        if plugin is None:
            return None
        try:
            return plugin.image(rest)
        except Exception:
            return None

    # ---- live keys ------------------------------------------------------------------------
    def visible_live_specs(self):
        out = []
        for r in self.runners():
            if not r.connected:
                continue
            try:
                keys = r.page()["keys"].values()
            except Exception:
                continue
            out.extend(k["live"] for k in keys if isinstance(k, dict) and k.get("live"))
            if r.info.strip:   # dials show their live content on the touch strip
                out.extend(k["live"] for k, _ in r.strip_sections() if k and k.get("live"))
        out.extend(getattr(self, "_preview_live", []))
        out.extend(self.remote.live_specs if self.remote.running else [])
        return out

    def watch_preview(self, specs):
        """Live specs the settings page is looking at (so previews update even with no pad connected)."""
        self._preview_live = list(specs)[:40]
        self.live.wake()

    def live_content(self, key, sample_fallback=False):
        if not key or not key.get("live"):
            return None
        got = self.live.get(key["live"])
        if got is None and sample_fallback:
            return self.live.sample(key["live"])
        return got or {"text": "…"}

    # ---- actions --------------------------------------------------------------------------
    def run_action(self, step, device_id=None, nav=None):
        p = self.plugins.get(step.get("plugin"))
        if p is None:
            raise ValueError(f"plugin {step.get('plugin')!r} is not installed")
        name = step.get("action")
        if name not in p.actions:
            raise ValueError(f"{p.name} has no action {name!r}")
        ctx = Context(self, device_id, nav, self.store.plugin_settings(p.id))
        return p.run(name, step.get("params", {}) or {}, ctx)

    def report_error(self, device_id, message):
        self.errors.append({"time": time.time(), "device": device_id, "message": str(message)[:300]})

    def status(self):
        st = {"devices": [r.status() for r in self.runners()], "notes": list(self.notes) + list(self.warnings),
              "errors": list(self.errors)[-5:], "profile": layoutprofiles.active(self.store._cfg)}  # read-only peek: no copy every poll
        if self.hub is not None:
            return self.hub.status(st)
        if self.follower is not None:
            from .sync import NOTE_PREFIX
            f = self.follower
            st["notes"].append(f"{NOTE_PREFIX}{f.url}" + (f" (can't reach it: {f.problem})" if f.problem else ""))
            st["managed_by"] = f.url
        return st
