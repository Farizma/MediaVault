# MediaVault Collector

[![Release](https://img.shields.io/github/v/release/Farizma/MediaVaultCollector?label=release&color=blue)](https://github.com/Farizma/MediaVaultCollector/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/Farizma/MediaVaultCollector/total?label=downloads&color=yellowgreen)](https://github.com/Farizma/MediaVaultCollector/releases)
[![License: MIT](https://img.shields.io/github/license/Farizma/MediaVaultCollector?label=license&color=green)](LICENSE)

A Windows media library and player. Point it at your folders and it keeps the library up to date by itself:
it finds new videos, looks up covers and details, and plays everything in a full-screen player with glass controls.
It was called Media Vault before version 2.0.0.
PySide6 + QML front end, Python back end, mpv or VLC for playback.

![The library](docs/images/dashboard.png)

## Download

Get the latest **MediaVault_v…_setup.exe** from [Releases](https://github.com/Farizma/MediaVaultCollector/releases/latest) and run it.
The setup installs wherever you choose: your user folder needs no administrator rights, while Program Files
or "Install for all users" asks Windows for permission.

The setup file is not code-signed yet, so Windows SmartScreen may say it "protected your PC": choose
*More info* › *Run anyway*. Each release lists the file's SHA-256.

Updates: Settings › About › Updates checks GitHub, shows what's new, and installs new versions inside MediaVault,
with no wizard. It closes, updates, opens again and shows what changed.

**Update channels** (same page):

| Channel | What you get |
|---|---|
| **Stable** | Finished releases. Best for everyday use, and what you start on. |
| **Beta** | New features early, before everyone gets them. Expect the odd rough edge. |
| **Nightly** | Every change as it is made, for testing. It can break, so back up first. Offered only with developer mode on (Settings › About › Advanced). |

Updating from Media Vault 1.x replaces the old app and its shortcuts. Your library, settings and sign-ins stay where they are.

## First start

A short setup asks for your folders (each becomes a tab) and, optionally, a TMDB key for posters and synopses.
Then a tour walks you through the library: tabs, search, View More, Insights and Settings. Skip it with Esc,
or take it again any time from Settings › About › Help.

![The first-start tour](docs/images/tour.gif)

## What it does

### Library
- **Tabs per folder**, renamable and draggable, with optional subtabs from subfolders and folder-card tabs.
  A tab inside another tab's folder takes over its files.
- **Folder pictures:** on a folder-card tab, choose your own 16:9 picture for a folder, or right-click it ›
  *Generate a picture*: four of its thumbnails side by side, each dragged into place, with an optional banner title.
- **Spotlight** (Ctrl+K): titles from every tab as you type, plus actors, genres, studios and tags. Its **Search page**
  combines filters (include or leave out), years, quality, with or without subtitles, and its own sorting.
- **Automatic tags** from folders and file names, from what the video really is (4K, HDR10, HEVC, 5.1, 60 fps) and from the
  genres, keywords and people saved inside the file, plus your own rules in the Tag Manager. Yours are never touched.
- **Filters in each tab:** sort, genre, quality, unwatched, favourites, a watchlist and *Surprise me*.
- **Three layouts per tab:** Grid, Shelf (DVD spines) and Landscape (16:9 thumbnails).
- **Continue Watching** and **Recently Added** rows, and a recommended billboard.
- **Box sets:** films of a series (TMDB collections, or "Part 1 / Ep 1" names) share one card; make your own,
  move films between sets, or ungroup one. A series kept in one folder per season is one card.
- **Big libraries stay fast:** card pictures are prepared in the background, and the first screen of every tab
  is ready before you open it. The vault shows right away and spins while the library loads behind it.
- **Mouse:** the side buttons go back and forward; hold the wheel down and move to scroll.
- **Pictures** in JPG, PNG, WebP, AVIF, BMP and TIFF.

![Generating a folder picture](docs/images/folder-picture.png)

### View More
- A **3D DVD box** you can spin and zoom, with front, spine, back and disc art. Scraped art first; yours always wins.
  Any Gallery image can become the whole cover, one face, or the banner.
- Details, audience rating beside your own score, alternate titles (English, romanized, native), notes,
  **cast** with photos, and a **Gallery** of stills.
- **Actor pages:** click a face in Cast for a full-size photo, their details and biography, and every title of theirs
  in your vault.
- **Tags** you can click to find everything with them, and take off with their x. One you take off stays off.
- **Subtitles:** see which a title has and in what language, import your own, find one online, or remove a file. Files beside
  the video or in its *Subs* folder are found by themselves.
- **Drop pictures** (files, or straight from a web page) or subtitle files anywhere on the details to add them.
- **Show in folder**, and for JAV titles the product code (for example SONE-360) under the title.
- Resume or start over; choose a thumbnail from the video, or generate **screengrabs** for the Gallery
  (rest the pointer on one to see it larger).

<p>
  <img src="docs/images/view-more.png" width="66%" alt="View More">
  <img src="docs/images/dvd-box.gif" width="32%" alt="The 3D DVD box spinning">
</p>

### Looking things up
- **Per-folder sources:** TMDB (films and TV), AniList (anime), OMDb ratings, ThePornDB, and r18.dev for JAV
  (matched by the code in the file name, with large stills and the full sleeve).
- **Choose what each folder looks up:** titles, synopsis, genres, box art, disc art, box sets, actors and photos.
  *Fetch missing* fills gaps without touching your edits; *Download images again* replaces small old pictures.
- **Fix Scraped Data:** search every source at once, pick several results and take each field from any of them,
  with a translation preview.
- **Translation:** Japanese titles and synopses into English with DeepL (your key) or Google.
- **.nfo files (Kodi / Javinizer format):** read on scan, and written beside the videos if you tick it. Your edits in
  MediaVault, tags included, go into a .nfo that is there straight away. In folders with *Save .nfo files* ticked, one you
  edit yourself is read back in when you save it.

### Player
- mpv or VLC, chosen from your hardware. Track, subtitle and audio-delay controls, speed 0.5×–3×, upscaling,
  HDR tone mapping or passthrough, and 3D / VR formats (180°, 360°, fisheye).
- **Subtitles** in their own CC panel: pick a track, find some online, adjust timing and size. S turns them on and off.
- **Fine scrubbing:** drag along the playback line and move the mouse up to slow down.
- The window keeps the video's shape as you resize it; wheel-click, double-click or F for full screen and back.
- Skip intro, skip credits into a next-episode countdown, picture in picture, black out other screens,
  snapshot to box art or fanart, and subtitles found online (Subtitle Cat, and OpenSubtitles and Subtitle Nexus
  with your own keys).
- When a video ends: close, stay on a black screen, or play it again. The volume and window size are remembered.
- A video opened from Windows (double-click or *Open with*) opens in front, on its own, without the library.
- **Keyboard and game controller**, remappable in Settings › Playback › Controls.

### Everywhere else
- **Remote access** through Tailscale: your phone or another PC opens the library in a browser, with a password,
  a QR code and a home-screen app. Video converts as it streams when it has to.
- **Casting** to AirPlay and Chromecast (optional add-ons).
- **Privacy lock** on launch: password, Windows Hello, security keys or phone passkeys; private tabs.
- **Insights:** watch time and favourite genres from what you actually watched.
- **Library Status:** duplicates (best copy marked), missing episodes, missing artwork and offline folders.
- **Themes:** eight dark themes including a custom one, optional animated colours, Frosted Glass or Classic controls.
- **Discord status**, optional, with privacy settings.
- **Backup & Move:** automatic weekly backups, one file to take the whole library to a new computer, and folders that can move to a new drive with their tags, notes and history.
- **Settings** in five categories with tabs: Library, Appearance, Playback, Privacy & Services, and About.
- **Updates:** every tool MediaVault uses with its version, updated one at a time or all at once, each with a rollback.

![Settings](docs/images/settings.png)

<sub>Screenshots use invented films and drawn posters.</sub>

## Roadmap

Ideas not built yet, and the full history of what shipped in each version: [ROADMAP.md](ROADMAP.md).
Release notes for each version are on the [Releases](https://github.com/Farizma/MediaVaultCollector/releases) page.

## Run from source

```
python main.py
```

On first start a setup window installs anything missing (PySide6, mpv/VLC, watchdog, Pillow) with live progress.

Tests: `python -m unittest discover -s tests` (Qt tests need `QT_QPA_PLATFORM=offscreen` on a machine without a display).
Installer: `python build_installer.py` on Windows (PyInstaller, then Inno Setup 6) makes
`dist/MediaVault_v<version>_setup.exe`. Releases are built by `.github/workflows/release.yml`: raise `VERSION`
in `version.py`, add its section to `RELEASE_NOTES.md` and push to `main`; the workflow tests, builds the setup on
Windows, and publishes release `v<version>` with that version's notes. A push to `beta` or `nightly` publishes a
pre-release for that channel instead, `v<version>-beta.<build>`.

## Reporting a problem

Open an [issue](https://github.com/Farizma/MediaVaultCollector/issues) with what you did and what happened.
The log is at `%LOCALAPPDATA%\MediaVault\media_vault.log`; attaching it helps a lot.
