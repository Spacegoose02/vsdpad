"""Device contract. A device is any control surface: a grid of LCD keys plus optional plain buttons.

Slots are 1-based, left to right, top to bottom (slot 1 = top-left key). Plain buttons (the M18's round
buttons, the Neo's touch points) have ids above the key count and no screen.
"""
import collections, threading
from dataclasses import dataclass, field

ENCODE_CACHE = 160   # encoded key images kept per device (a few pages' worth), so flipping back is instant


@dataclass
class DeviceInfo:
    id: str            # stable id used in the config, e.g. "m18" or "sd-CL12K1A01234"
    kind: str          # driver name: "m18", "streamdeck", "fake"
    model: str         # human name, e.g. "Stream Deck MK.2"
    cols: int
    rows: int
    key_px: int
    buttons: list = field(default_factory=list)   # ids of plain (screenless) buttons
    path: bytes = b""  # hid path (driver specific)
    product_id: int = 0
    button_names: dict = field(default_factory=dict)  # button id -> name for the settings page ("Dial 1: turn left")
    strip: tuple = ()  # (width, height) of a touch strip screen (Stream Deck +), else ()

    @property
    def key_count(self):
        return self.cols * self.rows


class Device:
    """Base class for drivers. Methods raise OSError when the device goes away."""

    def __init__(self, info):
        self.info = info
        self._enc_cache, self._enc_lock = collections.OrderedDict(), threading.Lock()

    def _encode(self, img):
        """The bytes the device wants for one key image. Drivers that encode override this."""
        return img

    def encoded(self, img, *variant):
        """_encode(img) through a small cache. Rendered images come from the renderer's cache, so the same object
        means the same picture; we keep a reference so its id can't be reused while cached."""
        cache = self._enc_cache
        k = (id(img),) + variant
        with self._enc_lock:
            hit = cache.get(k)
            if hit is not None and hit[0] is img:
                cache.move_to_end(k)
                return hit[1]
        data = self._encode(img)
        with self._enc_lock:
            cache[k] = (img, data)
            while len(cache) > ENCODE_CACHE:
                cache.popitem(last=False)
        return data

    def prepare(self, img):
        """Encode ahead of time (page prefetch), so set_key only has to send."""
        self.encoded(img)

    def open(self): ...
    def close(self): ...
    def set_brightness(self, pct): ...
    def set_key(self, slot, img):
        """img is a square PIL image of any size; the driver scales, rotates and encodes it."""
    def clear(self): ...
    def set_strip(self, img):
        """Show a picture on the touch strip (devices with info.strip only); img is (width, height) of info.strip."""
    def flush(self):
        """Make the images sent since the last flush visible (no-op on devices that show them at once)."""
    def keepalive(self): ...
    def read_events(self):
        """Return a list of (button_id, pressed). Must not block for long (poll)."""
        return []
