// The Search page's filters in one window: Tabs, Genres, Actors, Tags and Studios as bubbles, a section each.
// A click on a bubble picks it (it lights up), a second leaves it out (red, struck through), a third clears it.
// Typing narrows every section. Nothing changes until Apply Filters; Cancel drops what you picked here.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Sheet {
    id: root
    title: "Genres & Filters"
    sub: "Click once to include, twice to exclude, a third time to clear."
    maxWidth: 980
    maxHeight: 820
    scrolls: false
    property var facets: ({})
    property var draft: ({})                 // {tabs: [...], genres: [...], ..., not: {tabs: [...], ...}}
    signal applied(var picks)
    readonly property var sections: [
        { kind: "tabs", title: "Tabs" }, { kind: "genres", title: "Genres" }, { kind: "actors", title: "Actors" },
        { kind: "tags", title: "Tags" }, { kind: "studios", title: "Studios" }
    ]
    function list(v) { return v ? Array.prototype.slice.call(v).map(String) : [] }
    // spec: the Search page's; kind: the section to show first
    function begin(spec, kind) {
        var d = { not: {} }
        sections.forEach(function(s) { d[s.kind] = list(spec[s.kind]); d.not[s.kind] = list((spec.not || {})[s.kind]) })
        draft = d; find.text = ""; more = ({})
        open()
        Qt.callLater(function() { var it = secRep.itemAt(sections.findIndex(function(s) { return s.kind === kind })); if (it) flick.contentY = it.y > 0 ? it.y + 8 : 0 })
        find.forceActiveFocus()
    }
    function stateOf(kind, value) {            // 1 picked, -1 left out, 0 neither
        var v = String(value), on = list(draft[kind]), off = list((draft.not || {})[kind])   // before begin(): none
        return on.indexOf(v) >= 0 ? 1 : off.indexOf(v) >= 0 ? -1 : 0
    }
    function cycle(kind, value) {
        var d = JSON.parse(JSON.stringify(draft)), v = String(value), st = stateOf(kind, value)
        d.not = d.not || {}; d[kind] = list(d[kind]); d.not[kind] = list(d.not[kind])
        d[kind] = d[kind].filter(function(x) { return x !== v }); d.not[kind] = d.not[kind].filter(function(x) { return x !== v })
        if (st === 0) d[kind].push(v); else if (st === 1) d.not[kind].push(v)
        draft = d
    }
    readonly property int pickedCount: {
        var n = 0
        sections.forEach(function(s) { n += list(draft[s.kind]).length + list((draft.not || {})[s.kind]).length })
        return n
    }
    property var more: ({})                  // sections showing all their bubbles, not the first 60

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        Field {
            id: find
            Layout.fillWidth: true
            Layout.bottomMargin: 6
            implicitHeight: 40
            placeholderText: "Type to find a genre, actor, tag…"
            Keys.onEscapePressed: root.close()
        }
        Flickable {
            id: flick
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true
            contentHeight: secCol.height + 12
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            SmoothWheel { view: flick }
            Behavior on contentY { enabled: !flick.moving; NumberAnimation { duration: 280 * Theme.motion; easing.type: Easing.OutCubic } }
            Column {
                id: secCol
                width: flick.width - 12
                spacing: 6
                Repeater {
                    id: secRep
                    model: root.sections
                    Column {
                        id: sec
                        required property var modelData
                        readonly property string kind: modelData.kind
                        readonly property var all: {
                            var q = find.text.trim().toLowerCase()
                            return Array.prototype.slice.call(root.facets[kind] || []).filter(function(o) {
                                return q === "" || String(o.label).toLowerCase().indexOf(q) >= 0 })
                        }
                        readonly property var shown: root.more[kind] || find.text.trim() !== "" ? all : all.slice(0, 60)
                        width: parent.width
                        spacing: 12
                        visible: all.length > 0 || find.text.trim() === ""
                        topPadding: 14
                        bottomPadding: 10
                        RowLayout {                       // the title, then a hairline to the edge
                            width: parent.width
                            spacing: 14
                            Text { text: sec.modelData.title; color: Theme.text; font.pixelSize: 17; font.weight: Font.Bold }
                            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
                        }
                        Text { visible: sec.all.length === 0; text: "None in your library yet"; color: Theme.faint; font.pixelSize: 12 }
                        Flow {
                            width: parent.width
                            spacing: 10
                            Repeater {
                                model: sec.shown
                                Rectangle {
                                    id: bub
                                    required property var modelData
                                    readonly property int st: root.stateOf(sec.kind, modelData.value)
                                    height: 38; radius: 19
                                    width: bubText.implicitWidth + 32
                                    // included: the theme's highlight colour; left out: always red, struck through
                                    color: st === 1 ? Theme.blue : st === -1 ? Qt.rgba(1, 0.27, 0.23, 0.18)
                                         : bubHover.hovered ? Qt.rgba(1, 1, 1, 0.12) : Qt.rgba(1, 1, 1, 0.06)
                                    border.color: st === 1 ? Theme.blue : st === -1 ? Theme.red : "#38FFFFFF"
                                    Behavior on color { ColorAnimation { duration: 160 * Theme.motion } }
                                    scale: bubTap.pressed ? 0.94 : 1
                                    Behavior on scale { NumberAnimation { duration: 140 * Theme.motion; easing.type: Easing.OutBack } }
                                    Text {
                                        id: bubText
                                        anchors.centerIn: parent
                                        text: (bub.st === -1 ? "− " : "") + bub.modelData.label
                                        color: bub.st === 1 ? Theme.onBlue : bub.st === -1 ? "#FF8A80" : "#E6FFFFFF"
                                        font.pixelSize: 14; font.weight: bub.st !== 0 ? Font.DemiBold : Font.Medium
                                        font.strikeout: bub.st === -1
                                    }
                                    HoverHandler { id: bubHover; cursorShape: Qt.PointingHandCursor }
                                    TapHandler { id: bubTap; onTapped: root.cycle(sec.kind, bub.modelData.value) }
                                    ToolTip.visible: bubHover.hovered; ToolTip.delay: 700
                                    ToolTip.text: bub.modelData.count + (bub.modelData.count === 1 ? " title" : " titles")
                                }
                            }
                            GlassButton {
                                visible: sec.all.length > sec.shown.length
                                small: true; label: "Show all " + sec.all.length
                                onClicked: { var m = Object.assign({}, root.more); m[sec.kind] = true; root.more = m }
                            }
                        }
                    }
                }
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
        RowLayout {                                       // the footer: what is picked; Cancel and Apply
            Layout.fillWidth: true
            Layout.topMargin: 14
            spacing: 10
            Row {                                         // the key: what one click and two clicks do
                spacing: 8
                Repeater {
                    model: [{ st: 1, label: "Include", hint: "1 click" }, { st: -1, label: "Exclude", hint: "2 clicks" }]
                    Row {
                        required property var modelData
                        spacing: 6
                        Rectangle {
                            width: keyText.implicitWidth + 20; height: 24; radius: 12
                            anchors.verticalCenter: parent.verticalCenter
                            color: parent.modelData.st === 1 ? Theme.blue : Qt.rgba(1, 0.27, 0.23, 0.18)
                            border.color: parent.modelData.st === 1 ? Theme.blue : Theme.red
                            Text { id: keyText; anchors.centerIn: parent; text: (parent.parent.modelData.st === -1 ? "\u2212 " : "") + parent.parent.modelData.label
                                font.pixelSize: 11; font.weight: Font.DemiBold; font.strikeout: parent.parent.modelData.st === -1
                                color: parent.parent.modelData.st === 1 ? Theme.onBlue : "#FF8A80" }
                        }
                        Text { anchors.verticalCenter: parent.verticalCenter; text: parent.modelData.hint; color: Theme.faint; font.pixelSize: 11 }
                        Item { width: 8; height: 1 }
                    }
                }
            }
            Text { Layout.fillWidth: true; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11; horizontalAlignment: Text.AlignRight
                text: root.pickedCount ? root.pickedCount + " PICKED" : "NOTHING PICKED" }
            GlassButton { small: true; label: "Clear"; visible: root.pickedCount > 0
                onClicked: { var d = { not: {} }; root.sections.forEach(function(s) { d[s.kind] = []; d.not[s.kind] = [] }); root.draft = d } }
            GlassButton { label: "Cancel"; onClicked: root.close() }
            GlassButton { primary: true; label: "Apply Filters"; onClicked: { root.applied(root.draft); root.close() } }
        }
    }
}
