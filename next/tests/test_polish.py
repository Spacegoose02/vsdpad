"""Tray menu, pads off, ready-made pages and other 2.1 polish (no pad needed)."""
import os, shutil, sys, time, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_core import tmpdir, wait_for  # noqa: E402
from vsdpad import migrate, tray  # noqa: E402
from vsdpad.app import App  # noqa: E402
from vsdpad.devices import fake, streamdeck  # noqa: E402


def find(items, label):
    return next(i for i in items if i.label.startswith(label))


class TestTray(unittest.TestCase):
    def setUp(self):
        cfg = migrate.default_config()
        cfg["layouts"][0]["pages"].append({"id": "ptwo01", "name": "Two", "folder": False, "keys": {}})
        cfg["layouts"][0]["pages"].append({"id": "pfold1", "name": "Stuff", "folder": True, "keys": {}})
        self.d = tmpdir(cfg)
        self.m = fake.FakeDevice(fake.info_for(id="m18"))
        self.app = App(self.d, fake_devices=[self.m])
        self.app.start()
        self.assertTrue(wait_for(lambda: len(self.m.images) == 15))
        self.opened, self.quit = [], []
        self.menu = lambda: tray.menu_model(self.app, lambda: self.opened.append(1), lambda: self.quit.append(1))

    def tearDown(self):
        self.app.stop()
        shutil.rmtree(self.d, ignore_errors=True)

    def test_pages_skip_folders_and_flip(self):
        pages = find(self.menu(), "Page").children
        self.assertEqual([p.label for p in pages], ["Main", "Two"])
        self.assertTrue(pages[0].checked)
        pages[1].action()
        r = self.app.runner("m18")
        self.assertEqual(r.nav.current_id, "ptwo01")
        self.assertTrue(find(self.menu(), "Page").children[1].checked)

    def test_brightness_and_theme(self):
        find(find(self.menu(), "Brightness").children, "25%").action()
        self.assertEqual(self.app.store.get()["brightness"], 25)
        self.assertTrue(wait_for(lambda: self.m.brightness == 25))
        themes = find(self.menu(), "Theme").children
        self.assertTrue(any(t.checked for t in themes))
        other = next(t for t in themes if not t.checked)
        other.action()
        self.assertTrue(find(self.menu(), "Theme").children[themes.index(other)].checked)

    def test_pads_off_until_a_press(self):
        find(self.menu(), "Pads off").action()
        self.assertTrue(self.app.sleeping)
        self.assertTrue(wait_for(lambda: self.m.brightness == 0))
        r = self.app.runner("m18")
        self.m.press(49)
        self.m.press(49, False)
        self.assertTrue(wait_for(lambda: self.m.brightness == 80))
        self.assertFalse(self.app.sleeping)
        time.sleep(0.2)
        self.assertEqual(r.nav.current, 0, "the waking press doesn't run its action")

    def test_open_and_quit(self):
        items = self.menu()
        items[0].action()
        items[-1].action()
        self.assertEqual((self.opened, self.quit), ([1], [1]))
        self.assertTrue(items[0].default)

    def test_pystray_adapter(self):
        class FakePystray:
            class Menu:
                SEPARATOR = object()

                def __init__(self, *items):
                    self.items = items

            class MenuItem:
                def __init__(self, text, action=None, **kw):
                    self.text, self.action, self.kw = text, action, kw
        menu = tray.pystray_menu(FakePystray, self.menu)
        items = list(menu.items[0]())
        self.assertEqual(items[0].text, "Open settings")
        page = next(i for i in items if getattr(i, "text", "") == "Page")
        self.assertEqual(page.action.items[0].text, "Main")
        self.assertTrue(page.action.items[0].kw["checked"](None))
        page.action.items[1].action()
        self.assertEqual(self.app.runner("m18").nav.current_id, "ptwo01")



