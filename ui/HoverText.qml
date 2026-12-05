// Text in a fixed box that shows all of itself on hover. One line (lines: 1) glides sideways like a card title
// (Marquee); longer text ends in "…" and, while hovered, scrolls down through the rest at reading speed, rests at the
// end, and comes back. With reduce motion on, the whole text shows in a tooltip instead.
import QtQuick
import QtQuick.Controls

Item {
    id: root
    property string text: ""
    property color color: Theme.text
    property int pixelSize: 12
    property int weight: Font.Normal
    property int lines: 6                    // how many lines fit when not hovered (1 = one line that glides)
    property bool active: false
    property real speed: 28                  // pixels a second: about a line every 0.6 s
    clip: true

    Marquee {
        visible: root.lines === 1
        width: parent.width
        text: root.text; color: root.color; font.pixelSize: root.pixelSize; font.weight: root.weight
        active: root.active
    }

    // several lines: elided at rest; while hovered the full text, moving up
    Text {
        id: full
        visible: root.lines > 1
        width: parent.width
        text: root.text; color: root.color; font.pixelSize: root.pixelSize; font.weight: root.weight
        wrapMode: Text.Wrap
        readonly property bool reading: root.active && Theme.motion > 0 && overflow > 0
        maximumLineCount: reading ? 1000 : root.lines
        elide: reading ? Text.ElideNone : Text.ElideRight
        readonly property real overflow: Math.max(0, fullHeight.height - root.height)
        Text { id: fullHeight; visible: false; width: full.width; text: full.text; font: full.font; wrapMode: Text.Wrap }
        y: 0
        onReadingChanged: if (!reading) { read.stop(); back.restart() } else { back.stop(); read.restart() }
    }
    SequentialAnimation {
        id: read
        PauseAnimation { duration: 600 }                                      // a moment to start reading at the top
        NumberAnimation { target: full; property: "y"; to: -full.overflow; duration: full.overflow / root.speed * 1000 }
        PauseAnimation { duration: 1500 }
        NumberAnimation { target: full; property: "y"; to: 0; duration: 450; easing.type: Easing.InOutCubic }
        PauseAnimation { duration: 800 }
        onFinished: if (full.reading) read.restart()
    }
    NumberAnimation { id: back; target: full; property: "y"; to: 0; duration: 260; easing.type: Easing.OutCubic }

    ToolTip.visible: root.active && Theme.motion === 0 && (full.overflow > 0 || root.lines === 1)
    ToolTip.text: root.text
    ToolTip.delay: 500
}
