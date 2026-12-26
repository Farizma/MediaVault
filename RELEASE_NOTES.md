## MediaVault Collector 2.2.0

**Install or update:** Settings › About › Updates › Download & install (it installs inside the app and reopens),
or download `MediaVault_v2.2.0_setup.exe` below.

### 2.2.0
- **Backups and moving are one thing now:** Settings › Library › *Backup & Move*. Back up, take your library to a new
  computer, or tell MediaVault that a folder has moved, all from one card.
- **Move folders to a new drive without losing anything.** Copy your videos to the new place, choose *Change location…* and
  point to one folder; the others are found beside it. Tags, notes, history, favourites, cast, box set order and artwork
  all follow. A drive that only changed its letter is found by itself.
- **A new computer in two steps.** *Save to a file…* on the old one, *Open a backup…* on the new one's welcome screen. You see
  every folder and how many of its videos were found before anything is restored.
- **Automatic backups are complete.** They now hold the whole library and your settings, with the pictures you chose yourself.
  Before, they had only titles, tags, notes and history. Backups you already have can still be restored.
- **Restoring shows what is in a backup first**, saves your library as it is now, then restarts by itself.
- **Fixed: Gallery images, actor photos, folder pictures and downloaded subtitles were left out** of portable backups.
- **Restoring on another computer no longer locks you out** when the old one unlocked with Windows Hello. API keys are tied to
  the computer they were typed on, so those need entering again.

### 2.1.1
- **Fixed: Landscape thumbnails that never appeared** until you swapped to the grid and back. Opening a folder or using a filter
  did not ask for them, and a request made while others were being made was lost.
- **Every Landscape tab gets its thumbnails by itself**, in the background, without opening its folders. The folder you open
  goes first, and it pauses while a video plays.
- **Thumbnails show as they are made**, every few seconds, instead of all at the end.

### 2.1.0
- **The CC button opens its own Subtitles panel**, growing out of the button: on or off, which subtitles, finding some
  online, timing, size and position. They moved out of *Audio & Video*. S still turns subtitles on and off.
- **Fixed: *Import subtitles* did nothing** when clicked.
- **Finding subtitles tells you more.** Each result shows where it is from, how often it was downloaded and how it is rated,
  and whether it is machine translated. OpenSubtitles also says when the uploader is trusted.
- **Subtitle Nexus is searched too**, with your own API key (Settings › Privacy & Services › Integrations). It finds AI-made
  subtitles that already exist for your exact file. MediaVault only uses its free downloads and never spends tokens.
- **A progress bar while a subtitle downloads.** The list stays open with a tick on the ones you added, and a failed download
  says why and can be tried again.
- **Screengrabs zoom sooner:** after half a second on a frame instead of a second and a half, and they grow faster.
- **Popular Subtitle Cat files are no longer missed** when the site lists them further down.
- **Links point at the new GitHub address**, MediaVaultCollector.

### 2.0.0
🎄 **Merry Christmas and happy holidays!** Thank you for using MediaVault this year. This is its biggest update
yet: think of it as a gift for your movie nights. Wishing you and yours a warm, restful season and a wonderful new year. 🎁

**Installed 2.0.0 early on December 25?** Download the setup below and run it once more. This build has the same number, so
MediaVault does not offer it by itself, and it fixes *Clean up unused* deleting artwork that was in use.

- **A new name: MediaVault Collector.** Updating replaces the old app and its shortcuts; your library, settings and
  sign-ins stay where they are.
- **Subtitles in View More.** See whether a title has subtitles, in which language, and whether they are inside the video
  or in a file. Import your own (SRT, ASS, SSA, VTT, SUB), pick one from OpenSubtitles, set a missing language, or
  remove a file. On a series, import several at once and each goes to its episode.
- **A CC button in the player** turns subtitles on and off (or press S). In a video without any, it opens the panel where you
  can find some online.
- **Fine scrubbing.** While dragging along the playback line, move the mouse up to slow down: half speed, a quarter, then
  fine. Move back down to return to full speed.
- **Subtitle files beside a video are picked up by themselves**, whatever they are called: *English.srt* or a *Subs* folder
  beside a film, or another release's name for the same film or episode. Your files are not moved or renamed.
