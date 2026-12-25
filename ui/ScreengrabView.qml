// Gallery > Generate screengrabs: how many, then that many frames from random moments of the video (one from each
// part of it, never its first or last 8 %). Click frames to keep them; Reroll unselected grabs new ones for the
// rest, each from a new moment in its own part; Add puts the kept ones in the Gallery. Frames stay in RAM until then. Rest the pointer on a frame to see it larger.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Sheet {
    id: root
    title: "Generate screengrabs"
    maxWidth: 1040
    maxHeight: 780
    scrolls: false
    property string itemKey: ""
    property int count: 8
    property string step: "count"                 // count, then grid
    property var slots: []                         // [{id, at, ok}] from Backend
    property var picked: ({})                      // slot index -> true
    property var rolling: ({})                     // slot indexes being rerolled
    property bool busy: false
    readonly property int pickedCount: { var n = 0; for (var k in picked) if (picked[k]) n++; return n }
    readonly property int unpicked: slots.length - pickedCount

    function begin(key, name) {
        itemKey = key; sub = name || ""; step = "count"; slots = []; picked = ({}); rolling = ({}); busy = false
        from = Qt.rect(width / 2, height / 2, 0, 0); shown = 1
    }
    function generate() {
        step = "grid"; busy = true; slots = []; picked = ({}); rolling = ({})
        Backend.grabScreens(itemKey, count)
    }
    function toggle(i) { var p = Object.assign({}, picked); p[i] = !p[i]; picked = p }
    function reroll() {
        var s = [], r = ({})
        for (var i = 0; i < slots.length; i++) if (!picked[i]) { s.push(i); r[i] = true }
        if (!s.length) return
        rolling = r
        Backend.rerollScreens(itemKey, s)
    }
    function keep() {
        var s = []
        for (var i = 0; i < slots.length; i++) if (picked[i]) s.push(i)
        Backend.saveScreens(itemKey, s)
        slots = []
        shown = 0; closed()
    }
    onClosed: if (slots.length) { Backend.discardScreens(); slots = [] }

    Connections {
        target: Backend
        function onScreengrabsReady(key, list) {
            if (key !== root.itemKey || !root.isOpen) return
            root.slots = list; root.busy = false; root.rolling = ({})
            if (!list.length) root.step = "count"
        }
    }

    // step 1: how many
    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(parent.width, 460)
        visible: root.step === "count"
        spacing: 18
        Text { Layout.alignment: Qt.AlignHCenter; text: "How many screengrabs?"; color: Theme.text; font.pixelSize: 17; font.weight: Font.DemiBold }
        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            spacing: 18
            GlassButton { label: "−"; enabled: root.count > 1; onClicked: root.count-- }
            Text { text: root.count; color: Theme.text; font.pixelSize: 44; font.weight: Font.ExtraBold
                horizontalAlignment: Text.AlignHCenter; Layout.preferredWidth: 80 }
            GlassButton { label: "+"; enabled: root.count < 24; onClicked: root.count++ }
        }
        Slider { Layout.fillWidth: true; from: 1; to: 24; stepSize: 1; value: root.count; onMoved: root.count = value }
        Row {
            Layout.alignment: Qt.AlignHCenter
            spacing: 6
            Repeater {
                model: [4, 8, 12, 16, 24]
                GlassButton { small: true; label: modelData; active: root.count === modelData; onClicked: root.count = modelData }
            }
        }
        Text { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 12
            text: "From random moments spread over the video, skipping its first and last 8\u00A0%. You pick the ones to keep next." }
        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            spacing: 10
            GlassButton { label: "Cancel"; onClicked: root.close() }
            GlassButton { primary: true; label: "Generate " + root.count; onClicked: root.generate() }
        }
    }

    // step 2: pick
    ColumnLayout {
        anchors.fill: parent
        visible: root.step === "grid"
        spacing: 12
        Item {
            id: area
            Layout.fillWidth: true; Layout.fillHeight: true
            Column {
                anchors.centerIn: parent; spacing: 12; visible: root.busy
                Spinner { running: root.busy; size: 28; color: Theme.blue; anchors.horizontalCenter: parent.horizontalCenter }
                Text { text: "Grabbing " + root.count + " frames…"; color: Theme.muted; font.pixelSize: 13 }
            }
            GridView {
                id: grid
                anchors.fill: parent
                visible: !root.busy
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                readonly property int cols: root.slots.length <= 4 ? 2 : root.slots.length <= 9 ? 3 : 4
                cellWidth: Math.floor(width / cols)
                cellHeight: Math.round((cellWidth - 12) * 9 / 16) + 12
                model: root.slots
                ScrollBar.vertical: ScrollBar {}
                SmoothWheel { view: grid; step: 160 }
                delegate: Item {
                    id: cell
                    required property var modelData
                    required property int index
                    width: grid.cellWidth; height: grid.cellHeight
                    readonly property bool on: !!root.picked[index]
                    readonly property bool spinning: !!root.rolling[index]
                    Rectangle {
                        id: tile
                        anchors { fill: parent; margins: 6 }
                        radius: 10; color: Theme.slate; clip: true
                        scale: tap.pressed ? 0.97 : hover.hovered ? 1.02 : 1
                        Behavior on scale { NumberAnimation { duration: 160 * Theme.motion; easing.type: Easing.OutCubic } }
                        Image {
                            anchors.fill: parent
                            source: cell.modelData.ok ? "image://frames/" + cell.modelData.id : ""
                            cache: false; asynchronous: true
                            fillMode: Image.PreserveAspectCrop
                            opacity: cell.spinning ? 0.35 : 1
                            Behavior on opacity { NumberAnimation { duration: 180 * Theme.motion } }
                        }
                        Text { anchors.centerIn: parent; visible: !cell.modelData.ok; text: "Could not read this frame"; color: Theme.faint; font.pixelSize: 11 }
                        Spinner { anchors.centerIn: parent; visible: cell.spinning; running: visible; size: 22; color: "#FFFFFF" }
                        Rectangle {                         // picked: a ring and a tick
                            anchors.fill: parent
                            radius: 10; color: "transparent"
                            border.color: Theme.blue; border.width: 3
                            opacity: cell.on ? 1 : 0
                            Behavior on opacity { NumberAnimation { duration: 140 * Theme.motion } }
                        }
                        Rectangle {
                            anchors { top: parent.top; right: parent.right; margins: 8 }
                            width: 24; height: 24; radius: 12
                            color: cell.on ? Theme.blue : "#80000000"
                            border.color: cell.on ? Theme.blue : "#CCFFFFFF"; border.width: 1.5
                            scale: cell.on ? 1 : 0.9
                            Behavior on scale { NumberAnimation { duration: 200 * Theme.motion; easing.type: Easing.OutBack } }
                            Text { anchors.centerIn: parent; visible: cell.on; text: "✓"; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.Bold }
                        }
                        Rectangle {                     // where it is from
                            anchors { left: parent.left; bottom: parent.bottom; margins: 6 }
                            width: atText.implicitWidth + 10; height: 18; radius: 5; color: "#B3000000"
                            Text { id: atText; anchors.centerIn: parent; text: cell.modelData.at; color: "#CCFFFFFF"; font.family: Theme.mono; font.pixelSize: 10 }
                        }
                    }
                    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
                    readonly property bool resting: hover.hovered && cell.modelData.ok && !cell.spinning && !grid.moving
                    onRestingChanged: if (!resting) zoom.leave(index)
                    Component.onDestruction: zoom.leave(index)
                    Timer { interval: 1500; running: cell.resting; onTriggered: zoom.show(cell, tile) }
                    TapHandler { id: tap; enabled: cell.modelData.ok && !cell.spinning; onTapped: root.toggle(cell.index) }
                }
            }
            // the frame under the pointer, larger: grows out of its tile and shrinks back into it when you leave. It takes no
            // clicks, so a click still picks the frame below
            Rectangle {
                id: zoom
                property int index: -1
                property string at: ""
                property rect tile: Qt.rect(0, 0, 1, 1)
                property real f: 0                          // 0 = the tile, 1 = large
                readonly property real ratio: picture.implicitHeight > 1 ? picture.implicitWidth / picture.implicitHeight : 16 / 9
                readonly property real bigW: Math.min(area.width, area.height * ratio, Math.max(tile.width * 2.4, tile.height * 2.4 * ratio))
                readonly property real bigH: bigW / ratio
                function clamp(v, top) { return Math.max(0, Math.min(top, v)) }
                function show(cell, from) {
                    picture.source = "image://frames/" + cell.modelData.id
                    var p = from.mapToItem(area, 0, 0)
                    tile = Qt.rect(p.x, p.y, from.width, from.height)
                    index = cell.index; at = cell.modelData.at; f = 1
                }
                function leave(i) { if (i === index) { index = -1; f = 0 } }
                Behavior on f { NumberAnimation { duration: (zoom.f > 0 ? 160 : 260) * Theme.motion; easing.type: Easing.OutCubic } }
                visible: f > 0.001
                width: tile.width + (bigW - tile.width) * f
                height: tile.height + (bigH - tile.height) * f
                x: tile.x + (clamp(tile.x + tile.width / 2 - bigW / 2, area.width - bigW) - tile.x) * f
                y: tile.y + (clamp(tile.y + tile.height / 2 - bigH / 2, area.height - bigH) - tile.y) * f
                radius: 10; color: Theme.slate
                Rectangle { anchors { fill: parent; margins: -8 } z: -1; radius: 16; color: "#99000000"; opacity: zoom.f }       // lifts it off the others
                Image { id: picture; anchors.fill: parent; cache: false; mipmap: true; fillMode: Image.PreserveAspectCrop }
                Rectangle { anchors.fill: parent; radius: 10; color: "transparent"
                    readonly property bool on: !!root.picked[zoom.index]
                    border.color: on ? Theme.blue : Theme.lineStrong; border.width: on ? 3 : 1 }
                Rectangle {
                    anchors { left: parent.left; bottom: parent.bottom; margins: 10 }
                    width: zoomAt.implicitWidth + 14; height: 22; radius: 6; color: "#B3000000"
                    Text { id: zoomAt; anchors.centerIn: parent; text: zoom.at; color: "#E6FFFFFF"; font.family: Theme.mono; font.pixelSize: 12 }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Text { Layout.fillWidth: true; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11
                text: root.busy ? "" : root.pickedCount + " OF " + root.slots.length + " PICKED  ·  CLICK A FRAME TO KEEP IT" }
            GlassButton { label: "Change number"; enabled: !root.busy; onClicked: { Backend.discardScreens(); root.slots = []; root.step = "count" } }
            GlassButton { label: "↻  Reroll unselected"; tip: "New frames for the ones you have not picked"
                enabled: !root.busy && root.unpicked > 0 && Object.keys(root.rolling).length === 0
                opacity: enabled ? 1 : 0.45; onClicked: root.reroll() }
            GlassButton { label: "Cancel"; onClicked: root.close() }
            GlassButton { primary: true; enabled: root.pickedCount > 0; opacity: enabled ? 1 : 0.45
                label: root.pickedCount ? "Add " + root.pickedCount + " to Gallery" : "Add to Gallery"; onClicked: root.keep() }
        }
    }
}