class TestStreamDeckPlus(unittest.TestCase):
    def test_protocol(self):
        info = streamdeck.info_for({"product_id": 0x0084, "serial_number": "AB12", "path": b"p"})
        self.assertEqual(info.strip, (800, 100))
        self.assertEqual(len(info.buttons), 18)
        self.assertEqual(info.button_names[13], "Dial 1: turn left")
        down = [False] * 4
        # dial 1 two clicks clockwise, dial 3 one click back
        ev = streamdeck.plus_events(bytes([1, 3, 0, 0, 1, 2, 0, 0xFF, 0]), down)
        self.assertEqual(ev, [(17, True), (17, False), (17, True), (17, False), (15, True), (15, False)])
        self.assertEqual(streamdeck.plus_events(bytes([1, 3, 0, 0, 0, 0, 1, 0, 0]), down), [(10, True)])
        self.assertEqual(streamdeck.plus_events(bytes([1, 3, 0, 0, 0, 0, 0, 0, 0]), down), [(10, False)])
        tap = bytes([1, 2, 0, 0, 1, 0]) + (250).to_bytes(2, "little") + bytes(6)
        self.assertEqual(streamdeck.plus_events(tap, down), [(22, True), (22, False)])
        swipe = bytes([1, 2, 0, 0, 3, 0]) + (500).to_bytes(2, "little") + bytes(2) + (100).to_bytes(2, "little") + bytes(2)
        self.assertEqual(streamdeck.plus_events(swipe, down), [(25, True), (25, False)])
        self.assertIsNone(streamdeck.plus_events(bytes([1, 0, 8, 0, 1, 0]), down), "key reports go to parse_states")
        reps = streamdeck.strip_reports(b"j" * 2500, 0, 0, 800, 100)
        self.assertEqual(len(reps), 3)
        self.assertEqual(reps[0][:4], bytes([2, 0x0C, 0, 0]))
        self.assertEqual(reps[0][6:10], bytes([0x20, 3, 100, 0]))
        self.assertEqual([r[10] for r in reps], [0, 0, 1])

    def test_dials_and_strip_in_the_app(self):
        order, names = streamdeck.plus_buttons()
        d = tmpdir(migrate.default_config())
        plus = fake.FakeDevice(fake.info_for(cols=4, rows=2, buttons=order, id="sd-PLUS", model="Stream Deck +",
                                             button_names=names, strip=streamdeck.PLUS_STRIP))
        app = App(d, fake_devices=[plus])
        try:
            app.start()
            self.assertTrue(wait_for(lambda: plus.strip_image is not None))
            self.assertEqual(plus.strip_image.size, (800, 100))
            lay = next(l for l in app.store.get()["layouts"] if l["cols"] == 4)
            self.assertEqual(lay["buttons"]["9"]["label"], "Volume", "dials come with useful defaults")
            r = app.runner("sd-PLUS")
            app.store.update(lambda c: next(l for l in c["layouts"] if l["cols"] == 4)["pages"].append(
                {"id": "pp2", "name": "Two", "keys": {}}))
            self.assertTrue(wait_for(lambda: r.nav.count == 2))
            plus.press(26)      # swipe right -> next page
            plus.press(26, False)
            self.assertTrue(wait_for(lambda: r.nav.current == 1))
            first = plus.strip_image
            app.store.update(lambda c: next(l for l in c["layouts"] if l["cols"] == 4)["buttons"]["9"].update(label="Loud"))
            self.assertTrue(wait_for(lambda: plus.strip_image is not first), "relabelling a dial redraws the strip")
            self.assertEqual(app.status()["devices"][0]["button_names"]["13"], "Dial 1: turn left")
        finally:
            app.stop()
            shutil.rmtree(d, ignore_errors=True)



class FakeDiscordPipe:
    """Plays the Discord app's side of the IPC pipe."""
    instances = []

    def __init__(self):
        self.out, self.voice, self.authed, self.sent = [], {"mute": False, "deaf": False}, None, []
        FakeDiscordPipe.instances.append(self)

    def open(self):
        return self

    def write(self, data):
        import json, struct
        op, n = struct.unpack("<II", data[:8])
        msg = json.loads(data[8:8 + n])
        self.sent.append(msg)
        if op == 0:
            self.out.append((1, {"cmd": "DISPATCH", "evt": "READY", "data": {}}))
            return
        cmd, args, nonce = msg["cmd"], msg["args"], msg["nonce"]
        self.out.append((1, {"cmd": "DISPATCH", "evt": "VOICE_SETTINGS_UPDATE", "data": {}}))   # noise to skip
        if cmd == "AUTHORIZE":
            data = {"code": "CODE1"}
        elif cmd == "AUTHENTICATE":
            self.authed = args["access_token"]
            data = {"user": {}}
        elif self.authed is None:
            self.out.append((1, {"cmd": cmd, "evt": "ERROR", "nonce": nonce, "data": {"message": "Not authenticated"}}))
            return
        elif cmd == "GET_VOICE_SETTINGS":
            data = dict(self.voice)
        elif cmd == "SET_VOICE_SETTINGS":
            self.voice.update(args)
            data = dict(self.voice)
        self.out.append((1, {"cmd": cmd, "nonce": nonce, "data": data}))

    def read(self):
        return self.out.pop(0)

    def close(self):
        pass