- **More places to find subtitles.** *Find online* also searches Subtitle Cat, with no key needed. Its machine-translated files
  are marked, and OpenSubtitles is still searched when you have added your free key.
- **Fixed: pictures dragged from a web page** often failed when the picture was also a link, and pictures dragged from some
  programs were refused. You can now drop pictures, and subtitle files, anywhere on the details side of View More.
- **Generate screengrabs:** rest the pointer on a frame for a second and a half to see it larger.
- **Find titles with or without subtitles:** two new buttons on the Search page. Videos already in your library are read
  once, in the background, to see what is inside them.
- **Fixed: subtitles found online were gone the next time you played the video.** The player now loads every subtitle file
  a video has.
- **Click a tag to search for it.** Every tag, genre and studio opens the Search page with it picked, and has an x to take
  it off. One you take off stays off after a rescan or a scrape, until you add it again.
- **Your edits go into the .nfo by themselves**, your own tags included, whenever a film has a .nfo beside it. The buttons sit
  together under the description: *Open .nfo*, *Import from .nfo*, *Write to .nfo* and *Reset .nfo*.
- **The player window keeps the video's shape** while you drag its edges.
- **Fixed: leaving full screen did not bring back the window's size.**
- **Fixed: *Clean up unused* deleted artwork that was in use.** Covers, Gallery images and your own art went for every
  tab whose folder lies inside another tab's folder, and thumbnails went everywhere. Please update before using it
  again. Scraped covers and stills come back with *Fetch missing* (Settings › Library › Folders › Configure).
- **Clean-ups go to the Recycle Bin** instead of being deleted for good, and artwork beside a video that is still there
  is never treated as unused.
- **Fixed: Enter in a text box in View More started the film.** Enter, the arrows and other keys now stay in the box you
  are typing in; Esc finishes the edit and saves it.
- **Descriptions take only the room they need.** The box fits its text (long ones scroll, or drag the corner), and a
  title without one shows *Add description*, which opens the box when clicked.
- **Opens faster.** The vault appears straight away and its dial spins while the library and its pictures load behind
  it. Before, the window waited for all of that.
- **Settings regrouped.** Five larger categories (Library, Appearance, Playback, Privacy & Services, About) with tabs
  inside each, instead of eleven. Bigger icons there and on the buttons in the top bar.
- **Update channels** (Settings › About › Updates): Stable for finished releases, or Beta for new features early.
  Developer mode (Settings › About › Advanced) adds Nightly, for testing.
- **What MediaVault uses folds away**, with a number when something can be updated or installed. Unfolded, *Hide up to
  date* leaves only those.
- **Tags from the video itself.** Titles are tagged with what the file really is (4K, HDR10, HEVC, 5.1, 60 fps), even
  when its name says otherwise, and with the genres, keywords, people and studio saved inside it. Videos already in
  your library are read once, in the background. Each has a switch under Settings › Library › Folders; tags you typed are
  never touched.
- **Folder cards are 16:9.** Folder pictures, the generated ones and your own, are landscape now, and so is the frame
  in *Choose a picture*. Cards are wider to start with (the size slider goes further too).
- **Player: clicking a box no longer pauses the video**, and the playback line is easier to hit: a click or drag
  anywhere above or below it in its box skips or scrubs. The volume slider too.
- **Mouse side buttons.** Back closes the window you are in, else goes to where you were (tab, folder, Search page,
  open title); Forward goes back again.
- **A scroll bar in *Generate a picture*** when there are more thumbnails than fit, and holding the wheel button now
  also scrolls the Spotlight and actor lists.
- **Fixed: *Save* could be below the edge of *Generate a picture*** in a smaller window.
- **The glass player controls are now called Frosted Glass** (Settings › Playback › *Frosted Glass player controls*).
  They look the same.
- **Fixed: needless picture errors in the log for video files** (from 1.5.14).
- Pictures made before this are square and show cropped at the top and bottom: remove them and make them again.

### 1.5.15
- **Media Vault is getting a new name: MediaVault Collector.** Once version 2.0.0 is out, a banner at
  the top of the window links to it on GitHub. Your library and settings stay as they are.
- **Updating inside the app keeps working** when the GitHub page moves to the new name. Versions before this one
  have to download it from the GitHub page once.

