import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts
import QtMultimedia

Item {
    id: dash
    property int currentTab: -1
    property string currentTabName: "All"
    readonly property bool overlayOpen: filterSheet.isOpen || detail.visible || picker.visible || settings.visible || insightsSheet.visible || folderSheet.visible || folderConfig.isOpen || tagManager.isOpen
    // content column: the page uses the whole window at any size (more columns as it widens), with margins that grow a little
    readonly property real gutter: width < 1100 ? 24 : width < 1900 ? 32 : 48

    // ---- the ONE preview player (singleton). It is re-pointed at whichever card is hovered.
    MediaPlayer {
        id: standby
        audioOutput: AudioOutput { muted: true }
        property real startMs: 0
        property bool jumped: false
        // play as soon as the file opens; jump 20 % in once its length is known (some files only report it late)
        onMediaStatusChanged: {
            if ((mediaStatus === MediaPlayer.LoadedMedia || mediaStatus === MediaPlayer.BufferedMedia) && playbackState !== MediaPlayer.PlayingState && source != "") {
                jumped = false
                play()
            }
            if (mediaStatus === MediaPlayer.InvalidMedia) console.warn("hover preview: cannot open " + source + ": " + errorString)
        }
        onDurationChanged: jumpIn()
        onSeekableChanged: jumpIn()
        onPlaybackStateChanged: jumpIn()
        function jumpIn() {
            if (jumped || !seekable || duration <= 0 || playbackState !== MediaPlayer.PlayingState) return
            jumped = true
            startMs = duration * 0.2
            standby.setPosition(startMs)
        }
        onErrorOccurred: (error, message) => console.warn("hover preview: " + message + " (" + source + ")")
        onPositionChanged: if (jumped && standby.position > startMs + 15000) standby.setPosition(startMs)     // 15 second loop
    }
    property var previewOwner: null
    function startPreview(output, url) {
        if (!dash.hoverPreview) return
        standby.stop()
        standby.videoOutput = output
        standby.source = url
        previewOwner = output
    }
    // an overlay (View More, Settings...) opened over the grid: a hover preview must not keep decoding behind it
    onOverlayOpenChanged: if (overlayOpen && previewOwner) { standby.stop(); standby.source = ""; previewOwner = null }
    function stopPreview(output) {
        if (previewOwner === output) { standby.stop(); standby.source = ""; previewOwner = null }
    }

    // ---- Play: the cover opens, the screen fades to black, then the player starts. The black stays until the
    // player has taken over, and fades away again when playback ends (or if it never starts).
    property string phase: ""              // "" | "launching" | "playing"
    property string launchKey: ""          // the card whose cover is opening
    property real launchT: 0
    property var pendingStart: null
    // a card's Play: asks "resume or start over" first when it was stopped part-way (Settings > Playback)
    function playCard(k) {
        var at = Backend.resumeLabel(k)
        if (at === "") { launch(function() { Backend.play(k) }, k); return }
        resumeAsk.ask(at, function(again) { dash.launch(function() { Backend.playFrom(k, again) }, k) })
    }
    function launch(start, cardKey, lead) {
        if (phase !== "") return
        phase = "launching"
        launchKey = cardKey || ""
        pendingStart = start
        launchLead.duration = (lead || 0) * Theme.motion          // the View More box first turns to face you
        launchAnim.restart()
    }
    function landed() {                    // the player is up: reset everything behind the black, then lift it
        launchWatchdog.stop()
        phase = "playing"
        launchKey = ""; launchT = 0
        detail.dismiss()
        curtainOut.restart()               // the player is its own window now, so the library shows again behind it
    }
    function reveal() {                    // back from the player, or it never started
        launchWatchdog.stop()
        launchAnim.stop()
        phase = ""
        launchKey = ""; launchT = 0
        detail.dismiss()
        curtainOut.restart()
    }
    SequentialAnimation {
        id: launchAnim
        PauseAnimation { id: launchLead }
        ParallelAnimation {
            NumberAnimation { target: dash; property: "launchT"; from: 0; to: 1; duration: 700 * Theme.motion; easing.type: Easing.OutCubic }
            SequentialAnimation {
                PauseAnimation { duration: 250 * Theme.motion }
                NumberAnimation { target: curtain; property: "opacity"; to: 1; duration: 450 * Theme.motion; easing.type: Easing.InOutQuad }
            }
        }
        ScriptAction { script: { launchWatchdog.restart(); dash.pendingStart() } }
    }
    NumberAnimation { id: curtainOut; target: curtain; property: "opacity"; to: 0; duration: 500 * Theme.motion; easing.type: Easing.OutCubic }
    Timer { id: launchWatchdog; interval: 8000; onTriggered: dash.reveal() }   // nothing played (missing file, no core)
    Connections {
        target: Player
        function onStateChanged() {
            if (dash.phase === "launching" && Player.state.active === true) dash.landed()
        }
        function onClosed() { if (dash.phase !== "") dash.reveal() }
        function onError(message) { if (dash.phase !== "") dash.reveal() }
    }

    // ---- animated themes: the page glow eases toward the colour of what you are looking at
    property bool animatedTheme: Backend.setting("animated_theme") !== "0"
    property color glow: Theme.blue
    Behavior on glow { ColorAnimation { duration: 900 * Theme.motion; easing.type: Easing.InOutQuad } }
    property string billboardArt: ""
    function tintTo(url) {
        if (!animatedTheme) return
        var c = url ? Backend.tintOf(url) : ""
        glow = c !== "" ? c : Theme.blue
    }
    Connections { target: settings; function onVisibleChanged() { if (!settings.visible) { dash.hoverPreview = Backend.setting("hover_preview") !== "0"; dash.animatedTheme = Backend.setting("animated_theme") !== "0"; if (!dash.animatedTheme) dash.glow = Theme.blue
        dash.showContinue = Backend.setting("continue_watching") !== "0"; dash.showRecent = Backend.setting("recently_added") !== "0" } } }

    // ---- search, sort, filters, grid / shelf
    property string query: ""
    property string sort: "title"
    property string genre: ""
    property string quality: ""
    property bool unwatched: false
    readonly property bool boxSets: Backend.boxSetsOn           // per tab (the pill), Settings has the default
    // a tab shows DVD cases (the grid, or the shelf) or Landscape cards with 16:9 thumbnails: chosen per tab
    readonly property bool landscape: searchMode ? searchLayout === "landscape" : Backend.landscape
    readonly property bool shelfView: (searchMode ? searchLayout === "shelf" : shelf) && !landscape
    readonly property int cardW: landscape ? 300 : 180
    readonly property int cardH: landscape ? 169 : 270
    // the two rows above the catalog: on or off from the filter bar (also in Settings > Library, and per tab)
    property bool showContinue: Backend.setting("continue_watching") !== "0"
    property bool showRecent: Backend.setting("recently_added") !== "0"
    function toggleRow(which) {
        if (which === "continue") { showContinue = !showContinue; Backend.setSetting("continue_watching", showContinue ? "1" : "0") }
        else { showRecent = !showRecent; Backend.setSetting("recently_added", showRecent ? "1" : "0") }
        Backend.reload()
    }
    property bool hoverPreview: Backend.setting("hover_preview") !== "0"    // Settings › Appearance
    property int tabDragFrom: -1          // tab being dragged (index), where it would land, and its width
    property int tabDragTo: -1
    property real tabDragW: 0
    property bool shelf: false
    // ---- the Search page: the grid shows SearchResults (every tab, films on their own) under your filters
    property bool searchMode: false
    property string searchLayout: Backend.setting("search_layout") || "grid"
    property var searchSpec: ({})
    property int searchCount: 0
    property var searchFacets: ({})
    function swapGrid(on) {                       // the grid's model changes: no recycled card carries over
        grid.swapping = true
        searchMode = on
        Qt.callLater(function() { grid.swapping = false })
    }
    function openSearch(spec) {
        selClear(); keyNav = false
        searchFacets = Backend.searchFacets()
        searchSpec = spec || {}
        Backend.searchLayout(searchLayout === "shelf", searchLayout === "landscape")
        Backend.runSearch(searchSpec)
        swapGrid(true)
        grid.userScrolled = false; grid.positionViewAtBeginning()
    }
    function editSearch(spec) { searchSpec = spec; searchRun.restart() }
    function exitSearch() { swapGrid(false); selClear(); grid.userScrolled = false; grid.positionViewAtBeginning() }
    function setSearchLayout(v) {
        if (v === searchLayout) return
        dash.stagger = true; staggerOff.restart()
        searchLayout = v; Backend.setSetting("search_layout", v)
        Backend.searchLayout(v === "shelf", v === "landscape")
    }
    property var opts: ({})
    property var searchField: null
    property var toolsRow: null                  // sort, filters and search (the tour points at them)
    property string mark: ""              // "favourite" / "watchlist": show only those
    readonly property bool filtered: query !== "" || genre !== "" || quality !== "" || unwatched || sort !== "title" || mark !== ""
    function applyView() { Backend.setView(query, sort, genre, quality, unwatched) }
    function setMark(kind) { mark = mark === kind ? "" : kind; Backend.setMarkFilter(mark, "") }
    function clearView() { query = ""; sort = "title"; genre = ""; quality = ""; unwatched = false; if (mark !== "") setMark(mark); applyView() }

    // ---- selecting several cards: Ctrl-click adds one, Shift-click a range; then one click acts on all of them
    property var selection: ({})
    property int selAnchor: -1
    readonly property int selCount: Object.keys(selection).length
    function selKeys() { return Object.keys(selection) }
    function selToggle(key, idx) {
        var s = Object.assign({}, selection)
        if (s[key]) delete s[key]; else s[key] = true
        selection = s; selAnchor = idx
    }
    function selRange(idx) {
        var s = Object.assign({}, selection)
        grid.model.keysBetween(selAnchor < 0 ? idx : selAnchor, idx).forEach(function(k) { s[k] = true })
        selection = s
    }
    function selClear() { selection = ({}); selAnchor = -1 }
    // a click on a card: the menu (right), the selection (Ctrl, Shift, or while selecting), else what it normally does
    function cardClicked(m, key, idx, item, row, normal) {
        if (m.button === Qt.RightButton) { cardMenu.show(key, idx, item, m.x, m.y, row); return }
        if (m.modifiers & Qt.ShiftModifier) { selRange(idx); return }
        if ((m.modifiers & Qt.ControlModifier) || selCount > 0) { selToggle(key, idx); return }
        normal()
    }
    Shortcut { sequences: [StandardKey.SelectAll]; enabled: !dash.overlayOpen && grid.activeFocus
        onActivated: { dash.selAnchor = 0; dash.selRange(grid.count - 1) } }

    // ---- keyboard and controller (Settings > Playback > Controls remaps both): arrows move a focus ring over the cards, Space
    // opens View More, Enter plays, Tab / Shift+Tab change tabs, Esc steps back. A controller button arrives here as
    // the key its action is bound to (utils/gamepad.py).
    property bool keyNav: false
    function openTab(id, name, locked) {
        if (locked) { Backend.requestPrivate(id); return }        // private: sign in first
        if (dash.searchMode) { dash.exitSearch(); if (id === dash.currentTab) return }   // a tab leaves the Search page
        if (id === dash.currentTab) return
        dash.selClear()
        dash.stagger = true; staggerOff.restart()
        dash.currentTab = id; dash.currentTabName = name
        Backend.selectTab(id); grid.keptY = -1; grid.userScrolled = false; grid.positionViewAtBeginning()
        if (keyNav) grid.currentIndex = 0
    }
    function stepTab(by) {
        var tabs = Backend.tabOrder().filter(function(t) { return !t.locked || t.id === dash.currentTab })
        if (tabs.length < 2) return
        var i = tabs.findIndex(function(t) { return t.id === dash.currentTab })
        var t = tabs[(Math.max(0, i) + by + tabs.length) % tabs.length]
        openTab(t.id, t.name, false)
    }
    // what the grid (or anything else on the page) did not take
    function pageKey(e) {
        if (overlayOpen || cardMenu.opened) return
        var a = Backend.keyAction(e.key, e.modifiers)
        if (a === "nextTab" || a === "prevTab") { stepTab(a === "nextTab" ? 1 : -1); e.accepted = true }
        else if (a === "back" && selCount > 0) { selClear(); e.accepted = true }
        else if (a === "back" && Backend.folderMode && Backend.subtab !== "") { openFolder(""); e.accepted = true }
        else if (["up", "down", "left", "right", "viewMore", "play"].indexOf(a) >= 0 && !grid.activeFocus) {
            grid.forceActiveFocus(); keyNav = true
            if (grid.currentIndex < 0) grid.currentIndex = 0
            e.accepted = true
        }
    }
    Keys.onPressed: (e) => pageKey(e)
    // a folder-cards tab (Artists): its cards first; a card opens that folder's videos
    readonly property bool folderHome: Backend.folderMode && Backend.subtab === ""
    property int folderCardW: Math.max(110, Math.min(420, Number(Backend.setting("folder_card_size")) || 260))
    function subName(rel) { return rel === "*" ? "All videos" : rel === "~" ? "Unsorted" : rel }
    function openFolder(rel) {
        dash.selClear(); dash.stagger = true; staggerOff.restart()
        Backend.selectSubtab(rel); grid.keptY = -1; grid.userScrolled = false; grid.positionViewAtBeginning()
    }
    function setShelf(on) { shelf = on; stagger = true; staggerOff.restart(); grid.keptY = -1; Backend.setShelf(on); grid.keptY = -1; grid.userScrolled = false; grid.positionViewAtBeginning() }
    Timer { id: searchDebounce; interval: 160; onTriggered: dash.applyView() }
    Timer { id: searchRun; interval: 60; onTriggered: Backend.runSearch(dash.searchSpec) }
    Connections { target: Backend; function onSearchCountChanged(n) { dash.searchCount = n } }
    // Spotlight: Ctrl+K (or Ctrl+Space) from anywhere in the library; Esc leaves the Search page
    Shortcut { sequences: ["Ctrl+K", "Ctrl+Space"]; enabled: !dash.overlayOpen; onActivated: spotlight.open() }
    Shortcut { sequences: ["Esc"]; enabled: dash.searchMode && !dash.overlayOpen && !spotlight.visible && dash.selCount === 0; onActivated: dash.exitSearch() }
    Shortcut { sequences: [StandardKey.Find]; onActivated: if (dash.searchField) { grid.contentY = grid.originY; dash.searchField.forceActiveFocus() } }
    Component.onCompleted: { opts = Backend.viewOptions(); if (Backend.setting("tour_pending") === "1") tourDelay.start(); Qt.callLater(notePlace) }
    Connections { target: Library; function onModelReset() { dash.opts = Backend.viewOptions() } }

    // ---- tab change: the new cards fade up in a quick cascade (30 ms apart, first 14 only)
    property bool stagger: false
    Timer { id: staggerOff; interval: 700; onTriggered: dash.stagger = false }

    // ---- theme change: snapshot the window, switch colours underneath, fade the snapshot out (like macOS)
    function switchTheme(id) {
        if (Theme.motion === 0) { Backend.setSetting("theme", id); return }
        dash.grabToImage(function(result) {
            themeShot.source = result.url
            themeShot.opacity = 1
            Backend.setSetting("theme", id)
            themeFade.restart()
        })
    }

    // ---- content (blurred while an overlay is open)
    Item {
        id: content
        anchors.fill: parent
        layer.enabled: dash.overlayOpen
        layer.effect: MultiEffect { blurEnabled: true; blurMax: 40; blur: 0.7 * (picker.visible || settings.visible ? 1 : detail.f) }

        Rectangle { anchors.fill: parent; color: Theme.black }
        Rectangle {          // the glow: a wash of colour from the top, fading into the page
            anchors { left: parent.left; right: parent.right; top: parent.top }
            height: parent.height * 0.75
            visible: dash.animatedTheme
            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.rgba(dash.glow.r, dash.glow.g, dash.glow.b, 0.26) }
                GradientStop { position: 0.45; color: Qt.rgba(dash.glow.r, dash.glow.g, dash.glow.b, 0.08) }
                GradientStop { position: 1.0; color: "transparent" }
            }
        }

        // ---- virtual grid: delegates are created only for what is visible, and recycled.
        // Billboard, insights and the catalog title ride in the header so the whole page scrolls as one.
        GridView {
            id: grid
            // columns of 180 px cards whose outer edges line up with the billboard; the gap absorbs the slack
            readonly property real span: dash.width - 2 * dash.gutter
            readonly property int itemW: dash.shelfView ? 30 : dash.cardW   // a poster, a spine on the shelf, or a wide card
            readonly property int minGap: dash.shelfView ? 5 : 20
            readonly property int columns: Math.max(1, Math.floor((span + minGap) / (itemW + minGap)))
            readonly property int gap: columns > 1 ? Math.floor((span - columns * itemW) / (columns - 1)) : Math.floor(span - itemW)
            property bool userScrolled: false
            anchors { fill: parent; topMargin: topBar.height; leftMargin: dash.gutter - gap / 2; rightMargin: dash.gutter - gap / 2 }
            clip: true
            model: dash.searchMode ? SearchResults : Library
            cellWidth: itemW + gap
            cellHeight: dash.shelfView ? 276 : dash.cardH + (dash.landscape ? 92 : 74)
            onMovementStarted: userScrolled = true
            cacheBuffer: 900
            // cards are recycled while scrolling, but never across the Search page and a tab: a card kept from one
            // came back in the other showing what it showed before (off for the switch empties the pool)
            property bool swapping: false
            reuseItems: !swapping
            focus: true
            keyNavigationEnabled: false                 // moves go through the bindings (Settings > Playback > Controls)
            currentIndex: -1
            highlightFollowsCurrentItem: true
            Keys.onPressed: (e) => {
                var a = Backend.keyAction(e.key, e.modifiers)
                var moves = { up: moveCurrentIndexUp, down: moveCurrentIndexDown, left: moveCurrentIndexLeft, right: moveCurrentIndexRight }
                if (moves[a]) {
                    if (currentIndex < 0 || !dash.keyNav) { currentIndex = Math.max(0, currentIndex) } else moves[a]()
                    dash.keyNav = true
                    positionViewAtIndex(currentIndex, GridView.Contain)
                    e.accepted = true
                } else if (a === "viewMore" && currentItem) { dash.keyNav = true; currentItem.openBox(); e.accepted = true }
                else if (a === "play" && currentItem) { dash.keyNav = true; currentItem.playNow(); e.accepted = true }
                else if (a === "back" && dash.selCount === 0 && dash.keyNav) { dash.keyNav = false; e.accepted = true }
                else dash.pageKey(e)                      // tabs, and Esc clearing a selection
            }
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { parent: content; x: content.width - width; y: grid.y; height: grid.height }
            SmoothWheel { id: gridWheel; view: grid; onScrolled: grid.userScrolled = true }
            // while the page moves, cards sliding under a still pointer do not light up, tilt or start a preview
            readonly property bool scrolling: gridWheel.gliding || moving
            // filters: cards that go fade out, then the rest slide together; cards that come back first open their
            // gaps, then fade in rising, one after another. Fast; nothing at all with reduced motion.
            remove: Transition {
                enabled: Theme.motion > 0
                ParallelAnimation {
                    NumberAnimation { property: "appear"; to: 0; duration: 150; easing.type: Easing.InCubic }
                    NumberAnimation { property: "scale"; to: 0.92; duration: 150; easing.type: Easing.InCubic }
                }
            }
            removeDisplaced: Transition {
                enabled: Theme.motion > 0
                SequentialAnimation {
                    PauseAnimation { duration: 110 }
                    NumberAnimation { properties: "x,y"; duration: 260; easing.type: Easing.OutCubic }
                }
            }
            addDisplaced: Transition {
                enabled: Theme.motion > 0
                NumberAnimation { properties: "x,y"; duration: 240; easing.type: Easing.OutCubic }
            }
            add: Transition {
                enabled: Theme.motion > 0
                id: addIn
                SequentialAnimation {
                    PropertyAction { property: "appear"; value: 0 }
                    PropertyAction { property: "scale"; value: 1 }
                    // after the gaps have opened, one after another
                    PauseAnimation { duration: 200 + Math.min(14, Math.max(0, addIn.ViewTransition.index - (addIn.ViewTransition.targetIndexes[0] || 0))) * 24 }
                    NumberAnimation { property: "appear"; to: 1; duration: 240; easing.type: Easing.OutCubic }
                }
            }

            // a filter, the sort or the Box sets switch rebuilds the list, and a rebuilt GridView starts at its top:
            // remember where the page was and go back there (as far as the new, maybe shorter, list allows).
            // Switching tabs and Grid / Shelf still start at the top on purpose (they call positionViewAtBeginning).
            property real keptY: -1
            Connections {
                target: grid.model
                function onModelAboutToBeReset() { grid.keptY = grid.contentY - grid.originY }
                function onModelReset() { if (grid.keptY > 0) Qt.callLater(grid.restoreY) }
                function onRowsInserted() { settle.restart() }
                function onRowsRemoved() { settle.restart() }
            }
            // once a filter's animation is over, every card must be whole and in its cell. A transition cut short
            // (Qt stops it where it is) can leave one faded, shrunk or stranded: put those right.
            Timer { id: settle; interval: 1000; onTriggered: grid.settle() }
            function settle() {
                var kids = contentItem.children
                for (var i = 0; i < kids.length; i++) {
                    var c = kids[i]
                    if (c.cellIndex === undefined || !c.visible) continue
                    if (c.cellIndex < 0) { c.appear = 0; continue }          // removed, but never let go
                    var x = (c.cellIndex % columns) * cellWidth, y = Math.floor(c.cellIndex / columns) * cellHeight
                    if (Math.abs(c.x - x) > 0.5 || Math.abs(c.y - y) > 0.5) { c.x = x; c.y = y }
                    if (c.scale !== 1) c.scale = 1
                    if (c.appear !== 1 && !dash.stagger) c.appear = 1
                }
            }
            function restoreY() {
                if (keptY <= 0) return
                forceLayout()
                userScrolled = true                     // keeps the header's "stay at the top" rule out of the way
                contentY = originY + Math.min(keptY, Math.max(0, contentHeight - height))
                keptY = -1
            }

            header: Column {
                width: grid.width
                leftPadding: grid.gap / 2
                rightPadding: grid.gap / 2
                topPadding: 24
                spacing: 24
                // the billboard and insights size themselves after the first layout; keep the page at its top
                // until the person scrolls, otherwise the grid holds its first row still and the header slides up
                onHeightChanged: if (!grid.userScrolled) Qt.callLater(grid.positionViewAtBeginning)

                // ---- the Search page: your search and filters instead of the banner and the tab's rows
                SearchPanel {
                    visible: dash.searchMode
                    width: grid.span
                    pageWidth: dash.width
                    spec: dash.searchSpec
                    facets: dash.searchFacets
                    count: dash.searchCount
                    layout: dash.searchLayout
                    onEdited: (spec) => dash.editSearch(spec)
                    onBack: dash.exitSearch()
                    onLayoutPicked: (v) => dash.setSearchLayout(v)
                    onPickFilters: (kind) => { filterSheet.facets = dash.searchFacets; filterSheet.begin(dash.searchSpec, kind) }
                }

                // ---- recommended carousel: random titles from the selected tab, a new one every 7 s
                Rectangle {
                    id: billboard
                    readonly property var slides: Backend.billboard.items || []
                    readonly property int count: slides.length
                    readonly property bool compact: width < 900
                    readonly property real pad: compact ? 28 : 44
                    // hold still while the person reads, or while the app is out of sight
                    readonly property bool hold: hover.hovered || dash.overlayOpen || Qt.application.state !== Qt.ApplicationActive
                    property int index: 0
                    property string currentKey: ""
                    property real progress: 0
                    property real textH: 0
                    function go(i) {    // reads slides.length, not count: count may not have caught up yet
                        var n = slides.length
                        if (n === 0) { tick.stop(); return }
                        index = (i + n) % n
                        currentKey = slides[index].key
                        dash.billboardArt = slides[index].art || ""
                        dash.tintTo(dash.billboardArt)
                        progress = 0
                        if (n > 1) tick.restart(); else tick.stop()
                    }
                    function fit() {    // tallest text block of all slides: the card does not jump between slides
                        var m = 0
                        for (var i = 0; i < texts.count; i++) if (texts.itemAt(i)) m = Math.max(m, texts.itemAt(i).implicitHeight)
                        textH = m
                    }
                    // a library refresh keeps the slide you are looking at; a new tab starts at the first
                    onSlidesChanged: {
                        var at = 0
                        for (var i = 0; i < slides.length; i++) if (slides[i].key === currentKey) at = i
                        go(at)
                        Qt.callLater(fit)
                    }
                    NumberAnimation {
                        id: tick
                        target: billboard; property: "progress"; from: 0; to: 1
                        duration: 7000; easing.type: Easing.Linear
                        paused: running && billboard.hold
                        onFinished: billboard.go(billboard.index + 1)
                    }
                    HoverHandler { id: hover }

                    visible: count > 0 && !dash.searchMode
                    width: grid.span
                    // as tall as the width suggests, but never shorter than kicker + tallest text block (no overlap)
                    height: visible ? Math.round(Math.max(Math.min(520, width * 0.36), textH + 2 * pad + 22 + 20)) : 0
                    radius: 16
                    color: Theme.black
                    border.color: Theme.line
                    clip: true
                    // rounded picture: art, scrims and the progress bar are masked so the corners stay round
                    Item {
                        id: bbArt
                        anchors.fill: parent
                        visible: false
                        layer.enabled: true
                        Repeater {
                            model: billboard.slides
                            Image {
                                anchors.fill: parent
                                source: modelData.art
                                fillMode: Image.PreserveAspectCrop
                                asynchronous: true
                                sourceSize.width: 1600
                                opacity: index === billboard.index ? 0.85 : 0
                                Behavior on opacity { NumberAnimation { duration: 600 * Theme.motion; easing.type: Easing.InOutQuad } }
                            }
                        }
                        Rectangle {   // left-to-right scrim (black/95 -> black/60 -> clear)
                            anchors.fill: parent
                            gradient: Gradient {
                                orientation: Gradient.Horizontal
                                GradientStop { position: 0.0; color: "#F2000000" }
                                GradientStop { position: 0.5; color: "#99000000" }
                                GradientStop { position: 1.0; color: "#00000000" }
                            }
                        }
                        Rectangle {   // bottom-up scrim into the page colour
                            anchors.fill: parent
                            gradient: Gradient {
                                GradientStop { position: 0.0; color: "#66000000" }
                                GradientStop { position: 0.5; color: "#00000000" }
                                GradientStop { position: 1.0; color: Theme.graphite }
                            }
                        }
                    }
                    Item { id: bbMask; anchors.fill: parent; visible: false; layer.enabled: true
                        Rectangle { anchors.fill: parent; radius: billboard.radius; color: "black" } }
                    MultiEffect { source: bbArt; anchors.fill: bbArt; maskEnabled: true; maskSource: bbMask }
                    // time to the next slide. Outside the masked picture above: inside it, the moving bar made Qt
                    // redraw the whole picture and its mask every frame. Inset by the corner radius, so the
                    // rounded corners need no mask.
                    Rectangle {
                        visible: billboard.count > 1
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: billboard.radius; rightMargin: billboard.radius }
                        height: 4
                        color: "#CC000000"
                        Rectangle {
                            width: parent.width * billboard.progress; height: parent.height
                            gradient: Gradient {
                                orientation: Gradient.Horizontal
                                GradientStop { position: 0.0; color: Theme.blue }
                                GradientStop { position: 0.6; color: Theme.green }
                            }
                        }
                    }
                    Rectangle { anchors.fill: parent; radius: parent.radius; color: "transparent"; border.color: Theme.line }

                    // kicker
                    Rectangle {
                        x: billboard.compact ? 28 : 48; y: billboard.pad
                        height: 22; radius: 11; width: kick.implicitWidth + 20; color: "#33FFFFFF"
                        Text { id: kick; anchors.centerIn: parent; text: "RECOMMENDED IN " + dash.currentTabName.toUpperCase()
                            color: "#FFFFFF"; font.family: Theme.mono; font.pixelSize: 11; font.weight: Font.Bold }
                    }
                    // one text block per slide; they cross-fade and sit on the bottom edge
                    Repeater {
                        id: texts
                        model: billboard.slides
                        ColumnLayout {
                            readonly property bool current: index === billboard.index
                            anchors { left: parent.left; bottom: parent.bottom; leftMargin: billboard.compact ? 28 : 48; bottomMargin: billboard.pad }
                            width: Math.min(680, billboard.width - 2 * anchors.leftMargin - (billboard.count > 1 ? 130 : 0))
                            spacing: 12
                            opacity: current ? 1 : 0
                            visible: opacity > 0
                            enabled: current
                            transform: Translate { y: current ? 0 : 8 }
                            Behavior on opacity { NumberAnimation { duration: 300 * Theme.motion; easing.type: Easing.OutCubic } }
                            onImplicitHeightChanged: billboard.fit()
                            Text {
                                Layout.fillWidth: true
                                text: modelData.title
                                color: "#FFFFFF"
                                font.pixelSize: billboard.compact ? 34 : 46
                                font.weight: Font.ExtraBold
                                font.letterSpacing: billboard.compact ? -1.0 : -1.4
                                lineHeight: 1.08
                                wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                            }
                            Text {      // original title, small, under the one shown
                                Layout.fillWidth: true
                                Layout.topMargin: -6
                                visible: (modelData.subtitle || "") !== ""
                                text: modelData.subtitle || ""
                                color: "#CCFFFFFF"; font.pixelSize: billboard.compact ? 14 : 16; font.weight: Font.Medium
                                elide: Text.ElideRight
                            }
                            Text {
                                Layout.fillWidth: true
                                visible: text !== ""
                                text: modelData.meta
                                color: "#B3FFFFFF"
                                font.family: Theme.mono; font.pixelSize: 12
                                elide: Text.ElideRight
                            }
                            Text {
                                Layout.fillWidth: true
                                visible: text !== ""
                                text: modelData.synopsis
                                color: "#D9FFFFFF"
                                font.pixelSize: billboard.compact ? 14 : 15
                                lineHeight: 1.45
                                wrapMode: Text.Wrap; maximumLineCount: billboard.compact ? 2 : 3; elide: Text.ElideRight
                            }
                            RowLayout {
                                Layout.topMargin: 6
                                spacing: 12
                                GlassButton { label: "Watch Now"; glyph: "\u25B6"; primary: true; implicitHeight: 46; onClicked: dash.playCard(modelData.key) }
                                GlassButton { id: moreInfo; label: "More Info"; glyph: "\u24D8"; glyphColor: Theme.blue; implicitHeight: 46
                                    onClicked: detail.open(modelData.key, moreInfo.mapToItem(detail, 0, 0, moreInfo.width, moreInfo.height), "button") }
                            }
                        }
                    }
                    // previous / position / next
                    Row {
                        visible: billboard.count > 1
                        anchors { right: parent.right; bottom: parent.bottom; rightMargin: billboard.compact ? 24 : 40; bottomMargin: billboard.pad + 7 }
                        spacing: 10
                        Repeater {
                            model: [-1, 1]
                            Rectangle {
                                width: 32; height: 32; radius: 16
                                color: navArea.containsMouse ? "#E6000000" : "#99000000"
                                border.color: Theme.line
                                scale: navArea.pressed ? 0.94 : 1
                                Behavior on scale { NumberAnimation { duration: 120 * Theme.motion } }
                                Text { anchors.centerIn: parent; anchors.verticalCenterOffset: -1; text: modelData < 0 ? "\u2039" : "\u203A"; color: "#FFFFFF"; font.pixelSize: 20 }
                                MouseArea { id: navArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: billboard.go(billboard.index + modelData) }
                            }
                        }
                    }
                    Text {
                        visible: billboard.count > 1
                        anchors { right: parent.right; bottom: parent.bottom; rightMargin: (billboard.compact ? 24 : 40) + 84; bottomMargin: billboard.pad + 15 }
                        text: (billboard.index + 1) + " / " + billboard.count
                        color: "#CCFFFFFF"; font.family: Theme.mono; font.pixelSize: 12
                    }
                }

                // ---- Continue Watching: what you stopped part-way, newest first (Settings > Library, or per tab)
                // ---- and Recently Added: the newest titles (a click opens View More)
                Repeater {
                  model: 2
                  Column {
                    id: continueRow
                    readonly property bool resumes: index === 0
                    readonly property var rows: (resumes ? Backend.continueWatching : Backend.recentlyAdded) || []
                    visible: rows.length > 0 && !dash.searchMode
                    width: grid.span
                    spacing: 10
                    Item {
                        width: parent.width; height: rowTitle.implicitHeight
                        Text { id: rowTitle; text: continueRow.resumes ? "Continue Watching" : "Recently Added"; color: "#FFFFFF"; font.pixelSize: 16; font.weight: Font.ExtraBold; font.letterSpacing: -0.3 }
                        Text { anchors { right: parent.right; verticalCenter: rowTitle.verticalCenter }
                            text: "Hide"; color: hideArea.containsMouse ? Theme.text : Theme.faint; font.pixelSize: 12
                            MouseArea { id: hideArea; anchors.fill: parent; anchors.margins: -6; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: dash.toggleRow(continueRow.resumes ? "continue" : "recent") }
                            Tip { visible: hideArea.containsMouse; text: "Turn it back on with the pill in the filters" } }
                    }
                    ListView {
                        id: continueList
                        width: parent.width; height: 96
                        orientation: ListView.Horizontal
                        interactive: false                      // the grid's wheel passes over the row
                        SideWheel { view: continueList }
                        SideWheel { view: continueList; shift: true }
                        SideArrows { id: continueListArrows; view: continueList }
                        ScrollBar.horizontal: ScrollBar { policy: continueListArrows.hovered && continueListArrows.more ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded }
                        spacing: 12
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: continueRow.rows
                        delegate: Rectangle {
                            id: cw
                            width: 300; height: 88; radius: 12
                            color: cwArea.containsMouse ? Theme.fillHover : Theme.slate
                            border.color: cwArea.containsMouse ? "#40FFFFFF" : Theme.line
                            Behavior on color { ColorAnimation { duration: 140 * Theme.motion } }
                            scale: cwArea.pressed ? 0.98 : 1
                            Behavior on scale { NumberAnimation { duration: 140 * Theme.motion; easing.type: Easing.OutCubic } }
                            Rectangle { id: cwArt; x: 8; y: 8; width: 48; height: 72; radius: 6; color: Theme.graphite; clip: true
                                Image { anchors.fill: parent; source: modelData.poster; fillMode: Image.PreserveAspectCrop; asynchronous: true
                                    sourceSize.width: 96; sourceSize.height: 144 } }
                            Column {
                                anchors { left: cwArt.right; leftMargin: 12; right: cwPlay.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
                                spacing: 5
                                Text { width: parent.width; text: modelData.title; color: Theme.text; font.pixelSize: 13; font.weight: Font.Bold; elide: Text.ElideRight }
                                Text { width: parent.width; text: modelData.note; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10; elide: Text.ElideRight }
                                Rectangle { width: parent.width; height: 4; radius: 2; color: Theme.fill
                                    Rectangle { width: Math.max(parent.height, parent.width * modelData.progress); height: parent.height; radius: 2; color: Theme.green
                                        visible: modelData.progress > 0 }
                                    visible: continueRow.resumes }
                            }
                            Rectangle { id: cwPlay; anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                                width: 34; height: 34; radius: 17; color: cwArea.containsMouse ? Theme.text : Qt.rgba(1, 1, 1, 0.10)
                                Behavior on color { ColorAnimation { duration: 140 * Theme.motion } }
                                Text { anchors.centerIn: parent; anchors.horizontalCenterOffset: 1; text: continueRow.resumes ? "\u25B6" : "\u203A"; font.pixelSize: continueRow.resumes ? 12 : 18
                                    color: cwArea.containsMouse ? Theme.black : Theme.text } }
                            MouseArea { id: cwArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                onClicked: (m) => {
                                    var k = modelData.key
                                    if (m.button === Qt.RightButton) { cardMenu.show(k, -1, cw, m.x, m.y, { done: false, fav: false, watch: false }); return }
                                    if (continueRow.resumes) dash.launch(function() { Backend.play(k) }, k)      // this row means "resume"
                                    else detail.open(k, cw.mapToItem(detail, 0, 0, cw.width, cw.height), "button")
                                } }
                        }
                    }
                    Item { width: 1; height: 6 }
                  }
                }

                // ---- catalog title, search, view toggle, sort and filters
                Item {
                    visible: !dash.searchMode
                    width: grid.span
                    height: catalogCol.implicitHeight + 14
                    Column {
                        id: catalogCol
                        anchors { left: parent.left; right: parent.right; top: parent.top }
                        spacing: 10
                        Row {
                            spacing: 12
                            Text { id: catalogTitle; text: dash.currentTabName + (Backend.subtab !== "" ? " \u203A " + dash.subName(Backend.subtab) : "") + (dash.folderHome ? "" : dash.shelfView ? " Shelf" : " Catalog"); color: "#FFFFFF"; font.pixelSize: 20; font.weight: Font.ExtraBold; font.letterSpacing: -0.4
                                elide: Text.ElideRight; width: Math.min(implicitWidth, catalogCol.width - 140) }
                            Text { anchors.baseline: catalogTitle.baseline; color: "#66FFFFFF"; font.family: Theme.mono; font.pixelSize: 12
                                text: dash.folderHome ? folderGrid.shown + (folderGrid.shown === 1 ? " folder" : " folders")
                                                      : grid.count + (grid.count === 1 ? " title" : " titles") }
                        }
                        // subtabs: the tab's first-level subfolders (Movies > All, English, Japanese). A pill slides to the one chosen
                        Item {
                            id: subtabBar
                            readonly property var rows: Backend.subtabs
                            readonly property string current: Backend.subtab
                            width: parent.width
                            height: 34
                            visible: rows.length > 0 && !Backend.folderMode
                            Flickable {
                                id: subFlick
                                anchors.fill: parent
                                contentWidth: subRow.width; contentHeight: height
                                flickableDirection: Flickable.HorizontalFlick
                                boundsBehavior: Flickable.StopAtBounds
                                interactive: false                       // the page's wheel passes over it (SideWheel scrolls it)
                                clip: true
                                SideWheel { view: subFlick }
                                SideWheel { view: subFlick; shift: true }
                                SideArrows { id: subFlickArrows; view: subFlick }
                                Rectangle {
                                    id: subPill
                                    property Item at: null
                                    x: at ? at.x : 0; width: at ? at.width : 0
                                    y: 2; height: 30; radius: 10
                                    color: "#26FFFFFF"; border.color: "#1FFFFFFF"
                                    visible: at !== null
                                    Behavior on x { enabled: subPill.ready; NumberAnimation { duration: 280 * Theme.motion; easing.type: Easing.OutCubic } }
                                    Behavior on width { enabled: subPill.ready; NumberAnimation { duration: 280 * Theme.motion; easing.type: Easing.OutCubic } }
                                    property bool ready: false
                                }
                                Row {
                                    id: subRow
                                    spacing: 2
                                    Repeater {
                                        model: [{ rel: "", name: "All", count: -1 }].concat(subtabBar.rows)
                                        Item {
                                            id: st
                                            readonly property bool on: modelData.rel === subtabBar.current
                                            width: stRow.implicitWidth + 24; height: 34
                                            onOnChanged: if (on) { subPill.at = st; subFlick.reveal(st) }
                                            Component.onCompleted: if (on) { subPill.at = st; Qt.callLater(function() { subPill.ready = true }) }
                                            Row {
                                                id: stRow
                                                anchors.centerIn: parent
                                                spacing: 6
                                                Text { text: modelData.name; font.pixelSize: 13; font.weight: st.on ? Font.Bold : Font.DemiBold
                                                    color: st.on ? "#FFFFFF" : stHover.hovered ? "#D9FFFFFF" : "#8CFFFFFF"
                                                    Behavior on color { ColorAnimation { duration: 160 * Theme.motion } } }
                                                Text { visible: modelData.count >= 0; anchors.baseline: parent.children[0].baseline
                                                    text: modelData.count; color: st.on ? "#99FFFFFF" : "#4DFFFFFF"; font.family: Theme.mono; font.pixelSize: 10 }
                                            }
                                            HoverHandler { id: stHover; cursorShape: Qt.PointingHandCursor }
                                            TapHandler { onTapped: { if (!st.on) { dash.stagger = true; staggerOff.restart(); Backend.selectSubtab(modelData.rel) } } }
                                        }
                                    }
                                }
                                function reveal(it) {                   // keep the chosen one in view on a long row
                                    if (it.x < contentX) contentX = it.x
                                    else if (it.x + it.width > contentX + width) contentX = it.x + it.width - width
                                }
                            }
                        }
                        // a folder-cards tab: on its cards, how they are sorted; inside one, the way back
                        Row {
                            visible: Backend.folderMode
                            spacing: 8
                            GlassButton { small: true; visible: Backend.subtab !== ""; glyph: "\u2039"; label: "All " + dash.currentTabName.toLowerCase()
                                tip: "Back to the cards (Esc)"; onClicked: dash.openFolder("") }
                            Repeater {
                                model: dash.folderHome ? [["name", "A\u2013Z"], ["count", "Most videos"], ["recent", "Newest"]] : []
                                Pill { height: 32; label: modelData[1]; accent: Theme.blue
                                    selected: Backend.folderSort === modelData[0]; onClicked: Backend.setFolderSort(modelData[0]) }
                            }
                            // card size: small squares to see many folders at once, big ones to see the pictures
                            Row {
                                visible: dash.folderHome
                                spacing: 8
                                leftPadding: 10
                                anchors.verticalCenter: parent.verticalCenter
                                Rectangle { width: 10; height: 10; radius: 2; color: "transparent"; border.color: "#99FFFFFF"; anchors.verticalCenter: parent.verticalCenter }
                                Slider {
                                    id: folderSize
                                    width: 140
                                    anchors.verticalCenter: parent.verticalCenter
                                    from: 110; to: 420; stepSize: 10
                                    value: dash.folderCardW
                                    onMoved: dash.folderCardW = value
                                    onPressedChanged: if (!pressed) Backend.setSetting("folder_card_size", String(Math.round(value)))
                                }
                                Rectangle { width: 16; height: 16; radius: 3; color: "transparent"; border.color: "#99FFFFFF"; anchors.verticalCenter: parent.verticalCenter }
                            }
                        }
                        // sort and filters on the left (they wrap on a narrow window); the view switch and search stay on the right
                        // plain anchors, not a RowLayout: a wrapping Flow inside a layout makes Qt re-lay out forever
                        Item {
                            id: toolsRowItem
                            width: parent.width
                            height: Math.max(filterFlow.height, viewTools.height)
                            Component.onCompleted: dash.toolsRow = toolsRowItem
                            Flow {
                                id: filterFlow
                                visible: !dash.folderHome
                                anchors { left: parent.left; right: viewTools.left; rightMargin: 12; top: parent.top }
                                spacing: 8
                                Dropdown { prefix: "Sort: "; options: dash.opts.sorts || []; value: dash.sort; onChosen: (v) => { dash.sort = v; dash.applyView() } }
                                Dropdown { options: dash.opts.genres || []; value: dash.genre; onChosen: (v) => { dash.genre = v; dash.applyView() } }
                                Dropdown { options: dash.opts.qualities || []; value: dash.quality; onChosen: (v) => { dash.quality = v; dash.applyView() } }
                                Pill { height: 32; label: "Unwatched"; visible: Backend.trackWatched; selected: dash.unwatched; accent: Theme.blue; onClicked: { dash.unwatched = !dash.unwatched; dash.applyView() } }
                                Pill { height: 32; label: "\u2665 Favourites"; selected: dash.mark === "favourite"; accent: Theme.red; onClicked: dash.setMark("favourite") }
                                Pill { height: 32; label: "Watchlist"; selected: dash.mark === "watchlist"; accent: Theme.green; onClicked: dash.setMark("watchlist") }
                                Pill { height: 32; label: "Continue Watching"; selected: dash.showContinue; accent: Theme.green; onClicked: dash.toggleRow("continue") }
                                Pill { height: 32; label: "Recently Added"; selected: dash.showRecent; accent: Theme.green; onClicked: dash.toggleRow("recent") }
                                Pill { id: surprisePill; height: 32; label: "\u2684 Surprise me"; selected: false; accent: Theme.blue
                                    onClicked: { var k = Backend.surprise(); if (k !== "") detail.open(k, surprisePill.mapToItem(detail, 0, 0, width, height), "button") } }
                                // box sets on or off, right here (also in Settings > Library)
                                Pill { height: 32; label: "Box sets"; selected: dash.boxSets; accent: Theme.amber
                                    onClicked: Backend.setBoxSets(!dash.boxSets)
                                    Tip { visible: boxSetHover.hovered; delay: 600; text: (dash.boxSets ? "Showing films of a series as one box set" : "Showing every film on its own") + " in this tab" }
                                    HoverHandler { id: boxSetHover } }
                                GlassButton { small: true; label: "Clear"; visible: dash.filtered; onClicked: dash.clearView() }
                            }
                            Row {
                                id: viewTools
                                anchors { right: parent.right; top: parent.top }
                                spacing: 12
                                // Grid | Shelf (DVD cases) | Landscape (16:9 thumbnails). Landscape is kept per tab; Grid / Shelf put
                                // this tab back to DVD cases, and the grid-or-shelf choice is shared by every DVD tab
                                Rectangle {
                                    id: layoutSwitch
                                    visible: !dash.folderHome
                                    readonly property int chosen: dash.landscape ? 2 : dash.shelf ? 1 : 0
                                    implicitWidth: 226; implicitHeight: 32; radius: 10
                                    color: "#99000000"; border.color: Theme.line
                                    Rectangle { width: (parent.width - 6) / 3; height: parent.height - 6; y: 3; radius: 8; color: "#FFFFFF"
                                        x: 3 + layoutSwitch.chosen * width
                                        Behavior on x { NumberAnimation { duration: 260 * Theme.motion; easing.type: Easing.OutCubic } } }
                                    Row {
                                        anchors { fill: parent; margins: 3 }
                                        Repeater {
                                            model: ["Grid", "Shelf", "Landscape"]
                                            Item {
                                                width: parent.width / 3; height: parent.height
                                                Text { anchors.centerIn: parent; text: modelData; font.pixelSize: 12; font.weight: Font.Bold
                                                    color: index === layoutSwitch.chosen ? "#000000" : "#B3FFFFFF" }
                                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                                    onClicked: {
                                                        if (index === layoutSwitch.chosen) return
                                                        dash.stagger = true; staggerOff.restart()
                                                        if (index === 2) { Backend.setTabLandscape(dash.currentTab, true); return }
                                                        if (dash.landscape) Backend.setTabLandscape(dash.currentTab, false)
                                                        if ((index === 1) !== dash.shelf) dash.setShelf(index === 1)
                                                    } }
                                            }
                                        }
                                    }
                                }
                                // search: every word must match (title, synopsis, tags, genres, notes, year, format). Ctrl+F
                                Field {
                                    id: searchField
                                    width: activeFocus || text !== "" ? 280 : 210
                                    Behavior on width { NumberAnimation { duration: 220 * Theme.motion; easing.type: Easing.OutCubic } }
                                    implicitHeight: 32
                                    topPadding: 6; bottomPadding: 6; leftPadding: 30
                                    placeholderText: dash.folderHome ? "Search " + dash.currentTabName.toLowerCase() : "Search library"
                                    text: dash.query
                                    onTextEdited: { dash.query = text; searchDebounce.restart() }
                                    Keys.onEscapePressed: { text = ""; dash.query = ""; dash.applyView(); grid.forceActiveFocus() }
                                    Component.onCompleted: dash.searchField = searchField
                                    Text { x: 11; anchors.verticalCenter: parent.verticalCenter; text: "\u2315"; color: Theme.faint; font.pixelSize: 14 }
                                }
                                                    }
                        }
                        // the cards: favourites first; search filters them by name. Right-click: picture, favourite
                        Grid {
                            id: folderGrid
                            visible: dash.folderHome
                            width: parent.width
                            // as many columns as fit, their outer edges in line with the page
                            columns: Math.max(1, Math.floor((width + 20) / (dash.folderCardW + 20)))
                            columnSpacing: columns > 1 ? Math.floor((width - columns * dash.folderCardW) / (columns - 1)) : 0
                            rowSpacing: 22
                            readonly property var shownCards: (Backend.folderCards || []).filter(function(c) {
                                return dash.query === "" || c.kind !== "folder" || c.name.toLowerCase().indexOf(dash.query.toLowerCase()) >= 0 })
                            readonly property int shown: shownCards.filter(function(c) { return c.kind === "folder" }).length
                            // where this grid sits in the scrolling content (read again on every scroll): the cards
                            // load their pictures only once they come near the screen, not all 100+ at once
                            readonly property real topInView: { grid.contentY; grid.height; return folderGrid.mapToItem(grid.contentItem, 0, 0).y }
                            Repeater {
                                model: dash.folderHome ? folderGrid.shownCards : []
                                FolderCard { id: fcard; width: dash.folderCardW; info: modelData
                                    property bool seen: false
                                    readonly property bool near: folderGrid.topInView + y < grid.contentY + grid.height + 600
                                                                 && folderGrid.topInView + y + height > grid.contentY - 600
                                    onNearChanged: if (near) seen = true
                                    Component.onCompleted: if (near) seen = true
                                    load: seen
                                    onOpen: dash.openFolder(modelData.rel)
                                    onMenu: (item, x, y) => folderMenu.show(modelData, item, x, y) }
                            }
                        }
                    }
                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
                }
                Item { width: 1; height: 1 }
            }

            footer: Item {
                width: grid.width
                height: grid.count === 0 && !dash.folderHome ? 300 : 40
                Column {
                    visible: grid.count === 0 && !dash.folderHome
                    anchors.centerIn: parent
                    spacing: 10
                    Rectangle { anchors.horizontalCenter: parent.horizontalCenter; width: 48; height: 48; radius: 16; color: Theme.fill; border.color: Theme.line
                        Text { anchors.centerIn: parent; text: "⌕"; color: Theme.faint; font.pixelSize: 22 } }
                    Text { anchors.horizontalCenter: parent.horizontalCenter; text: dash.filtered || dash.searchMode ? "No titles match" : "Nothing here yet"; color: "#FFFFFF"; font.pixelSize: 16; font.weight: Font.Bold }
                    Text { anchors.horizontalCenter: parent.horizontalCenter; color: Theme.faint; font.pixelSize: 13
                        text: dash.searchMode ? "Try fewer words or filters." : dash.filtered ? "Try fewer words, or clear the filters." : "Add a folder, or give the scan a moment." }
                    GlassButton { anchors.horizontalCenter: parent.horizontalCenter; small: true; visible: !dash.searchMode
                        label: dash.filtered ? "Clear search and filters" : "Add folder"; glyph: dash.filtered ? "" : "+"
                        onClicked: dash.filtered ? dash.clearView() : Backend.pickFolder() }
                }
            }

            delegate: Item {
                id: cell
                width: grid.cellWidth
                height: grid.cellHeight
                z: pointerIn || opening > 0 ? 2 : 0   // the lifted / opening card draws over its neighbours
                property bool pointerIn: false        // immediate: border, lift, parallax
                property bool hovered: false          // after the 500 ms linger: preview video
                readonly property bool previewing: hovered && dash.previewOwner === vo && standby.playbackState === MediaPlayer.PlayingState
                // while its box is out in the View More sheet, the card itself is not there
                readonly property bool lifted: detail.visible && detail.fromCard && detail.itemKey === key
                readonly property real opening: key === dash.launchKey ? dash.launchT : 0
                // parallax: where the pointer is over the poster (tx, ty: -1..1), and where the tilt is now (px, py).
                // Every frame the tilt closes a share of the gap, scaled by the real frame time: smooth at any
                // pointer speed (a spring restarted on each mouse event stutters when the pointer moves slowly).
                property real tx: 0
                property real ty: 0
                property real px: 0
                property real py: 0
                FrameAnimation {
                    running: Theme.motion > 0 && (Math.abs(cell.tx - cell.px) > 0.0005 || Math.abs(cell.ty - cell.py) > 0.0005)
                    onTriggered: {
                        var k = 1 - Math.exp(-Math.min(frameTime, 0.05) * 12)
                        cell.px += (cell.tx - cell.px) * k
                        cell.py += (cell.ty - cell.py) * k
                    }
                }
                onTxChanged: if (Theme.motion === 0) px = tx
                onTyChanged: if (Theme.motion === 0) py = ty
                GridView.onPooled: { pointerIn = false; hovered = false; tx = 0; ty = 0; px = 0; py = 0; linger.stop(); dash.stopPreview(vo); rise.stop() }
                GridView.onReused: { pointerIn = false; hovered = false; enter() }
                Component.onCompleted: enter()
                readonly property int cellIndex: index
                readonly property bool picked: dash.selection[key] === true
                readonly property bool ringed: dash.keyNav && GridView.isCurrentItem && grid.activeFocus
                function rowInfo() { return { done: done, fav: favourite, watch: watchlist } }
                function openBox() { if (dash.shelfView) spineHit.openSpine(); else hit.openBox() }
                function playNow() { if (!offline) dash.playCard(key) }
                property real appear: 1
                // a recycled card may come back half-way through a filter animation (faded, shrunk): start it clean
                function enter() { scale = 1; appear = 1; if (dash.stagger && Theme.motion > 0) { appear = 0; rise.restart() } }
                // a new tab: every card fades in rising, quickly, one after another along the rows
                SequentialAnimation {
                    id: rise
                    PauseAnimation { duration: Math.max(0, Math.min(index, 18)) * 22 }
                    NumberAnimation { target: cell; property: "appear"; to: 1; duration: 260; easing.type: Easing.OutCubic }
                }
                opacity: appear
                transform: Translate { y: 22 * (1 - cell.appear) }

                // the open case behind the cover: tray and disc, seen as the cover swings open on Play
                Rectangle {
                    x: box.x; y: box.y; width: box.width; height: box.height
                    visible: cell.opening > 0 && !dash.shelfView && !dash.landscape
                    radius: 12
                    color: "#141416"
                    border.color: Theme.line
                    Disc { anchors.centerIn: parent; width: 164; height: 164; source: disc !== "" ? disc : poster; spin: 300 * cell.opening }
                }

                // box set: two more cases peek out behind the cover, and fan out a little on hover
                Repeater {
                    model: (key || "").indexOf("set:") === 0 && !dash.shelfView && cell.opening === 0 ? 2 : 0     // (a stack of wide cards too)
                    Rectangle {
                        readonly property real fan: cell.pointerIn ? 1 : 0
                        x: box.x + (index + 1) * (7 + 4 * fan); y: box.y - (index + 1) * (5 + 3 * fan)
                        width: box.width; height: box.height; radius: 12
                        rotation: (index + 1) * (1.2 + 1.6 * fan)
                        z: -1 - index
                        color: index === 0 ? "#3A3A3F" : "#2A2A2E"
                        border.color: Theme.lineStrong
                        opacity: (cell.lifted ? 0 : offline ? 0.35 : 1) * (0.9 - 0.2 * index)
                        Behavior on x { NumberAnimation { duration: 260 * Theme.motion; easing.type: Easing.OutQuint } }
                        Behavior on y { NumberAnimation { duration: 260 * Theme.motion; easing.type: Easing.OutQuint } }
                        Behavior on rotation { NumberAnimation { duration: 260 * Theme.motion; easing.type: Easing.OutQuint } }
                    }
                }

                Rectangle {
                    id: box
                    x: grid.gap / 2; y: 8; width: dash.cardW; height: dash.cardH
                    radius: 12
                    color: Theme.slate
                    visible: !dash.shelfView
                    opacity: cell.lifted ? 0 : offline ? 0.35 : 1
                    scale: cell.opening > 0 ? 1 : cell.previewing ? 1.05 : cell.pointerIn ? 1.02 : 1
                    Behavior on scale { NumberAnimation { duration: 220 * Theme.motion; easing.type: Easing.OutCubic } }
                    transform: [
                        // parallax tilt toward the pointer (up to 9 degrees), around the poster's centre
                        Rotation { origin.x: box.width / 2; origin.y: box.height / 2; axis { x: 0; y: 1; z: 0 } angle: (dash.landscape ? 4 : 9) * cell.px * Theme.motion },
                        Rotation { origin.x: box.width / 2; origin.y: box.height / 2; axis { x: 1; y: 0; z: 0 } angle: (dash.landscape ? -4 : -9) * cell.py * Theme.motion },
                        // Play: the cover swings open on its spine (left edge); a Landscape card has no cover to open
                        Rotation { origin.x: 0; origin.y: box.height / 2; axis { x: 0; y: 1; z: 0 } angle: dash.landscape ? 0 : -105 * cell.opening }
                    ]
                    // shadow
                    Rectangle { z: -1; anchors.fill: parent; anchors.topMargin: 10; anchors.margins: -2; radius: 14; color: "#66000000"; opacity: cell.pointerIn ? 1 : 0.6 }

                    Item {
                        id: art
                        anchors.fill: parent
                        visible: false
                        layer.enabled: true
                        // a Landscape card without a wide picture yet: its poster, dimmed and enlarged, behind the poster itself
                        readonly property bool wideMissing: dash.landscape && thumb === ""
                        Image {    // a little larger than the card, and shifted against the tilt: depth inside the frame
                            anchors { fill: parent; margins: -10 }
                            source: (dash.landscape && thumb ? thumb : poster) || ""     // a recycled card has no data for a moment
                            asynchronous: true
                            fillMode: Image.PreserveAspectCrop
                            opacity: art.wideMissing ? 0.35 : 1
                            sourceSize.width: dash.landscape ? 640 : 400; sourceSize.height: dash.landscape ? 360 : 600
                            transform: Translate { x: -8 * cell.px * Theme.motion; y: -8 * cell.py * Theme.motion }
                        }
                        Image {
                            visible: art.wideMissing && poster !== ""
                            anchors { fill: parent; topMargin: 8; bottomMargin: 8 }
                            source: visible ? poster || "" : ""; asynchronous: true
                            fillMode: Image.PreserveAspectFit
                            sourceSize.height: 340
                        }
                        Text { visible: poster === "" && (!dash.landscape || thumb === ""); anchors { fill: parent; margins: 16 } text: title; color: Theme.text; font.pixelSize: 15; font.weight: Font.Bold; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                        Rectangle {    // bottom gloss so badges and buttons stay legible on any poster
                            anchors.fill: parent
                            opacity: cell.pointerIn ? 1 : 0.55
                            Behavior on opacity { NumberAnimation { duration: 200 * Theme.motion } }
                            gradient: Gradient {
                                GradientStop { position: 0.0; color: "#00000000" }
                                GradientStop { position: 0.55; color: "#33000000" }
                                GradientStop { position: 1.0; color: "#E6000000" }
                            }
                        }
                        // light catching the glossy sleeve: a soft band that follows the pointer
                        Rectangle {
                            width: parent.width * 2; height: 140
                            x: -parent.width / 2 + cell.px * 50; y: parent.height * (0.5 + 0.5 * cell.py) - height / 2
                            rotation: -20
                            opacity: cell.pointerIn ? 0.16 * Theme.motion : 0
                            Behavior on opacity { NumberAnimation { duration: 200 * Theme.motion } }
                            gradient: Gradient {
                                GradientStop { position: 0.0; color: "#00FFFFFF" }
                                GradientStop { position: 0.5; color: "#FFFFFFFF" }
                                GradientStop { position: 1.0; color: "#00FFFFFF" }
                            }
                        }
                        Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 4; color: "#99000000"; visible: progress > 0 && !done
                            Rectangle { width: parent.width * progress; height: parent.height; color: Theme.green } }
                        // once the cover has turned past its edge you see its inside, not a mirrored poster
                        Rectangle { anchors.fill: parent; color: Theme.slate; visible: cell.opening > 0.62 }
                    }
                    MultiEffect { source: art; anchors.fill: art; maskEnabled: true; maskSource: posterMask }
                    // the hover preview: its own layer above the poster (not inside the hidden, masked poster layer,
                    // where the video frames never reached the screen), rounded by the same mask
                    Item {
                        anchors.fill: art
                        visible: cell.previewing
                        layer.enabled: visible
                        layer.effect: MultiEffect { maskEnabled: true; maskSource: posterMask }
                        VideoOutput { id: vo; anchors.fill: parent; fillMode: VideoOutput.PreserveAspectCrop }
                    }
                    Rectangle { anchors.fill: parent; radius: 12; color: "transparent"
                        border.color: cell.previewing ? "#66FFFFFF" : cell.pointerIn ? "#33FFFFFF" : Theme.line
                        Behavior on border.color { ColorAnimation { duration: 200 * Theme.motion } } }

                    // selected (blue) or under the keyboard's focus ring (white)
                    Rectangle { anchors.fill: parent; anchors.margins: -3; radius: 15; color: "transparent"; visible: cell.picked || cell.ringed
                        border.width: 3; border.color: cell.picked ? Theme.blue : "#FFFFFF" }
                    Rectangle { visible: cell.picked; width: 24; height: 24; radius: 12; color: Theme.blue; border.color: "#FFFFFF"
                        anchors { bottom: parent.bottom; left: parent.left; margins: 8 }
                        Text { anchors.centerIn: parent; text: "\u2713"; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.Bold } }
                    // favourite: a heart, shown when it is one or while the pointer is over the card
                    Rectangle {
                        id: heart
                        visible: (favourite || cell.pointerIn) && cell.opening === 0
                        width: 26; height: 26; radius: 13; color: heartArea.containsMouse ? "#E6000000" : "#99000000"
                        anchors { top: parent.top; right: parent.right; margins: 8 }
                        scale: heartArea.pressed ? 0.85 : 1
                        Behavior on scale { NumberAnimation { duration: 140 * Theme.motion; easing.type: Easing.OutBack } }
                        Text { anchors.centerIn: parent; text: favourite ? "\u2665" : "\u2661"; color: favourite ? Theme.red : "#FFFFFF"; font.pixelSize: 14 }
                    }
                    Rectangle { visible: watchlist && cell.opening === 0; height: 18; width: wlText.implicitWidth + 10; radius: 5; color: "#BF000000"; border.color: Theme.green
                        anchors { bottom: parent.bottom; right: parent.right; margins: 8 }
                        Text { id: wlText; anchors.centerIn: parent; text: "WATCHLIST"; color: Theme.green; font.family: Theme.mono; font.pixelSize: 8; font.weight: Font.Bold } }
                    Rectangle { visible: done && cell.opening === 0; width: 24; height: 24; radius: 12; color: Theme.green; anchors { top: parent.top; right: parent.right; margins: 8; rightMargin: heart.visible ? 40 : 8 }
                        Text { anchors.centerIn: parent; text: "\u2713"; color: Theme.onGreen; font.pixelSize: 13; font.weight: Font.Bold } }
                    Rectangle { visible: badge !== "" && cell.opening === 0; height: 20; width: badgeText.implicitWidth + 12; radius: 5; color: "#BF000000"; border.color: Theme.line
                        anchors { top: parent.top; left: parent.left; margins: 8 }
                        Text { id: badgeText; anchors.centerIn: parent; text: badge.toUpperCase(); color: "#E6FFFFFF"; font.family: Theme.mono; font.pixelSize: 9; font.weight: Font.Bold } }
                }
                // ---- shelf view: the case's spine, standing on a shelf
                Rectangle {          // the shelf board under each row (the cells join into one board)
                    visible: dash.shelfView
                    x: -1; y: 242; width: cell.width + 2; height: 12
                    gradient: Gradient {
                        GradientStop { position: 0; color: Qt.lighter(Theme.slate, 1.9) }
                        GradientStop { position: 0.25; color: Qt.lighter(Theme.slate, 1.35) }
                        GradientStop { position: 1; color: Theme.slate }
                    }
                    Rectangle { y: parent.height; width: parent.width; height: 10; gradient: Gradient {
                        GradientStop { position: 0; color: "#80000000" } GradientStop { position: 1; color: "#00000000" } } }
                }
                Item {
                    id: spineItem
                    visible: dash.shelfView
                    x: grid.gap / 2; y: 16; width: 30; height: 226
                    readonly property bool pulled: spineHit.containsMouse
                    opacity: cell.lifted ? 0 : offline ? 0.35 : 1
                    z: pulled ? 3 : 0
                    // hover pulls the case half out toward you: up a little, a touch bigger, with a shadow
                    transform: Translate { y: spineItem.pulled ? -16 : 0
                        Behavior on y { NumberAnimation { duration: 220 * Theme.motion; easing.type: Easing.OutBack; easing.overshoot: 1.4 } } }
                    scale: pulled ? 1.06 : 1
                    Behavior on scale { NumberAnimation { duration: 220 * Theme.motion; easing.type: Easing.OutCubic } }
                    Rectangle { anchors.fill: parent; anchors.margins: -3; anchors.topMargin: 10; radius: 4; color: "#80000000"; opacity: spineItem.pulled ? 1 : 0.4; z: -1 }
                    Rectangle {
                        anchors.fill: parent
                        radius: 3
                        color: "#0E0E10"
                        border.width: cell.picked || cell.ringed ? 2 : 1
                        border.color: cell.picked ? Theme.blue : cell.ringed ? "#FFFFFF" : spineItem.pulled ? "#66FFFFFF" : "#1FFFFFFF"
                        clip: true
                        Image { id: spineArt; anchors.fill: parent; anchors.margins: 1; source: spine; visible: status === Image.Ready; fillMode: Image.Stretch; asynchronous: true }
                        Item {
                            anchors.fill: parent
                            visible: !spineArt.visible
                            Rectangle { width: parent.width; height: 8; color: Theme.blue }
                            Text {
                                anchors.centerIn: parent
                                width: parent.height - 70
                                rotation: 90
                                text: title.toUpperCase()
                                color: "#FFFFFF"; font.pixelSize: 11; font.weight: Font.ExtraBold; font.letterSpacing: 0.6
                                horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
                            }
                            Text { anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 26 } rotation: 90
                                text: year; color: "#80FFFFFF"; font.family: Theme.mono; font.pixelSize: 8 }
                            Text { anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 6 }
                                text: "MV"; color: Theme.blue; font.pixelSize: 8; font.weight: Font.ExtraBold }
                        }
                        Rectangle { visible: progress > 0 && !done; anchors.bottom: parent.bottom; width: parent.width * progress; height: 3; color: Theme.green }
                    }
                    Rectangle { visible: done; anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: -7 }
                        width: 10; height: 10; radius: 5; color: Theme.green; border.color: Theme.black; border.width: 2 }
                    MouseArea {
                        id: spineHit
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        // the box flies out spine-first and turns to show its cover
                        function openSpine() { detail.open(key, cell.mapToItem(detail, spineItem.x, spineItem.y, spineItem.width, spineItem.height), "spine") }
                        onClicked: (m) => dash.cardClicked(m, key, index, spineHit, cell.rowInfo(), openSpine)
                    }
                    Tip { visible: spineItem.pulled; delay: 300; text: title + (year ? "  \u00B7  " + year : "") }
                }

                // 500 ms debounce: sweeping the cursor across the grid does nothing
                Timer {
                    id: linger
                    interval: 500
                    onTriggered: { cell.hovered = true; dash.tintTo(poster); if (durationMs > 0) dash.startPreview(vo, videoUrl) }
                }
                MouseArea {
                    id: hit
                    x: box.x; y: box.y; width: box.width; height: box.height
                    visible: !dash.shelfView
                    hoverEnabled: true
                    enabled: !dash.launchKey
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    cursorShape: Qt.PointingHandCursor
                    function openBox() { detail.open(key, cell.mapToItem(detail, box.x, box.y, box.width, box.height), "card") }
                    onEntered: if (!grid.scrolling) { cell.pointerIn = true; linger.restart() }
                    onPositionChanged: (m) => {
                        if (grid.scrolling) return
                        if (!cell.pointerIn) { cell.pointerIn = true; linger.restart() }      // the page stopped under the pointer
                        dash.keyNav = false
                        cell.tx = Math.max(-1, Math.min(1, (m.x / width - 0.5) * 2))
                        cell.ty = Math.max(-1, Math.min(1, (m.y / height - 0.5) * 2))
                    }
                    onExited: { cell.pointerIn = false; cell.tx = 0; cell.ty = 0; linger.stop(); if (cell.hovered) dash.tintTo(dash.billboardArt); cell.hovered = false; dash.stopPreview(vo) }
                    // the poster becomes the 3D box and grows into View More (or: the menu, the selection)
                    onClicked: (m) => dash.cardClicked(m, key, index, hit, cell.rowInfo(), openBox)
                    MouseArea {      // the heart sits on the poster: its own click
                        id: heartArea
                        x: parent.width - 34; y: 8; width: 26; height: 26
                        enabled: heart.visible; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: Backend.setMark([key], "favourite", !favourite)
                    }

                    // hover actions
                    Row {
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 12 }
                        spacing: 8
                        opacity: cell.pointerIn && cell.opening === 0 ? 1 : 0
                        visible: opacity > 0
                        Behavior on opacity { NumberAnimation { duration: 160 * Theme.motion; easing.type: Easing.OutCubic } }
                        GlassButton { width: parent.width - 8 - 36; small: true; primary: true; label: offline ? "Offline" : "Play"; glyph: offline ? "" : "\u25B6"; enabled: !offline
                            onClicked: dash.playCard(key) }
                        GlassButton { width: 36; small: true; label: ""; glyph: "\u24D8"; glyphColor: Theme.blue; onClicked: hit.openBox() }
                    }
                }
                Rectangle {          // folder offline (drive unplugged): the title stays, greyed, until it is back
                    visible: offline && !dash.shelfView
                    x: box.x + 8; y: box.y + 8; height: 20; width: offText.implicitWidth + 12; radius: 5; color: "#E6000000"; border.color: Theme.amber
                    Text { id: offText; anchors.centerIn: parent; text: "OFFLINE"; color: Theme.amber; font.family: Theme.mono; font.pixelSize: 9; font.weight: Font.Bold }
                }
                Column {
                    x: box.x; y: box.y + box.height + 10; width: box.width; spacing: 3
                    visible: !dash.shelfView
                    opacity: cell.lifted ? 0 : offline ? 0.5 : 1
                    Marquee { text: title; width: parent.width; active: cell.pointerIn; color: cell.pointerIn ? Theme.blue : Theme.text; font.pixelSize: 13; font.weight: Font.Bold; font.letterSpacing: -0.1 }
                    // the original title (Titles setting), small, under the one shown
                    Text { visible: subtitle !== ""; text: subtitle; width: parent.width; color: Theme.muted; font.pixelSize: 11; elide: Text.ElideRight }
                    Text { text: meta; width: parent.width; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11; elide: Text.ElideRight }
                }
            }
        }

        // ---- top bar: brand, folder tabs (segmented), utilities. Glass over the scrolling page.
        Rectangle {
            id: topBar
            anchors { left: parent.left; right: parent.right; top: parent.top }
            height: 60
            color: Theme.chrome
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }

            RowLayout {
                anchors { fill: parent; leftMargin: dash.gutter; rightMargin: dash.gutter }
                spacing: 16
                Row {
                    spacing: 10
                    Image { width: 32; height: 32; source: "brand/icon-128.png"; sourceSize: Qt.size(64, 64); smooth: true; mipmap: true }
                    Text { anchors.verticalCenter: parent.verticalCenter; textFormat: Text.StyledText; text: dash.width < 1200 ? "MediaVault" : 'MediaVault <font color="' + Theme.muted + '">Collector</font>'; color: "#FFFFFF"; font.pixelSize: 16; font.weight: Font.ExtraBold; font.letterSpacing: -0.3
                        visible: dash.width > 1080 }
                }
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Rectangle {
                        id: tabStrip
                        // centred on the window, not on the room between the logo and the buttons (they differ in
                        // width); moved over only as far as it must to stay clear of either side
                        anchors.verticalCenter: parent.verticalCenter
                        x: Math.max(0, Math.min(parent.width - width, topBar.width / 2 - dash.gutter - parent.x - width / 2))
                        width: Math.min(tabList.contentWidth + 8, parent.width)
                        height: 38; radius: 14
                        color: "#99000000"; border.color: Theme.line
                        ListView {
                            id: tabList
                            anchors { fill: parent; margins: 4 }
                            orientation: ListView.Horizontal
                            model: Tabs
                            spacing: 4
                            clip: true
                            boundsBehavior: Flickable.StopAtBounds
                            // Apple segmented control: one white pill that glides (and resizes) to the chosen tab
                            highlight: Rectangle { radius: 10; color: "#FFFFFF"                  // gone on the Search page: no tab is on
                                opacity: dash.searchMode ? 0 : 1; Behavior on opacity { NumberAnimation { duration: 180 * Theme.motion } } }
                            highlightFollowsCurrentItem: true
                            highlightMoveDuration: 300 * Theme.motion
                            highlightResizeDuration: 300 * Theme.motion
                            highlightMoveVelocity: -1
                            highlightResizeVelocity: -1
                            delegate: Rectangle {
                                id: tab
                                readonly property bool on: tabId === dash.currentTab && !dash.searchMode
                                property bool editing: false
                                // drag to reorder: this tab follows the pointer, the others slide aside to make room
                                property real dragX: 0
                                readonly property real shiftTarget: dash.tabDragFrom < 0 || index === dash.tabDragFrom ? 0
                                    : (dash.tabDragFrom < dash.tabDragTo && index > dash.tabDragFrom && index <= dash.tabDragTo) ? -(dash.tabDragW + tabList.spacing)
                                    : (dash.tabDragFrom > dash.tabDragTo && index >= dash.tabDragTo && index < dash.tabDragFrom) ? dash.tabDragW + tabList.spacing : 0
                                property real shift: shiftTarget
                                Behavior on shift { NumberAnimation { duration: 180 * Theme.motion; easing.type: Easing.OutCubic } }
                                transform: Translate { x: tab.dragX + tab.shift }
                                z: index === dash.tabDragFrom ? 3 : 1      // above the white pill (highlight, z 0) at all times
                                scale: index === dash.tabDragFrom ? 1.04 : 1
                                Behavior on scale { NumberAnimation { duration: 140 * Theme.motion } }
                                onOnChanged: if (on) { tabList.currentIndex = index; dash.currentTabName = name }
                                Component.onCompleted: if (on) { tabList.currentIndex = index; dash.currentTabName = name }
                                width: (editing ? Math.max(120, editor.implicitWidth) : tabName.implicitWidth) + 28
                                height: tabList.height; radius: 10
                                color: !on && tabArea.containsMouse ? Theme.fill : "transparent"
                                Behavior on width { NumberAnimation { duration: 200 * Theme.motion; easing.type: Easing.OutCubic } }
                                Canvas {     // private and not signed in: a small padlock
                                    visible: locked
                                    anchors { right: parent.right; top: parent.top; rightMargin: 5; topMargin: 4 }
                                    width: 8; height: 10
                                    onPaint: { var c = getContext("2d"); c.reset(); c.strokeStyle = c.fillStyle = "#B3FFFFFF"; c.lineWidth = 1.3
                                        c.beginPath(); c.arc(4, 4, 2.4, Math.PI, 0); c.stroke(); c.fillRect(0.5, 4.5, 7, 5) }
                                }
                                Text { id: tabName; visible: !tab.editing; anchors.centerIn: parent; text: name
                                    color: tab.on ? "#000000" : (tabArea.containsMouse ? "#FFFFFF" : "#99FFFFFF"); font.pixelSize: 12; font.weight: Font.Bold
                                    Behavior on color { ColorAnimation { duration: 200 * Theme.motion } } }
                                // double-click (or right-click) a folder tab to rename it; blank = the folder's own name
                                TextInput {
                                    id: editor
                                    visible: tab.editing
                                    anchors.centerIn: parent
                                    text: name
                                    color: tab.on ? "#000000" : "#FFFFFF"; selectionColor: Theme.blue; selectedTextColor: "#FFFFFF"
                                    font.pixelSize: 12; font.weight: Font.Bold
                                    function commit() { if (!tab.editing) return; tab.editing = false; Backend.renameTab(tabId, text) }
                                    onAccepted: commit()
                                    onActiveFocusChanged: if (!activeFocus) commit()
                                    Keys.onEscapePressed: { text = name; tab.editing = false }
                                }
                                Rectangle { visible: tab.editing; anchors.fill: parent; radius: 10; color: "transparent"; border.color: Theme.blue; border.width: 1.5 }
                                MouseArea {
                                    id: tabArea; anchors.fill: parent; hoverEnabled: true; enabled: !tab.editing
                                    cursorShape: dash.tabDragFrom === index ? Qt.ClosedHandCursor : Qt.PointingHandCursor
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    preventStealing: true
                                    property real pressX: 0
                                    property bool dragged: false
                                    function rename() { if (tabId < 0) return; tab.editing = true; editor.text = name; editor.forceActiveFocus(); editor.selectAll() }
                                    onPressed: (m) => { pressX = m.x; dragged = false }
                                    onPositionChanged: (m) => {
                                        if (!pressed || tabId < 0 || m.buttons !== Qt.LeftButton) return
                                        var dx = m.x - pressX
                                        if (!dragged && Math.abs(dx) < 6) return
                                        if (!dragged) { dragged = true; dash.tabDragFrom = index; dash.tabDragTo = index; dash.tabDragW = tab.width }
                                        tab.dragX = dx
                                        // where it would land: count the other folder tabs whose middle is left of this tab's middle
                                        var mid = tab.x + dx + tab.width / 2, to = 1
                                        for (var i = 1; i < tabList.count; i++) {
                                            var it = tabList.itemAtIndex(i)
                                            if (i !== index && it && it.x + it.width / 2 < mid) to++
                                        }
                                        dash.tabDragTo = Math.min(tabList.count - 1, to)
                                    }
                                    onReleased: {
                                        if (!dragged) return
                                        var to = dash.tabDragTo
                                        dash.tabDragFrom = -1; dash.tabDragTo = -1; tab.dragX = 0
                                        if (to !== index) Backend.moveTab(tabId, to - 1)      // All is index 0 and never moves
                                    }
                                    onClicked: (m) => {
                                        if (dragged) return
                                        if (m.button === Qt.RightButton) { rename(); return }
                                        if (tab.on) return
                                        dash.openTab(tabId, name, locked)
                                    }
                                    onDoubleClicked: rename()
                                }
                                Tip { visible: tabArea.containsMouse && tabId >= 0 && !tab.editing && dash.tabDragFrom < 0; delay: 1000
                                      text: "Drag to reorder \u00B7 double-click to rename"; y: parent.height + 8 }
                            }
                        }
                    }
                }
                Row {
                    spacing: 8
                    GlassButton { id: searchBtn; tip: "Search everything (Ctrl+K)"; small: true; label: "Search"; iconKind: "search"; active: dash.searchMode || spotlight.visible
                        onClicked: spotlight.open() }
                    GlassButton { id: addFolderBtn; tip: "Add a folder; it becomes a tab"; small: true; label: "Add folder"; iconKind: "plus"; onClicked: Backend.pickFolder() }
                    GlassButton { id: insightsBtn; tip: "Watch time and favourite genres"; small: true; label: "Insights"; iconKind: "insights"; glyphColor: Theme.blue
                        active: insightsSheet.shown > 0.5; onClicked: insightsSheet.open(insightsBtn) }
                    GlassButton { tip: Backend.updateCount > 0 ? (Backend.updateCount === 1 ? "1 update is waiting (About)" : Backend.updateCount + " updates are waiting (About)")
                                                              : "Themes, playback, folders, help"
                        id: settingsBtn; small: true; label: "Settings"; iconKind: "gear"; glyphColor: Theme.green
                        onClicked: settings.open(settingsBtn)
                        Badge { count: Backend.updateCount; anchors { right: parent.right; top: parent.top; rightMargin: -5; topMargin: -5 } } }
                }
            }
        }
    }

    // ---- overlays
    DetailView { id: detail; anchors.fill: parent; onSearchAsked: (kind, value) => { var s = {}; s[kind] = [value]; detail.close(); dash.openSearch(s) }
        onChooseThumbnail: (key, source) => picker.begin(key, source); onPlayRequested: (start) => dash.launch(start, "", 450)
        onResumeAsked: (key, at) => resumeAsk.ask(at, function(again) { detail.play(key, again) })
        onAddActor: (keys, source) => actorSheet.begin(keys, source)
        onActorAsked: (id, name, source) => actorPage.show(id, name, source) }
    WhatsNew { id: whatsNew; anchors.fill: parent; onInstallAsked: settings.installApp() }
    property var whatsNewWaiting: null                 // after an update: shown once the vault has opened (and not over the tour)
    Timer { id: whatsNewDelay; interval: 2600; onTriggered: if (dash.whatsNewWaiting) { whatsNew.show(dash.whatsNewWaiting, null); dash.whatsNewWaiting = null } }
    Connections {
        target: Backend
        function onWhatsNew(d) {
            if (d.mode === "preview" || d.mode === "current") { whatsNew.show(d, settings.whatsNewFrom); return }
            if ((d.versions || []).length === 0) return       // offline or no notes: nothing to say after an update
            dash.whatsNewWaiting = d
            if (!tour.visible) whatsNewDelay.restart()
        }
    }
    ActorPhoto { id: actorPhoto; anchors.fill: parent; z: 39
        onSaved: (photo, face) => { actorPage.photoSaved(photo, face); if (detail.visible) detail.refresh() } }
    ActorPage { id: actorPage; anchors.fill: parent; z: 37
        onPhotoAsked: (id, name, url, path, fullArea, faceArea, from) => actorPhoto.begin(id, name, url, path, fullArea, faceArea, from)
        onOpenTitle: (key) => detail.open(key, null, false)
        onClosed: if (detail.visible) detail.refresh() }      // a new photo shows in Cast at once
    PickerView { id: picker; anchors.fill: parent }
    FilterSheet {
        id: filterSheet
        anchors.fill: parent
        onApplied: (picks) => {
            var s = JSON.parse(JSON.stringify(dash.searchSpec || {}))
            s.not = s.not || {}
            ;["tabs", "genres", "actors", "tags", "studios"].forEach(function(k) { s[k] = picks[k]; s.not[k] = picks.not[k] })
            dash.editSearch(s)
        }
    }
    Spotlight {
        id: spotlight
        anchors.fill: parent
        onOpenTitle: (key) => detail.open(key, null, false)
        onOpenPerson: (id, name) => actorPage.show(id, name, null)
        onAdvanced: (spec) => dash.openSearch(spec)
    }
    SettingsView { id: settings; anchors.fill: parent; onThemeChosen: (id) => dash.switchTheme(id)
        onTourAsked: { settings.close(); tourDelay.interval = 450; tourDelay.restart() }
        onConfigureFolder: (id, source) => folderConfig.show(id, source)
        onOpenTagManager: (source) => tagManager.show(source, 0) }
    FolderConfig { id: folderConfig; anchors.fill: parent; onChanged: settings.folders = Backend.directories() }
    PlacesSheet { anchors.fill: parent }                       // opens itself: Backend.placesReady
    TagManager { id: tagManager; anchors.fill: parent }
    FolderSheet { id: folderSheet; anchors.fill: parent }
    InsightsSheet { id: insightsSheet; anchors.fill: parent }
    RenameSheet { id: renameSheet; anchors.fill: parent; onDone: dash.selClear() }
    ArtCropper { id: folderCrop; anchors.fill: parent }       // a folder card's picture: frame it, or fit it whole
    Connections { target: Backend; function onFolderPicturePicked(rel, url, path) { folderCrop.open(rel, "folder", url, path) } }
    FolderArt { id: folderArt; anchors.fill: parent }          // a folder picture made from its thumbnails
    Connections { target: Backend; function onFolderArtReady(rel, name, slices) { folderArt.load(rel, name, slices) } }
    ActorSheet { id: actorSheet; anchors.fill: parent; onAdded: if (detail.visible) detail.refresh() }
    ResumeAsk { id: resumeAsk; anchors.fill: parent }
    Connections { target: Backend; function onFolderPicked(path, name) { folderSheet.open(path, name) } }

    // first-start tour (Settings › About › Help can show it again)
    Tour {
        id: tour; anchors.fill: parent
        onFinished: { Backend.setSetting("tour_pending", ""); grid.contentY = grid.originY; grid.forceActiveFocus()
            if (dash.whatsNewWaiting) whatsNewDelay.restart() }
        reveal: function(item) {                     // a part of the scrolling page: bring it a third of the way down
            for (var a = item; a && a !== grid; a = a.parent) {}
            if (!a) return                           // the top bar: always on screen
            var top = item.mapToItem(grid, 0, 0).y
            if (top >= topBar.height + 10 && top + item.height <= grid.height - 10) return
            var want = grid.contentY + top - grid.height * 0.3
            grid.contentY = Math.max(grid.originY, Math.min(grid.originY + grid.contentHeight - grid.height, want))
        }
    }
    Timer { id: tourDelay; interval: 2600; onTriggered: dash.startTour() }     // after the vault has opened
    function startTour() {
        grid.contentY = grid.originY                 // from the top, so every part it points at is on screen
        var card = function() {                      // the first poster (made when it scrolls into view)
            if (grid.count === 0) return null
            grid.positionViewAtIndex(0, GridView.Center)
            return grid.itemAtIndex(0)
        }
        tour.start([
            { target: null, title: "Welcome to MediaVault",
              body: "A quick look around: six stops, about half a minute. Skip it any time with Esc; Settings \u203A About \u203A Help shows it again." },
            { target: tabStrip, title: "Every folder is a tab",
              body: "All shows everything. Drag a tab to reorder it, double-click to rename it." },
            { target: addFolderBtn, title: "Add more folders",
              body: "Pick a folder and choose what to look up for it: titles, covers, cast, box sets. New videos appear by themselves." },
            { target: dash.toolsRow, title: "Find anything",
              body: "Search matches title, synopsis, tags, genres, year and format (Ctrl+F). Sort and filters narrow the shelf; the switch on the right picks Grid, Shelf or Landscape." },
            { target: card, title: "Open a title",
              body: "Hover a poster for a silent preview. Click it for View More: details, cast, gallery, the 3D box, Fix Scraped Data, and Play." },
            { target: insightsBtn, title: "Insights",
              body: "Your watch time and favourite genres, from what you actually watched." },
            { target: settingsBtn, title: "Settings",
              body: "Themes, playback, folders and what they look up, remote access, backups and updates. This tour is in Help." }
        ])
    }

    // the rounded-corner mask every poster card uses: one shared picture, not one per card
    Item { id: posterMask; width: dash.cardW; height: dash.cardH; visible: false; layer.enabled: true
        Rectangle { anchors.fill: parent; radius: 12; color: "black" } }

    // long jobs (scraping, artwork, downloads): progress pills under the top bar
    ProgressDock {
        z: 49
        anchors { top: parent.top; topMargin: 72; horizontalCenter: parent.horizontalCenter }   // just under the 60 px top bar
        width: Math.min(420, parent.width - 48)
    }
    Rectangle {
        id: toast
        z: 50
        opacity: 0
        visible: opacity > 0
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom
                  bottomMargin: 24 + 12 * (1 - opacity) + (dash.selCount > 0 ? 64 : 0) }      // above the selection bar
        height: 40; radius: 12
        color: Theme.slate; border.color: "#33FFFFFF"
        Behavior on opacity { NumberAnimation { duration: 200 * Theme.motion; easing.type: Easing.OutCubic } }
        property bool undo: false
        width: Math.min(toastText.implicitWidth + 36 + (undo ? undoBtn.width + 14 : 0), parent.width - 48)
        Text { id: toastText; x: 18; anchors.verticalCenter: parent.verticalCenter
            width: Math.min(implicitWidth, toast.parent.width - 84 - (toast.undo ? undoBtn.width + 14 : 0)); elide: Text.ElideRight
            color: Theme.text; font.family: Theme.mono; font.pixelSize: 12 }
        Rectangle {
            id: undoBtn
            visible: toast.undo
            anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
            width: undoText.implicitWidth + 20; height: 26; radius: 8
            color: undoArea.containsMouse ? Theme.text : Qt.rgba(1, 1, 1, 0.12)
            Text { id: undoText; anchors.centerIn: parent; text: "Undo"; font.pixelSize: 12; font.weight: Font.Bold
                color: undoArea.containsMouse ? Theme.black : Theme.text }
            MouseArea { id: undoArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: { toast.opacity = 0; toast.undo = false; Backend.undoLast() } }
        }
        Timer { id: toastHide; interval: toast.undo ? 7000 : 3500; onTriggered: { toast.opacity = 0; toast.undo = false } }
    }
    Connections {
        target: Backend
        function onUndoOffered(message) { toastText.text = message; toast.undo = true; toast.opacity = 1; toastHide.restart() }
        function onPrivateOpened(tab) {       // signed in for a private tab (go to it), or private tabs locked again (-1: back to All)
            dash.selClear()
            if (tab === -1 && dash.currentTab === -1) return
            dash.stagger = true; staggerOff.restart()
            dash.currentTab = tab; dash.currentTabName = tab < 0 ? "All" : Backend.tabName(tab)
            Backend.selectTab(tab); grid.keptY = -1; grid.userScrolled = false; grid.positionViewAtBeginning()
        }
    }

    // ---- right-click menu for a card (or for the whole selection, when the card is part of it)
    Popup {
        id: cardMenu
        property var keys: []
        property string key: ""
        property var row: ({})
        property rect from: Qt.rect(0, 0, 0, 0)
        readonly property bool many: keys.length > 1
        function show(k, idx, item, mx, my, info) {
            key = k; row = info
            keys = dash.selection[k] ? dash.selKeys() : [k]
            var p = item.mapToItem(dash, mx, my)
            from = item.mapToItem(detail, 0, 0, item.width, item.height)
            x = Math.max(8, Math.min(p.x, dash.width - width - 8)); y = Math.max(8, Math.min(p.y, dash.height - implicitHeight - 8))
            open()
        }
        function act(fn) { close(); fn() }
        z: 60
        width: 230
        padding: 6
        transformOrigin: Item.TopLeft
        enter: Transition { ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 120 * Theme.motion }
            NumberAnimation { property: "scale"; from: 0.94; to: 1; duration: 160 * Theme.motion; easing.type: Easing.OutCubic } } }
        exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 90 * Theme.motion } }
        background: Rectangle { radius: 12; color: Theme.graphite; border.color: "#33FFFFFF" }
        contentItem: Column {
            spacing: 1
            Text { visible: cardMenu.many; leftPadding: 10; topPadding: 4; bottomPadding: 6; text: cardMenu.keys.length + " SELECTED"
                color: Theme.faint; font.family: Theme.mono; font.pixelSize: 9 }
            Repeater {
                model: [
                    { t: "Play", show: !cardMenu.many, f: function() { dash.playCard(cardMenu.key) } },
                    { t: "View More", show: !cardMenu.many, f: function() { detail.open(cardMenu.key, cardMenu.from, "button") } },
                    { line: true, show: !cardMenu.many },
                    { t: cardMenu.row.done && !cardMenu.many ? "Mark unwatched" : "Mark watched", show: Backend.trackWatched,
                      f: function() { Backend.setWatched(cardMenu.keys, !(cardMenu.row.done && !cardMenu.many)) } },
                    { t: "Mark unwatched", show: cardMenu.many && Backend.trackWatched, f: function() { Backend.setWatched(cardMenu.keys, false) } },
                    { t: cardMenu.row.fav && !cardMenu.many ? "Remove from Favourites" : "Add to Favourites", show: true,
                      f: function() { Backend.setMark(cardMenu.keys, "favourite", !(cardMenu.row.fav && !cardMenu.many)) } },
                    { t: cardMenu.row.watch && !cardMenu.many ? "Remove from Watchlist" : "Add to Watchlist", show: true,
                      f: function() { Backend.setMark(cardMenu.keys, "watchlist", !(cardMenu.row.watch && !cardMenu.many)) } },
                    { line: true, show: true },
                    { t: "Add a tag\u2026", show: true, f: function() { if (!dash.selection[cardMenu.key]) dash.selToggle(cardMenu.key, -1); selTag.forceActiveFocus() } },
                    { t: dash.selection[cardMenu.key] ? "Deselect" : "Select", show: true, f: function() { dash.selToggle(cardMenu.key, -1) } },
                    { t: "Fetch missing details", show: true, f: function() { Backend.fetchMissingFor(cardMenu.keys) } },
                    { t: cardMenu.many ? "Add an actor to all\u2026" : "Add an actor\u2026", show: true, f: function() { actorSheet.begin(cardMenu.keys, null) } },
                    { t: "Rename file" + (cardMenu.many ? "s" : "") + " to match\u2026", show: true, f: function() { renameSheet.begin(cardMenu.keys) } },
                    { t: "Fix Scraped Data\u2026", show: !cardMenu.many,
                      f: function() { detail.open(cardMenu.key, cardMenu.from, "button"); Qt.callLater(detail.fixData) } }
                ]
                Item {
                    visible: modelData.show
                    width: 218; height: modelData.line ? 9 : 32
                    Rectangle { visible: !!modelData.line; anchors.centerIn: parent; width: parent.width - 16; height: 1; color: Theme.line }
                    Rectangle { visible: !modelData.line; anchors.fill: parent; radius: 7; color: miArea.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : "transparent" }
                    Text { visible: !modelData.line; x: 10; anchors.verticalCenter: parent.verticalCenter; text: modelData.t || ""; color: Theme.text; font.pixelSize: 13 }
                    MouseArea { id: miArea; anchors.fill: parent; enabled: !modelData.line; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: cardMenu.act(modelData.f) }
                }
            }
        }
    }

    // ---- right-click menu for a folder card: its picture, and pinning it to the front
    Popup {
        id: folderMenu
        property var info: ({})
        function show(info, item, mx, my) {
            folderMenu.info = info
            var p = item.mapToItem(dash, mx, my)
            x = Math.max(8, Math.min(p.x, dash.width - width - 8)); y = Math.max(8, Math.min(p.y, dash.height - implicitHeight - 8))
            open()
        }
        z: 60
        width: 230
        padding: 6
        transformOrigin: Item.TopLeft
        enter: Transition { ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 120 * Theme.motion }
            NumberAnimation { property: "scale"; from: 0.94; to: 1; duration: 160 * Theme.motion; easing.type: Easing.OutCubic } } }
        exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 90 * Theme.motion } }
        background: Rectangle { radius: 12; color: Theme.graphite; border.color: "#33FFFFFF" }
        contentItem: Column {
            spacing: 1
            Repeater {
                model: [
                    { t: "Open", show: true, f: function() { dash.openFolder(folderMenu.info.rel) } },
                    { t: "Choose a picture\u2026", show: folderMenu.info.kind === "folder", f: function() { Backend.pickFolderPicture(folderMenu.info.rel) } },
                    { t: "Generate a picture\u2026", show: folderMenu.info.kind === "folder" && folderMenu.info.picture === "",
                      f: function() { Backend.generateFolderPicture(folderMenu.info.rel) } },
                    { t: "Remove the picture", show: folderMenu.info.kind === "folder" && folderMenu.info.picture !== "",
                      f: function() { Backend.clearFolderPicture(folderMenu.info.rel) } },
                    { t: folderMenu.info.fav ? "Unpin from the front" : "Pin to the front", show: folderMenu.info.kind === "folder",
                      f: function() { Backend.toggleFolderFav(folderMenu.info.rel) } }
                ]
                Item {
                    visible: modelData.show
                    width: 218; height: 32
                    Rectangle { anchors.fill: parent; radius: 7; color: fmArea.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : "transparent" }
                    Text { x: 10; anchors.verticalCenter: parent.verticalCenter; text: modelData.t; color: Theme.text; font.pixelSize: 13 }
                    MouseArea { id: fmArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: { folderMenu.close(); modelData.f() } }
                }
            }
        }
    }

    // ---- the selection bar: what to do with everything selected
    Rectangle {
        id: selBar
        z: 48
        visible: opacity > 0.01
        opacity: dash.selCount > 0 && !dash.overlayOpen ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 180 * Theme.motion; easing.type: Easing.OutCubic } }
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 24 }
        // rises with a little spring; its buttons follow one after another (Springy)
        readonly property bool want: dash.selCount > 0 && !dash.overlayOpen
        transform: Translate { y: selBar.want ? 0 : 40
            Behavior on y { enabled: Theme.motion > 0; SpringAnimation { spring: 4.5; damping: 0.3; epsilon: 0.2 } } }
        width: Math.min(selRow.implicitWidth + 28, parent.width - 32); height: 54; radius: 16
        color: Theme.graphite; border.color: "#40FFFFFF"
        Rectangle { z: -1; anchors.fill: parent; anchors.topMargin: 8; anchors.margins: -2; radius: 18; color: "#73000000" }
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }
        Row {
            id: selRow
            anchors.centerIn: parent
            spacing: 8
            Text { anchors.verticalCenter: parent.verticalCenter; text: dash.selCount + " selected"; color: Theme.text; font.pixelSize: 13; font.weight: Font.Bold; rightPadding: 4 }
            Springy { want: selBar.want; inOrder: 1; drop: 18; small: true; label: "Watched"; onClicked: Backend.setWatched(dash.selKeys(), true) }
            Springy { want: selBar.want; inOrder: 2; drop: 18; small: true; label: "Unwatched"; onClicked: Backend.setWatched(dash.selKeys(), false) }
            Springy { want: selBar.want; inOrder: 3; drop: 18; small: true; label: "\u2665"; tip: "Add to Favourites"; onClicked: Backend.setMark(dash.selKeys(), "favourite", true) }
            Springy { want: selBar.want; inOrder: 4; drop: 18; small: true; label: "Watchlist"; onClicked: Backend.setMark(dash.selKeys(), "watchlist", true) }
            TagField { id: selTag; width: 150; anchors.verticalCenter: parent.verticalCenter; placeholderText: "Add a tag"
                onChosen: (name) => Backend.bulkTag(dash.selKeys(), name, true) }
            Field { id: selSet; width: 140; anchors.verticalCenter: parent.verticalCenter; placeholderText: "New box set name"
                onAccepted: if (Backend.groupIntoSet(dash.selKeys(), text) !== "") { text = ""; dash.selClear() } }
            Springy { want: selBar.want; inOrder: 5; drop: 18; small: true; label: "Fetch missing"; onClicked: Backend.fetchMissingFor(dash.selKeys()) }
            Springy { want: selBar.want; inOrder: 6; drop: 18; id: selActor; small: true; label: "+ Actor"; tip: "Add an actor to every selected title"; onClicked: actorSheet.begin(dash.selKeys(), selActor) }
            Springy { want: selBar.want; inOrder: 7; drop: 18; small: true; label: "Rename files\u2026"; onClicked: renameSheet.begin(dash.selKeys()) }
            Springy { want: selBar.want; inOrder: 8; drop: 18; small: true; label: "\u2715"; tip: "Clear the selection (Esc)"; onClicked: dash.selClear() }
        }
    }
    Image { id: themeShot; anchors.fill: parent; z: 90; opacity: 0; visible: opacity > 0; cache: false }
    NumberAnimation { id: themeFade; target: themeShot; property: "opacity"; to: 0; duration: 450; easing.type: Easing.InOutQuad
        onFinished: themeShot.source = "" }

    Rectangle {
        id: curtain
        anchors.fill: parent
        z: 100
        color: "#000000"
        opacity: 0
        visible: opacity > 0
        MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.AllButtons }     // nothing underneath reacts while it is dark
    }

    // ---- the mouse's side buttons: back and forward. Over a window or menu, Back closes it (as Esc does). Otherwise
    // they walk the places you have been: tabs, folders, the Search page and open titles.
    property var trail: []
    property int trailAt: -1
    readonly property string place: JSON.stringify({ t: currentTab, s: Backend.subtab, q: searchMode, d: detail.visible && !detail.closing ? detail.itemKey : "" })
    onPlaceChanged: Qt.callLater(notePlace)          // several changes at once (a tab and its folder) count once
    function notePlace() {
        if (trailAt >= 0 && trail[trailAt] === place) return
        if (trailAt > 0 && trail[trailAt - 1] === place) trailAt--                  // went back some other way (Esc)
        else if (trail[trailAt + 1] === place) trailAt++
        else { trail = trail.slice(Math.max(0, trailAt - 99), trailAt + 1).concat([place]); trailAt = trail.length - 1 }
    }
    function mouseNav(forward) {
        var menus = [cardMenu, folderMenu].filter(function(m) { return m.opened })
        if (menus.length) { if (!forward) menus.forEach(function(m) { m.close() }); return }
        var over = [filterSheet.isOpen, picker.visible, settings.visible, insightsSheet.visible, folderSheet.visible, folderConfig.isOpen,
                    tagManager.isOpen, folderCrop.visible, folderArt.visible, actorPage.visible, actorPhoto.visible, actorSheet.visible,
                    resumeAsk.visible, renameSheet.visible, whatsNew.visible, spotlight.visible].indexOf(true) >= 0
        if (over) { if (!forward) Backend.pressEscape(); return }
        var to = trailAt + (forward ? 1 : -1)
        if (to >= 0 && to < trail.length) goPlace(JSON.parse(trail[to]))
    }
    function goPlace(p) {
        if (!p.d && detail.visible) detail.close()
        if (!p.q && searchMode) exitSearch()
        if (p.t !== currentTab) {
            var tab = Backend.tabOrder().filter(function(t) { return t.id === p.t })[0]
            if (!tab || tab.locked) return
            openTab(tab.id, tab.name, false)
        }
        if (p.s !== Backend.subtab) openFolder(p.s)
        if (p.q && !searchMode) openSearch(searchSpec)
        if (p.d && (!detail.visible || detail.closing)) detail.open(p.d, null, false)
    }
    MouseArea { anchors.fill: parent; z: 101; acceptedButtons: Qt.BackButton | Qt.ForwardButton
        onPressed: (m) => dash.mouseNav(m.button === Qt.ForwardButton) }

    Connections {
        target: Backend
        function onToast(message) { toastText.text = message; toast.undo = false; toast.opacity = 1; toastHide.restart() }
        function onThumbnailsReady(n) { picker.show(n) }
    }
}
