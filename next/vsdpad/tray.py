"""The tray icon's menu: open settings, flip pages, switch profile, brightness, theme, turn the pads off, quit.

`menu_model(app)` builds the menu as plain data (so it can be tested without a tray); `pystray_menu` turns it into
a pystray menu that is rebuilt every time it opens, so ticks always show what the pads are doing right now.
"""
import threading

from . import layoutprofiles as lp
from .log import LOG
from .render import list_themes

BRIGHTNESS_STEPS = (10, 25, 50, 75, 100)


class Item:
    def __init__(self, label, action=None, checked=None, children=None, default=False, enabled=True, radio=True):
        self.label, self.action, self.checked, self.children = label, action, checked, children
        self.default, self.enabled, self.radio = default, enabled, radio

    def __repr__(self):
        return f"Item({self.label!r}{', ✓' if self.checked else ''}{f', {len(self.children)} items' if self.children else ''})"


SEPARATOR = Item("-")


def _set(app, key, value):
    def run():
        app.store.update(lambda c: c.__setitem__(key, value))
    return run


def _pages_menu(runner):
    pages = runner.layout()["pages"]
    cur = runner.nav.current
    return [Item(p.get("name") or f"Page {i + 1}", (lambda i=i: runner.nav.goto(i)), checked=(i == cur))
            for i, p in enumerate(pages) if not p.get("folder")]


def menu_model(app, open_settings, quit_app):
    cfg = app.store.get()
    items = [Item("Open settings", open_settings, default=True), SEPARATOR]
    runners = sorted((r for r in app.runners() if r.connected), key=lambda r: r.info.model)
    if len(runners) == 1:
        items.append(Item("Page", children=_pages_menu(runners[0])))
    elif runners:
        items.append(Item("Page", children=[Item(r.dcfg().get("name") or r.info.model, children=_pages_menu(r))
                                            for r in runners]))
    profiles = lp.summary(cfg)
    if len(profiles) > 1:
        items.append(Item("Profile", children=[Item(p["name"], (lambda pid=p["id"]: lp.switch_now(app, pid)),
                                                    checked=p["active"]) for p in profiles]))
    if app.follower is None:   # a PC that follows a server takes these from the server
        bright = cfg.get("brightness", 80)
        items.append(Item("Brightness", children=[Item(f"{b}%", _set(app, "brightness", b), checked=(bright == b))
                                                  for b in BRIGHTNESS_STEPS]))
        theme = cfg.get("theme", "modern")
        items.append(Item("Theme", children=[Item(t["name"], _set(app, "theme", t["id"]), checked=(theme == t["id"]))
                                             for t in list_themes()]))
    items.append(Item("Pads off (press any key to wake)", lambda: app.set_sleeping(not app.sleeping),
                      checked=app.sleeping, enabled=bool(runners), radio=False))
    items += [SEPARATOR, Item("Quit", quit_app)]
    return items


def _safe(fn):
    def run(*_):
        try:
            fn()
        except Exception:
            LOG.exception("tray menu")
    return run


def pystray_menu(pystray, build):
    """A pystray Menu that calls build() each time it is shown."""
    def convert(items):
        out = []
        for it in items:
            if it is SEPARATOR:
                out.append(pystray.Menu.SEPARATOR)
            elif it.children is not None:
                out.append(pystray.MenuItem(it.label, pystray.Menu(*convert(it.children)), enabled=bool(it.children)))
            else:
                checked = (lambda _i, c=bool(it.checked): c) if it.checked is not None else None
                out.append(pystray.MenuItem(it.label, _safe(it.action), checked=checked, default=it.default,
                                            enabled=it.enabled, radio=it.checked is not None and it.radio))
        return out

    def items():
        try:
            return convert(build())
        except Exception:
            LOG.exception("tray menu")
            return convert([Item("Open settings"), SEPARATOR])
    return pystray.Menu(lambda: iter(items()))


def keep_fresh(icon, stop, every=2.0):
    """Windows builds the menu ahead of time: refresh it now and then so ticks stay right."""
    def loop():
        while not stop.wait(every):
            try:
                icon.update_menu()
            except Exception:
                pass
    threading.Thread(target=loop, name="tray-menu", daemon=True).start()