- **Coming soon: version 2.0.0, the Christmas update.** A first look at what is in it:
- **A new name**, MediaVault Collector, with your library, settings and sign-ins kept as they are.
- **A faster start.** The vault appears almost at once and spins while your library loads behind it.
- **Simpler Settings.** Five larger categories with tabs inside, instead of eleven, and bigger icons.
- **Update channels.** Stay on Stable, or choose Beta to try new features early.
- **Tags from the video itself.** 4K, HDR10, HEVC, 5.1 or 60 fps from what the file really is, and the genres,
  keywords and people saved inside it.
- **Landscape folder pictures.** Folder cards and the pictures you generate for them become 16:9.
- **Mouse side buttons** to go back and forward.

### 1.5.14
- **A video opened from Windows comes to the front.** It could open behind your other windows; the player now opens
  (or comes back, if minimised) on top of them.
- **Generate a folder picture.** Right-click a folder without a picture › *Generate a picture*: four slices of its
  thumbnails with the folder's name on a tag. Choose the thumbnails or shuffle them, drag each slice to frame it,
  and change the name (or clear it).
- **Fixed: AVIF pictures showed as black.** AVIF now works for folder pictures and cover art, and .avif, .bmp and
  .tif files are recognised as covers.

### 1.5.13
- **When a video ends.** Settings › Playback › *When a video ends*: close the player (as before), stay on a black
  screen (with *Play again* and *Close*), or play it again (loop). For a film or a last episode; an episode with one
  after it still goes on to the next.
- **A video opened from Windows plays on its own.** Double-click a video (or *Open with › Media Vault*): only the
  player opens, not the library, and Media Vault closes with the player. If Media Vault is locked, the library
  opens to sign in first. A video opened while the library is already open just plays, without bringing the
  library forward first.
- **The tabs sit in the middle of the window** (they were in the middle of the space between the logo and the
  buttons); they move over only when the window is too narrow.
- **Genres & Filters scrolls like the library** (it was very slow), and a bubble fills at once when its outline is
  traced.
- **Scroll fast with the wheel button.** Anywhere that scrolls: hold the mouse wheel down and move up or down; the
  further you move, the faster it goes. Let go to stop.
- **Fixed: a tab showing search results after the Search page.** Back (or Esc) from a scrolled Search page could
  leave cards from the results in the tab's grid; they now always show the tab's own titles.
- **Fixed: Read / Update / Rewrite .nfo missing on a film in a box set.** They were hidden along with the box
  set's synopsis; they now sit under the film's episode synopsis.
- **The volume is always remembered**: the last one you set, also after Media Vault restarts (it was kept only
  until you closed it).
- **The Search page glows**: where a tab's banner would be, a soft light slowly cycles through the rainbow.

### 1.5.12
- **Spotlight.** *Search* in the top bar (or Ctrl+K) opens a search box over the library: titles from every tab as
  you type (best match first, with their poster and tab), actors, and genres, studios, tags and tabs whose name
  matches. Up and Down move, Enter opens, Esc closes.
