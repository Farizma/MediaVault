// Fix Scraped Data: a window of its own over View More.
//   1. Search: every source at once (TMDB, AniList, IMDb via OMDb, MyAnimeList, Kitsu, TVmaze, ThePornDB, r18.dev by JAV code), or paste
//      a link to a title's page on any of them. Pick one result or several (picks stay while you search again for another source).
//   2. Choose: each picked result's details side by side, field by field: which title, synopsis, poster, banner,
//      Gallery images (several sources can be combined), genres, score, age rating, cast... or keep what you have.
//   3. Apply: only what you chose is written. Your own box art, Gallery images, tags and notes are never touched.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects

Item {
    id: root
    visible: shown > 0.001
    z: 40
    property real shown: 0
    Behavior on shown { NumberAnimation { duration: 220 * Theme.motion; easing.type: Easing.OutCubic } }

    property string key: ""
    property bool isShow: false
    property var current: ({})                 // what the title has now (the "Keep yours" choice)
    property string step: "search"             // search -> choose (-> applying)
    property string phase: ""                  // "", "searching", "loading", "applying", or an error
    property var results: []
    property var waiting: []                   // sites still answering the search (names); [] = it is over
    property var picks: []                     // [{pid, source, id, title, year, thumb, overview}] in the order picked
    property var details: []                   // step 2: [{pid, source, title, year, fields}]
    property var choices: ({})                 // field -> pid ("" = keep yours)
    property var gallerySel: ({})              // Gallery, image by image: url / "file:<path>" (add) and "keep:<name>" (current)
    property string primary: ""
    property var only: null                    // a box set: just these fields can be taken
    function offered(f) { return only === null || only.indexOf(f) >= 0 }
    property var uploads: ({})                 // field -> [{pid: "file:<path>", source: "file", fields}] from "Upload file"
    readonly property var uploadable: ["poster", "banner", "disc", "gallery"]

    readonly property var fields: [
        ["title", "Title", "text"], ["year", "Year", "text"], ["synopsis", "Synopsis", "long"],
        ["poster", "Poster", "poster"], ["banner", "Banner", "banner"], ["disc", "Disc art", "disc"],
        ["boxart", "DVD case (whole cover)", "banner"], ["gallery", "Gallery images", "gallery"],
        ["genres", "Genres", "text"], ["score", "Score", "text"], ["rating", "Age rating", "text"],
        ["titles", "Other titles", "text"], ["cast", "Cast", "text"], ["boxset", "Box set", "text"]]

    function open(itemKey, title, year, show, now) {
        key = itemKey; isShow = show; current = now || ({})
        step = "search"; phase = ""; waiting = []; results = []; picks = []; details = []; choices = ({}); primary = ""; uploads = ({}); gallerySel = ({})
        translations = ({})
        q.text = (title || "").replace(/\s*\(\d{4}\)$/, ""); yr.text = show ? "" : (year || "")
        shown = 1
        q.forceActiveFocus(); q.selectAll()
        search()
    }
    function close() { shown = 0; parent.forceActiveFocus() }
    function search() { if (q.text.trim() === "") return; phase = "searching"; waiting = ["\u2026"]; Backend.searchMatch(key, q.text, yr.text) }
    readonly property bool busy: phase === "searching" || waiting.length > 0
    function pid(r) { return r.source + "|" + r.id }
    function picked(r) { var p = pid(r); return picks.some(function(x) { return x.pid === p }) }
    function toggle(r) {
        var p = pid(r)
        if (picked(r)) picks = picks.filter(function(x) { return x.pid !== p })
        else if (picks.length < 6) picks = picks.concat([{ pid: p, source: r.source, id: r.id, title: r.title, year: r.year, thumb: r.thumb }])
    }
    function next() {
        if (picks.length === 0) return
        step = "choose"; phase = "loading"; details = []
        Backend.matchDetails(key, picks.map(function(x) { return { source: x.source, id: x.id, title: x.title } }))
    }
    function has(d, f) { var v = d.fields[f]; return f === "gallery" ? d.fields.galleryCount > 0 : (v !== undefined && v !== "") }
    function defaults() {     // each field from the first picked result that has it; the Gallery from the first with images
        var c = {}
        fields.forEach(function(f) {
            if (f[0] === "gallery") {
                // every current image kept, plus all of the first result that has images
                var sel = {}
                ;(current.galleryItems || []).forEach(function(x) { sel["keep:" + x.name] = true })
                var g = details.filter(function(d) { return root.has(d, "gallery") })
                if (g.length) g[0].fields.gallery.forEach(function(u) { sel[u] = true })
                gallerySel = sel
            } else if (f[0] === "boxart") {
                c.boxart = ""                       // replaces your case's front, spine and back: only when you pick it
            } else {
                var d = details.find(function(d) { return root.has(d, f[0]) })
                c[f[0]] = d ? d.pid : ""
            }
        })
        choices = c
        var linkable = details.filter(function(d) { return d.source !== "fanart" })
        primary = linkable.length ? linkable[0].pid : ""
    }
    // "Upload file": your own picture for a field; it is chosen at once (added to the Gallery's choices)
    function addUploads(f, files) {
        var u = Object.assign({}, uploads), list = (u[f] || []).slice()
        files.forEach(function(x) {
            var fields = {}; fields[f] = x.url
            var tile = { pid: x.choice, source: "file", fields: fields, url: x.url }
            if (f === "gallery") { list.push(tile); gSet([x.choice], true) } else { list = [tile]; choose(f, x.choice) }
        })
        u[f] = list
        uploads = u
    }
    function choose(f, p) { var c = Object.assign({}, choices); c[f] = p; choices = c }
    // a Japanese title or description: its English, to look at first ("field|pid" -> {en, err, busy, on})
    property var translations: ({})
    function tr(f, p) { return translations[f + "|" + p] || null }
    function setTr(k, v) { var t = Object.assign({}, translations); t[k] = v; translations = t }
    function isJapanese(t) {
        t = t || ""
        var ja = (t.match(/[\u3040-\u30ff\u3400-\u9fff]/g) || []).length, all = t.replace(/\s/g, "").length
        return all >= 4 && ja / all > 0.3
    }
    function translateTile(f, p, text) {
        var k = f + "|" + p, cur = translations[k]
        if (cur && cur.busy) return
        if (cur && cur.en) { setTr(k, Object.assign({}, cur, { on: !cur.on })); return }     // English <-> original
        setTr(k, { busy: true })
        Backend.previewTranslation(k, text)
    }
    function chosen(f, p) { return choices[f] === p }
    // Gallery: include or leave out each image, from any source (and the ones the title has now)
    function gSet(keys, on) { var g = Object.assign({}, gallerySel); keys.forEach(function(k) { if (on) g[k] = true; else delete g[k] }); gallerySel = g }
    function gToggle(k) { gSet([k], !gallerySel[k]) }
    // the groups of images to pick from: what the title has now, each result with images, your files
    readonly property var galleryGroups: {
        var out = [{ label: "Now", source: "", items: (current.galleryItems || []).map(function(x) {
            return { key: "keep:" + x.name, url: x.url, mine: x.custom } }) }]
        details.forEach(function(d) {
            if (root.has(d, "gallery")) out.push({ label: "", source: d.source, items: d.fields.gallery.map(function(u) { return { key: u, url: u } }) })
        })
        out.push({ label: "Your files", source: "file", upload: true,
                   items: (uploads.gallery || []).map(function(t) { return { key: t.pid, url: t.url } }) })
        return out
    }
    function apply() {
        var c = Object.assign({}, choices), add = [], keep = []
        Object.keys(gallerySel).forEach(function(k) { if (k.indexOf("keep:") === 0) keep.push(k.substring(5)); else add.push(k) })
        c.gallery = add; c.galleryKeep = keep
        ;["title", "synopsis"].forEach(function(f) {           // the English you were shown, for the tile you chose
            var t = root.tr(f, c[f])
            c[f + "Text"] = t && t.on && t.en ? t.en : ""
        })
        if (only !== null) {                 // a box set: nothing but its own fields
            Object.keys(c).forEach(function(f) { if (only.indexOf(f) < 0) delete c[f] })
        }
        phase = "applying"; Backend.applyMatchParts(key, c, primary)
    }
    function srcName(s) { return ({ anilist: "AniList", omdb: "IMDb", tvmaze: "TVmaze", mal: "MyAnimeList", kitsu: "Kitsu", tpdb: "ThePornDB", r18: "r18.dev",
                                     fanart: "fanart.tv", file: "Your file" })[s] || "TMDB" }
    function srcColor(s) { return ({ anilist: Theme.blue, omdb: Theme.amber, tvmaze: "#64D2FF", mal: "#7D9BFF", kitsu: "#FF7A66", tpdb: "#FF375F", r18: "#FF9F0A",
                                     fanart: "#BF5AF2", file: Theme.text })[s] || Theme.green }

    Connections {
        target: Backend
        function onMatchResults(k, list) { if (k === root.key && root.step === "search") { root.results = list; root.phase = "" } }
        function onMatchFailed(k, why) { if (k === root.key) root.phase = why }
        function onMatchWaiting(k, sites) { if (k === root.key) { root.waiting = sites; if (sites.length === 0 && root.phase === "searching") root.phase = "" } }
        function onMatchDetailsReady(k, list) { if (k === root.key) { root.details = list; root.phase = ""; root.defaults() } }
        function onMatchApplied(k, newKey) { if (k === root.key) { root.phase = ""; root.close() } }
        function onMatchFilesPicked(k, f, files) { if (k === root.key) root.addUploads(f, files) }
        function onTranslationReady(token, en, err) {
            if (!root.translations[token]) return
            root.setTr(token, { en: en, err: err, busy: false, on: en !== "" })
            var i = token.indexOf("|")
            if (en !== "") root.choose(token.substring(0, i), token.substring(i + 1))    // what you asked to see, chosen
        }
    }

    Keys.onEscapePressed: close()

    // a remapped Back key (Settings > Playback > Controls), or a controller's Back button, closes it too

    Keys.onPressed: (e) => { if (Backend.keyAction(e.key, e.modifiers) === "back") { close(); e.accepted = true } }

    // dim, and eat every click and scroll meant for View More underneath
    Rectangle { anchors.fill: parent; color: Theme.scrim; opacity: root.shown }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onWheel: (w) => w.accepted = true; onClicked: (m) => { if (m.button === Qt.LeftButton) root.close() } }

    component Chip: Rectangle {
        property string source: ""
        width: chipText.implicitWidth + 10; height: 16; radius: 4; color: "transparent"; border.color: root.srcColor(source)
        Text { id: chipText; anchors.centerIn: parent; text: root.srcName(source).toUpperCase(); color: parent.border.color
            font.family: Theme.mono; font.pixelSize: 9; font.weight: Font.Bold }
    }

    Rectangle {
        id: panel
        anchors.centerIn: parent
        // a big window: drawn bigger, contents and all (laid out for window / zoom)
        readonly property real zoom: Math.max(1, Math.min(1.6, Math.min(parent.width / 1600, parent.height / 1000)))
        width: Math.min(parent.width / zoom - 64, 1180)
        height: Math.min(parent.height / zoom - 64, 860)
        radius: 16
        color: Theme.panel
        border.color: Theme.lineStrong
        clip: true
        opacity: root.shown
        scale: (0.96 + 0.04 * root.shown) * zoom
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onWheel: (w) => w.accepted = false }    // clicks inside stay inside

        // ---- header
        Item {
            id: head
            anchors { left: parent.left; right: parent.right; top: parent.top }
            height: 76
            Column {
                anchors { left: parent.left; leftMargin: 28; verticalCenter: parent.verticalCenter }
                spacing: 3
                Text { text: "Fix Scraped Data"; color: Theme.text; font.pixelSize: 20; font.weight: Font.ExtraBold }
                Text { text: root.current.title || ""; color: Theme.faint; font.pixelSize: 12; elide: Text.ElideRight; width: 520 }
            }
            Row {       // where you are: 1 Search, 2 Choose
                anchors.centerIn: parent
                spacing: 10
                Repeater {
                    model: [["search", "1  Search"], ["choose", "2  Choose data"]]
                    Rectangle {
                        readonly property bool on: root.step === modelData[0]
                        width: stepText.implicitWidth + 24; height: 28; radius: 14
                        color: on ? Theme.text : Qt.rgba(1, 1, 1, 0.06)
                        Behavior on color { ColorAnimation { duration: 180 * Theme.motion } }
                        Text { id: stepText; anchors.centerIn: parent; text: modelData[1]; font.pixelSize: 12; font.weight: Font.Bold
                            color: parent.on ? Theme.black : Theme.muted }
                    }
                }
            }
            Rectangle {
                anchors { right: parent.right; rightMargin: 20; verticalCenter: parent.verticalCenter }
                width: 34; height: 34; radius: 17; color: xArea.containsMouse ? Qt.rgba(1, 1, 1, 0.2) : Theme.fillHover; border.color: Theme.line
                Text { anchors.centerIn: parent; text: "\u2715"; color: "#B3FFFFFF"; font.pixelSize: 14 }
                MouseArea { id: xArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.close() }
            }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
        }

        // ---- step 1: search every source, pick one or more
        Item {
            id: searchStep
            anchors { left: parent.left; right: parent.right; top: head.bottom; bottom: foot.top }
            visible: opacity > 0.01
            opacity: root.step === "search" ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 200 * Theme.motion } }
            transform: Translate { x: root.step === "search" ? 0 : -28
                Behavior on x { NumberAnimation { duration: 260 * Theme.motion; easing.type: Easing.OutCubic } } }

            RowLayout {
                id: bar
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 24 }
                spacing: 8
                Field { id: q; Layout.fillWidth: true; placeholderText: "Title, a JAV code (SONE-763), or paste a link (TMDB, IMDb, AniList, MyAnimeList, Kitsu, TVmaze, ThePornDB, r18.dev)"; onAccepted: root.search() }
                Field { id: yr; Layout.preferredWidth: 84; placeholderText: "Year"; inputMethodHints: Qt.ImhDigitsOnly
                    validator: RegularExpressionValidator { regularExpression: /[0-9]{0,4}/ }
                    onAccepted: root.search() }
                GlassButton { small: true; primary: true; label: "Search"; onClicked: root.search() }
            }
            Spinner { id: searchSpin; anchors { left: parent.left; leftMargin: 24; verticalCenter: status.verticalCenter }
                size: 14; color: Theme.blue; running: root.busy && root.step === "search" }
            Text {
                id: status
                anchors { left: searchSpin.running ? searchSpin.right : parent.left; right: parent.right; top: bar.bottom
                          leftMargin: searchSpin.running ? 10 : 24; rightMargin: 24; topMargin: 12 }
                wrapMode: Text.Wrap; color: root.phase !== "" && root.phase !== "searching" ? Theme.amber : Theme.faint; font.pixelSize: 12
                text: root.busy && root.waiting.length > 0 && root.waiting[0] !== "\u2026"
                        ? (root.results.length ? "Still searching " : "Searching ") + root.waiting.join(", ") + "\u2026"
                      : root.phase === "searching" ? "Searching every site\u2026"
                      : root.phase !== "" ? root.phase
                      : root.results.length === 0 ? "No results. Try the original title, or leave the year empty."
                      : "Pick one result, or several from different sites to mix their details. Search again to add more; picks stay."
            }
            // while nothing has come back yet: placeholder cards with light passing over them
            Flow {
                id: skeletons
                anchors { left: parent.left; right: parent.right; top: status.bottom; bottom: parent.bottom; leftMargin: 24; rightMargin: 24; topMargin: 18 }
                spacing: 12
                clip: true
                visible: root.busy && root.results.length === 0
                property real sweep: 0
                NumberAnimation on sweep { from: -0.6; to: 1.6; duration: 1300; loops: Animation.Infinite; running: skeletons.visible && Theme.motion > 0 }
                Repeater {
                    model: Math.max(1, Math.floor(skeletons.width / 186)) * 2
                    Rectangle {
                        width: 174; height: 306; radius: 12; color: Qt.rgba(1, 1, 1, 0.03); border.color: Theme.line; clip: true
                        opacity: 1 - Math.floor(index / Math.max(1, Math.floor(skeletons.width / 186))) * 0.45    // the second row fainter
                        Column {
                            x: 10; y: 10; spacing: 8
                            Rectangle { width: 154; height: 190; radius: 8; color: Theme.slate }
                            Rectangle { width: 54; height: 12; radius: 6; color: Theme.slate }
                            Rectangle { width: 130; height: 12; radius: 6; color: Theme.slate }
                            Rectangle { width: 100; height: 10; radius: 5; color: Theme.slate }
                        }
                        Rectangle {      // the sheen
                            width: parent.width * 0.6; height: parent.height * 2; y: -parent.height / 2; rotation: 18
                            x: skeletons.sweep * parent.width - width / 2
                            gradient: Gradient { orientation: Gradient.Horizontal
                                GradientStop { position: 0; color: "#00FFFFFF" }
                                GradientStop { position: 0.5; color: "#12FFFFFF" }
                                GradientStop { position: 1; color: "#00FFFFFF" } }
                        }
                    }
                }
            }
            GridView {
                id: resultGrid
                anchors { left: parent.left; right: parent.right; top: status.bottom; bottom: parent.bottom; leftMargin: 18; rightMargin: 18; topMargin: 12 }
                clip: true
                cellWidth: Math.floor(width / Math.max(1, Math.floor(width / 186)))
                cellHeight: 318
                model: root.results
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                SmoothWheel { view: resultGrid; step: 160 }
                delegate: Item {
                    width: resultGrid.cellWidth; height: resultGrid.cellHeight
                    readonly property bool on: root.picked(modelData)
                    Rectangle {
                        id: card
                        anchors { fill: parent; margins: 6 }
                        radius: 12
                        color: cardArea.containsMouse ? Theme.fillHover : Qt.rgba(1, 1, 1, 0.03)
                        border.color: parent.on ? Theme.blue : Theme.line
                        border.width: parent.on ? 2 : 1
                        scale: cardArea.pressed ? 0.97 : 1
                        Behavior on scale { NumberAnimation { duration: 140 * Theme.motion; easing.type: Easing.OutCubic } }
                        Behavior on border.color { ColorAnimation { duration: 140 * Theme.motion } }
                        Rectangle {
                            id: thumb
                            x: 10; y: 10; width: parent.width - 20; height: width * 1.5 > 190 ? 190 : width * 1.5
                            radius: 8; color: Theme.slate; clip: true
                            Image { anchors.fill: parent; source: modelData.thumb || ""; fillMode: Image.PreserveAspectCrop; asynchronous: true
                                sourceSize.width: 240 }
                        }
                        Rectangle {      // picked
                            anchors { top: thumb.top; right: thumb.right; margins: 6 }
                            width: 24; height: 24; radius: 12
                            color: parent.parent.on ? Theme.blue : "#99000000"; border.color: "#66FFFFFF"
                            scale: parent.parent.on ? 1 : 0.85
                            Behavior on scale { NumberAnimation { duration: 180 * Theme.motion; easing.type: Easing.OutBack } }
                            Text { anchors.centerIn: parent; text: "\u2713"; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.Bold; visible: parent.parent.parent.on }
                        }
                        Column {
                            anchors { left: parent.left; right: parent.right; top: thumb.bottom; margins: 10 }
                            spacing: 4
                            Row { spacing: 6; Chip { source: modelData.source }
                                Text { text: modelData.year || ""; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10 } }
                            Text { width: parent.width; text: modelData.title; color: Theme.text; font.pixelSize: 13; font.weight: Font.DemiBold
                                wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight }
                            Text { width: parent.width; text: modelData.overview || ""; color: Theme.faint; font.pixelSize: 11
                                wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight }
                        }
                        MouseArea { id: cardArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.toggle(modelData) }
                    }
                }
            }
        }

        // ---- step 2: field by field, from which result
        Item {
            id: chooseStep
            anchors { left: parent.left; right: parent.right; top: head.bottom; bottom: foot.top }
            visible: opacity > 0.01
            opacity: root.step === "choose" ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 200 * Theme.motion } }
            transform: Translate { x: root.step === "choose" ? 0 : 28
                Behavior on x { NumberAnimation { duration: 260 * Theme.motion; easing.type: Easing.OutCubic } } }

            Spinner { anchors { horizontalCenter: parent.horizontalCenter; bottom: loadText.top; bottomMargin: 14 }
                size: 30; color: Theme.blue; running: root.phase === "loading" }
            Text {
                id: loadText
                anchors.centerIn: parent
                visible: root.phase === "loading" || (root.phase !== "" && root.phase !== "applying" && root.details.length === 0)
                text: root.phase === "loading" ? "Getting the details of " + root.picks.length + (root.picks.length === 1 ? " result\u2026" : " results\u2026") : root.phase
                color: root.phase === "loading" ? Theme.faint : Theme.amber; font.pixelSize: 13
            }

            Flickable {
                id: chooseFlick
                anchors { fill: parent; margins: 0 }
                visible: root.details.length > 0
                contentHeight: chooseCol.implicitHeight + 40
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                SmoothWheel { view: chooseFlick; step: 160 }
                ColumnLayout {
                    id: chooseCol
                    x: 28; y: 20
                    width: chooseFlick.width - 56
                    spacing: 18

                    // which result the title is linked to (its ids: later lookups ask about this one)
                    RowLayout {
                        visible: root.details.length > 1 && root.only === null
                        spacing: 10
                        Text { Layout.preferredWidth: 130; text: "LINKED TO"; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11 }
                        Flow {
                            Layout.fillWidth: true; spacing: 6
                            Repeater {
                                model: root.details.filter(function(d) { return d.source !== "fanart" })    // art only: not a title
                                Pill { label: root.srcName(modelData.source) + " \u00B7 " + modelData.title; selected: root.primary === modelData.pid
                                    accent: root.srcColor(modelData.source); onClicked: root.primary = modelData.pid }
                            }
                        }
                    }

                    Repeater {
                        model: root.fields
                        RowLayout {
                            id: fieldRow
                            readonly property string f: modelData[0]
                            readonly property string kind: modelData[2]
                            readonly property var offers: root.details.filter(function(d) { return root.has(d, fieldRow.f) })
                                                          .concat(root.uploads[fieldRow.f] || [])
                            readonly property bool canUpload: root.uploadable.indexOf(fieldRow.f) >= 0
                            visible: root.offered(f) && (offers.length > 0 || canUpload)
                            Layout.fillWidth: true
                            spacing: 10
                            Text { Layout.preferredWidth: 130; Layout.alignment: Qt.AlignTop; topPadding: 8
                                text: modelData[1].toUpperCase(); color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11
                                wrapMode: Text.Wrap }
                            // the Gallery: every image of every source, each one in or out
                            ColumnLayout {
                                visible: fieldRow.kind === "gallery"
                                Layout.fillWidth: true
                                spacing: 14
                                Repeater {
                                    model: fieldRow.kind === "gallery" ? root.galleryGroups : []
                                    ColumnLayout {
                                        id: group
                                        readonly property var keys: modelData.items.map(function(x) { return x.key })
                                        readonly property int picked: keys.filter(function(k) { return root.gallerySel[k] }).length
                                        visible: modelData.items.length > 0 || modelData.upload === true
                                        Layout.fillWidth: true
                                        spacing: 8
                                        RowLayout {
                                            spacing: 8
                                            Chip { visible: modelData.source !== "" && modelData.source !== "file"; source: modelData.source || "tmdb" }
                                            Text { visible: modelData.label !== ""; text: modelData.label.toUpperCase(); color: Theme.muted
                                                font.family: Theme.mono; font.pixelSize: 9; font.weight: Font.Bold }
                                            Text { visible: modelData.items.length > 0; color: Theme.faint; font.pixelSize: 11
                                                text: group.picked + " of " + modelData.items.length + (modelData.source === "" ? " kept" : " chosen") }
                                            Text { visible: modelData.items.length > 1; text: "All"; color: Theme.blue; font.pixelSize: 11; font.weight: Font.DemiBold
                                                MouseArea { anchors.fill: parent; anchors.margins: -4; cursorShape: Qt.PointingHandCursor; onClicked: root.gSet(group.keys, true) } }
                                            Text { visible: modelData.items.length > 1; text: "None"; color: Theme.blue; font.pixelSize: 11; font.weight: Font.DemiBold
                                                MouseArea { anchors.fill: parent; anchors.margins: -4; cursorShape: Qt.PointingHandCursor; onClicked: root.gSet(group.keys, false) } }
                                        }
                                        Flow {
                                            Layout.fillWidth: true
                                            spacing: 8
                                            Repeater {
                                                model: modelData.items
                                                Rectangle {
                                                    id: shot
                                                    readonly property bool on: !!root.gallerySel[modelData.key]
                                                    width: 136; height: 77; radius: 7; color: Theme.slate; clip: true
                                                    border.color: on ? Theme.blue : Theme.line; border.width: on ? 2 : 1
                                                    Behavior on border.color { ColorAnimation { duration: 120 * Theme.motion } }
                                                    scale: shotArea.pressed ? 0.95 : 1
                                                    Behavior on scale { NumberAnimation { duration: 120 * Theme.motion; easing.type: Easing.OutCubic } }
                                                    Image { anchors.fill: parent; anchors.margins: shot.border.width; source: modelData.url
                                                        fillMode: Image.PreserveAspectCrop; asynchronous: true; sourceSize.width: 280
                                                        opacity: shot.on ? 1 : 0.35
                                                        Behavior on opacity { NumberAnimation { duration: 140 * Theme.motion } } }
                                                    Rectangle { anchors { top: parent.top; right: parent.right; margins: 5 }
                                                        width: 18; height: 18; radius: 9; color: shot.on ? Theme.blue : "#99000000"; border.color: "#80FFFFFF"
                                                        Text { anchors.centerIn: parent; text: "\u2713"; color: "#FFFFFF"; font.pixelSize: 11; visible: shot.on } }
                                                    Rectangle { visible: modelData.mine === true; anchors { left: parent.left; bottom: parent.bottom; margins: 5 }
                                                        width: 34; height: 15; radius: 4; color: "#CC000000"
                                                        Text { anchors.centerIn: parent; text: "YOURS"; color: "#FFFFFF"; font.family: Theme.mono; font.pixelSize: 8 } }
                                                    MouseArea { id: shotArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                                        onClicked: root.gToggle(modelData.key) }
                                                }
                                            }
                                            Rectangle {      // add your own
                                                visible: modelData.upload === true
                                                width: 136; height: 77; radius: 7; color: upArea.containsMouse ? Theme.fillHover : "transparent"
                                                border.color: upArea.containsMouse ? "#66FFFFFF" : Theme.line
                                                Text { anchors.centerIn: parent; text: "+  Upload files\u2026"; color: Theme.muted; font.pixelSize: 12; font.weight: Font.DemiBold }
                                                MouseArea { id: upArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                                    onClicked: Backend.pickMatchFiles(root.key, "gallery") }
                                            }
                                        }
                                    }
                                }
                            }
                            ListView {
                                id: offerList
                                visible: fieldRow.kind !== "gallery"
                                Layout.fillWidth: true
                                Layout.preferredHeight: fieldRow.kind === "poster" ? 214 : fieldRow.kind === "banner" ? 170 : fieldRow.kind === "disc" ? 176
                                                      : fieldRow.kind === "gallery" ? 0 : fieldRow.kind === "long" ? 150
                                                      : fieldRow.f === "title" && fieldRow.offers.some(function(o) { return root.isJapanese((o.fields || {}).title) }) ? 92 : 74
                                orientation: ListView.Horizontal
                                interactive: false
                                SideWheel { view: offerList }
                                SideWheel { view: offerList; shift: true }
                                SideArrows { id: offerListArrows; view: offerList }
                                spacing: 10
                                clip: true
                                boundsBehavior: Flickable.StopAtBounds
                                // "keep yours" first, then each result that has this field, your files, and "Upload file"
                                model: [{ pid: "", source: "", fields: root.current }].concat(fieldRow.offers)
                                       .concat(fieldRow.canUpload ? [{ pid: "__upload", source: "", fields: {} }] : [])
                                ScrollBar.horizontal: ScrollBar { policy: offerListArrows.hovered && offerListArrows.more ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded }
                                delegate: Rectangle {
                                    id: tile
                                    readonly property bool add: modelData.pid === "__upload"
                                    readonly property bool mine: modelData.pid === ""
                                    readonly property bool on: root.chosen(fieldRow.f, modelData.pid)
                                    readonly property var v: modelData.fields || ({})
                                    // a Japanese title or description: Translate shows its English here first
                                    readonly property bool canTranslate: !mine && !add && (fieldRow.f === "title" || fieldRow.f === "synopsis")
                                                                         && root.isJapanese(v[fieldRow.f])
                                    readonly property var trans: canTranslate ? root.tr(fieldRow.f, modelData.pid) : null
                                    readonly property string english: trans && trans.on && trans.en ? trans.en : ""
                                    width: add ? 132 : fieldRow.kind === "poster" ? 132 : fieldRow.kind === "banner" ? 262 : fieldRow.kind === "gallery" ? 262
                                         : fieldRow.kind === "disc" ? 150 : fieldRow.kind === "long" ? 340 : 230
                                    height: offerList.height - 8
                                    radius: 10
                                    color: tileArea.containsMouse ? Theme.fillHover : Qt.rgba(1, 1, 1, 0.03)
                                    border.color: on ? Theme.blue : add && tileArea.containsMouse ? "#66FFFFFF" : Theme.line
                                    border.width: on && !add ? 2 : 1
                                    Behavior on border.color { ColorAnimation { duration: 140 * Theme.motion } }
                                    scale: tileArea.pressed ? 0.97 : 1
                                    Behavior on scale { NumberAnimation { duration: 140 * Theme.motion; easing.type: Easing.OutCubic } }
                                    // "Upload file": a tile that opens a file chooser
                                    Column {
                                        visible: tile.add
                                        anchors.centerIn: parent
                                        spacing: 6
                                        Text { anchors.horizontalCenter: parent.horizontalCenter; text: "+"; color: Theme.muted; font.pixelSize: 26; font.weight: Font.Light }
                                        Text { anchors.horizontalCenter: parent.horizontalCenter; text: fieldRow.f === "gallery" ? "Upload files\u2026" : "Upload file\u2026"
                                            color: Theme.muted; font.pixelSize: 12; font.weight: Font.DemiBold }
                                    }
                                    Row {
                                        id: tileHead
                                        visible: !tile.add
                                        x: 10; y: 8; spacing: 6
                                        Chip { visible: !tile.mine; source: modelData.source || "tmdb" }
                                        Text { visible: tile.mine; text: fieldRow.f === "gallery" ? "KEEP THE CURRENT IMAGES" : "KEEP YOURS"
                                            color: Theme.muted; font.family: Theme.mono; font.pixelSize: 9; font.weight: Font.Bold }
                                    }
                                    Rectangle {      // chosen
                                        visible: !tile.add
                                        anchors { top: parent.top; right: parent.right; margins: 7 }
                                        width: 18; height: 18; radius: fieldRow.f === "gallery" ? 5 : 9
                                        color: tile.on ? Theme.blue : "transparent"; border.color: tile.on ? Theme.blue : "#4DFFFFFF"
                                        Text { anchors.centerIn: parent; text: "\u2713"; color: "#FFFFFF"; font.pixelSize: 11; visible: tile.on }
                                    }
                                    Item {
                                        visible: !tile.add
                                        anchors { left: parent.left; right: parent.right; top: tileHead.bottom; bottom: parent.bottom; margins: 10; topMargin: 6 }
                                        // disc art: round, like the disc in the box
                                        Item {
                                            visible: fieldRow.kind === "disc"
                                            anchors.centerIn: parent
                                            width: Math.min(parent.width, parent.height); height: width
                                            Image { id: discImg; anchors.fill: parent; fillMode: Image.PreserveAspectCrop; asynchronous: true; visible: false
                                                source: parent.visible ? (tile.v.disc || "") : ""; sourceSize.width: 300 }
                                            Rectangle { id: discMask; anchors.fill: parent; radius: width / 2; visible: false; layer.enabled: true }
                                            Rectangle { anchors.fill: parent; radius: width / 2; color: Theme.slate }
                                            MultiEffect { anchors.fill: parent; source: discImg; maskEnabled: true; maskSource: discMask; visible: !!tile.v.disc }
                                            Text { anchors.centerIn: parent; visible: !tile.v.disc; text: "None"; color: Theme.faint; font.pixelSize: 11 }
                                        }
                                        // text
                                        // hover shows all of it: a title glides sideways, a synopsis scrolls down
                                        HoverText {
                                            visible: fieldRow.kind === "text" || fieldRow.kind === "long"
                                            anchors { fill: parent; bottomMargin: tile.canTranslate ? 18 : 0 }
                                            text: tile.english !== "" ? tile.english : (tile.v[fieldRow.f] || (tile.mine ? "(none)" : "")) + ""
                                            color: tile.mine && !tile.v[fieldRow.f] ? Theme.faint : Theme.text
                                            pixelSize: fieldRow.f === "title" ? 14 : 12
                                            weight: fieldRow.f === "title" ? Font.DemiBold : Font.Normal
                                            lines: fieldRow.kind === "long" ? 6 : 1
                                            active: tileArea.containsMouse
                                        }
                                        // poster / banner
                                        Rectangle {
                                            visible: fieldRow.kind === "poster" || fieldRow.kind === "banner"
                                            anchors.fill: parent; radius: 6; color: Theme.slate; clip: true
                                            Image { anchors.fill: parent; fillMode: Image.PreserveAspectCrop; asynchronous: true
                                                source: parent.visible ? (tile.v[fieldRow.f] || "") : ""; sourceSize.width: 520
                                                // a DVD sleeve as the poster: its front is the right-hand side, as it is saved
                                                horizontalAlignment: /#front$/.test(tile.v[fieldRow.f] || "") ? Image.AlignRight : Image.AlignHCenter }
                                            Text { anchors.centerIn: parent; visible: !tile.v[fieldRow.f]; text: "None"; color: Theme.faint; font.pixelSize: 11 }
                                        }
                                        // gallery: the first images and how many
                                        Item {
                                            visible: fieldRow.kind === "gallery"
                                            anchors.fill: parent
                                            Grid {
                                                columns: 3; spacing: 4
                                                Repeater {
                                                    model: parent.parent.visible ? (tile.v.gallery || []).slice(0, 6) : []
                                                    Rectangle { width: 76; height: 43; radius: 4; color: Theme.slate; clip: true
                                                        Image { anchors.fill: parent; source: modelData; fillMode: Image.PreserveAspectCrop; asynchronous: true; sourceSize.width: 160 } }
                                                }
                                            }
                                            Text { anchors { left: parent.left; bottom: parent.bottom }
                                                text: tile.mine ? (tile.v.galleryCount ? tile.v.galleryCount + " now (yours are always kept)" : "Your own images are always kept")
                                                                : tile.v.galleryCount + (tile.v.galleryCount === 1 ? " image" : " images")
                                                color: Theme.faint; font.pixelSize: 11 }
                                        }
                                    }
                                    MouseArea { id: tileArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        onClicked: tile.add ? Backend.pickMatchFiles(root.key, fieldRow.f) : root.choose(fieldRow.f, modelData.pid) }
                                    Text {          // "ENGLISH" while the preview shows
                                        visible: tile.english !== ""
                                        anchors { top: parent.top; right: parent.right; topMargin: 9; rightMargin: 32 }
                                        text: "ENGLISH \u00B7 PREVIEW"; color: Theme.blue; font.family: Theme.mono; font.pixelSize: 9; font.weight: Font.Bold
                                    }
                                    Text {          // Translate / Show original / Show English
                                        visible: tile.canTranslate
                                        anchors { right: parent.right; bottom: parent.bottom; margins: 9 }
                                        text: tile.trans && tile.trans.busy ? "Translating\u2026"
                                              : tile.trans && tile.trans.err ? "Could not translate \u00B7 Retry"
                                              : tile.trans && tile.trans.en ? (tile.trans.on ? "Show original" : "Show English") : "Translate"
                                        color: trArea.containsMouse ? Theme.text : Theme.blue
                                        font.pixelSize: 11; font.weight: Font.DemiBold
                                        MouseArea { id: trArea; anchors.fill: parent; anchors.margins: -6; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                            onClicked: {
                                                if (tile.trans && tile.trans.err) root.setTr(fieldRow.f + "|" + modelData.pid, null)
                                                root.translateTile(fieldRow.f, modelData.pid, tile.v[fieldRow.f])
                                            } }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        // ---- footer: what is picked, and the way on
        Item {
            id: foot
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            // step 1 with picks: the chips get their own band (they wrap), the buttons a row of their own under it
            readonly property bool chips: root.step === "search" && root.picks.length > 0
            height: chips ? pickFlow.height + 28 + 56 : 72
            Behavior on height { NumberAnimation { duration: 200 * Theme.motion; easing.type: Easing.OutCubic } }
            Rectangle { width: parent.width; height: 1; color: Theme.line }
            Flow {      // step 1: the picks so far, as small chips (click one to drop it)
                id: pickFlow
                visible: root.step === "search"
                anchors { left: parent.left; right: parent.right; leftMargin: 24; rightMargin: 24 }
                y: foot.chips ? 14 : (foot.height - height) / 2
                spacing: 6
                Text { height: 30; verticalAlignment: Text.AlignVCenter; text: root.picks.length === 0 ? "Nothing picked yet" : root.picks.length + " picked:"
                    color: Theme.faint; font.pixelSize: 12 }
                Repeater {
                    model: root.picks
                    Pill { label: root.srcName(modelData.source) + " \u00B7 " + modelData.title + "   \u00D7"; accent: root.srcColor(modelData.source)
                        onClicked: root.toggle(modelData) }
                }
            }
            Item { id: btnBand; anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 72 - (foot.chips ? 16 : 0) }
            Spinner { id: applySpin; anchors { left: parent.left; leftMargin: 24; verticalCenter: btnBand.verticalCenter }
                size: 14; color: Theme.blue; running: root.phase === "applying" }
            Text {
                visible: root.step === "choose"
                anchors { left: applySpin.running ? applySpin.right : parent.left; leftMargin: applySpin.running ? 10 : 24; verticalCenter: btnBand.verticalCenter }
                text: root.phase === "applying" ? "Applying\u2026" : "Only the fields you choose change. A file you upload becomes your own art; tags and notes always stay."
                color: Theme.faint; font.pixelSize: 12
            }
            Row {
                anchors { right: parent.right; rightMargin: 24; verticalCenter: btnBand.verticalCenter }
                spacing: 8
                GlassButton { small: true; label: root.step === "search" ? "Cancel" : "Back"
                    onClicked: if (root.step === "search") root.close(); else { root.step = "search"; root.phase = "" } }
                GlassButton { small: true; primary: true; visible: root.step === "search"; enabled: root.picks.length > 0
                    label: "Next"; onClicked: root.next() }
                GlassButton { small: true; primary: true; visible: root.step === "choose"
                    enabled: root.details.length > 0 && root.phase !== "applying"
                    label: root.phase === "applying" ? "Applying\u2026" : "Apply"; onClicked: root.apply() }
            }
        }
    }
}
