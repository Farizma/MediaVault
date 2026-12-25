# MediaVault Collector

[![Release](https://img.shields.io/github/v/release/Farizma/MediaVault?label=release&color=blue)](https://github.com/Farizma/MediaVault/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/Farizma/MediaVault/total?label=downloads&color=yellowgreen)](https://github.com/Farizma/MediaVault/releases)
[![License: MIT](https://img.shields.io/github/license/Farizma/MediaVault?label=license&color=green)](LICENSE)

A Windows media library and player. Point it at your folders and it keeps the library up to date by itself:
it finds new videos, looks up covers and details, and plays everything in a full-screen player with glass controls.
PySide6 + QML front end, Python back end, mpv or VLC for playback.

![The library](docs/images/dashboard.png)

## Download

Get the latest **MediaVault_v…_setup.exe** from [Releases](https://github.com/Farizma/MediaVault/releases/latest) and run it.
The setup installs wherever you choose: your user folder needs no administrator rights, while Program Files
or "Install for all users" asks Windows for permission.

The setup file is not code-signed yet, so Windows SmartScreen may say it "protected your PC": choose
*More info* › *Run anyway*. Each release lists the file's SHA-256.

Updates: Settings › About › Updates checks GitHub, shows what's new, and installs new versions inside MediaVault,
with no wizard. It closes, updates, opens again and shows what changed.

## First start

A short setup asks for your folders (each becomes a tab) and, optionally, a TMDB key for posters and synopses.
Then a tour walks you through the library: tabs, search, View More, Insights and Settings. Skip it with Esc,
or take it again any time from Settings › About › Help.

![The first-start tour](docs/images/tour.gif)

## What it does

### Library
- **Tabs per folder**, renamable and draggable, with optional subtabs from subfolders and folder-card tabs.
  A tab inside another tab's folder takes over its files.
- **Search** across title, synopsis, tags, genres, notes, year and format; sort, genre / quality / unwatched
  filters, favourites, a watchlist and *Surprise me*.
- **Three layouts per tab:** Grid, Shelf (DVD spines) and Landscape (16:9 thumbnails).
- **Continue Watching** and **Recently Added** rows, and a recommended billboard.
- **Box sets:** films of a series (TMDB collections, or "Part 1 / Ep 1" names) share one card; make your own,
  move films between sets, or ungroup one.
- **Big libraries stay fast:** card pictures are prepared in the background, and the first screen of every tab
  is ready before you open it.

### View More
- A **3D DVD box** you can spin and zoom, with front, spine, back and disc art. Scraped art first; yours always wins.
  Any Gallery image can become the whole cover, one face, or the banner.
- Details, audience rating beside your own score, alternate titles (English, romanized, native), tags, notes,
  **cast** with photos, and a **Gallery** of stills.
- **Actor pages:** click a face in Cast for a full-size photo, their details and biography, and every title of theirs
  in your vault.
- **Show in folder**, **Open .nfo**, and for JAV titles the product code (for example SONE-360) under the title.
- Resume or start over; choose a thumbnail from the video.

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
- **.nfo files (Kodi / Javinizer format):** read on scan, written beside the videos if you tick it, and kept in step
  both ways: your edits in MediaVault go into the .nfo, and a .nfo you edit is read back in when you save it.

### Player
- mpv or VLC, chosen from your hardware. Track, subtitle and audio-delay controls, speed 0.5×–3×, upscaling,
  HDR tone mapping or passthrough, and 3D / VR formats (180°, 360°, fisheye).
- Skip intro, skip credits into a next-episode countdown, picture in picture, black out other screens,
  snapshot to box art or fanart.
- **Keyboard and game controller**, remappable in Settings › Playback › Controls.

### Everywhere else
- **Remote access** through Tailscale: your phone or another PC opens the library in a browser, with a password,
  a QR code and a home-screen app. Video converts as it streams when it has to.
- **Casting** to AirPlay and Chromecast (optional add-ons).
- **Privacy lock** on launch: password, Windows Hello, security keys or phone passkeys; private tabs.
- **Insights:** watch time and favourite genres from what you actually watched.
- **Library Status:** duplicates (best copy marked), missing episodes, missing artwork and offline folders.
- **Themes:** eight dark themes including a custom one, optional animated colours, Liquid Glass or Classic controls.
- **Discord status**, optional, with privacy settings.
- **Backups:** automatic database backups, and portable `.mvault` files with the whole library and its artwork.
- **About & Updates:** every tool MediaVault uses with its version, updated one at a time or all at once,
  each with a rollback.

![Settings](docs/images/settings.png)

<sub>Screenshots use invented films and drawn posters.</sub>

## Roadmap

Ideas not built yet, and the full history of what shipped in each version: [ROADMAP.md](ROADMAP.md).
Release notes for each version are on the [Releases](https://github.com/Farizma/MediaVault/releases) page.

## Run from source

```
python main.py
```

On first start a setup window installs anything missing (PySide6, mpv/VLC, watchdog, Pillow) with live progress.

Tests: `python -m unittest discover -s tests` (Qt tests need `QT_QPA_PLATFORM=offscreen` on a machine without a display).
Installer: `python build_installer.py` on Windows (PyInstaller, then Inno Setup 6) makes
`dist/MediaVault_v<version>_setup.exe`. Releases are built by `.github/workflows/release.yml`: raise `VERSION`
in `version.py` and push to `main`; the workflow tests, builds the setup on Windows, and publishes release
`v<version>`.

## Reporting a problem

Open an [issue](https://github.com/Farizma/MediaVault/issues) with what you did and what happened.
The log is at `%LOCALAPPDATA%\MediaVault\media_vault.log`; attaching it helps a lot.
