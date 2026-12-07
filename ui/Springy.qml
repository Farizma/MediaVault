import QtQuick

// A bubble that springs into place (overshoots a little, settles) and drops away again: set `want`; `inOrder` and
// `outOrder` stagger a group (each step 40 ms), so bubbles arrive one after another and leave in reverse.
// Reduced motion: no spring, no stagger.
GlassButton {
    id: sb
    property bool want: false
    property bool up: false            // where it is headed: true = in place, false = dropped below
    property int inOrder: 0
    property int outOrder: 0
    property real drop: 46
    enabled: up
    opacity: up ? 1 : 0
    transform: Translate { y: sb.up ? 0 : sb.drop
        Behavior on y { enabled: Theme.motion > 0; SpringAnimation { spring: 5; damping: 0.24; epsilon: 0.2 } } }
    Behavior on opacity { NumberAnimation { duration: 160 * Theme.motion } }
    Timer { id: turn; onTriggered: sb.up = sb.want }
    onWantChanged: { turn.interval = (want ? inOrder : outOrder) * 40 * Theme.motion; turn.restart() }
    Component.onCompleted: up = want
}
