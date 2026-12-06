// An actor's photo, framed twice on one screen: the photo for their page (fills the whole tall area) and the face
// for Cast (a circle). Drag to move, scroll or slide to zoom. Save keeps both as yours: a later look-up does not
// replace them. The picture you chose is kept, so Crop can frame it again.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Sheet {
    id: root
    maxWidth: 920
    maxHeight: 780
    title: "Photo of " + name
    sub: "Frame the photo for their page, then their face for Cast"
    property real pid: 0
    property string name: ""
    property string path: ""
    property url src: ""
    signal saved(string photo, string face)
    // the window behind the previews, fully solid (it rounds their corners); Theme.panel is #AARRGGBB
    readonly property color panelColor: String(Theme.panel).length === 9 ? "#" + String(Theme.panel).slice(3) : Theme.panel

    function begin(id, who, url, p, fullArea, faceArea, from) {
        pid = id; name = who; src = url; path = p
        open(from)
        fullFrame.reset(); faceFrame.reset()
        restore.areas = [fullArea || [], faceArea || []]
        restore.restart()
    }
    Timer {                                  // once the picture has loaded: the frames as you left them last time
        id: restore
        property var areas: [[], []]
        interval: 60; repeat: true
        onTriggered: if (fullFrame.ready && faceFrame.ready) { stop(); fullFrame.setArea(areas[0]); faceFrame.setArea(areas[1]) }
    }
    Connections {                           // a different picture: both frames start again
        target: root
        function onSrcChanged() { restore.areas = [[], []]; restore.restart() }
    }

    ColumnLayout {
        width: parent.width
        spacing: 16
        RowLayout {
            Layout.fillWidth: true
            spacing: 32
            ColumnLayout {
                Layout.alignment: Qt.AlignTop
                spacing: 10
                Caption2 { text: "PHOTO · THEIR PAGE" }
                CropFrame { id: fullFrame; Layout.preferredWidth: 280; Layout.preferredHeight: 420; aspect: 2 / 3; source: root.src }
                Slider { Layout.preferredWidth: 280; from: 1; to: 6; value: fullFrame.zoom; onMoved: fullFrame.zoom = value }
            }
            ColumnLayout {
                Layout.alignment: Qt.AlignTop
                Layout.fillWidth: true
                spacing: 10
                Caption2 { text: "FACE · CAST" }
                Rectangle {                                // the whole picture; the circle picks the face
                    Layout.preferredWidth: 380; Layout.preferredHeight: 360
                    radius: 14; color: Theme.slate; clip: true
                    FaceSelect { id: faceFrame; anchors.fill: parent; anchors.margins: 8; source: root.src }
                }
                Slider { Layout.preferredWidth: 380; from: faceFrame.minSize; to: 1; value: faceFrame.size
                    onMoved: { faceFrame.size = value; faceFrame.clampAll() } }
                Text { Layout.preferredWidth: 380; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 12
                    text: "Drag the circle onto the face; resize it by its handle, the scroll wheel or the slider. The face shows on every title they are in." }
                Row {                                    // how the face looks at the sizes it is shown at
                    spacing: 14
                    Repeater {
                        model: [64, 44, 28]
                        Item {
                            width: modelData; height: modelData
                            anchors.verticalCenter: parent.verticalCenter
                            clip: true
                            Image {
                                readonly property var a: faceFrame.ready ? faceFrame.area() : [0, 0, 1, 1]
                                source: root.src; asynchronous: true; cache: false; smooth: true; mipmap: true
                                width: parent.width / a[2]; height: parent.height / a[3]
                                x: -a[0] * width; y: -a[1] * height
                            }
                            Rectangle {                          // round, as it will be cut: the corners in the window's colour
                                anchors.centerIn: parent
                                width: parent.width * 1.5; height: width; radius: width / 2
                                color: "transparent"; border.width: parent.width * 0.25; border.color: root.panelColor
                            }
                        }
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            GlassButton { small: true; label: "Choose another picture…"
                onClicked: { var f = Backend.chooseActorPicture(root.name); if (f.path) { root.src = f.url; root.path = f.path } } }
            Item { Layout.fillWidth: true }
            GlassButton { small: true; label: "Cancel"; onClicked: root.close() }
            GlassButton { small: true; primary: true; label: "Save"; enabled: fullFrame.ready
                onClicked: {
                    var out = Backend.saveActorPhotos(root.pid, root.name, root.path, fullFrame.area(), faceFrame.area())
                    if (out.photo !== undefined) { root.saved(out.photo, out.face); root.close() }
                } }
        }
    }
    component Caption2: Text { color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11; font.letterSpacing: 0.8 }
}
