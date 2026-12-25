// Four frames grabbed from random moments of the video (never its first or last 8 %), served straight from RAM;
// New frames grabs four others.
import QtQuick
import QtQuick.Layouts

Item {
    id: root
    property string itemKey: ""
    property real shown: 0
    property int count: 0
    property bool busy: false
    // a Landscape tab picks the card's 16:9 thumbnail (the whole frame); a DVD tab the front cover (its centre 2:3)
    readonly property bool wide: Backend.landscape
    readonly property real ratio: wide ? 9 / 16 : 1.5                   // height per width
    // frames shrink with the window so all four always fit (at most 200 x 300 tall, or 320 x 180 wide)
    readonly property real frameW: Math.min(wide ? 320 : 200, (width - 48 - 64 - 3 * 14) / 4, (height - 48 - 190) / ratio)
    visible: false
    focus: visible
    z: 30
    Keys.onEscapePressed: close()
    // a remapped Back key (Settings > Playback > Controls), or a controller's Back button, closes it too
    Keys.onPressed: (e) => { if (Backend.keyAction(e.key, e.modifiers) === "back") { close(); e.accepted = true } }

    property real originX: width / 2
    property real originY: height / 2
    function begin(key, source) {
        if (source) { var p = source.mapToItem(root, source.width / 2, source.height / 2); originX = p.x; originY = p.y }
        itemKey = key; count = 0; busy = true; visible = true; forceActiveFocus(); hide.stop(); appear.restart(); Backend.chooseThumbnail(key) }
    property var times: []                      // where in the video each frame is from ("12:34")
    function show(n) { times = Backend.thumbnailTimes() || []; count = n; busy = false; if (n === 0) dismiss() }
    function reroll() { if (!busy) { busy = true; count = 0; Backend.chooseThumbnail(itemKey) } }
    function dismiss() { if (visible && !hide.running) { appear.stop(); hide.restart() } }
    function close() { busy = false; Backend.discardThumbnails(); dismiss() }
    NumberAnimation { id: appear; target: root; property: "shown"; to: 1; duration: 380 * Theme.motion; easing.type: Easing.OutQuint }
    NumberAnimation { id: hide; target: root; property: "shown"; to: 0; duration: 260 * Theme.motion; easing.type: Easing.InOutCubic
        onFinished: root.visible = false }

    Rectangle { anchors.fill: parent; color: Theme.scrim; opacity: root.shown }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onClicked: (m) => { if (m.button === Qt.LeftButton) root.close() }; onWheel: (w) => w.accepted = true }

    Rectangle {
        anchors.centerIn: parent
        width: Math.max(420, col.implicitWidth + 64)
        height: col.implicitHeight + 56
        radius: 16
        color: Theme.panel
        border.color: Theme.lineStrong
        id: card
        opacity: Math.min(1, root.shown * 1.5)
        transform: Scale { origin.x: root.originX - card.x; origin.y: root.originY - card.y; xScale: 0.06 + 0.94 * root.shown; yScale: xScale }
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }
        ColumnLayout {
            id: col
            anchors.centerIn: parent
            spacing: 18
            Column {
                Layout.alignment: Qt.AlignHCenter
                spacing: 4
                Text { anchors.horizontalCenter: parent.horizontalCenter; text: root.busy ? "Grabbing frames…" : root.wide ? "Pick the thumbnail" : "Pick your favourite frame"; color: "#FFFFFF"; font.pixelSize: 20; font.weight: Font.ExtraBold; font.letterSpacing: -0.3 }
                Text { anchors.horizontalCenter: parent.horizontalCenter; text: "4 RANDOM FRAMES, NOT FROM THE START OR END  ·  HELD IN RAM UNTIL YOU PICK"; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10 }
            }
            Row {
                Layout.alignment: Qt.AlignHCenter
                spacing: 14
                Repeater {
                    model: root.busy ? 4 : root.count
                    Rectangle {
                        id: frameCard
                        width: root.frameW; height: root.frameW * root.ratio; radius: 12
                        color: Theme.slate; border.color: pick.containsMouse ? "#66FFFFFF" : Theme.line
                        clip: true
                        scale: (pick.containsMouse ? 1.03 : 1) * (0.92 + 0.08 * landed)
                        opacity: landed
                        property real landed: 0
                        Component.onCompleted: arrive.start()
                        SequentialAnimation { id: arrive; PauseAnimation { duration: index * 60 * Theme.motion }
                            NumberAnimation { target: frameCard; property: "landed"; to: 1; duration: 260 * Theme.motion; easing.type: Easing.OutCubic } }
                        Behavior on scale { NumberAnimation { duration: 150 * Theme.motion; easing.type: Easing.OutCubic } }
                        Image {
                            anchors { fill: parent; margins: 1 }
                            visible: !root.busy
                            source: root.busy ? "" : "image://frames/thumb" + index
                            fillMode: Image.PreserveAspectCrop    // the whole frame, or the centre 2:3 of it for a cover
                            cache: false                          // New frames reuses these names: never the old picture
                        }
                        Text { visible: !root.busy; anchors { left: parent.left; bottom: parent.bottom; margins: 8 }
                            text: root.times[index] || ""; color: "#CCFFFFFF"; font.family: Theme.mono; font.pixelSize: 10
                            Rectangle { z: -1; anchors { fill: parent; margins: -4 } radius: 4; color: "#BF000000" } }
                        MouseArea {
                            id: pick; anchors.fill: parent; hoverEnabled: !root.busy; enabled: !root.busy; cursorShape: Qt.PointingHandCursor
                            onClicked: { Backend.useThumbnail(root.itemKey, index); root.dismiss() }
                        }
                    }
                }
            }
            Row {
                Layout.alignment: Qt.AlignHCenter
                spacing: 10
                GlassButton { label: "\u21BB  New frames"; tip: "Four other random moments"; enabled: !root.busy
                    opacity: enabled ? 1 : 0.45; onClicked: root.reroll() }
                GlassButton { label: "Cancel"; onClicked: root.close() }
            }
        }
    }
}
