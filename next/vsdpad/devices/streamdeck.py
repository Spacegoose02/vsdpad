"""Elgato Stream Deck: the second-generation protocol (Original v2, MK.2, XL, XL v2, Neo, and the keys of the Plus)
and the older first-generation protocol the Stream Deck Mini still uses (see StreamDeckMini below).

Written from the public protocol (as used by python-elgato-streamdeck); talks to the device with the same
`hid` package as the M18 driver, so no extra install is needed. NOT yet tested on real hardware.

- Images: JPEG, sent as 1024-byte output reports: [0x02, 0x07, key, last, len_lo, len_hi, page_lo, page_hi] + up to 1016 bytes.
- Brightness: feature report [0x03, 0x08, percent]; reset: [0x03, 0x02] (both padded to 32 bytes).
- Input report: [0x01, kind, count_lo, count_hi, state0, state1, ...]; kind 0 = keys. Key indexes are 0-based,
  left to right, top to bottom.
- The Original v2 / MK.2 / XL / Neo show images rotated 180 degrees, so we pre-rotate. The Plus does not.

Stream Deck + extras (same source):
- Input report kind 3 = dials: byte 4 is 0 (push: bytes 5-8 are each dial's down flag) or 1 (turn: bytes 5-8 are
  signed ticks, + = clockwise). Kind 2 = touch strip: byte 4 is 1 short tap / 2 long press / 3 swipe, x at 6-7,
  y at 8-9 (little-endian), swipe end x at 10-11.
- Touch strip (800 x 100 JPEG, not rotated): reports [0x02, 0x0C, x, x, y, y, w, w, h, h, last, page, page, len, len, 0]
  + up to 1008 bytes.
- Dials and strip become plain buttons (see PLUS_*) so they get actions like the M18's round buttons.
"""
import io, time

from PIL import Image

from .base import Device, DeviceInfo

VID = 0x0FD9
# pid: (model, cols, rows, key_px, flip, extra plain buttons)
MODELS = {
    0x006D: ("Stream Deck", 5, 3, 72, True, 0),
    0x0080: ("Stream Deck MK.2", 5, 3, 72, True, 0),
    0x00A5: ("Stream Deck MK.2", 5, 3, 72, True, 0),
    0x00B9: ("Stream Deck MK.2", 5, 3, 72, True, 0),
    0x006C: ("Stream Deck XL", 8, 4, 96, True, 0),
    0x008F: ("Stream Deck XL", 8, 4, 96, True, 0),
    0x009A: ("Stream Deck Neo", 4, 2, 96, True, 2),
    0x0084: ("Stream Deck +", 4, 2, 120, False, 0),
}
PLUS_PID = 0x0084
# The Mini (6 keys, 3x2, 80 px) speaks the first-generation protocol. pid: (model, cols, rows, key_px)
MINI_MODELS = {
    0x0063: ("Stream Deck Mini", 3, 2, 80),
    0x0090: ("Stream Deck Mini", 3, 2, 80),   # Mini MK.2
    0x00B3: ("Stream Deck Mini", 3, 2, 80),   # later Mini revision
}
# Stream Deck + dials and touch strip as plain buttons (ids above its 8 keys)
PLUS_DIALS = 4
PLUS_PUSH, PLUS_LEFT, PLUS_RIGHT, PLUS_TOUCH = 9, 13, 17, 21      # + dial index 0-3
PLUS_SWIPE_LEFT, PLUS_SWIPE_RIGHT = 25, 26
PLUS_STRIP = (800, 100)
PLUS_MAX_TICKS = 5      # a fast spin runs the turn action at most this many times per report
SWIPE_MIN_PX = 60


def plus_buttons():
    names = {}
    for i in range(PLUS_DIALS):
        n = i + 1
        names[PLUS_LEFT + i] = f"Dial {n}: turn left"
        names[PLUS_RIGHT + i] = f"Dial {n}: turn right"
        names[PLUS_PUSH + i] = f"Dial {n}: press"
        names[PLUS_TOUCH + i] = f"Strip {n}: tap"
    names[PLUS_SWIPE_LEFT] = "Strip: swipe left"
    names[PLUS_SWIPE_RIGHT] = "Strip: swipe right"
    order = [b for i in range(PLUS_DIALS) for b in (PLUS_LEFT + i, PLUS_PUSH + i, PLUS_RIGHT + i)]
    order += [PLUS_TOUCH + i for i in range(PLUS_DIALS)] + [PLUS_SWIPE_LEFT, PLUS_SWIPE_RIGHT]
    return order, names


UNSUPPORTED = {0x0060: "Stream Deck (first generation)", 0x0086: "Stream Deck Pedal"}


