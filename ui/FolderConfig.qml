// Configure one library folder: its tab, where it shows, scraping (TMDB or AniList, and what to fetch), tagging,
// and removing it. Opened from Settings > Library > Configure. Every change applies at once.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Sheet {
    id: root
    property int folderId: -1
    property var f: ({})
    maxWidth: 1180
    maxHeight: 860
    scrolls: false
    title: f.name ? "Configure “" + f.name + "”" : "Configure folder"
    sub: f.path || ""
    signal changed()

    property string discordMode: "show"
    function load() {
        f = Backend.directories().find(function(d) { return d.id === folderId }) || ({})
        discordMode = Backend.discordPrivacy().folders[String(folderId)] || "show"
    }
    property var subs: []           // its subfolders, tree order: {rel, name, depth, videos, excluded, inherited}
    property bool subsBusy: false
    function loadSubs() { subsBusy = true; Backend.listSubfolders(folderId) }
    Connections {
        target: Backend
        function onSubfoldersReady(id, rows) {
            if (id !== root.folderId)
                return
            // a tick or untick reads the list again: keep the place you were at instead of jumping to the top
            var y = root.subs.length ? subList.contentY : 0
            root.subs = rows
            root.subsBusy = false
            Qt.callLater(function() { subList.contentY = Math.max(0, Math.min(y, subList.contentHeight - subList.height)) })
        }
    }
    function show(id, source) { folderId = id; subs = []; load(); open(source); loadSubs() }
    function after() { load(); changed() }

    component Caption: Text { color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10; Layout.topMargin: 10 }
    component Note: Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11 }

    // toggles and settings on the left, the subfolder list on the right: each scrolls on its own
    RowLayout {
        anchors.fill: parent
        spacing: 22
        Flickable {
            id: leftFlick
            Layout.fillWidth: true
            Layout.preferredWidth: 600
            Layout.fillHeight: true
            contentHeight: leftCol.implicitHeight + 8
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            SmoothWheel { view: leftFlick; step: 160 }
            ScrollBar.vertical: ScrollBar {}
            ColumnLayout {
                id: leftCol
                width: leftFlick.width - 14
                spacing: 10
                Caption { text: "TAB"; Layout.topMargin: 0 }
                Field {
                    Layout.fillWidth: true
                    text: root.f.name || ""
                    placeholderText: "Tab name (empty: the folder's own name)"
                    onEditingFinished: if (text !== root.f.name) { text = Backend.renameTab(root.folderId, text); root.after() }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    Note { text: "Moved this folder, or its drive letter changed?" }
                    GlassButton { small: true; label: "Change location\u2026"; onClicked: { root.close(); Backend.movePlaces() } }
                }
                Caption { text: "WHERE IT SHOWS" }
                Toggle { Layout.fillWidth: true; text: "Show in the All tab"; hint: "Its own tab always shows it"
                    checked: root.f.inAll === true; onToggled: { Backend.toggleHidden("all_dirs", String(root.folderId)); root.after() } }
                Toggle { Layout.fillWidth: true; text: "Count in Insights"; hint: "Watch time and top genres"
                    checked: root.f.inInsights === true; onToggled: { Backend.toggleHidden("insights_dirs", String(root.folderId)); root.after() } }
                Toggle { Layout.fillWidth: true; text: "Private tab"; hint: "Hidden everywhere until you sign in (needs a sign-in in Settings \u203A Privacy & Services \u203A Lock)"
                    checked: root.f.private === true
                    onToggled: { Backend.toggleHidden("private_dirs", String(root.folderId)); root.after(); checked = Qt.binding(function() { return root.f.private === true }) } }

                Caption { text: "LAYOUT" }
                // how this tab shows its titles: DVD cases (the grid or the shelf) or wide video cards
                Toggle { Layout.fillWidth: true; text: "Landscape thumbnails"; hint: "16:9 video cards in this tab instead of DVD cases (pick a frame with Choose thumbnail)"
                    checked: root.f.landscape === true; onToggled: { Backend.setTabLandscape(root.folderId, checked); root.after() } }
                Toggle { Layout.fillWidth: true; text: "Open on folder cards"; hint: "A card per subfolder (an artist) with All videos first; a card opens its videos"
                    checked: root.f.folders === true; onToggled: { Backend.toggleHidden("folders_dirs", String(root.folderId)); root.after() } }
                Toggle { Layout.fillWidth: true; text: "Subtabs from subfolders"; hint: "All, then one per subfolder (English, Japanese\u2026) above the catalog. Not shown when each subfolder holds just one film"
                    checked: root.f.subtabs !== false; onToggled: { Backend.toggleHidden("nosubtab_dirs", String(root.folderId)); root.after() } }
                Toggle { Layout.fillWidth: true; text: "Box sets from Part 1 / Ep 1 names"
                    hint: "Videos named the same apart from Part 1, P1, Episode 1, Ep 1 or E1 (in the same subfolder) become one box set"
                    checked: root.f.partSets === true; onToggled: { Backend.toggleHidden("partsets_dirs", String(root.folderId)); root.after() } }

                Caption { text: "WATCHING" }
                Toggle { Layout.fillWidth: true; text: "Track watched"; hint: "Off: no progress bars, ticks or Unwatched filter in this tab"
                    checked: root.f.trackWatched !== false; onToggled: { Backend.toggleHidden("nowatch_dirs", String(root.folderId)); root.after() } }
                Toggle { Layout.fillWidth: true; text: "Continue Watching row"; hint: "Part-watched titles above this tab's catalog"
                    checked: root.f.continueRow === true; onToggled: { Backend.toggleHidden("continue_dirs", String(root.folderId)); root.after() } }
                Toggle { Layout.fillWidth: true; text: "Recently Added row"; hint: "Titles added in the last 30 days"
                    checked: root.f.recentRow === true; onToggled: { Backend.toggleHidden("recent_dirs", String(root.folderId)); root.after() } }

                Caption { text: "SCRAPING" }
                Toggle { id: scrapeOn; Layout.fillWidth: true; text: "Scrape the web for this folder"; hint: "Off for home videos: nothing about them leaves this PC"
                    checked: root.f.scrape === true; onToggled: { Backend.setScrape(root.folderId, checked); root.after() } }
                // where details come from: the choice, its note under it
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    enabled: scrapeOn.checked
                    opacity: enabled ? 1 : 0.4
                    Rectangle {
                        id: sourceSeg
                        readonly property var choices: [["tmdb", "Movies & TV · TMDB"], ["anilist", "Anime · AniList"], ["tpdb", "Adult · TPDB"], ["r18", "JAV · r18.dev"]]
                        readonly property int at: Math.max(0, choices.findIndex(function(c) { return c[0] === (root.f.source || "tmdb") }))
                        Layout.fillWidth: true; Layout.maximumWidth: 600; implicitHeight: 34; radius: 10; color: "#99000000"; border.color: Theme.line
                        Rectangle { width: (parent.width - 6) / sourceSeg.choices.length; height: parent.height - 6; y: 3; radius: 8; color: Theme.text
                            x: 3 + sourceSeg.at * width
                            Behavior on x { NumberAnimation { duration: 240 * Theme.motion; easing.type: Easing.OutCubic } } }
                        Row {
                            anchors { fill: parent; margins: 3 }
                            Repeater {
                                model: sourceSeg.choices
                                Item {
                                    width: parent.width / sourceSeg.choices.length; height: parent.height
                                    Text { anchors.centerIn: parent; text: modelData[1]; font.pixelSize: 12; font.weight: Font.Bold
                                        color: sourceSeg.at === index ? Theme.black : Theme.muted }
                                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                        onClicked: if (sourceSeg.at !== index) { Backend.setSource(root.folderId, modelData[0]); root.after() } }
                                }
                            }
                        }
                    }
                    Note { text: root.f.source === "anilist" ? "AniList needs no key, and understands “[Group] Show - 07” file names."
                               : root.f.source === "tpdb" ? "Needs a ThePornDB token (Settings › Privacy & Services › Integrations). Matches by file name and file hash; the site is the box set."
                               : root.f.source === "r18" ? "No key needed. Matches by the code in the file name (SONE-763.mp4); the front of the DVD sleeve is the cover."
                               : "Needs a TMDB key (Settings › Privacy & Services › Integrations); OMDb fills in when TMDB has nothing." }
                }
                Text { text: "WHAT TO SCRAPE"; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10; opacity: scrapeOn.checked ? 1 : 0.4 }
                ScrapeParts { Layout.fillWidth: true; enabled: scrapeOn.checked; selected: root.f.parts || []
                    onEdited: (csv) => { Backend.setScrapeParts(root.folderId, csv); root.f.parts = csv.split(",") } }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12
                    Note { text: "New files follow these choices. For titles already here, Fetch missing adds what they lack (age ratings, original titles, actors, covers, discs, box sets, genres, Gallery) and leaves titles and your edits alone. Download images again replaces this folder's scraped covers and Gallery; yours are kept." }
                    ColumnLayout {
                        spacing: 6
                        GlassButton { small: true; label: "Fetch missing"; enabled: scrapeOn.checked; opacity: enabled ? 1 : 0.4
                            Layout.alignment: Qt.AlignRight; onClicked: Backend.fetchMissing(root.folderId) }
                        GlassButton { small: true; label: "Download images again"; enabled: scrapeOn.checked; opacity: enabled ? 1 : 0.4
                            Layout.alignment: Qt.AlignRight; onClicked: Backend.redownloadFolderImages(root.folderId) }
                        GlassButton { small: true; label: "Create .nfo files"; Layout.alignment: Qt.AlignRight
                            tip: "A .nfo beside every film here that has none, from its details (yours are kept). Tick Save .nfo files above to make them as titles are scraped"
                            onClicked: Backend.createFolderNfos(root.folderId) }
                        GlassButton {      // two clicks: it replaces every .nfo in the folder
                            id: rewriteBtn
                            property bool asking: false
                            small: true; Layout.alignment: Qt.AlignRight
                            label: asking ? "Reset them all?" : "Reset .nfo files"
                            tip: "Make every film's .nfo again with only what MediaVault reads, combined with the .nfo files already there (nothing is lost; the old files go to MediaVault's backups)"
                            onClicked: {
                                if (!asking) { asking = true; rewriteReset.restart(); return }
                                asking = false
                                Backend.rewriteFolderNfos(root.folderId)
                            }
                            Timer { id: rewriteReset; interval: 4000; onTriggered: rewriteBtn.asking = false }
                        }
                    }
                }

                Caption { text: "TAGGING" }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12
                    Note { text: "Tags from this folder's sub-folders and file names, its age ratings and your rules (Tag Manager), worked out again for every title here. Tags you added yourself stay." }
                    GlassButton { small: true; label: "Re-tag this folder"; onClicked: Backend.retag(root.folderId) }
                }

                Caption { text: "DISCORD" }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    Note { text: "What Discord may show while you watch something from this folder (when Discord status is on in Settings \u203A Privacy & Services \u203A Integrations)." }
                    Repeater {
                        model: [["show", "Title"], ["generic", "\u201CWatching a video\u201D"], ["off", "Nothing"]]
                        Pill { label: modelData[1]; accent: Theme.blue; selected: root.discordMode === modelData[0]
                            onClicked: { Backend.setDiscordFolder(root.folderId, modelData[0]); root.discordMode = modelData[0] } }
                    }
                }

                Caption { text: "REMOVE" }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12
                    Note { text: removeBtn.armed ? "Click again to remove. The files stay on your drive; only the tab and what MediaVault knows about them go."
                                                 : "Takes the tab out of MediaVault. Your files are never deleted." }
                    GlassButton {
                        id: removeBtn
                        property bool armed: false
                        small: true
                        label: armed ? "Remove for good" : "Remove folder…"
                        glyphColor: Theme.red
                        onClicked: { if (!armed) { armed = true; disarm.restart(); return } armed = false; Backend.removeFolder(root.folderId); root.changed(); root.close() }
                        Timer { id: disarm; interval: 4000; onTriggered: removeBtn.armed = false }
                    }
                }
            }
        }
        Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.line }
        ColumnLayout {
            // a fixed width (its long note would otherwise make it take the whole window)
            Layout.fillWidth: false
            Layout.preferredWidth: Math.max(300, Math.min(420, root.width * 0.32))
            Layout.maximumWidth: Layout.preferredWidth
            Layout.fillHeight: true
            spacing: 10
            Caption { Layout.topMargin: 0; text: "SUBFOLDERS" + (root.f.leftOut ? "  \u00B7  " + root.f.leftOut + " LEFT OUT" : "") }
            Note { text: "Untick a subfolder to leave it out: its titles leave this tab, scans, scraping and the watcher. Their tags, notes and watch history are kept for when you tick it again." }
            Rectangle {
                id: subBox
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: 10
                color: "transparent"
                border.color: Theme.line
                Row {
                    anchors.centerIn: parent
                    spacing: 8
                    visible: root.subs.length === 0
                    Spinner { size: 14; color: Theme.blue; running: root.subsBusy; visible: root.subsBusy; anchors.verticalCenter: parent.verticalCenter }
                    Text { color: Theme.faint; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter
                        text: root.subsBusy ? "Reading the folder\u2026" : "No subfolders: every video sits in the folder itself" }
                }
                ListView {
                    id: subList
                    anchors { fill: parent; margins: 4 }
                    clip: true
                    model: root.subs
                    boundsBehavior: Flickable.StopAtBounds
                    SmoothWheel { view: subList; step: 120 }
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        id: row
                        required property var modelData
                        readonly property bool on: !modelData.excluded && !modelData.inherited
                        width: ListView.view.width
                        height: 32
                        radius: 7
                        color: hit.containsMouse && !modelData.inherited ? Theme.fillHover : "transparent"
                        opacity: modelData.inherited ? 0.4 : 1
                        Rectangle {
                            id: box
                            x: 10 + row.modelData.depth * 20
                            anchors.verticalCenter: parent.verticalCenter
                            width: 16; height: 16; radius: 4
                            color: row.on ? Theme.blue : "transparent"
                            border.color: row.on ? Theme.blue : Theme.muted
                            border.width: 1.5
                            Behavior on color { ColorAnimation { duration: Theme.motion ? 120 : 0 } }
                            Text { anchors.centerIn: parent; text: "\u2713"; color: "white"; font.pixelSize: 11; font.bold: true
                                visible: row.on; scale: row.on ? 1 : 0.6
                                Behavior on scale { NumberAnimation { duration: Theme.motion ? 160 : 0; easing.type: Easing.OutBack } } }
                        }
                        Text {
                            anchors { left: box.right; leftMargin: 10; right: count.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
                            text: row.modelData.name
                            elide: Text.ElideMiddle
                            color: row.on ? Theme.text : Theme.muted
                            font.pixelSize: 13
                        }
                        Text {
                            id: count
                            anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                            text: row.modelData.videos === 1 ? "1 video" : row.modelData.videos + " videos"
                            color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10
                        }
                        MouseArea {
                            id: hit
                            anchors.fill: parent
                            hoverEnabled: true
                            enabled: !row.modelData.inherited
                            cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: {
                                Backend.setSubfolderIncluded(root.folderId, row.modelData.rel, !row.on)
                                root.after(); root.loadSubs()
                            }
                        }
                    }
                }
            }
        }
    }
}
