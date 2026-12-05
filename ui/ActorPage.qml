// An actor's page: full-size photo, details from their site, and every title of theirs in the vault.
// Opens from a face in View More's Cast row. A title opens its View More.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Sheet {
    id: root
    maxWidth: 940
    maxHeight: 820
    title: page.name || ""
    sub: {
        var bits = []
        var src = { tmdb: "TMDB", anilist: "AniList", tpdb: "ThePornDB", r18: "r18.dev", custom: "Added by you" }[page.source] || ""
        if (src) bits.push(src)
        if (loading) bits.push("Looking up details…")
        return bits.join("  ·  ")
    }
    property var page: ({})
    property var info: page.info || {}
    property string photo: ""
    property bool loading: false
    property bool bioOpen: false
    signal openTitle(string key)
    component Caption: Text { color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11; font.letterSpacing: 0.8 }

    function show(id, name, source) {
        page = Backend.actorPage(id, name)
        photo = page.photo || ""
        bioOpen = false
        loading = !page.info || !page.info.fetched
        open(source)
        Backend.loadActor(page.id, page.name, false)
        if (page.info && page.info.fetched) loading = false
    }
    Connections {
        target: Backend
        function onActorReady(id, data) {
            if (id !== root.page.id) return
            root.loading = false
            if (!data.source && !data.facts) return
            root.page = Object.assign({}, root.page, { info: data })     // a new object, so the bindings see it
            if (data.photo) root.photo = data.photo
        }
    }

  ColumnLayout {
    width: parent.width
    spacing: 0
    RowLayout {
        Layout.fillWidth: true
        spacing: 24

        // ---- the photo: full size when the site has one, else the round face, else initials
        ColumnLayout {
            Layout.alignment: Qt.AlignTop
            Layout.preferredWidth: 250
            spacing: 10
            Rectangle {
                Layout.preferredWidth: 250
                Layout.preferredHeight: 375
                radius: 16
                color: Theme.slate
                border.color: Theme.line
                clip: true
                Image {
                    id: big
                    anchors.fill: parent
                    source: root.photo
                    fillMode: Image.PreserveAspectCrop
                    verticalAlignment: Image.AlignTop
                    asynchronous: true; cache: false
                    sourceSize.width: 500
                    opacity: status === Image.Ready ? 1 : 0
                    Behavior on opacity { NumberAnimation { duration: 260 * Theme.motion; easing.type: Easing.OutCubic } }
                }
                Image {                                    // no big photo yet: the round one, large
                    anchors.centerIn: parent
                    width: 150; height: 150
                    visible: big.status !== Image.Ready && (root.page.face || "") !== ""
                    source: root.page.face || ""
                    sourceSize: Qt.size(300, 300); asynchronous: true; cache: false
                }
                Text {
                    anchors.centerIn: parent
                    visible: big.status !== Image.Ready && !(root.page.face)
                    text: (root.page.name || "").split(" ").filter(function(w) { return w.length }).slice(0, 2).map(function(w) { return w[0] }).join("")
                    color: "#66FFFFFF"; font.pixelSize: 64; font.weight: Font.ExtraBold
                }
                Spinner { anchors { right: parent.right; bottom: parent.bottom; margins: 12 } visible: root.loading && big.status !== Image.Ready }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                GlassButton { Layout.fillWidth: true; small: true; label: "Change photo"
                    tip: "Your own picture of them, on every title they are in"
                    onClicked: { var u = Backend.setActorPhoto(root.page.name); if (u !== "") root.page = Object.assign({}, root.page, { face: u }) } }
                GlassButton { small: true; label: "↻"; tip: "Look up their details again"
                    visible: root.page.source !== "custom"
                    onClicked: { root.loading = true; Backend.loadActor(root.page.id, root.page.name, true) } }
            }
        }

        // ---- who they are
        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            spacing: 14

            Flow {                                          // in your vault: counts at a glance
                Layout.fillWidth: true
                spacing: 8
                Repeater {
                    model: root.page.stats || []
                    Rectangle {
                        height: 52; width: statCol.implicitWidth + 28; radius: 12
                        color: Theme.fill; border.color: Theme.line
                        Column {
                            id: statCol
                            anchors.centerIn: parent
                            spacing: 2
                            Text { text: modelData[1]; color: Theme.text; font.pixelSize: 15; font.weight: Font.ExtraBold }
                            Text { text: modelData[0].toUpperCase(); color: Theme.faint; font.pixelSize: 9; font.family: Theme.mono; font.letterSpacing: 0.8 }
                        }
                    }
                }
            }

            GridLayout {                                    // their details
                Layout.fillWidth: true
                visible: (root.info.facts || []).length > 0
                columns: 2
                columnSpacing: 18; rowSpacing: 7
                Repeater {
                    model: (root.info.facts || []).reduce(function(a, f) { return a.concat([[0, f[0]], [1, f[1]]]) }, [])
                    Text {
                        Layout.fillWidth: modelData[0] === 1
                        Layout.alignment: Qt.AlignTop
                        text: modelData[0] === 0 ? modelData[1].toUpperCase() : modelData[1]
                        color: modelData[0] === 0 ? Theme.faint : Theme.text
                        font.pixelSize: modelData[0] === 0 ? 10 : 13
                        font.family: modelData[0] === 0 ? Theme.mono : Qt.application.font.family
                        font.letterSpacing: modelData[0] === 0 ? 0.8 : 0
                        topPadding: modelData[0] === 0 ? 2 : 0
                        wrapMode: Text.Wrap
                    }
                }
            }

            Text {
                Layout.fillWidth: true
                visible: (root.info.aliases || []).length > 0
                text: "Also known as " + (root.info.aliases || []).join(", ")
                color: Theme.faint; font.pixelSize: 12; wrapMode: Text.Wrap
            }

            ColumnLayout {                                  // biography: a few lines, More shows it all
                Layout.fillWidth: true
                visible: (root.info.bio || "") !== ""
                spacing: 4
                Caption { text: "BIOGRAPHY" }
                Text {
                    id: bio
                    Layout.fillWidth: true
                    text: root.info.bio || ""
                    color: "#D9FFFFFF"; font.pixelSize: 13; lineHeight: 1.35; wrapMode: Text.Wrap
                    maximumLineCount: root.bioOpen ? 400 : 6
                    elide: Text.ElideRight
                }
                Text {
                    visible: bio.truncated || root.bioOpen
                    text: root.bioOpen ? "Less" : "More"
                    color: Theme.blue; font.pixelSize: 12; font.weight: Font.DemiBold
                    MouseArea { anchors.fill: parent; anchors.margins: -6; cursorShape: Qt.PointingHandCursor; onClicked: root.bioOpen = !root.bioOpen }
                }
            }

            Text {
                Layout.fillWidth: true
                visible: !root.loading && !(root.info.facts || []).length && !(root.info.bio)
                text: root.page.source === "custom" ? "An actor you added. Their page shows your photo and the titles they are in."
                    : root.page.source === "tpdb" || root.page.source === "tmdb" ? "No details found. Their site may need an API key (Settings › Integrations & APIs)."
                    : "No details found on their site."
                color: Theme.faint; font.pixelSize: 12; wrapMode: Text.Wrap
            }

            Row {                                           // their pages on the web
                spacing: 8
                visible: (root.info.links || []).length > 0
                Repeater {
                    model: root.info.links || []
                    GlassButton { small: true; label: modelData[0] + " ↗"; tip: modelData[1]; onClicked: Qt.openUrlExternally(modelData[1]) }
                }
            }
        }
    }

    // ---- every title of theirs in the vault, newest first
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 10
        Item { implicitHeight: 14 }
        Caption { text: "IN YOUR VAULT" }
        Text { visible: (root.page.titles || []).length === 0; text: "Nothing of theirs here yet."; color: Theme.faint; font.pixelSize: 12 }
        Flow {
            Layout.fillWidth: true
            spacing: 14
            Repeater {
                model: root.page.titles || []
                Column {
                    id: tile
                    width: 124
                    spacing: 6
                    Rectangle {
                        width: 124; height: 186; radius: 10
                        color: Theme.slate; border.color: tileHover.hovered ? Theme.blue : Theme.line
                        clip: true
                        scale: tileTap.pressed ? 0.97 : tileHover.hovered ? 1.03 : 1
                        Behavior on scale { NumberAnimation { duration: 160 * Theme.motion; easing.type: Easing.OutCubic } }
                        Behavior on border.color { ColorAnimation { duration: 140 * Theme.motion } }
                        Image { anchors.fill: parent; source: modelData.poster; fillMode: Image.PreserveAspectCrop
                            asynchronous: true; sourceSize: Qt.size(248, 372); visible: modelData.poster !== "" }
                        Text { anchors.fill: parent; anchors.margins: 10; visible: modelData.poster === ""; text: modelData.title
                            color: "#99FFFFFF"; font.pixelSize: 12; font.weight: Font.Bold; wrapMode: Text.Wrap
                            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                        Rectangle { visible: modelData.done; anchors { right: parent.right; top: parent.top; margins: 6 }
                            width: 20; height: 20; radius: 10; color: Theme.green
                            Text { anchors.centerIn: parent; text: "✓"; color: "#000000"; font.pixelSize: 11; font.weight: Font.Bold } }
                        HoverHandler { id: tileHover; cursorShape: Qt.PointingHandCursor }
                        TapHandler { id: tileTap; onTapped: { root.close(); root.openTitle(modelData.key) } }
                    }
                    Text { width: parent.width; text: modelData.title; color: Theme.text; font.pixelSize: 12; font.weight: Font.DemiBold
                        elide: Text.ElideRight }
                    Text { width: parent.width; text: [modelData.year, modelData.role].filter(function(x) { return x }).join(" · ")
                        color: Theme.faint; font.pixelSize: 11; elide: Text.ElideRight }
                }
            }
        }
    }
  }
}
