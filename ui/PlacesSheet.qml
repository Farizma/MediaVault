// Where your folders are now: the one window behind restoring a backup, moving to a new computer and moving to a new
// drive. Each library folder with where it was found; a folder that was not found is pointed at by hand, and the
// others are then looked for beside it. Nothing changes until the button is pressed.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Sheet {
    id: root
    property var info: ({})
    property string problem: ""
    readonly property bool restoring: info.kind === "restore"
    readonly property bool busy: info.busy === true
    readonly property var rows: info.folders || []
    readonly property int lost: rows.filter(function(r) { return r.place === "" }).length
    readonly property int moved: rows.filter(function(r) { return r.moved }).length
    readonly property bool short: rows.some(function(r) { return r.moved && r.found < r.total })     // moved, but not all of it is there
    maxWidth: 780
    maxHeight: Math.min(680, 250 + 78 * Math.max(1, rows.length) + (note.visible ? note.implicitHeight + 34 : 0))
    scrolls: false
    title: restoring ? "Restore this backup" : "Where your folders are"
    sub: busy && !rows.length ? "" : restoring
        ? [info.when, info.titles + (info.titles === 1 ? " title" : " titles"), info.pictures + (info.pictures === 1 ? " picture" : " pictures")].filter(function(t) { return t }).join("  \u00B7  ")
        : "Tags, notes, history and artwork follow your videos to the new place."

    Connections {
        target: Backend
        function onPlacesReady(next) {
            if (next.error) { root.problem = next.error; root.info = Object.assign({}, root.info, { busy: false }); return }
            root.problem = ""
            // while it looks again after a pick, the rows stay where they are
            root.info = next.busy && root.isOpen && root.info.kind === next.kind ? Object.assign({}, root.info, { busy: true }) : next
            if (!root.isOpen) root.open(null)
        }
        function onPlacesProblem(text) { root.problem = text; root.info = Object.assign({}, root.info, { busy: false }) }
        function onPlacesDone() { root.close() }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 12

        Rectangle {          // from another computer: what cannot come along
            id: note
            visible: root.restoring && root.info.otherPc === true
            Layout.fillWidth: true
            implicitHeight: noteText.implicitHeight + 22
            radius: 10; color: Theme.slate; border.color: Theme.line
            Text { id: noteText; anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 14 }
                wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: 12
                text: "This backup is from another computer. " + ((root.info.keysLost || []).length > 0
                    ? "Windows locks API keys to the computer they were typed on, so enter yours again in Settings \u203A Privacy & Services. " : "")
                    + "If you unlock with Windows Hello, set it up again here." }
        }
        ListView {
            id: list
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true
            spacing: 8
            boundsBehavior: Flickable.StopAtBounds
            SmoothWheel { view: list; step: 160 }
            ScrollBar.vertical: ScrollBar {}
            model: root.rows
            delegate: Rectangle {
                id: row
                readonly property bool gone: modelData.place === ""
                readonly property bool partly: !gone && modelData.found < modelData.total
                width: ListView.view.width - 10; height: 70; radius: 12
                color: Theme.slate; border.color: gone ? Theme.amber : Theme.line
                RowLayout {
                    anchors { fill: parent; leftMargin: 16; rightMargin: 12 }
                    spacing: 14
                    Rectangle { implicitWidth: 9; implicitHeight: 9; radius: 4.5; color: row.gone || row.partly ? Theme.amber : Theme.green }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 3
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text { Layout.fillWidth: true; text: modelData.tab; color: Theme.text; font.pixelSize: 14; font.weight: Font.DemiBold; elide: Text.ElideRight }
                            Text { color: row.gone || row.partly ? Theme.amber : Theme.muted; font.pixelSize: 12
                                text: row.gone ? "Not found" : modelData.total === 0 ? "Found" : row.partly ? modelData.found + " of " + modelData.total + " videos here"
                                    : modelData.total + (modelData.total === 1 ? " video" : " videos") }
                        }
                        Text { Layout.fillWidth: true; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10; elide: Text.ElideMiddle
                            text: modelData.path + (modelData.moved ? "  \u2192  " + modelData.place : "") }
                    }
                    GlassButton { small: true; label: row.gone ? "Find\u2026" : "Change\u2026"; primary: row.gone; enabled: !root.busy
                        onClicked: Backend.choosePlace(modelData.id) }
                }
            }
        }
        Text {
            Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: 12
            color: root.problem ? Theme.red : Theme.faint
            text: root.problem ? root.problem
                : root.busy ? (root.rows.length ? "Working\u2026" : "Looking for your folders\u2026")
                : root.restoring ? (root.lost > 0 ? "You can restore without the folders that were not found. Their titles stay greyed out until you say where they are. " : "")
                                   + (Backend.needsSetup ? "" : "Your library as it is now is backed up first.")
                : root.short ? "Some videos are not in the new place yet. Copy them first, or their titles leave the library."
                : root.moved > 0 ? "Your library is backed up first. Your video files are not touched."
                : "Copy your videos to the new place first, then point to them here. Delete the old copies last."
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Spinner { running: root.busy; size: 20 }
            Item { Layout.fillWidth: true }
            GlassButton { label: root.restoring || root.moved > 0 ? "Cancel" : "Close"; onClicked: root.close() }
            GlassButton { primary: true; visible: root.restoring || root.moved > 0; enabled: !root.busy && root.info.kind !== undefined; opacity: enabled ? 1 : 0.4
                label: root.restoring ? "Restore and restart" : root.moved === 1 ? "Move 1 folder" : "Move " + root.moved + " folders"
                onClicked: Backend.applyPlaces() }
        }
    }
}
