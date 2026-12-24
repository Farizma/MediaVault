// Make a folder card's picture: four slices of the folder's thumbnails, each dragged on its own, and the name on a
// slanted tag bottom right. The preview uses utils/folder_art.py's geometry (1024 x 1024).
//   FolderArt { id: a }     a.open(rel, name, [{path, url, iw, ih}])
import QtQuick

Sheet {
    id: art
    title: "Generate a picture"
    sub: "Drag a slice to move it. Change the name, or clear it to leave the tag off."
    maxWidth: 580
    maxHeight: 800
    property string rel: ""
    property var slices: []
    function load(folder, name, list) {
        if (!(isOpen && rel === folder)) { rel = folder; field.text = name; open() }    // Shuffle keeps your name
        slices = list
    }
    function save() {
        var out = []
        for (var i = 0; i < reps.count; i++) { var s = reps.itemAt(i); out.push({ path: s.modelData.path, fx: s.fx, fy: s.fy }) }
        Backend.saveFolderArt(rel, field.text, JSON.stringify(out))
        close()
    }

    Column {
        width: parent.width
        spacing: 14
        Item {
            id: stage
            width: Math.min(parent.width, 500); height: width
            anchors.horizontalCenter: parent.horizontalCenter
            readonly property real k: width / 1024
            Row {
                anchors.fill: parent
                Repeater {
                    id: reps
                    model: art.slices
                    Item {
                        id: slice
                        required property var modelData
                        width: stage.width / Math.max(1, art.slices.length); height: stage.height
                        clip: true
                        property real fx: 0.5
                        property real fy: 0.5
                        readonly property real s: Math.max(width / Math.max(1, modelData.iw), height / Math.max(1, modelData.ih))
                        readonly property real overX: Math.max(0, modelData.iw * s - width)
                        readonly property real overY: Math.max(0, modelData.ih * s - height)
                        Image {
                            x: -slice.overX * slice.fx; y: -slice.overY * slice.fy
                            width: slice.modelData.iw * slice.s; height: slice.modelData.ih * slice.s
                            source: slice.modelData.url; asynchronous: true; smooth: true; mipmap: true
                        }
                        MouseArea {
                            anchors.fill: parent
                            preventStealing: true          // the window scrolls: a drag here moves the picture only
                            cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                            property real lastX: 0
                            property real lastY: 0
                            onPressed: (m) => { lastX = m.x; lastY = m.y }
                            onPositionChanged: (m) => {
                                if (slice.overX > 0) slice.fx = Math.max(0, Math.min(1, slice.fx - (m.x - lastX) / slice.overX))
                                if (slice.overY > 0) slice.fy = Math.max(0, Math.min(1, slice.fy - (m.y - lastY) / slice.overY))
                                lastX = m.x; lastY = m.y
                            }
                        }
                    }
                }
            }
            // the name tag
            Item {
                id: tag
                visible: field.text.trim() !== ""
                readonly property real pad: 40 * stage.k
                readonly property real slant: 90 * stage.k
                width: Math.min(stage.width * 0.92, label.implicitWidth + 2 * pad + slant); height: 160 * stage.k
                anchors { right: parent.right; bottom: parent.bottom }
                Canvas {
                    anchors.fill: parent
                    onWidthChanged: requestPaint()
                    onHeightChanged: requestPaint()
                    onPaint: {
                        var c = getContext("2d")
                        c.reset()
                        c.fillStyle = "rgba(255,255,255,0.92)"
                        c.beginPath(); c.moveTo(tag.slant, 0); c.lineTo(width, 0); c.lineTo(width, height); c.lineTo(0, height); c.closePath()
                        c.fill()
                    }
                }
                Text {
                    id: label
                    anchors { right: parent.right; rightMargin: tag.pad; verticalCenter: parent.verticalCenter }
                    text: field.text.trim()
                    color: "#161618"; font.family: "Arial"; font.weight: Font.Bold; font.pixelSize: Math.max(1, 96 * stage.k)
                    fontSizeMode: Text.HorizontalFit; minimumPixelSize: Math.max(1, Math.round(40 * stage.k))
                    width: Math.min(implicitWidth, stage.width * 0.92 - 2 * tag.pad - tag.slant)
                    elide: Text.ElideRight
                }
            }
        }
        Field { id: field; width: parent.width; placeholderText: "Name on the picture"; onAccepted: art.save() }
        Row {
            anchors.right: parent.right
            spacing: 8
            GlassButton { small: true; label: "Shuffle"; tip: "Other thumbnails"; onClicked: Backend.generateFolderPicture(art.rel) }
            GlassButton { small: true; label: "Cancel"; onClicked: art.close() }
            GlassButton { small: true; primary: true; label: "Save"; onClicked: art.save() }
        }
    }
}
