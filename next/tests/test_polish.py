"""Tray menu, pads off, ready-made pages and other 2.1 polish (no pad needed)."""
import os, shutil, sys, time, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_core import tmpdir, wait_for  # noqa: E402
from vsdpad import migrate, tray  # noqa: E402
from vsdpad.app import App  # noqa: E402
from vsdpad.devices import fake  # noqa: E402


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


if __name__ == "__main__":
    unittest.main(verbosity=1)
