"""Live key: your next calendar event, from a calendar's private iCal (.ics) address. No sign-in or OAuth needed.

Google Calendar: Settings -> your calendar -> Integrate calendar -> "Secret address in iCal format".
Outlook.com: Settings -> Calendar -> Shared calendars -> Publish a calendar -> ICS link. iCloud: share as public calendar.

Handles all-day events, time zones (TZID), and repeating events (RRULE: daily / weekly / monthly / yearly with INTERVAL,
BYDAY, COUNT, UNTIL), skipped days (EXDATE) and moved single occurrences (RECURRENCE-ID).
"""
import datetime as dt
import re, threading, time, urllib.request, webbrowser

from .base import Plugin

TIMEOUT = 10
CACHE_S = 300          # fetch each calendar at most every 5 minutes
SOON_MIN = 10          # the key turns orange this many minutes before an event
MAX_SCAN = 1500        # occurrences looked at per repeating event (keeps a bad RRULE from running forever)
DAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def _unfold(text):
    return re.sub(r"\r?\n[ \t]", "", text).splitlines()


def _unescape(v):
    return v.replace("\\n", " ").replace("\\N", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\").strip()


def _zone(tzid):
    if not tzid:
        return None
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(tzid.strip('"'))
    except Exception:   # unknown zone or no time zone data: treat it as local time
        return None


def parse_time(value, params):
    """(aware or naive-local datetime, all_day). Naive results are local time."""
    value = value.strip()
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
        d = dt.datetime.strptime(value[:8], "%Y%m%d")
        return d, True
    utc = value.endswith("Z")
    d = dt.datetime.strptime(value.rstrip("Z")[:15], "%Y%m%dT%H%M%S")
    if utc:
        return d.replace(tzinfo=dt.timezone.utc).astimezone().replace(tzinfo=None), False
    z = _zone(params.get("TZID"))
    if z is not None:
        return d.replace(tzinfo=z).astimezone().replace(tzinfo=None), False
    return d, False


def parse_ics(text):
    """[{uid, summary, location, start, end, all_day, rrule, exdates, recurrence_id}] (times are naive local)."""
    events, cur = [], None
    for line in _unfold(text):
        if line == "BEGIN:VEVENT":
            cur = {"exdates": set(), "rrule": None, "recurrence_id": None, "summary": "", "location": "", "end": None}
            continue
        if line == "END:VEVENT":
            if cur and cur.get("start"):
                if cur["end"] is None:
                    cur["end"] = cur["start"] + (dt.timedelta(days=1) if cur["all_day"] else dt.timedelta(0))
                if cur.get("status") != "CANCELLED":
                    events.append(cur)
            cur = None
            continue
        if cur is None or ":" not in line:
            continue
        head, value = line.split(":", 1)
        name, *ps = head.split(";")
        params = dict(p.split("=", 1) for p in ps if "=" in p)
        name = name.upper()
        try:
            if name == "DTSTART":
                cur["start"], cur["all_day"] = parse_time(value, params)
            elif name == "DTEND":
                cur["end"], _ = parse_time(value, params)
            elif name == "DURATION":
                cur["duration"] = value
            elif name == "SUMMARY":
                cur["summary"] = _unescape(value)
            elif name == "LOCATION":
                cur["location"] = _unescape(value)
            elif name == "UID":
                cur["uid"] = value.strip()
            elif name == "STATUS":
                cur["status"] = value.strip().upper()
            elif name == "RRULE":
                cur["rrule"] = dict(p.split("=", 1) for p in value.split(";") if "=" in p)
            elif name == "EXDATE":
                for v in value.split(","):
                    cur["exdates"].add(parse_time(v, params)[0])
            elif name == "RECURRENCE-ID":
                cur["recurrence_id"] = parse_time(value, params)[0]
        except ValueError:
            continue
    for e in events:
        if e.get("duration") and e["end"] == e["start"]:
            e["end"] = e["start"] + _duration(e["duration"])
    # a moved or changed single occurrence replaces that occurrence of the repeating event
    moved = {}
    for e in events:
        if e["recurrence_id"] is not None:
            moved.setdefault(e.get("uid"), set()).add(e["recurrence_id"])
    for e in events:
        if e["rrule"] and e.get("uid") in moved:
            e["exdates"] |= moved[e["uid"]]
    return events


def _duration(v):
    m = re.fullmatch(r"([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", v.strip())
    if not m:
        return dt.timedelta(0)
    w, d, h, mi, s = (int(x or 0) for x in m.groups()[1:])
    return dt.timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)