- **The Search page.** *Advanced* (next to the Spotlight box, or *Show all results*) opens its own page: no banner,
  your search and filters at the top, all editable. Filter by tabs, genres, actors, tags and studios: a filter
  box opens *Genres & Filters*, every value in your library as a bubble, a section each (a click traces the new colour
  round the bubble's outline, then fills it in clockwise); a click lights a bubble up
  (only titles with it, in your theme's colour), a second leaves it out (red, struck through), a third clears it;
  typing narrows them; *Apply Filters*. Also
  quality, years and unwatched. Sort by best match, title, recently or first added, newest or oldest release,
  longest or shortest, highest rated, your rating or most watched; Grid, Shelf or Landscape. Box sets are never
  results: their films come one by one. Back, Esc or any tab returns to the library.
- **Player window size.** Settings › Playback › *Player window size*: Remember (as before), 854 × 480, 1280 × 720,
  1600 × 900, 1920 × 1080, 2560 × 1440, or your own, in screen pixels (shrunk to fit a smaller screen). Full
  screen goes back to it.

### 1.5.11
- **Generate screengrabs for the Gallery.** *Add or Import images… › Generate screengrabs from the video* asks how
  many (1 to 24), then grabs that many frames from random moments spread over the video (never its first or last
  8 %), each showing where it is from. Click the ones to keep; *Reroll unselected* grabs new ones for the rest, each
  from a new moment in the same part of the video; *Add to Gallery* saves the kept ones as your own images.

### 1.5.10
- **Edit details on an actor works again.** In 1.5.9 the button did nothing: the details reached the label
  suggestions in a form they could not read, which stopped editing from opening. Editing now opens even if the
  suggestions ever fail.
- **The name at the top of a window can be selected and copied**, like an actor's name, along with the line under it.

### 1.5.9
- **Gallery: hover works across the whole row.** After scrolling, pictures toward the right got no glow and no delete
  X (the hover was measured from the start of the row, not where it is scrolled to).
- **Every .nfo gets the full template.** *Update .nfo* now writes Media Vault's template (each field with its note,
  the empty ones there to fill in) for any .nfo, keeping its cast, what the details leave empty, other tags and its
  comments; one from another program is backed up first. Media Vault's own .nfo files from older versions are
  brought to the new template by themselves (once at the first start, and on each scan with *Save .nfo files* on).
- **Actor details in one order:** Born, Died, Birthplace, Height, Weight, Measurements and so on; others follow.
  Born, Birthplace and Height always show, with **?** when unknown. *Known for* is gone.
- **Born is a date; the age is worked out when the page opens**, so it never goes out of date. However you type it
  (14 March 1990, March 14, 1990, 1990-03-14), it is kept as 1990-03-14.
- **Suggested labels.** Editing an actor shows every label Media Vault uses as a chip (your own ones too), minus the
  ones already on the page; a tap adds it.
- **Select and copy text** on title and actor pages: other titles, the original title, file details, an actor's
  details, other names and biography. Drag over it and press Ctrl+C, or right-click to copy.
- **Choose thumbnail picks 4 random frames**, one from each part of the video, never from its first or last 8 %, and
  shows where each is from. *New frames* grabs four others.

### 1.5.8
- **File names that start with a date keep their whole title.** `25.07 Yae Miko (Genshin)` was titled `25`: the
  month after the period was read as an episode number. Dates in front (`25.07`, `2024.08.13`, `2024_08`,
  `2023-06-05`) now stay as written, with the rest of the name after them. Titles already cut short are put right
  once when Media Vault starts, unless you renamed them yourself.

- **ThePornDB JAV pages work in Fix Scraped Data.** A pasted `theporndb.net/jav/...` link is that title (only
  `/scenes/` and `/movies/` links were read; a JAV link was searched as text), and searching ThePornDB includes its
  JAV entries. A link from a site Media Vault does not read now says so instead of searching the address.

### 1.5.7
- **Edit an actor's page.** *Edit details* (or a click on any detail) turns their details, other names and biography
  into fields: change one (Birthplace, say), add a detail, or remove one. What you change is kept: a look-up does not
  overwrite it.
- **Fix actor combines sources.** In the choose step, biography, other names and each detail take more than one pick;
  they are joined without saying anything twice: the same name in another case or order once, the same date written
  two ways once, "Tokyo" and "Tokyo, Japan" as the fuller one. A line under the row shows the result. Other names start
  with every source's joined.
- **The face is chosen on the whole picture.** The photo editor's face side shows the full picture with a circle on it:
  drag the circle onto the face, resize it by its handle, the scroll wheel or the slider.

- **Fix actor's matches scroll in their own box.** About five show at a time, so Next and Cancel stay in view however
  many a search finds.

- **Gallery: the delete X always shows on hover**, also on a picture that slid under a still mouse (after a delete or
  a scroll), and deleting a picture keeps the row where it was instead of jumping back to the start.
- **The wheel scrolls a long synopsis** while the pointer is over it; a synopsis that fits leaves the wheel to the page.
- **Tidier .nfo files.** Fields come in groups, with each note beside its field in one column. *Update .nfo* writes a
  file Media Vault made the same way every time (notes no longer drop under their fields, genres no longer move to
  the end), keeping what you added: actors, the original description, other tags. Files from elsewhere keep their own
  layout. A file that already got messed up is put right by the next *Update .nfo* or *Rewrite .nfo*.
- **Several genres in one tag.** `<genre>Drama, Comedy</genre>` becomes two genres when Media Vault reads the .nfo;
  the note beside the genres says so.

- **An .nfo's box set is used.** `<set><name>Office Stories</name></set>` puts the film in the box set of that name
  (any case), and makes it when there is none. On a scan, or when you edit the .nfo, it only fills in a film that is
  in no box set; *Read .nfo* moves it there from the one it is in.

### 1.5.6
- **Fixed: Gallery pictures and cast faces showed nothing on hover.** The layer that shows the ‹ › arrows over those
  rows took the pointer's hover for itself, so the effects added in 1.5.0 and the hand cursor never appeared (clicks
  still worked). Hover now reaches them, and both glow on hover: a soft blue outline around the picture or face, a
  blue edge, and the hand cursor. Pictures still lean in with a *View* mark; faces still lift, with their name in blue.
