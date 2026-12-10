# VSD Pad user guide

VSD Pad runs your **VSD M18** and **Elgato Stream Deck** pads: it draws the keys, runs actions when you press them, and
gives you a settings page in your browser to set it all up. This guide walks through everything you can do, with
pictures of each screen.

**Contents**

1. [Install and start](#1-install-and-start)
2. [The settings page at a glance](#2-the-settings-page-at-a-glance)
3. [Keys and pages](#3-keys-and-pages)
4. [What a key can do](#4-what-a-key-can-do)
5. [Live keys](#5-live-keys)
6. [Ready-made pages](#6-ready-made-pages)
7. [Icons](#7-icons)
8. [Themes](#8-themes)
9. [Your pads (Devices tab)](#9-your-pads-devices-tab)
10. [Stream Deck + dials and touch strip](#10-stream-deck--dials-and-touch-strip)
11. [Profiles](#11-profiles)
12. [App switching](#12-app-switching)
13. [Plugins: connect your apps and devices](#13-plugins-connect-your-apps-and-devices)
14. [Settings, backup and sharing](#14-settings-backup-and-sharing)
15. [Phone or tablet remote](#15-phone-or-tablet-remote)
16. [Run it from your Unraid server](#16-run-it-from-your-unraid-server)
17. [Updates](#17-updates)
18. [The tray icon](#18-the-tray-icon)
19. [When something goes wrong](#19-when-something-goes-wrong)

---

## 1. Install and start

1. Download the newest **VSDPad-Setup-….exe** from the repository's **Releases** page on GitHub.
2. Run it. If Windows shows *Windows protected your PC*, click **More info → Run anyway** (see
   [section 19](#19-when-something-goes-wrong) for why).
3. Leave **Start VSD Pad when I sign in to Windows** ticked. Tick **Put a VSD Pad icon on my desktop** if you want one.
4. Close **VSD Craft** and the **Elgato Stream Deck** app first: only one program can use a pad at a time.

VSD Pad now runs in the background with an icon near the clock. **Double-click the icon** (or right-click → **Open
settings**) to open the settings page. It is also at <http://127.0.0.1:8765> in any browser on this PC.

On the very first start it copies your layout from the version you ran before, if it finds one: the Python VSD Pad 2
(`C:\code\vsdpad\next\data`) or the old 1.x app (`C:\code\vsdpad\config.json`). Those files are only read, never changed.

> **Running from the code instead?** `cd C:\code\vsdpad\next` then `python run.py --gui`. Same app, same settings page.

## 2. The settings page at a glance

![The Keys tab](images/keys-tab.png)

- **Top bar:** each connected pad and the page it is showing (green means connected). The first chip shows which profile
  you are editing.
- **Save & apply** sends your changes to the pads. It glows, and the browser tab shows ●, while you have unsaved changes.
- **Undo save** puts back the layout from before your last save.
- **Tabs:** Keys, Devices, Profiles, App switching, Plugins, Themes, and Settings & backup. Each has its own section below.

The page also works on a phone or a narrow window.

## 3. Keys and pages

On the **Keys** tab:

- **Pages for:** pick which pad's pages you are editing (pads of the same size can share pages).
- **Page tabs** (*1. Main*, *2. Lights*…): click one to edit it. The green dot is the page the pad shows first.
  - **+ Page** adds a page, **+ Folder** adds a folder (a page that opens from a key and has a *Back* key).
  - **✦ Ready-made page** adds a whole page that already works ([section 6](#6-ready-made-pages)).
  - Under the page name: **Folder**, **Show on pad** (jump the pad to this page), ◀ ▶ to move the page, **Duplicate**, **Delete**.
  - **Theme for this page** lets one page use a different theme. **Photo across keys** spreads one picture over the whole page.
- **The key grid** is a live preview of the pad:
  - **Click** a key to edit it on the right.
  - **Double-click** a key to try it (it runs, just like pressing it on the pad).
  - **Drag** a key onto another to swap them.
- **Buttons** under the grid are the M18's three round buttons (or the Stream Deck + dials). They are the same on every page.

Press **Save & apply** when you are done.

## 4. What a key can do

<img src="images/key-editor.png" alt="The key editor" width="380" align="right">

Click a key and the editor opens on the right:

- **Label**: the text at the bottom of the key.
- **Icon**: click a quick symbol, type an emoji or a short text, or click **Choose icon…** for the icon packs
  ([section 7](#7-icons)). **Colour** sets the outline and icon colour.
- **Add a picture**: any picture fills the key, with the label on top. Animated GIFs play on the pad.
- **Live content**: makes the key update by itself ([section 5](#5-live-keys)).
- **When pressed**: one or more steps that run in order.
  - **Plugin** picks the area (System, Pages & pad, Home Assistant, Hue, OBS…), **Action** picks what to do.
  - **+ Action** adds another step, **+ Wait** pauses, **+ Loop** repeats steps.
  - **● Record** records what you type and click, as a macro.
  - Example: *open Notepad → wait 1 second → type some text*.
- **When held (half a second)** and **When double-pressed**: different actions for a long press or a double press.
- **Repeat while held** keeps repeating while you hold the key, which is good for volume. Hold and double-press are
  switched off for that key while it is on.
- **Try it** runs the key now. **Copy / Paste** copies a key to another spot. **Make a folder** turns the key into a folder
  button with its own page. **Clear** empties the key.

Some handy actions:

| Plugin | Actions |
|---|---|
| System | media and volume keys, keyboard shortcuts, type text, open an app, open a link, call a webhook |
| Pages & pad | next / previous page, go to a page, home, open a folder, back, brightness |
| Profiles | switch to a profile, next profile |
| Mouse & keys | clicks, moves, scrolling, keys held down across steps (for macros) |
| Steam games | launch a game, or **Add a Games folder** with all your games and their cover art |

<br clear="right">

## 5. Live keys

![Live keys on the Desk page](images/live-keys.png)

Pick something under **Live content** and the key keeps itself up to date: the **time** and **date**, a **countdown timer**,
**CPU** and **RAM**, the **weather**, your **next calendar event**, Home Assistant sensors and switches, Hue lights in their real
colour, what's **playing** on the PC, OBS recording/streaming state, Discord mute, unread email, Steam and Twitch stats,
and the **raccoon** mascot.

The raccoon reacts to what you're doing: listening when music plays, a LIVE badge when you stream or record, asleep at night,
and happy when you pet it (press it).

<img src="images/raccoon-music.gif" alt="The raccoon key while music plays" width="120"> <img src="images/raccoon-moods.png" alt="The raccoon's moods" width="560">

## 6. Ready-made pages

<img src="images/ready-made-pages.png" alt="Ready-made pages" width="620">

**Keys** tab → **✦ Ready-made page** adds a full page that works straight away:

- **Streaming**: go live, record, mic, your OBS scenes, replay, virtual camera.
- **Music**: now playing, previous / play / next, volume (any player on the PC).
- **Smart home**: your Home Assistant or Hue lights and switches, lit when on.
- **Desk**: clock, next meeting, focus and break timers, CPU, RAM, screenshot, Task Manager, lock PC.
- **Discord**: mute and deafen, showing your real voice state.

The greyed-out ones need their plugin set up on the **Plugins** tab first. You can change any key on the page afterwards.

## 7. Icons

<img src="images/icon-picker.png" alt="The icon picker" width="640">

**Choose icon…** opens the picker: type to search (*music*, *light*, *game*, *mic*…) and pick from the pack in the drop-down.

- **Packs:** Outline, Filled, Bold, Duotone, Neon, Pixel, and **My apps** (icons for your own apps).
- **Match the theme's icon style** (ticked) lets the theme decide which pack the icon is drawn in, so switching theme
  restyles every key.
- **Import a pack** takes a .zip of PNG or SVG pictures.

The same icons in three different themes:

![Icon styles in different themes](images/icon-styles.png)

Your **My apps** icons in every style:

<img src="images/my-apps-icons.png" alt="My apps icons in every style" width="620">

## 8. Themes

![The Themes tab](images/themes-tab.png)

The **Themes** tab shows every theme with a preview of your own keys. Filter by category at the top (Clean, Dark,
Cyberpunk, Nuclear, Retro, Gaming, Space, Woodland, Beach & Ocean, Pink & Pastel), then click **Use this theme**.

- **Wallpaper themes** (like Cyberpunk City and Nuclear City) paint one picture across all the keys, even blank ones.
- **Export .zip** saves a theme to share. **Import a theme (.zip)** brings one in.
- A single page can use its own theme: **Keys** tab → **Theme for this page**.
- **Day and night** (Settings tab) can switch to a darker theme and lower brightness at sunset.

All the themes:

![All themes](images/theme-previews.png)

## 9. Your pads (Devices tab)

![The Devices tab](images/devices-tab.png)

One card per pad. Supported: **VSD M18**, Elgato **Stream Deck** Original v2, MK.2, XL, Neo, Mini, and Stream Deck +.

- **Name**: what the pad is called everywhere else.
- **Pages**: which set of pages it shows. Same-size pads can share pages and still flip pages on their own. A bigger or
  smaller pad starts with a copy of your main pages fitted to its grid (a 6-key Mini splits a page over several pages
  with a *Next* key).
- **Brightness** and **Rotation** for this pad only.
- **Key position**: if a row of screens looks too high or low, nudge it (your M18's bottom row uses +8).
- **Forget device** removes a pad you no longer use.

## 10. Stream Deck + dials and touch strip

![Stream Deck + dials and strip](images/stream-deck-plus-dials.png)

On a Stream Deck +, the area under the keys lists each dial's **turn left**, **press** and **turn right**, plus a **tap** for each
quarter of the touch strip and a **swipe** left or right. Click one to give it an action, just like a key. The strip shows
each dial's icon, label and live value. New pads start with Volume, Pages, Brightness and Music dials.

## 11. Profiles

![The Profiles tab](images/profiles.png)

A profile is a whole set of pages, for example *Work*, *Gaming* and *Streaming*.

1. Type a name under **New profile**, choose *A copy of the one in use* or *Empty pages*, click **+ Add and use**.
2. The **Keys** tab now edits that profile (marked **Editing**). Make your keys and **Save & apply**.
3. **Use on all pads** puts every pad on it. **Edit keys** edits another profile without moving any pad.

To switch:

- **From a key:** add the step **Profiles → Switch to profile…** (or **Next profile**). It changes the pad the key is on;
  tick *Every pad* to change them all.
- **On a schedule:** **Switch on a schedule** → **+ Add a time**, pick the time, profile, pads and days, then Save.
- **From your phone** or the tray menu.

Each pad can show its own profile (pick it in the **Devices** tab). Brightness, dimming, day/night and plugin settings are
shared by all profiles; app switching and the theme belong to each profile.

## 12. App switching

![App switching](images/app-switching.png)

Show a page automatically when an app comes to the front, for example your Streaming page when OBS is open.

1. Click **+ Add an app**.
2. Type the program file name (e.g. `obs64.exe`, `chrome.exe`, `Discord.exe`; Task Manager → *Details* shows it), **or**
   some text from the window title (e.g. *YouTube*).
3. Pick the page to show. **Go back after** returns to the page you were on when you leave the app.

If you pick another page yourself, the pad leaves you alone.

## 13. Plugins: connect your apps and devices

The **Plugins** tab has one card per plugin. Each card says what it does, has the fields to fill in with short help under
each, a **Save settings** button and a **Test** button.

<img src="images/plugin-home-assistant.png" alt="Home Assistant plugin" width="320"> <img src="images/plugin-hue.png" alt="Philips Hue plugin" width="320">

- **Home Assistant:** paste your Home Assistant address and a *long-lived access token* (Home Assistant → your profile →
  Security → Long-lived access tokens → Create token). Keys update the moment a light changes.
- **Philips Hue:** click **Find bridge**, press the big button on the Hue bridge, then click **Pair**.

<img src="images/plugin-obs.png" alt="OBS plugin" width="320">

- **OBS:** in OBS, Tools → *WebSocket Server Settings* → turn on *Enable WebSocket server*, then *Show Connect Info* and
  copy the password here.
- **Wavelength** and **SUB/WAVE:** the address and login of your own servers (help under each field).
- **Now playing (Windows):** nothing to set up; it sees Spotify, browser tabs, VLC and other players.
- **Notifications:** keys light up for app notifications; add an IMAP address and app password for unread email.
- **Stats:** Steam playtime, Twitch viewers, or any number from a web address.
- **Discord:** needs your own free Discord app (2 minutes; the steps are under each field), then **Connect**.
- **Calendar:** paste your calendar's private iCal (.ics) address from Google, Outlook or iCloud.
- **Weather:** type your town and click **Find my town**.
- **Steam games:** **Find my games**, then **Add a Games folder**.
- **Raccoon:** what time it goes to sleep and wakes up.
- **Updates:** see [section 17](#17-updates).

## 14. Settings, backup and sharing

<img src="images/settings-pads.png" alt="Pads settings" width="420">

**Pads:** overall brightness, **Dim when not used for** (any key wakes it; that first press only wakes it), dimmed
brightness, and **Day and night**. **Windows:** *Start VSD Pad when I sign in to Windows*.

<img src="images/settings-backup.png" alt="Backup and restore" width="420">

**Backup & restore:** **Download my layout** saves everything to a file; **Restore from file** brings it back. Tokens and keys
are left out unless you tick the box. **Earlier versions** keeps one copy per save, so you can go back with **Restore**.

<img src="images/settings-share-pack.png" alt="Share a pack" width="420">

**Share a pack:** one `.vsdpack` file with a profile's pages plus the pictures, themes and icon packs they use. Pick the
profile, tick extra themes or icon packs, click **Download pack**. **Import a pack** adds its pages as a new profile, so
nothing you have is replaced. Tokens, addresses and paired phones are never put in a pack.

**Recent problems** lists the last errors, if any, and the version number.

## 15. Phone or tablet remote

<img src="images/settings-phone-remote.png" alt="Pairing a phone" width="420"> <img src="images/phone-remote.png" alt="The remote on a phone" width="220">

Your phone shows the pad's keys and presses them, over your home Wi-Fi.

1. **Settings & backup** → **Phone or tablet remote** → tick *Let phones and tablets on my home Wi-Fi use the pad*.
   The first time, Windows asks whether VSD Pad may use the network: tick **Private networks** and click **Allow**.
2. Click **Pair a phone**. Point the phone's camera at the square code, or open the address shown and type the 6 digits.
3. On iPhone, Share → **Add to Home Screen** gives it its own icon.

On the phone, pick the pad and page at the top and tap keys. It only works on your home network, each phone needs its own
code, and phones can press keys but never change settings. Remove a phone any time under **Paired**.

## 16. Run it from your Unraid server

<img src="images/settings-server.png" alt="VSD Pad server panel" width="420">

The server keeps your layout and runs the settings page, so you can edit every PC's pads from any browser at home. The PCs
with the pads plugged in *follow* the server and keep working from their own copy if it is off.

1. **Set up the server once:** follow [docker/README.md](../docker/README.md) (it adds the container from a template; you
   choose a password).
2. **Connect each PC:** on the PC, **Settings & backup** → **VSD Pad server** → **Find my server**, type the server's
   password, click **Connect**. On the first PC, the one whose layout you want to keep, tick **Send this PC's layout to the
   server** first.
3. Open `http://<your-unraid-ip>:8765` from any browser and sign in as **admin** with your password.

<img src="images/unraid-sign-in.png" alt="Server sign-in page" width="480"> <img src="images/unraid-pc-connect.png" alt="A PC connected to the server" width="320">

The **Devices** tab on the server lists the pads under each PC's name. **Disconnect** makes a PC stand on its own again.

## 17. Updates

<img src="images/plugin-updates.png" alt="Updates plugin" width="320">

The installed app keeps itself up to date. It checks every 6 hours; when the pad hasn't been used for 10 minutes it
downloads the new version, checks it, and restarts with it (a small window shows for a few seconds). Your layout is never
touched.

- **Linked to your Unraid server:** nothing to set up; the PC gets updates from the server.
- **No server:** **Plugins** → **Updates** → paste a read-only GitHub token (the help text says how to make one).
- **Check for updates** and **Update now** are on the same card, and can also be keys.
  Set *Install updates by themselves* to **no** if you only want it to check.

## 18. The tray icon

Right-click the VSD Pad icon near the clock for:

- **Open settings** (also a double-click),
- **Page**, **Profile**, **Brightness** and **Theme** to switch straight from the menu,
- **Pads off** until you press any key,
- **Quit**.

## 19. When something goes wrong

- **The pad does nothing or shows old icons:** make sure VSD Craft and the Elgato app are closed and only one VSD Pad is
  running (tray icon, Task Manager), then Quit and start it again.
- **"Windows protected your PC" or "virus detected":** VSD Pad isn't signed with a paid certificate yet, so Windows doesn't
  know it. Click **More info → Run anyway**. If Windows Security quarantines it, open Windows Security → *Protection
  history*, pick the VSD Pad entry and choose **Allow on device** (more detail in
  [next/README.md](../next/README.md#windows-protected-your-pc-or-virus-detected)).
- **A row of key pictures sits too high or low:** **Devices** tab → **Key position**.
- **Something broke after a change:** **Undo save**, or **Settings & backup** → **Earlier versions** → **Restore**.
- **Where things are kept:** in `%APPDATA%\VSD Pad` for the installed app (paste that into the File Explorer address bar),
  or `C:\code\vsdpad\next\data` when you run it from the code: `config.json` (your layout), `history\` (earlier versions),
  `images\` (your pictures), `vsdpad.log` (what happened, with times). The Home Assistant token and Hue key are encrypted for your
  Windows account. Don't share these files; use **Share a pack** instead.