def _add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    try:
        return d.replace(year=d.year + y, month=m + 1)
    except ValueError:   # the 31st in a shorter month: that month has no occurrence
        return None


def occurrences(e, after):
    """Yield (start, end) of an event's occurrences that end after `after`, in order."""
    length = e["end"] - e["start"]
    rule = e["rrule"]
    if not rule:
        if e["end"] > after or (length == dt.timedelta(0) and e["start"] >= after):
            yield e["start"], e["end"]
        return
    freq = rule.get("FREQ", "").upper()
    interval = max(1, int(rule.get("INTERVAL", "1") or 1))
    count = int(rule["COUNT"]) if rule.get("COUNT", "").isdigit() else None
    until = None
    if rule.get("UNTIL"):
        try:
            until = parse_time(rule["UNTIL"], {})[0]
            if len(rule["UNTIL"]) == 8:
                until += dt.timedelta(days=1)
        except ValueError:
            pass
    byday = [d[-2:] for d in rule.get("BYDAY", "").split(",") if d[-2:] in DAYS]
    start = e["start"]
    n = 0
    candidates = _candidates(start, freq, interval, byday)
    for i, s in enumerate(candidates):
        if i > MAX_SCAN or s is None and freq not in ("MONTHLY", "YEARLY"):
            return
        if s is None:
            continue
        if until is not None and s > until:
            return
        n += 1
        if count is not None and n > count:
            return
        if s in e["exdates"]:
            continue
        if s + length > after or (length == dt.timedelta(0) and s >= after):
            yield s, s + length


def _candidates(start, freq, interval, byday):
    if freq == "DAILY":
        k = 0
        while True:
            yield start + dt.timedelta(days=k * interval)
            k += 1
    elif freq == "WEEKLY":
        days = sorted({DAYS.index(d) for d in byday}) or [start.weekday()]
        week0 = start - dt.timedelta(days=start.weekday())
        k = 0
        while True:
            for wd in days:
                s = week0 + dt.timedelta(weeks=k * interval, days=wd)
                if s >= start:
                    yield s
            k += 1
    elif freq == "MONTHLY":
        k = 0
        while True:
            yield _add_months(start, k * interval)
            k += 1
    elif freq == "YEARLY":
        k = 0
        while True:
            yield _add_months(start, 12 * k * interval)
            k += 1
    else:   # a rule we don't know: just the first one
        yield start
        return


def next_events(events, now, limit=3):
    """The next `limit` (start, end, event) that haven't ended, soonest first; events on now come first."""
    out = []
    for e in events:
        for s, en in occurrences(e, now):
            out.append((s, en, e))
            break
    out.sort(key=lambda x: (x[0], x[2]["summary"]))
    return out[:limit]


def when(start, all_day, now):
    """Short text for when an event starts: "now", "in 25m", "14:30", "Tue 09:00", "All day"."""
    if start <= now:
        return "All day" if all_day else "Now"
    mins = (start - now).total_seconds() / 60
    if not all_day and mins < 60:
        return f"in {max(1, int(mins + 0.999))}m"
    if start.date() == now.date():
        return "All day" if all_day else start.strftime("%H:%M")
    if start.date() == now.date() + dt.timedelta(days=1):
        return "Tomorrow" if all_day else "Tmrw " + start.strftime("%H:%M")
    if (start.date() - now.date()).days < 7:
        return start.strftime("%a") + ("" if all_day else start.strftime(" %H:%M"))
    return start.strftime("%d %b")


