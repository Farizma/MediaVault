// One crop frame: a picture you drag to move and scroll (or slide) to zoom; it always covers the frame.
// round: a circle (the face for Cast). area() gives the frame as fractions of the picture: [x, y, w, h].
import QtQuick
import QtQuick.Controls

Item {
    id: root
    property url source: ""
    property real aspect: 2 / 3              // width / height of the frame
    property bool round: false
    property real zoom: 1                    // 1 = the picture just covers the frame
    property real panX: 0
    property real panY: 0
    readonly property bool ready: img.status === Image.Ready && img.sourceSize.width > 0

    function reset() { zoom = 1; panX = 0; panY = 0 }
    // start from an area chosen before ([x, y, w, h] of the picture), when there is one
    function setArea(a) {
        if (!a || a.length !== 4 || !ready || a[2] <= 0) { reset(); return }
        zoom = Math.max(1, Math.min(8, frame.width / (a[2] * img.sourceSize.width * cover)))
        var cx = (a[0] + a[2] / 2) * img.sourceSize.width * cover * zoom, cy = (a[1] + a[3] / 2) * img.sourceSize.height * cover * zoom
        panX = img.width / 2 - cx
        panY = img.height / 2 - cy
    }
    function area() {
        return [(-img.x) / img.width, (-img.y) / img.height, frame.width / img.width, frame.height / img.height]
    }
    readonly property real cover: ready ? Math.max(frame.width / img.sourceSize.width, frame.height / img.sourceSize.height) : 1

    implicitWidth: 260
    implicitHeight: width / aspect

    Rectangle {
        id: frame
        anchors.centerIn: parent
        width: Math.min(parent.width, parent.height * root.aspect)
        height: width / root.aspect
        radius: root.round ? width / 2 : 14
        color: Theme.slate
        clip: true
        Image {
            id: img
            source: root.source
            asynchronous: true; cache: false
            smooth: true; mipmap: true
            width: root.ready ? sourceSize.width * root.cover * root.zoom : frame.width
            height: root.ready ? sourceSize.height * root.cover * root.zoom : frame.height
            // centred, moved by the pan, never showing past an edge
            x: Math.min(0, Math.max(frame.width - width, (frame.width - width) / 2 + root.panX))
            y: Math.min(0, Math.max(frame.height - height, (frame.height - height) / 2 + root.panY))
        }
        Rectangle {                                   // a round frame: dim the corners outside the circle
            visible: root.round
            anchors.centerIn: parent
            width: parent.width * 1.5; height: width; radius: width / 2
            color: "transparent"; border.width: parent.width * 0.25; border.color: "#D9000000"
        }
        Rectangle { anchors.fill: parent; radius: parent.radius; color: "transparent"; border.color: Theme.lineStrong; border.width: 1 }
        DragHandler {
            id: drag
            target: null
            cursorShape: Qt.ClosedHandCursor
            property real sx: 0
            property real sy: 0
            onActiveChanged: if (active) { sx = root.panX; sy = root.panY }
            onTranslationChanged: {
                // keep the pan within what the picture allows, so a drag back moves it at once
                var mx = Math.max(0, (img.width - frame.width) / 2), my = Math.max(0, (img.height - frame.height) / 2)
                root.panX = Math.max(-mx, Math.min(mx, sx + translation.x))
                root.panY = Math.max(-my, Math.min(my, sy + translation.y))
            }
        }
        HoverHandler { cursorShape: drag.active ? Qt.ClosedHandCursor : Qt.OpenHandCursor }
        WheelHandler {
            onWheel: (e) => root.zoom = Math.max(1, Math.min(8, root.zoom * (e.angleDelta.y > 0 ? 1.1 : 1 / 1.1)))
        }
    }
}
