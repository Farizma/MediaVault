// The Search page's top: your search and filters (all editable), the sort, and Grid / Shelf / Landscape. The results
// are the page's grid below. Filters: Tabs (any of them), Genres, Actors, Tags, Studios (all of the ones picked), each
// also with values to leave out; quality, years and Unwatched. Typing in a filter's box suggests what exists.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property var spec: ({})                 // {query, tabs, genres, tags, studios, actors, not: {...}, quality, years, unwatched, sort}
    property var facets: ({})               // Backend.searchFacets(): what can be picked, most used first
    property int count: 0
    property string layout: "grid"          // grid, shelf, landscape
    property real pageWidth: width          // the whole page: the glow behind reaches its edges
    signal edited(var spec)
    signal back()
    signal layoutPicked(string layout)
    signal pickFilters(string kind)          // a filter box: the Filters window, at that kind
    implicitHeight: col.implicitHeight + 10
    // fields you typed in no longer follow spec on their own: put them right when it changes (Clear all, a chip)
    onSpecChanged: {
        if (!query.activeFocus) query.text = spec.query || ""
        if (!yFrom.activeFocus) yFrom.text = list(spec.years)[0] || ""
        if (!yTo.activeFocus) yTo.text = list(spec.years)[1] || ""
    }

    readonly property var kinds: [
        { kind: "tabs", title: "TABS", any: "All tabs", icon: "▦" },
        { kind: "genres", title: "GENRES", any: "Any genre", icon: "☰" },
        { kind: "actors", title: "ACTORS", any: "Anyone", icon: "☺" },
        { kind: "tags", title: "TAGS", any: "Any tag", icon: "#" },
        { kind: "studios", title: "STUDIOS", any: "Any studio", icon: "◎" }
    ]
    function list(v) { return v ? Array.prototype.slice.call(v) : [] }
    function picked(kind) { return list(spec[kind]) }
    function leftOut(kind) { return list((spec.not || {})[kind]) }
    function labelOf(kind, value) {
        if (kind !== "tabs") return value
        var f = list(facets.tabs).filter(function(t) { return String(t.value) === String(value) })
        return f.length ? f[0].label : value
    }
    function openPicker(i) { pickFilters(kinds[i].kind) }      // a filter box's window, by its place
    function change(fn) {                    // a copy of spec, changed by fn, sent on
        var s = JSON.parse(JSON.stringify(spec || {}))
        s.not = s.not || {}
        fn(s)
        edited(s)
    }
    function toggle(kind, value, out) {      // include (or, out, leave out) a value; again takes it away
        change(function(s) {
            var inc = list(s[kind]).map(String), exc = list(s.not[kind]).map(String), v = String(value)
            var a = out ? exc : inc, b = out ? inc : exc
            var i = a.indexOf(v)
            if (i >= 0) a.splice(i, 1); else a.push(v)
            var j = b.indexOf(v); if (j >= 0) b.splice(j, 1)
            s[kind] = inc; s.not[kind] = exc
        })
    }
    function summary(kind) {
        var a = picked(kind).map(function(v) { return labelOf(kind, v) }), b = leftOut(kind).map(function(v) { return "not " + labelOf(kind, v) })
        var all = a.concat(b)
        return all.length === 0 ? "" : all.length <= 2 ? all.join(", ") : all.slice(0, 2).join(", ") + " +" + (all.length - 2)
    }
    readonly property bool any: (spec.query || "") !== "" || kinds.some(function(k) { return picked(k.kind).length || leftOut(k.kind).length })
                                || (spec.quality || "") !== "" || !!spec.unwatched || (spec.subtitles || "") !== "" || list(spec.years).some(function(y) { return y })

    // where a tab's banner would be: a soft glow that slowly cycles through the colours of the rainbow, fading to
    // nothing before the results (drawn, not layered: a layer that fades to the page's colour would cover the cards)
    Canvas {
        id: glow
        z: -1
        width: root.pageWidth
        x: (root.width - width) / 2
        y: -90
        height: col.height + 130
        property real hue: 0
        NumberAnimation on hue { from: 0; to: 1; duration: 24000; loops: Animation.Infinite; running: Theme.motion > 0 && root.visible }
        Timer { interval: 120; repeat: true; running: Theme.motion > 0 && root.visible; onTriggered: glow.requestPaint() }
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            var ctx = getContext("2d"), w = width, h = height
            ctx.reset()
            var across = ctx.createLinearGradient(0, 0, w, 0)
            for (var i = 0; i <= 4; i++)
                across.addColorStop(i / 4, Qt.hsla((hue + i * 0.09) % 1, 0.9, 0.55, 1))
            ctx.fillStyle = across
            ctx.fillRect(0, 0, w, h)
            ctx.globalCompositeOperation = "destination-in"            // then faded top to bottom
            var down = ctx.createLinearGradient(0, 0, 0, h)
            down.addColorStop(0, Qt.rgba(0, 0, 0, 0.34))
            down.addColorStop(0.55, Qt.rgba(0, 0, 0, 0.16))
            down.addColorStop(1, Qt.rgba(0, 0, 0, 0))
            ctx.fillStyle = down
            ctx.fillRect(0, 0, w, h)
        }
    }

    Column {
        id: col
        width: parent.width
        spacing: 14

        // ---- back, the title and count; sort and layout on the right
        RowLayout {
            width: parent.width
            spacing: 12
            GlassButton { small: true; label: "‹  Back"; tip: "Back to the tab (Esc)"; onClicked: root.back() }
            Text { text: "Search"; color: "#FFFFFF"; font.pixelSize: 20; font.weight: Font.ExtraBold; font.letterSpacing: -0.4 }
            Text { text: root.count + (root.count === 1 ? " title" : " titles"); color: "#66FFFFFF"; font.family: Theme.mono; font.pixelSize: 12
                Layout.alignment: Qt.AlignBaseline }
            Item { Layout.fillWidth: true }
            GlassButton {
                id: sortBtn
                small: true
                label: "Sort: " + (root.list(root.facets.sorts).filter(function(s) { return s.value === (root.spec.sort || ((root.spec.query || "") ? "relevance" : "title")) })[0] || { label: "Title A–Z" }).label
                glyph: "⇅"
                onClicked: sortMenu.open()
                Popup {
                    id: sortMenu
                    y: parent.height + 6; x: parent.width - width
                    width: 210; padding: 6
                    background: Rectangle { radius: 12; color: Theme.graphite; border.color: "#33FFFFFF" }
                    contentItem: Column {
                        Repeater {
                            model: root.list(root.facets.sorts).filter(function(s) { return s.value !== "relevance" || (root.spec.query || "") !== "" })
                            Rectangle {
                                required property var modelData
                                width: 198; height: 32; radius: 8
                                readonly property bool on: modelData.value === (root.spec.sort || ((root.spec.query || "") ? "relevance" : "title"))
                                color: sortHover.hovered ? Qt.rgba(1, 1, 1, 0.10) : "transparent"
                                Text { x: 10; anchors.verticalCenter: parent.verticalCenter; text: parent.modelData.label; font.pixelSize: 13
                                    color: parent.on ? Theme.text : Theme.muted; font.weight: parent.on ? Font.DemiBold : Font.Normal }
                                Text { anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                                    visible: parent.on; text: "✓"; color: Theme.blue; font.pixelSize: 13 }
                                HoverHandler { id: sortHover; cursorShape: Qt.PointingHandCursor }
                                TapHandler { onTapped: { var v = parent.modelData.value; sortMenu.close(); root.change(function(s) { s.sort = v }) } }
                            }
                        }
                    }
                }
            }
            Rectangle {                              // Grid | Shelf | Landscape, like a tab's
                id: layoutSwitch
                readonly property int chosen: ["grid", "shelf", "landscape"].indexOf(root.layout)
                implicitWidth: 226; implicitHeight: 32; radius: 10
                color: "#99000000"; border.color: Theme.line
                Rectangle { width: (parent.width - 6) / 3; height: parent.height - 6; y: 3; radius: 8; color: "#FFFFFF"
                    x: 3 + Math.max(0, layoutSwitch.chosen) * width
                    Behavior on x { NumberAnimation { duration: 260 * Theme.motion; easing.type: Easing.OutCubic } } }
                Row {
                    anchors { fill: parent; margins: 3 }
                    Repeater {
                        model: ["Grid", "Shelf", "Landscape"]
                        Item {
                            required property string modelData
                            required property int index
                            width: parent.width / 3; height: parent.height
                            Text { anchors.centerIn: parent; text: parent.modelData; font.pixelSize: 12; font.weight: Font.Bold
                                color: parent.index === layoutSwitch.chosen ? "#000000" : "#B3FFFFFF" }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                onClicked: root.layoutPicked(parent.modelData.toLowerCase()) }
                        }
                    }
                }
            }
        }

        // ---- the words
        Rectangle {
            width: parent.width; height: 52; radius: 14
            color: Qt.rgba(1, 1, 1, 0.05); border.color: query.activeFocus ? Theme.blue : "#33FFFFFF"
            Behavior on border.color { ColorAnimation { duration: 140 * Theme.motion } }
            Text { x: 18; anchors.verticalCenter: parent.verticalCenter; text: "⌕"; color: Theme.muted; font.pixelSize: 20 }
            TextField {
                id: query
                objectName: "searchQuery"
                anchors { left: parent.left; right: clearAll.left; verticalCenter: parent.verticalCenter; leftMargin: 46; rightMargin: 8 }
                background: null; color: Theme.text; font.pixelSize: 16; selectByMouse: true
                placeholderText: "Titles, actors, notes, file names…"; placeholderTextColor: Theme.faint
                text: root.spec.query || ""
                onTextEdited: words.restart()
                Keys.onEscapePressed: (e) => { if (text !== "") { text = ""; words.restart() } else root.back(); e.accepted = true }
                Timer { id: words; interval: 220; onTriggered: { var t = query.text; root.change(function(s) { s.query = t }) } }
            }
            GlassButton { id: clearAll; small: true; visible: root.any; label: "Clear all"
                anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                onClicked: root.edited({ sort: root.spec.sort || "" }) }
        }

        // ---- the filter boxes
        GridLayout {
            width: parent.width
            columns: width > 1100 ? 5 : width > 700 ? 3 : 2
            columnSpacing: 10; rowSpacing: 10
            Repeater {
                id: boxRep
                model: root.kinds
                Rectangle {
                    id: box
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: 58; radius: 12
                    readonly property string sum: root.summary(modelData.kind)
                    color: boxHover.hovered ? Qt.rgba(1, 1, 1, 0.08) : Qt.rgba(1, 1, 1, 0.04)
                    border.color: sum !== "" ? "#66FFFFFF" : "#2EFFFFFF"
                    Behavior on color { ColorAnimation { duration: 120 * Theme.motion } }
                    scale: boxTap.pressed ? 0.98 : 1
                    Behavior on scale { NumberAnimation { duration: 120 * Theme.motion; easing.type: Easing.OutCubic } }
                    Text { x: 14; anchors.verticalCenter: parent.verticalCenter; text: box.modelData.icon; color: Theme.muted; font.pixelSize: 16 }
                    Column {
                        anchors { left: parent.left; right: parent.right; leftMargin: 40; rightMargin: 12; verticalCenter: parent.verticalCenter }
                        spacing: 3
                        Text { text: box.modelData.title; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10 }
                        Text { width: parent.width; elide: Text.ElideRight; font.pixelSize: 13
                            text: box.sum || box.modelData.any; color: box.sum ? Theme.text : Theme.muted }
                    }
                    HoverHandler { id: boxHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { id: boxTap; onTapped: root.pickFilters(box.modelData.kind) }
                }
            }
        }

        // ---- quality, years, unwatched
        Flow {
            width: parent.width
            spacing: 8
            Repeater {
                model: [["", "Any quality"], ["4k", "4K"], ["1080", "1080p"], ["720", "720p"], ["sd", "SD"]]
                GlassButton { small: true; label: modelData[1]; active: (root.spec.quality || "") === modelData[0]
                    onClicked: { var v = modelData[0]; root.change(function(s) { s.quality = v }) } }
            }
            Item { width: 10; height: 1 }
            Text { text: "Years"; color: Theme.muted; font.pixelSize: 12; height: 30; verticalAlignment: Text.AlignVCenter }
            Field { id: yFrom; width: 76; implicitHeight: 30; placeholderText: "From"; validator: IntValidator { bottom: 1900; top: 2100 }
                text: root.list(root.spec.years)[0] || ""
                onEditingFinished: { var a = text, b = yTo.text; root.change(function(s) { s.years = [a, b] }) } }
            Text { text: "–"; color: Theme.muted; height: 30; verticalAlignment: Text.AlignVCenter }
            Field { id: yTo; width: 76; implicitHeight: 30; placeholderText: "To"; validator: IntValidator { bottom: 1900; top: 2100 }
                text: root.list(root.spec.years)[1] || ""
                onEditingFinished: { var a = yFrom.text, b = text; root.change(function(s) { s.years = [a, b] }) } }
            Item { width: 10; height: 1 }
            GlassButton { small: true; label: "Unwatched only"; active: !!root.spec.unwatched
                onClicked: root.change(function(s) { s.unwatched = !s.unwatched }) }
            GlassButton { small: true; label: "With subtitles"; active: root.spec.subtitles === "with"
                onClicked: root.change(function(s) { s.subtitles = s.subtitles === "with" ? "" : "with" }) }
            GlassButton { small: true; label: "No subtitles"; active: root.spec.subtitles === "without"
                onClicked: root.change(function(s) { s.subtitles = s.subtitles === "without" ? "" : "without" }) }
        }

        // ---- what is picked, as chips: a click takes one away
        Flow {
            width: parent.width
            spacing: 6
            visible: chips.count > 0
            Repeater {
                id: chips
                model: {
                    var out = []
                    root.kinds.forEach(function(k) {
                        root.picked(k.kind).forEach(function(v) { out.push({ kind: k.kind, value: v, out: false }) })
                        root.leftOut(k.kind).forEach(function(v) { out.push({ kind: k.kind, value: v, out: true }) })
                    })
                    return out
                }
                Rectangle {
                    required property var modelData
                    height: 28; radius: 14
                    width: chipText.implicitWidth + 34
                    color: modelData.out ? Qt.rgba(1, 0.27, 0.23, 0.16) : "transparent"
                    border.color: modelData.out ? "#80FF453A" : Theme.blue           // included: the theme's highlight
                    Rectangle { anchors.fill: parent; radius: parent.radius; color: Theme.blue; opacity: 0.18; visible: !parent.modelData.out }
                    Text { id: chipText; x: 12; anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 12; color: Theme.text
                        font.strikeout: parent.modelData.out
                        text: ({ tabs: "Tab", genres: "Genre", actors: "Actor", tags: "Tag", studios: "Studio" })[parent.modelData.kind] + ": " + root.labelOf(parent.modelData.kind, parent.modelData.value) }
                    Text { anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                        text: "✕"; color: Theme.muted; font.pixelSize: 10 }
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: root.toggle(parent.modelData.kind, parent.modelData.value, parent.modelData.out) }
                }
            }
        }
    }
}