class Calendar(Plugin):
    id = "calendar"
    name = "Calendar"
    description = "Your next event on a key, from your calendar's private iCal (.ics) address. Works with Google, Outlook and iCloud."
    settings = [
        {"key": "ics_url", "label": "Calendar address (.ics)", "secret": True,
         "placeholder": "https://calendar.google.com/calendar/ical/…/basic.ics",
         "help": "Google: Settings → your calendar → Integrate calendar → Secret address in iCal format."},
        {"key": "ics_url_2", "label": "Second calendar (optional)", "secret": True},
        {"key": "skip_all_day", "label": "Skip all-day events (yes / no)", "placeholder": "no"},
        {"key": "open_url", "label": "Open this when the key is pressed (optional)",
         "placeholder": "https://calendar.google.com"},
    ]
    buttons = [{"id": "test", "label": "Test", "api": "test"}]
    actions = {
        "open": {"label": "Open my calendar", "params": []},
        "refresh": {"label": "Check the calendar again now", "params": []},
    }
    widgets = {
        "next": {"label": "Next event", "interval": 30, "params": [
            {"key": "which", "label": "Show", "kind": "select", "default": "1", "options": [
                {"value": "1", "label": "The next event"}, {"value": "2", "label": "The one after"},
                {"value": "3", "label": "The third one"}]}],
                 "sample": {"text": "14:30", "label": "Team call", "icon": "theme:calendar"}},
    }

    def __init__(self):
        self._cache, self._lock = {}, threading.Lock()

    def _urls(self, settings):
        urls = [str(settings.get(k) or "").strip() for k in ("ics_url", "ics_url_2")]
        urls = [u.replace("webcal://", "https://", 1) for u in urls if u]
        if not urls:
            raise ValueError("Add your calendar's .ics address in Plugins → Calendar.")
        for u in urls:
            if not u.lower().startswith(("https://", "http://")):
                raise ValueError("The calendar address must start with https:// (or webcal://).")
        return urls

    def _fetch(self, url, force=False):
        with self._lock:
            got = self._cache.get(url)
            if got and not force and time.monotonic() - got[0] < CACHE_S:
                return got[1]
        req = urllib.request.Request(url, headers={"User-Agent": "vsdpad"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            text = r.read(8_000_000).decode("utf-8", "replace")
        if "BEGIN:VCALENDAR" not in text:
            raise ValueError("That address didn't return a calendar (.ics).")
        events = parse_ics(text)
        with self._lock:
            self._cache[url] = (time.monotonic(), events)
        return events

    def upcoming(self, settings, now=None, force=False):
        now = now or dt.datetime.now()
        events = [e for u in self._urls(settings) for e in self._fetch(u, force)]
        if str(settings.get("skip_all_day", "")).strip().lower() in ("yes", "y", "true", "1"):
            events = [e for e in events if not e["all_day"]]
        return next_events(events, now)

    def run(self, action, params, ctx):
        if action == "open":
            webbrowser.open(str(ctx.settings.get("open_url") or "").strip() or "https://calendar.google.com")
        elif action == "refresh":
            self.upcoming(ctx.settings, force=True)
            ctx.app.live.poke(self.id)
        else:
            raise ValueError(f"unknown calendar action {action!r}")

    def widget(self, name, params, ctx):
        if name != "next":
            return super().widget(name, params, ctx)
        now = dt.datetime.now()
        which = max(1, min(3, int(params.get("which") or 1)))
        items = self.upcoming(ctx.settings, now)
        if len(items) < which:
            return {"text": "Free", "label": "No events", "icon": "theme:calendar-check", "color": [91, 214, 138]}
        start, end, e = items[which - 1]
        soon = start > now and (start - now).total_seconds() < SOON_MIN * 60
        on_now = start <= now < end
        color = [255, 170, 40] if soon else [91, 214, 138] if on_now else [120, 170, 255]
        out = {"text": when(start, e["all_day"], now), "label": e["summary"] or "(no title)", "icon": "theme:calendar",
               "color": color}
        if on_now and not e["all_day"] and end > start:
            out["progress"] = (now - start).total_seconds() / (end - start).total_seconds()
        return out

    def api(self, name, payload, ctx):
        if name == "test":
            try:
                items = self.upcoming(ctx.settings, force=True)
            except Exception as e:
                return {"ok": False, "message": str(e)}
            if not items:
                return {"ok": True, "message": "Connected. No upcoming events found."}
            s, _, e = items[0]
            return {"ok": True, "message": f"Connected. Next: {e['summary'] or '(no title)'} — {s:%a %d %b %H:%M}"}
        return super().api(name, payload, ctx)


PLUGIN = Calendar()