def info_for(entry):
    """DeviceInfo for one hid.enumerate() entry, or None if not a supported Stream Deck."""
    pid = entry.get("product_id")
    if pid in MINI_MODELS:
        name, cols, rows, px = MINI_MODELS[pid]
        extra = 0
    elif pid in MODELS:
        name, cols, rows, px, _flip, extra = MODELS[pid]
    else:
        return None
    serial = (entry.get("serial_number") or "").strip() or entry.get("path", b"").hex()[-12:]
    keys = cols * rows
    buttons, names, strip = [keys + 1 + i for i in range(extra)], {}, ()
    if pid == PLUS_PID:
        buttons, names = plus_buttons()
        strip = PLUS_STRIP
    return DeviceInfo(id="sd-" + "".join(c for c in serial if c.isalnum())[:24], kind="streamdeck", model=name,
                      cols=cols, rows=rows, key_px=px, buttons=buttons, path=entry.get("path", b""),
                      product_id=entry.get("product_id"), button_names=names, strip=strip)


def encode(img, px, flip):
    img = img.convert("RGB")
    if img.size != (px, px):
        img = img.resize((px, px), Image.LANCZOS)
    if flip:
        img = img.transpose(Image.ROTATE_180)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=94)
    return buf.getvalue()


def image_reports(key_index, jpeg, report_len=1024):
    """Split a JPEG into the device's image reports."""
    body = report_len - 8
    out, page, pos = [], 0, 0
    while True:
        chunk = jpeg[pos:pos + body]
        pos += len(chunk)
        last = 1 if pos >= len(jpeg) else 0
        hdr = bytes([0x02, 0x07, key_index, last, len(chunk) & 0xFF, len(chunk) >> 8, page & 0xFF, page >> 8])
        out.append((hdr + chunk).ljust(report_len, b"\x00"))
        page += 1
        if last:
            return out


def strip_reports(jpeg, x, y, w, h, report_len=1024):
    """Split a JPEG for the Stream Deck + touch strip into its image reports."""
    body = report_len - 16
    out, page, pos = [], 0, 0
    while True:
        chunk = jpeg[pos:pos + body]
        pos += len(chunk)
        last = 1 if pos >= len(jpeg) else 0
        hdr = bytes([0x02, 0x0C, x & 0xFF, x >> 8, y & 0xFF, y >> 8, w & 0xFF, w >> 8, h & 0xFF, h >> 8,
                     last, page & 0xFF, page >> 8, len(chunk) & 0xFF, len(chunk) >> 8, 0])
        out.append((hdr + chunk).ljust(report_len, b"\x00"))
        page += 1
        if last:
            return out


