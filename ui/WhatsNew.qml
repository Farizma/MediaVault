// What changed: before an update ("What's new in 1.4.9", with Install) and once after one, when Media Vault
// reopens on the new version ("What's New in v1.4.9"). The text is the GitHub release notes for each version.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Sheet {
    id: root
    maxWidth: 680
    maxHeight: Math.min(720, body.implicitHeight + 150)      // short notes: a short window
    property var info: ({})
    readonly property bool preview: info.mode === "preview"
    readonly property var versions: info.versions || []
    signal installAsked()
    z: 38
    title: preview ? "What’s new in v" + (info.version || "") : "What’s New in v" + (info.version || "")
    sub: preview ? (versions.length > 1 ? "Everything since your version, " + info.since + ": " + versions.length + " updates."
                                        : "Here is what the update brings.")
                 : info.mode === "current" ? "The version you have. Release page has every version\u2019s notes."
                 : (versions.length > 1 ? "Media Vault was updated from " + info.since + ". Here is everything that changed."
                                        : "Media Vault was updated. Here is what changed.")

    function show(d, source) { info = d; open(source) }

    ColumnLayout {
        id: body
        width: parent.width
        spacing: 18
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            GlassButton { small: true; label: "Release page ↗"; onClicked: Qt.openUrlExternally(root.info.page) }
            Item { Layout.fillWidth: true }
            GlassButton { small: true; label: root.preview ? "Not now" : "Close"; onClicked: root.close() }
            GlassButton { small: true; primary: true; visible: root.preview; label: "Download & install"
                onClicked: { root.close(); root.installAsked() } }
        }

        Text {
            Layout.fillWidth: true
            visible: (root.info.error || "") !== "" || root.versions.length === 0
            text: root.info.error || "This release has no notes."
            color: Theme.faint; font.pixelSize: 13; wrapMode: Text.Wrap
        }

        Repeater {
            model: root.versions
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 8
                RowLayout {                                    // a heading per version when there are several
                    visible: root.versions.length > 1
                    spacing: 8
                    Rectangle { width: verText.implicitWidth + 16; height: 22; radius: 11
                        color: index === 0 ? Theme.green : Theme.fill; border.color: index === 0 ? "transparent" : Theme.line
                        Text { id: verText; anchors.centerIn: parent; text: "v" + modelData.version
                            color: index === 0 ? "#000000" : Theme.text; font.pixelSize: 11; font.weight: Font.Bold; font.family: Theme.mono } }
                }
                Text {
                    Layout.fillWidth: true
                    text: modelData.notes
                    textFormat: Text.MarkdownText
                    color: "#E6FFFFFF"; linkColor: Theme.blue
                    font.pixelSize: 13; lineHeight: 1.3; wrapMode: Text.Wrap
                    onLinkActivated: (url) => Qt.openUrlExternally(url)
                    HoverHandler { cursorShape: parent.hoveredLink ? Qt.PointingHandCursor : Qt.ArrowCursor }
                }
                Rectangle { Layout.fillWidth: true; Layout.topMargin: 6; height: 1; color: Theme.line; visible: index < root.versions.length - 1 }
            }
        }

    }
}