- **Frame an actor's photo.** *Change photo* (after you choose a picture) and the new *Crop* button open one screen
  with two frames: the photo for their page, which now fills the whole photo area, and the face shown in Cast and
  everywhere else. Small previews show the face at the sizes it appears at. What you frame is yours: a later look-up does not replace it, and Crop opens the picture you chose
  with the frames where you left them.

### 1.5.5
- **Fix actor works like Fix Scraped Data.** Pick one match or several (TMDB, AniList, ThePornDB, and the entries the
  actor already has in your vault), then Next: one row for each part of their page (who every title is linked to,
  name, photo, biography, other names, and each detail such as born, birthplace or height), with a tile from every
  match and from the page as it is now. Choose a tile in each row and Apply. Links from every match are kept.
  What you choose stays: the monthly look-up no longer overwrites a page you put together (the refresh button still can).

### 1.5.4
- **Fixed: linking actors did nothing for JAV and ThePornDB actors.** Their ids are larger than a 32-bit number, and
  the actor page passed them as one, so they wrapped around to negative numbers: Fix actor linked to an id that
  points nowhere, the page showed "Added by you" with no details, and the update for the page never matched it.
  Ids now go through whole. Ids saved wrong by 1.5.0 to 1.5.3 are mended at the first start, photos included.
- **Actor counts are right.** Cast lists left behind by titles that are no longer in the library (a moved or
  renamed file gets a new id) are cleared, at start and whenever titles are removed.
- **Fix actor lists only ids that still have titles** (and the one you are on).

### 1.5.3
- **Rewrite .nfo files.** A folder's Configure window has *Rewrite .nfo files* (it asks once more), and View More has
  *Rewrite .nfo*. Each makes the .nfo again with only the fields Media Vault reads (title, original title, plot,
  original plot, release date, age rating, genres, studios, box set, actors), combining what Media Vault knows with
  every .nfo beside the video (<name>.nfo and movie.nfo) into one:
  - lists are joined without repeats (genres, studios, actors; "Saika Kawakita" and "Kawakita Saika" are one person,
    with the role from one file and the photo from the other);
  - when two say different things (two plots), both are kept, Media Vault's first, so you delete the extra rather than
    lose it;
  - the files it replaces are copied to Media Vault's backups (backups/nfo), and a movie.nfo is folded in and
    removed when it belongs to that video alone.
- **New .nfo files hold only what Media Vault reads,** each with a note on its format.
- **The JAV code sits right next to its label** in View More.

### 1.5.2
- **One What's new button.** Release notes is folded into it: with an update waiting it shows what the update brings,
  otherwise what your version brought, with a link to the release page.
- **Backups can be renamed and deleted.** Name a backup ("Before the big cleanup") to keep it for good: only unnamed
  ones make way for new ones. Delete asks once more before it removes a backup. Every backup is listed now, with its
  date and size.
- **New .nfo files list every block in Kodi's format,** each with a note on its format and an example: titles,
  description, dates (YYYY-MM-DD), ratings and age rating, genres, tags, countries, studios, directors, writers,
  actors, box set, ids, pictures, trailer, playback and file details. Blocks Media Vault reads are marked [used]; the
  rest are there for Kodi, Jellyfin, Emby or Plex. Media Vault ignores the notes, so they can stay.
