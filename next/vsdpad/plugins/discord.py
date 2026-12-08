"""Discord: mute / deafen keys that light up with your real voice state, through the Discord app on this PC (local RPC).

Discord only lets an app control voice for people it lists as its testers, so you make your own (free) app once:
1. https://discord.com/developers/applications -> New Application (any name, e.g. "VSD Pad").
2. OAuth2: copy the Client ID and Client Secret into Plugins -> Discord, and add the redirect http://127.0.0.1
3. Press "Connect" and click Authorize in the window Discord shows. The key is saved; you won't be asked again.

Protocol (Discord RPC over the local IPC pipe): frames are <op u32 LE><length u32 LE><json>; op 0 handshake, op 1 frame.
Commands: AUTHORIZE (shows the Discord prompt, returns a code), AUTHENTICATE (access token), GET_VOICE_SETTINGS,
SET_VOICE_SETTINGS {mute|deaf}. Codes are swapped for tokens at https://discord.com/api/oauth2/token.
"""
import json, os, struct, sys, threading, time, urllib.parse, urllib.request, uuid

from .base import Plugin

SCOPES = ["rpc", "rpc.voice.read", "rpc.voice.write"]
REDIRECT = "http://127.0.0.1"
TOKEN_URL = "https://discord.com/api/oauth2/token"
TIMEOUT = 5
AUTHORIZE_TIMEOUT = 60   # time to click Authorize in Discord


class DiscordError(Exception):
    pass


def frame(op, payload):
    data = json.dumps(payload).encode()
    return struct.pack("<II", op, len(data)) + data


