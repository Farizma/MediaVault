// Fix actor, step 2: each part of the actor's page from whichever match you like, like Fix Scraped Data.
// options come from the matches you picked (and what the page has now); one tile per value, click to choose.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    property var sources: []          // [{pid, name, label, source, local, photo, bio, facts, aliases, links}], "Now" first
    property var rows: []
    property var chosen: ({})         // row key -> the option indexes picked (one for who/name/photo, any for the rest)
    function single(key) { return key === "pid" || key === "name" || key === "photo" }
    signal back()
    signal apply(var choice)
    spacing: 16

    function norm(v) { return String(v || "").replace(/\s+/g, " ").trim().toLowerCase() }
    // a list from Python is not a JavaScript array (Array.isArray says no): make it one
    function list(v) { return v && typeof v === "object" && v.length !== undefined ? Array.prototype.slice.call(v) : null }

    // one row per part of the page; options without repeats, each with where it came from
    function build() {
        var out = [], s = sources
        function opts(get, keepEmpty) {
            var seen = {}, found = []
            for (var i = 0; i < s.length; i++) {
                var v = get(s[i])
                if (list(v)) v = list(v).filter(function(x) { return String(x || "").trim() })
                if (!v || (Array.isArray(v) && !v.length)) continue
                var k = Array.isArray(v) ? v.map(norm).sort().join("|") : norm(v)    // the same names in any order: one
                if (seen[k] !== undefined) { found[seen[k]].from.push(s[i].label); continue }
                seen[k] = found.length
                found.push({ value: v, from: [s[i].label], now: i === 0 && s[i].now })
            }
            if (keepEmpty) found.push({ value: null, from: ["Leave out"], none: true })
            return found
        }
        var ids = []
        for (var i = 0; i < s.length; i++)
            if (!s[i].now || s.length === 1) ids.push({ value: s[i].pid, from: [s[i].label], text: s[i].name, pick: s[i] })
        out.push({ key: "pid", title: "LINKED TO", kind: "id", note: "Whose id every title of theirs is linked to", options: ids })
        out.push({ key: "name", title: "NAME", kind: "text", options: opts(function(x) { return x.name }) })
        out.push({ key: "photo", title: "PHOTO", kind: "photo", options: opts(function(x) { return x.photo }) })
        out.push({ key: "bio", title: "BIOGRAPHY", kind: "long", options: opts(function(x) { return x.bio }, true) })
        out.push({ key: "aliases", title: "OTHER NAMES", kind: "list", options: opts(function(x) { return x.aliases }, true) })
        var labels = []
        for (i = 0; i < s.length; i++)
            for (var f = 0; f < (s[i].facts || []).length; f++)
                if (labels.indexOf(s[i].facts[f][0]) < 0) labels.push(s[i].facts[f][0])
        labels.forEach(function(label) {
            out.push({ key: "fact:" + label, title: label.toUpperCase(), kind: "text", fact: label,
                       options: opts(function(x) { var hit = (x.facts || []).filter(function(ff) { return ff[0] === label })
                                                   return hit.length ? hit[0][1] : "" }, true) })
        })
        var pick = {}
        out.forEach(function(r) {                     // what is there now, else the first match that has it
            var at = 0
            for (var j = 0; j < r.options.length; j++) if (!r.options[j].none) { at = j; break }
            if (r.key === "pid") {                    // the first site match (not an id you added)
                for (j = 0; j < r.options.length; j++) if (r.options[j].pick.source !== "custom") { at = j; break }
            }
            pick[r.key] = [at]
            if (r.key === "aliases") {                // other names: all of them, joined (each name once)
                var all = []
                for (j = 0; j < r.options.length; j++) if (!r.options[j].none) all.push(j)
                if (all.length) pick[r.key] = all
            }
        })
        rows = out
        chosen = pick
    }
    onSourcesChanged: build()

    function row(key) { return rows.filter(function(x) { return x.key === key })[0] }
    // one-of rows swap; the others add or take away a pick ("Leave out" clears them; nothing left = Leave out)
    function choose(key, i) {
        var c = Object.assign({}, chosen), r = row(key), now = (c[key] || []).slice()
        if (single(key) || r.options[i].none) now = [i]
        else {
            now = now.filter(function(j) { return !r.options[j].none })
            var at = now.indexOf(i)
            if (at >= 0) now.splice(at, 1); else now.push(i)
            if (!now.length) {
                var none = -1
                for (var j = 0; j < r.options.length; j++) if (r.options[j].none) none = j
                now = none >= 0 ? [none] : [i]
            }
        }
        c[key] = now
        chosen = c
    }
    function values(key) {                    // what is picked in a row, in the order of the tiles
        var r = row(key)
        if (!r) return []
        return (chosen[key] || []).slice().sort(function(a, b) { return a - b })
            .map(function(j) { return r.options[j] }).filter(function(o) { return o && !o.none }).map(function(o) { return o.value })
    }
    function value(key) { var v = values(key); return v.length ? v[0] : null }

    function result() {
        var facts = []
        rows.forEach(function(r) { if (r.fact && values(r.key).length) facts.push([r.fact, values(r.key)]) })
        var links = [], seen = {}
        sources.forEach(function(x) { (x.links || []).forEach(function(l) { if (!seen[l[1]]) { seen[l[1]] = 1; links.push(l) } }) })
        return { pid: value("pid"), name: value("name") || sources[0].name, photo: value("photo") || "",
                 bio: values("bio"), aliases: values("aliases"), facts: facts, links: links }
    }

    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 12
        text: "Choose each part from any match. What you pick is kept: a monthly look-up does not overwrite it (↻ does). Links from every match are kept." }

    Repeater {
        model: root.rows
        ColumnLayout {
            id: row
            readonly property var r: modelData
            Layout.fillWidth: true
            spacing: 6
            RowLayout {
                spacing: 8
                Text { text: row.r.title; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10; font.letterSpacing: 0.8 }
                Text { visible: !!row.r.note || !root.single(row.r.key); color: Theme.faint; font.pixelSize: 11
                    text: row.r.note || "pick one or more: they are joined, each thing once" }
            }
            ListView {
                id: tiles
                Layout.fillWidth: true
                Layout.preferredHeight: row.r.kind === "photo" ? 196 : row.r.kind === "long" ? 128
                                      : row.r.kind === "id" || row.r.kind === "list" ? 78 : 58
                orientation: ListView.Horizontal
                spacing: 10
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: row.r.options
                ScrollBar.horizontal: ScrollBar { policy: tilesHover.hovered && tiles.contentWidth > tiles.width ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded }
                HoverHandler { id: tilesHover }
                delegate: Rectangle {
                    id: tile
                    readonly property bool on: (root.chosen[row.r.key] || []).indexOf(index) >= 0
                    width: row.r.kind === "photo" ? 128 : row.r.kind === "long" ? 300 : 210
                    height: tiles.height - (tiles.contentWidth > tiles.width ? 8 : 0)
                    radius: 10
                    color: tileHover.hovered ? Theme.fillHover : Theme.fill
                    border.color: on ? Theme.blue : tileHover.hovered ? Qt.rgba(1, 1, 1, 0.22) : Theme.line
                    border.width: on ? 2 : 1
                    scale: tileTap.pressed ? 0.98 : 1
                    Behavior on scale { NumberAnimation { duration: 120 * Theme.motion; easing.type: Easing.OutCubic } }
                    Behavior on border.color { ColorAnimation { duration: 140 * Theme.motion } }
                    Row {                                            // where it came from
                        id: fromRow
                        x: 10; y: 8
                        spacing: 4
                        Repeater {
                            model: modelData.from.slice(0, 3)
                            Rectangle { width: fromText.implicitWidth + 10; height: 16; radius: 4; color: "transparent"
                                border.color: modelData === "Now" ? Theme.green : Theme.line
                                Text { id: fromText; anchors.centerIn: parent; text: modelData.toUpperCase(); font.family: Theme.mono
                                    font.pixelSize: 8; font.weight: Font.Bold; color: modelData === "Now" ? Theme.green : Theme.muted } }
                        }
                    }
                    Rectangle {                                      // chosen
                        anchors { right: parent.right; top: parent.top; margins: 7 }
                        width: 18; height: 18; radius: 9
                        color: tile.on ? Theme.blue : "transparent"; border.color: tile.on ? Theme.blue : Theme.line
                        Text { anchors.centerIn: parent; visible: tile.on; text: "✓"; color: "#FFFFFF"; font.pixelSize: 10; font.weight: Font.Bold }
                    }
                    Image {
                        visible: row.r.kind === "photo"
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; top: fromRow.bottom; margins: 8 }
                        source: row.r.kind === "photo" ? modelData.value : ""
                        fillMode: Image.PreserveAspectCrop; verticalAlignment: Image.AlignTop
                        asynchronous: true; sourceSize.width: 240
                    }
                    HoverText {
                        visible: row.r.kind !== "photo"
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; top: fromRow.bottom; margins: 10; topMargin: 6 }
                        text: modelData.none ? "(none)"
                            : row.r.kind === "id" ? (modelData.text || "") + "\n" + (modelData.pick.local ? "already in your vault" : "from " + modelData.from[0])
                            : row.r.kind === "list" ? root.list(modelData.value).join(", ") : String(modelData.value)
                        color: modelData.none ? Theme.faint : Theme.text
                        pixelSize: 12
                        weight: row.r.key === "name" || row.r.kind === "id" ? Font.DemiBold : Font.Normal
                        lines: row.r.kind === "long" ? 5 : row.r.kind === "id" ? 2 : row.r.kind === "list" ? 2 : 1
                        active: tileHover.hovered
                    }
                    HoverHandler { id: tileHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { id: tileTap; onTapped: root.choose(row.r.key, index) }
                }
            }
            Text {                                           // several picked: what they become together
                readonly property var picked: root.values(row.r.key)
                readonly property var together: picked.length > 1 ? Backend.combineActorValues(row.r.kind === "list" ? "list" : row.r.kind === "long" ? "long" : "text",
                                                                                                 picked, root.sources.length ? root.sources[0].name : "") : null
                visible: picked.length > 1
                Layout.fillWidth: true
                text: "Together: " + (together === null ? "" : root.list(together) && typeof together !== "string" ? root.list(together).join(", ") : together)
                color: Theme.blue; font.pixelSize: 12; wrapMode: Text.Wrap
                maximumLineCount: 4; elide: Text.ElideRight
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.topMargin: 4
        spacing: 8
        GlassButton { small: true; label: "Back"; onClicked: root.back() }
        Item { Layout.fillWidth: true }
        GlassButton { small: true; primary: true; label: "Apply"; onClicked: root.apply(root.result()) }
    }
}
