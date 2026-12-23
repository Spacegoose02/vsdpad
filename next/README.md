# VSD Pad 2

The new version of the pad controller. It drives your **VSD M18** and **Elgato Stream Deck** pads (Original v2, MK.2, XL, Neo, Mini,
and the keys of the Stream Deck +), with a settings page in your browser. It lives in this `next` folder and doesn't touch the old app
or its `config.json`, so you can go back at any time.

**[User guide with pictures of every screen](../docs/USER-GUIDE.md)**

## Try it

1. Quit the old app: right-click the VSD Pad icon near the clock → **Quit**. Close VSD Craft and the Elgato Stream Deck app too
   (only one program can use a pad).
2. Open PowerShell and run:
   ```
   cd C:\code\vsdpad\next
   python run.py --gui
   ```
3. The first start copies your current layout (pages, folders, round buttons, theme, Home Assistant and Hue settings) from the old
   `config.json`. The old file is only read, never changed.

To go back to the old app: Quit the new one from its tray icon and start the old one as before (`cd C:\code\vsdpad`, `python app.py --gui`).

## What's new

- **Stream Deck support** next to the M18. Same-size decks can share pages; others (XL, Neo, Mini) get their own, starting as a copy of your main pages fitted to their grid (a 6-key Mini splits a full page over several pages with a Next key). Each pad flips pages on its own.
- **Live keys** that update by themselves: clock, date, weather, CPU and memory, Home Assistant sensors and switches,
  Hue lights in their real colour, countdown timers.
- **Hold and double-press**, and **several steps per key** (e.g. open an app, wait, type some text).
- **Pictures on keys** (upload any picture) and a **Steam games** folder with your cover art.
- **App switching**: show a page while an app is in front (e.g. OBS), then go back.
- **Incoming triggers**: Home Assistant or a script can flash a key, put text on a key or switch page.
- **Undo** and **history**: every save keeps the previous version; download/restore your layout from a file.
- Dims after a while if you want; a press wakes it.
- **Profiles**: whole sets of pages (e.g. Work, Gaming, Streaming). Switch with a key, from your phone, or at set times.
- **Phone or tablet remote**: your phone shows the pad's keys and presses them, over your home Wi-Fi. Off until you switch it on.
- **Sharing packs**: one `.vsdpack` file with a profile's pages plus the pictures, themes and icon packs they use.
- **Ready-made pages**: Keys tab → **✦ Ready-made page** adds a Streaming, Music, Smart home, Desk or Discord page that
  already works (your OBS scenes and Home Assistant / Hue lights are filled in).
- **Stream Deck +**: the dials and touch strip get actions like the M18's round buttons; the strip shows what each dial does.
- **Discord** mute / deafen keys and a **next calendar event** key (Plugins tab has the set-up steps).
- **Tray menu**: right-click the tray icon to switch page, profile, brightness or theme, or turn the pads off until a key is pressed.
- Only keys that change are redrawn (no flicker), pages you're likely to open next are drawn ahead of time, a held key can't keep repeating after the pad drops,
  and the Home Assistant token / Hue key are encrypted for your Windows account.

## Profiles

1. Open the **Profiles** tab, type a name (e.g. *Gaming*), choose *A copy of the one in use* or *Empty pages*, click **+ Add and use**.
2. The **Keys** tab now edits Gaming. Make your keys and click **Save & apply**.
3. To switch from the pad: pick a key, add the step **Profiles → Switch to profile…** (or **Next profile**), Save.
4. To switch at set times: Profiles tab, **+ Add a time**, pick the time, profile and days (and, if you like, one pad), Save.

Each pad shows its own profile: the Mini can show Gaming while the M18 shows Work. Pick one per pad in the **Devices**
tab. A key with **Switch to profile** changes the pad it's on; tick *Every pad* to change them all. **Use on all pads**
in the Profiles tab puts every pad on one profile. The Keys tab edits the profile marked *Editing*; **Edit keys** on
another profile changes that without moving any pad.

Brightness, dimming, day/night and plugin settings are the same in every profile. App switching rules and the theme belong to each profile.

## Phone or tablet remote

1. Settings & backup → **Phone or tablet remote** → tick *Let phones and tablets on my home Wi-Fi use the pad*.
   The first time, Windows asks whether VSD Pad may use the network: tick **Private networks** and click **Allow**.
2. Click **Pair a phone**. Point the phone's camera at the square code (or open the address shown and type the 6 digits).
3. On iPhone: Share → *Add to Home Screen* gives it its own icon. Remove a phone any time in the same panel.

It only works on your home network, each phone needs its own code, and it can press keys but never change settings.

## AI access (Claude and other assistants)

1. Settings & backup → **AI access** → tick *Let AI assistants (like Claude) see and control VSD Pad*.
2. Copy the key it shows (only shown once; **Make a new key** if you lose it).
3. Copy the **Claude Code** command (or the **Claude Desktop** snippet) from the same panel and run or paste it.
4. Ask things like *"show me my main page"*, *"make key 5 open Spotify"* or *"add a Gaming page with Discord mute"*.

The assistant can see your pads and pages, read and change keys, add pages, press keys, switch pages, undo, and look at a
picture of a page or key. It never sees tokens, passwords or plugin settings, and every change it makes is in the history.
It works through MCP at `http://127.0.0.1:8765/mcp` (this PC only), or on your VSD Pad server's address.

## Incoming triggers (Home Assistant, scripts)

