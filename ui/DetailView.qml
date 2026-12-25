// "View More". Clicking a poster lifts it out of the grid as a 3D DVD box: the box spins while it flies and grows
// into the left pane of this sheet; closing (x, Esc, or a click outside the sheet) flies it back onto its card.
// Play turns the box to face you, swings the cover open on its spine and hands over to the dashboard,
// which fades to black and starts the player.
// Editable: title, description, tags, rating, notes, box art. Read-only (locked): everything read from the file.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property string itemKey: ""
    property var d: ({})
    // box sets: a carousel of the set's own box and each film. `cur` is what the 3D box shows.
    property int slide: 0
    readonly property var slides: d.isSet ? (d.slides || []) : []
    readonly property int count: slides.length
    readonly property var cur: count > 0 ? slides[Math.min(slide, count - 1)] : d
    // what the right pane describes: the set's own page on its first slide, else the film shown (full details)
    readonly property bool setSlide: d.isSet === true && !cur.uuid
    readonly property int cardInset: 12        // text inside the title and score cards, from the card's edge
    property var fd: ({})
    readonly property var info: d.isSet && cur.uuid ? fd : d
    readonly property string infoKey: info.key || itemKey
    // right-pane sections, in the user's order; which ones apply depends on what is shown
    property var order: Backend.detailSections().map(function(x) { return x.id })
    property bool renaming: false            // the title is plain text (a dropdown in a box set) until the pencil is clicked
    readonly property bool focusHome: true   // a click away from a text box gives focus back here (see ui/clickaway.py)
    property var titleEditor: null
    function showSection(id) {
        switch (id) {
        case "title": return true
        case "rating": return !setSlide
        case "meta": return (info.facts || []).length > 0
        case "subtitles": return !setSlide
        case "synopsis": return true                  // a box set's page has its own synopsis
        case "tags": case "notes": return !setSlide
        case "cast": return !setSlide          // empty too: its + adds the first actor
        case "gallery": return !setSlide
        case "boxset": return info.canSet === true
        case "list": return (d.episodes || []).length > 0
        }
        return false
    }
    function goTo(uuid) {
        var target = slides.findIndex(function(x) { return x.uuid === uuid })
        if (target < 0) target = 0          // "" = the box set itself
        step(target - slide)
    }
    onCurChanged: fd = (d.isSet && cur.uuid) ? Backend.detail(cur.uuid) : ({})
    // after a film joins or leaves a set: the set may have shrunk to nothing, or this film's page changed
    function afterSetChange() {
        if (d.isSet) {
            var next = Backend.detail(itemKey)
            if (!next.key || !next.isSet || (next.episodes || []).length === 0) { close(); return }
        }
        refresh()
    }
    // `cur` is a new object after this, so onCurChanged reloads the film in focus (once)
    function refresh() { var s = slide; d = Backend.detail(itemKey); slide = Math.min(s, Math.max(0, (d.slides || []).length - 1)) }
    function wrap(i) { return (i % count + count) % count }
    // jump: how many slides to move (the arrows move one; a click in the films list may move several)
    function step(jump) {
        if (count < 2 || jump === 0 || carousel.running || closing || launching || f < 1 || discMode) return
        // two films: both arrows lead to the same one, so turn toward the side it is waiting on
        var dir = count === 2 ? twoSide : (jump > 0 ? 1 : -1)
        turnDir = dir
        turnTarget = wrap(slide + (count === 2 ? 1 : jump))
        // the box in focus spins a full turn as it slides out, and lands turned in toward the middle like the
        // greyed boxes beside it: yaw 30 on the left, -30 on the right
        var y = box.yaw, land = 30 * dir
        var t = land
        if (dir > 0) { while (t > y - 300) t -= 360 } else { while (t < y + 300) t += 360 }
        carouselYaw.to = t
        box.spinning = false
        turnP = 0
        carousel.start()
    }
    readonly property bool hasBanner: (info.banner || "") !== ""
    property real f: 0                       // 0 = box sits on its card, 1 = box settled in the sheet
    property rect from: Qt.rect(0, 0, 0, 0)  // what opened it, in this item's coordinates: a card's poster, or a button
    property bool fromCard: false            // a poster: the box IS the poster (fully visible from the start)
    property bool closing: false
    property bool launching: false
    readonly property real sheetIn: Math.max(0, Math.min(1, (f - 0.35) / 0.65))   // the sheet arrives in the second half
    signal chooseThumbnail(string key, var source)
    signal addActor(var keys, var source)       // the dashboard's Add an actor window
    signal searchAsked(string kind, string value)      // a tag clicked: the Search page with it
    signal actorAsked(real id, string name, var source)  // real: person ids go past a 32-bit int   // a face in Cast: the actor's page
    signal resumeAsked(string key, string at)    // stopped part-way: the dashboard asks "resume or start over", then calls play()
    signal playRequested(var start)          // start() begins playback; the dashboard runs the fade to black first

    visible: false
    focus: visible
    z: 20

    property real startYaw: 0
    // kind: "card" (a poster), "spine" (shelf view: flies out spine-first) or "button" (grows out of a button)
    function open(key, rect, kind) {
        if (kind === true) kind = "card"
        itemKey = key
        artEditing = false
        slide = 0
        renaming = false
        resetDisc()
        order = Backend.detailSections().map(function(x) { return x.id })
        d = Backend.detail(key)
        if (d.isShow) Backend.fetchEpisodeGuide(key)        // names, synopses and pictures, once (they arrive in a moment)
        from = rect || Qt.rect(width / 2 - 20, height / 2 - 20, 40, 40)
        fromCard = kind === "card" || kind === "spine"
        startYaw = kind === "spine" ? 90 : 0
        closing = false; launching = false
        pullOut.stop(); packUp.stop(); spread = 0; neighFade = 1
        box.spinning = Qt.binding(function() { return root.f === 1 && !root.closing && !root.launching && !root.turning })
        box.opened = 0
        box.zoom = 1
        box.yaw = startYaw                   // front-on (poster) or side-on (spine): looks exactly like what it came from
        visible = true
        flick.contentY = 0                   // each title opens at its top, not where the last one was scrolled to
        forceActiveFocus()
        flyOut.stop()
        flyIn.restart()
    }
    // what the title has now, for Fix Scraped Data's "Keep yours" choices
    function fixData() {
        var i = info, tags = i.tags || []
        var g = (i.gallery || []).map(function(x) { return x.url })
        fixMatch.only = setSlide ? ["title", "synopsis", "poster", "banner", "disc"] : null      // a box set's own page
        fixMatch.open(infoKey, i.title || "", i.year || "", i.isShow === true, {
            title: i.title || "", year: i.year || "", synopsis: i.synopsis || "", poster: i.cover || "", banner: i.banner || "",
            gallery: g, galleryCount: g.length,
            galleryItems: (i.gallery || []).map(function(x) { return { url: x.url, name: x.name, custom: x.custom } }),
            genres: tags.filter(function(t) { return t.genre || t.studio }).map(function(t) { return t.name.substring(t.genre ? 6 : 7) }).join(", "),
            score: i.score === undefined || i.score === null ? "" : (i.scoreSource === "anilist" || i.scoreSource === "kitsu" ? Math.round(i.score * 10) + "%" : i.score.toFixed(1) + " / 10"),
            disc: i.disc || "",
            rating: (i.facts || []).filter(function(f) { return f.label === "Rated" }).map(function(f) { return f.value }).join(""),
            titles: (i.altTitles || []).map(function(a) { return a.titles.join(" \u00B7 ") }).join(" \u00B7 "),
            cast: (i.cast || []).slice(0, 6).map(function(c) { return c.name }).join(", "),
            boxset: (i.boxSet && i.boxSet.name) || ""
        })
    }
    function startRename() {
        titleMenu.close()
        renaming = true
        if (titleEditor) { titleEditor.forceActiveFocus(); titleEditor.selectAll() }
    }
    // put the shown title back, still following whichever film is in focus
    function restoreTitle() { if (titleEditor) titleEditor.text = Qt.binding(function() { return root.info.title || "" }) }
    function commitTitle() {
        var ed = titleEditor
        if (ed && ed.text.trim() !== "" && ed.text !== info.title) { Backend.setTitle(infoKey, ed.text); info.title = ed.text }
        else if (ed && ed.text !== (info.title || "")) restoreTitle()
        if (renaming) { renaming = false; forceActiveFocus() }
    }
    function closeMenus() { titleMenu.close(); setMenu.close(); castMenu.close(); galleryMenu.close() }
    function close() {
        if (!visible || closing || launching) return
        closeMenus()
        resetDisc(); box.opened = 0
        closing = true
        flyIn.stop(); carousel.stop(); turnP = 0; pullOut.stop(); box.swipe = 0; root.neighFade = 1
        box.spinning = false
        if (count > 1 && (spread > 0.01 || slide !== 0)) {
            // quick: the films slide back into the set; a film in focus turns edge-on and becomes the set's box
            packUp.turnHome = slide !== 0
            var y = box.yaw, k = Math.floor((y - 90) / 180)
            packYaw.to = slide !== 0 ? (k + 1) * 180 + 90 : y
            packUp.restart()
            return
        }
        flyHome()
    }
    function flyHome() {
        // spin on in the same direction and land front-on, so the box turns back into the flat poster
        var target = Math.floor((box.yaw - startYaw) / 360) * 360 + startYaw
        if (box.yaw - target < 180) target -= 360
        flyOutYaw.to = target
        flyOut.restart()
    }
    function dismiss() {                     // instant, used once the player has taken over the screen
        closeMenus()
        flyIn.stop(); flyOut.stop(); launchBox.stop(); carousel.stop(); turnP = 0; box.swipe = 0; root.neighFade = 1
        pullOut.stop(); packUp.stop(); spread = 0
        resetDisc()
        visible = false; closing = false; launching = false; f = 0; box.opened = 0
    }
    // ---- View disc: the box turns to you, the cover swings open and the disc lifts out of the tray to the middle
    // of the pane, where it can be turned over by hand (drag, or left / right); Back puts it away again
    property bool discMode: false
    property bool artEditing: false          // the box art bubbles are up (the Edit bubble is down)
    property real discOut: 0                 // 0 in the tray .. 1 out, big, in the middle of the pane
    property real discYaw: 0                 // turned about its upright axis: 180 shows the shiny side
    property real discSpin: 0                // the label turning in its own plane, like in a player
    function viewDisc() {
        if (discMode || launching || closing || turning || f < 1) return
        discMode = true
        discOpen.restart()
    }
    function hideDisc() { if (discMode && !discClose.running) discClose.restart() }
    function resetDisc() {                   // at once: a new title, closing, playing
        discOpen.stop(); discClose.stop(); discTurn.stop(); discCoast.stop()
        discMode = false; discOut = 0; discYaw = 0
    }
    SequentialAnimation {
        id: discOpen
        ScriptAction { script: { discYaw = 0; faceCam.to = Math.round(box.yaw / 360) * 360 } }
        ParallelAnimation {
            NumberAnimation { id: faceCam; target: box; property: "yaw"; duration: 420 * Theme.motion; easing.type: Easing.OutCubic }
            NumberAnimation { target: box; property: "opened"; to: 1; duration: 650 * Theme.motion; easing.type: Easing.InOutCubic }
        }
        NumberAnimation { target: root; property: "discOut"; to: 1; duration: 720 * Theme.motion; easing.type: Easing.OutBack; easing.overshoot: 1.1 }
    }
    SequentialAnimation {
        id: discClose
        ScriptAction { script: { discCoast.stop(); discTurn.stop(); settleYaw.to = Math.round(root.discYaw / 360) * 360 } }
        NumberAnimation { id: settleYaw; target: root; property: "discYaw"; duration: 260 * Theme.motion; easing.type: Easing.OutCubic }
        NumberAnimation { target: root; property: "discOut"; to: 0; duration: 520 * Theme.motion; easing.type: Easing.InOutCubic }
        NumberAnimation { target: box; property: "opened"; to: 0; duration: 520 * Theme.motion; easing.type: Easing.InOutCubic }
        ScriptAction { script: root.discMode = false }
    }
    NumberAnimation { id: discTurn; target: root; property: "discYaw"; duration: 320 * Theme.motion; easing.type: Easing.OutCubic }
    function turnDisc(by) { discCoast.stop(); discTurn.to = (discTurn.running ? discTurn.to : discYaw) + by; discTurn.restart() }
    FrameAnimation {                         // out of the case it keeps turning slowly, like in a player
        running: root.discMode && root.discOut === 1 && Theme.motion > 0 && root.visible
        onTriggered: root.discSpin += 45 * frameTime
    }
    Timer {                                  // after a flick it coasts, slowing down
        id: discCoast
        interval: 16; repeat: true
        property real v: 0
        onTriggered: { root.discYaw += v; v *= 0.95; if (Math.abs(v) < 0.05) stop() }
    }

    // episode: a file's uuid ("" = this card); fromStart: ignore where you stopped last time
    function play(episode, fromStart) {
        if (launching) return
        var key = episode || itemKey, again = fromStart === true
        if (fromStart === undefined) {               // not said: ask when there is a place to resume from
            var at = Backend.resumeLabel(key)
            if (at !== "") { resumeAsked(key, at); return }
        }
        resetDisc()
        launching = true
        launchYaw.to = Math.floor(box.yaw / 360) * 360 + 20     // face the camera, turned a little to show the hinge
        launchBox.restart()
        playRequested(function() { Backend.playFrom(key, again) })
    }
    // keyboard and controller (Settings > Playback > Controls): back closes, left / right turn a box set, up / down scroll,
    // Play or View More plays (asking "resume or start over" when it was stopped part-way)
    Keys.onPressed: (e) => {
        var a = Backend.keyAction(e.key, e.modifiers)
        if (discMode) {                      // the disc is out: turn it, or put it away
            if (a === "back" || a === "viewMore") hideDisc()
            else if (a === "left" || a === "right") turnDisc(a === "left" ? -45 : 45)
            else if (a === "play") play(root.cur.uuid || "")
            else return
            e.accepted = true
            return
        }
        if (a === "back") close()
        else if (a === "left") step(-1)
        else if (a === "right") step(1)
        else if (a === "up" || a === "down") {
            var f = flick, top = f.originY, bottom = f.originY + Math.max(0, f.contentHeight - f.height)
            f.contentY = Math.max(top, Math.min(bottom, f.contentY + (a === "down" ? 160 : -160)))
        } else if (a === "play" || a === "viewMore") play(root.cur.uuid || "")
        else return
        e.accepted = true
    }

    // carousel rotation, like a turntable seen from the front: the box in focus spins as it slides to the side
    // and back, the next film slides forward into the middle, the one on the far side drifts back and fades, and a
    // new one fades in behind on the side the films are coming from. At the end the films are swapped (unseen).
    property real turnP: 0                   // 0 .. 1 through a turn
    property int turnDir: 1                  // 1: the films move left (next), -1: they move right (previous)
    property int turnTarget: 0               // the slide coming into focus
    property int twoSide: 1                  // two films: the side the other one waits on
    readonly property real sideScale: 0.5 + 0.12 * spread
    // the films beside the one in focus: as far out as the left pane allows, never over the text on the right
    readonly property real faceW: Math.max(0, box.height - 24) * box.faceWPerH
    // the sheet grows with a big window, contents and all (zoom); the box, which lives outside it, measures the
    // sheet as it is seen: these are its visible place and size
    readonly property real zoom: Math.max(1, Math.min(1.6, Math.min(width / 1600, height / 1000)))
    readonly property real sheetVX: sheet.x + sheet.width * (1 - zoom) / 2
    readonly property real sheetVY: sheet.y + sheet.height * (1 - zoom) / 2
    readonly property real sheetVH: sheet.height * zoom
    readonly property real stageVW: stage.width * zoom
    readonly property real sideX: Math.max(0, stageVW / 2 - 12 * zoom - 0.62 * 0.6 * faceW)
    // the box's size: the front face (turned and spinning, so with room to spare) fits the left pane's width, and in
    // a box set with half a neighbour showing either side of it
    readonly property real fitFaceW: count > 1 ? (stageVW - 24 * zoom) / 1.85 : (stageVW - 48 * zoom) / 1.25
    SequentialAnimation {
        id: carousel
        ParallelAnimation {
            NumberAnimation { target: root; property: "turnP"; from: 0; to: 1; duration: 640 * Theme.motion; easing.type: Easing.InOutCubic }
            NumberAnimation { id: carouselYaw; target: box; property: "yaw"; duration: 640 * Theme.motion; easing.type: Easing.InOutCubic }
        }
        ScriptAction { script: root.finishTurn() }
    }
    function finishTurn() {
        slide = turnTarget
        flick.contentY = 0                   // another film of the set: from its top
        if (count === 2) twoSide = -turnDir      // the film that left is now on that side
        box.yaw = -20 * turnDir                  // where the incoming film landed: facing you, turned a little
        turnP = 0
        box.spinning = Qt.binding(function() { return root.f === 1 && !root.closing && !root.launching && !root.turning })
    }
    readonly property bool turning: carousel.running

    // box sets: the films are pulled out of the set's box into a floating carousel (spread 0 -> 1), bob in a slow
    // wave while idle, and slide back into the box when you leave (spread -> 0) before it flies home
    property real spread: 0
    property real neighFade: 1
    property real wave: 0
    NumberAnimation on wave {
        from: 0; to: Math.PI * 2; duration: 2800; loops: Animation.Infinite
        running: root.visible && root.count > 1 && root.f === 1 && Theme.motion > 0
    }
    NumberAnimation { id: pullOut; target: root; property: "spread"; to: 1; duration: 520 * Theme.motion; easing.type: Easing.OutBack; easing.overshoot: 1.15 }
    ParallelAnimation {
        id: packUp
        property bool turnHome: false
        NumberAnimation { target: root; property: "spread"; to: 0; duration: 170 * Theme.motion; easing.type: Easing.InCubic }
        NumberAnimation { id: packYaw; target: box; property: "yaw"; duration: 170 * Theme.motion; easing.type: Easing.InCubic }
        onFinished: {
            if (turnHome) { root.slide = 0; flick.contentY = 0; box.yaw = -90 }   // swapped while edge-on: the set's own box flies home
            root.flyHome()
        }
    }

    ParallelAnimation {
        id: flyIn
        NumberAnimation { target: root; property: "f"; from: 0; to: 1; duration: 700 * Theme.motion; easing.type: Easing.OutCubic }
        NumberAnimation { target: box; property: "yaw"; from: root.startYaw; to: -388; duration: 700 * Theme.motion; easing.type: Easing.OutCubic }
        onFinished: if (root.count > 1 && !root.closing) pullOut.restart()
    }
    ParallelAnimation {
        id: flyOut
        NumberAnimation { target: root; property: "f"; to: 0; duration: (root.count > 1 ? 360 : 480) * Theme.motion; easing.type: Easing.InOutCubic }
        NumberAnimation { id: flyOutYaw; target: box; property: "yaw"; duration: (root.count > 1 ? 360 : 480) * Theme.motion; easing.type: Easing.InOutCubic }
        onFinished: { root.visible = false; root.closing = false; Backend.reload() }   // edits show in the grid now
    }
    SequentialAnimation {
        id: launchBox
        NumberAnimation { id: launchYaw; target: box; property: "yaw"; duration: 450 * Theme.motion; easing.type: Easing.OutCubic }
        NumberAnimation { target: box; property: "opened"; from: 0; to: 1; duration: 700 * Theme.motion; easing.type: Easing.OutCubic }
    }

    // dim + click-outside-to-close
    Rectangle { anchors.fill: parent; color: Theme.scrim; opacity: root.f }
    MouseArea {
        anchors.fill: parent
        // every button stops here: a right or middle click used to fall through to the poster underneath, which
        // closed this view and opened that poster's instead
        acceptedButtons: Qt.AllButtons
        hoverEnabled: true                    // and no card underneath is hovered (no preview starting behind this view)
        onClicked: (m) => { if (m.button === Qt.LeftButton) root.close() }
        onWheel: (w) => w.accepted = true     // the grid must not scroll away under the box: it flies back to its card
    }

    Rectangle {
        id: sheet
        anchors.centerIn: parent
        // grows with the window (up to a comfortable maximum) instead of staying a fixed card on a big screen
        // laid out for the window divided by the zoom, then drawn that much bigger (text and all)
        width: Math.min(root.width / root.zoom - 48, Math.max(1120, Math.min(1900, root.width / root.zoom * 0.84)))
        height: Math.min(root.height / root.zoom - 48, Math.max(720, Math.min(1240, root.height / root.zoom * 0.88)))
        radius: 16
        color: Theme.panel
        border.color: Theme.lineStrong
        clip: true
        opacity: root.sheetIn
        // grows out of whatever opened it (the card or the button) and shrinks back into it
        transform: [
            Scale { origin.x: sheet.width / 2; origin.y: sheet.height / 2; xScale: root.zoom; yScale: root.zoom },
            Scale { origin.x: root.from.x + root.from.width / 2 - sheet.x; origin.y: root.from.y + root.from.height / 2 - sheet.y
                    xScale: 0.06 + 0.94 * root.sheetIn; yScale: xScale }
        ]
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }            // clicks on the sheet must not close the view

        // left pane: the box lands here (the box itself lives above the sheet, see DvdBox below)
        Rectangle {
            id: stage
            width: Math.max(380, Math.round(sheet.width * 0.42))
            height: sheet.height
            radius: sheet.radius
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#E6000000" }
                GradientStop { position: 1.0; color: Theme.graphite }
            }
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.line }

            Column {
                visible: root.count > 1
                anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 20 }
                spacing: 8
                Text { anchors.horizontalCenter: parent.horizontalCenter; text: (root.cur.label || "").toUpperCase()
                    color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10; font.weight: Font.Bold }
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 6
                    Repeater {
                        model: root.count
                        Rectangle { width: index === root.slide ? 16 : 6; height: 6; radius: 3; color: index === root.slide ? Theme.text : "#4DFFFFFF"
                            Behavior on width { NumberAnimation { duration: 220 * Theme.motion; easing.type: Easing.OutCubic } } }
                    }
                }
            }

            // under the box, fixed in the pane: it does not ride along with the box in focus as the carousel turns
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                y: (box.restY - root.sheetVY + box.height) / root.zoom - height
                text: root.discMode ? "Drag the disc to turn it over" : "Drag to spin \u00B7 scroll to zoom"; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10
                opacity: root.f === 1 && !root.launching && !root.artEditing ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: 200 * Theme.motion } }
            }

            // box art: your own covers for titles the scraper missed (or art you prefer). One small Edit bubble;
            // clicked, it drops away and the asset bubbles spring up one after another (Done sends them back).
            Item {
                id: artTools
                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 18 }
                width: artRow.width; height: artRow.height
                property var assets: [["wrap", "Whole cover", false], ["front", "Front", root.cur.customFront], ["spine", "Spine", root.cur.customSpine],
                                      ["back", "Back", root.cur.customBack], ["disc", "Disc", root.cur.customDisc]]
                property bool canReset: root.cur.customFront === true || root.cur.customBack === true || root.cur.customSpine === true || root.cur.customDisc === true

                Column {
                    id: artRow
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 8
                  Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 6
                    Repeater {
                        model: artTools.assets
                        Springy {
                            small: true
                            want: root.artEditing; inOrder: index + 1; outOrder: artTools.assets.length + 1 - index
                            label: modelData[1] + (modelData[2] ? " \u2713" : "")
                            onClicked: Backend.pickBoxArt(root.cur.key || root.itemKey, modelData[0])
                            tip: modelData[0] === "wrap" ? "One scan of the whole sleeve (back, spine and front side by side): MediaVault finds the spine and wraps it round the box" : ""
                        }
                    }
                  }
                  Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 6
                    Springy {
                        small: true
                        visible: artTools.canReset
                        want: root.artEditing; inOrder: artTools.assets.length + 1; outOrder: 1
                        label: "Reset"
                        onClicked: ["front", "spine", "back", "disc"].forEach(function(f) { Backend.resetBoxArt(root.cur.key || root.itemKey, f) })
                    }
                    Springy {
                        small: true
                        primary: true
                        want: root.artEditing; inOrder: artTools.assets.length + 2; outOrder: 0
                        label: "Done"
                        onClicked: root.artEditing = false
                    }
                  }
                }
                Springy {
                    small: true
                    anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom }
                    want: !root.artEditing; inOrder: artTools.assets.length + 3; outOrder: 0
                    glyph: "\u270E"; label: "Edit"
                    tip: "Add or change the box art: the whole cover, front, spine, back or disc"
                    onClicked: root.artEditing = true
                }
            }
        }

        // right pane: metadata
        Item {
            id: pane
            anchors { left: stage.right; right: parent.right; top: parent.top; bottom: parent.bottom }
            transform: Translate { x: 24 * (1 - root.sheetIn) }

            // the banner: the title's (or box set's) best-rated backdrop across the top of this pane, fading into the
            // panel. It scrolls away at half speed; the text over it sits on soft bubbles so it stays readable.
            readonly property real bannerH: Math.min(300, Math.max(200, pane.width * 0.42))
            Item {
                id: bannerBox
                visible: root.hasBanner
                anchors { left: parent.left; right: parent.right; top: parent.top }
                height: pane.bannerH
                y: -flick.contentY * 0.5
                clip: true
                Image {
                    anchors.fill: parent
                    source: root.info.banner || ""
                    fillMode: Image.PreserveAspectCrop
                    asynchronous: true
                    sourceSize.width: 1600
                    opacity: status === Image.Ready ? 1 : 0
                    Behavior on opacity { NumberAnimation { duration: 300 * Theme.motion } }
                }
                Rectangle {          // fades into the panel's own colour
                    id: bannerFade
                    anchors.fill: parent
                    // the panel colour is slightly see-through: end on it fully opaque so no edge of the picture shows
                    readonly property color c: Qt.color(Theme.panel)
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: Qt.rgba(bannerFade.c.r, bannerFade.c.g, bannerFade.c.b, 0.10) }
                        GradientStop { position: 0.45; color: Qt.rgba(bannerFade.c.r, bannerFade.c.g, bannerFade.c.b, 0.40) }
                        GradientStop { position: 0.80; color: Qt.rgba(bannerFade.c.r, bannerFade.c.g, bannerFade.c.b, 0.85) }
                        GradientStop { position: 1.0; color: Qt.rgba(bannerFade.c.r, bannerFade.c.g, bannerFade.c.b, 1.0) }
                    }
                }
            }

            // drop pictures (files, or one from a web page) or subtitle files anywhere on this side
            component PictureDrop: DropArea {
                function takes(d) { return d.hasUrls || d.hasHtml || /^https?:/i.test(d.text) || d.formats.some(function(f) { return /image/i.test(f) }) }
                signal taken()
                onEntered: (d) => { d.accepted = takes(d) }
                onDropped: (d) => { if (!takes(d)) return
                    Backend.dropGalleryImages(root.infoKey, d.urls, d.hasHtml ? d.html : "", d.hasText ? d.text : ""); d.accept(Qt.CopyAction); taken() }
            }
            PictureDrop {
                id: paneDrop
                anchors { fill: parent; margins: 8 }
                z: 5
                enabled: root.f === 1 && !root.setSlide && !fixMatch.visible
                Rectangle {
                    anchors.fill: parent; radius: 12
                    color: Qt.rgba(Qt.color(Theme.blue).r, Qt.color(Theme.blue).g, Qt.color(Theme.blue).b, 0.14)
                    border.color: Theme.blue; border.width: 2
                    opacity: paneDrop.containsDrag ? 1 : 0
                    Behavior on opacity { NumberAnimation { duration: 140 * Theme.motion } }
                    Rectangle { anchors.centerIn: parent; width: dropLabel.implicitWidth + 32; height: 36; radius: 18; color: Theme.blue
                        Text { id: dropLabel; anchors.centerIn: parent; text: "Drop pictures for the Gallery, or subtitles"; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.Bold } }
                }
            }

            Flickable {
                id: flick
                SmoothWheel { view: flick; step: 160 }
                anchors { left: parent.left; right: parent.right; top: parent.top; bottom: actions.top; leftMargin: 20; rightMargin: 20; topMargin: 28; bottomMargin: 12 }
                contentHeight: col.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                ColumnLayout {
                    id: col
                    // inset inside the (clipped) scroll area, so the cards' rounded edges show
                    x: 12
                    width: flick.width - 26
                    spacing: 14
                    // keys that reach here came from a text box in this column (it does what it does with them first):
                    // Enter must not play the film, nor the arrows turn the set. Back (Esc) ends the edit, and saves it.
                    Keys.onPressed: (e) => {
                        var at = root.Window.activeFocusItem
                        if (at && at.readOnly === true) return          // text you only selected to copy
                        if (at !== root && Backend.keyAction(e.key, e.modifiers) === "back") root.forceActiveFocus()
                        e.accepted = true
                    }
                    // with a banner the title sits lower, on the banner's fading edge, leaving the picture its space
                    Item { visible: root.hasBanner; Layout.preferredHeight: pane.bannerH * 0.42; Layout.fillWidth: true }

                    // fixed header: what this is, and the tools for it
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.rightMargin: 48                 // clear of the close button
                        spacing: 10
                        Text {
                            Bubble { z: -1 }
                            text: root.setSlide ? "BOX SET · " + (root.d.episodes || []).length + " FILMS"
                                  : root.d.isSet ? (root.cur.label + " · " + (root.d.title || "")).toUpperCase()
                                  : ((root.d.isShow ? "SERIES" : "MOVIE") + (root.d.year ? " · " + root.d.year : ""))
                            elide: Text.ElideRight; Layout.fillWidth: true
                            color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11; font.weight: Font.Bold
                        }
                        GlassButton { small: true; visible: root.setSlide; label: "Ungroup"; tip: "Split this box set back into separate films"
                            onClicked: { Backend.ungroupSet(root.itemKey); root.close() } }
                        GlassButton { small: true; visible: (root.info.filePath || "") !== ""; label: "Show in folder"
                            tip: "Open the video's folder in File Explorer, with the file selected"
                            onClicked: Backend.showInFolder(root.info.filePath) }
                        GlassButton { id: matchBtn; small: true; visible: root.info.canMatch === true; label: "Fix Scraped Data\u2026"
                            tip: "Wrong title, cover or details? Search every site and pick what to use"; onClicked: root.fixData() }
                    }
                    // the sections, in the order chosen in Settings > Appearance > View More layout
                    Repeater {
                        model: root.order
                        Loader {
                            id: section
                            Layout.fillWidth: true
                            Layout.topMargin: modelData === "title" ? -8 : 0
                            // the title and score cards are as wide as the synopsis box; their text sits inset inside
                            readonly property bool carded: root.hasBanner && (modelData === "title" || modelData === "rating")
                            Layout.leftMargin: carded ? root.cardInset : 0
                            Layout.rightMargin: carded ? root.cardInset : 0
                            active: root.showSection(modelData)
                            visible: active
                            sourceComponent: ({ title: secTitle, rating: secRating, meta: secMeta, synopsis: secSynopsis, subtitles: secSubs, cast: secCast, gallery: secGallery,
                                                tags: secTags, boxset: secBoxSet, notes: secNotes, list: secList })[modelData] || null
                            // the title and score blocks sit on the banner: a soft bubble behind each keeps them readable
                            Bubble { z: -1; visible: section.carded && parent.active
                                     x: -root.cardInset; width: parent.width + 2 * root.cardInset; y: -5; height: parent.height + 10; radius: 12 }
                        }
                    }
                }
            }

            // a description: just its text in a box that fits it; with none, "Add description", which opens the box
            component Synopsis: Item {
                id: syn
                property string value: ""
                property alias placeholderText: synArea.placeholderText
                property bool adding: false
                signal saved(string text)
                Layout.fillWidth: true
                implicitHeight: synArea.visible ? synBox.implicitHeight : addBox.height
                ColumnLayout {
                    id: synBox
                    width: parent.width
                    Area {
                        id: synArea
                        visible: syn.adding || editing || text !== ""
                        Layout.fillWidth: true
                        fit: true; resizable: true; sizeKey: "synopsis_box_height"      // long text: drag the corner; remembered for every title
                        text: syn.value
                        onEditingChanged: if (!editing) { syn.adding = false; if (text !== syn.value) syn.saved(text) }
                    }
                }
                Rectangle {
                    id: addBox
                    visible: !synArea.visible
                    width: parent.width; height: 38; radius: 10
                    color: addArea.containsMouse ? Qt.lighter(Theme.slate, 1.25) : Theme.slate
                    border.color: addArea.containsMouse ? Theme.faint : Theme.line
                    Behavior on color { ColorAnimation { duration: 120 * Theme.motion } }
                    Text { x: 12; anchors.verticalCenter: parent.verticalCenter; text: "Add description"; font.pixelSize: 13
                        color: addArea.containsMouse ? Theme.text : Theme.faint }
                    MouseArea { id: addArea; anchors.fill: parent
                        hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: { syn.adding = true; synArea.edit() } }
                }
            }
            component Caption: Text { color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11 }
            // a soft panel-coloured pill behind text that sits on the banner (only while there is a banner)
            component Bubble: Rectangle {
                visible: root.hasBanner
                x: -8; y: -4
                width: parent.contentWidth !== undefined ? parent.contentWidth + 16 : parent.width + 16
                height: parent.height + 8
                radius: 8
                color: Qt.rgba(Qt.color(Theme.panel).r, Qt.color(Theme.panel).g, Qt.color(Theme.panel).b, 0.62)
                border.color: Theme.line
            }

            // ---- title. In a box set it is also a dropdown of the set's films (the arrow says so)
            Component {
                id: secTitle
                ColumnLayout {
                id: titleCol
                spacing: 2
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    TextMetrics { id: tm; font: titleField.font; text: titleField.text }
                    Field {
                        id: titleField
                        // every title: shown as text until the pencil (or a click on it) starts editing; in a box set a
                        // click opens the list of its films instead
                        readonly property bool picker: !root.renaming
                        // sized from the scroll column's fixed width, never from this layout's own width: a width
                        // that depends on itself made Qt re-lay it out every frame (the dashboard slowed down)
                        // the room left inside the card after the arrow (box sets) and the pencil: a long title is cut
                        // short (it scrolls on hover) so the pencil always stays in the card
                        readonly property real room: col.width - (root.hasBanner ? 2 * root.cardInset : 0) - (root.d.isSet === true ? 84 : 48)
                        Layout.preferredWidth: root.renaming ? room : Math.min(tm.advanceWidth + 6, room)
                        text: root.info.title || ""
                        font.pixelSize: 28; font.weight: Font.ExtraBold; font.letterSpacing: -0.6
                        leftPadding: 0; rightPadding: 0
                        readOnly: picker
                        // not editing: a marquee shows the title (and scrolls it on hover)
                        color: activeFocus && !picker ? Theme.text : "transparent"
                        HoverHandler { id: titleHover }
                        Marquee {
                            visible: !titleField.activeFocus || titleField.picker
                            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
                            text: titleField.text; font: titleField.font; color: Theme.text
                            active: titleHover.hovered
                        }
                        background: Rectangle { color: "transparent"; Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1
                            color: titleField.activeFocus && !titleField.picker ? Theme.blue : "transparent" } }
                        MouseArea { anchors.fill: parent; visible: titleField.picker; cursorShape: Qt.PointingHandCursor
                            onClicked: root.d.isSet === true ? titleMenu.begin(chev) : root.startRename() }
                        onActiveFocusChanged: if (!activeFocus && !picker) root.commitTitle()
                        onAccepted: if (!picker) root.commitTitle()
                        Keys.onEscapePressed: (e) => { if (root.renaming) { root.restoreTitle(); root.renaming = false; root.forceActiveFocus() } else e.accepted = false }
                        Component.onCompleted: root.titleEditor = titleField
                    }
                    // dropdown arrow, right after the title
                    Rectangle {
                        id: chev
                        visible: root.d.isSet === true && !root.renaming
                        width: 28; height: 28; radius: 14
                        color: chevArea.containsMouse || titleMenu.opened ? Qt.rgba(1, 1, 1, 0.14) : Qt.rgba(1, 1, 1, 0.06)
                        Behavior on color { ColorAnimation { duration: 120 * Theme.motion } }
                        Canvas {
                            anchors.centerIn: parent; width: 12; height: 8
                            rotation: titleMenu.opened ? 180 : 0
                            Behavior on rotation { NumberAnimation { duration: 200 * Theme.motion; easing.type: Easing.OutCubic } }
                            onPaint: { var c = getContext("2d"); c.reset(); c.strokeStyle = "#FFFFFF"; c.lineWidth = 1.8; c.lineCap = "round"; c.lineJoin = "round"
                                c.beginPath(); c.moveTo(1.5, 1.5); c.lineTo(6, 6); c.lineTo(10.5, 1.5); c.stroke() }
                        }
                        MouseArea { id: chevArea; anchors.fill: parent; anchors.margins: -4; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: titleMenu.begin(chev) }
                    }
                    // a pencil to rename what is shown (a title, a box set, or the film in focus); while editing it
                    // turns into a check mark that saves the new name (Enter saves too, Esc puts the old one back)
                    Rectangle {
                        id: pencil
                        width: 28; height: 28; radius: 14
                        color: root.renaming ? (penArea.containsMouse ? Qt.lighter(Theme.blue, 1.15) : Theme.blue)
                                             : penArea.containsMouse ? Qt.rgba(1, 1, 1, 0.14) : Qt.rgba(1, 1, 1, 0.06)
                        Behavior on color { ColorAnimation { duration: 140 * Theme.motion } }
                        scale: penArea.pressed ? 0.9 : 1
                        Behavior on scale { NumberAnimation { duration: 120 * Theme.motion; easing.type: Easing.OutCubic } }
                        Canvas {
                            id: penIcon
                            anchors.centerIn: parent; width: 14; height: 14
                            readonly property bool check: root.renaming
                            onCheckChanged: requestPaint()
                            onPaint: {
                                var c = getContext("2d"); c.reset(); c.strokeStyle = "#FFFFFF"; c.lineWidth = 1.7; c.lineCap = "round"; c.lineJoin = "round"
                                c.beginPath()
                                if (check) { c.moveTo(2, 7.5); c.lineTo(5.5, 11); c.lineTo(12, 3) }
                                else {   // a pencil, tip at the bottom left
                                    c.moveTo(2, 12); c.lineTo(2.6, 9.2); c.lineTo(9.8, 2); c.lineTo(12, 4.2); c.lineTo(4.8, 11.4); c.closePath()
                                    c.moveTo(8.2, 3.6); c.lineTo(10.4, 5.8)
                                }
                                c.stroke()
                            }
                        }
                        MouseArea {      // takes no focus: the title keeps it until this click decides
                            id: penArea; anchors.fill: parent; anchors.margins: -4; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: root.renaming ? root.commitTitle() : root.startRename()
                        }
                        Tip { visible: penArea.containsMouse; delay: 400; text: root.renaming ? "Save the name" : "Rename" }
                    }
                    Item { Layout.fillWidth: true }
                }
                // the original title (or the English one, with Titles set to Original): small, searchable too
                Copyable {
                    visible: (root.info.subtitle || "") !== ""
                    Layout.fillWidth: true
                    Layout.rightMargin: 40
                    text: root.info.subtitle || ""
                    color: Theme.muted; font.pixelSize: 15; font.weight: Font.Medium
                }
                // a JAV film: its code (SONE-360); a click copies it
                RowLayout {
                    visible: (root.info.code || "") !== ""
                    Layout.fillWidth: true
                    Layout.topMargin: 6
                    spacing: 8
                    Text { text: "CODE"; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10 }    // just its own width
                    Rectangle {
                        implicitWidth: codeText.implicitWidth + 16; implicitHeight: 22; radius: 6
                        color: codeArea.containsMouse ? Qt.rgba(1, 1, 1, 0.14) : Qt.rgba(1, 1, 1, 0.07)
                        border.color: Qt.rgba(1, 1, 1, 0.14)
                        Behavior on color { ColorAnimation { duration: 120 * Theme.motion } }
                        Text { id: codeText; anchors.centerIn: parent; text: root.info.code || ""; color: Theme.text
                            font.family: Theme.mono; font.pixelSize: 12; font.weight: Font.Bold }
                        MouseArea { id: codeArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: Backend.copyText(root.info.code) }
                        Tip { visible: codeArea.containsMouse; delay: 400; text: "Copy" }
                    }
                    Item { Layout.fillWidth: true }
                }
                // every other title: English, Romanized, Native, then other languages (folded away until asked for)
                ColumnLayout {
                    id: altGrid
                    property bool showOther: false
                    visible: (root.info.altTitles || []).length > 0
                    Layout.fillWidth: true
                    Layout.rightMargin: 40
                    Layout.topMargin: 6
                    spacing: 4
                    Repeater {
                        model: root.info.altTitles || []
                        delegate: Item {     // one row per group: its name, then its titles
                            readonly property bool folded: modelData.group === "other" && !altGrid.showOther
                            Layout.fillWidth: true
                            implicitHeight: altRow.implicitHeight
                            RowLayout {
                                id: altRow
                                width: altGrid.width
                                spacing: 12
                                Text { Layout.preferredWidth: 104; Layout.alignment: Qt.AlignTop; topPadding: 1
                                    text: modelData.label.toUpperCase(); color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10 }
                                Copyable {                  // the titles can be selected; folded, a click shows them
                                    Layout.fillWidth: true
                                    text: parent.parent.folded ? modelData.titles.length + (modelData.titles.length === 1 ? " title" : " titles") + " \u2014 show"
                                                               : modelData.titles.join("  \u00B7  ")
                                    color: parent.parent.folded ? Theme.blue : Theme.muted
                                    font.pixelSize: 12
                                    MouseArea { anchors.fill: parent; enabled: parent.parent.parent.folded
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: altGrid.showOther = true }
                                }
                            }
                        }
                    }
                }
                }
            }

            // ---- star ratings: the audience score (scraped) and yours
            Component {
                id: secRating
                ColumnLayout {
                    spacing: 6
                    // TMDB / IMDb: five stars out of 10
                    RowLayout {
                        visible: root.info.score !== undefined && root.info.score !== null && root.info.scoreSource !== "anilist" && root.info.scoreSource !== "kitsu"
                        spacing: 10
                        Caption { text: "AUDIENCE"; Layout.preferredWidth: 84 }
                        Item {
                            implicitWidth: audBack.implicitWidth; implicitHeight: audBack.implicitHeight
                            Text { id: audBack; text: "\u2605\u2605\u2605\u2605\u2605"; color: Theme.edge; font.pixelSize: 18 }
                            Item {   // filled part: the score as a fraction of five stars
                                width: audBack.width * Math.max(0, Math.min(1, (root.info.score || 0) / 10)); height: audBack.height; clip: true
                                Text { text: "\u2605\u2605\u2605\u2605\u2605"; color: Theme.amber; font.pixelSize: 18 }
                            }
                        }
                        Text { text: (root.info.score || 0).toFixed(1) + " / 10"; color: Theme.dim; font.family: Theme.mono; font.pixelSize: 12 }
                    }
                    // AniList / Kitsu: the average score as a percentage, with AniList's colours (green 75+, orange 61+, red below)
                    RowLayout {
                        readonly property int pct: Math.round((root.info.score || 0) * 10)
                        readonly property color tone: pct >= 75 ? "#7BD555" : pct >= 61 ? "#F79A63" : "#E85D75"
                        visible: root.info.score !== undefined && root.info.score !== null && (root.info.scoreSource === "anilist" || root.info.scoreSource === "kitsu")
                        spacing: 10
                        Caption { text: root.info.scoreSource === "kitsu" ? "KITSU" : "ANILIST"; Layout.preferredWidth: 84 }
                        Text { text: parent.pct + "%"; color: parent.tone; font.pixelSize: 20; font.weight: Font.ExtraBold }
                        Rectangle {
                            Layout.preferredWidth: 120; Layout.preferredHeight: 6; radius: 3; color: Theme.fill
                            Rectangle { width: parent.width * Math.min(1, parent.parent.pct / 100); height: parent.height; radius: 3; color: parent.parent.tone }
                        }
                        Text { text: "average score"; color: Theme.dim; font.family: Theme.mono; font.pixelSize: 11 }
                    }
                    RowLayout {
                        spacing: 10
                        Caption { text: "YOUR SCORE"; Layout.preferredWidth: 84 }
                        Row {
                            id: stars
                            spacing: 2
                            property int value: root.info.rating || 0
                            Repeater {
                                model: 5
                                Text {
                                    text: index < stars.value ? "\u2605" : "\u2606"
                                    color: index < stars.value ? Theme.green : "#4DFFFFFF"; font.pixelSize: 22
                                    MouseArea {
                                        anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                        onClicked: { stars.value = (stars.value === index + 1) ? 0 : index + 1; Backend.setRating(root.infoKey, stars.value) }
                                    }
                                }
                            }
                        }
                        Text { visible: stars.value === 0; text: "Tap to rate"; color: Theme.faint; font.pixelSize: 11 }
                    }
                }
            }

            // ---- read-only facts from the file (resolution, codec, file type, audio, frame rate, length)
            Component {
                id: secMeta
                Flow {
                    spacing: 6
                    Repeater {
                        model: root.info.facts || []
                        Rectangle {
                            height: 26; width: lockRow.implicitWidth + 18; radius: 6; color: "#99000000"; border.color: Theme.line
                            Row {
                                id: lockRow; anchors.centerIn: parent; spacing: 6
                                Text { text: modelData.label.toUpperCase(); color: "#66FFFFFF"; font.family: Theme.mono; font.pixelSize: 10; anchors.verticalCenter: parent.verticalCenter }
                                Copyable { text: modelData.value; color: "#D9FFFFFF"; font.family: Theme.mono; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter; wrapMode: TextEdit.NoWrap }
                            }
                        }
                    }
                }
            }

            Component {
                id: secSynopsis
                ColumnLayout {
                    spacing: 8
                    // a film in a box set: only its own episode name and synopsis here (the set's synopsis is on the set's
                    // own page). Until you write one, the episode synopsis starts as a copy of the set's.
                    readonly property bool linked: root.info.inSet === true && !!(root.info.boxSet && root.info.boxSet.key)
                    readonly property bool episodeOnly: linked && !root.setSlide
                    Caption { visible: !parent.episodeOnly; text: root.setSlide ? "BOX SET SYNOPSIS" : "SYNOPSIS" }
                    Synopsis {
                        visible: !parent.episodeOnly
                        placeholderText: root.setSlide ? "What this box set is: the story across its films" : "Description"
                        value: root.info.synopsis || ""
                        onSaved: (text) => {
                            Backend.setSynopsis(root.infoKey, text)
                            root.info.synopsis = text
                            if (root.d.isSet) root.d.synopsis = text      // the set's own page, if it is the one open
                        }
                    }
                    // a Japanese description into English; this file's .nfo (read it, open it, or make one)
                    // a film in a box set (an OVA's "#2"): its own episode name and what happens in it
                    Caption { visible: root.info.inSet === true; text: "EPISODE"; Layout.topMargin: parent.episodeOnly ? 0 : 6 }
                    Field {
                        visible: root.info.inSet === true
                        Layout.fillWidth: true
                        placeholderText: "Episode name"
                        text: root.info.episodeTitle || ""
                        onAccepted: focus = false
                        onActiveFocusChanged: if (!activeFocus && text !== (root.info.episodeTitle || "")) { Backend.setEpisodeTitle(root.infoKey, text); root.info.episodeTitle = text }
                    }
                    Synopsis {
                        visible: root.info.inSet === true
                        placeholderText: "What happens in this episode"
                        value: root.info.episodeSynopsis || ""
                        // saved only once you change it: until then it follows the box set's synopsis
                        onSaved: (text) => { Backend.setEpisodeSynopsis(root.infoKey, text); root.info.episodeSynopsis = text }
                    }
                    // translate and the .nfo buttons: under the synopsis, or a box-set film's episode synopsis
                    Flow {
                        Layout.fillWidth: true
                        function ja(t) {
                            t = t || ""
                            var n = (t.match(/[\u3040-\u30ff\u3400-\u9fff]/g) || []).length, all = t.replace(/\s/g, "").length
                            return all >= 4 && n / all > 0.3
                        }
                        // the title or the description in Japanese
                        readonly property bool japanese: ja(root.info.synopsis) || ja(root.info.title)
                        visible: japanese || (root.info.nfo || "") !== ""          // a film in a box set has its own .nfo too
                        spacing: 8
                        GlassButton { small: true; visible: parent.japanese; label: "Translate to English"
                            tip: "The title and description, whichever is in Japanese (the Japanese title is kept as the original). DeepL with a key in Settings \u203A Privacy & Services \u203A Integrations, else Google Translate"
                            onClicked: Backend.translateSynopsis(root.infoKey) }
                        GlassButton { small: true; visible: root.info.nfo === "none"; label: "Create .nfo"
                            tip: "A .nfo beside the video, filled with these details, opened for you to edit"
                            onClicked: Backend.createNfo(root.infoKey) }
                        GlassButton { small: true; visible: root.info.nfo === "has"; label: "Open .nfo"
                            tip: "The .nfo beside the video, in your text editor. What you change here goes into it by itself"
                            onClicked: Backend.openNfo(root.infoKey) }
                        GlassButton { small: true; visible: root.info.nfo === "has"; label: "Import from .nfo"
                            tip: "Use the title, description, date, genres, studios, tags, cast and box set from the .nfo beside the video"
                            onClicked: Backend.readNfo(root.infoKey) }
                        GlassButton { small: true; visible: root.info.nfo === "has"; label: "Write to .nfo"
                            tip: "Write the details shown here into the .nfo now. Your changes already go there by themselves"
                            onClicked: Backend.updateNfo(root.infoKey) }
                        GlassButton { small: true; visible: root.info.nfo === "has"; label: "Reset .nfo"
                            tip: "Make the .nfo again with only what MediaVault reads, combining these details with every .nfo beside the video. The old file goes to MediaVault's backups"
                            onClicked: Backend.rewriteNfo(root.infoKey) }
                    }
                }
            }

            // ---- subtitles: what the video has, adding your own, finding some online. A series: how many episodes have any
            Component {
                id: secSubs
                ColumnLayout {
                    id: subs
                    spacing: 8
                    property int again: 0
                    property var got: { again; return root.info ? Backend.subtitles(root.infoKey) : ({}) }
                    readonly property var rows: got.rows || []
                    readonly property bool series: (got.episodes || 0) > 0
                    property var found: []
                    property var fetching: ({})                 // id -> {f: 0 to 1 (-1: size not known), done, error}
                    function mark(id, what) { var m = Object.assign({}, fetching); m[id] = what; fetching = m }
                    property string note: ""
                    property bool looking: false
                    readonly property string forKey: root.infoKey
                    onForKeyChanged: { found = []; fetching = ({}); note = ""; looking = false }
                    Connections {
                        target: Backend
                        function onSubtitlesChanged(key) { if (key === root.infoKey) subs.again++ }
                        function onSubtitleProgress(key, id, f) { if (key === root.infoKey) subs.mark(id, { f: f }) }
                        function onSubtitleDone(key, id, error) { if (key === root.infoKey) subs.mark(id, error ? { error: error } : { done: true }) }
                        function onSubtitlesFound(key, list, message) {
                            if (key !== root.infoKey) return
                            subs.looking = false; subs.fetching = ({}); subs.found = list; subs.note = message }
                    }
                    Caption { text: "SUBTITLES" }
                    RowLayout {
                        spacing: 8
                        visible: subs.series || subs.rows.length === 0
                        Rectangle { width: 8; height: 8; radius: 4
                            color: !subs.got.known ? Theme.faint : (subs.series ? subs.got.have === subs.got.episodes : false) ? Theme.green : Theme.amber }
                        Text {
                            color: Theme.soft; font.pixelSize: 13
                            text: subs.series ? subs.got.have + " of " + subs.got.episodes + " episodes have subtitles" + (subs.got.known ? "" : " (still checking)")
                                  : subs.got.known ? "No subtitles" : "No subtitle files. The video itself is still to be checked"
                        }
                    }
                    Repeater {
                        model: subs.rows
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: 42; radius: 10
                            color: Theme.slate; border.color: Theme.line
                            RowLayout {
                                anchors { fill: parent; leftMargin: 12; rightMargin: 8 }
                                spacing: 10
                                Rectangle { width: 8; height: 8; radius: 4; color: Theme.green }
                                Text { text: modelData.label; color: Theme.text; font.pixelSize: 13; font.weight: Font.DemiBold }
                                Text { text: modelData.detail; color: Theme.faint; font.pixelSize: 12; elide: Text.ElideRight; Layout.fillWidth: true }
                                Dropdown {
                                    visible: modelData.path !== "" && modelData.lang === ""
                                    implicitHeight: 28
                                    options: [{ value: "", label: "Set language" }].concat(Backend.subtitleLanguages().map(function(l) { return { value: l.code, label: l.name } }))
                                    onChosen: (v) => { if (v !== "") Backend.setSubtitleLanguage(root.infoKey, modelData.path, v) }
                                }
                                GlassButton { small: true; visible: modelData.path !== ""; label: "Remove"; tip: "Move this subtitle file to the Recycle Bin"
                                    onClicked: Backend.removeSubtitle(root.infoKey, modelData.path) }
                            }
                        }
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 8
                        GlassButton { small: true; label: "Import subtitles\u2026"
                            tip: subs.series ? "Pick the files for several episodes at once: each goes to its episode by the S01E02 in its name"
                                             : "SRT, ASS, SSA, VTT or SUB files from this PC, copied beside the video"
                            onClicked: Backend.importSubtitles(root.infoKey) }
                        GlassButton { small: true; visible: !subs.series; label: subs.looking ? "Looking\u2026" : "Find online"; enabled: !subs.looking
                            tip: "Search Subtitle Cat, and OpenSubtitles and Subtitle Nexus with your own keys, in your language. Pick one from the list"
                            onClicked: { subs.looking = true; subs.note = ""; subs.found = []; Backend.findSubtitles(root.infoKey) } }
                        GlassButton { small: true; visible: subs.found.length > 0; label: "Hide results"; onClicked: subs.found = [] }
                    }
                    Text { visible: subs.note !== ""; text: subs.note; color: Theme.faint; font.pixelSize: 12; wrapMode: Text.Wrap; Layout.fillWidth: true }
                    Repeater {
                        model: subs.found
                        Rectangle {
                            id: hit
                            readonly property var state_: subs.fetching[modelData.id] || ({})
                            readonly property bool busy: state_.f !== undefined && !state_.done && !state_.error
                            readonly property bool unknown: busy && state_.f < 0
                            Layout.fillWidth: true
                            implicitHeight: hitCol.implicitHeight + 18; radius: 10
                            clip: true
                            color: hitArea.containsMouse && !busy ? Qt.rgba(1, 1, 1, 0.12) : Theme.fill
                            border.color: state_.done ? Theme.green : Theme.line
                            Column {
                                id: hitCol
                                anchors { left: parent.left; right: hitState.left; leftMargin: 12; rightMargin: 10; verticalCenter: parent.verticalCenter }
                                spacing: 5
                                Text { width: parent.width; text: modelData.release || "Unnamed"; color: Theme.text; font.pixelSize: 12; font.weight: Font.DemiBold; elide: Text.ElideRight }
                                Flow {
                                    width: parent.width
                                    spacing: 10
                                    Rectangle {                     // where it is from
                                        width: fromText.implicitWidth + 14; height: 18; radius: 9
                                        color: Qt.alpha(fromText.color, 0.22)
                                        Text { id: fromText; anchors.centerIn: parent; text: modelData.source; font.pixelSize: 10; font.weight: Font.Bold
                                            color: modelData.source === "OpenSubtitles" ? Theme.blue : modelData.source === "Subtitle Nexus" ? Theme.green : Theme.amber }
                                    }
                                    component Fact: Text { height: 18; verticalAlignment: Text.AlignVCenter; color: Theme.faint; font.pixelSize: 11 }
                                    Fact { visible: modelData.downloads >= 0; text: "\u2193 " + Number(modelData.downloads).toLocaleString(Qt.locale("en_US"), "f", 0) + (modelData.downloads === 1 ? " download" : " downloads") }
                                    Fact { visible: modelData.votes > 0; color: Theme.amber
                                        text: "\u2605 " + Number(modelData.rating).toFixed(1) + " / 10 (" + modelData.votes + (modelData.votes === 1 ? " vote)" : " votes)") }
                                    Fact { visible: modelData.liked; text: "\u2665 Liked"; color: Theme.green }
                                    Fact { visible: modelData.downloads >= 0 && !(modelData.votes > 0) && !modelData.liked; text: "No ratings yet" }
                                    Repeater { model: modelData.about; Fact { text: modelData } }
                                }
                                Text { visible: !!hit.state_.error; width: parent.width; text: hit.state_.error || ""; color: Theme.red; font.pixelSize: 11; wrapMode: Text.Wrap }
                            }
                            Text {
                                id: hitState
                                anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                                font.pixelSize: 11; font.weight: Font.DemiBold
                                color: hit.state_.done ? Theme.green : hit.state_.error ? Theme.red : Theme.muted
                                text: hit.state_.done ? "\u2713 Added" : hit.state_.error ? "Try again" : hit.unknown ? "Downloading\u2026"
                                      : hit.busy ? Math.round(hit.state_.f * 100) + "%" : hitArea.containsMouse ? "Download" : ""
                            }
                            Rectangle {                             // the download, along the bottom edge
                                anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 1 }
                                height: 4; radius: 2; color: Theme.edge
                                opacity: hit.busy ? 1 : 0
                                Behavior on opacity { NumberAnimation { duration: 260 * Theme.motion } }
                                Rectangle {
                                    height: parent.height; radius: 2; color: Theme.blue
                                    width: hit.unknown ? parent.width * 0.3 : parent.width * Math.max(0, Math.min(1, hit.state_.f || 0))
                                    x: hit.unknown ? parent.width * 0.7 * slide.p : 0
                                    Behavior on width { enabled: hit.busy; NumberAnimation { duration: 180 * Theme.motion; easing.type: Easing.OutCubic } }
                                }
                                SequentialAnimation {               // no size given: it moves to and fro
                                    id: slide
                                    property real p: 0
                                    running: hit.unknown && Theme.motion > 0; loops: Animation.Infinite
                                    NumberAnimation { target: slide; property: "p"; from: 0; to: 1; duration: 700; easing.type: Easing.InOutQuad }
                                    NumberAnimation { target: slide; property: "p"; from: 1; to: 0; duration: 700; easing.type: Easing.InOutQuad }
                                }
                            }
                            MouseArea { id: hitArea; anchors.fill: parent; hoverEnabled: true; enabled: !hit.busy && !hit.state_.done
                                cursorShape: Qt.PointingHandCursor
                                onClicked: { subs.mark(modelData.id, { f: -1 }); Backend.downloadSubtitle(root.infoKey, modelData.id) } }
                        }
                    }
                }
            }

            // ---- cast: photo, name and part, scrolling sideways
            Component {
                id: secCast
                ColumnLayout {
                    spacing: 8
                    Caption { text: "CAST" }
                    ListView {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 140
                        id: castList
                        orientation: ListView.Horizontal
                        interactive: false                      // the page's wheel passes over it (SideWheel scrolls it)
                        SideWheel { view: castList }
                        SideWheel { view: castList; shift: true }
                        SideArrows { id: castListArrows; view: castList }
                        spacing: 12
                        clip: true
                        leftMargin: 8; rightMargin: 8       // room for the hover glow (the faces sit 8 down for the top)
                        boundsBehavior: Flickable.StopAtBounds
                        model: root.info.cast || []
                        ScrollBar.horizontal: ScrollBar { policy: castListArrows.hovered && castListArrows.more ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded }
                        // the last tile adds someone (to this title; a selection on the dashboard adds to many)
                        footer: Item {
                            width: 76 + (castList.count ? 12 : 0); height: 120
                            Column {
                                x: castList.count ? 12 : 0
                                width: 76
                                spacing: 5
                                topPadding: 8               // in line with the faces
                                Rectangle {
                                    id: addFace
                                    width: 64; height: 64; radius: 32
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    color: addHover.hovered ? Theme.fillHover : "transparent"
                                    border.color: addHover.hovered ? Theme.blue : Theme.line
                                    border.width: 1.5
                                    scale: addTap.pressed ? 0.94 : 1
                                    Behavior on scale { NumberAnimation { duration: 120 * Theme.motion; easing.type: Easing.OutCubic } }
                                    Behavior on border.color { ColorAnimation { duration: 140 * Theme.motion } }
                                    Text { anchors.centerIn: parent; text: "+"; color: addHover.hovered ? Theme.blue : Theme.muted; font.pixelSize: 24 }
                                    HoverHandler { id: addHover; cursorShape: Qt.PointingHandCursor }
                                    TapHandler { id: addTap; onTapped: root.addActor([root.infoKey], addFace) }
                                }
                                Text { width: parent.width; text: "Add actor"; color: Theme.faint; font.pixelSize: 11
                                    horizontalAlignment: Text.AlignHCenter }
                            }
                        }
                        delegate: Column {
                            id: person
                            width: 76
                            spacing: 5
                            topPadding: 8                       // room above for the hover glow
                            property string photo: modelData.photo
                            Rectangle {
                                width: 64; height: 64; radius: 32
                                anchors.horizontalCenter: parent.horizontalCenter
                                color: Theme.slate; border.color: faceHover.hovered ? Theme.blue : Theme.line
                                Behavior on border.color { ColorAnimation { duration: 140 * Theme.motion } }
                                Image { anchors.fill: parent; source: person.photo; fillMode: Image.PreserveAspectCrop; asynchronous: true
                                    sourceSize.width: 128; sourceSize.height: 128; visible: person.photo !== ""; cache: false }   // saved round already
                                Text { visible: person.photo === ""; anchors.centerIn: parent; color: "#B3FFFFFF"; font.pixelSize: 18; font.weight: Font.Bold
                                    text: modelData.name.split(" ").filter(function(w) { return w.length }).slice(0, 2).map(function(w) { return w[0] }).join("") }
                                id: faceDisc
                                Rectangle {  // hover: a soft blue glow around the face
                                    anchors { fill: parent; margins: -5 }
                                    radius: width / 2
                                    z: -1
                                    color: "transparent"; border.width: 4
                                    border.color: Theme.blue
                                    opacity: faceHover.hovered ? 0.4 : 0
                                    Behavior on opacity { NumberAnimation { duration: 160 * Theme.motion; easing.type: Easing.OutCubic } }
                                }
                                // hover: the face lifts a little and its ring lights, so it reads as something to click
                                scale: faceTap.pressed ? 0.95 : faceHover.hovered ? 1.08 : 1
                                border.width: faceHover.hovered ? 2 : 1
                                Behavior on scale { NumberAnimation { duration: 180 * Theme.motion; easing.type: Easing.OutCubic } }
                                HoverHandler { id: faceHover; cursorShape: Qt.PointingHandCursor }
                                TapHandler { id: faceTap; onTapped: root.actorAsked(modelData.id, modelData.name, faceDisc) }
                                Tip { visible: faceHover.hovered && !xArea.containsMouse; delay: 700; text: "Their page: photo, details and titles" }
                                // take them out of this title's cast
                                Rectangle {
                                    width: 20; height: 20; radius: 10
                                    x: parent.width - 16; y: -2
                                    color: Theme.graphite; border.color: "#40FFFFFF"
                                    opacity: faceHover.hovered || xArea.containsMouse ? 1 : 0
                                    scale: opacity > 0.5 ? 1 : 0.7
                                    Behavior on opacity { NumberAnimation { duration: 140 * Theme.motion } }
                                    Behavior on scale { NumberAnimation { duration: 160 * Theme.motion; easing.type: Easing.OutBack } }
                                    Text { anchors.centerIn: parent; text: "\u2715"; color: Theme.text; font.pixelSize: 9 }
                                    MouseArea { id: xArea; anchors.fill: parent; anchors.margins: -3; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        onClicked: { Backend.removeActor(root.infoKey, modelData.name); root.refresh() } }
                                    Tip { visible: xArea.containsMouse; delay: 500; text: "Remove from this title" }
                                }
                            }
                            Text { width: parent.width; text: modelData.name; color: faceHover.hovered ? Theme.blue : Theme.text; font.pixelSize: 11; font.weight: Font.DemiBold
                                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                                Behavior on color { ColorAnimation { duration: 140 * Theme.motion } }
                                TapHandler { onTapped: root.actorAsked(modelData.id, modelData.name, faceDisc) }
                                HoverHandler { cursorShape: Qt.PointingHandCursor } }
                            Text { width: parent.width; text: modelData.role; color: Theme.faint; font.pixelSize: 10
                                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight }
                        }
                    }
                }
            }

            // ---- Gallery: wide stills (scraped, or your own); they also play behind the recommended carousel
            Component {
                id: secGallery
              Item {
                implicitHeight: galleryCol.implicitHeight
                ColumnLayout {
                    id: galleryCol
                    width: parent.width
                    spacing: 8
                    RowLayout {
                        Layout.fillWidth: true
                        Caption { text: "GALLERY"; Layout.fillWidth: true }
                        GlassButton { id: galleryBtn; small: true; label: "Add or Import images\u2026"; glyph: "+"; onClicked: galleryMenu.begin(galleryBtn) }
                    }
                    ListView {
                        id: galleryList
                        visible: (root.info.gallery || []).length > 0
                        Layout.fillWidth: true
                        Layout.preferredHeight: 134
                        leftMargin: 6; rightMargin: 6       // room for the hover glow (the tiles sit 6 down for the top)
                        orientation: ListView.Horizontal
                        interactive: false
                        SideWheel { view: galleryList }
                        SideWheel { view: galleryList; shift: true }
                        SideArrows { id: galleryListArrows; view: galleryList }
                        spacing: 10
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: root.info.gallery || []
                        // A delete reloads the row, which starts it over at the left: put it back where it was
                        property real keepX: -1
                        property bool reloaded: false
                        function restore() {
                            if (keepX < 0 || !reloaded || count === 0) return
                            contentX = Math.max(originX, Math.min(originX + Math.max(0, contentWidth - width), keepX))
                            keepX = -1; reloaded = false
                        }
                        onModelChanged: { reloaded = true; Qt.callLater(restore) }
                        onContentWidthChanged: Qt.callLater(restore)
                        // Hover from the row, not each tile: a tile that slides under a still mouse (after a delete, a
                        // scroll or the arrows) gets no hover of its own until the mouse moves, so its X stayed hidden
                        HoverHandler { id: galleryHover }   // inside a ListView it sits on the moving contents: use its window position
                        ScrollBar.horizontal: ScrollBar { policy: galleryListArrows.hovered && galleryListArrows.more ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded }
                        delegate: Rectangle {
                            id: shot
                            y: 6; width: 160; height: 90; radius: 8; color: Theme.slate
                            readonly property bool over: {
                                if (!galleryHover.hovered) return false
                                var p = galleryHover.point.scenePosition, cx = galleryList.contentX, mx = x     // moves re-check it
                                var q = shot.mapFromItem(null, p.x, p.y)
                                return cx === cx && mx === mx && q.x >= 0 && q.y >= 0 && q.x < width && q.y < height
                            }
                            border.color: shot.over ? Theme.blue : Theme.line
                            border.width: shot.over ? 2 : 1
                            Behavior on border.color { ColorAnimation { duration: 140 * Theme.motion } }
                            Rectangle {      // hover: a soft blue glow around it, so it reads as something to click
                                anchors { fill: parent; margins: -5 }
                                radius: parent.radius + 5
                                color: "transparent"; border.width: 4
                                border.color: Theme.blue
                                opacity: shot.over ? 0.4 : 0
                                Behavior on opacity { NumberAnimation { duration: 160 * Theme.motion; easing.type: Easing.OutCubic } }
                            }
                            Text {      // its resolution, small and light, under the picture
                                anchors { top: parent.bottom; topMargin: 4; left: parent.left }
                                text: modelData.size || ""; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10 }
                            Item { anchors.fill: parent; clip: true
                            // hover: the picture leans in and an "open" mark shows, so it reads as something to click
                            Image { anchors.fill: parent; source: modelData.url; fillMode: Image.PreserveAspectCrop; asynchronous: true
                                sourceSize.width: 320; sourceSize.height: 180
                                scale: shot.over ? 1.07 : 1
                                Behavior on scale { NumberAnimation { duration: 260 * Theme.motion; easing.type: Easing.OutCubic } } }
                            Rectangle { anchors.fill: parent; opacity: shot.over ? 1 : 0
                                gradient: Gradient { GradientStop { position: 0.45; color: "#00000000" } GradientStop { position: 1; color: "#B3000000" } }
                                Behavior on opacity { NumberAnimation { duration: 200 * Theme.motion } }
                                Row { anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 7 }
                                    spacing: 5
                                    transform: Translate { y: shot.over ? 0 : 6
                                        Behavior on y { NumberAnimation { duration: 220 * Theme.motion; easing.type: Easing.OutCubic } } }
                                    Text { text: "\u2922"; color: "#FFFFFF"; font.pixelSize: 11 }
                                    Text { text: "View"; color: "#FFFFFF"; font.pixelSize: 11; font.weight: Font.DemiBold } } }
                            MouseArea { id: shotArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: lightbox.open(index) }
                            Rectangle {      // remove
                                visible: shot.over
                                anchors { top: parent.top; right: parent.right; margins: 5 }
                                width: 22; height: 22; radius: 11; color: xArea.containsMouse ? Theme.red : "#CC000000"
                                Text { anchors.centerIn: parent; text: "\u2715"; color: "#FFFFFF"; font.pixelSize: 10 }
                                MouseArea { id: xArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: { galleryList.keepX = galleryList.contentX; Backend.removeGalleryImage(root.infoKey, modelData.name) } }
                            }
                            Rectangle { visible: modelData.custom; anchors { left: parent.left; bottom: parent.bottom; margins: 5 } width: 34; height: 16; radius: 4
                                color: "#CC000000"; Text { anchors.centerIn: parent; text: "YOURS"; color: "#FFFFFF"; font.family: Theme.mono; font.pixelSize: 8 } }
                            }
                        }
                    }
                    Text { visible: (root.info.gallery || []).length === 0; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 12
                        text: "No images yet. Stills from TMDB or AniList arrive with scraping (Gallery images in the folder's scrape options, or Fetch missing), or add or import your own. You can also drag image files here." }
                }
              }
            }

            Component {
                id: secTags
                ColumnLayout {
                    spacing: 8
                    Caption { text: "TAGS" }
                    Flow {
                        Layout.fillWidth: true; spacing: 6
                        Repeater {
                            model: root.info.tags || []
                            Pill {
                                // genres (blue, scraped), studios (amber), automatic tags from folders, names and the video
                                // (grey), yours (green). The text finds everything with it; the x takes it off this title
                                readonly property string kind: modelData.genre ? "genres" : modelData.studio ? "studios" : "tags"
                                label: modelData.genre ? modelData.name.substring(6) : modelData.studio ? modelData.name.substring(7)
                                       : modelData.auto ? modelData.name.substring(5) : modelData.name
                                accent: modelData.genre ? Theme.blue : modelData.studio ? Theme.amber : modelData.auto ? Theme.muted : Theme.green
                                tip: "Search for " + label
                                onClicked: root.searchAsked(kind, label)
                                removable: true
                                onRemoved: { Backend.removeTag(root.infoKey, modelData.name); root.refresh() }
                            }
                        }
                    }
                    TagField {
                        Layout.fillWidth: true
                        placeholderText: "Add a tag and press Enter (your tags are suggested as you type)"
                        exclude: (root.info.tags || []).map(function(t) { return t.name })
                        onChosen: (name) => { Backend.addTag(root.infoKey, name); root.refresh() }
                    }
                }
            }

            // ---- box set membership: films only. Add to a set (or a new one), move to another, or take it out
            Component {
                id: secBoxSet
                ColumnLayout {
                    spacing: 8
                    Caption { text: "BOX SET" }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 6
                        Pill { visible: !!(root.info.boxSet && root.info.boxSet.key); label: (root.info.boxSet && root.info.boxSet.name || "") + "   \u00D7"
                            accent: Theme.amber; onClicked: { Backend.removeFromSet(root.infoKey); root.afterSetChange() } }
                        GlassButton { id: setBtn; small: true; label: root.info.boxSet && root.info.boxSet.key ? "Move to another\u2026" : "Add to a box set\u2026"
                            onClicked: setMenu.begin(setBtn) }
                    }
                }
            }

            Component {
                id: secNotes
                ColumnLayout {
                    spacing: 8
                    Caption { text: "PRIVATE NOTES" }
                    Area {
                        Layout.fillWidth: true; Layout.preferredHeight: 72
                        placeholderText: "Only you see these"
                        text: root.info.note || ""
                        onEditingChanged: if (!editing) Backend.setNote(root.infoKey, text)
                    }
                }
            }

            // ---- episodes of a series, or the films of a box set
            Component {
                id: secList
                ColumnLayout {
                    spacing: 4
                    Caption { text: root.d.isSet ? "FILMS" : "EPISODES"; Layout.bottomMargin: 4 }
                    // a series: each episode with its picture, name, length and what happens, under its season
                    Repeater {
                        model: root.d.isShow ? (root.d.episodes || []) : []
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            readonly property var prev: index > 0 ? root.d.episodes[index - 1] : null
                            Caption { visible: modelData.season > 0 && (!parent.prev || parent.prev.season !== modelData.season)
                                text: "SEASON " + modelData.season; Layout.topMargin: index > 0 ? 10 : 0; Layout.bottomMargin: 2 }
                            Rectangle {
                                Layout.fillWidth: true; height: 84; radius: 10
                                readonly property bool missing: modelData.missing === true
                                color: rowArea.containsMouse && !missing ? Theme.fillHover : missing ? "transparent" : Theme.slate
                                border.color: Theme.line
                                opacity: missing ? 0.45 : 1
                                clip: true
                                Rectangle { id: epStill; x: 7; y: 7; width: 124; height: 70; radius: 6; color: Theme.graphite; clip: true
                                    Image { anchors.fill: parent; source: modelData.still || ""; fillMode: Image.PreserveAspectCrop; asynchronous: true
                                        sourceSize.width: 248; sourceSize.height: 140 }
                                    Text { anchors.centerIn: parent; visible: !modelData.still; text: modelData.number > 0 ? "E" + modelData.number : "\u25B6"
                                        color: Theme.faint; font.family: Theme.mono; font.pixelSize: 16; font.weight: Font.Bold }
                                    Rectangle { visible: rowArea.containsMouse && modelData.missing !== true; anchors.centerIn: parent; width: 30; height: 30; radius: 15; color: "#CC000000"
                                        Text { anchors.centerIn: parent; anchors.horizontalCenterOffset: 1; text: "\u25B6"; color: "#FFFFFF"; font.pixelSize: 11 } }
                                    Rectangle { visible: modelData.progress > 0; anchors.bottom: parent.bottom; height: 3; width: parent.width * modelData.progress; color: Theme.green }
                                }
                                Column {
                                    anchors { left: epStill.right; leftMargin: 12; right: parent.right; rightMargin: 40; verticalCenter: parent.verticalCenter }
                                    spacing: 3
                                    Row {
                                        width: parent.width; spacing: 8
                                        Text { visible: modelData.number > 0; text: "E" + modelData.number; color: Theme.blue; font.family: Theme.mono; font.pixelSize: 11; font.weight: Font.Bold
                                            anchors.verticalCenter: parent.verticalCenter }
                                        Text { width: Math.min(implicitWidth, parent.width - 110); elide: Text.ElideRight; color: Theme.text; font.pixelSize: 13; font.weight: Font.DemiBold
                                            text: modelData.name || modelData.title }
                                        Text { text: modelData.missing === true ? "NOT IN YOUR LIBRARY" : (modelData.length || ""); color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10; anchors.verticalCenter: parent.verticalCenter }
                                    }
                                    Text { width: parent.width; visible: text !== ""; text: modelData.synopsis || ""; color: Theme.faint; font.pixelSize: 11
                                        wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight }
                                }
                                Text { visible: modelData.done; anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                                    text: "\u2713"; color: Theme.green; font.pixelSize: 15; font.weight: Font.Bold }
                                MouseArea { id: rowArea; anchors.fill: parent; hoverEnabled: true
                                    cursorShape: modelData.missing === true ? Qt.ArrowCursor : Qt.PointingHandCursor
                                    onClicked: if (modelData.missing !== true) root.play(modelData.uuid) }
                            }
                        }
                    }
                    Repeater {
                        model: root.d.isShow ? [] : (root.d.episodes || [])
                        Rectangle {
                            Layout.fillWidth: true; height: 38; radius: 10
                            id: filmRow
                            readonly property bool shown: root.count > 0 && root.cur.uuid === modelData.uuid
                            property real dragY: 0           // a box set: drag a film up or down to reorder (rows are 42 apart)
                            z: grip.pressed ? 5 : 0
                            transform: Translate { y: filmRow.dragY }
                            scale: grip.pressed ? 1.02 : 1
                            Behavior on scale { NumberAnimation { duration: 140 * Theme.motion; easing.type: Easing.OutCubic } }
                            color: epArea.containsMouse || grip.pressed ? Theme.fillHover : Theme.slate
                            border.color: shown ? Theme.blue : Theme.line
                            Behavior on border.color { ColorAnimation { duration: 160 * Theme.motion } }
                            clip: true
                            Marquee { x: root.d.isSet ? 30 : 14; anchors.verticalCenter: parent.verticalCenter; text: modelData.title; color: Theme.text; font.pixelSize: 13; font.weight: Font.Medium; width: parent.width - 56 - (root.d.isSet ? 16 : 0); active: epArea.containsMouse }
                            Text { visible: modelData.done && !(root.d.isSet && epArea.containsMouse); anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter } text: "\u2713"; color: Theme.green; font.pixelSize: 15; font.weight: Font.Bold }
                            Rectangle { visible: modelData.progress > 0; anchors.bottom: parent.bottom; height: 3; width: parent.width * modelData.progress; color: Theme.green }
                            Rectangle {     // box set: take this film out of the set
                                z: 2
                                visible: root.d.isSet === true && (epArea.containsMouse || outArea.containsMouse)
                                anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                                width: outText.implicitWidth + 16; height: 24; radius: 6
                                color: outArea.containsMouse ? Qt.rgba(1, 1, 1, 0.16) : Qt.rgba(1, 1, 1, 0.08)
                                Text { id: outText; anchors.centerIn: parent; text: "Remove from set"; color: "#CCFFFFFF"; font.pixelSize: 11 }
                                MouseArea { id: outArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: { Backend.removeFromSet(modelData.uuid); root.afterSetChange() } }
                            }
                            MouseArea {     // the grip: drag to put this film somewhere else in the set
                                id: grip
                                z: 3
                                visible: root.d.isSet === true
                                width: 28; height: parent.height
                                hoverEnabled: true; cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                                property real startY: 0
                                onPressed: (m) => startY = mapToItem(null, m.x, m.y).y
                                onPositionChanged: (m) => { if (pressed) filmRow.dragY = mapToItem(null, m.x, m.y).y - startY }
                                onReleased: {
                                    var to = index + Math.round(filmRow.dragY / 42)
                                    filmRow.dragY = 0
                                    if (to !== index) { Backend.moveFilm(root.itemKey, modelData.uuid, to); root.afterSetChange() }
                                }
                                onCanceled: filmRow.dragY = 0
                                Text { anchors.centerIn: parent; text: "\u2630"; color: grip.containsMouse || grip.pressed ? Theme.text : Theme.faint; font.pixelSize: 11 }
                                Tip { visible: grip.containsMouse && !grip.pressed; delay: 700; text: "Drag to reorder" }
                            }
                            MouseArea { id: epArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                // a box set: show that film on the carousel (click again to play); a series: play the episode
                                onClicked: {
                                    if (root.count === 0 || parent.shown) { root.play(modelData.uuid); return }
                                    root.goTo(modelData.uuid)
                                } }
                        }
                    }
                }
            }
            // actions stay pinned under the scrolling fields, so Play is never below the fold
            Item {
                id: actions
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                height: 76
                Rectangle { width: parent.width; height: 1; color: Theme.line }
                Row {
                    anchors { left: parent.left; leftMargin: 32; verticalCenter: parent.verticalCenter }
                    spacing: 10
                    // part-watched: Resume (where you stopped) and Play from start; otherwise just Play
                    GlassButton { label: root.info.resume ? "Resume" : "Play"; glyph: "\u25B6"; primary: true
                        tip: root.info.resume ? "From " + root.info.resumeAt : ""; onClicked: root.play(root.cur.uuid || "", false) }
                    GlassButton { visible: root.info.resume === true; label: "From start"; glyph: "\u21BA"; tip: "Play from the beginning"
                        onClicked: root.play(root.cur.uuid || "", true) }
                    GlassButton { visible: !root.setSlide; tip: "Choose thumbnail: pick a frame from the video as the cover"; id: thumbBtn; label: pane.width < 640 ? "" : "Choose thumbnail"; iconKind: "snapshot"; glyphColor: Theme.blue; onClicked: root.chooseThumbnail(root.infoKey, thumbBtn) }
                    GlassButton { tip: "Play on AirPlay or Chromecast"; id: castBtn; label: pane.width < 640 ? "" : "Play on\u2026"; iconKind: "airplay"; glyphColor: Theme.green
                        onClicked: { castMenu.devices = Backend.devices(); if (castMenu.devices.length === 0) Backend.findDevices(); castMenu.open() } }
                }
            }
        }

        // close
        Rectangle {
            anchors { top: parent.top; right: parent.right; margins: 16 }
            width: 34; height: 34; radius: 17
            color: closeArea.containsMouse ? Qt.rgba(1, 1, 1, 0.20) : Theme.fillHover
            border.color: Theme.line
            scale: closeArea.pressed ? 0.94 : 1
            Behavior on scale { NumberAnimation { duration: 120 * Theme.motion } }
            Text { anchors.centerIn: parent; text: "\u2715"; color: "#B3FFFFFF"; font.pixelSize: 14 }
            MouseArea { id: closeArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.close() }
        }
    }

    // ---- the box. Above the sheet so it can fly in from the grid; lined up face-to-face with the card it came from.
    // the films either side of the one in focus: real boxes, still (no spin), greyed, bobbing a beat behind.
    // While the carousel turns: the one on the side the films come from slides forward into the middle, the one on
    // the other side drifts further back and fades, and a new one (below) fades in behind on the coming side.
    Repeater {
        // a number, not a list: a list made anew when a turn starts or ends rebuilt these boxes (a blink)
        model: root.count > 2 ? 2 : root.count === 2 ? 1 : 0
        DvdBox {
            readonly property int dir: root.count > 2 ? (index === 0 ? -1 : 1) : root.twoSide
            instant: true
            readonly property bool incoming: root.turning && dir === root.turnDir
            readonly property bool leaving: root.turning && dir === -root.turnDir
            readonly property real p: root.turnP
            readonly property var s: root.slides[incoming ? root.turnTarget : root.wrap(root.slide + dir)] || ({})
            width: box.width; height: box.height
            x: box.restX; y: box.restY
            z: incoming && p > 0.5 ? 3 : 0                                       // passes in front of the box going out
            front: s.cover || ""; back: s.back || ""; spine: s.spine || ""; disc: s.disc || ""
            title: s.title || ""; year: s.year || ""
            yaw: incoming ? -dir * 30 + (dir * 30 - 20 * dir) * p : -dir * 30   // turned in toward the middle, then to you
            spinning: false; hint: false; enabled: false
            dim: incoming ? 0.5 * (1 - p) : 0.5
            visible: root.visible && root.spread > 0.01
            opacity: Math.min(1, root.spread) * root.neighFade * (root.closing ? root.spread : 1) * (leaving ? 1 - p : 1)
            readonly property real k: incoming ? root.sideScale + (1 - root.sideScale) * p
                                    : leaving ? root.sideScale * (1 - 0.3 * p) : root.sideScale
            readonly property real side: incoming ? dir * root.sideX * (1 - p) * root.spread
                                       : leaving ? dir * root.sideX * (1 + 0.12 * p) * root.spread : dir * root.sideX * root.spread
            transform: [
                Scale { origin.x: box.width / 2; origin.y: box.faceCY; xScale: k; yScale: k },
                // out of the set: sideways to its place, lifted a little on the way (an arc), then the wave
                // the bob: a beat behind on each side; the one coming in catches up with the middle's beat as it comes
                Translate { x: side
                            y: -28 * Math.sin(Math.PI * Math.min(1, root.spread)) + root.spread * 5 * Math.sin(root.wave - dir * 1.1 * (incoming ? 1 - p : 1)) }
            ]
        }
    }
    // the film that becomes the new neighbour on the coming side: fades in from further back while the carousel turns
    DvdBox {
        id: newcomer
        instant: true
        readonly property real p: root.turnP
        readonly property int dir: root.turnDir
        readonly property var s: root.slides[root.wrap(root.turnTarget + dir)] || ({})
        visible: root.visible && root.turning && root.count > 2
        width: box.width; height: box.height
        x: box.restX; y: box.restY
        front: s.cover || ""; back: s.back || ""; spine: s.spine || ""; disc: s.disc || ""
        title: s.title || ""; year: s.year || ""
        yaw: -dir * 30
        spinning: false; hint: false; enabled: false
        dim: 0.5
        opacity: p
        readonly property real k: root.sideScale * (0.7 + 0.3 * p)
        transform: [
            Scale { origin.x: box.width / 2; origin.y: box.faceCY; xScale: newcomer.k; yScale: newcomer.k },
            Translate { x: root.turnDir * root.sideX * (1.12 - 0.12 * root.turnP)
                        y: -28 * Math.sin(Math.PI * Math.min(1, root.spread)) + root.spread * 5 * Math.sin(root.wave - root.turnDir * 1.1) }
        ]
    }

    DvdBox {
        id: box
        // as big as the stage allows: from under the film label down to just above the box-art buttons
        height: Math.max(240, Math.min(root.sheetVH - 150 * root.zoom, root.fitFaceW / faceWPerH + 24 * root.zoom))
        width: Math.min(root.stageVW - 24 * root.zoom, height * 0.92)
        front: root.cur.cover || ""
        back: root.cur.back || ""
        spine: root.cur.spine || ""
        disc: root.cur.disc || ""
        title: root.cur.title || ""
        year: root.cur.year || ""
        property real swipe: 0                 // carousel: sideways slide while turning to the next film
        instant: true
        // idle wave, in step with the films beside it; turning out to a side it falls into that side's beat, so it
        // lands exactly where the box that takes its place is (no jump when the turn ends)
        readonly property real bob: root.spread * 5 * Math.sin(root.wave + root.turnDir * 1.1 * root.turnP)
        hint: false                            // the pane draws it, so it stays put while the box turns and slides
        spinning: root.f === 1 && !root.closing && !root.launching && !root.turning && !root.discMode
        enabled: root.f === 1 && !root.closing && !root.launching && !root.turning && !root.discMode
        discOut: root.discOut > 0
        // resting place: centred in the left pane, above the box-art buttons
        readonly property real restX: root.sheetVX + (root.stageVW - width) / 2
        // between the film label at the top and the box-art buttons at the bottom, centred when it is smaller
        readonly property real restY: root.sheetVY + Math.max(56 * root.zoom, root.sheetVH - 80 * root.zoom - height
                                                              - Math.max(0, (root.sheetVH - 136 * root.zoom - height) / 2))
        readonly property real restCx: restX + width / 2
        readonly property real restCy: restY + faceCY
        // start: the card's poster (or, without a card, a smaller box in the same place)
        readonly property real k: Math.max(0.05, root.from.height / faceH)
        readonly property real startCx: root.from.x + root.from.width / 2
        readonly property real startCy: root.from.y + root.from.height / 2
        x: restX
        y: restY
        opacity: root.fromCard ? 1 : root.f
        // a carousel turn: it slides out to the side the films move toward and shrinks back to a neighbour's size
        readonly property real turnK: 1 - (1 - root.sideScale) * root.turnP
        z: root.turnP > 0.5 ? 1 : 2
        dim: Math.max(0.5 * root.turnP, 0.5 * root.discOut)
        transform: [
            Scale { origin.x: box.width / 2; origin.y: box.faceCY; xScale: (box.k + (1 - box.k) * root.f) * box.turnK; yScale: xScale },
            Translate { x: (box.startCx - box.restCx) * (1 - root.f) + box.swipe - root.turnDir * root.sideX * root.turnP * root.spread
                        y: (box.startCy - box.restCy) * (1 - root.f) + box.bob - 28 * Math.sin(Math.PI * Math.min(1, root.spread)) * root.turnP
                           + 60 * root.discOut }      // View disc: the open case sinks a little below the disc
        ]
    }

    // ---- the disc, out of its case (View disc)
    Item {
        id: discLayer
        // from the tray (where the box draws its disc) up and forward to the middle of the pane, much bigger
        readonly property real d0: box.focal * 172 / (box.camZ + 260 + box.boxD / 2 - 3)
        readonly property real cx0: box.x + box.width / 2
        readonly property real cy0: box.y + box.faceCY + box.bob
        readonly property real d1: Math.max(160, Math.min(root.stageVW - 96 * root.zoom, root.sheetVH - 250 * root.zoom))
        readonly property real cx1: root.sheetVX + root.stageVW / 2
        readonly property real cy1: root.sheetVY + 64 * root.zoom + d1 / 2
        readonly property real t: root.discOut
        visible: root.visible && t > 0.001
        z: 8
        width: d0 + (d1 - d0) * t; height: width
        x: cx0 + (cx1 - cx0) * t - width / 2
        y: cy0 + (cy1 - cy0) * t - height / 2 - 50 * Math.sin(Math.PI * Math.min(1, t))
        // a soft shadow under the disc, flattening as it turns side-on
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            y: parent.height * 1.04
            width: parent.width * 0.7 * Math.max(0.15, Math.abs(Math.cos(root.discYaw * Math.PI / 180))); height: parent.height * 0.06
            radius: height / 2; color: "#000000"; opacity: 0.22 * discLayer.t
        }
        Item {
            id: discFace
            anchors.fill: parent
            readonly property bool flipped: Math.cos(root.discYaw * Math.PI / 180) < 0
            transform: Rotation { origin.x: discFace.width / 2; origin.y: discFace.height / 2; axis { x: 0; y: 1; z: 0 } angle: root.discYaw }
            Disc { anchors.fill: parent; visible: !discFace.flipped; spin: root.discSpin
                   source: root.cur.disc || root.cur.cover || "" }
            Disc { anchors.fill: parent; visible: discFace.flipped; dataSide: true; spin: -root.discSpin
                   transform: Scale { origin.x: discFace.width / 2; xScale: -1 } }      // seen from behind
        }
        // drag sideways to turn it over; it coasts after a flick
        MouseArea {
            anchors.fill: parent
            enabled: root.discOut === 1
            cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
            property real lastX: 0
            property real lastT: 0
            onPressed: (m) => { discCoast.stop(); discTurn.stop(); lastX = m.x; lastT = Date.now(); discCoast.v = 0 }
            onPositionChanged: (m) => {
                var dx = (m.x - lastX) * 0.6
                root.discYaw += dx
                var now = Date.now()
                discCoast.v = dx / Math.max(1, now - lastT) * 16
                lastX = m.x; lastT = now
            }
            onReleased: if (Theme.motion > 0 && Math.abs(discCoast.v) > 0.3 && Date.now() - lastT < 80) discCoast.start()
        }
    }
    GlassButton {
        z: 9
        visible: root.visible && root.f === 1 && !root.launching && !root.closing
        x: root.sheetVX + root.stageVW - width * root.zoom - 16 * root.zoom
        y: root.sheetVY + 16 * root.zoom
        transform: Scale { xScale: root.zoom; yScale: root.zoom }
        small: true
        glyph: root.discMode ? "\u2190" : "\u25CE"
        label: root.discMode ? "Back to box" : "View disc"
        tip: root.discMode ? "Put the disc back and close the case" : "Open the case and take the disc out"
        enabled: !discOpen.running && !discClose.running && !root.turning
        onClicked: root.discMode ? root.hideDisc() : root.viewDisc()
    }

    // carousel arrows: above the box layer so the box's drag area never swallows the click
    Repeater {
        model: root.count > 1 ? [-1, 1] : []
        Rectangle {
            readonly property int dir: modelData
            z: 22
            width: 34; height: 34; radius: 17
            x: dir < 0 ? root.sheetVX + 12 * root.zoom : root.sheetVX + root.stageVW - width - 12 * root.zoom
            y: box.restY + box.faceCY - height / 2
            opacity: root.sheetIn * (arrowArea.containsMouse ? 1 : 0.7)
            visible: root.visible && !root.launching
            color: arrowArea.containsMouse ? Qt.rgba(1, 1, 1, 0.16) : Qt.rgba(1, 1, 1, 0.06)
            border.color: Theme.line
            scale: arrowArea.pressed ? 0.92 : 1
            Behavior on scale { NumberAnimation { duration: 120 * Theme.motion } }
            Behavior on color { ColorAnimation { duration: 120 * Theme.motion } }
            Canvas {                                 // thin chevron
                anchors.centerIn: parent; width: 12; height: 14
                onPaint: { var c = getContext("2d"); c.reset(); c.strokeStyle = "#FFFFFF"; c.lineWidth = 1.8; c.lineCap = "round"; c.lineJoin = "round"
                    c.beginPath(); if (parent.dir < 0) { c.moveTo(8.5, 2); c.lineTo(3.5, 7); c.lineTo(8.5, 12) } else { c.moveTo(3.5, 2); c.lineTo(8.5, 7); c.lineTo(3.5, 12) } c.stroke() }
            }
            MouseArea { id: arrowArea; anchors.fill: parent; anchors.margins: -6; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.step(parent.dir) }
        }
    }

    // Play on another device (AirPlay / Chromecast): grows out of its button
    Popup {
        id: castMenu
        property var devices: []
        parent: castBtn
        y: -height - 8
        width: 280
        padding: 8
        transformOrigin: Item.Bottom
        enter: Transition { ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 160 * Theme.motion }
            NumberAnimation { property: "scale"; from: 0.6; to: 1; duration: 240 * Theme.motion; easing.type: Easing.OutBack; easing.overshoot: 1.1 } } }
        exit: Transition { ParallelAnimation {
            NumberAnimation { property: "opacity"; to: 0; duration: 140 * Theme.motion }
            NumberAnimation { property: "scale"; to: 0.6; duration: 160 * Theme.motion; easing.type: Easing.InCubic } } }
        background: Rectangle { radius: 14; color: Theme.panel; border.color: "#33FFFFFF" }
        contentItem: Column {
            spacing: 2
            Text { text: "PLAY ON"; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10; leftPadding: 8; bottomPadding: 4; topPadding: 2 }
            Repeater {
                model: castMenu.devices
                Rectangle {
                    width: 264; height: 40; radius: 8
                    color: devArea.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : "transparent"
                    Column { anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter }
                        Text { text: modelData.name; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.DemiBold }
                        Text { text: modelData.kind; color: Theme.faint; font.pixelSize: 10 } }
                    MouseArea { id: devArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: { Backend.castKey(modelData.id, root.infoKey); castMenu.close() } }
                }
            }
            Text { visible: castMenu.devices.length === 0; width: 264; wrapMode: Text.Wrap; padding: 8; color: Theme.faint; font.pixelSize: 12
                text: Backend.castSupport().airplay || Backend.castSupport().chromecast ? "Looking for devices on your network\u2026" : "Install AirPlay and Chromecast support in Settings \u203A Playback \u203A Streaming." }
        }
    }

    // Gallery viewer: one image at a time, as big as the window allows; arrows or the keyboard to page, Esc to close
    Item {
        id: lightbox
        property int index: 0
        readonly property var shots: root.info.gallery || []
        property real shown: 0
        function open(i) { index = i; shown = 1; forceActiveFocus() }
        function close() { shown = 0; boxMenu = false; root.forceActiveFocus() }
        property bool boxMenu: false        // the "Use as box art" choices are showing
        anchors.fill: parent
        z: 44
        visible: shown > 0.001
        opacity: shown
        Behavior on shown { NumberAnimation { duration: 220 * Theme.motion; easing.type: Easing.OutCubic } }
        Keys.onPressed: (e) => {
            var a = Backend.keyAction(e.key, e.modifiers)
            if (a === "back" || a === "viewMore") close()
            else if (a === "left") index = (index - 1 + shots.length) % Math.max(1, shots.length)
            else if (a === "right") index = (index + 1) % Math.max(1, shots.length)
            else return
            e.accepted = true
        }
        Rectangle { anchors.fill: parent; color: "#F0000000" }
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onClicked: (m) => { if (m.button === Qt.LeftButton) lightbox.close() }; onWheel: (w) => w.accepted = true }
        Image {
            anchors { fill: parent; margins: 64; topMargin: lightbox.boxMenu ? 108 : 64 }   // room for the box art choices
            Behavior on anchors.topMargin { NumberAnimation { duration: 160 * Theme.motion; easing.type: Easing.OutCubic } }
            source: lightbox.shots.length ? lightbox.shots[Math.min(lightbox.index, lightbox.shots.length - 1)].url : ""
            fillMode: Image.PreserveAspectFit; asynchronous: true; smooth: true
            scale: 0.96 + 0.04 * lightbox.shown
        }
        // make the image shown the banner: of this title, or of the box set it is in
        Row {
            anchors { top: parent.top; horizontalCenter: parent.horizontalCenter; topMargin: 16 }
            spacing: 8
            readonly property var shot: lightbox.shots.length ? lightbox.shots[Math.min(lightbox.index, lightbox.shots.length - 1)] : null
            GlassButton { small: true; label: "Set as banner"; visible: !!parent.shot
                tip: "Use this image across the top of View More and on the dashboard"
                onClicked: Backend.setBannerFromGallery(root.infoKey, parent.shot.name, false) }
            GlassButton { small: true; label: "Set as box set banner"; visible: !!parent.shot && root.info.inSet === true
                tip: "Use this image for " + ((root.info.boxSet && root.info.boxSet.name) || "the box set")
                onClicked: Backend.setBannerFromGallery(root.infoKey, parent.shot.name, true) }
            GlassButton { small: true; label: "Use as box art"; visible: !!parent.shot; active: lightbox.boxMenu
                tip: "Make this image the DVD case's cover, back, spine or disc"
                onClicked: lightbox.boxMenu = !lightbox.boxMenu }
        }
        // where the image goes on the case: a whole cover is cut into its faces, one face opens the crop editor
        Row {
            id: boxChoices
            readonly property var shot: lightbox.shots.length ? lightbox.shots[Math.min(lightbox.index, lightbox.shots.length - 1)] : null
            anchors { top: parent.top; horizontalCenter: parent.horizontalCenter; topMargin: 60 }
            spacing: 6
            visible: lightbox.boxMenu && !!shot
            opacity: visible ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 160 * Theme.motion; easing.type: Easing.OutCubic } }
            Repeater {
                model: [["wrap", "Whole cover", "Back, spine and front side by side: cut into all three"],
                        ["front", "Front", "Frame the front cover"], ["back", "Back", "Frame the back cover"],
                        ["spine", "Spine", "Frame the spine (a lying-down spine is turned upright)"],
                        ["disc", "Disc", "Frame the disc"]]
                GlassButton { small: true; label: modelData[1]; tip: modelData[2]
                    onClicked: { var n = boxChoices.shot.name; lightbox.close(); Backend.galleryAsBoxArt(root.infoKey, n, modelData[0]) } }
            }
        }
        Text { anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: 24 }
            text: (lightbox.index + 1) + " / " + lightbox.shots.length + "   \u00B7   \u2190 \u2192 to page, Esc to close"
            color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11 }
        Repeater {
            model: lightbox.shots.length > 1 ? [-1, 1] : []
            Rectangle {
                width: 44; height: 44; radius: 22; color: navArea.containsMouse ? Qt.rgba(1, 1, 1, 0.18) : Qt.rgba(1, 1, 1, 0.08)
                anchors.verticalCenter: parent.verticalCenter
                x: modelData < 0 ? 16 : lightbox.width - width - 16
                Text { anchors.centerIn: parent; text: modelData < 0 ? "\u2039" : "\u203A"; color: "#FFFFFF"; font.pixelSize: 24 }
                MouseArea { id: navArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: lightbox.index = (lightbox.index + modelData + lightbox.shots.length) % lightbox.shots.length }
            }
        }
    }

    // custom box art: the crop editor opens on the picture you picked
    ArtCropper { id: cropper; anchors.fill: parent }

    // Fix Scraped Data: a window of its own (search every source, pick, then choose field by field)
    FixMatch { id: fixMatch; anchors.fill: parent }
    ScreengrabView { id: screengrabs; anchors.fill: parent }

    // box sets: the title is a dropdown of the set and its films; picking one turns the carousel to it
    Popup {
        id: titleMenu
        function begin(btn) { parent = btn; open() }
        focus: true
        x: parent ? -width + parent.width + 8 : 0
        y: parent ? parent.height + 8 : 0
        width: 320
        padding: 8
        transformOrigin: Item.TopRight
        enter: Transition { ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 160 * Theme.motion }
            NumberAnimation { property: "scale"; from: 0.6; to: 1; duration: 240 * Theme.motion; easing.type: Easing.OutBack; easing.overshoot: 1.1 } } }
        exit: Transition { ParallelAnimation {
            NumberAnimation { property: "opacity"; to: 0; duration: 140 * Theme.motion }
            NumberAnimation { property: "scale"; to: 0.6; duration: 160 * Theme.motion; easing.type: Easing.InCubic } } }
        background: Rectangle { radius: 14; color: Theme.graphite; border.color: "#33FFFFFF" }
        contentItem: Column {
            spacing: 2
            Repeater {
                model: root.slides
                Rectangle {
                    width: 304; height: 44; radius: 8
                    readonly property bool here: index === root.slide
                    color: tArea.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : here ? Qt.rgba(1, 1, 1, 0.06) : "transparent"
                    Image { id: tThumb; x: 8; anchors.verticalCenter: parent.verticalCenter; width: 24; height: 36; source: modelData.cover
                        fillMode: Image.PreserveAspectCrop; sourceSize.width: 48; sourceSize.height: 72; asynchronous: true }
                    Column {
                        anchors { left: tThumb.right; leftMargin: 10; right: tCheck.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
                        Text { width: parent.width; elide: Text.ElideRight; color: "#FFFFFF"; font.pixelSize: 13; font.weight: here ? Font.Bold : Font.Medium
                            text: modelData.title + (modelData.uuid && modelData.year ? "  \u00B7  " + modelData.year : "") }
                        Text { text: modelData.label; color: Theme.faint; font.pixelSize: 10 }
                    }
                    Text { id: tCheck; anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                        text: here ? "\u2713" : ""; color: Theme.blue; font.pixelSize: 14; font.weight: Font.Bold }
                    MouseArea { id: tArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: { titleMenu.close(); root.step(index - root.slide) } }
                }
            }
            Rectangle { width: 304; height: 1; color: Theme.line }
            Rectangle {
                width: 304; height: 34; radius: 8
                color: rArea.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : "transparent"
                Text { x: 12; anchors.verticalCenter: parent.verticalCenter; text: "Rename \u201C" + (root.info.title || "") + "\u201D\u2026"
                    width: 280; elide: Text.ElideRight; color: "#CCFFFFFF"; font.pixelSize: 12 }
                MouseArea { id: rArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: root.startRename() }
            }
        }
    }

    // Gallery: import images from a link (a TMDB episode, season or title's images, MyAnimeList, or one image),
    // or add files from this PC
    Popup {
        id: galleryMenu
        function begin(btn) { parent = btn; link.text = ""; open(); link.forceActiveFocus() }
        function importNow() {
            if (link.text.trim() === "") return
            Backend.importGalleryImages(root.infoKey, link.text.trim(), replaceScraped.checked)
            close()
        }
        x: parent ? parent.width - width : 0
        y: parent ? parent.height + 8 : 0
        width: 440
        padding: 12
        focus: true
        transformOrigin: Item.TopRight
        enter: Transition { ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 160 * Theme.motion }
            NumberAnimation { property: "scale"; from: 0.6; to: 1; duration: 240 * Theme.motion; easing.type: Easing.OutBack; easing.overshoot: 1.1 } } }
        exit: Transition { ParallelAnimation {
            NumberAnimation { property: "opacity"; to: 0; duration: 140 * Theme.motion }
            NumberAnimation { property: "scale"; to: 0.6; duration: 160 * Theme.motion; easing.type: Easing.InCubic } } }
        background: Rectangle { radius: 14; color: Theme.graphite; border.color: "#33FFFFFF" }
        contentItem: ColumnLayout {
            spacing: 10
            Text { text: "IMPORT FROM A LINK"; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10 }
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                Field { id: link; Layout.fillWidth: true; placeholderText: "TMDB or MyAnimeList page, or an image link"; onAccepted: galleryMenu.importNow() }
                GlassButton { small: true; primary: true; label: "Import"; enabled: link.text.trim() !== ""; onClicked: galleryMenu.importNow() }
            }
            Text {
                Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: 11
                text: "A TMDB episode's images (themoviedb.org/tv/\u2026/season/1/episode/1/images/backdrops) bring that episode's stills, and fill in its name and synopsis if empty. A season brings its episodes' stills; a series or film, its backdrops."
            }
            Toggle { id: replaceScraped; checked: true; text: "Replace the scraped images"; font.pixelSize: 12 }
            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
            Rectangle {
                Layout.fillWidth: true; height: 36; radius: 8
                color: fileArea.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : "transparent"
                Behavior on color { ColorAnimation { duration: 120 * Theme.motion } }
                Text { x: 10; anchors.verticalCenter: parent.verticalCenter; text: "+  Add image files from this PC\u2026"; color: "#E6FFFFFF"; font.pixelSize: 13 }
                MouseArea { id: fileArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { galleryMenu.close(); Backend.addGalleryImages(root.infoKey) } }
            }
            Rectangle {
                Layout.fillWidth: true; height: 36; radius: 8
                visible: !String(root.infoKey).startsWith("set:")       // a box set's page has no video of its own
                color: grabArea.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : "transparent"
                Behavior on color { ColorAnimation { duration: 120 * Theme.motion } }
                Text { x: 10; anchors.verticalCenter: parent.verticalCenter; text: "\u25A3  Generate screengrabs from the video\u2026"; color: "#E6FFFFFF"; font.pixelSize: 13 }
                MouseArea { id: grabArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { galleryMenu.close(); screengrabs.begin(root.infoKey, root.info.title || "") } }
            }
            Rectangle {      // or drop them here
                Layout.fillWidth: true; height: 64; radius: 10
                color: popDrop.containsDrag ? Qt.rgba(Qt.color(Theme.blue).r, Qt.color(Theme.blue).g, Qt.color(Theme.blue).b, 0.16) : "transparent"
                border.color: popDrop.containsDrag ? Theme.blue : "#40FFFFFF"; border.width: popDrop.containsDrag ? 2 : 1
                Behavior on color { ColorAnimation { duration: 120 * Theme.motion } }
                Canvas {      // dashed edge while waiting
                    anchors.fill: parent; visible: !popDrop.containsDrag
                    onPaint: { var c = getContext("2d"); c.reset(); c.strokeStyle = "#59FFFFFF"; c.setLineDash([5, 4]); c.lineWidth = 1
                        c.beginPath(); c.roundedRect(0.5, 0.5, width - 1, height - 1, 10, 10); c.stroke() }
                }
                Column {
                    anchors.centerIn: parent; spacing: 3
                    Text { anchors.horizontalCenter: parent.horizontalCenter; text: popDrop.containsDrag ? "Let go to add them" : "Or drag images here"
                        color: popDrop.containsDrag ? Theme.text : "#CCFFFFFF"; font.pixelSize: 13; font.weight: Font.DemiBold }
                    Text { anchors.horizontalCenter: parent.horizontalCenter; text: "Files from this PC, or a picture from a web page"; color: Theme.faint; font.pixelSize: 11 }
                }
                PictureDrop {
                    id: popDrop
                    anchors.fill: parent
                    onTaken: galleryMenu.close()
                }
            }
        }
    }

    // add the film to a box set: an existing one, or a new one you name
    Popup {
        id: setMenu
        property var sets: []
        focus: true
        function begin(btn) {
            parent = btn
            var mine = root.info.boxSet && root.info.boxSet.key
            sets = Backend.boxSets().filter(function(b) { return b.key !== mine })
            newSet.text = ""
            open()
        }
        function pick(id, name) {
            Backend.addToSet(root.infoKey, id, name)
            close()
            root.afterSetChange()
        }
        y: -height - 8
        width: 300
        padding: 8
        transformOrigin: Item.Bottom
        enter: Transition { ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 160 * Theme.motion }
            NumberAnimation { property: "scale"; from: 0.6; to: 1; duration: 240 * Theme.motion; easing.type: Easing.OutBack; easing.overshoot: 1.1 } } }
        exit: Transition { ParallelAnimation {
            NumberAnimation { property: "opacity"; to: 0; duration: 140 * Theme.motion }
            NumberAnimation { property: "scale"; to: 0.6; duration: 160 * Theme.motion; easing.type: Easing.InCubic } } }
        background: Rectangle { radius: 14; color: Theme.graphite; border.color: "#33FFFFFF" }
        contentItem: Column {
            spacing: 2
            Text { text: "ADD TO BOX SET"; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10; leftPadding: 8; bottomPadding: 4; topPadding: 2 }
            ListView {
                width: 284
                height: Math.min(contentHeight, 240)
                clip: true
                model: setMenu.sets
                boundsBehavior: Flickable.StopAtBounds
                delegate: Rectangle {
                    width: 284; height: 38; radius: 8
                    color: sArea.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : "transparent"
                    Text { anchors { left: parent.left; leftMargin: 10; right: setCount.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
                        text: modelData.name; color: "#FFFFFF"; font.pixelSize: 13; elide: Text.ElideRight }
                    Text { id: setCount; anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                        text: modelData.films + (modelData.films === 1 ? " film" : " films"); color: Theme.faint; font.pixelSize: 11 }
                    MouseArea { id: sArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: setMenu.pick(modelData.id, modelData.name) }
                }
            }
            Text { visible: setMenu.sets.length === 0; text: "No other box sets yet."; color: Theme.faint; font.pixelSize: 12; leftPadding: 8; topPadding: 4; bottomPadding: 4 }
            Rectangle { width: 284; height: 1; color: Theme.line }
            Row {
                spacing: 6
                topPadding: 6
                Field { id: newSet; width: 206; placeholderText: "New box set name"; onAccepted: if (text.trim() !== "") setMenu.pick(0, text) }
                GlassButton { small: true; label: "Create"; enabled: newSet.text.trim() !== ""; opacity: enabled ? 1 : 0.4; onClicked: setMenu.pick(0, newSet.text) }
            }
        }
    }

    Connections {
        target: Backend
        function onMatchApplied(key, newKey) { if (key === root.infoKey) root.refresh() }
        function onDevicesFound(list) { castMenu.devices = list }
        function onArtPicked(key, face, url, path) { if (root.visible) cropper.open(key, face, url, path) }
        function onBoxArtChanged(key) { if ((key === root.infoKey || key === root.cur.key) && root.visible) root.refresh() }
    }
}
