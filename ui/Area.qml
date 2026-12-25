// A multi-line field of a fixed height that scrolls: the text can be as long as it needs to be.
// resizable: a grip in the bottom-right corner drags its height (the width follows the layout); sizeKey: a setting
// that remembers the height you chose, e.g. Area { resizable: true; sizeKey: "synopsis_box_height" }
// fit: only as tall as its text (up to the height you dragged it to), with room to write while you edit
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: root
    property alias text: field.text
    property alias placeholderText: field.placeholderText
    readonly property bool editing: field.activeFocus     // false again once you click away: save then
    property bool resizable: false
    property bool fit: false
    property real limit: 240                 // fit: the tallest it gets by itself; longer text scrolls
    readonly property real textHeight: field.contentHeight + field.topPadding + field.bottomPadding
    function edit() { field.forceActiveFocus(); field.cursorPosition = field.length }
    Binding { target: root; when: root.fit; property: "Layout.preferredHeight"
        value: Math.min(root.limit, Math.max(root.editing ? root.implicitDefault : 0, root.textHeight)) }
    property string sizeKey: ""
    property real minHeight: 72
    property real maxHeight: 640
    property real implicitDefault: 104       // where a double-click on the grip puts it back
    Component.onCompleted: {
        var h = sizeKey ? parseFloat(Backend.setting(sizeKey)) : NaN
        if (!(resizable && h > 0)) return
        h = Math.max(minHeight, Math.min(maxHeight, h))
        if (fit) limit = h; else Layout.preferredHeight = h
    }
    clip: true
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    // the wheel scrolls the text while the pointer is over the box and the text is longer than it; a box whose text
    // fits leaves the wheel to the page. Its scroll bar always works.
    HoverHandler { id: areaHover; parent: root }
    readonly property bool takesWheel: editing || (areaHover.hovered && root.contentItem.contentHeight > root.height + 1)
    Binding { target: root.contentItem; property: "interactive"; value: root.editing }
    wheelEnabled: root.takesWheel
    SmoothWheel { view: root.contentItem; step: 90; enabled: root.takesWheel }
    background: Rectangle {
        radius: 10
        color: Theme.slate
        border.color: field.activeFocus ? Theme.blue : Theme.line
    }
    TextArea {
        id: field
        color: Theme.text
        placeholderTextColor: Theme.faint
        selectionColor: Theme.blue
        font.pixelSize: 13
        wrapMode: TextEdit.Wrap
        leftPadding: 12
        rightPadding: 16
        topPadding: 10
        bottomPadding: 10
        background: null
    }

    // the grip: three short diagonal lines; drag it up or down
    Item {
        id: grip
        parent: root
        visible: root.resizable && (!root.fit || gripArea.pressed || root.textHeight > root.height + 1 || root.height >= root.limit - 1)
        z: 10
        width: 18; height: 18
        anchors { right: parent.right; bottom: parent.bottom; rightMargin: 2; bottomMargin: 2 }
        Canvas {
            anchors.fill: parent
            opacity: gripArea.containsMouse || gripArea.pressed ? 1 : 0.55
            Behavior on opacity { NumberAnimation { duration: 120 * Theme.motion } }
            onPaint: {
                var c = getContext("2d"); c.reset()
                c.strokeStyle = Theme.muted; c.lineWidth = 1.3; c.lineCap = "round"
                for (var i = 1; i <= 3; i++) { c.beginPath(); c.moveTo(width - 3, height - 3 - i * 4); c.lineTo(width - 3 - i * 4, height - 3); c.stroke() }
            }
        }
        MouseArea {
            id: gripArea
            anchors.fill: parent; anchors.margins: -4
            hoverEnabled: true
            cursorShape: Qt.SizeVerCursor
            preventStealing: true                   // the page must not scroll instead
            property real startY: 0
            property real startH: 0
            onPressed: (m) => { startY = mapToItem(null, m.x, m.y).y; startH = root.height }
            onPositionChanged: (m) => {
                if (!pressed) return
                var h = startH + mapToItem(null, m.x, m.y).y - startY
                h = Math.round(Math.max(root.minHeight, Math.min(root.maxHeight, h)))
                if (root.fit) root.limit = h; else root.Layout.preferredHeight = h
            }
            onReleased: if (root.sizeKey) Backend.setSetting(root.sizeKey, String(root.fit ? root.limit : root.Layout.preferredHeight))
            onDoubleClicked: { if (root.fit) root.limit = 240; else root.Layout.preferredHeight = root.implicitDefault; if (root.sizeKey) Backend.setSetting(root.sizeKey, "") }
        }
        Tip { visible: gripArea.containsMouse && !gripArea.pressed; delay: 600; text: "Drag to resize \u00B7 double-click to reset" }
    }
}