- **Actors in .nfo files.** `<actor>` blocks (name, role, order, photo link) fill a title's cast: when the source has
  none, and whenever you Read .nfo. They join the same actor pages as everyone else, and a photo link becomes their
  picture if they have none. Media Vault's own .nfo files list the cast it knows.
- **.nfo files written by hand are read more kindly.** "Drama / Comedy" or "Drama, Comedy" in one genre tag is two
  genres, and a date as 2024/03/15 or just 2024 works too.

### 1.5.1
- **Fewer, better automatic tags.** Folders that sort by date (2017, 1 Jan, 2017-03, March 2017), folders named by a
  code (SONE-360) and a title's own long folder name no longer become tags; the decade tag still shows the year.
  Existing tags are worked out again once, at the first start.
- **Insights: the tag list scrolls and has a filter.** Hidden tags come first, then yours (blue), then the ones from
  folder and file names (grey, without "auto:").

### 1.5.0
- **No more subtab row of single films.** A tab whose subfolders each hold one video (a folder per film, like
  Movies/Avatar (2026)/) no longer shows a row with one subtab per film. Subfolders that group videos (English,
  Japanese; series; artists) keep their subtabs.
- **One actor, one page.** Sites give the same actress different ids (r18.dev, TMDB, one you added), so her page
  and the titles count missed some of her films. Now every id under the same name (any case or word order) counts
  as one person: the right number of titles, everywhere.
- **Fix actor.** On an actor's page, *Fix* searches TMDB, AniList and ThePornDB at once (plus the ids they already
  have in your vault) and you pick who they are. Every title of theirs is linked to that person for good, also when
  titles are scraped again later, and their details and photo come from the site you picked.
- **Add actor searches every site too.** As you type a name, matches from TMDB, AniList and ThePornDB appear under
  your own library's, with their photo. Picking one adds them with that site's details.
- **Gallery images and cast faces show they can be clicked.** On hover a picture leans in with a *View* mark, and a
  face lifts with its ring lit.
- **Fix Scraped Data reads in full on hover.** A long title glides sideways like the cards do, and a long synopsis
  scrolls down through the rest at reading speed, then returns. With reduce motion on, a tooltip shows it whole.
- **Fix Scraped Data: the picked results have their own band** above Cancel and Next, wrapping onto more lines, so
  they no longer run under the buttons.
- **Fixed: IMDb years read "04 J".** OMDb gives dates as "04 Jun 2004"; they are now read as dates (titles already
  saved that way are corrected).
- **The Box sets pill is kept per tab.** Turning box sets off in one tab leaves the others as they were, and each tab
  remembers its choice. Settings › Library › Box sets is the default for tabs you have not changed.

### 1.4.9
- **Actor pages.** Click a face (or a name) in a title's Cast for their page:
  - a full-size photo, their details (born, birthplace, known for, and more from their site), other names,
    a biography, and links to their page on the web;
  - every title of theirs in your vault, newest first, with the part they play; click one to open it;
  - in-vault numbers at a glance: titles, how many you have watched, total running time.
  Details come from the site the actor was found on (TMDB, AniList, ThePornDB, or r18.dev for names and photo), once a
  month, and are kept for offline use. *Change photo* is on the page now; hovering a face no longer picks a photo.
- **Videos open full screen.** Esc or F goes back to a window. Prefer a window? Settings › Playback ›
  *Open videos full screen*.
- **What's new, before and after an update.** About & Updates has a *What's new* button beside Download & install, with
  the release notes of every version since yours. After an update, the first start shows "What's New in v…" once.

