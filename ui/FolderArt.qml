// Make a folder card's picture: four slices of the folder's thumbnails (chosen below the preview), each dragged on its
// own, and the name on a slanted tag bottom right. The preview uses utils/folder_art.py's geometry (1280 x 720).
//   FolderArt { id: a }     a.load(rel, name, [{path, url, iw, ih}])   (every thumbnail; four are picked at random)
import QtQuick
import QtQuick.Controls

Sheet {
    id: art
    title: "Generate a picture"
    sub: "Click a slice, then a thumbnail below to put it there. Drag a slice to move it."
    maxWidth: 720
    maxHeight: 840
    property string rel: ""
    property var thumbs: []
    property int current: 0                     // the slice a clicked thumbnail goes into
    property int edits: 0                       // bumped on every change of picks, so the numbers below follow
    ListModel { id: picks }                     // {path, url, iw, ih, fx, fy}, left to right
    function load(folder, name, list) {
        rel = folder; field.text = name; thumbs = list
        shuffle(); open()
    }
    function entry(t) { return { path: t.path, url: t.url, iw: t.iw, ih: t.ih, fx: 0.5, fy: 0.5 } }
    function shuffle() {
        var pool = thumbs.slice()
        picks.clear()
        while (pool.length && picks.count < 4) picks.append(entry(pool.splice(Math.floor(Math.random() * pool.length), 1)[0]))
        current = 0
        edits++
    }
    function sliceOf(path) {
        for (var i = 0; i < picks.count; i++) if (picks.get(i).path === path) return i
        return -1
    }
    // put a thumbnail in the selected slice; one already showing elsewhere swaps places
    function choose(t) {
        var other = sliceOf(t.path)
        if (other === current) return
        if (other >= 0) {
            var lo = Math.min(other, current), hi = Math.max(other, current)
            picks.move(hi, lo, 1); picks.move(lo + 1, hi, 1)
        }
        else picks.set(current, entry(t))
        edits++
    }
    function save() {
        var out = []
        for (var i = 0; i < picks.count; i++) { var p = picks.get(i); out.push({ path: p.path, fx: p.fx, fy: p.fy }) }
        Backend.saveFolderArt(rel, field.text, JSON.stringify(out))
        close()
    }

    Column {
        width: parent.width
        spacing: 14
        Item {
            id: stage
            // smaller in a low window, so Save is on screen without scrolling (430: everything else in the popup)
            width: Math.min(parent.width, Math.max(320, (art.height / art.zoom - 48 - 430) * 16 / 9)); height: width * 9 / 16
            anchors.horizontalCenter: parent.horizontalCenter
            readonly property real k: width / 1280
            Row {
                anchors.fill: parent
                Repeater {
                    model: picks
                    Item {
                        id: slice
                        required property int index
                        required property string url
                        required property int iw
                        required property int ih
                        required property real fx
                        required property real fy
                        width: stage.width / Math.max(1, picks.count); height: stage.height
                        clip: true
                        readonly property real s: Math.max(width / Math.max(1, iw), height / Math.max(1, ih))
                        readonly property real overX: Math.max(0, iw * s - width)
                        readonly property real overY: Math.max(0, ih * s - height)
                        Image {
                            x: -slice.overX * slice.fx; y: -slice.overY * slice.fy
                            width: slice.iw * slice.s; height: slice.ih * slice.s
                            source: slice.url; asynchronous: true; smooth: true; mipmap: true
                        }
                        MouseArea {
                            anchors.fill: parent
                            preventStealing: true          // the window scrolls: a drag here moves the picture only
                            cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                            property real lastX: 0
                            property real lastY: 0
                            onPressed: (m) => { art.current = slice.index; lastX = m.x; lastY = m.y }
                            onPositionChanged: (m) => {
                                if (slice.overX > 0) picks.setProperty(slice.index, "fx", Math.max(0, Math.min(1, slice.fx - (m.x - lastX) / slice.overX)))
                                if (slice.overY > 0) picks.setProperty(slice.index, "fy", Math.max(0, Math.min(1, slice.fy - (m.y - lastY) / slice.overY)))
                                lastX = m.x; lastY = m.y
                            }
                        }
                        // the selected slice
                        Rectangle { anchors.fill: parent; color: "transparent"; border.color: Theme.blue; border.width: 3
                            visible: slice.index === art.current }
                    }
                }
            }
            // the name tag
            Item {
                id: tag
                visible: field.text.trim() !== ""
                readonly property real pad: 36 * stage.k
                readonly property real slant: 72 * stage.k
                width: Math.min(stage.width * 0.92, label.implicitWidth + 2 * pad + slant); height: 130 * stage.k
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
                    color: "#161618"; font.family: "Arial"; font.weight: Font.Bold; font.pixelSize: Math.max(1, 80 * stage.k)
                    fontSizeMode: Text.HorizontalFit; minimumPixelSize: Math.max(1, Math.round(40 * stage.k))
                    width: Math.min(implicitWidth, stage.width * 0.92 - 2 * tag.pad - tag.slant)
                    elide: Text.ElideRight
                }
            }
        }
        GridView {
            id: grid
            width: parent.width; height: 2 * cellHeight
            cellWidth: Math.floor((width - 14) / 5); cellHeight: Math.round(cellWidth * 0.62)
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: art.thumbs
            // always there when there is more below, so it shows that the grid scrolls
            ScrollBar.vertical: ScrollBar {
                id: bar
                policy: grid.contentHeight > grid.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
                padding: 2
                contentItem: Rectangle { implicitWidth: 6; radius: 3; color: bar.pressed ? "#FFFFFF" : "#99FFFFFF" }
                background: Rectangle { implicitWidth: 10; radius: 5; color: "#22FFFFFF" }
            }
            SmoothWheel { view: grid; step: grid.cellHeight }
            delegate: Item {
                id: cell
                required property var modelData
                width: grid.cellWidth; height: grid.cellHeight
                // which slice shows it (1..4), 0 none
                readonly property int at: art.edits >= 0 ? art.sliceOf(cell.modelData.path) + 1 : 0
                Image { anchors.fill: parent; anchors.margins: 3; source: cell.modelData.url; asynchronous: true
                    fillMode: Image.PreserveAspectCrop; sourceSize.width: 200 }
                Rectangle { anchors.fill: parent; anchors.margins: 1; color: "transparent"; radius: 4; border.width: 2
                    border.color: cell.at ? Theme.blue : cellArea.containsMouse ? "#66FFFFFF" : "transparent" }
                Rectangle { visible: cell.at > 0; x: 6; y: 6; width: 18; height: 18; radius: 9; color: Theme.blue
                    Text { anchors.centerIn: parent; text: cell.at; color: "#FFFFFF"; font.pixelSize: 11; font.weight: Font.Bold } }
                MouseArea { id: cellArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: art.choose(cell.modelData) }
            }
        }
        Column {
            width: parent.width
            spacing: 6
            Text { text: "Banner title"; color: Theme.text; font.pixelSize: 13; font.weight: Font.Bold }
            Field { id: field; width: parent.width; placeholderText: "Leave empty for no banner"; onAccepted: art.save() }
            Text { text: "Shown bottom right on the picture. Leave it empty for no banner."; color: Theme.faint; font.pixelSize: 11 }
        }
        Row {
            anchors.right: parent.right
            spacing: 8
            GlassButton { small: true; label: "Shuffle"; tip: "Four at random"; onClicked: art.shuffle() }
            GlassButton { small: true; label: "Cancel"; onClicked: art.close() }
            GlassButton { small: true; primary: true; label: "Save"; onClicked: art.save() }
        }
    }
}
