// A sideways row (cast, Gallery, Continue Watching...) with a plain mouse: ‹ › buttons at its ends while you hover it
// and there is more that way, and `hovered` for showing the row's scroll bar. Nothing here covers the tiles: only the
// two small buttons take clicks, so a click on a tile still opens or picks it. Put one inside the row's ListView:
//   ListView { id: row; orientation: ListView.Horizontal; interactive: false
//              SideWheel { view: row }  SideWheel { view: row; shift: true }  SideArrows { id: rowArrows; view: row }
//              ScrollBar.horizontal: ScrollBar { policy: rowArrows.hovered && rowArrows.more ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded } }
import QtQuick

Item {
    id: root
    required property Flickable view
    parent: view                     // over the row, not inside its moving content
    anchors.fill: parent
    z: 5
    readonly property bool hovered: hover.hovered
    readonly property real endX: view.originX + Math.max(0, view.contentWidth - view.width)
    readonly property bool more: view.contentWidth > view.width + 1
    function clamp(x) { return Math.max(view.originX, Math.min(endX, x)) }
    function go(dir) {                // most of a row's width at a time, gliding
        glide.stop()
        glide.to = clamp(view.contentX + dir * Math.max(120, view.width * 0.8))
        glide.restart()
    }
    NumberAnimation { id: glide; target: root.view; property: "contentX"; duration: 420 * Theme.motion; easing.type: Easing.OutCubic }

    // on the row itself, not this layer: a hover handler on a layer above the tiles takes their hover away
    // (no glow, no hand cursor); on the row it watches alongside them
    HoverHandler { id: hover; parent: root.view }

    Repeater {
        model: [-1, 1]
        Rectangle {
            id: arrow
            required property int modelData
            readonly property bool room: modelData < 0 ? root.view.contentX > root.view.originX + 1
                                                       : root.view.contentX < root.endX - 1
            width: 32; height: 32; radius: 16
            anchors.verticalCenter: parent.verticalCenter
            x: modelData < 0 ? 4 : root.width - width - 4
            color: tap.pressed ? Qt.rgba(0, 0, 0, 0.85) : Qt.rgba(0, 0, 0, 0.7)
            border.color: Qt.rgba(1, 1, 1, arrowHover.hovered ? 0.4 : 0.2)
            visible: opacity > 0.01          // hidden: it takes no clicks at all
            opacity: root.more && room && (hover.hovered || arrowHover.hovered) ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 140 * Theme.motion } }
            scale: tap.pressed ? 0.92 : 1
            Behavior on scale { NumberAnimation { duration: 100 * Theme.motion; easing.type: Easing.OutCubic } }
            Text { anchors.centerIn: parent; anchors.verticalCenterOffset: -1; text: arrow.modelData < 0 ? "‹" : "›"
                color: "#FFFFFF"; font.pixelSize: 22 }
            HoverHandler { id: arrowHover; cursorShape: Qt.PointingHandCursor }
            TapHandler { id: tap; onTapped: root.go(arrow.modelData) }
        }
    }
}
