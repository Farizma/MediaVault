// A sideways row (cast, Gallery, Continue Watching...) with a plain mouse: drag it with the mouse, or use the ‹ ›
// buttons at its ends (shown while you hover and there is more that way). A click on a tile still opens it: the drag
// takes over only once the mouse has moved. Put one inside the row's ListView, next to its SideWheels:
//   ListView { id: row; orientation: ListView.Horizontal; interactive: false
//              SideWheel { view: row }  SideWheel { view: row; shift: true }  SideArrows { view: row } }
import QtQuick

Item {
    id: root
    required property Flickable view
    parent: view                     // over the row, not inside its moving content
    anchors.fill: parent
    z: 5
    readonly property real endX: view.originX + Math.max(0, view.contentWidth - view.width)
    readonly property bool more: view.contentWidth > view.width + 1
    function clamp(x) { return Math.max(view.originX, Math.min(endX, x)) }
    function go(dir) {                // most of a row's width at a time, gliding
        glide.stop()
        glide.to = clamp(view.contentX + dir * Math.max(120, view.width * 0.8))
        glide.restart()
    }
    NumberAnimation { id: glide; target: root.view; property: "contentX"; duration: 420 * Theme.motion; easing.type: Easing.OutCubic }

    HoverHandler { id: hover }
    DragHandler {
        id: drag
        target: null
        xAxis.enabled: true
        yAxis.enabled: false
        cursorShape: active ? Qt.ClosedHandCursor : Qt.ArrowCursor
        property real startX: 0
        onActiveChanged: if (active) { glide.stop(); startX = root.view.contentX }
        onTranslationChanged: if (active) root.view.contentX = root.clamp(startX - translation.x)
    }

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
            visible: opacity > 0.01
            opacity: root.more && room && (hover.hovered || arrowHover.hovered) && !drag.active ? 1 : 0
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
