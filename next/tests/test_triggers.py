"""Incoming triggers (triggers.py): Home Assistant or a script flashes a key, sets its text, changes page, on a PC
and through the VSD Pad server.  Run:  python tests/test_triggers.py"""
import http.client, json, os, shutil, sys, tempfile, time, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vsdpad import migrate, sync, triggers  # noqa: E402
from vsdpad.app import App  # noqa: E402
from vsdpad.devices import fake  # noqa: E402
from vsdpad.server import SettingsServer  # noqa: E402

PW = "trigger-test-password"
PAGE = "pmain01"   # the starter layout: Main, keys 1 Vol -, 2 Vol +, 3 Mute, 4 Play, 5 Time


def write_cfg(d, cfg):
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "config.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f)


def wait_for(cond, secs=5):
    deadline = time.time() + secs
    while not cond():
        if time.time() > deadline:
            return False
        time.sleep(0.02)
    return True


class TestTriggers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="vsdpad-trig-")
        cfg = migrate.default_config()
        cfg["layouts"][0]["pages"].append({"id": "plights", "name": "Lights", "keys": {"2": {"label": "Mute"}}})
        write_cfg(cls.tmp, cfg)
        cls.pad = fake.FakeDevice(fake.info_for(id="sd1", model="Stream Deck"))
        cls.app = App(cls.tmp, fake_devices=[cls.pad])
        cls.app.triggers.default_port = 18931
        cls.app.start()
        cls.srv = SettingsServer(cls.app, port=18940)
        cls.srv.start()
        if not wait_for(lambda: cls.app.runners() and cls.app.runners()[0].connected):
            raise RuntimeError("simulated pad didn't connect")
        cls.runner = cls.app.runners()[0]

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.app.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.app.triggers.clear_all()
        self.runner.nav.configure(self.runner.layout()["pages"])   # the pad may not have drawn its first page yet
        self.runner.nav.goto_id(PAGE)

    # ---- helpers ----
    def api(self, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=10)
        c.request("POST" if body is not None else "GET", "/api/triggers", body=None if body is None else json.dumps(body),
                  headers={"Host": f"127.0.0.1:{self.srv.port}", "X-VSDPad-Token": self.srv.token, "Content-Type": "application/json"})
        r = c.getresponse()
        return r.status, json.loads(r.read())

    def key(self):
        if not getattr(TestTriggers, "_key", None):
            st, info = self.api({"do": "on"})
            self.assertEqual(st, 200, info)
            TestTriggers._key = info["key"] or self.api({"do": "new_key"})[1]["key"]
        return TestTriggers._key

    def send(self, body, key=None, headers=None, host="127.0.0.1", port=None, raw=None):
        c = http.client.HTTPConnection(host, port or self.app.triggers.port, timeout=10)
        h = {"Content-Type": "application/json", "Authorization": "Bearer " + (key or self.key())}
        h.update(headers or {})
        c.request("POST", "/trigger", body=raw if raw is not None else json.dumps(body), headers=h)
        r = c.getresponse()
        return r.status, json.loads(r.read())

    def drawn(self, slot):
        """The middle colour of a key as the pad shows it now."""
        self.runner.draw(force=True)
        img = self.pad.images[slot]
        return img.getpixel((img.width // 2, 6))

    # ---- the door ----
    def test_1_off_by_default_and_needs_the_key(self):
        st, info = self.api()
        self.assertEqual(st, 200)
        if not getattr(TestTriggers, "_key", None):
            self.assertFalse(info["enabled"])
            self.assertIsNone(self.app.triggers.httpd)   # nothing listens until it's switched on
        key = self.key()
        self.assertTrue(key.startswith("vsdpad-trigger-"))
        self.assertIsNotNone(self.app.triggers.httpd)
        st, info = self.api()
        self.assertTrue(info["enabled"])
        self.assertIsNone(info["key"])                    # shown once only
        self.assertTrue(info["url"].endswith(f":{self.app.triggers.port}/trigger"), info["url"])
        self.assertEqual(self.send({"do": "flash", "page": "Main", "key": 1}, key="wrong")[0], 401)
        st, r = self.send({"do": "flash", "page": "Main", "key": 1}, key=self.key().replace("trigger", "x"))
        self.assertEqual(st, 401)
        self.assertIn("Wrong trigger key", r["error"])
        # the AI access key isn't a trigger key, and the other way round
        ai_key = self.srv.ai.new_key()["key"]
        self.assertEqual(self.send({"do": "flash", "page": "Main", "key": 1}, key=ai_key)[0], 401)
        self.srv.ai.set_enabled(False)
        self.assertFalse(self.srv.ai.check("Bearer " + self.key()))

    def test_2_web_pages_and_junk_are_refused(self):
        self.assertEqual(self.send({"do": "flash", "page": "Main", "key": 1}, headers={"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.send(None, raw="{not json")[0], 400)
        self.assertEqual(self.send({"do": "flash", "page": "Main", "key": 1}, headers={"Content-Type": "text/plain"})[0], 415)
        for bad, words in [({"do": "explode"}, "do must be"), ({"do": "flash", "page": "Nope", "key": 1}, "no page 'Nope'"),
                           ({"do": "flash", "page": "Main", "key": 99}, "key must be 1-15"),
                           ({"do": "flash", "key": 3}, "say which page"), ({"do": "flash", "key": "Nothing"}, "no key labelled"),
                           ({"do": "flash", "page": "Main", "key": 1, "color": "red"}, "color must be"),
                           ({"do": "text", "page": "Main", "key": 1}, "give label"),
                           ({"do": "text", "page": "Main", "key": 1, "label": "x" * 40}, "up to 32"),
                           ({"do": "flash", "page": "Main", "key": 1, "seconds": -1}, "seconds"),
                           ([{"do": "clear"}] * 21, "1-20")]:
            st, r = self.send(bad)
            self.assertEqual(st, 400, bad)
            self.assertIn(words, r["error"], bad)
        self.assertEqual(self.app.triggers.marks, {})   # a bad list does nothing at all

    # ---- what triggers do ----
    def test_3_flash_blinks_then_stops(self):
        normal = self.drawn(3)
        st, r = self.send({"do": "flash", "page": "Main", "key": 3, "seconds": 0.6, "color": "#ff0000"})
        self.assertEqual(st, 200, r)
        self.assertEqual(r["did"], ["flashing key 3 on page pmain01"])
        seen = set()
        deadline = time.time() + 0.5
        while time.time() < deadline:
            seen.add(self.drawn(3))
            time.sleep(0.05)
        self.assertTrue(any(c[0] > 200 and c[1] < 60 for c in seen), seen)   # red ...
        self.assertIn(normal, seen)                                          # ... and its own look: it blinks
        time.sleep(0.3)
        self.assertEqual(self.drawn(3), normal)   # time's up
        self.assertEqual(self.app.triggers.marks, {})

    def test_4_pressing_a_flashing_key_stops_it(self):
        self.send({"do": "flash", "page": "Main", "key": 2, "seconds": 0})
        self.assertIn((PAGE, 2), self.app.triggers.marks)
        self.pad.press(2)
        self.pad.press(2, False)
        self.assertTrue(wait_for(lambda: (PAGE, 2) not in self.app.triggers.marks))

    def test_5_text_by_label_everywhere_and_clear(self):
        st, r = self.send({"do": "text", "key": "mute", "label": "Muted!", "value": 21.5, "icon": "🔔", "seconds": 0.4})
        self.assertEqual(st, 200, r)
        self.assertEqual(sorted(self.app.triggers.marks), [("plights", 2), (PAGE, 3)])   # every key labelled Mute
        before = self.app.renderer.render("modern", {"label": "Mute"}, None, 3, 5, 3)[0]
        lv = self.app.triggers.overlay(PAGE, 3, None, time.monotonic())
        self.assertEqual(lv, {"label": "Muted!", "text": "21.5", "icon": "🔔"})
        self.assertNotEqual(self.app.renderer.render("modern", {"label": "Mute"}, lv, 3, 5, 3)[0], before)
        self.assertTrue(wait_for(lambda: (self.app.triggers.draw_state(time.monotonic()), not self.app.triggers.marks)[1], 2))
        # without seconds it stays until it's cleared
        self.send([{"do": "text", "page": "Main", "key": 1, "label": "A"}, {"do": "text", "page": "Lights", "key": 2, "label": "B"}])
        self.assertEqual(len(self.app.triggers.marks), 2)
        self.send({"do": "clear", "page": "Lights"})
        self.assertEqual(list(self.app.triggers.marks), [(PAGE, 1)])
        self.send({"do": "clear"})
        self.assertEqual(self.app.triggers.marks, {})

    def test_6_change_page(self):
        st, r = self.send({"do": "page", "page": "lights"})
        self.assertEqual(st, 200, r)
        self.assertEqual(self.runner.nav.current_id, "plights")
        self.send({"do": "page", "page": "Main", "pad": "stream deck"})
        self.assertEqual(self.runner.nav.current_id, PAGE)
        st, r = self.send({"do": "page", "page": "Main", "pad": "Other pad"})
        self.assertEqual(st, 400)
        self.assertIn("No connected pad", r["error"])

    def test_7_test_button_and_off(self):
        self.key()
        st, r = self.api({"do": "test", "page": PAGE, "key": 4})
        self.assertEqual(st, 200, r)
        self.assertIn((PAGE, 4), self.app.triggers.marks)
        self.assertEqual([p["name"] for p in r["pages"]], ["Main", "Lights"])
        self.assertEqual(self.api({"do": "test", "page": "nope"})[0], 400)

    def test_8_switching_off_stops_listening(self):
        self.key()
        self.send({"do": "text", "page": "Main", "key": 1, "label": "A"})
        st, info = self.api({"do": "off"})
        self.assertFalse(info["enabled"])
        self.assertIsNone(self.app.triggers.httpd)
        self.assertEqual(self.app.triggers.marks, {})
        st, info = self.api({"do": "on"})   # same key again, listening again
        self.assertIsNone(info["key"])
        self.assertEqual(self.send({"do": "clear"})[0], 200)


class TestTriggersThroughServer(unittest.TestCase):
    """Home Assistant -> the VSD Pad server -> the PC with the pad."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="vsdpad-trig-srv-")
        cfg = migrate.default_config()
        cfg["devices"] = {}
        write_cfg(os.path.join(cls.tmp, "server"), cfg)
        cls.server_app = App(os.path.join(cls.tmp, "server"), fake_devices=[])
        cls.server_app.hub = sync.Hub(cls.server_app)
        cls.server_app.start()
        cls.srv = SettingsServer(cls.server_app, port=18972, host="127.0.0.2", password=PW)
        cls.srv.start()
        write_cfg(os.path.join(cls.tmp, "pc"), migrate.default_config())
        cls.pad = fake.FakeDevice(fake.info_for(id="sd2", model="Stream Deck"))
        cls.pc_app = App(os.path.join(cls.tmp, "pc"), fake_devices=[cls.pad])
        cls.pc_srv = SettingsServer(cls.pc_app, port=18983)
        cls.pc_srv.start()
        cls.pc_app.start()

    @classmethod
    def tearDownClass(cls):
        if cls.pc_app.follower:
            cls.pc_app.follower.stop()
        for s in (cls.srv, cls.pc_srv):
            s.stop()
        for a in (cls.server_app, cls.pc_app):
            a.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def post(self, body, key, headers=None):
        c = http.client.HTTPConnection("127.0.0.2", self.srv.port, timeout=10)
        h = {"Host": f"tower.local:{self.srv.port}", "Content-Type": "application/json"}
        if key:
            h["Authorization"] = "Bearer " + key
        h.update(headers or {})
        c.request("POST", "/trigger", body=json.dumps(body), headers=h)
        r = c.getresponse()
        return r.status, json.loads(r.read())

    def test_server_passes_triggers_to_the_pc(self):
        st, _ = self.post({"do": "clear"}, None)
        self.assertEqual(st, 401)   # no server password either way: only the trigger key opens it
        info = self.srv.triggers_api({"do": "on"})
        self.assertTrue(info["server"])
        self.assertIsNone(self.server_app.triggers.httpd)   # the server takes them on its own port
        self.assertTrue(info["url"].endswith(f":{self.srv.port}/trigger"), info["url"])
        key = info["key"]
        st, r = self.post({"do": "flash", "page": "Main", "key": 2}, key)
        self.assertEqual(st, 400)
        self.assertIn("No PC is connected", r["error"])
        self.assertEqual(self.post({"do": "clear"}, key, {"Origin": "http://evil.example"})[0], 403)
        self.pc_app.follower = sync.Follower(self.pc_app, sync.Client(f"http://127.0.0.2:{self.srv.port}", PW), self.pc_srv)
        self.pc_app.follower.poll_once(wait=0)
        self.pc_app.follower.start()
        st, r = self.post([{"do": "flash", "page": "Main", "key": 2}, {"do": "text", "key": "Play", "label": "Song"}], key)
        self.assertEqual(st, 200, r)
        self.assertTrue(wait_for(lambda: len(self.pc_app.triggers.marks) == 2, 15), self.pc_app.triggers.marks)
        self.assertEqual(self.pc_app.triggers.marks[("pmain01", 4)]["fields"], {"label": "Song"})


class TestParse(unittest.TestCase):
    def test_colors_and_numbers(self):
        cfg = migrate.default_config()
        ops = triggers.parse(cfg, {"do": "flash", "page": "pmain01", "key": "5", "color": "#00FF80"})
        self.assertEqual(ops, [{"op": "flash", "page": "pmain01", "slot": 5, "seconds": 5, "color": [0, 255, 128]}])
        ops = triggers.parse(cfg, {"do": "set", "page": "main", "key": 1, "text": "Hi", "color": [1, 2, 3], "seconds": 0})
        self.assertEqual(ops[0]["fields"], {"label": "Hi", "color": [1, 2, 3]})
        self.assertIsNone(ops[0]["seconds"])
        with self.assertRaises(triggers.TriggerError):
            triggers.parse(cfg, {"do": "text", "page": "Main", "key": 1, "icon": "not-an-emoji-at-all"})
        self.assertEqual(triggers.parse(cfg, {"do": "text", "page": "Main", "key": 1, "icon": "outline:house"})[0]["fields"],
                         {"icon": "outline:house"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
