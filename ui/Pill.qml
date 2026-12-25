import QtQuick

Rectangle {
    id: root
    property string label: ""
    property bool selected: true
    property color accent: Theme.green
    property bool removable: false           // an x of its own after the text: removed()
    property string tip: ""
    signal clicked()
    signal removed()
    readonly property color ink: selected ? (Qt.color(accent).hslLightness > 0.6 ? "#000000" : "#FFFFFF") : Theme.faint

    implicitWidth: caption.implicitWidth + 24 + (removable ? 16 : 0)
    implicitHeight: 28
    radius: height / 2
    color: selected ? accent : Theme.fill
    border.color: selected ? "transparent" : Theme.line
    Behavior on color { ColorAnimation { duration: 150 * Theme.motion } }
    Text {
        id: caption
        anchors { centerIn: parent; horizontalCenterOffset: root.removable ? -8 : 0 }
        text: root.label
        color: root.ink
        font.pixelSize: 12
        font.weight: Font.Bold
    }
    MouseArea {
        anchors.fill: parent
        id: area
        hoverEnabled: root.tip !== ""
        cursorShape: Qt.PointingHandCursor
        onClicked: root.clicked()
    }
    Tip { visible: root.tip !== "" && area.containsMouse && !area.pressed; text: root.tip }
    Rectangle {
        visible: root.removable
        anchors { right: parent.right; rightMargin: 5; verticalCenter: parent.verticalCenter }
        width: 18; height: 18; radius: 9
        color: xArea.pressed ? Qt.alpha(root.ink, 0.38) : xArea.containsMouse ? Qt.alpha(root.ink, 0.24) : "transparent"
        Text { anchors.centerIn: parent; text: "\u00D7"; color: root.ink; font.pixelSize: 14; font.weight: Font.Bold }
        MouseArea { id: xArea; anchors { fill: parent; margins: -4 } hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.removed() }
    }
}
