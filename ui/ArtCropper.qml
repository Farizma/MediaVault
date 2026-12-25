// Frame a picture for a box face: the frame has the face's shape (2:3 front and back, a tall thin spine, a round
// disc). Drag to move the picture, scroll or use the slider to zoom, Turn for a quarter turn. The picture always
// covers the frame. Use sends the frame as fractions of the picture (as shown) and the turns to Backend.saveCroppedArt.
// A folder card's picture (face "folder") has a 16:9 frame and may also be zoomed out until the whole picture fits:
// the empty space around it is filled with a blurred copy (Backend.saveFolderPicture).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects

Item {
    id: crop
    property string key: ""
    property string face: "front"
    property string path: ""
    property url src: ""
    property int turns: 0
    property real zoom: 1                       // 1 = the picture just covers the frame
    property real panX: 0
    property real panY: 0
    property real shown: 0
    readonly property real aspect: face === "spine" ? 60 / 810 : face === "disc" ? 1 : face === "folder" ? 16 / 9 : 135 / 190
    readonly property string faceName: ({ front: "front cover", back: "back cover", spine: "spine", disc: "disc",
                                          folder: "picture" })[face] || face
    readonly property bool canFit: face === "folder"
    // zoomed out as far as the whole picture fitting the frame (folder pictures), else just covering it
    readonly property real minZoom: canFit ? Math.min(1, img.contain / Math.max(0.0001, img.cover)) : 1
    visible: shown > 0.001
    z: 45
    Behavior on shown { NumberAnimation { duration: (crop.shown < 0.5 ? 300 : 200) * Theme.motion; easing.type: Easing.OutCubic } }

    function open(k, f, url, p) { key = k; face = f; src = url; path = p; turns = 0; zoom = 1; panX = 0; panY = 0; shown = 1; panel.forceActiveFocus() }
    function close() { shown = 0 }
    function use() {
        // the frame's corners, in the picture's own (unturned, unscaled) coordinates
        var a = frame.mapToItem(img, 0, 0), b = frame.mapToItem(img, frame.width, frame.height)
        var x0 = Math.min(a.x, b.x) / img.width, x1 = Math.max(a.x, b.x) / img.width
        var y0 = Math.min(a.y, b.y) / img.height, y1 = Math.max(a.y, b.y) / img.height
        if (face === "folder") {           // the frame may reach past the picture: the rest is filled
            Backend.saveFolderPicture(key, path, x0, y0, x1 - x0, y1 - y0, turns)
            close()
            return
        }
        Backend.saveCroppedArt(key, face, path, Math.max(0, x0), Math.max(0, y0), Math.min(1, x1) - Math.max(0, x0), Math.min(1, y1) - Math.max(0, y0), turns)
        close()
    }

    Rectangle { anchors.fill: parent; color: Theme.scrim; opacity: crop.shown
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onClicked: (m) => { if (m.button === Qt.LeftButton) crop.close() }; onWheel: (w) => w.accepted = true } }

    Rectangle {
        id: panel
        anchors.centerIn: parent
        readonly property real zoom: Math.max(1, Math.min(1.6, Math.min(parent.width / 1600, parent.height / 1000)))
        width: Math.min(parent.width / zoom - 48, 980); height: Math.min(parent.height / zoom - 48, 760)
        radius: 18; color: Theme.graphite; border.color: Theme.lineStrong
        opacity: crop.shown; scale: (0.94 + 0.06 * crop.shown) * zoom
        focus: true
        Keys.onEscapePressed: crop.close()
        // a remapped Back key (Settings > Playback > Controls), or a controller's Back button, closes it too
        Keys.onPressed: (e) => { if (Backend.keyAction(e.key, e.modifiers) === "back") { crop.close(); e.accepted = true } }
        Keys.onReturnPressed: crop.use()
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }

        ColumnLayout {
            anchors { fill: parent; margins: 22 }
            spacing: 14
            RowLayout {
                Layout.fillWidth: true
                Column {
                    Layout.fillWidth: true
                    spacing: 2
                    Text { text: "Frame the " + crop.faceName; color: Theme.text; font.pixelSize: 20; font.weight: Font.ExtraBold }
                    Text { color: Theme.faint; font.pixelSize: 12
                        text: crop.canFit ? "Drag to move · scroll to zoom · Fit whole image keeps all of it (the space around fills with a blurred copy)."
                                          : "Drag to move · scroll to zoom · Turn for a quarter turn. Only what is inside the frame is used." }
                }
            }
            // the picture under a fixed frame
            Item {
                id: canvas
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                readonly property real fw: Math.min(width * 0.86, height * 0.86 * crop.aspect)
                readonly property real fh: fw / crop.aspect
                Rectangle { anchors.fill: parent; color: "#0A0A0C"; radius: 10 }
                // a folder picture zoomed out: the blurred copy that fills the frame around it, as it will be saved
                Item {
                    visible: crop.canFit
                    x: frame.x; y: frame.y; width: frame.width; height: frame.height
                    clip: true
                    Image { anchors.fill: parent; source: crop.canFit ? crop.src : ""; autoTransform: true
                        fillMode: Image.PreserveAspectCrop; sourceSize: Qt.size(400, 400); asynchronous: true
                        rotation: crop.turns * 90
                        layer.enabled: true
                        layer.effect: MultiEffect { blurEnabled: true; blur: 1; blurMax: 48; brightness: -0.25 } }
                }
                Image {
                    id: img
                    source: crop.src
                    autoTransform: true                     // the same EXIF turn the saved copy gets
                    sourceSize: Qt.size(2400, 2400)
                    asynchronous: true
                    smooth: true
                    // turned picture's outline, and the scale at which it just covers the frame
                    readonly property bool sideways: crop.turns % 2 === 1
                    readonly property real nw: Math.max(1, implicitWidth)
                    readonly property real nh: Math.max(1, implicitHeight)
                    readonly property real cover: Math.max(canvas.fw / (sideways ? nh : nw), canvas.fh / (sideways ? nw : nh))
                    readonly property real contain: Math.min(canvas.fw / (sideways ? nh : nw), canvas.fh / (sideways ? nw : nh))
                    readonly property real s: cover * crop.zoom
                    width: nw * s; height: nh * s
                    readonly property real bw: sideways ? height : width       // what the frame sees
                    readonly property real bh: sideways ? width : height
                    x: (canvas.width - width) / 2 + crop.panX
                    y: (canvas.height - height) / 2 + crop.panY
                    rotation: crop.turns * 90
                    Behavior on rotation { NumberAnimation { duration: 220 * Theme.motion; easing.type: Easing.OutCubic } }
                }
                // keep the picture covering the frame, whatever the zoom and turn
                function clampPan() {
                    var mx = Math.abs(img.bw - fw) / 2, my = Math.abs(img.bh - fh) / 2      // smaller than the frame: moves inside it
                    crop.panX = Math.max(-mx, Math.min(mx, crop.panX)); crop.panY = Math.max(-my, Math.min(my, crop.panY))
                }
                Connections { target: crop; function onZoomChanged() { canvas.clampPan() } function onTurnsChanged() { canvas.clampPan() } }
                // the frame, and everything outside it darkened
                Item {
                    id: frame
                    width: canvas.fw; height: canvas.fh
                    anchors.centerIn: parent
                }
                Rectangle { x: 0; y: 0; width: canvas.width; height: frame.y; color: "#A6000000" }
                Rectangle { x: 0; y: frame.y + frame.height; width: canvas.width; height: canvas.height - frame.y - frame.height; color: "#A6000000" }
                Rectangle { x: 0; y: frame.y; width: frame.x; height: frame.height; color: "#A6000000" }
                Rectangle { x: frame.x + frame.width; y: frame.y; width: canvas.width - frame.x - frame.width; height: frame.height; color: "#A6000000" }
                Rectangle { x: frame.x; y: frame.y; width: frame.width; height: frame.height; color: "transparent"; border.color: "#FFFFFF"; border.width: 1.5
                    radius: crop.face === "disc" ? width / 2 : 2 }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                    property point last
                    onPressed: (m) => last = Qt.point(m.x, m.y)
                    onPositionChanged: (m) => { crop.panX += m.x - last.x; crop.panY += m.y - last.y; last = Qt.point(m.x, m.y); canvas.clampPan() }
                    onWheel: (w) => { crop.zoom = Math.max(crop.minZoom, Math.min(6, crop.zoom * (1 + (w.angleDelta.y || w.pixelDelta.y * 3) / 1200))) }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                GlassButton { small: true; label: "Turn"; glyph: "↻"; onClicked: { crop.turns = (crop.turns + 1) % 4 } }
                GlassButton { small: true; visible: crop.canFit; label: "Fit whole image"; active: crop.zoom <= crop.minZoom + 0.001
                    onClicked: { crop.zoom = crop.minZoom; crop.panX = 0; crop.panY = 0 } }
                GlassButton { small: true; visible: crop.canFit; label: "Fill"; active: Math.abs(crop.zoom - 1) < 0.001
                    onClicked: { crop.zoom = 1; crop.panX = 0; crop.panY = 0 } }
                Text { text: "Zoom"; color: Theme.muted; font.pixelSize: 12 }
                Slider {
                    id: zoomSlider
                    Layout.preferredWidth: 220
                    from: crop.minZoom; to: 6; value: crop.zoom
                    onMoved: crop.zoom = value
                }
                Item { Layout.fillWidth: true }
                GlassButton { label: "Cancel"; onClicked: crop.close() }
                GlassButton { label: "Use image"; primary: true; onClicked: crop.use() }
            }
        }
    }
}