Let something else tell your pad what's going on: flash the doorbell key, show the temperature on a key, or switch to
the Lights page when you come home.

1. Settings & backup → **Incoming triggers** → tick *Let Home Assistant or a script flash keys, put text on keys and change pages*.
   On a PC, the first time, Windows asks whether VSD Pad may use the network: tick **Private networks** and click **Allow**.
2. Copy the key it shows (only shown once; **Make a new key** if you lose it), and the address: `http://<this PC>:8791/trigger`,
   or your VSD Pad server's own address (`http://<server>:8765/trigger`), which passes each trigger to the PC with the pad.
3. Copy the **Home Assistant**, **PowerShell** or **curl** example from the same panel. **Flash it** tries a key from there.

Each trigger is a POST with the key (`Authorization: Bearer <key>`) and a JSON body, or a list of up to 20:

```
{"do": "flash", "page": "Home", "key": 3, "seconds": 10, "color": "#ff0000"}     flash a key (0 seconds = until pressed)
{"do": "text",  "page": "Home", "key": 3, "label": "Front door", "value": "21°", "icon": "🔔", "color": "#0078ff", "seconds": 60}
{"do": "clear", "page": "Home", "key": 3}                                         leave out key, or page too, to clear more
{"do": "page",  "page": "Lights", "pad": "Stream Deck"}                           leave out pad for every pad
```

`page` is a page's name or id; `key` is a key number (1 = top left) or a key's label (then `page` can be left out, and
every key with that label is used). Pressing a flashing key stops the flash. Nothing is saved to your layout: text and
flashes go when their time is up, when they're cleared, or when VSD Pad restarts. The trigger key can't read or change
your layout, and web pages can't send triggers.

Home Assistant (`configuration.yaml`), then call `rest_command.vsdpad` from any automation:

```yaml
rest_command:
  vsdpad:
    url: "http://192.168.1.20:8791/trigger"
    method: post
    content_type: application/json
    headers:
      Authorization: "Bearer vsdpad-trigger-..."
    payload: '{{ command | to_json }}'

# automation action:
- action: rest_command.vsdpad
  data:
    command: {"do": "text", "page": "Home", "key": "Thermostat", "value": "{{ states('sensor.living_room_temperature') }}°"}
```

## Sharing packs

Settings & backup → **Share a pack**: pick the profile, tick any extra themes or icon packs, click **Download pack**.
To bring one in, click **Import a pack**: its pages are added as a new profile, so nothing you have is replaced.
Tokens, keys, addresses and paired phones are never put in a pack.

## Edit from your server (Unraid / Docker)

Settings → **VSD Pad server** → **Find my server**, type its password, **Connect**. This PC then follows the server and you
edit your pads there from any browser. Tick *Send this PC's layout to the server* on the first PC. **Disconnect** makes this
PC stand on its own again. Setting up the server on Unraid: `docker/README.md` at the top of the repo.

## Updates

The installed VSD Pad keeps itself up to date. Every change published on GitHub becomes a new build, and the app checks
every 6 hours. When the pad hasn't been used for 10 minutes it downloads the new build, checks it, quits, and the
installer updates it and starts it again (a small progress window shows for a few seconds). Your layout is never touched.

- **Linked to your VSD Pad server** (Unraid): nothing to set up. The PC gets updates from the server, which gets them from GitHub.
  Give the server a read-only GitHub token once (`VSDPAD_GITHUB_TOKEN`, see `docker/README.md`).
- **No server**: Plugins → **Updates** → paste a read-only GitHub token (the help text says how to make one).
- **Check for updates** / **Update now** are in Plugins → Updates, and can also be keys. *Install updates by themselves: no* only checks.

## "Windows protected your PC" or "virus detected"

VSD Pad isn't signed with a paid certificate yet, and it's made with PyInstaller, whose files antivirus programs often
mistake for malware. It's a false alarm. Builds from now on compile their own launcher and carry version details, which
avoids most of these, and updates no longer start the installer through a hidden command window.

If Windows Security still stops it:

1. Open **Windows Security** → **Virus & threat protection** → **Protection history**, click the VSD Pad entry, and note
   the threat name and file. Choose **Actions → Allow on device** (or **Restore** if it was quarantined).
2. Tell Microsoft it's a false alarm: https://www.microsoft.com/en-us/wdsi/filesubmission → *Home customer* → upload the flagged file, choose *Incorrectly detected as malware*. They usually clear it within a few days,
   for everyone.
3. Only if it keeps coming back: Virus & threat protection → Manage settings → **Exclusions** → add the folder
   `%LOCALAPPDATA%\Programs\VSD Pad`.

A **SmartScreen** "Windows protected your PC" box on the setup file: click **More info → Run anyway**.

The lasting fix is code signing. The GitHub build signs the app and installer by itself once a certificate is added as the
`WINDOWS_SIGN_PFX` (base64 of the .pfx) and `WINDOWS_SIGN_PASSWORD` secrets.

## Files

Everything you make is in `next\data\`: `config.json` (layout), `history\` (earlier versions), `images\` (your pictures),
`vsdpad.log` (what happened, with times), `remote.json` (paired phones, stored as fingerprints only). It's not in git because it holds your tokens.

## For developers

`python tests\run_all.py` runs every check (no pad needed). `python run.py --simulate m18,xl --no-tray --data %TEMP%\vsdpad-try`
runs the whole app with pretend pads, even while the real app is running. See `HANDOFF.md`.