class Pipe:
    """The Discord IPC pipe (Windows named pipe, or a unix socket elsewhere)."""

    def __init__(self):
        self.f = self.sock = None

    def open(self):
        last = None
        for i in range(10):
            try:
                if sys.platform == "win32":
                    self.f = open(rf"\\?\pipe\discord-ipc-{i}", "r+b", buffering=0)
                else:
                    import socket
                    base = next((os.environ[k] for k in ("XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP") if os.environ.get(k)), "/tmp")
                    s = socket.socket(socket.AF_UNIX)
                    s.settimeout(TIMEOUT)
                    s.connect(os.path.join(base, f"discord-ipc-{i}"))
                    self.sock = s
                return self
            except OSError as e:
                last = e
        raise DiscordError("Discord isn't running on this PC (start the Discord app).") from last

    def write(self, data):
        if self.f:
            self.f.write(data)
        else:
            self.sock.sendall(data)

    def _read(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.f.read(n - len(buf)) if self.f else self.sock.recv(n - len(buf))
            if not chunk:
                raise DiscordError("Discord closed the connection.")
            buf += chunk
        return buf

    def read(self):
        op, n = struct.unpack("<II", self._read(8))
        return op, json.loads(self._read(n) or b"{}")

    def close(self):
        for x in (self.f, self.sock):
            try:
                if x:
                    x.close()
            except OSError:
                pass
        self.f = self.sock = None


class Client:
    """One authenticated connection to the Discord app, reopened when it drops."""

    def __init__(self, pipe_factory=Pipe):
        self.pipe_factory, self.pipe, self.lock = pipe_factory, None, threading.RLock()
        self.client_id = self.token = None

    def close(self):
        with self.lock:
            if self.pipe:
                self.pipe.close()
            self.pipe = None

    def connect(self, client_id):
        with self.lock:
            if self.pipe and self.client_id == client_id:
                return
            self.close()
            p = self.pipe_factory().open()
            try:
                p.write(frame(0, {"v": 1, "client_id": client_id}))
                op, msg = p.read()
                if op == 2 or msg.get("evt") != "READY":
                    raise DiscordError(f"Discord refused the connection: {msg.get('message') or msg}")
            except Exception:
                p.close()
                raise
            self.pipe, self.client_id, self.token = p, client_id, None

    def command(self, cmd, args=None, timeout=TIMEOUT):
        with self.lock:
            nonce = str(uuid.uuid4())
            self.pipe.write(frame(1, {"cmd": cmd, "args": args or {}, "nonce": nonce}))
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                op, msg = self.pipe.read()
                if op == 2:
                    self.close()
                    raise DiscordError(msg.get("message") or "Discord closed the connection.")
                if msg.get("nonce") != nonce:
                    continue   # an event we didn't ask for
                if msg.get("evt") == "ERROR":
                    raise DiscordError((msg.get("data") or {}).get("message") or "Discord said no.")
                return msg.get("data") or {}
            raise DiscordError("Discord didn't answer.")


def _token_request(fields):
    data = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(TOKEN_URL, data=data, headers={"Content-Type": "application/x-www-form-urlencoded",
                                                                "User-Agent": "vsdpad"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read()).get("error_description") or ""
        except Exception:
            detail = ""
        raise DiscordError(f"Discord wouldn't give a key ({e.code}{': ' + detail if detail else ''}). "
                           "Check the Client ID / Secret and that http://127.0.0.1 is a redirect in OAuth2.") from None


class Discord(Plugin):
    id = "discord"
    name = "Discord"
    description = ("Mute and deafen keys that show your real voice state, through the Discord app on this PC. "
                   "Needs your own free Discord app (2 minutes, see the help under each field).")
    settings = [
        {"key": "client_id", "label": "Client ID", "placeholder": "123456789012345678",
         "help": "discord.com/developers/applications → New Application → OAuth2. Add the redirect http://127.0.0.1 there too."},
        {"key": "client_secret", "label": "Client Secret", "secret": True},
        {"key": "refresh_token", "label": "Saved sign-in (filled in by Connect)", "secret": True},
    ]
    buttons = [{"id": "connect", "label": "Connect (click Authorize in Discord)", "api": "connect"},
               {"id": "test", "label": "Test", "api": "test"}]
    actions = {
        "mute": {"label": "Mute / unmute mic", "params": [
            {"key": "do", "label": "Do", "kind": "select", "default": "toggle", "options": [
                {"value": "toggle", "label": "Toggle"}, {"value": "on", "label": "Mute"}, {"value": "off", "label": "Unmute"}]}]},
        "deafen": {"label": "Deafen / undeafen", "params": [
            {"key": "do", "label": "Do", "kind": "select", "default": "toggle", "options": [
                {"value": "toggle", "label": "Toggle"}, {"value": "on", "label": "Deafen"}, {"value": "off", "label": "Undeafen"}]}]},
    }
    widgets = {
        "mute": {"label": "Mic muted?", "interval": 2, "params": [],
                 "sample": {"icon": "theme:microphone-slash", "label": "Muted", "on": True, "color": [255, 90, 90]}},
        "deafen": {"label": "Deafened?", "interval": 2, "params": [],
                   "sample": {"icon": "theme:headphones", "label": "Listening", "on": False}},
    }

    def __init__(self, pipe_factory=Pipe, token_request=None):
        self.client = Client(pipe_factory)
        self._token_request = token_request or _token_request
        self._access = None          # (token, expires at)
        self._lock = threading.RLock()
        self._saved_refresh = None   # newest refresh token, until it's in the settings

    # ---- sign-in -------------------------------------------------------------------------
    def _creds(self, settings):
        cid, secret = str(settings.get("client_id") or "").strip(), str(settings.get("client_secret") or "").strip()
        if not cid.isdigit() or not secret:
            raise DiscordError("Add your Discord app's Client ID and Client Secret in Plugins → Discord, then press Connect.")
        return cid, secret

    def _save_refresh(self, ctx, refresh):
        self._saved_refresh = refresh

        def apply(cfg):
            cfg.setdefault("plugins", {}).setdefault(self.id, {})["refresh_token"] = refresh
        try:
            ctx.app.store.update(apply, snapshot=False)
        except Exception:
            pass   # e.g. a PC that follows a server: keep it in memory for this run

    def _authenticate(self, settings, ctx):
        """Make sure the pipe is open and signed in."""
        cid, secret = self._creds(settings)
        with self._lock:
            try:
                self.client.connect(cid)
            except OSError as e:
                raise DiscordError("Discord isn't running on this PC (start the Discord app).") from e
            if self.client.token and self._access and self._access[1] > time.time() + 60:
                return
            if not self._access or self._access[1] <= time.time() + 60:
                refresh = self._saved_refresh or str(settings.get("refresh_token") or "").strip()
                if not refresh:
                    raise DiscordError("Press Connect in Plugins → Discord first.")
                tok = self._token_request({"client_id": cid, "client_secret": secret, "grant_type": "refresh_token",
                                           "refresh_token": refresh})
                self._store_tokens(tok, ctx)
            self.client.command("AUTHENTICATE", {"access_token": self._access[0]})
            self.client.token = self._access[0]

    def _store_tokens(self, tok, ctx):
        if not tok.get("access_token"):
            raise DiscordError("Discord didn't give a key.")
        self._access = (tok["access_token"], time.time() + float(tok.get("expires_in") or 3600))
        if tok.get("refresh_token"):
            self._save_refresh(ctx, tok["refresh_token"])

    def connect(self, settings, ctx):
        cid, secret = self._creds(settings)
        with self._lock:
            self.client.close()
            self._access = None
            self.client.connect(cid)
            got = self.client.command("AUTHORIZE", {"client_id": cid, "scopes": SCOPES}, timeout=AUTHORIZE_TIMEOUT)
            code = got.get("code")
            if not code:
                raise DiscordError("Discord didn't authorize (was Authorize clicked?).")
            tok = self._token_request({"client_id": cid, "client_secret": secret, "grant_type": "authorization_code",
                                       "code": code, "redirect_uri": REDIRECT})
            self._store_tokens(tok, ctx)
            self.client.command("AUTHENTICATE", {"access_token": self._access[0]})
            self.client.token = self._access[0]

    def _call(self, ctx, cmd, args=None):
        for attempt in (0, 1):
            self._authenticate(ctx.settings, ctx)
            try:
                return self.client.command(cmd, args)
            except (OSError, DiscordError) as e:
                self.client.close()   # Discord restarted? reconnect once
                if attempt or isinstance(e, DiscordError) and "closed" not in str(e):
                    raise

    # ---- keys ----------------------------------------------------------------------------
    def run(self, action, params, ctx):
        if action not in ("mute", "deafen"):
            raise ValueError(f"unknown discord action {action!r}")
        field = "mute" if action == "mute" else "deaf"
        do = params.get("do") or "toggle"
        if do == "toggle":
            new = not bool(self._call(ctx, "GET_VOICE_SETTINGS").get(field))
        else:
            new = do == "on"
        self._call(ctx, "SET_VOICE_SETTINGS", {field: new})
        ctx.app.live.poke(self.id)

    def widget(self, name, params, ctx):
        vs = self._call(ctx, "GET_VOICE_SETTINGS")
        if name == "mute":
            on = bool(vs.get("mute"))
            return {"icon": "theme:microphone-slash" if on else "theme:microphone", "label": "Muted" if on else "Mic on",
                    "on": True, "color": [255, 90, 90] if on else [91, 214, 138]}
        if name == "deafen":
            on = bool(vs.get("deaf"))
            return {"icon": "theme:speaker-x" if on else "theme:headphones", "label": "Deafened" if on else "Listening",
                    "on": True, "color": [255, 90, 90] if on else [91, 214, 138]}
        return super().widget(name, params, ctx)

    def api(self, name, payload, ctx):
        try:
            if name == "connect":
                self.connect(ctx.settings, ctx)
                return {"ok": True, "message": "Connected to Discord. Mute and deafen keys work now."}
            if name == "test":
                vs = self._call(ctx, "GET_VOICE_SETTINGS")
                return {"ok": True, "message": f"Connected. Mic {'muted' if vs.get('mute') else 'on'}, "
                                               f"{'deafened' if vs.get('deaf') else 'not deafened'}."}
        except (DiscordError, OSError) as e:
            return {"ok": False, "message": str(e)}
        return super().api(name, payload, ctx)


PLUGIN = Discord()
