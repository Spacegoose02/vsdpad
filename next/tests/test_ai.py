"""AI access (the MCP endpoint, ai.py) and the fixes that came with it: Try checks its steps, a negative
Content-Length gets an answer, the server refuses the example password.  Run:  python tests/test_ai.py"""
import base64, http.client, io, json, os, shutil, socket, sys, tempfile, time, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image  # noqa: E402

from vsdpad import main, migrate  # noqa: E402
from vsdpad.app import App  # noqa: E402
from vsdpad.devices import fake  # noqa: E402
from vsdpad.server import SettingsServer  # noqa: E402


class TestAI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix="vsdpad-ai-")
        with open(os.path.join(cls.d, "config.json"), "w", encoding="utf-8") as f:
            json.dump(migrate.default_config(), f)
        cls.app = App(cls.d, fake_devices=[fake.FakeDevice(fake.info_for(id="m18"))])
        cls.app.start()
        cls.srv = SettingsServer(cls.app, port=18965)
        cls.srv.start()
        deadline = time.time() + 5
        while not cls.app.runners() or not cls.app.runners()[0].connected:
            time.sleep(0.05)
            if time.time() > deadline:
                raise RuntimeError("simulated pad didn't connect")
        cls.page = cls.app.store.get()["layouts"][0]["pages"][0]["id"]

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.app.remote.set_enabled(False)
        cls.app.stop()
        shutil.rmtree(cls.d, ignore_errors=True)

    def req(self, path, body=None, key=None, method="POST", headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.port, timeout=10)
        h = {"Host": f"127.0.0.1:{self.srv.port}", "Content-Type": "application/json"}
        if path.startswith("/api/"):
            h["X-VSDPad-Token"] = self.srv.token
        if key:
            h["Authorization"] = "Bearer " + key
        h.update(headers or {})
        c.request(method, path, body=None if body is None else json.dumps(body), headers=h)
        r = c.getresponse()
        data = r.read()
        return r.status, (json.loads(data) if data and r.getheader("Content-Type", "").startswith("application/json") else data)

    def key(self):
        if not getattr(TestAI, "_key", None):
            st, info = self.req("/api/ai", {"do": "on"})
            self.assertEqual(st, 200)
            TestAI._key = info["key"] or self.req("/api/ai", {"do": "new_key"})[1]["key"]
        return TestAI._key

    def rpc(self, method, params=None, key=None):
        TestAI._id = getattr(TestAI, "_id", 0) + 1
        st, r = self.req("/mcp", {"jsonrpc": "2.0", "id": TestAI._id, "method": method, "params": params or {}}, key or self.key())
        self.assertEqual(st, 200, r)
        return r

    def tool(self, tool_name, **args):
        return self.rpc("tools/call", {"name": tool_name, "arguments": args})["result"]

    def data(self, res):
        self.assertFalse(res.get("isError"), res)
        return res["structuredContent"]

    # ---- the three fixes ---------------------------------------------------------------------------
    def test_try_checks_steps(self):
        for bad in ({"wait": 1e9}, {"wait": "not a number"}, {"loop": -1}, {"plugin": "system"}, "x"):
            st, r = self.req("/api/run", {"steps": [bad], "device": "m18"})
            self.assertEqual(st, 400, (bad, r))
        self.assertEqual(self.req("/api/run", {"steps": [{"wait": 0}], "device": "m18"})[0], 200)

    def _raw(self, port, path, headers):
        s = socket.create_connection(("127.0.0.1", port), timeout=5)
        try:
            s.sendall((f"POST {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in headers.items()) + "\r\n").encode())
            return s.recv(200).decode(errors="replace")   # times out (fails) if the server waits for a body
        finally:
            s.close()

    def test_negative_length_is_answered(self):
        h = {"Host": f"127.0.0.1:{self.srv.port}", "X-VSDPad-Token": self.srv.token, "Content-Type": "application/json",
             "Content-Length": "-5"}
        self.assertIn(" 400 ", self._raw(self.srv.port, "/api/goto", h))
        self.app.remote.state["port"] = 18995
        self.app.remote.set_enabled(True)
        self.assertIn(" 400 ", self._raw(self.app.remote.port, "/r/pair", {"Content-Type": "application/json", "Content-Length": "-1"}))

    def test_weak_server_password(self):
        self.assertIn("change-me", main.weak_password("change-me"))
        self.assertTrue(main.weak_password("short"))
        self.assertTrue(main.weak_password(""))
        self.assertEqual(main.weak_password("a-good-long-password"), "")
        d = tempfile.mkdtemp(prefix="vsdpad-weak-")
        try:   # a new server doesn't start with it (an existing one starts and warns, so its PCs aren't cut off)
            self.assertEqual(main.main(["--server", "--password", "change-me", "--data", d, "--port", "18975"]), 2)
            self.assertFalse(os.path.exists(os.path.join(d, "config.json")))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    # ---- AI access ---------------------------------------------------------------------------------
    def test_1_off_until_switched_on(self):
        st, r = self.req("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"})
        self.assertEqual(st, 401)
        self.assertIn("off", r["error"])
        st, info = self.req("/api/ai", method="GET")
        self.assertEqual((st, info["enabled"], info["url"]), (200, False, f"http://127.0.0.1:{self.srv.port}/mcp"))

    def test_2_key_guards(self):
        key = self.key()
        self.assertTrue(key.startswith("vsdpad-ai-"))
        self.assertEqual(self.req("/api/ai", method="GET")[1].get("key"), None)            # shown once only
        with open(os.path.join(self.d, "ai.json"), encoding="utf-8") as f:
            self.assertNotIn(key, f.read())                                         # only its fingerprint is saved
        ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        self.assertEqual(self.req("/mcp", ping, "wrong")[0], 401)
        self.assertEqual(self.req("/mcp", ping, key, headers={"Origin": "http://evil.com"})[0], 403)
        self.assertEqual(self.req("/mcp", ping, key, headers={"Host": "evil.com"})[0], 403)
        self.assertEqual(self.req("/mcp", ping, key, method="GET")[0], 405)
        self.assertEqual(self.req("/mcp", ping, key, headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.req("/api/state", key=key, headers={"X-VSDPad-Token": "x"})[0], 401)   # not a page token
        new = self.req("/api/ai", {"do": "new_key"})[1]["key"]
        self.assertEqual(self.req("/mcp", ping, key)[0], 401)       # the old key stops at once
        TestAI._key = new
        self.req("/api/ai", {"do": "off"})
        self.assertEqual(self.req("/mcp", ping, new)[0], 401)
        self.assertIsNone(self.req("/api/ai", {"do": "on"})[1]["key"])   # back on: same key
        self.assertEqual(self.req("/mcp", ping, new)[0], 200)

    def test_3_protocol(self):
        r = self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
        self.assertEqual(r["result"]["protocolVersion"], "2025-06-18")
        self.assertIn("tools", r["result"]["capabilities"])
        st, body = self.req("/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"}, self.key())
        self.assertEqual(st, 202)
        tools = {t["name"]: t for t in self.rpc("tools/list")["result"]["tools"]}
        self.assertTrue({"get_status", "list_actions", "get_page", "set_key", "press_key", "go_to_page", "preview_page", "undo"} <= set(tools))
        for t in tools.values():
            self.assertEqual(t["inputSchema"]["type"], "object")
        self.assertEqual(self.rpc("nope/nope")["error"]["code"], -32601)
        st, r = self.req("/mcp", [{"jsonrpc": "2.0", "id": 7, "method": "ping"}, {"jsonrpc": "2.0", "method": "x"}], self.key())
        self.assertEqual((st, [m["id"] for m in r]), (200, [7]))
        self.assertTrue(self.tool("no_such_tool")["isError"])

    def test_4_reading(self):
        st = self.data(self.tool("get_status"))
        self.assertEqual(st["pads"][0]["id"], "m18")
        self.assertTrue(st["pads"][0]["connected"])
        self.assertEqual(st["layouts"][0]["pages"][0]["id"], self.page)
        acts = self.data(self.tool("list_actions"))
        self.assertIn("pages", [p["id"] for p in acts["plugins"]])
        full = self.data(self.tool("list_actions", plugin="pages"))
        self.assertIn("params", full["actions"]["next"])
        pg = self.data(self.tool("get_page", page="main"))      # by name, any case
        self.assertEqual(pg["id"], self.page)
        self.assertIn("1", pg["keys"])
        err = self.tool("get_page", page="nowhere")
        self.assertTrue(err["isError"])
        self.assertIn(self.page, err["content"][0]["text"])     # says which pages there are
        res = self.tool("preview_page", page=self.page)
        img = Image.open(io.BytesIO(base64.b64decode(res["content"][0]["data"])))
        self.assertEqual(res["content"][0]["mimeType"], "image/png")
        self.assertGreater(img.width, img.height)
        res = self.tool("preview_key", key={"label": "Draft", "icon": "★"})
        self.assertEqual(Image.open(io.BytesIO(base64.b64decode(res["content"][0]["data"]))).size, (144, 144))
        self.assertTrue(self.tool("preview_key", key={"label": "x" * 99})["isError"])
        self.assertNotIn("TOPSECRET", json.dumps(self.rpc("tools/list")))

    def test_5_changing_and_pressing(self):
        before = self.app.store.get()
        r = self.data(self.tool("set_key", page=self.page, slot=15, key={"label": "AI", "icon": "★", "color": [10, 20, 30],
                                                                          "tap": [{"plugin": "pages", "action": "next", "params": {}}]}))
        self.assertTrue(r["ok"])
        self.assertEqual(self.app.store.get()["layouts"][0]["pages"][0]["keys"]["15"]["label"], "AI")
        self.assertTrue(self.tool("set_key", page=self.page, slot=99, key={})["isError"])
        self.assertTrue(self.tool("set_key", page=self.page, slot=1, key={"tap": [{"wait": 1e9}]})["isError"])
        new = self.data(self.tool("add_page", name="From AI"))
        self.assertIn(new["id"], [p["id"] for p in self.app.store.get()["layouts"][0]["pages"]])
        self.assertTrue(self.tool("add_page", name="")["isError"])
        nav = self.app.runner("m18").nav
        self.data(self.tool("go_to_page", page=self.page))
        self.assertEqual(nav.current_id, self.page)
        r = self.data(self.tool("press_key", page=self.page, slot=15))     # "next page" really moves the pad
        self.assertEqual(r["device"], "m18")
        self.assertEqual(nav.current_id, new["id"])
        self.assertTrue(self.tool("press_key", page=self.page, slot=14)["isError"])   # empty key
        self.assertTrue(self.tool("run_steps", steps=[{"wait": 1e9}])["isError"])
        self.data(self.tool("run_steps", steps=[{"plugin": "pages", "action": "home", "params": {}}], device="m18"))
        self.assertEqual(nav.current_id, self.page)
        self.data(self.tool("set_key", page=self.page, slot=15, key=None))
        self.assertNotIn("15", self.app.store.get()["layouts"][0]["pages"][0]["keys"])
        self.data(self.tool("undo"))
        self.assertIn("15", self.app.store.get()["layouts"][0]["pages"][0]["keys"])
        self.app.store.replace(before)


if __name__ == "__main__":
    unittest.main(verbosity=1)
