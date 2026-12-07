// A Search filter's picker: type and it suggests what exists in the library (most used first, with how many titles);
// a click picks a value, its − leaves it out instead, a second click takes either away. Enter picks the top match.
import QtQuick
import QtQuick.Controls

Popup {
    id: root
    property string kind: ""
    property string title: ""
    property var options: []                 // [{value, label, count}]
    property var chosen: []                  // values (as strings) picked
    property var excluded: []                // values left out
    signal toggled(var value, bool out)
    function begin() { find.text = ""; open(); find.forceActiveFocus() }

    readonly property var shown: {
        var q = find.text.trim().toLowerCase(), out = []
        for (var i = 0; i < options.length && out.length < 80; i++) {
            var o = options[i]
            if (q === "" || String(o.label).toLowerCase().indexOf(q) >= 0) out.push(o)
        }
        if (q !== "")                          // names that start with what you typed first
            out.sort(function(a, b) { return (String(b.label).toLowerCase().indexOf(q) === 0) - (String(a.label).toLowerCase().indexOf(q) === 0) })
        return out
    }

    y: parent ? parent.height + 6 : 0
    width: Math.max(parent ? parent.width : 300, 300)
    height: Math.min(420, 56 + list.contentHeight + 12)
    padding: 8
    focus: true
    transformOrigin: Item.Top
    enter: Transition { ParallelAnimation {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 140 * Theme.motion }
        NumberAnimation { property: "scale"; from: 0.96; to: 1; duration: 200 * Theme.motion; easing.type: Easing.OutCubic } } }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 110 * Theme.motion } }
    background: Rectangle { radius: 14; color: Theme.graphite; border.color: "#38FFFFFF" }

    contentItem: Item {
        Field {
            id: find
            anchors { left: parent.left; right: parent.right; top: parent.top }
            implicitHeight: 38
            placeholderText: "Type to find " + root.title.toLowerCase() + "…"
            Keys.onReturnPressed: if (root.shown.length) root.toggled(root.shown[0].value, false)
            Keys.onEnterPressed: if (root.shown.length) root.toggled(root.shown[0].value, false)
            Keys.onEscapePressed: root.close()
        }
        Text {
            anchors { top: find.bottom; topMargin: 16; horizontalCenter: parent.horizontalCenter }
            visible: root.shown.length === 0
            text: root.options.length ? "Nothing in your library matches" : "None in your library yet"
            color: Theme.faint; font.pixelSize: 12
        }
        ListView {
            id: list
            anchors { left: parent.left; right: parent.right; top: find.bottom; bottom: parent.bottom; topMargin: 6 }
            clip: true
            model: root.shown
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: row
                required property var modelData
                readonly property bool on: root.chosen.indexOf(String(modelData.value)) >= 0
                readonly property bool out: root.excluded.indexOf(String(modelData.value)) >= 0
                width: list.width - 8; height: 34; radius: 8
                color: rowHover.hovered ? Qt.rgba(1, 1, 1, 0.09) : "transparent"
                Rectangle {                                    // picked: a tick in a blue box
                    x: 8; anchors.verticalCenter: parent.verticalCenter
                    width: 18; height: 18; radius: 5
                    color: row.on ? Theme.blue : "transparent"
                    border.color: row.on ? Theme.blue : row.out ? "#FF453A" : "#66FFFFFF"
                    Text { anchors.centerIn: parent; text: row.out ? "−" : "✓"; visible: row.on || row.out
                        color: row.out ? "#FF453A" : "#FFFFFF"; font.pixelSize: 11; font.weight: Font.Bold }
                }
                Text {
                    anchors { left: parent.left; leftMargin: 36; right: count.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
                    text: row.modelData.label; elide: Text.ElideRight; font.pixelSize: 13
                    color: row.out ? Theme.muted : Theme.text; font.strikeout: row.out
                }
                Text { id: count; anchors { right: leave.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
                    text: row.modelData.count; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11 }
                HoverHandler { id: rowHover; cursorShape: Qt.PointingHandCursor }
                TapHandler { onTapped: root.toggled(row.modelData.value, false) }
                Rectangle {                                    // −: leave this one out
                    id: leave
                    anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter }
                    width: 24; height: 24; radius: 7
                    color: leaveArea.containsMouse || row.out ? Qt.rgba(1, 0.27, 0.23, 0.22) : "transparent"
                    opacity: rowHover.hovered || row.out ? 1 : 0
                    Behavior on opacity { NumberAnimation { duration: 100 * Theme.motion } }
                    Text { anchors.centerIn: parent; text: "\u2212"; color: "#FF6961"; font.pixelSize: 15; font.weight: Font.Bold }
                    MouseArea { id: leaveArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: root.toggled(row.modelData.value, true) }       // takes the click: the row's own does not run
                    ToolTip.visible: leaveArea.containsMouse; ToolTip.delay: 600; ToolTip.text: "Leave out titles with this"
                }
            }
        }
    }
}