### 1.4.8
- **Fixed: a fresh install would not open** ("no such table: settings", issue #1). Since 1.4.0 the first start read a
  setting before the library database was set up. It now starts on the setup screen, including on a PC where an
  earlier version already failed once.
- **First-start tour.** After setup, a short walk-through lights up each part of the library in turn: tabs,
  Add folder, search and filters, a poster and View More, Insights and Settings. Skip it any time (Esc), or take it
  again from Settings › Help › *Take the tour*.
- **README and roadmap** brought up to date, with screenshots and animations.

### 1.4.7
- **.nfo files kept in step, both ways.** In a folder with *Save .nfo files beside the videos* ticked:
  - an edit in Media Vault (title, description, genres, studios, or Fix Scraped Data) goes into the title's .nfo at once;
  - a .nfo you add or edit is read in as soon as you save it (Media Vault's own writes are not read back);
  - only the tags Media Vault keeps change: actors, ratings, ids and anything else in the file stay as they are.
- **View More: Show in folder** opens File Explorer with the video selected, and **Open .nfo** (or **Create .nfo**)
  sits beside it at the top. Read .nfo and Update .nfo stay under the description.
- **JAV films show their code** (SONE-360) under the title; a click copies it.
- **Long titles scroll faster on hover** (about twice as fast, with shorter pauses).
- **Fixed: Gallery images open again when clicked, and Fix Scraped Data's tiles can be picked again.** 1.4.6's
  drag-to-scroll layer sat over those rows and took the clicks. Dragging a row is gone; the ‹ › buttons stay.
- **The Gallery and Cast rows show their scroll bar while you hover them** (Continue Watching and Fix Scraped Data's
  rows too), when there is more to see.

### 1.4.6
- **.nfo files from your scraped data.** Tick *Save .nfo files beside the videos* in a folder's What to scrape, and every
  film gets a `.nfo` (title, description, date, genres, studios, box set, code) as it is scraped or with Fetch missing.
  A `.nfo` that is already there, yours or edited, is never replaced. **Create .nfo files** in Configure does a whole
  folder at once; View More's **Update .nfo** writes the details you see now (after you change them in Media Vault).
- **Titles are translated too.** A Japanese title is put into English when scraped (the Japanese stays as the original
  title), and View More's **Translate to English** does the title and the description.
- **See a translation before you choose it.** In Fix Scraped Data, a Japanese title or description has **Translate**:
  the English shows on the tile (*English · Preview*), and *Show original* switches back. The one you see is the one
  applied.
- **DVD case from the whole cover.** Fix Scraped Data has a *DVD case (whole cover)* row for r18.dev results: pick it
  and the sleeve becomes the case's front, spine and back. The Poster row now shows the front, as it is saved, not
  the whole sleeve.
- **Cast, Gallery, Continue Watching and other sideways rows scroll with a plain mouse:** the ‹ › buttons that show at
  their ends on hover. The up/down wheel still scrolls the page.
- **Windows open at their top.** View More (for each title, and each film of a box set), Configure, Settings and the
  other windows no longer open scrolled to wherever they were left. Configure's subfolder list still keeps its place
  while you tick and untick.
- **Descriptions from .nfo files.** A `.nfo` beside a video (`<video name>.nfo`, or `movie.nfo` in its folder; the
  Kodi / Jellyfin / Javinizer format) is read when the folder is scanned or with Fetch missing. Its description wins over
  the scraped one, it fills whatever the online source left empty, and a file no source knows (an FC2 video, say) takes
  its title and details from it.
- **Make your own .nfo.** View More › Synopsis › **Create .nfo** writes a template beside the video, filled with what
  Media Vault knows, and opens it in your text editor. Edit it, save, then **Read .nfo**.
- **Japanese descriptions in English.** A description in Japanese (scraped, or a .nfo's `<originalplot>` when it has no
  English `<plot>`) is translated when it is saved, and View More has **Translate to English** for any Japanese
  description. With a DeepL key (free at deepl.com, Settings › Integrations & APIs) DeepL translates; without one,
  Google Translate. Only the description is sent. Turn it off in the same place.
- **Gallery images can be box art.** In View More, open an image in the Gallery and choose **Use as box art**:
  - **Whole cover**: a sleeve with back, spine and front side by side is cut into all three faces of the DVD case.
  - **Front, Back, Spine or Disc**: the crop editor opens on the image so you can frame that face.
- **Sharper JAV images from r18.dev.** DVD editions' Gallery stills were 120 x 90 thumbnails; they are now the large
  stills (about 800 px, the most DMM publishes). The whole DVD sleeve (2184 px) comes first in the Gallery, so
  *Use as box art › Whole cover* gives the case its real back and spine.
- **r18.dev no longer skips titles with "HTTP 429".** Media Vault asks it one title at a time, about a second apart, and
  waits and asks again when it says it is busy. Fetch missing on a big JAV folder takes a couple of minutes.
- **Download images again for one folder**, in its Configure window next to Fetch missing (Settings › Library still
  does every folder). Use it on a JAV folder scraped before this update to replace its small images; yours are kept.

### 1.4.5
- **A tab inside another tab's folder now gets its videos.** Adding `IRL\JAV` as its own tab used to say it scanned
  the files but show nothing, because they still belonged to the IRL tab. Now the inner tab takes them over, with their
  tags, notes and watch history, and fills in their details from its own source. The outer tab leaves that folder alone.
- **r18.dev understands Javinizer-style names.** Files named by DMM content id (`BIGC00005.mkv`, `h_1292coa00001.mkv`)
  are matched directly, and a file without a code in its name is matched by its folder's (`BIGC-005 - Riasu Mizutani -
  .../video.mkv`). A name like `fcz0202d` is no longer guessed at.
- **Configure:** ticking or unticking a subfolder keeps the list where you were instead of jumping to the top.

### 1.4.4: JAV details from r18.dev
- **A new details source: JAV · r18.dev.** Set a folder to it in its Configure window. No account or key is needed.
  Each file is matched by the code in its name (`SONE-763.mp4`, `ssis001.mkv`, `[S1] SONE-763-C 4K.mkv`), and gets
  its title (English, with the Japanese original), release date, studio and label, genres, actresses with their photos,
  sample stills for the Gallery, and the series as a box set. The cover is the front of the DVD sleeve, at up to
  1034 x 1468.
- **Fix Scraped Data** finds r18.dev results when you search for a code, and takes a pasted r18.dev link.

### 1.4.3: fast with big libraries
- **Tabs open at once, even with thousands of videos.** A 6,000-video tab used to freeze the window for about a
  second on every switch; the cards are now built without looking up every picture first, and the pictures of the
  cards on screen are found as they are drawn.
- **Pictures are ready before you get to them.** After updating, Media Vault prepares a card-sized copy of every
  cover and thumbnail in the background (a "Preparing pictures" bar shows the first time; it takes a few minutes for a
  big library) and keeps the first screen of every tab in memory. Cards show up almost at once as you scroll, and going back
  to a tab is instant. Up to about 1 GB of memory is used for pictures.
- **Artists and other folder-card tabs** load each folder's pictures as it scrolls near, not all at once.
- The log notes how long each tab took to build, to track down any slowness.

1.4.2 also brought everything from 1.4.0 and 1.4.1:

### New
- **Watch away from home.** Settings › Streaming › Remote access lets your iPhone or another computer reach Media
  Vault through Tailscale, with a password, a link that stays the same, a QR code and a step-by-step guide. On an
  iPhone, *Add to Home Screen* makes it an app.
- **Videos convert as they stream.** Files a phone or browser cannot play (MKV, HEVC, surround Opus...) are converted
  on the fly to 1080p, 720p or 480p, on your graphics card when it can. Add ffmpeg in Settings › About & Updates ›
  Components. Converted pieces live in a temporary folder and are deleted on their own.
- **The phone pages, redone in Frosted Glass.** Frosted header, tabs and panels over the cover art.
  - Resume where you stopped, on the phone or on the PC: your place is saved as you watch, and a video counts as
    watched at 92 %, just like on the PC. Tabs that do not track watched videos stay that way.
  - Continue Watching row, search, series and box-set pages with every episode, and the next episode starts by itself.
  - Folder tabs such as Artists show a card per folder, with your folder pictures.
  - Subtitles: .srt and .vtt files next to the video, and text subtitles inside the file (with ffmpeg).
- **Frosted Glass player controls.** The title floats in a glass capsule, the control bar and volume are glass, and
  the volume that drops down from the top stretches like liquid as you change it. Prefer the old look? Settings ›
  Playback › *Frosted Glass player controls* switches back to Classic at once.
- **Pop-up windows grow with the window.** Settings, View More and the other sheets scale up, contents and all, on a
  big window or screen.

### Fixed
- The View More DVD carousel turns smoothly: the box leaving the middle no longer blinks.
- A converted stream survives a pause of up to 15 minutes, and leftovers from a crash are cleared at the next start.
