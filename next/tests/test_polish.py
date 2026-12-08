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


if __name__ == "__main__":
    unittest.main(verbosity=1)
