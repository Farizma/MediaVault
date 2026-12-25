// First-start tour: dims the window, lights up one part at a time and says what it does.
// Skip any time (Esc); replay from Settings › About › Help. Steps whose part is hidden are left out.
import QtQuick
import QtQuick.Layouts

Item {
    id: root
    // [{ target: Item, a function giving one, or null, title, body }]; null = a centred card (welcome).
    // reveal(item) is called first so a part below the fold scrolls into view.
    property var reveal: function(item) {}
    property var steps: []
    property int step: 0
    readonly property var cur: steps.length ? steps[step] : null
    readonly property bool last: step === steps.length - 1
    signal finished()

    visible: shown > 0
    property real shown: 0
    Behavior on shown { NumberAnimation { duration: 220 * Theme.motion; easing.type: Easing.OutCubic } }
    opacity: shown
    z: 1500
    focus: visible

    function start(list) {
        steps = list.filter(function(s) { return !s.target || typeof s.target === "function" || (s.target.visible && s.target.width > 0) })
        step = 0
        shown = 1
        place()
        forceActiveFocus()
    }
    function close() { shown = 0; finished() }
    function go(by) {
        var n = step + by
        if (n < 0) return
        if (n >= steps.length) { close(); return }
        step = n
        place()
    }

    // the lit-up rectangle (window coordinates), padded; centred and empty for a step with no target
    property rect hole: Qt.rect(width / 2, height / 2, 0, 0)
    function place() {
        var t = cur ? cur.target : null
        if (typeof t === "function") t = t()
        if (t) reveal(t)
        Qt.callLater(function() { measure(t) })          // after the page has scrolled
        stepIn.restart()                                  // the text rises in with each step
    }
    function measure(t) {
        if (!t) { hole = Qt.rect(width / 2, height / 2, 0, 0); return }
        var p = t.mapToItem(root, 0, 0), pad = 8
        hole = Qt.rect(Math.max(4, p.x - pad), Math.max(4, p.y - pad),
                       Math.min(width - 8, t.width + pad * 2), Math.min(height - 8, t.height + pad * 2))
    }
    onWidthChanged: if (visible) place()
    onHeightChanged: if (visible) place()

    property real hx: hole.x
    property real hy: hole.y
    property real hw: hole.width
    property real hh: hole.height
    Behavior on hx { NumberAnimation { duration: 320 * Theme.motion; easing.type: Easing.OutCubic } }
    Behavior on hy { NumberAnimation { duration: 320 * Theme.motion; easing.type: Easing.OutCubic } }
    Behavior on hw { NumberAnimation { duration: 320 * Theme.motion; easing.type: Easing.OutCubic } }
    Behavior on hh { NumberAnimation { duration: 320 * Theme.motion; easing.type: Easing.OutCubic } }

    // the dim: four panels around the hole, so the lit part shows at full brightness
    readonly property color dim: "#B8000000"
    Rectangle { color: root.dim; x: 0; y: 0; width: root.width; height: root.hy }
    Rectangle { color: root.dim; x: 0; y: root.hy + root.hh; width: root.width; height: root.height - y }
    Rectangle { color: root.dim; x: 0; y: root.hy; width: root.hx; height: root.hh }
    Rectangle { color: root.dim; x: root.hx + root.hw; y: root.hy; width: root.width - x; height: root.hh }
    Rectangle {                                            // a soft ring around the lit part
        visible: root.hw > 0
        x: root.hx; y: root.hy; width: root.hw; height: root.hh
        radius: 12; color: "transparent"; border.color: "#73FFFFFF"; border.width: 1.5
    }
    MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.AllButtons; onWheel: (w) => w.accepted = true }   // the tour has the window

    Keys.onEscapePressed: close()
    Keys.onRightPressed: go(1)
    Keys.onReturnPressed: go(1)
    Keys.onEnterPressed: go(1)
    Keys.onSpacePressed: go(1)
    Keys.onLeftPressed: go(-1)

    // the callout: under the lit part if it fits, otherwise above it; centred when there is no target
    Rectangle {
        id: card
        width: 360
        height: col.implicitHeight + 36
        radius: 16
        color: "#F51C1C1E"
        border.color: "#2EFFFFFF"
        property real rise: 0
        readonly property bool centred: root.hole.width === 0
        SequentialAnimation {
            id: stepIn
            PropertyAction { target: col; property: "opacity"; value: 0 }
            PropertyAction { target: card; property: "rise"; value: 6 }
            PauseAnimation { duration: 120 * Theme.motion }
            ParallelAnimation {
                NumberAnimation { target: col; property: "opacity"; to: 1; duration: 200 * Theme.motion; easing.type: Easing.OutCubic }
                NumberAnimation { target: card; property: "rise"; to: 0; duration: 240 * Theme.motion; easing.type: Easing.OutCubic }
            }
        }
        readonly property bool below: root.hole.y + root.hole.height + 16 + height < root.height - 12
        x: centred ? (root.width - width) / 2
                   : Math.max(16, Math.min(root.width - width - 16, root.hole.x + root.hole.width / 2 - width / 2))
        y: (centred ? (root.height - height) / 2
                    : below ? root.hole.y + root.hole.height + 16 : Math.max(16, root.hole.y - height - 16)) + rise
        Behavior on x { enabled: root.shown === 1; NumberAnimation { duration: 320 * Theme.motion; easing.type: Easing.OutCubic } }
        Behavior on y { enabled: root.shown === 1; NumberAnimation { duration: 320 * Theme.motion; easing.type: Easing.OutCubic } }

        ColumnLayout {
            id: col
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 18 }
            spacing: 8
            Text {
                text: (root.step + 1) + " OF " + root.steps.length
                color: Theme.blue; font.pixelSize: 10; font.weight: Font.Bold; font.letterSpacing: 1.2
            }
            Text {
                Layout.fillWidth: true
                text: root.cur ? root.cur.title : ""
                color: "#FFFFFF"; font.pixelSize: 17; font.weight: Font.ExtraBold; font.letterSpacing: -0.3; wrapMode: Text.Wrap
            }
            Text {
                Layout.fillWidth: true
                text: root.cur ? root.cur.body : ""
                color: "#D9FFFFFF"; font.pixelSize: 13; lineHeight: 1.3; wrapMode: Text.Wrap
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 8
                spacing: 8
                Text {
                    visible: !root.last
                    text: "Skip tour"
                    color: skipArea.containsMouse ? "#FFFFFF" : "#99FFFFFF"; font.pixelSize: 12; font.weight: Font.DemiBold
                    MouseArea { id: skipArea; anchors.fill: parent; anchors.margins: -6; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.close() }
                }
                Row {                                      // where you are: one dot per step
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignVCenter
                    leftPadding: 10
                    spacing: 5
                    Repeater {
                        model: root.steps.length
                        Rectangle { width: index === root.step ? 14 : 5; height: 5; radius: 2.5
                            color: index === root.step ? "#FFFFFF" : "#40FFFFFF"
                            Behavior on width { NumberAnimation { duration: 200 * Theme.motion; easing.type: Easing.OutCubic } } }
                    }
                }
                GlassButton { small: true; label: "Back"; visible: root.step > 0; onClicked: root.go(-1) }
                GlassButton { small: true; primary: true; label: root.last ? "Done" : root.step === 0 ? "Show me" : "Next"; onClicked: root.go(1) }
            }
        }
    }
}