def plus_events(report, dial_down):
    """Button events for a Stream Deck + dial or touch strip report (keys are handled by parse_states).
    dial_down is the list of dials held down (updated in place). Returns None if it isn't such a report."""
    if not report or len(report) < 5 or report[0] != 0x01 or report[1] not in (0x02, 0x03):
        return None
    out = []
    if report[1] == 0x03:
        vals = list(report[5:5 + PLUS_DIALS]) + [0] * PLUS_DIALS
        for i in range(PLUS_DIALS):
            v = vals[i]
            if report[4] == 0x00:            # push
                down = bool(v)
                if down != dial_down[i]:
                    dial_down[i] = down
                    out.append((PLUS_PUSH + i, down))
            elif report[4] == 0x01 and v:    # turn: signed ticks
                ticks = v - 256 if v > 127 else v
                bid = PLUS_RIGHT + i if ticks > 0 else PLUS_LEFT + i
                for _ in range(min(abs(ticks), PLUS_MAX_TICKS)):
                    out += [(bid, True), (bid, False)]
        return out
    if len(report) < 10:
        return out
    kind, x = report[4], report[6] | report[7] << 8
    if kind in (1, 2):                       # tap / long press: the quarter of the strip under the finger
        i = max(0, min(PLUS_DIALS - 1, x * PLUS_DIALS // PLUS_STRIP[0]))
        out += [(PLUS_TOUCH + i, True), (PLUS_TOUCH + i, False)]
    elif kind == 3 and len(report) >= 12:    # swipe
        dx = (report[10] | report[11] << 8) - x
        if abs(dx) >= SWIPE_MIN_PX:
            bid = PLUS_SWIPE_RIGHT if dx > 0 else PLUS_SWIPE_LEFT
            out += [(bid, True), (bid, False)]
    return out


def parse_states(report, n):
    """Key-down flags from an input report, or None if it is not a key report."""
    if not report or len(report) < 4 or report[0] != 0x01 or report[1] != 0x00:
        return None
    states = list(report[4:4 + n])
    return [bool(s) for s in states] + [False] * (n - len(states))


class StreamDeck(Device):
    def __init__(self, info, hid_module=None):
        super().__init__(info)
        self._hid = hid_module
        self.d = None
        self.flip = MODELS[info.product_id][4]
        self.plus = info.product_id == PLUS_PID
        self.n = info.key_count + (0 if self.plus else len(info.buttons))
        self._state = [False] * self.n
        self._dials = [False] * PLUS_DIALS

    def open(self):
        hid = self._hid
        if hid is None:
            import hid
        self.d = hid.device()
        self.d.open_path(self.info.path)
        self.d.set_nonblocking(1)

    def close(self):
        try:
            if self.d:
                self.d.close()
        except Exception:
            pass
        self.d = None

    def _feature(self, *payload):
        self.d.send_feature_report(bytes(payload).ljust(32, b"\x00"))

    def set_brightness(self, pct):
        self._feature(0x03, 0x08, max(0, min(100, int(pct))))

    def clear(self):
        self._feature(0x03, 0x02)

    def _encode(self, img):
        return encode(img, self.info.key_px, self.flip)

    def set_key(self, slot, img):
        for rep in image_reports(slot - 1, self.encoded(img)):
            if self.d.write(rep) < 0:
                raise OSError("write failed")

    def set_strip(self, img):
        if not self.plus:
            return
        w, h = PLUS_STRIP
        img = img.convert("RGB")
        if img.size != (w, h):
            img = img.resize((w, h), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=90)
        for rep in strip_reports(buf.getvalue(), 0, 0, w, h):
            if self.d.write(rep) < 0:
                raise OSError("write failed")

    def read_events(self):
        out = []
        for _ in range(16):
            r = self.d.read(512)
            if not r:
                break
            if self.plus:
                ev = plus_events(r, self._dials)
                if ev is not None:
                    out += ev
                    continue
            st = parse_states(r, self.n)
            if st is None:
                continue
            for i, (old, new) in enumerate(zip(self._state, st)):
                if old != new:
                    out.append((i + 1, new))
            self._state = st
        if not out:
            time.sleep(0.004)
        return out


# ---- Stream Deck Mini (first-generation protocol) -------------------------------------------------------------------
# From the public protocol (as used by python-elgato-streamdeck's StreamDeckMini). NOT yet tested on real hardware.
# - Images: 80x80 BMP (24-bit, bottom-up), rotated 90 degrees and flipped top-to-bottom before encoding. Sent as
#   1024-byte output reports: [0x02, 0x01, page, 0x00, last, key + 1, 0 x 10] + up to 1008 bytes.
# - Brightness: feature report [0x05, 0x55, 0xAA, 0xD1, 0x01, percent]; reset: [0x0B, 0x63] (both padded to 17 bytes).
# - Input report: [0x01, state0 .. state5]; keys are 0-based, left to right, top to bottom.
MINI_REPORT_LEN = 1024
MINI_HEADER_LEN = 16


def mini_encode(img, px=80):
    img = img.convert("RGB")
    if img.size != (px, px):
        img = img.resize((px, px), Image.LANCZOS)
    img = img.rotate(90).transpose(Image.FLIP_TOP_BOTTOM)
    buf = io.BytesIO()
    img.save(buf, "BMP")
    return buf.getvalue()


def mini_image_reports(key_index, bmp, report_len=MINI_REPORT_LEN):
    """Split a BMP into the Mini's image reports (pages count from 0, key numbers from 1)."""
    body = report_len - MINI_HEADER_LEN
    out, page, pos = [], 0, 0
    while pos < len(bmp):
        chunk = bmp[pos:pos + body]
        pos += len(chunk)
        last = 1 if pos >= len(bmp) else 0
        hdr = bytes([0x02, 0x01, page & 0xFF, 0x00, last, key_index + 1]).ljust(MINI_HEADER_LEN, b"\x00")
        out.append((hdr + chunk).ljust(report_len, b"\x00"))
        page += 1
    return out


def mini_parse_states(report, n):
    """Key-down flags from a Mini input report, or None if it is not a key report."""
    if not report or len(report) < 2 or report[0] != 0x01:
        return None
    states = list(report[1:1 + n])
    return [bool(s) for s in states] + [False] * (n - len(states))


class StreamDeckMini(StreamDeck):
    def __init__(self, info, hid_module=None):
        Device.__init__(self, info)
        self._hid = hid_module
        self.d = None
        self.n = info.key_count
        self._state = [False] * self.n

    def _feature(self, *payload):
        self.d.send_feature_report(bytes(payload).ljust(17, b"\x00"))

    def set_brightness(self, pct):
        self._feature(0x05, 0x55, 0xAA, 0xD1, 0x01, max(0, min(100, int(pct))))

    def clear(self):
        self._feature(0x0B, 0x63)

    def _encode(self, img):
        return mini_encode(img, self.info.key_px)

    def set_key(self, slot, img):
        for rep in mini_image_reports(slot - 1, self.encoded(img)):
            if self.d.write(rep) < 0:
                raise OSError("write failed")

    def read_events(self):
        out = []
        for _ in range(16):
            r = self.d.read(64)
            if not r:
                break
            st = mini_parse_states(r, self.n)
            if st is None:
                continue
            for i, (old, new) in enumerate(zip(self._state, st)):
                if old != new:
                    out.append((i + 1, new))
            self._state = st
        if not out:
            time.sleep(0.004)
        return out
