# MediaVault Collector — Roadmap

Status: 🟢 planned (decided, not built) · 💡 proposed (not decided yet) · ✅ shipped.
Ideas move from Proposed to Planned once we choose to build them. Requests are welcome as
[issues](https://github.com/Farizma/MediaVaultCollector/issues).

## 🟢 Planned

_Nothing decided yet._

## 💡 Proposed

| Idea | What it adds | Size |
|---|---|---|
| Code-signed installer | No SmartScreen warning on download and install | S |
| Up Next queue | Queue titles to play back to back | S |
| Seek-bar previews | A thumbnail of the frame under the cursor on the progress bar | M |
| Trailers | Play the TMDB trailer from View More | S |
| Profiles | Separate watch progress and ratings per person; a kids profile limited by rating | M |
| Watch together | Synced playback across PCs on the same network | L |
| Trakt / Letterboxd sync | Two-way watch history and ratings | M |
| Year in review | A yearly page from the watch log: hours, top genres, most rewatched | S |
| Match display refresh rate | Switch the monitor to the film's frame rate (24p) while playing | M |
| Physical collection | Scan a disc barcode to log DVDs and Blu-rays you own; an "owned on disc" badge | M |
| Intro detection from audio | Find intros without chapters or a bookmark | L |
| Headset VR (OpenXR) | Play VR video in a headset, not only on a 3D display | L |

## ✅ Shipped

| Version | What came in |
|---|---|
| 2.2.0 | Backup & Move: complete backups, and libraries that move to a new drive or computer with everything attached |
| 2.1.1 | Landscape thumbnails are made by themselves for every title |
| 2.1.0 | Subtitle results show their source, downloads and rating, with a progress bar while one downloads |
| 2.0.0 | MediaVault Collector: new name, faster start, regrouped Settings, update channels; tags from the video files that lead to Search; subtitles: see, import, find, CC button; fine scrubbing; the player window keeps the video's shape; edits go into the .nfo; 16:9 folder pictures, mouse side buttons; fixed: cleaning up unused artwork deleted art in use |
| 1.5.15 | A banner about the new name; updates work from the new GitHub address |
| 1.5.14 | Generated folder pictures; AVIF pictures; videos opened from Windows come to the front |
| 1.5.13 | When a video ends: close, black, loop; Windows-opened videos play without the library; centred tabs |
| 1.5.12 | Spotlight search; Search page with filters, suggestions, sorts and views; player window size |
| 1.5.11 | Gallery screengrabs: choose how many, pick, reroll the rest |
| 1.5.10 | Edit details on actors opens again; window titles (an actor's name) selectable |
| 1.5.9 | Gallery hover after scrolling; full .nfo template everywhere; ordered actor details with live age, ? and label chips; selectable text; random thumbnail frames with reroll |
| 1.5.8 | File names starting with a date (25.07 Name) keep their whole title; cut titles put right once |
| 1.5.7 | Edit an actor's details; Fix actor combines several sources without repeats; face chosen with a movable, resizable circle |
| 1.5.6 | Hover reaches Gallery pictures and cast faces again: glow and hand cursor; frame an actor's photo (page photo and face) |
| 1.5.5 | Fix actor: pick several matches and choose each part of the page from any of them |
| 1.5.4 | Fixed actor linking for large ids (JAV, ThePornDB, yours); wrong ids mended; stale cast lists cleared |
| 1.5.3 | Rewrite .nfo files: only the fields Media Vault reads, every .nfo beside the video combined, old ones backed up |
| 1.5.2 | One What's new button; backups renamed (kept for good) and deleted; .nfo template with every Kodi block explained; actors read from and written to .nfo; forgiving .nfo reading |
| 1.5.1 | No tags from date, code or long title folders; Insights tags scroll and filter |
| 1.5.0 | One page per actor across sources; Fix actor and Add actor search every site; hover marks on gallery and cast; Fix Scraped Data text reads in full on hover; IMDb dates; no subtab row for a folder per film; Box sets pill per tab |
| 1.4.9 | Actor pages (photo, details, their titles in your vault); videos open full screen; What's New before and after updates |
| 1.4.8 | Fresh installs start again (issue #1); first-start tour, replayable from Settings › Help |
| 1.4.7 | .nfo files kept in step both ways; Show in folder and Open .nfo in View More; JAV code under the title; faster title scrolling; Gallery and Cast scroll bars on hover |
| 1.4.6 | .nfo files written from scraped data; Japanese titles and synopses translated (DeepL or Google) with a preview; whole-cover DVD case in Fix Scraped Data; large r18.dev stills; Download images again per folder; Gallery images as box art |
| 1.4.5 | A tab inside another tab's folder takes its files; r18.dev matches content IDs and folder codes |
| 1.4.4 | JAV details from r18.dev by the code in the file name |
| 1.4.3 | Fast with big libraries: card pictures prepared in the background, first screen of every tab preloaded |
| 1.4.2 | Frosted Glass player controls; phone pages with resume and watched sync, series and box-set pages, search, subtitles |
| 1.4.1 | View More carousel turns without a blink; pop-up windows grow with a big window |
| 1.4.0 | Remote access through Tailscale (password, QR code, home-screen app); video converts as it streams |
| 1.3.9 | Folder pictures framed or fitted; folder card size; Part / Episode names; 3D / VR format picker in the player |
| 1.3.8 | Fix Scraped Data asks every source, ThePornDB included |
| 1.3.7 | Folder-card tabs; box sets from Part 1 / Ep 1 names; tabs that do not track watched |
| 1.3.6 | Subtabs from subfolders; add actors to one title or many |
| 1.3.5 | ThePornDB as a folder source; leave subfolders out of a library folder |
| 1.3.4 | View disc in View More; Landscape layout per tab |
| 1.3.3 | Keyboard and controller controls, remappable |
| 1.3.2 | Films in a box set show their own synopsis |
| 1.3.1 | Tag suggestions from the whole library; image resolutions in the Gallery |
| 1.3.0 | New Fix Scraped Data: search every site, pick several results, choose each field |
| 1.2.0 | Privacy lock: password, Windows Hello, security keys, phone passkeys |
| 1.1.1 | Gallery images as the banner |
| 1.0.10 | Box-set synopses shared by their films; long text scrolls |
| 1.0.9 | Rename with the pencil; Gallery import from links; set and episode synopses |
| 1.0.8 | Opening vault animation; animated filters and tabs; banners from TMDB backdrops; TMDB episode stills |
| 1.0.7 | Dashboard keeps its place; automatic OVA box sets |
| 1.0.6 | Alternate titles; Discord status text and privacy; encrypted API keys; tag suggestions; studio tags; whole-cover scans |
| 1.0.5 | Updates inside Media Vault, Update all, update badge, rollbacks |
| 1.0.4 | Fix Scraped Data across TMDB, AniList and OMDb |
| 1.0.3 | Age ratings, original and romaji titles, Tag Manager, folder Configure window, themed player |
| 1.0.2 | Anime (AniList), crop editor, Gallery, auto tags, tab and layout dragging, Custom theme |
| 1.0.1 | Smooth scrolling, Black Out button, Insights window |
| 1.0.0 | Windows setup, update checks |
| Before 1.0 | Fix match, audio delay, box sets, Discord status, HDR, cast and photos, per-folder scrape choices, reorderable View More, Resume / From start |

## Different on purpose

| Expected | What Media Vault does | Why |
|---|---|---|
| Player inside the library window | A separate borderless full-screen window | A native video surface cannot sit inside a QML scene without the controls vanishing behind it |
| Blurred glass over the video | Translucent, not blurred | The video is in another window, so Qt cannot blur it |
| Upscaling, VR filters and chapter intros on VLC | MPV only | libvlc has no such filters or chapter API |
| Default app for video files | "Open with" entries under your user | Needs no administrator rights; Windows lets only you choose the default app |
| Random IDs for titles | IDs made from the file path | The ID must survive a rescan |
| Upscaling shader checksum | HTTPS only | The shader's author publishes no checksum |
