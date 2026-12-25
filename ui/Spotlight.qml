// Spotlight: search the whole library from anywhere (the search button, or Ctrl+K). Titles as you type (best match
// first, every tab, films on their own, never box sets), then actors, then genres, studios, tags and tabs whose name
// matches. Up / Down move, Enter opens, Esc closes. Advanced (or "Show all") opens the Search page.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    visible: shown > 0.01
    z: 60
    property real shown: 0
    Behavior on shown { NumberAnimation { duration: (root.shown < 0.5 ? 240 : 160) * Theme.motion; easing.type: Easing.OutCubic } }
    property var got: ({ titles: [], people: [], filters: [] })
    property int current: 0
    // one list of rows, in the order they show: [{kind, ...}]
    readonly property var rows: {
        var r = []
        got.titles.forEach(function(t) { r.push({ kind: "title", d: t }) })
        got.people.forEach(function(p) { r.push({ kind: "person", d: p }) })
        got.filters.forEach(function(f) { r.push({ kind: "filter", d: f }) })
        if (field.text.trim() !== "") r.push({ kind: "all", d: {} })
        return r
    }
    signal openTitle(string key)
    signal openPerson(real id, string name)
    signal advanced(var spec)

    function open() { field.text = ""; got = ({ titles: [], people: [], filters: [] }); current = 0; shown = 1; field.forceActiveFocus() }
    function close() { shown = 0; field.focus = false }
    function act(row) {
        if (!row) return
        var q = field.text.trim()
        close()
        if (row.kind === "title") openTitle(row.d.key)
        else if (row.kind === "person") openPerson(row.d.id, row.d.name)
        else if (row.kind === "filter") { var s = {}; s[row.d.kind] = [row.d.kind === "tabs" ? String(row.d.value) : row.d.value]; advanced(s) }
        else advanced({ query: q })
    }
    Timer { id: typing; interval: 120; onTriggered: { root.got = Backend.spotlight(field.text); root.current = 0 } }

    Rectangle {                                   // the page behind, dimmed; a click there closes
        anchors.fill: parent
        color: "#000000"
        opacity: 0.55 * root.shown
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onClicked: root.close(); onWheel: (w) => w.accepted = true }
    }

    Rectangle {
        id: panel
        width: Math.min(680, root.width - 80)
        anchors.horizontalCenter: parent.horizontalCenter
        y: root.height * 0.16 - (1 - root.shown) * 14
        height: Math.min(bar.height + (list.count ? list.contentHeight + 12 : 0) + 1, root.height * 0.7)
        Behavior on height { NumberAnimation { duration: 180 * Theme.motion; easing.type: Easing.OutCubic } }
        radius: 18
        color: Theme.graphite
        border.color: "#38FFFFFF"
        opacity: root.shown
        scale: 0.97 + 0.03 * root.shown
        clip: true
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }        // clicks inside stay inside

        RowLayout {
            id: bar
            anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 18; rightMargin: 10 }
            height: 62
            spacing: 10
            Text { text: "⌕"; color: Theme.muted; font.pixelSize: 24; Layout.alignment: Qt.AlignVCenter }
            TextField {
                id: field
                Layout.fillWidth: true
                background: null
                color: Theme.text
                font.pixelSize: 21
                placeholderText: "Search titles, actors, genres, tags…"
                placeholderTextColor: Theme.faint
                selectByMouse: true
                onTextEdited: typing.restart()
                Keys.onPressed: (e) => {
                    if (e.key === Qt.Key_Down) { root.current = Math.min(root.rows.length - 1, root.current + 1); list.positionViewAtIndex(root.current, ListView.Contain); e.accepted = true }
                    else if (e.key === Qt.Key_Up) { root.current = Math.max(0, root.current - 1); list.positionViewAtIndex(root.current, ListView.Contain); e.accepted = true }
                    else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) { root.act(root.rows[root.current] || { kind: "all", d: {} }); e.accepted = true }
                    else if (e.key === Qt.Key_Escape) { root.close(); e.accepted = true }
                }
            }
            GlassButton {
                small: true; label: "Advanced"; glyph: "☰"
                tip: "Search with filters: tabs, genres, actors, tags, studios, quality and years"
                onClicked: { var q = field.text.trim(); root.close(); root.advanced(q ? { query: q } : {}) }
            }
        }
        Rectangle { anchors { top: bar.bottom; left: parent.left; right: parent.right }
            height: 1; color: Theme.line; visible: list.count > 0 }

        ListView {
            id: list
            SmoothWheel { view: list; step: 160 }
            anchors { top: bar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom; topMargin: 7; bottomMargin: 5 }
            clip: true
            model: root.rows
            boundsBehavior: Flickable.StopAtBounds
            delegate: Item {
                id: rowItem
                required property var modelData
                required property int index
                readonly property bool first: index === 0 || root.rows[index - 1].kind !== modelData.kind
                readonly property bool on: index === root.current
                width: list.width
                height: (first && modelData.kind !== "all" ? 24 : 0) + (modelData.kind === "title" ? 56 : 40)
                Text {
                    visible: rowItem.first && rowItem.modelData.kind !== "all"
                    x: 18; y: 6
                    text: ({ title: "TITLES", person: "ACTORS", filter: "FILTERS" })[rowItem.modelData.kind] || ""
                    color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10
                }
                Rectangle {
                    id: hit
                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 8; rightMargin: 8 }
                    height: rowItem.modelData.kind === "title" ? 52 : 36
                    radius: 10
                    color: rowItem.on ? Qt.rgba(1, 1, 1, 0.10) : "transparent"
                    Behavior on color { ColorAnimation { duration: 90 * Theme.motion } }
                    RowLayout {
                        anchors { fill: parent; leftMargin: 10; rightMargin: 12 }
                        spacing: 12
                        Rectangle {                          // a poster, a face, or a symbol
                            Layout.preferredWidth: rowItem.modelData.kind === "title" ? 30 : 26
                            Layout.preferredHeight: rowItem.modelData.kind === "title" ? 44 : 26
                            radius: rowItem.modelData.kind === "person" ? 13 : 5
                            color: Theme.slate; clip: true
                            Image {
                                anchors.fill: parent; fillMode: Image.PreserveAspectCrop; asynchronous: true
                                source: rowItem.modelData.kind === "title" ? (rowItem.modelData.d.poster || "")
                                      : rowItem.modelData.kind === "person" ? (rowItem.modelData.d.face || "") : ""
                            }
                            Text {
                                anchors.centerIn: parent
                                visible: rowItem.modelData.kind === "filter" || rowItem.modelData.kind === "all"
                                text: rowItem.modelData.kind === "all" ? "⌕" : "#"
                                color: Theme.muted; font.pixelSize: 13
                            }
                        }
                        Column {
                            Layout.fillWidth: true
                            spacing: 2
                            Text {
                                width: parent.width; elide: Text.ElideRight; color: Theme.text; font.pixelSize: 14; font.weight: Font.DemiBold
                                text: rowItem.modelData.kind === "title" ? rowItem.modelData.d.title
                                    : rowItem.modelData.kind === "person" ? rowItem.modelData.d.name
                                    : rowItem.modelData.kind === "filter" ? rowItem.modelData.d.label
                                    : "Show all results for “" + field.text.trim() + "”"
                            }
                            Text {
                                width: parent.width; elide: Text.ElideRight; color: Theme.faint; font.pixelSize: 11
                                visible: text !== ""
                                text: rowItem.modelData.kind === "title" ? [rowItem.modelData.d.tab, rowItem.modelData.d.meta].filter(function(x) { return x }).join("  ·  ")
                                    : rowItem.modelData.kind === "person" ? rowItem.modelData.d.titles + (rowItem.modelData.d.titles === 1 ? " title" : " titles")
                                    : rowItem.modelData.kind === "filter" ? ({ genres: "Genre", studios: "Studio", tags: "Tag", tabs: "Tab" })[rowItem.modelData.d.kind] + "  ·  " + rowItem.modelData.d.count + " titles"
                                    : "On the Search page, with filters"
                            }
                        }
                        Text { visible: rowItem.on; text: "↩"; color: Theme.faint; font.pixelSize: 13 }
                    }
                    HoverHandler { onHoveredChanged: if (hovered) root.current = rowItem.index; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: root.act(rowItem.modelData) }
                }
            }
        }
    }
}
