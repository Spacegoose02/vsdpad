"""Built-in: switch profiles (whole sets of pages, e.g. Work / Gaming / Streaming) from a key."""
from .. import layoutprofiles as lp
from .base import Plugin


ALL = {"key": "all", "label": "Every pad, not just this one", "kind": "check"}


class Profiles(Plugin):
    id = "profiles"
    name = "Profiles"
    description = "Switch between whole sets of pages, e.g. Work, Gaming and Streaming. Make profiles on the Profiles tab."
    actions = {
        "switch": {"label": "Switch to profile…", "params": [
            {"key": "profile", "label": "Profile", "kind": "choice", "api": "list"},
            ALL]},
        "next": {"label": "Next profile", "params": [ALL]},
        "previous": {"label": "Previous profile", "params": [ALL]},
    }
    widgets = {
        "current": {"label": "Profile on this pad", "params": [], "interval": 2,
                    "sample": {"text": "Work", "label": "Profile", "icon": "▦"}},
    }

    def run(self, action, params, ctx):
        # a key switches the pad it's on; other pads keep their own profile
        pad = None if params.get("all") in (True, "true", "1", 1) else ctx.device_id
        if action == "switch":
            lp.switch_now(ctx.app, params.get("profile", ""), pad)
        elif action == "next":
            lp.step_now(ctx.app, 1, pad)
        elif action == "previous":
            lp.step_now(ctx.app, -1, pad)
        else:
            raise ValueError(f"unknown profiles action {action!r}")

    def widget(self, name, params, ctx):
        if name != "current":
            raise ValueError(f"profiles: unknown widget {name!r}")
        return {"text": lp.active(ctx.app.store.get())["name"], "label": "Profile", "icon": "▦"}

    def api(self, name, payload, ctx):
        if name == "list":
            return [{"value": p["id"], "label": p["name"]} for p in lp.summary(ctx.app.store.get())]
        raise ValueError(f"profiles: unknown api call {name!r}")


PLUGIN = Profiles()
