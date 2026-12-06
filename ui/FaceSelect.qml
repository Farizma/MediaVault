// Choose the face on the whole picture: a circle you drag to move, and resize by its handle, the scroll wheel or
// the size slider (size: 0..1 of the picture's shorter side). Outside the circle is dimmed.
// area() gives the circle's square as fractions of the picture: [x, y, w, h] (the same as CropFrame).
import QtQuick

Item {
    id: root
    property url source: ""
    property real cx: 0.5          // the circle's centre, as fractions of the picture shown
    property real cy: 0.33
    property real size: 0.45       // its diameter, as a fraction of the picture's shorter side
    readonly property real minSize: 0.08
    readonly property bool ready: img.status === Image.Ready && img.paintedWidth > 0

    // the picture as drawn (fitted, centred)
    readonly property real pw: img.paintedWidth
    readonly property real ph: img.paintedHeight
    readonly property real px: (width - pw) / 2
    readonly property real py: (height - ph) / 2
    readonly property real d: size * Math.min(pw, ph)

    function clampAll() {
        size = Math.max(minSize, Math.min(1, size))
        var rx = d / 2 / Math.max(1, pw), ry = d / 2 / Math.max(1, ph)
        cx = Math.max(rx, Math.min(1 - rx, cx))
        cy = Math.max(ry, Math.min(1 - ry, cy))
    }
    function reset() { cx = 0.5; cy = 0.33; size = 0.45; clampAll() }
    function setArea(a) {
        if (!a || a.length !== 4 || a[2] <= 0) { reset(); return }
        cx = a[0] + a[2] / 2; cy = a[1] + a[3] / 2
        size = a[2] * pw / Math.max(1, Math.min(pw, ph))
        clampAll()
    }
    function area() { return [cx - d / 2 / pw, cy - d / 2 / ph, d / pw, d / ph] }

    Image {
        id: img
        anchors.fill: parent
        source: root.source
        fillMode: Image.PreserveAspectFit
        asynchronous: true; cache: false; smooth: true; mipmap: true
        onStatusChanged: if (status === Image.Ready) root.clampAll()
    }

    Item {                                            // the dim outside the circle, only over the picture
        x: root.px; y: root.py; width: root.pw; height: root.ph
        clip: true
        visible: root.ready
        Rectangle {
            readonly property real ring: Math.max(root.pw, root.ph) * 2
            x: root.cx * root.pw - root.d / 2 - ring; y: root.cy * root.ph - root.d / 2 - ring
            width: root.d + ring * 2; height: width; radius: width / 2
            color: "transparent"; border.width: ring; border.color: "#B3000000"
        }
    }

    Rectangle {                                       // the circle: drag it to move it
        id: circle
        visible: root.ready
        x: root.px + root.cx * root.pw - root.d / 2
        y: root.py + root.cy * root.ph - root.d / 2
        width: root.d; height: root.d; radius: width / 2
        color: "transparent"
        border.color: moveDrag.active || sizeDrag.active || moveHover.hovered ? Theme.blue : "#E6FFFFFF"
        border.width: 2
        Behavior on border.color { ColorAnimation { duration: 140 * Theme.motion } }
        HoverHandler { id: moveHover; cursorShape: moveDrag.active ? Qt.ClosedHandCursor : Qt.OpenHandCursor }
        DragHandler {
            id: moveDrag
            target: null
            property real sx: 0
            property real sy: 0
            onActiveChanged: if (active) { sx = root.cx; sy = root.cy }
            onTranslationChanged: { root.cx = sx + translation.x / root.pw; root.cy = sy + translation.y / root.ph; root.clampAll() }
        }
        WheelHandler { onWheel: (e) => { root.size *= e.angleDelta.y > 0 ? 1.06 : 1 / 1.06; root.clampAll() } }
    }

    Rectangle {                                       // the handle: drag it to resize (the centre stays put)
        id: knob
        visible: root.ready
        width: 16; height: 16; radius: 8
        color: sizeDrag.active || knobHover.hovered ? Theme.blue : "#FFFFFF"
        border.color: "#80000000"
        // on the circle, down and to the right
        x: circle.x + root.d / 2 + root.d / 2 * 0.7071 - width / 2
        y: circle.y + root.d / 2 + root.d / 2 * 0.7071 - height / 2
        HoverHandler { id: knobHover; cursorShape: Qt.SizeFDiagCursor }
        DragHandler {
            id: sizeDrag
            target: null
            property real s0: 0
            onActiveChanged: if (active) s0 = root.size
            onTranslationChanged: {
                var grow = (translation.x + translation.y) / 2 / 0.7071 * 2      // along the diagonal, both sides
                root.size = s0 + grow / Math.min(root.pw, root.ph)
                root.clampAll()
            }
        }
    }
}