class TestDiscordAndCalendar(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir(migrate.default_config())
        self.app = App(self.d, fake_devices=[])

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def ctx(self, pid):
        from vsdpad.actions import Context
        return Context(self.app, settings=self.app.store.plugin_settings(pid))

    def test_discord_connect_mute_and_widget(self):
        from vsdpad.plugins import discord
        tokens = []

        def token_request(fields):
            tokens.append(fields)
            return {"access_token": "AT" + str(len(tokens)), "refresh_token": "RT" + str(len(tokens)), "expires_in": 600}
        p = discord.Discord(pipe_factory=FakeDiscordPipe, token_request=token_request)
        self.assertFalse(p.api("connect", {}, self.ctx("discord"))["ok"], "no client id yet")
        self.app.store.update(lambda c: c.setdefault("plugins", {}).update(discord={"client_id": "1234", "client_secret": "s"}))
        r = p.api("connect", {}, self.ctx("discord"))
        self.assertTrue(r["ok"], r)
        self.assertEqual(tokens[0]["grant_type"], "authorization_code")
        self.assertEqual(tokens[0]["code"], "CODE1")
        self.assertEqual(self.app.store.get()["plugins"]["discord"]["refresh_token"], "RT1", "the sign-in is kept")
        p.run("mute", {"do": "toggle"}, self.ctx("discord"))
        self.assertTrue(FakeDiscordPipe.instances[-1].voice["mute"])
        w = p.widget("mute", {}, self.ctx("discord"))
        self.assertEqual(w["label"], "Muted")
        p.run("deafen", {"do": "on"}, self.ctx("discord"))
        self.assertEqual(p.widget("deafen", {}, self.ctx("discord"))["label"], "Deafened")
        # next start: a fresh plugin signs in with the saved refresh token, no Discord prompt
        p2 = discord.Discord(pipe_factory=FakeDiscordPipe, token_request=token_request)
        self.assertEqual(p2.widget("mute", {}, self.ctx("discord"))["label"], "Mic on")
        self.assertEqual(tokens[-1], {"client_id": "1234", "client_secret": "s", "grant_type": "refresh_token", "refresh_token": "RT1"})
        self.assertNotIn("AUTHORIZE", [m.get("cmd") for m in FakeDiscordPipe.instances[-1].sent])

    def test_calendar_next_event(self):
        import datetime as dt
        from vsdpad.plugins import calendar_feed as cal
        ics = "\r\n".join([
            "BEGIN:VCALENDAR",
            "BEGIN:VEVENT", "UID:a", "DTSTART:20261201T090000", "DTEND:20261201T093000",
            "RRULE:FREQ=WEEKLY;BYDAY=TU,TH", "EXDATE:20261210T090000", "SUMMARY:Standup\\, team", "END:VEVENT",
            "BEGIN:VEVENT", "UID:a", "RECURRENCE-ID:20261215T090000", "DTSTART:20261215T110000",
            "DTEND:20261215T113000", "SUMMARY:Standup moved", "END:VEVENT",
            "BEGIN:VEVENT", "UID:b", "DTSTART;VALUE=DATE:20261209", "DTEND;VALUE=DATE:20261210", "SUMMARY:Holiday", "END:VEVENT",
            "BEGIN:VEVENT", "UID:c", "DTSTART:20261208T150000", "DURATION:PT1H", "SUMMARY:Call", "STATUS:CONFIRMED", "END:VEVENT",
            "BEGIN:VEVENT", "UID:d", "DTSTART:20261208T120000", "DTEND:20261208T130000", "SUMMARY:Gone", "STATUS:CANCELLED", "END:VEVENT",
            "BEGIN:VEVENT", "UID:e", "DTSTART:20261201T080000", "DTEND:20261201T081500", "RRULE:FREQ=DAILY;COUNT=3",
            "SUMMARY:Short run", "END:VEVENT",
            "END:VCALENDAR"])
        ev = cal.parse_ics(ics)
        now = dt.datetime(2026, 12, 8, 10, 0)
        got = [(s, e["summary"]) for s, _, e in cal.next_events(ev, now, 5)]
        self.assertEqual(got, [(dt.datetime(2026, 12, 8, 15, 0), "Call"), (dt.datetime(2026, 12, 9), "Holiday"),
                               (dt.datetime(2026, 12, 15, 11, 0), "Standup moved"),
                               (dt.datetime(2026, 12, 17, 9, 0), "Standup, team")])
        self.assertEqual(cal.when(dt.datetime(2026, 12, 8, 10, 25), False, now), "in 25m")
        self.assertEqual(cal.when(dt.datetime(2026, 12, 8, 15, 0), False, now), "15:00")
        self.assertEqual(cal.when(dt.datetime(2026, 12, 9), True, now), "Tomorrow")
        p = cal.Calendar()
        p._fetch = lambda url, force=False: ev
        self.app.store.update(lambda c: c.setdefault("plugins", {}).update(calendar={"ics_url": "webcal://x/y.ics"}))
        w = p.widget("next", {}, self.ctx("calendar"))
        self.assertIn(w["label"], {"Call", "Holiday", "Standup moved", "Standup, team"})
        with self.assertRaises(ValueError):
            p.widget("next", {}, type("C", (), {"settings": {}, "app": self.app})())



class TestReadyMadePages(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir(migrate.default_config())
        self.app = App(self.d, fake_devices=[])

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_every_page_saves_on_every_size(self):
        from vsdpad import templates
        ids = [t["id"] for t in templates.catalog(self.app)]
        self.assertEqual(ids, ["streaming", "music", "smarthome", "desk", "discord"])
        self.assertTrue(templates.catalog(self.app)[2]["note"], "smart home says what to set up")
        with self.assertRaises(ValueError):
            templates.build(self.app, "smarthome", 5, 3)
        for tid in ("streaming", "music", "desk", "discord"):
            for cols, rows in ((5, 3), (3, 2), (8, 4)):
                page = templates.build(self.app, tid, cols, rows, {"pmain01"})
                self.assertTrue(1 <= len(page["keys"]) <= cols * rows)
                self.app.store.update(lambda c: c["layouts"][0]["pages"].append(page))   # validates
                self.app.store.update(lambda c: c["layouts"][0]["pages"].pop())

    def test_smart_home_uses_your_lights(self):
        from vsdpad import templates
        ha = self.app.plugins["homeassistant"]
        self.app.store.update(lambda c: c.setdefault("plugins", {}).update(homeassistant={"url": "http://ha", "token": "t"}))
        real = ha.api
        ha.api = lambda name, payload, ctx: [{"value": "light.desk", "label": "Desk lamp (light.desk)"},
                                             {"value": "scene.movie", "label": "Movie (scene.movie)"}]
        try:
            page = templates.build(self.app, "smarthome", 5, 3)
        finally:
            ha.api = real
        labels = [k["label"] for k in page["keys"].values()]
        self.assertEqual(labels[:2], ["Desk lamp", "Movie"])
        self.assertEqual(page["keys"]["1"]["live"], {"plugin": "homeassistant", "widget": "state", "params": {"entity": "light.desk"}})

    def test_server_endpoint(self):
        from vsdpad.server import SettingsServer
        srv = SettingsServer(self.app, 0)
        self.assertIn("templates", srv.state())
        page = srv.template({"id": "music", "cols": 3, "rows": 2})["page"]
        self.assertEqual(len(page["keys"]), 6)
        with self.assertRaises(ValueError):
            srv.template({"id": "music", "cols": 99, "rows": 2})


if __name__ == "__main__":
    unittest.main(verbosity=1)
