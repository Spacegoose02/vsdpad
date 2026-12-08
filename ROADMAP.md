# Roadmap

VSD Pad 2 lives in `next/` (see `next/HANDOFF.md`). Releases come from the `revamp-v2` branch: every push there builds
the installer and publishes an update that installed copies pick up by themselves.
Sizes: **S** = under a day, **M** = a few days, **L** = a week or more.

## Done

- **2.0**: rewrite with Stream Deck support (Original v2, MK.2, XL, Neo, Mini, the + keys), live keys, hold / double-press,
  multi-step keys and macros, undo and history, app-based page switching, Steam folder, pictures and animated GIFs,
  dim when idle, DPAPI-encrypted secrets.
- **Looks**: 28 themes in categories, per-page themes, a photo across a page, day/night brightness and theme, icon packs
  (outline, filled, bold, duotone, neon, pixel, My apps) with a searchable picker and zip import.
- **Plugins**: Home Assistant (instant updates over its websocket), Hue, Wavelength, SUB/WAVE, OBS, Windows Now playing,
  notifications, stats, weather, timers, CPU/RAM, the raccoon mascot.
- **Everyday use**: profiles (by key, phone, or schedule; each pad its own), phone/tablet remote, sharing packs,
  Start with Windows, one-click installer, auto-update.
- **Server**: runs on Unraid/Docker; any number of PCs follow it, and it hands them app updates.
- **2.1 polish** (this round):
  - Page flips about 30x faster: the next/previous pages and folders are drawn and encoded ahead of time.
  - The live-key loop sleeps until something is due instead of waking 5 times a second.
  - Tray menu: switch page, profile, brightness and theme; *Pads off* until any key is pressed.
  - Settings page: fits phones and narrow windows; Save glows and the tab title shows ● while edits aren't saved.
  - **Stream Deck +**: dials (turn left / press / turn right), touch-strip taps and swipes as buttons; the strip shows
    each dial's icon, label and live value. New pads start with Volume, Pages, Brightness and Music dials.
  - **Ready-made pages**: Streaming (with your OBS scenes), Music, Smart home (your HA / Hue lights), Desk, Discord.
  - **Discord** mute / deafen keys with the real state (your own Discord app, one Connect click).
  - **Calendar**: next event from a private .ics address (Google, Outlook, iCloud), with repeats and time zones.
  - Safety net: browser tests for the settings page and the full check suite on Linux run on every push.

## Next

1. **Try the 2.1 hardware bits (S).** The Stream Deck + dial and touch-strip protocol is written from the public
   protocol and tested with pretend pads only: check dial direction, strip taps per quarter, and the strip picture.
2. **Strip preview in the settings page (S).** Show the Stream Deck + touch strip under the dials, like key previews.
3. **Per-dial live values on the strip (S).** E.g. Wavelength volume or a Home Assistant light's brightness as a bar,
   using the dial's press key's live content (works today if you set live content on that key; make it one click).
4. **More ready-made pages (S)**: Gaming (Steam folder, Discord, screenshot), SUB/WAVE DJ page.
5. **User plugin folder + plugin docs (M).** Drop a `.py` into `data/plugins/`; a short guide to the plugin contract.

## Later / maybe

Google Calendar with sign-in (the .ics address covers it without OAuth), Spotify (covered by Windows Now playing),
light mode for the settings page.
