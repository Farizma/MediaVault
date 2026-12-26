// Settings sheet, laid out like the web app's: section list on the left, one section at a time on the right.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property var folders: []
    property var backups: []
    property string lastBackup: ""
    property var themes: []
    property var hw: ({})
    property string coreSetting: "auto"
    property string levelSetting: "auto"
    property color customAccent: "#30D158"
    property color customHighlight: "#0A84FF"
    property var customColours: []                // the Custom theme: every colour, [{key, name, role, value}]
    property var customMap: ({})                  // key -> colour (what the wheel is changing, live)
    property string editing: "custom_accent"     // which custom colour the wheel is changing
    function customValue(k) { return customMap[k] || "#808080" }
    function reloadCustom() {
        var c = Backend.themes().filter(function(t) { return t.id === "custom" })[0]
        if (!c) return
        customColours = c.colours || []
        var m = {}; customColours.forEach(function(x) { m[x.key] = x.value }); customMap = m
        customAccent = c.accent; customHighlight = c.highlight
    }
    property int section: 0                  // the category on the left
    property int tab: 0                      // the tab inside it
    property real shown: 0                   // 0..1: the sheet materialises (scale + fade), and dematerialises faster
    // name, icon tint, icon (fixed system colours, like macOS, so they read the same in every theme), what is in it,
    // and its tabs: [label, the page it shows (sectionName)]
    readonly property var sections: [
        ["Library", "#0A84FF", "folders", "Folders, status, backups", [["Folders", "Library"], ["Status", "Library Status"], ["Backup & Move", "Backups"]]],
        ["Appearance", "#AF52DE", "appearance", "Themes, View More", [["Theme", "Appearance"], ["View More", "View More"]]],
        ["Playback", "#FF3B30", "playback", "Video, controls, streaming", [["Video", "Playback"], ["Controls", "Controls"], ["Streaming", "Streaming"]]],
        ["Privacy & Services", "#34C759", "privacy", "Lock, integrations", [["Lock", "Privacy"], ["Integrations", "Integrations & APIs"]]],
        ["About", "#FF9500", "components", "Updates, help, advanced", [["Updates", "About & Updates"], ["Help", "Help"], ["Advanced", "Advanced"]]]]
    readonly property var tabs: sections[section][4]
    readonly property string sectionName: tabs[Math.min(tab, tabs.length - 1)][1]
    function go(i) { if (section !== i) { tab = 0; section = i } }
    // a row under Updates that something can be done with: a newer version, or a part that is not installed
    function canAct(c) { return ["update", "missing", "optional"].indexOf(c.status) >= 0 && c.kind !== "bundled" && c.kind !== "system" }
    readonly property int waiting: comps.slice(1).filter(canAct).length
    property bool compsOpen: Backend.setting("components_open") === "1"
    property bool hideOk: Backend.setting("components_hide_ok") === "1"
    property var channels: Backend.updateChannels()
    property bool developer: Backend.setting("developer_mode") === "1"
    signal configureFolder(int id, var source)      // the dashboard opens the folder's Configure window
    signal openTagManager(var source)
    signal tourAsked()                                // Help › Take the tour again
    property var whatsNewFrom: null                    // the button the update preview grows out of
    function installApp() {                           // the What's new window's Download & install
        if (appInfo.installed) Backend.installAppUpdate(appRow.setup || "", appRow.setup ? appRow.setup.split("/").pop() : "")
        else Backend.openLink(appRow.page || appInfo.page)
    }
    property string discordDetail: Backend.setting("discord_detail") || "title"
    property string discordState: Backend.discordStatus()
    property string discordPaused: Backend.setting("discord_paused") || "show"
    property var discordPreview: Backend.discordPreview(Backend.setting("discord_details"), Backend.setting("discord_state"), discordPaused)
    property var discordHidden: Backend.discordPrivacy()
    property var report: ({})
    property var comps: []
    property bool checking: false
    property real downloading: -1           // 0..1 while the new MediaVault installer downloads
    readonly property var appInfo: Backend.appInfo()
    readonly property var appRow: comps.length ? comps[0] : ({})
    property var castLibs: ({})
    property var lock: ({})                  // Privacy: what sign-ins are set up (never a secret)
    property var castDevices: []
    property bool searching: false
    readonly property var remote: Backend.remoteInfo || ({})
    readonly property var ts: remote.tailscale || ({})
    property bool ffmpegBusy: false
    // Library Status runs only when you ask: on a big library with many gaps it takes a while
    property bool healthBusy: false
    property bool healthChecked: false
    function refreshHealth() { if (!healthBusy) { healthBusy = true; Backend.checkHealth() } }
    function dropIssue(kind, key) {           // ignored: gone from the list at once, without checking everything again
        var list = ({ duplicate: "duplicates", missing_episode: "episodes", missing_art: "artwork" })[kind]
        var r = Object.assign({}, report)
        r[list] = (r[list] || []).filter(function(x) { return x.key !== key })
        r[list + "Total"] = Math.max(0, (r[list + "Total"] || 1) - 1)
        report = r
    }
    onSectionNameChanged: {
        if (sectionName === "Streaming") { castLibs = Backend.castSupport(); castDevices = Backend.devices(); Backend.refreshRemote() }
        if (sectionName === "Privacy") lock = Backend.lockInfo()
        if (sectionName === "About & Updates") { comps = Backend.components(); checking = true; Backend.checkComponents() }
    }
    Connections {
        target: Backend
        function onBackupsChanged() { root.backups = Backend.backups(); root.lastBackup = Backend.lastBackup() }
        function onDevicesFound(list) { root.castDevices = list; root.searching = false }
        function onComponentsChecked(list) { root.comps = list; root.checking = false; if (root.sectionName === "Streaming") { root.ffmpegBusy = false; Backend.refreshRemote() } }
        function onAppUpdateProgress(p) { root.downloading = p }
        function onStreamChanged() { root.castLibs = Backend.castSupport() }
        function onHealthReady(r) { root.report = r; root.healthBusy = false; root.healthChecked = true }
        function onLibraryChanged() { if (root.visible && root.sectionName === "Library") root.folders = Backend.directories() }
    }
    readonly property var levelNames: ["Standard", "High Quality", "AI Ultra"]
    signal themeChosen(string id)            // the dashboard cross-fades the whole window into the new colours
    visible: false
    focus: visible
    z: 20
    Keys.onEscapePressed: close()
    // a remapped Back key (Settings > Playback > Controls), or a controller's Back button, closes it too
    Keys.onPressed: (e) => { if (Backend.keyAction(e.key, e.modifiers) === "back") { close(); e.accepted = true } }

    // the sheet grows out of the button that opened it, and shrinks back into it
    property real originX: width / 2
    property real originY: height / 2
    function open(source) {
        if (source) { var p = source.mapToItem(root, source.width / 2, source.height / 2); originX = p.x; originY = p.y }
        folders = Backend.directories()
        backups = Backend.backups()
        lastBackup = Backend.lastBackup()
        themes = Backend.themes()
        var c = themes.filter(function(t) { return t.id === "custom" })[0]
        if (c) { customAccent = c.accent; customHighlight = c.highlight }
        reloadCustom()
        hw = Backend.hardware()
        coreSetting = Backend.setting("core") || "auto"
        levelSetting = Backend.setting("upscale_level") || "auto"
        visible = true
        forceActiveFocus()
        hide.stop(); show.restart()
    }
    function close() { if (visible && !hide.running) { show.stop(); hide.restart() } }
    function set(key, value) { Backend.setSetting(key, value); if (key === "core") coreSetting = value; else levelSetting = value }
    NumberAnimation { id: show; target: root; property: "shown"; to: 1; duration: 380 * Theme.motion; easing.type: Easing.OutQuint }
    NumberAnimation { id: hide; target: root; property: "shown"; to: 0; duration: 260 * Theme.motion; easing.type: Easing.InOutCubic
        onFinished: { root.visible = false; Backend.reload() } }

    component Heading: ColumnLayout {
        property string title
        property string sub
        Layout.fillWidth: true
        spacing: 4
        Text { text: parent.title; color: Theme.text; font.pixelSize: 18; font.weight: Font.Bold; font.letterSpacing: -0.3 }
        Text { visible: parent.sub !== ""; text: parent.sub; color: Theme.faint; font.pixelSize: 12; wrapMode: Text.Wrap; Layout.fillWidth: true }
    }
    component Caption: Text { color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11; Layout.topMargin: 6; Layout.fillWidth: true; wrapMode: Text.Wrap }

    Rectangle { anchors.fill: parent; color: Theme.scrim; opacity: root.shown }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onClicked: (m) => { if (m.button === Qt.LeftButton) root.close() }; onWheel: (w) => w.accepted = true }

    Rectangle {
        id: sheet
        anchors.centerIn: parent
        // grows with the window; on a big one, its text and controls grow too (laid out for window / zoom, drawn zoomed)
        readonly property real zoom: Math.max(1, Math.min(1.6, Math.min(root.width / 1600, root.height / 1000)))
        width: Math.min(root.width / zoom - 48, Math.max(980, Math.min(1500, root.width / zoom * 0.7)))
        height: Math.min(root.height / zoom - 48, Math.max(680, Math.min(1100, root.height / zoom * 0.82)))
        radius: 16
        color: Theme.graphite
        border.color: Theme.line
        clip: true
        opacity: Math.min(1, root.shown * 1.5)
        transform: [Scale { origin.x: sheet.width / 2; origin.y: sheet.height / 2; xScale: sheet.zoom; yScale: sheet.zoom },
                    Scale { origin.x: root.originX - sheet.x; origin.y: root.originY - sheet.y; xScale: 0.06 + 0.94 * root.shown; yScale: xScale }]
        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }

        // ---- section list
        Rectangle {
            id: nav
            width: sheet.width < 900 ? 236 : 276
            height: parent.height
            color: "#66000000"
            radius: sheet.radius
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.line }
            ColumnLayout {
                anchors { fill: parent; margins: 18 }
                spacing: 6
                Row {
                    Layout.bottomMargin: 16
                    spacing: 10
                    Rectangle { width: 44; height: 44; radius: 13; color: Theme.fillHover; border.color: Theme.lineStrong
                        HudIcon { anchors.centerIn: parent; width: 26; height: 26; kind: "gear"; color: Theme.green } }
                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        Text { text: "Vault Settings"; color: Theme.text; font.pixelSize: 17; font.weight: Font.ExtraBold }
                        Text { text: "Changes save as you go"; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11 }
                    }
                }
                Repeater {
                    model: root.sections
                    Rectangle {
                        readonly property bool on: root.section === index
                        Layout.fillWidth: true; implicitHeight: 60; radius: 14
                        color: on ? Qt.rgba(1, 1, 1, 0.15) : (navArea.containsMouse ? Theme.fill : "transparent")
                        border.color: on ? Theme.line : "transparent"
                        Row {
                            anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                            spacing: 13
                            SettingsIcon { width: 38; tint: modelData[1]; kind: modelData[2]; anchors.verticalCenter: parent.verticalCenter }
                            Column {
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 1
                                Text { text: modelData[0]; color: on ? Theme.text : Theme.soft; font.pixelSize: 15; font.weight: Font.DemiBold }
                                Text { text: modelData[3]; color: Theme.faint; font.pixelSize: 11 }
                            }
                        }
                        Badge { count: modelData[0] === "About" ? Backend.updateCount : 0
                            anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter } }
                        MouseArea { id: navArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.go(index) }
                    }
                }
                Item { Layout.fillHeight: true }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
                Text { Layout.fillWidth: true; text: "PLAYBACK  " + Backend.deviceInfo; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10; wrapMode: Text.Wrap; lineHeight: 1.3 }
            }
        }

        // ---- the category's tabs: stay put while the page under them scrolls
        Rectangle {
            id: tabBar
            anchors { left: nav.right; leftMargin: 28; top: parent.top; topMargin: 15 }
            width: tabRow.width + 6; height: 38; radius: 12
            color: Theme.fill; border.color: Theme.line
            Rectangle {              // the pill glides to the tab you pick
                readonly property Item at: { tabRow.width; return tabRep.count > root.tab ? tabRep.itemAt(root.tab) : null }
                x: at ? 3 + at.x : 3; y: 3; width: at ? at.width : 0; height: 32; radius: 9
                color: Qt.rgba(1, 1, 1, 0.16)
                Behavior on x { NumberAnimation { duration: 220 * Theme.motion; easing.type: Easing.OutCubic } }
                Behavior on width { NumberAnimation { duration: 220 * Theme.motion; easing.type: Easing.OutCubic } }
            }
            Row {
                id: tabRow
                x: 3; y: 3
                Repeater {
                    id: tabRep
                    model: root.tabs
                    Item {
                        width: tabLabel.implicitWidth + 34; height: 32
                        Text { id: tabLabel; anchors.centerIn: parent; text: modelData[0]; font.pixelSize: 13; font.weight: Font.DemiBold
                            color: root.tab === index || tabArea.containsMouse ? Theme.text : Theme.muted }
                        MouseArea { id: tabArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onPressed: root.tab = index }
                    }
                }
            }
        }

        // ---- section body
        Flickable {
            id: flick
            SmoothWheel { view: flick; step: 160 }
            anchors { left: nav.right; right: parent.right; top: tabBar.bottom; bottom: parent.bottom; leftMargin: 28; rightMargin: 16; topMargin: 20; bottomMargin: 24 }
            contentHeight: body.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            onVisibleChanged: contentY = 0
            Connections { target: root; function onSectionNameChanged() { flick.contentY = 0; swap.restart() } }
            ParallelAnimation {     // a new section slides up a touch and fades in, like a macOS settings pane
                id: swap
                NumberAnimation { target: body; property: "opacity"; from: 0; to: 1; duration: 220 * Theme.motion; easing.type: Easing.OutCubic }
                NumberAnimation { target: bodyShift; property: "y"; from: 10; to: 0; duration: 260 * Theme.motion; easing.type: Easing.OutCubic }
            }
            ColumnLayout {
                id: body
                transform: Translate { id: bodyShift }
                width: flick.width - 14
                spacing: 12

                // Appearance
                ColumnLayout {
                    visible: root.sectionName === "Appearance"
                    Layout.fillWidth: true
                    spacing: 12
                    Heading { title: "Appearance"; sub: "Dark colourways for your shelf. They apply right away."; Layout.rightMargin: 48 }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: body.width > 560 ? 2 : 1
                        rowSpacing: 10; columnSpacing: 10
                        Repeater {
                            model: root.themes
                            Rectangle {
                                readonly property bool on: modelData.id === Theme.theme
                                Layout.fillWidth: true
                                implicitHeight: 76
                                radius: 12
                                color: on ? Qt.rgba(1, 1, 1, 0.08) : (themeArea.containsMouse ? Theme.fill : "#66000000")
                                border.color: on ? "#66FFFFFF" : Theme.line
                                border.width: on ? 1.5 : 1
                                scale: themeArea.pressed ? 0.98 : 1
                                Behavior on scale { NumberAnimation { duration: 120 * Theme.motion } }
                                Row {          // swatches: page, accent, highlight
                                    id: swatches
                                    anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter }
                                    spacing: -7
                                    Repeater {
                                        model: modelData.id === "custom" ? [modelData.page, root.customAccent, root.customHighlight]
                                                                         : [modelData.page, modelData.accent, modelData.highlight]
                                        Rectangle { width: 24; height: 24; radius: 12; color: modelData; border.color: "#40FFFFFF"; border.width: 1.5 }
                                    }
                                }
                                Column {
                                    anchors { left: swatches.right; leftMargin: 14; right: parent.right; rightMargin: 34; verticalCenter: parent.verticalCenter }
                                    spacing: 3
                                    Text { width: parent.width; text: modelData.name; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.Bold; elide: Text.ElideRight }
                                    Text { width: parent.width; text: modelData.tagline; color: Theme.faint; font.pixelSize: 11; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight }
                                }
                                Rectangle {
                                    visible: parent.on
                                    anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                                    width: 20; height: 20; radius: 10; color: modelData.accent
                                    Text { anchors.centerIn: parent; text: "\u2713"; color: Qt.color(modelData.accent).hslLightness > 0.6 ? "#000000" : "#FFFFFF"; font.pixelSize: 11; font.weight: Font.Bold }
                                }
                                MouseArea { id: themeArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: if (!parent.on) root.themeChosen(modelData.id) }
                            }
                        }
                    }
                
                    Toggle {
                        Layout.fillWidth: true
                        Layout.topMargin: 6
                        text: "Animated colours"
                        hint: "The page softly takes on the colours of the poster or featured title you are looking at."
                        checked: Backend.setting("animated_theme") !== "0"
                        onToggled: Backend.setSetting("animated_theme", checked ? "1" : "0")
                    }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Preview videos on hover"
                        hint: "Rest the pointer on a card and a short, silent clip plays inside the poster."
                        checked: Backend.setting("hover_preview") !== "0"
                        onToggled: Backend.setSetting("hover_preview", checked ? "1" : "0")
                    }
                    // Custom theme: pick its two colours on a wheel. Picking switches to Custom right away.
                    Caption { text: "CUSTOM COLOURS" }
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: customRow.implicitHeight + 28
                        radius: 12; color: Theme.slate; border.color: Theme.line
                        RowLayout {
                            id: customRow
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 }
                            spacing: 20
                            ColorWheel {
                                id: wheel
                                Layout.preferredWidth: 180
                                Layout.alignment: Qt.AlignTop
                                color: root.customValue(root.editing)
                                onPicked: (c) => {
                                    var m = Object.assign({}, root.customMap); m[root.editing] = c.toString().toUpperCase(); root.customMap = m
                                    if (root.editing === "custom_accent") root.customAccent = c
                                    if (root.editing === "custom_highlight") root.customHighlight = c
                                    commitColour.restart()
                                }
                                Timer {          // the whole UI recolours, so at most ~12 times a second while dragging
                                    id: commitColour
                                    interval: 80
                                    onTriggered: Backend.setSetting(root.editing, root.customValue(root.editing))
                                }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.alignment: Qt.AlignTop
                                spacing: 8
                                // every colour of the theme: tap one, then drag on the wheel
                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: customRow.width > 760 ? 3 : 2
                                    rowSpacing: 6; columnSpacing: 6
                                    Repeater {
                                        model: root.customColours
                                        Rectangle {
                                            readonly property bool on: root.editing === modelData.key
                                            readonly property color swatch: root.customValue(modelData.key)
                                            Layout.fillWidth: true
                                            Layout.preferredWidth: 1
                                            implicitHeight: 48
                                            radius: 10
                                            color: on ? Qt.rgba(1, 1, 1, 0.08) : "transparent"
                                            border.color: on ? "#66FFFFFF" : Theme.line
                                            Rectangle { id: chip; x: 10; anchors.verticalCenter: parent.verticalCenter; width: 24; height: 24; radius: 12; color: parent.swatch; border.color: "#40FFFFFF" }
                                            Column {
                                                anchors { left: chip.right; leftMargin: 10; right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                                                spacing: 1
                                                Text { width: parent.width; text: modelData.name + "  " + parent.parent.swatch.toString().toUpperCase(); color: Theme.text; font.pixelSize: 12; font.weight: Font.Bold; elide: Text.ElideRight }
                                                Text { width: parent.width; text: modelData.role; color: Theme.faint; font.pixelSize: 10; elide: Text.ElideRight }
                                            }
                                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.editing = modelData.key }
                                        }
                                    }
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                                        text: "Choose a colour, then drag on the wheel; the slider sets brightness. Picking one switches to the Custom theme." }
                                    GlassButton { small: true; label: "Reset colours"
                                        onClicked: { root.customColours.forEach(function(c) { Backend.setSetting(c.key, "") }); root.reloadCustom() } }
                                }
                            }
                        }
                    }
                }

                // Appearance: order of the sections in View More
                ColumnLayout {
                    visible: root.sectionName === "View More"
                    Layout.fillWidth: true
                    Layout.topMargin: 10
                    spacing: 8
                    RowLayout {
                        Layout.fillWidth: true
                        Caption { text: "VIEW MORE LAYOUT"; Layout.fillWidth: true }
                        GlassButton { small: true; label: "Reset"; onClicked: { Backend.setSetting("detail_order", ""); layoutModel.load() } }
                    }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                        text: "The order of the sections beside the box: drag a row to move it. Sections that do not apply to a title (actors for a home video, say) are skipped." }
                    ListModel {
                        id: layoutModel
                        function load() { clear(); Backend.detailSections().forEach(function(x) { append(x) }) }
                        function save() { var ids = []; for (var i = 0; i < count; i++) ids.push(get(i).id); Backend.setSetting("detail_order", ids.join(",")) }
                        Component.onCompleted: load()
                    }
                    ListView {
                        id: layoutList
                        Layout.fillWidth: true
                        Layout.preferredHeight: layoutModel.count * 44
                        interactive: false
                        model: layoutModel
                        spacing: 4
                        // rows glide to their new places
                        move: Transition { NumberAnimation { properties: "y"; duration: 240 * Theme.motion; easing.type: Easing.OutCubic } }
                        moveDisplaced: Transition { NumberAnimation { properties: "y"; duration: 240 * Theme.motion; easing.type: Easing.OutCubic } }
                        // drag a row anywhere to move it; the others glide out of the way (arrows still work)
                        delegate: Item {
                            id: rowWrap
                            width: layoutList.width; height: 40
                            z: rowDrag.drag ? 10 : 0
                            Rectangle {
                                id: rowCard
                                width: parent.width; height: 40; radius: 10
                                // while dragged it follows the pointer, wherever the list has moved its slot to
                                y: rowDrag.drag ? rowDrag.pointerY - rowDrag.grabY - rowWrap.y : 0
                                color: rowDrag.drag ? Theme.fillHover : Theme.slate
                                border.color: rowDrag.drag ? Theme.blue : Theme.line
                                scale: rowDrag.drag ? 1.02 : 1
                                Behavior on scale { NumberAnimation { duration: 120 * Theme.motion } }
                                Text { x: 14; anchors.verticalCenter: parent.verticalCenter; text: "\u2261"; color: Theme.faint; font.pixelSize: 16 }
                                Text { x: 34; anchors.verticalCenter: parent.verticalCenter; text: (index + 1) + "."; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11 }
                                Text { x: 60; anchors.verticalCenter: parent.verticalCenter; text: model.label; color: Theme.text; font.pixelSize: 13; font.weight: Font.Medium }
                                MouseArea {
                                    id: rowDrag
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    preventStealing: true
                                    cursorShape: drag ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                                    property bool drag: false
                                    property real grabY: 0
                                    property real pointerY: 0
                                    onPressed: (m) => { var p = mapToItem(layoutList, m.x, m.y); grabY = p.y - rowWrap.y; pointerY = p.y; drag = true }
                                    onPositionChanged: (m) => {
                                        if (!drag) return
                                        pointerY = mapToItem(layoutList, m.x, m.y).y
                                        var to = Math.max(0, Math.min(layoutModel.count - 1, Math.round((pointerY - grabY) / (40 + layoutList.spacing))))
                                        if (to !== index) layoutModel.move(index, to, 1)
                                    }
                                    onReleased: { if (drag) { drag = false; layoutModel.save() } }
                                    onCanceled: { drag = false; layoutModel.save() }
                                }
                                Tip { visible: rowDrag.containsMouse && !rowDrag.drag; delay: 700; text: "Drag to reorder" }
                                Row {
                                    anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                                    spacing: 4
                                    GlassButton { small: true; label: "\u2191"; implicitWidth: 32; enabled: index > 0; opacity: enabled ? 1 : 0.3
                                        tip: "Move up"; onClicked: { layoutModel.move(index, index - 1, 1); layoutModel.save() } }
                                    GlassButton { small: true; label: "\u2193"; implicitWidth: 32; enabled: index < layoutModel.count - 1; opacity: enabled ? 1 : 0.3
                                        tip: "Move down"; onClicked: { layoutModel.move(index, index + 1, 1); layoutModel.save() } }
                                }
                            }
                        }
                    }
                }

                // Playback
                ColumnLayout {
                    visible: root.sectionName === "Playback"
                    Layout.fillWidth: true
                    spacing: 12
                    Heading { title: "Playback"; sub: "MediaVault looks at this PC and picks the video engine and upscaling for you. Override either one if you like."; Layout.rightMargin: 48 }
                    Rectangle {        // what was detected
                        Layout.fillWidth: true
                        implicitHeight: specs.implicitHeight + 28
                        radius: 12; color: Theme.slate; border.color: Theme.line
                        ColumnLayout {
                            id: specs
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 }
                            spacing: 4
                            Text { text: "THIS PC"; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10 }
                            Repeater { model: root.hw.gpus || []
                                Text { Layout.fillWidth: true; text: modelData; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.DemiBold; elide: Text.ElideRight } }
                            Text { text: (root.hw.ram || 0).toFixed(0) + " GB RAM  \u00B7  " + (root.hw.cores || 0) + " CPU threads"; color: "#B3FFFFFF"; font.family: Theme.mono; font.pixelSize: 11 }
                            Text { Layout.fillWidth: true; Layout.topMargin: 4; wrapMode: Text.Wrap; color: Theme.green; font.pixelSize: 12; font.weight: Font.DemiBold
                                text: "Recommended: " + (root.hw.core || "").toUpperCase() + " engine \u00B7 " + (root.levelNames[(root.hw.level || 1) - 1]) }
                            Text { Layout.fillWidth: true; text: root.hw.why || ""; color: Theme.faint; font.pixelSize: 11; wrapMode: Text.Wrap }
                        }
                    }
                    Caption { text: "VIDEO ENGINE" }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 8
                        Repeater {
                            model: [["auto", "Auto (" + (root.hw.core || "").toUpperCase() + ")"], ["mpv", "MPV"], ["vlc", "VLC"]]
                            Pill { label: modelData[1]; selected: root.coreSetting === modelData[0]; accent: Theme.blue; onClicked: root.set("core", modelData[0]) }
                        }
                    }
                    Caption { text: "UPSCALING" }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 8
                        Repeater {
                            model: [["auto", "Auto (" + root.levelNames[(root.hw.level || 1) - 1] + ")"], ["1", "1. Standard"], ["2", "2. High Quality"], ["3", "3. AI Ultra"]]
                            Pill { label: modelData[1]; selected: root.levelSetting === modelData[0]; accent: Theme.blue; onClicked: root.set("upscale_level", modelData[0]) }
                        }
                    }
                    Text {             // say plainly when an override cannot do what it says
                        Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.amber; font.pixelSize: 12
                        readonly property string core: root.coreSetting === "auto" ? (root.hw.core || "") : root.coreSetting
                        readonly property int level: root.levelSetting === "auto" ? (root.hw.level || 1) : parseInt(root.levelSetting)
                        visible: text !== ""
                        text: core === "vlc" && level > 1 ? "Upscaling levels need the MPV engine; VLC plays at Standard."
                            : level === 3 && !root.hw.rtx ? "AI Ultra needs an NVIDIA RTX GPU; this PC will play at High Quality." : ""
                    }
                    Caption { text: "GRAPHICS" }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Use the high-performance GPU"
                        hint: "On a laptop with two GPUs, draws MediaVault on the fast one (NVIDIA / AMD) instead of the built-in one, so scrolling and animations stay smooth. The interface always draws on the GPU (Direct3D 11); videos already use the fast GPU. Applies next launch; also shown in Windows Settings \u203A Display \u203A Graphics."
                        checked: Backend.setting("gpu_high_performance") !== "0"
                        onToggled: Backend.setSetting("gpu_high_performance", checked ? "1" : "0")
                    }
                    Caption { text: "SOUND AND MOTION" }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Reduce loud sounds by default"
                        hint: "Night mode: evens out explosions and whispers."
                        checked: Backend.setting("night_mode") === "1"
                        onToggled: Backend.setSetting("night_mode", checked ? "1" : "0")
                    }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Frosted Glass player controls"
                        hint: "Frosted glass title bar, controls and volume. Off: the classic dark controls."
                        checked: Backend.setting("hud_style") !== "classic"
                        onToggled: Backend.setSetting("hud_style", checked ? "glass" : "classic")
                    }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Reduce motion"
                        hint: "Applies next launch. Windows' own animation switch is honoured too."
                        checked: Backend.setting("reduce_motion") === "1"
                        onToggled: Backend.setSetting("reduce_motion", checked ? "1" : "0")
                    }
                    Caption { text: "SERIES" }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Start the next episode when the credits start"
                        hint: "Found from chapter names, or press O in the player where the credits begin; it is remembered for the series."
                        checked: Backend.setting("auto_credits") !== "0"
                        onToggled: Backend.setSetting("auto_credits", checked ? "1" : "0")
                    }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Show episodes you do not have"
                        hint: "Greyed out in a series' episode list, from the online episode guide."
                        checked: Backend.setting("show_missing_episodes") !== "0"
                        onToggled: Backend.setSetting("show_missing_episodes", checked ? "1" : "0")
                    }
                    Caption { text: "STARTING A TITLE" }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Open videos full screen"
                        hint: "Esc or F goes back to a window. Off: videos open in a window and F goes full screen."
                        checked: Backend.setting("start_fullscreen") !== "0"
                        onToggled: Backend.setSetting("start_fullscreen", checked ? "1" : "0")
                    }
                    ColumnLayout {               // At the end: what a video with nothing after it does when it ends
                        id: atEnd
                        Layout.fillWidth: true
                        spacing: 8
                        property string value: Backend.setting("at_end") || "close"
                        Text { text: "When a video ends"; color: Theme.text; font.pixelSize: 14; font.weight: Font.DemiBold }
                        Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                            text: "For a film, or the last episode. An episode with one after it still goes on to the next." }
                        Flow {
                            Layout.fillWidth: true
                            spacing: 6
                            Repeater {
                                model: [["close", "Close the player"], ["black", "Stay on a black screen"], ["loop", "Play it again (loop)"]]
                                GlassButton { small: true; label: modelData[1]; active: atEnd.value === modelData[0]
                                    onClicked: { atEnd.value = modelData[0]; Backend.setSetting("at_end", modelData[0]) } }
                            }
                        }
                    }
                    ColumnLayout {               // Player window size: remembered, a preset, or your own
                        id: winSize
                        Layout.fillWidth: true
                        spacing: 8
                        property string value: Backend.setting("player_window_size") || ""
                        function pick(v) { value = v; Backend.setSetting("player_window_size", v) }
                        readonly property bool custom: value !== "" && ["854x480", "1280x720", "1600x900", "1920x1080", "2560x1440"].indexOf(value) < 0
                        Text { text: "Player window size"; color: Theme.text; font.pixelSize: 14; font.weight: Font.DemiBold }
                        Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                            text: "How big a video's window opens (in screen pixels; shrunk to fit a smaller screen), and the size full screen goes back to. Remember: where and how big it was last." }
                        Flow {
                            Layout.fillWidth: true
                            spacing: 6
                            Repeater {
                                model: [["", "Remember"], ["854x480", "854 \u00D7 480"], ["1280x720", "1280 \u00D7 720"], ["1600x900", "1600 \u00D7 900"],
                                        ["1920x1080", "1920 \u00D7 1080"], ["2560x1440", "2560 \u00D7 1440"]]
                                GlassButton { small: true; label: modelData[1]; active: winSize.value === modelData[0]; onClicked: winSize.pick(modelData[0]) }
                            }
                            GlassButton { small: true; label: "Custom\u2026"; active: winSize.custom
                                onClicked: { if (!winSize.custom) winSize.pick("1440x810"); winW.forceActiveFocus() } }
                        }
                        RowLayout {
                            visible: winSize.custom
                            spacing: 8
                            Field { id: winW; Layout.preferredWidth: 90; text: winSize.custom ? winSize.value.split("x")[0] : ""
                                validator: IntValidator { bottom: 480; top: 7680 }
                                placeholderText: "Width"
                                onEditingFinished: if (acceptableInput && winH.acceptableInput) winSize.pick(text + "x" + winH.text) }
                            Text { text: "\u00D7"; color: Theme.muted; font.pixelSize: 14 }
                            Field { id: winH; Layout.preferredWidth: 90; text: winSize.custom ? winSize.value.split("x")[1] : ""
                                validator: IntValidator { bottom: 270; top: 4320 }
                                placeholderText: "Height"
                                onEditingFinished: if (acceptableInput && winW.acceptableInput) winSize.pick(winW.text + "x" + text) }
                            Text { text: "pixels"; color: Theme.faint; font.pixelSize: 12 }
                        }
                    }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Ask: resume or start over"
                        hint: "When a title was stopped part-way. Off: it resumes. The Continue Watching row always resumes."
                        checked: Backend.setting("resume_prompt") !== "0"
                        onToggled: Backend.setSetting("resume_prompt", checked ? "1" : "0")
                    }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Keep the library open during picture in picture"
                        hint: "A mini player: the video stays in the corner while you browse. Off: MediaVault minimises."
                        checked: Backend.setting("pip_keep_library") === "1"
                        onToggled: Backend.setSetting("pip_keep_library", checked ? "1" : "0")
                    }
                }

                // Library: the folders (each with its own Configure window), how titles read, box sets, and tags
                ColumnLayout {
                    visible: root.sectionName === "Library"
                    Layout.fillWidth: true
                    spacing: 10
                    Heading { title: "Library"; sub: "Your folders, how titles read, box sets and tags. Each folder is a tab, in this order (drag the tabs in the top bar, or use the arrows); Configure holds everything about one folder."; Layout.rightMargin: 48 }

                    Caption { text: "FOLDERS" }
                    Repeater {
                        model: root.folders
                        Rectangle {
                            id: folderCard
                            Layout.fillWidth: true
                            implicitHeight: 64
                            radius: 12; color: Theme.slate; border.color: Theme.line
                            RowLayout {
                                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 14; rightMargin: 10 }
                                spacing: 10
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredWidth: 0           // never pushes the buttons out; the name elides instead
                                    spacing: 3
                                    // the name gets the whole line; what the folder is sits under it, beside its path
                                    Text { Layout.fillWidth: true; text: modelData.name; color: Theme.text; font.pixelSize: 14; font.weight: Font.Bold; elide: Text.ElideRight }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 6
                                        Repeater {
                                            model: [modelData.scrape ? (modelData.anime ? "Anime \u00B7 AniList" : "TMDB") : "Not scraped",
                                                    modelData.inAll ? "" : "Not in All", modelData.inInsights ? "" : "Not in Insights"].filter(function(t) { return t !== "" })
                                            Rectangle { implicitWidth: chip.implicitWidth + 12; implicitHeight: 18; radius: 5; color: "transparent"; border.color: Theme.lineStrong
                                                Text { id: chip; anchors.centerIn: parent; text: modelData; color: Theme.muted; font.family: Theme.mono; font.pixelSize: 9 } }
                                        }
                                        Text { Layout.fillWidth: true; Layout.leftMargin: 2; text: modelData.path || ""; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10; elide: Text.ElideMiddle }
                                    }
                                }
                                // tab order (the tabs can also be dragged in the top bar)
                                GlassButton { small: true; label: "\u2191"; implicitWidth: 30; enabled: index > 0; opacity: enabled ? 1 : 0.3
                                    tip: "Move this tab left (or drag the tabs in the top bar)"
                                    onClicked: { Backend.moveTab(modelData.id, index - 1); root.folders = Backend.directories() } }
                                GlassButton { small: true; label: "\u2193"; implicitWidth: 30; enabled: index < root.folders.length - 1; opacity: enabled ? 1 : 0.3
                                    tip: "Move this tab right"
                                    onClicked: { Backend.moveTab(modelData.id, index + 1); root.folders = Backend.directories() } }
                                GlassButton { id: configBtn; small: true; label: "Configure"; tip: "Name, scraping, anime, tagging, and where it shows"
                                    onClicked: root.configureFolder(modelData.id, configBtn) }
                            }
                        }
                    }
                    Text { visible: root.folders.length === 0; text: "No folders yet."; color: Theme.faint; font.pixelSize: 13 }
                    GlassButton { small: true; label: "Add folder"; glyph: "+"; onClicked: Backend.pickFolder() }

                    Caption { text: "TITLES"; Layout.topMargin: 10 }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 14
                        Rectangle {      // English | Romaji | Original
                            id: titleSeg
                            property string value: Backend.setting("title_language") || "english"
                            implicitWidth: 300; implicitHeight: 34; radius: 10; color: "#99000000"; border.color: Theme.line
                            Rectangle { width: (parent.width - 6) / 3; height: parent.height - 6; y: 3; radius: 8; color: Theme.text
                                x: 3 + width * ["english", "romaji", "original"].indexOf(titleSeg.value)
                                Behavior on x { NumberAnimation { duration: 240 * Theme.motion; easing.type: Easing.OutCubic } } }
                            Row {
                                anchors { fill: parent; margins: 3 }
                                Repeater {
                                    model: [["english", "English"], ["romaji", "Romaji"], ["original", "Original"]]
                                    Item {
                                        width: parent.width / 3; height: parent.height
                                        Text { anchors.centerIn: parent; text: modelData[1]; font.pixelSize: 12; font.weight: Font.Bold
                                            color: titleSeg.value === modelData[0] ? Theme.black : Theme.muted }
                                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                            onClicked: { titleSeg.value = modelData[0]; Backend.setSetting("title_language", modelData[0]) } }
                                    }
                                }
                            }
                        }
                        Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                            text: titleSeg.value === "original" ? "Titles in their own language and alphabet (\u5343\u3068\u5343\u5C0B\u306E\u795E\u96A0\u3057), with the English title in small underneath."
                                : titleSeg.value === "romaji" ? "Anime in Latin letters (Sen to Chihiro no Kamikakushi), with the original underneath. Others stay in English."
                                : "English titles, with the original in small underneath when it is different. Every version is searchable." }
                    }

                    Caption { text: "IMAGE RESOLUTION"; Layout.topMargin: 10 }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 14
                        Rectangle {      // Low | Medium | High
                            id: qualSeg
                            property string value: Backend.setting("image_quality") || "medium"
                            implicitWidth: 300; implicitHeight: 34; radius: 10; color: "#99000000"; border.color: Theme.line
                            Rectangle { width: (parent.width - 6) / 3; height: parent.height - 6; y: 3; radius: 8; color: Theme.text
                                x: 3 + width * Math.max(0, ["low", "medium", "high"].indexOf(qualSeg.value))
                                Behavior on x { NumberAnimation { duration: 240 * Theme.motion; easing.type: Easing.OutCubic } } }
                            Row {
                                anchors { fill: parent; margins: 3 }
                                Repeater {
                                    model: [["low", "Low"], ["medium", "Medium"], ["high", "High"]]
                                    Item {
                                        width: parent.width / 3; height: parent.height
                                        Text { anchors.centerIn: parent; text: modelData[1]; font.pixelSize: 12; font.weight: Font.Bold
                                            color: qualSeg.value === modelData[0] ? Theme.black : Theme.muted }
                                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                            onClicked: { qualSeg.value = modelData[0]; Backend.setSetting("image_quality", modelData[0]) } }
                                    }
                                }
                            }
                        }
                        Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                            text: (qualSeg.value === "high" ? "Covers up to 1200 \u00D7 1800, Gallery 1920 \u00D7 1080, banners 2560 \u00D7 1440: sharpest on a large or high-DPI screen, about 4\u00D7 the disk space of Low."
                                : qualSeg.value === "low" ? "Covers up to 360 \u00D7 540, Gallery 960 \u00D7 540, banners 1280 \u00D7 720: smallest on disk, soft on the 3D box."
                                : "Covers up to 720 \u00D7 1080, Gallery 1280 \u00D7 720, banners 1920 \u00D7 1080: sharp on most screens.")
                                  + " Always compressed (WebP). Applies to new downloads and to box art you add." }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        GlassButton { small: true; label: "Download images again"; onClicked: Backend.redownloadImages()
                            tip: "Every scraped cover and Gallery image, again at this resolution" }
                        Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                            text: "For titles already in your library. Your own box art and Gallery images, and banners, are kept. It takes a while for a large library." }
                    }

                    Caption { text: "CONTINUE WATCHING"; Layout.topMargin: 10 }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Show a Continue Watching row"
                        hint: "Titles you stopped part-way, above the catalog. Each folder can leave it out of its own tab (Configure)."
                        checked: Backend.setting("continue_watching") !== "0"
                        onToggled: { Backend.setSetting("continue_watching", checked ? "1" : "0"); Backend.reload() }
                    }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Also in the All tab"
                        checked: Backend.hiddenFrom("continue_dirs").indexOf(-1) < 0
                        onToggled: { Backend.toggleHidden("continue_dirs", "-1"); Backend.reload() }
                    }

                    Caption { text: "ALL TAB LAYOUT"; Layout.topMargin: 10 }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Landscape thumbnails in the All tab"
                        hint: "16:9 video cards instead of DVD cases. Each folder chooses for its own tab (Configure), or use Grid / Shelf / Landscape above the catalog."
                        checked: Backend.hiddenFrom("landscape_dirs").indexOf(-1) >= 0
                        onToggled: Backend.setTabLandscape(-1, checked)
                    }

                    Caption { text: "RECENTLY ADDED"; Layout.topMargin: 10 }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Show a Recently Added row"
                        hint: "Titles added in the last 30 days, above the catalog. Each folder can leave it out of its own tab (Configure)."
                        checked: Backend.setting("recently_added") !== "0"
                        onToggled: { Backend.setSetting("recently_added", checked ? "1" : "0"); Backend.reload() }
                    }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Also in the All tab"
                        checked: Backend.hiddenFrom("recent_dirs").indexOf(-1) < 0
                        onToggled: { Backend.toggleHidden("recent_dirs", "-1"); Backend.reload() }
                    }

                    Caption { text: "STORAGE"; Layout.topMargin: 10 }
                    ColumnLayout {
                        id: storage
                        Layout.fillWidth: true
                        spacing: 10
                        property var usage: null
                        property bool confirmAll: false
                        function mb(b) { return b >= 1073741824 ? (b / 1073741824).toFixed(1) + " GB" : (b / 1048576).toFixed(b < 10485760 ? 1 : 0) + " MB" }
                        Connections { target: Backend; function onAssetsScanned(u) { storage.usage = u } }
                        Connections { target: root; function onSectionNameChanged() { if (root.sectionName === "Library") { storage.usage = null; Backend.assetUsage() } } }
                        // measured when Settings opens on Library (a walk through your folders: not at start-up)
                        Connections { target: root; function onVisibleChanged() { if (root.visible && root.sectionName === "Library") Backend.assetUsage() } }
                        Text {
                            Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: 12
                            text: !storage.usage ? "Measuring the artwork\u2026"
                                : "Artwork uses " + storage.mb(storage.usage.total) + " (" + storage.mb(storage.usage.yours) + " of it your own). "
                                  + (storage.usage.unusedCount > 0 ? storage.usage.unusedCount + (storage.usage.unusedCount === 1 ? " file" : " files") + ", "
                                     + storage.mb(storage.usage.unused) + ", belong to titles no longer in the library." : "Nothing unused.")
                        }
                        RowLayout {
                            spacing: 8
                            GlassButton { small: true; label: "Clean up unused"; enabled: !!storage.usage && storage.usage.unusedCount > 0
                                tip: "Artwork for videos that were deleted, renamed or moved, box sets that are gone and actors in no cast goes to the Recycle Bin"
                                onClicked: { storage.usage = null; Backend.cleanAssets("unused", true) } }
                            GlassButton { small: true; label: "Delete all artwork\u2026"; visible: !storage.confirmAll; onClicked: storage.confirmAll = true }
                        }
                        // deleting everything asks first, and keeps your own art unless you say otherwise
                        Rectangle {
                            visible: storage.confirmAll
                            Layout.fillWidth: true
                            implicitHeight: confirmCol.implicitHeight + 28
                            radius: 12; color: Qt.rgba(1, 0.27, 0.23, 0.08); border.color: Theme.red
                            ColumnLayout {
                                id: confirmCol
                                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 }
                                spacing: 10
                                Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.text; font.pixelSize: 12
                                    text: "Delete every cover, banner, disc, Gallery image and actor photo MediaVault saved? Your videos are not touched. Fetch missing (or Download images again) gets them back from the internet; art you made yourself cannot be downloaded again." }
                                Toggle { id: keepOwn; checked: true; text: "Keep the art I added myself (my box art and Gallery images)"; font.pixelSize: 12 }
                                RowLayout {
                                    spacing: 8
                                    GlassButton { small: true; label: "Cancel"; onClicked: storage.confirmAll = false }
                                    GlassButton { small: true; label: "Delete all artwork"; glyphColor: Theme.red
                                        onClicked: { storage.confirmAll = false; storage.usage = null; Backend.cleanAssets("all", keepOwn.checked) } }
                                }
                            }
                        }
                    }

                    Caption { text: "BOX SETS"; Layout.topMargin: 10 }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Group films into box sets"
                        hint: "Films of the same series share one card when a tab has two or more of them. The default for every tab; the Box sets pill changes one tab"
                        checked: Backend.setting("group_collections") !== "0"
                        onToggled: Backend.setSetting("group_collections", checked ? "1" : "0")
                    }

                    Caption { text: "TAGS"; Layout.topMargin: 10 }
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: tagCardRow.implicitHeight + 28
                        radius: 12; color: Theme.slate; border.color: Theme.line
                        RowLayout {
                            id: tagCardRow
                            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 14 }
                            spacing: 14
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 3
                                Text { text: "Tag Manager"; color: Theme.text; font.pixelSize: 14; font.weight: Font.Bold }
                                Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                                    text: "Tag many titles at once, rename or merge tags, choose which stay out of the All tab, and write rules like \u201Cif the file name contains Remux, tag it Remux\u201D." }
                            }
                            GlassButton { id: tagMgrBtn; label: "Open Tag Manager"; primary: true; onClicked: root.openTagManager(tagMgrBtn) }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 12
                        Toggle {
                            Layout.fillWidth: true
                            text: "Tag titles from their folders and file names"
                            hint: "Sub-folders (Action, Kids ...), 4K / HDR, Remux / Blu-ray / Web, codec, Atmos / DTS, editions, 3D, the decade, the age rating"
                            checked: Backend.setting("auto_tags") !== "0"
                            onToggled: { Backend.setSetting("auto_tags", checked ? "1" : "0"); Backend.applyTagRules() }
                        }
                        GlassButton { small: true; label: "Work out tags again"; tip: "Names, video details, age ratings and your rules, for the whole library"
                            onClicked: Backend.applyTagRules() }
                    }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Tag titles with their video details"
                        hint: "What the file really is, whatever its name says: 4K, 1080p, HDR10, Dolby Vision, HEVC, 5.1, 60 fps"
                        checked: Backend.setting("detail_tags") !== "0"
                        onToggled: { Backend.setSetting("detail_tags", checked ? "1" : "0"); Backend.applyTagRules() }
                    }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Tag titles with the information saved inside the file"
                        hint: "Genres, keywords, artists or actors, director and studio, when the file has them. Read when a video is added."
                        checked: Backend.setting("file_tags") !== "0"
                        onToggled: { Backend.setSetting("file_tags", checked ? "1" : "0"); Backend.applyTagRules() }
                    }
                }

                // Library health
                ColumnLayout {
                    visible: root.sectionName === "Library Status"
                    Layout.fillWidth: true
                    spacing: 10
                    component IgnoreButtons: Row {
                        property string kind
                        property string key
                        spacing: 6
                        GlassButton { small: true; label: "Ignore for now"; onClicked: { Backend.ignoreIssue(parent.kind, parent.key, false); root.dropIssue(parent.kind, parent.key) } }
                        GlassButton { small: true; label: "Ignore forever"; onClicked: { Backend.ignoreIssue(parent.kind, parent.key, true); root.dropIssue(parent.kind, parent.key) } }
                    }
                    component Card: Rectangle {
                        default property alias body: inner.data
                        Layout.fillWidth: true
                        implicitHeight: inner.implicitHeight + 24
                        radius: 12; color: Theme.slate; border.color: Theme.line
                        ColumnLayout { id: inner; anchors { left: parent.left; right: parent.right; top: parent.top; margins: 12 } spacing: 6 }
                    }
                    Heading { title: "Library Status"; sub: "Copies you have twice, gaps in series, titles without a cover, and folders that cannot be reached. Nothing is ever deleted from here."; Layout.rightMargin: 48 }
                    Row {
                        spacing: 8
                        GlassButton { small: true; primary: !root.healthChecked; enabled: !root.healthBusy
                            label: root.healthBusy ? "Checking\u2026" : root.healthChecked ? "Check again" : "Check library"; glyph: "\u21BB"
                            onClicked: root.refreshHealth() }
                        Spinner { visible: root.healthBusy; running: visible; size: 16; color: Theme.blue; anchors.verticalCenter: parent.verticalCenter }
                        GlassButton { small: true; label: "Show ignored items again"; onClicked: { Backend.resetIgnored(); root.refreshHealth() } }
                    }

                    Text { visible: !root.healthChecked && !root.healthBusy; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 12
                        text: "Press Check library to look for copies you have twice, gaps in seasons, titles without a cover and folders that cannot be reached. It runs in the background." }
                    Caption { visible: root.healthChecked; text: "FOLDERS" }
                    Repeater {
                        model: root.report.folders || []
                        Card {
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 10
                                Rectangle { width: 10; height: 10; radius: 5; color: modelData.online ? (modelData.missing ? Theme.amber : Theme.green) : Theme.red }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Text { text: modelData.name; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.Bold }
                                    Text { Layout.fillWidth: true; text: modelData.path; color: "#66FFFFFF"; font.family: Theme.mono; font.pixelSize: 10; elide: Text.ElideMiddle }
                                }
                                Text {
                                    color: modelData.online ? (modelData.missing ? Theme.amber : Theme.faint) : Theme.red; font.pixelSize: 12; font.weight: Font.DemiBold
                                    text: !modelData.online ? "Offline: titles kept, greyed out" : modelData.missing ? modelData.missing + " of " + modelData.titles + " files missing" : modelData.titles + " titles, all present"
                                }
                            }
                            Repeater { model: modelData.examples || []
                                Text { Layout.fillWidth: true; text: modelData; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10; elide: Text.ElideMiddle } }
                        }
                    }

                    Caption { visible: root.healthChecked; text: "DUPLICATES" + (root.report.duplicatesTotal ? "  \u00B7  " + root.report.duplicatesTotal + (root.report.duplicatesTotal > (root.report.duplicates || []).length ? "  (THE FIRST " + root.report.duplicates.length + " SHOWN)" : "") : "") }
                    Text { visible: root.healthChecked && (root.report.duplicates || []).length === 0; text: "No title is in the library twice."; color: Theme.faint; font.pixelSize: 12 }
                    Repeater {
                        model: root.report.duplicates || []
                        Card {
                            readonly property var group: modelData
                            Text { text: group.title; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.Bold; Layout.fillWidth: true; elide: Text.ElideRight }
                            Repeater {
                                model: group.files
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    Rectangle { visible: modelData.best; implicitWidth: bestText.implicitWidth + 10; implicitHeight: 18; radius: 4; color: Theme.green
                                        Text { id: bestText; anchors.centerIn: parent; text: "BEST"; color: Theme.onGreen; font.family: Theme.mono; font.pixelSize: 9; font.weight: Font.Bold } }
                                    Text { text: modelData.resolution + (modelData.codec ? "  " + modelData.codec : "") + "  \u00B7  " + (modelData.sizeMb >= 1024 ? (modelData.sizeMb / 1024).toFixed(1) + " GB" : modelData.sizeMb + " MB")
                                        color: "#D9FFFFFF"; font.family: Theme.mono; font.pixelSize: 11 }
                                    Text { Layout.fillWidth: true; text: modelData.path; color: "#66FFFFFF"; font.family: Theme.mono; font.pixelSize: 10; elide: Text.ElideMiddle }
                                    GlassButton { small: true; label: "Show in folder"; onClicked: Backend.showInFolder(modelData.path) }
                                }
                            }
                            IgnoreButtons { kind: "duplicate"; key: group.key }
                        }
                    }

                    Caption { visible: root.healthChecked; text: "MISSING EPISODES" + (root.report.episodesTotal ? "  \u00B7  " + root.report.episodesTotal + (root.report.episodesTotal > (root.report.episodes || []).length ? "  (THE FIRST " + root.report.episodes.length + " SHOWN)" : "") : "") }
                    Text { visible: root.healthChecked && (root.report.episodes || []).length === 0; text: "No gaps in any season."; color: Theme.faint; font.pixelSize: 12 }
                    Repeater {
                        model: root.report.episodes || []
                        Card {
                            readonly property var show: modelData
                            Text { text: show.title; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.Bold }
                            Flow {
                                Layout.fillWidth: true; spacing: 5
                                Repeater { model: show.missing
                                    Rectangle { implicitWidth: epText.implicitWidth + 12; implicitHeight: 22; radius: 6; color: "#99000000"; border.color: Theme.line
                                        Text { id: epText; anchors.centerIn: parent; text: modelData; color: Theme.amber; font.family: Theme.mono; font.pixelSize: 10 } } }
                            }
                            IgnoreButtons { kind: "missing_episode"; key: show.key }
                        }
                    }

                    Caption { visible: root.healthChecked; text: "MISSING ARTWORK" + (root.report.artworkTotal ? "  \u00B7  " + root.report.artworkTotal + (root.report.artworkTotal > (root.report.artwork || []).length ? "  (THE FIRST " + root.report.artwork.length + " SHOWN)" : "") : "") }
                    Text { visible: root.healthChecked && (root.report.artwork || []).length === 0; text: "Every title has a cover."; color: Theme.faint; font.pixelSize: 12 }
                    Repeater {
                        model: root.report.artwork || []
                        Card {
                            RowLayout {
                                Layout.fillWidth: true
                                Text { Layout.fillWidth: true; text: modelData.title; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.Bold; elide: Text.ElideRight }
                                GlassButton { small: true; label: "Add cover\u2026"; onClicked: Backend.pickBoxArt(modelData.key, "front") }
                            }
                            IgnoreButtons { kind: "missing_art"; key: modelData.key }
                        }
                    }
                }

                // Controls: the keys and controller buttons for moving around the library (utils/controls.py)
                ColumnLayout {
                    id: controlsPage
                    visible: root.sectionName === "Controls"
                    Layout.fillWidth: true
                    spacing: 10
                    property string waitKey: ""          // the action waiting for a key
                    property string waitPad: ""          // ... or for a controller button
                    onVisibleChanged: if (!visible) { waitKey = ""; if (waitPad !== "") { waitPad = ""; Backend.capturePad(false) } }
                    Connections {
                        target: Backend
                        function onPadButton(button) {
                            if (controlsPage.waitPad === "") return
                            Backend.setPadBinding(controlsPage.waitPad, button)
                            controlsPage.waitPad = ""; Backend.capturePad(false)
                        }
                    }
                    Heading { title: "Controls"; Layout.rightMargin: 48
                        sub: "Move around the library with the keyboard or a controller. Click a key to change it, then press the new one. A key or button already in use swaps with it." }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        Rectangle { width: 8; height: 8; radius: 4; color: Backend.padStatus.indexOf("connected") > 0 && Backend.padStatus.indexOf("No ") !== 0 ? Theme.green : Theme.faint }
                        Text { Layout.fillWidth: true; text: Backend.padStatus; color: Theme.text; font.pixelSize: 13; wrapMode: Text.Wrap }
                        GlassButton { small: true; label: "Reset to defaults"; onClicked: { controlsPage.waitKey = ""; Backend.resetControls() } }
                    }
                    RowLayout {
                        Layout.fillWidth: true; Layout.topMargin: 6
                        Caption { text: "ACTION"; Layout.preferredWidth: 200; Layout.fillWidth: false }
                        Caption { text: "KEYBOARD"; Layout.preferredWidth: 190; Layout.fillWidth: false }
                        Caption { text: "CONTROLLER" }
                    }
                    Repeater {
                        model: Backend.controlRows
                        Rectangle {
                            Layout.fillWidth: true; height: 48; radius: 10
                            color: Theme.slate; border.color: Theme.line
                            readonly property bool waitingKey: controlsPage.waitKey === modelData.id
                            readonly property bool waitingPad: controlsPage.waitPad === modelData.id
                            RowLayout {
                                anchors { fill: parent; leftMargin: 14; rightMargin: 10 }
                                spacing: 10
                                Text { text: modelData.label; color: Theme.text; font.pixelSize: 13; font.weight: Font.DemiBold; Layout.preferredWidth: 186 }
                                // the key: click, then press the new key (Esc and Tab too: any key can be bound)
                                Rectangle {
                                    id: keyBox
                                    Layout.preferredWidth: 180; height: 32; radius: 8
                                    color: parent.parent.waitingKey ? Qt.rgba(Qt.color(Theme.blue).r, Qt.color(Theme.blue).g, Qt.color(Theme.blue).b, 0.2)
                                         : keyArea.containsMouse ? Theme.fillHover : Theme.fill
                                    border.color: parent.parent.waitingKey ? Theme.blue : Theme.line
                                    Text { anchors.centerIn: parent; font.family: Theme.mono; font.pixelSize: 12
                                        text: keyBox.parent.parent.waitingKey ? "Press a key\u2026" : modelData.key
                                        color: keyBox.parent.parent.waitingKey ? Theme.text : Theme.soft }
                                    MouseArea { id: keyArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        onClicked: { controlsPage.waitKey = modelData.id; keyCatcher.forceActiveFocus() } }
                                    Item {
                                        id: keyCatcher
                                        Keys.onPressed: (e) => {
                                            e.accepted = true
                                            if ([Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr].indexOf(e.key) >= 0) return   // wait for the key itself
                                            var id = modelData.id
                                            controlsPage.waitKey = ""        // first: saving rebuilds this row
                                            Backend.setKeyBinding(id, e.key, e.modifiers)
                                        }
                                        Keys.onShortcutOverride: (e) => e.accepted = true      // Ctrl+F and the like are bound, not run
                                        onActiveFocusChanged: if (!activeFocus && controlsPage.waitKey === modelData.id) controlsPage.waitKey = ""
                                    }
                                }
                                // the controller button: pick it, or press it on the controller
                                Dropdown {
                                    Layout.preferredWidth: 140
                                    options: Backend.padButtons.map(function(b) { return { value: b, label: b } })
                                    value: modelData.button
                                    onChosen: (v) => Backend.setPadBinding(modelData.id, v)
                                }
                                GlassButton {
                                    small: true
                                    visible: Backend.padStatus.indexOf("connected") > 0 && Backend.padStatus.indexOf("No ") !== 0
                                    label: parent.parent.waitingPad ? "Press a button\u2026" : "Press on controller"
                                    active: parent.parent.waitingPad
                                    onClicked: { controlsPage.waitPad = modelData.id; Backend.capturePad(true) }
                                }
                                Item { Layout.fillWidth: true }
                            }
                        }
                    }
                    Text {
                        Layout.fillWidth: true; Layout.topMargin: 4; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 12
                        text: "The left stick moves like the D-pad. In View More, Play or View More plays the title, up and down scroll, left and right turn a box set. A controller button presses the key its action uses, so it works everywhere the keyboard does, the player included (there Space pauses and Enter starts the next episode)."
                    }
                }

                // Privacy: a lock when MediaVault starts (utils/applock.py)
                ColumnLayout {
                    visible: root.sectionName === "Privacy"
                    Layout.fillWidth: true
                    spacing: 10
                    Heading { title: "Privacy"; sub: "Ask for a password, Windows Hello, a security key or a passkey before your library shows. A lock screen, not encryption: your video files stay readable in File Explorer."; Layout.rightMargin: 48 }
                    Connections { target: Backend; function onLockChanged() { root.lock = Backend.lockInfo() } }

                    Caption { text: "STATUS" }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        Rectangle { width: 8; height: 8; radius: 4; color: root.lock.enabled ? Theme.green : Theme.faint }
                        Text { Layout.fillWidth: true; color: Theme.text; font.pixelSize: 13
                            text: root.lock.enabled ? "On: MediaVault asks you to sign in when it starts" : "Off: anyone at this PC can open MediaVault" }
                        GlassButton { small: true; visible: root.lock.enabled === true; label: "Lock now"; onClicked: { root.close(); Backend.lockNow() } }
                    }

                    Caption { text: "LOCK BY ITSELF"; Layout.topMargin: 8 }
                    Flow {
                        Layout.fillWidth: true; spacing: 8
                        id: idleRow
                        property string minutes: Backend.setting("auto_lock_minutes") || "0"
                        Text { text: "After no keyboard or mouse for"; color: Theme.muted; font.pixelSize: 12; height: 26; verticalAlignment: Text.AlignVCenter }
                        Repeater {
                            model: [["0", "Never"], ["1", "1 min"], ["5", "5 min"], ["15", "15 min"], ["30", "30 min"], ["60", "1 hour"]]
                            Pill { label: modelData[1]; selected: idleRow.minutes === modelData[0]; accent: Theme.blue
                                onClicked: { idleRow.minutes = modelData[0]; Backend.setSetting("auto_lock_minutes", modelData[0]) } }
                        }
                    }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Lock when MediaVault is minimised"
                        hint: "Not while a video plays, and not when picture in picture minimises it."
                        checked: Backend.setting("lock_on_minimize") === "1"
                        onToggled: Backend.setSetting("lock_on_minimize", checked ? "1" : "0")
                    }

                    Caption { text: "WHAT IS LOCKED"; Layout.topMargin: 8 }
                    Flow {
                        Layout.fillWidth: true; spacing: 8
                        property string scope: Backend.setting("lock_scope") || "app"
                        id: scopeRow
                        Repeater {
                            model: [["app", "All of MediaVault"], ["private", "Only private tabs"]]
                            Pill { label: modelData[1]; selected: scopeRow.scope === modelData[0]; accent: Theme.blue
                                onClicked: { scopeRow.scope = modelData[0]; Backend.setSetting("lock_scope", modelData[0]) } }
                        }
                    }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 12
                        text: scopeRow.scope === "private" ? "MediaVault opens without asking. Private tabs (a folder's Configure \u203A Private tab) and their titles stay hidden, also from All, search, Insights and Discord, until you click one and sign in."
                                                           : "MediaVault asks you to sign in when it starts. Signing in opens private tabs too." }
                    Flow {
                        Layout.fillWidth: true; spacing: 6
                        visible: privateRep.count > 0
                        Text { text: "Private tabs:"; color: Theme.muted; font.pixelSize: 12; height: 26; verticalAlignment: Text.AlignVCenter }
                        Repeater { id: privateRep; model: Backend.directories().filter(function(d) { return d.private })
                            Pill { label: modelData.name; accent: Theme.amber } }
                    }

                    Caption { text: "PASSWORD"; Layout.topMargin: 8 }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Field { id: newPw; Layout.fillWidth: true; echoMode: TextInput.Password
                            placeholderText: root.lock.password ? "New password" : "Choose a password (at least 4 characters)" }
                        Field { id: newPw2; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: "Type it again"
                            onAccepted: savePw.clicked() }
                        GlassButton {
                            id: savePw
                            small: true; primary: true; label: root.lock.password ? "Change" : "Set password"
                            enabled: newPw.text !== ""
                            onClicked: {
                                if (newPw.text !== newPw2.text) { pwNote.text = "The two passwords are different"; return }
                                var err = Backend.setLockPassword(newPw.text)
                                pwNote.text = err; if (err === "") { newPw.text = ""; newPw2.text = "" }
                            }
                        }
                        GlassButton { small: true; visible: root.lock.password === true; label: "Remove"; onClicked: Backend.clearLockPassword() }
                    }
                    Text { id: pwNote; visible: text !== ""; color: Theme.red; font.pixelSize: 12 }

                    Caption { text: "PASSKEYS AND SECURITY KEYS"; Layout.topMargin: 8 }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 12
                        text: root.lock.webauthn ? "Windows shows its own sign-in prompt. Windows Hello uses this PC's PIN, face or fingerprint; a security key (a YubiKey, for example) is plugged in and tapped; a phone passkey is made by scanning a QR code with your iPhone or Android phone."
                                                 : "Needs Windows 10 (version 1903) or later." }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 8
                        visible: root.lock.webauthn === true
                        GlassButton { small: true; label: "Add Windows Hello"; glyph: "+"; enabled: root.lock.hello === true
                            tip: root.lock.hello ? "" : "Set up Windows Hello in Windows Settings \u203A Accounts \u203A Sign-in options first"
                            onClicked: Backend.addLockKey("hello") }
                        GlassButton { small: true; label: "Add security key"; glyph: "+"; onClicked: Backend.addLockKey("key") }
                        GlassButton { small: true; label: "Add phone passkey"; glyph: "+"; onClicked: Backend.addLockKey("phone") }
                    }
                    Repeater {
                        model: root.lock.keys || []
                        Rectangle {
                            Layout.fillWidth: true; height: 44; radius: 10; color: Theme.slate; border.color: Theme.line
                            Text { x: 14; anchors.verticalCenter: parent.verticalCenter; text: modelData.label; color: Theme.text; font.pixelSize: 13; font.weight: Font.DemiBold }
                            Text { anchors { right: rm.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
                                text: "Added " + modelData.added; color: Theme.faint; font.family: Theme.mono; font.pixelSize: 10 }
                            GlassButton { id: rm; small: true; label: "Remove"; anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                                onClicked: Backend.removeLockKey(modelData.id) }
                        }
                    }
                    Text {
                        visible: root.lock.enabled === true && !root.lock.password
                        Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.amber; font.pixelSize: 12
                        text: "Add a password too, so a lost key or phone does not lock you out."
                    }

                    Caption { text: "IF YOU ARE LOCKED OUT"; Layout.topMargin: 8 }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 12
                        text: "Close MediaVault, press Win + R and run  \u201CMediaVault.exe\u201D --reset-lock  from its folder. It asks before turning the lock off; your library is not changed." }
                    GlassButton { small: true; visible: root.lock.enabled === true; label: "Turn the lock off"; onClicked: Backend.turnOffLock() }
                }

                // Integrations
                ColumnLayout {
                    visible: root.sectionName === "Integrations & APIs"
                    Layout.fillWidth: true
                    spacing: 10
                    Heading { title: "Integrations & APIs"; sub: "Keys stay on this PC. TMDB is used first, OMDb only when TMDB has nothing; fanart.tv adds disc art."; Layout.rightMargin: 48 }
                    Caption { text: "TMDB API KEY" }
                    Field { Layout.fillWidth: true; placeholderText: "Paste your TMDB key"; echoMode: TextInput.Password; text: Backend.setting("tmdb_key"); onActiveFocusChanged: if (!activeFocus) Backend.setSetting("tmdb_key", text) }
                    Caption { text: "OMDB API KEY (FALLBACK)" }
                    Field { Layout.fillWidth: true; placeholderText: "Paste your OMDb key"; echoMode: TextInput.Password; text: Backend.setting("omdb_key"); onActiveFocusChanged: if (!activeFocus) Backend.setSetting("omdb_key", text) }
                    Caption { text: "THEPORNDB API TOKEN (ADULT FOLDERS)" }
                    Field { Layout.fillWidth: true; placeholderText: "Paste your ThePornDB token"; echoMode: TextInput.Password; text: Backend.setting("tpdb_key"); onActiveFocusChanged: if (!activeFocus) Backend.setSetting("tpdb_key", text) }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                        text: "Free at theporndb.net (your account \u203A API tokens). Only folders set to Adult \u00B7 TPDB in their Configure window ask it." }
                    Caption { text: "DEEPL API KEY (TRANSLATING JAPANESE DESCRIPTIONS)" }
                    Field { Layout.fillWidth: true; placeholderText: "Paste your DeepL API key (optional)"; echoMode: TextInput.Password; text: Backend.setting("deepl_key"); onActiveFocusChanged: if (!activeFocus) Backend.setSetting("deepl_key", text) }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Translate Japanese descriptions to English"
                        hint: "When a title's description (or its .nfo's) is in Japanese. Uses DeepL with a key (free at deepl.com, 500,000 characters a month), else Google Translate. Only the description is sent."
                        checked: Backend.setting("translate_japanese") !== "0"
                        onToggled: Backend.setSetting("translate_japanese", checked ? "1" : "0")
                    }
                    Caption { text: "OPENSUBTITLES API KEY (SUBTITLE DOWNLOADS)" }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Field { Layout.fillWidth: true; placeholderText: "Paste your OpenSubtitles API key"; echoMode: TextInput.Password
                            text: Backend.setting("opensubtitles_key"); onActiveFocusChanged: if (!activeFocus) Backend.setSetting("opensubtitles_key", text) }
                        Field { Layout.preferredWidth: 110; placeholderText: "Language (en)"; maximumLength: 5
                            text: Backend.setting("subtitle_language"); onActiveFocusChanged: if (!activeFocus) Backend.setSetting("subtitle_language", text) }
                    }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                        text: "Free at opensubtitles.com (Consumers). Subtitles can be found without a key too, on Subtitle Cat, where many files are machine translations. In the player: CC \u203A Find subtitles online takes the most downloaded match in that language." }
                    Caption { text: "SUBTITLE NEXUS API KEY (SUBTITLE DOWNLOADS)" }
                    Field { Layout.fillWidth: true; placeholderText: "Paste your Subtitle Nexus API key"; echoMode: TextInput.Password; text: Backend.setting("subtitlenexus_key"); onActiveFocusChanged: if (!activeFocus) Backend.setSetting("subtitlenexus_key", text) }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                        text: "From your account page at subtitlenexus.com. Finds AI-made subtitles that already exist for your exact file, by its fingerprint; the file and its name are never sent. MediaVault only uses the free downloads: it never spends tokens." }
                    Caption { text: "FANART.TV API KEY (DISC ART FOR FILMS)" }
                    Field { Layout.fillWidth: true; placeholderText: "Paste your fanart.tv key"; echoMode: TextInput.Password; text: Backend.setting("fanart_key"); onActiveFocusChanged: if (!activeFocus) Backend.setSetting("fanart_key", text) }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                        text: "Without it (or for series, which fanart.tv has no discs for) the disc shows the cover. Your own disc art always wins: View More \u203A Box art \u203A Disc." }
                    Caption { text: "DISCORD"; Layout.topMargin: 8 }
                    Toggle {
                        id: discordOn
                        Layout.fillWidth: true
                        text: "Show what you\u2019re watching on Discord"
                        hint: "Needs the Discord app running on this PC. Home videos never show their name."
                        checked: Backend.setting("discord") === "1"
                        onToggled: { Backend.setSetting("discord", checked ? "1" : "0"); root.discordState = Backend.discordStatus() }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: discordOn.checked
                        spacing: 8
                        Flow {
                            Layout.fillWidth: true
                            spacing: 6
                            Repeater {
                                model: [["minimal", "Just \u201CWatching a movie\u201D"], ["title", "Title"], ["full", "Title and time left"]]
                                Pill { label: modelData[1]; accent: Theme.blue; selected: root.discordDetail === modelData[0]
                                    onClicked: { root.discordDetail = modelData[0]; Backend.setSetting("discord_detail", modelData[0]) } }
                            }
                        }
                        // your own wording for the two lines, with a live preview of a film and an episode
                        Caption { text: "STATUS TEXT  \u00B7  {title}  {year}  {episode}  {type}"; visible: root.discordDetail !== "minimal" }
                        RowLayout {
                            Layout.fillWidth: true
                            visible: root.discordDetail !== "minimal"
                            spacing: 8
                            Field { id: dLine1; Layout.fillWidth: true; placeholderText: "{title} ({year})"; text: Backend.setting("discord_details")
                                onTextEdited: root.discordPreview = Backend.discordPreview(text, dLine2.text, root.discordPaused)
                                onActiveFocusChanged: if (!activeFocus) Backend.setSetting("discord_details", text) }
                            Field { id: dLine2; Layout.fillWidth: true; placeholderText: "{episode}"; text: Backend.setting("discord_state")
                                onTextEdited: root.discordPreview = Backend.discordPreview(dLine1.text, text, root.discordPaused)
                                onActiveFocusChanged: if (!activeFocus) Backend.setSetting("discord_state", text) }
                        }
                        // a small preview of the status card: a film, then an episode, as Discord would show them
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: dcol.implicitHeight + 20
                            radius: 10; color: "#2B2D31"; border.color: Theme.line
                            Row {
                                anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
                                spacing: 10
                                Rectangle { width: 40; height: 40; radius: 8; color: Theme.graphite; anchors.verticalCenter: parent.verticalCenter
                                    Text { anchors.centerIn: parent; text: "\u25B6"; color: Theme.green; font.pixelSize: 14 } }
                                Column {
                                    id: dcol
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: 1
                                    readonly property var pv: root.discordPreview
                                    Text { text: "Watching MediaVault"; color: "#F2F3F5"; font.pixelSize: 12; font.weight: Font.Bold }
                                    Text { textFormat: Text.PlainText; color: "#DBDEE1"; font.pixelSize: 12
                                        text: root.discordDetail === "minimal" ? "Watching a movie" : (dcol.pv.movie || "Blade Runner 2049 (2017)") }
                                    Text { textFormat: Text.PlainText; visible: text !== ""; color: "#B5BAC1"; font.pixelSize: 11
                                        text: root.discordDetail === "minimal" ? "" : root.discordDetail === "full" ? [dcol.pv.movieState, "45:12 elapsed"].filter(Boolean).join(" \u00B7 ")
                                                                                                               : (dcol.pv.movieState || "") }
                                    Text { textFormat: Text.PlainText; visible: root.discordDetail !== "minimal"; color: "#949BA4"; font.pixelSize: 11
                                        text: "Episode: " + [dcol.pv.show, dcol.pv.showState].filter(Boolean).join(" \u2014 ") }
                                }
                            }
                        }
                        Caption { text: "PRIVACY" }
                        Toggle {
                            Layout.fillWidth: true
                            text: "Hide adult titles"
                            hint: "Rated 18+, R18+, NC-17 or X, or a Hentai / Erotica genre: Discord only sees \u201CWatching a video\u201D."
                            checked: Backend.setting("discord_hide_adult") !== "0"
                            onToggled: Backend.setSetting("discord_hide_adult", checked ? "1" : "0")
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 1
                                Text { text: "When paused"; color: Theme.text; font.pixelSize: 13 }
                                Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                                    text: "Show \u201CPaused\u201D, or clear the status until you play again." }
                            }
                            Repeater {
                                model: [["show", "Show Paused"], ["clear", "Clear status"]]
                                Pill { label: modelData[1]; accent: Theme.blue; selected: root.discordPaused === modelData[0]
                                    onClicked: { root.discordPaused = modelData[0]; Backend.setSetting("discord_paused", modelData[0]) } }
                            }
                        }
                        // tags whose titles only ever show "Watching a video"
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Text { text: "Never name titles tagged"; color: Theme.text; font.pixelSize: 13 }
                            Flow {
                                Layout.fillWidth: true
                                spacing: 6
                                Repeater {
                                    model: root.discordHidden.tags || []
                                    Pill { label: (modelData.indexOf(":") > 0 ? modelData.split(":")[1] : modelData) + "   \u00D7"; selected: true; accent: Theme.red
                                        onClicked: { Backend.setDiscordHiddenTag(modelData, false); root.discordHidden = Backend.discordPrivacy() } }
                                }
                                Dropdown {
                                    width: 200
                                    prefix: "+ "
                                    options: [{ value: "", label: "Add a tag" }].concat(Backend.allTags().filter(function(t) {
                                        return (root.discordHidden.tags || []).indexOf(t.name) < 0 }).map(function(t) { return { value: t.name, label: t.label } }))
                                    value: ""
                                    onChosen: (v) => { if (v !== "") { Backend.setDiscordHiddenTag(v, true); root.discordHidden = Backend.discordPrivacy() } value = "" }
                                }
                            }
                            Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                                text: "Whole folders can show less, or nothing: Library \u203A Configure \u203A Discord." }
                        }
                        Caption { text: "IMAGE TOOLTIP" }
                        Field { Layout.fillWidth: true; placeholderText: "MediaVault"; text: Backend.setting("discord_image_text")
                            onActiveFocusChanged: if (!activeFocus) Backend.setSetting("discord_image_text", text) }
                        Caption { text: "DISCORD APPLICATION ID" }
                        Field { Layout.fillWidth: true; placeholderText: "From discord.com/developers \u203A Applications \u203A New (name it MediaVault)"
                            text: Backend.setting("discord_app_id"); validator: RegularExpressionValidator { regularExpression: /[0-9]{0,24}/ }
                            onActiveFocusChanged: if (!activeFocus) { Backend.setSetting("discord_app_id", text); root.discordState = Backend.discordStatus() } }
                        Row {
                            spacing: 6
                            Rectangle { width: 8; height: 8; radius: 4; anchors.verticalCenter: parent.verticalCenter
                                color: root.discordState === "Connected" ? Theme.green : root.discordState.indexOf("Needs") === 0 ? Theme.amber : Theme.faint }
                            Text { text: root.discordState; color: Theme.muted; font.pixelSize: 12 }
                        }
                        Timer { interval: 2000; repeat: true; running: root.visible && root.sectionName === "Integrations & APIs" && discordOn.checked
                            onTriggered: root.discordState = Backend.discordStatus() }
                    }
                    Caption { text: "WINDOWS"; Layout.topMargin: 8 }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Offer MediaVault in “Open with”"
                        hint: ".mp4  .mkv  .avi"
                        checked: Backend.fileTypesOn()       // what Windows has now, not a remembered guess
                        onToggled: Backend.setFileTypes(checked)
                    }
                }

                // Streaming
                ColumnLayout {
                    visible: root.sectionName === "Streaming"
                    Layout.fillWidth: true
                    spacing: 10
                    Heading { title: "Streaming"; sub: "Watch on a phone, tablet or TV. MediaVault serves the files from this PC; nothing is uploaded anywhere."; Layout.rightMargin: 48 }

                    Caption { text: "ANY BROWSER ON THIS WI-FI" }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Share the library on this network"
                        hint: "Anyone on your network who has the link can watch. The link gets a new secret every time you switch this on, and sharing is off again when MediaVault restarts."
                        checked: Backend.streamUrl !== ""
                        onToggled: Backend.setStreaming(checked)
                    }
                    Rectangle {
                        visible: Backend.streamUrl !== ""
                        Layout.fillWidth: true
                        implicitHeight: linkRow.implicitHeight + 20
                        radius: 10; color: Theme.slate; border.color: Theme.line
                        RowLayout {
                            id: linkRow
                            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 10 }
                            spacing: 8
                            Text { Layout.fillWidth: true; text: Backend.streamUrl; color: "#FFFFFF"; font.family: Theme.mono; font.pixelSize: 11; elide: Text.ElideMiddle }
                            GlassButton { small: true; label: "Copy link"; onClicked: Backend.copyText(Backend.streamUrl) }
                            GlassButton { small: true; label: "Open"; onClicked: Backend.openStream() }
                        }
                    }

                    // ---- away from home: your own devices through Tailscale, with the guide right here
                    Caption { text: "AWAY FROM HOME (REMOTE ACCESS)" }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 12
                        text: "Watch from your iPhone or another computer anywhere, through Tailscale: a free app that links your own devices into a private, encrypted network. Nothing is opened to the internet, and your router needs no changes. This PC must be on, with MediaVault open." }
                    component Step: Rectangle {
                        id: step
                        property int n: 1
                        property bool done: false
                        property string title: ""
                        property string body: ""
                        default property alias extra: stepExtra.data
                        Layout.fillWidth: true
                        implicitHeight: stepCol.implicitHeight + 24
                        radius: 12; color: Theme.slate; border.color: done ? "#4030D158" : Theme.line
                        Behavior on border.color { ColorAnimation { duration: 200 * Theme.motion } }
                        Rectangle {
                            id: badge
                            x: 12; y: 12; width: 26; height: 26; radius: 13
                            color: step.done ? Theme.green : "transparent"; border.color: step.done ? Theme.green : Theme.muted; border.width: 1.5
                            Behavior on color { ColorAnimation { duration: 200 * Theme.motion } }
                            Text { anchors.centerIn: parent; text: step.done ? "\u2713" : step.n; color: step.done ? "#000000" : Theme.text
                                font.pixelSize: 12; font.weight: Font.Bold }
                        }
                        ColumnLayout {
                            id: stepCol
                            anchors { left: badge.right; leftMargin: 12; right: parent.right; rightMargin: 12; top: parent.top; topMargin: 12 }
                            spacing: 6
                            Text { Layout.fillWidth: true; text: step.title; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.Bold; wrapMode: Text.Wrap }
                            Text { Layout.fillWidth: true; visible: step.body !== ""; text: step.body; color: Theme.faint; font.pixelSize: 12; wrapMode: Text.Wrap }
                            ColumnLayout { id: stepExtra; Layout.fillWidth: true; spacing: 8
                                visible: { for (var i = 0; i < children.length; i++) if (children[i].visible) return true; return false } }
                        }
                    }
                    Step {
                        n: 1; done: root.ts.installed === true
                        title: "Install Tailscale on this PC"
                        body: done ? "Installed." : "Download it from tailscale.com and run the installer."
                        Row { visible: root.ts.installed !== true; spacing: 8
                            GlassButton { small: true; label: "Get Tailscale for Windows"; onClicked: Backend.openLink("https://tailscale.com/download/windows") }
                            GlassButton { small: true; label: "Check again"; onClicked: Backend.refreshRemote() } }
                    }
                    Step {
                        n: 2; done: root.ts.running === true
                        title: "Sign in to Tailscale on this PC"
                        body: done ? "Signed in" + (root.ts.ip ? " \u00B7 this PC is " + (root.ts.name || root.ts.ip) : "") + "."
                                   : "Click the Tailscale icon by the clock and sign in with Google, Microsoft, Apple or GitHub. It is free for personal use."
                        Row { visible: root.ts.running !== true; spacing: 8
                            GlassButton { small: true; label: "Check again"; onClicked: Backend.refreshRemote() } }
                    }
                    Step {
                        n: 3
                        title: "Install Tailscale on your iPhone (or other computer)"
                        body: "Get Tailscale from the App Store (or tailscale.com for a computer) and sign in with the same account as on this PC. Leave it connected (the switch in the app)."
                        Row { spacing: 8
                            GlassButton { small: true; label: "App Store page"; onClicked: Backend.openLink("https://apps.apple.com/app/tailscale/id1470499037") }
                            GlassButton { small: true; label: "Other devices"; onClicked: Backend.openLink("https://tailscale.com/download") } }
                    }
                    Step {
                        n: 4; done: root.remote.passwordSet === true
                        title: done ? "Password set" : "Set a password"
                        body: "Your devices sign in with it once; they stay signed in. At least 8 characters. Five wrong tries lock that device out for 10 minutes."
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Field { id: remotePass; Layout.fillWidth: true; echoMode: TextInput.Password
                                placeholderText: root.remote.passwordSet ? "New password (to change it)" : "Password"
                                onAccepted: savePass.clicked() }
                            GlassButton { id: savePass; small: true; label: "Save"; enabled: remotePass.text.length > 0
                                onClicked: { var err = Backend.setStreamPassword(remotePass.text); if (err === "") { remotePass.text = ""; passErr.text = "" } else passErr.text = err } }
                        }
                        Text { id: passErr; visible: text !== ""; color: Theme.red; font.pixelSize: 12 }
                    }
                    Step {
                        n: 5; done: root.remote.on === true
                        title: "Turn on Remote access"
                        body: "MediaVault then listens for your Tailscale devices too, and starts doing so whenever it opens. If Windows asks whether MediaVault may use networks, allow it."
                        Toggle { Layout.fillWidth: true; text: "Remote access"; enabled: root.remote.passwordSet === true
                            hint: root.remote.passwordSet ? "Your Tailscale devices, after signing in" : "Set a password first (step 4)"
                            checked: root.remote.wanted === true; onToggled: Backend.setRemoteAccess(checked) }
                    }
                    Step {
                        n: 6; done: false
                        title: "Open it on your phone"
                        body: root.remote.url
                              ? "Scan this with the iPhone's Camera (Tailscale connected), sign in, then Share \u203A Add to Home Screen: MediaVault opens like an app."
                              : "The address appears here once Tailscale is signed in on this PC."
                        RowLayout {
                            visible: (root.remote.url || "") !== ""
                            Layout.fillWidth: true
                            spacing: 14
                            Rectangle { Layout.preferredWidth: 132; Layout.preferredHeight: 132; radius: 10; color: "#FFFFFF"
                                visible: (root.remote.qr || "") !== ""
                                Image { anchors.fill: parent; anchors.margins: 6; source: root.remote.qr || ""; smooth: false; fillMode: Image.PreserveAspectFit } }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 6
                                Text { Layout.fillWidth: true; text: root.remote.url || ""; color: "#FFFFFF"; font.family: Theme.mono; font.pixelSize: 12; elide: Text.ElideMiddle }
                                Row { spacing: 8
                                    GlassButton { small: true; label: "Copy address"; onClicked: Backend.copyText(root.remote.url) }
                                    GlassButton { small: true; label: "New link"; tip: "Signs out every device; they sign in again with the password"
                                        visible: root.remote.on === true; onClicked: Backend.newRemoteLink() } }
                                Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                                    text: root.remote.on ? "On a computer: open the address in any browser while Tailscale is connected." : "Turn on Remote access (step 5) for this address to work." }
                            }
                        }
                    }

                    // ---- converting: files a browser cannot play, or too big for a home upload
                    Caption { text: "CONVERTING AS IT PLAYS" }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 12
                        text: "An iPhone cannot play MKV and some sound formats, and a 4K file is too big for most home uploads. With ffmpeg, MediaVault converts such a video as it plays (with your graphics card when it can): pick Original, 1080p, 720p or 480p under the video. Away from home it starts at 720p; a file the phone cannot play starts at 1080p." }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        Rectangle { width: 10; height: 10; radius: 5; color: root.remote.ffmpeg ? Theme.green : Theme.amber }
                        Text { Layout.fillWidth: true; color: Theme.text; font.pixelSize: 13
                            text: root.remote.ffmpeg ? "ffmpeg is installed: converting is on" : "ffmpeg is not installed (about 130 MB)" }
                        Spinner { visible: root.ffmpegBusy; running: visible; size: 16; color: Theme.blue }
                        GlassButton { small: true; visible: !root.remote.ffmpeg; enabled: !root.ffmpegBusy; label: root.ffmpegBusy ? "Downloading\u2026" : "Install ffmpeg"
                            onClicked: { root.ffmpegBusy = true; Backend.updateComponent("ffmpeg") } }
                    }

                    Caption { text: "AIRPLAY AND CHROMECAST" }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 12
                        text: "Send a title to an Apple TV, an AirPlay 2 TV, or a Chromecast / Google TV. Use Play on\u2026 in View More, or Cast in the player. MP4, MOV and WebM play everywhere; MKV and AVI may not (Apple TV refuses them)." }
                    RowLayout {
                        visible: !(root.castLibs.chromecast && root.castLibs.airplay)
                        Layout.fillWidth: true
                        Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.amber; font.pixelSize: 12
                            text: "Needs two small add-ons (pyatv for AirPlay, pychromecast for Chromecast)." }
                        GlassButton { small: true; label: "Install"; onClicked: Backend.installCastSupport() }
                    }
                    Row {
                        spacing: 8
                        GlassButton { small: true; label: root.searching ? "Searching\u2026" : "Find devices"; glyph: "\u2315"
                            onClicked: { root.searching = true; Backend.findDevices() } }
                    }
                    Repeater {
                        model: root.castDevices
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: 48
                            radius: 10; color: Theme.slate; border.color: Theme.line
                            RowLayout {
                                anchors { fill: parent; leftMargin: 12; rightMargin: 12 }
                                spacing: 10
                                SettingsIcon { kind: "streaming"; tint: modelData.kind === "AirPlay" ? "#8E8E93" : "#4285F4" }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 1
                                    Text { text: modelData.name; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.Bold }
                                    Text { text: modelData.kind + (modelData.model ? "  \u00B7  " + modelData.model : ""); color: Theme.faint; font.pixelSize: 11 }
                                }
                            }
                        }
                    }
                    Text { visible: !root.searching && root.castDevices.length === 0; text: "No devices found yet."; color: Theme.faint; font.pixelSize: 12 }
                }

                // Help
                ColumnLayout {
                    visible: root.sectionName === "Help"
                    Layout.fillWidth: true
                    spacing: 10
                    Heading { title: "Help"; sub: "Keyboard shortcuts and tips. Hover any button for a moment to see what it does."; Layout.rightMargin: 48 }
                    Rectangle {                                   // the first-start tour, again
                        Layout.fillWidth: true
                        implicitHeight: 64; radius: 12; color: Theme.slate; border.color: Theme.line
                        RowLayout {
                            anchors { fill: parent; leftMargin: 14; rightMargin: 14 }
                            spacing: 12
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                Text { text: "Tour of MediaVault"; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.Bold }
                                Text { Layout.fillWidth: true; text: "The walk-through from your first start: tabs, search, View More, Insights and Settings."; color: Theme.faint; font.pixelSize: 12; wrapMode: Text.Wrap }
                            }
                            GlassButton { small: true; label: "Take the tour"; onClicked: root.tourAsked() }
                        }
                    }
                    component Keycap: Rectangle {
                        property string k
                        implicitWidth: Math.max(28, capText.implicitWidth + 16); implicitHeight: 28; radius: 7
                        gradient: Gradient { GradientStop { position: 0; color: "#3A3A3C" } GradientStop { position: 1; color: "#2C2C2E" } }
                        border.color: "#4DFFFFFF"
                        Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 3; radius: 7; color: "#1C1C1E"; opacity: 0.8 }
                        Text { id: capText; anchors.centerIn: parent; anchors.verticalCenterOffset: -1; text: parent.k; color: "#FFFFFF"; font.pixelSize: 12; font.weight: Font.Bold }
                    }
                    component ShortcutRow: RowLayout {
                        id: sr
                        property var keys: []
                        property string what
                        Layout.fillWidth: true
                        spacing: 4
                        Repeater { model: sr.keys; Keycap { k: modelData } }
                        Text { Layout.fillWidth: true; Layout.leftMargin: 8; text: sr.what; color: "#D9FFFFFF"; font.pixelSize: 12; wrapMode: Text.Wrap }
                    }
                    component ShortcutCard: Rectangle {
                        id: sc
                        property string title
                        property var rows: []
                        Layout.fillWidth: true
                        implicitHeight: cardCol.implicitHeight + 28
                        radius: 12; color: Theme.slate; border.color: Theme.line
                        ColumnLayout {
                            id: cardCol
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 }
                            spacing: 8
                            Text { text: sc.title; color: "#FFFFFF"; font.pixelSize: 13; font.weight: Font.Bold }
                            GridLayout {
                                Layout.fillWidth: true
                                columns: body.width > 600 ? 2 : 1
                                columnSpacing: 18; rowSpacing: 8
                                Repeater { model: sc.rows; ShortcutRow { keys: modelData[0]; what: modelData[1] } }
                            }
                        }
                    }
                    ShortcutCard {
                        title: "In the player"
                        rows: [[["Space"], "Play / pause"], [["\u2190", "\u2192"], "Back / forward 10 seconds"],
                               [["\u2191", "\u2193"], "Volume up / down (or scroll)"], [["Drag the line"], "Scrub; move up while dragging to slow down"], [["M"], "Mute"], [["S"], "Subtitles on / off"],
                               [["[", "]"], "Slower / faster (\\ resets)"], [["Z", "X"], "Subtitles earlier / later"],
                               [["\u2212", "="], "Audio earlier / later (lip sync)"],
                               [["Tab"], "Skip intro, or skip credits"], [["Enter"], "Next episode now"],
                               [["I"], "Mark intro start, then end"], [["O"], "Mark where the credits start"],
                               [["F"], "Full screen (or double-click, or click the mouse wheel)"], [["P"], "Picture in picture"], [["B"], "Black out other screens"], [["N"], "Reduce loud sounds"], [["U"], "Next upscaling level"],
                               [["V"], "VR view"], [["C"], "Frame as box art"], [["Shift", "C"], "Frame as fanart"],
                               [["Esc"], "Close menu, leave PiP, or back"]]
                    }
                    ShortcutCard {
                        title: "In the library"
                        rows: [[["Ctrl", "F"], "Search"], [["Esc"], "Clear search, close a window"],
                               [["Double-click"], "A tab: rename it"], [["Right-click"], "A tab: rename it"]]
                    }
                    Caption { text: "TIPS" }
                    Repeater {
                        model: [
                            "Click a poster to open its 3D box. Drag the box to spin it; Box art lets you set your own front, spine, back and disc.",
                            "Shelf view shows your library as DVD spines. Put a Movie-spine.jpg next to a film to use a real spine scan.",
                            "Series: press O in the player where the credits start once, and every episode jumps to the next one there.",
                            "Library Status finds copies you have twice, gaps in seasons and titles without covers. It never deletes anything.",
                            "Animated colours (Appearance) tint the page from the poster you hover. The Custom theme lets you pick your own two colours.",
                            "New drive or new computer? Settings › Library › Backup & Move takes your whole library along."
                        ]
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10
                            Rectangle { Layout.alignment: Qt.AlignTop; Layout.topMargin: 5; width: 6; height: 6; radius: 3; color: Theme.blue }
                            Text { Layout.fillWidth: true; text: modelData; color: "#D9FFFFFF"; font.pixelSize: 12; wrapMode: Text.Wrap; lineHeight: 1.3 }
                        }
                    }
                }

                // Components: every tool MediaVault uses, its version here, and updates (MediaVault itself from GitHub)
                ColumnLayout {
                    visible: root.sectionName === "About & Updates"
                    Layout.fillWidth: true
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.rightMargin: 48
                        spacing: 12
                        Heading { title: "Updates"; sub: "The tools MediaVault is built on, the versions on this PC, and whether newer ones exist. Updates install here, without a setup wizard, and each one can be rolled back." }
                        GlassButton { Layout.alignment: Qt.AlignBottom; small: true; label: root.checking ? "Checking\u2026" : "Check now"
                            enabled: !root.checking; opacity: enabled ? 1 : 0.5
                            onClicked: { root.checking = true; Backend.checkComponents() } }
                        GlassButton {
                            Layout.alignment: Qt.AlignBottom
                            small: true; primary: Backend.updateCount > 0
                            label: Backend.updateCount > 0 ? "Update all (" + Backend.updateCount + ")" : "Update all"
                            enabled: Backend.updateCount > 0 && root.downloading < 0; opacity: enabled ? 1 : 0.45
                            tip: "Video engines, shader and packages first, then MediaVault itself (it closes and reopens)"
                            onClicked: Backend.updateAll()
                        }
                    }

                    // MediaVault itself
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: appCol.implicitHeight + 28
                        radius: 14; color: Theme.slate; border.color: root.appRow.status === "update" ? Theme.green : Theme.line
                        RowLayout {
                            id: appCol
                            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 14 }
                            spacing: 14
                            Image { Layout.preferredWidth: 64; Layout.preferredHeight: 64; source: "brand/icon-128.png"; sourceSize: Qt.size(128, 128); smooth: true; mipmap: true }   // the app icon
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                Text { text: "MediaVault Collector " + root.appInfo.version; color: Theme.text; font.pixelSize: 15; font.weight: Font.Bold }
                                Text {
                                    Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: 12
                                    color: root.appRow.status === "update" ? Theme.green : root.appRow.status === "error" ? Theme.amber : Theme.muted
                                    text: root.downloading >= 0 && root.downloading < 1 ? "Downloading version " + root.appRow.latest + "\u2026 " + Math.round(root.downloading * 100) + "%"
                                        : root.downloading >= 1 ? "Installing\u2026 MediaVault closes now and opens again by itself in a moment."
                                        : root.checking ? "Checking GitHub for a newer version\u2026"
                                        : root.appRow.status === "update" ? "Version " + root.appRow.latest + " is available."
                                        : root.appRow.status === "error" ? "Could not reach GitHub. Check your connection and try again."
                                        : root.appRow.latest ? "Up to date. Latest release on GitHub: " + root.appRow.latest + "."
                                        : "Releases: github.com/" + root.appInfo.repo
                                }
                                Rectangle {    // download progress
                                    visible: root.downloading >= 0 && root.downloading < 1
                                    Layout.fillWidth: true; Layout.topMargin: 4; height: 4; radius: 2; color: "#26FFFFFF"
                                    Rectangle { width: parent.width * Math.max(0, root.downloading); height: parent.height; radius: 2; color: Theme.green
                                        Behavior on width { NumberAnimation { duration: 150 * Theme.motion } } }
                                }
                            }
                            // one button for the notes: what an update brings, or what your version brought
                            GlassButton { id: previewBtn; small: true; visible: root.downloading < 0
                                label: "What\u2019s new"
                                tip: root.appRow.status === "update" ? "See what version " + root.appRow.latest + " brings before installing"
                                                                     : "What changed in the version you have, with a link to every release"
                                onClicked: { root.whatsNewFrom = previewBtn
                                    if (root.appRow.status === "update") Backend.previewUpdate(); else Backend.currentNotes() } }
                            GlassButton { small: true; visible: root.appRow.status === "update" && root.downloading < 0
                                primary: true; label: root.appInfo.installed ? "Download & install" : "Get it on GitHub"
                                onClicked: root.appInfo.installed ? Backend.installAppUpdate(root.appRow.setup || "", root.appRow.setup ? root.appRow.setup.split("/").pop() : "")
                                                                  : Backend.openLink(root.appRow.page || root.appInfo.page) }
                            GlassButton {      // two clicks: going back a version is not something to do by accident
                                id: appBack
                                property bool asking: false
                                small: true
                                visible: (root.appRow.previous || "") !== "" && root.downloading < 0
                                label: asking ? "Install " + root.appRow.previous + "?" : "Roll back"
                                glyphColor: Theme.amber
                                tip: "Install MediaVault " + root.appRow.previous + " again, the same way as an update. Your library stays."
                                onClicked: {
                                    if (!asking) { asking = true; appBackReset.restart(); return }
                                    asking = false
                                    Backend.installAppUpdate(root.appRow.previousSetup, root.appRow.previousName)
                                }
                                Timer { id: appBackReset; interval: 4000; onTriggered: appBack.asking = false }
                            }
                        }
                    }

                    // which releases you are offered (utils/components.py CHANNELS)
                    Caption { text: "UPDATE CHANNEL"; Layout.topMargin: 10 }
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: chanCol.height + 8
                        radius: 14; color: Theme.slate; border.color: Theme.line
                        Column {
                            id: chanCol
                            x: 4; y: 4; width: parent.width - 8
                            Repeater {
                                model: root.channels.channels || []
                                Rectangle {
                                    id: chan
                                    readonly property bool on: modelData.id === root.channels.current
                                    width: chanCol.width; height: 58; radius: 11
                                    color: on ? Qt.rgba(1, 1, 1, 0.09) : chanArea.containsMouse ? Theme.fill : "transparent"
                                    Rectangle {
                                        id: radio
                                        x: 14; anchors.verticalCenter: parent.verticalCenter
                                        width: 20; height: 20; radius: 10
                                        color: chan.on ? Theme.blue : "transparent"
                                        border.color: chan.on ? Theme.blue : Theme.faint; border.width: 1.5
                                        Rectangle { anchors.centerIn: parent; width: 8; height: 8; radius: 4; color: Theme.onBlue; visible: chan.on }
                                    }
                                    Column {
                                        anchors { left: radio.right; leftMargin: 14; right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                                        spacing: 2
                                        Text { text: modelData.name; color: Theme.text; font.pixelSize: 14; font.weight: Font.DemiBold }
                                        Text { width: parent.width; text: modelData.about; color: Theme.faint; font.pixelSize: 12; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight }
                                    }
                                    MouseArea { id: chanArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        onClicked: if (!chan.on) { Backend.setSetting("update_channel", modelData.id); root.channels = Backend.updateChannels()
                                            root.checking = true; Backend.checkComponents() } }
                                }
                            }
                        }
                    }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                        text: "Switching back to Stable keeps the version you have until a newer finished release comes out. To go back sooner, use Roll back." }

                    // the parts it is built on: folded away, with a count when one has something to install
                    Rectangle {
                        Layout.fillWidth: true; Layout.topMargin: 8
                        implicitHeight: 52; radius: 14
                        color: foldArea.containsMouse ? Theme.fillHover : Theme.slate; border.color: Theme.line
                        MouseArea { id: foldArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: { root.compsOpen = !root.compsOpen; Backend.setSetting("components_open", root.compsOpen ? "1" : "0") } }
                        Text { id: chevron; x: 18; anchors.verticalCenter: parent.verticalCenter; text: "\u203A"; color: Theme.muted; font.pixelSize: 22
                            rotation: root.compsOpen ? 90 : 0
                            Behavior on rotation { NumberAnimation { duration: 200 * Theme.motion; easing.type: Easing.OutCubic } } }
                        Text { id: foldTitle; x: 40; anchors.verticalCenter: parent.verticalCenter; text: "What MediaVault uses"; color: Theme.text; font.pixelSize: 14; font.weight: Font.DemiBold }
                        Badge { count: root.waiting; anchors { left: foldTitle.right; leftMargin: 10; verticalCenter: parent.verticalCenter } }
                        Toggle { visible: root.compsOpen; anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                            text: "Hide up to date"; checked: root.hideOk
                            onToggled: { root.hideOk = checked; Backend.setSetting("components_hide_ok", checked ? "1" : "0") } }
                    }
                    Text { visible: root.compsOpen && root.hideOk && root.waiting === 0; Layout.leftMargin: 14; color: Theme.faint; font.pixelSize: 12
                        text: root.checking ? "Checking\u2026" : "Everything is up to date." }
                    Repeater {
                        model: !root.compsOpen ? [] : root.comps.slice(1).filter(function(c) { return !root.hideOk || root.canAct(c) || c.status === "error" || c.rollbackPending === true })
                        Rectangle {
                            id: compRow
                            Layout.fillWidth: true
                            implicitHeight: 56
                            radius: 12; color: Theme.slate; border.color: Theme.line
                            readonly property bool canAct: root.canAct(modelData)
                            RowLayout {
                                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 14; rightMargin: 10 }
                                spacing: 12
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 1
                                    Text { text: modelData.name; color: Theme.text; font.pixelSize: 13; font.weight: Font.DemiBold }
                                    Text { Layout.fillWidth: true; text: modelData.role; color: Theme.faint; font.pixelSize: 11; elide: Text.ElideRight }
                                }
                                Column {
                                    Layout.preferredWidth: 150
                                    spacing: 1
                                    Text { width: parent.width; horizontalAlignment: Text.AlignRight; elide: Text.ElideLeft
                                        text: modelData.installed || "\u2014"; color: Theme.soft; font.family: Theme.mono; font.pixelSize: 11 }
                                    Text { width: parent.width; horizontalAlignment: Text.AlignRight; visible: modelData.status === "update"
                                        text: "\u2192 " + modelData.latest; color: Theme.green; font.family: Theme.mono; font.pixelSize: 11 }
                                }
                                // status: up to date, update available, missing, optional, built in
                                Rectangle {
                                    readonly property var look: modelData.kind === "bundled" && modelData.status !== "missing" ? ["Built in", Theme.faint]
                                        : ({ ok: ["Up to date", Theme.green], update: ["Update", Theme.green], missing: ["Missing", Theme.red],
                                             optional: ["Not installed", Theme.faint], error: ["Unknown", Theme.amber] })[modelData.status] || ["", Theme.faint]
                                    Layout.preferredWidth: 96
                                    implicitHeight: 22; radius: 11
                                    color: "transparent"; border.color: look[1]; opacity: 0.9
                                    Text { anchors.centerIn: parent; text: parent.look[0]; color: parent.look[1]; font.pixelSize: 10; font.weight: Font.Bold }
                                }
                                // roll back: the version from before the last update (or, once asked, restart to finish)
                                GlassButton {
                                    small: true
                                    visible: modelData.rollbackPending === true || (modelData.previous || "") !== ""
                                    label: modelData.rollbackPending ? "Restart to finish" : "Roll back"
                                    tip: modelData.rollbackPending ? "MediaVault puts back " + modelData.previous + " as it starts"
                                                                   : "Go back to " + modelData.previous
                                    glyphColor: Theme.amber
                                    onClicked: modelData.rollbackPending ? Backend.restartApp() : Backend.rollbackComponent(modelData.id)
                                }
                                Item {
                                    Layout.preferredWidth: 84; implicitHeight: 30
                                    GlassButton { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; small: true; visible: compRow.canAct
                                        label: modelData.status === "update" ? "Update" : "Install"
                                        onClicked: Backend.updateComponent(modelData.id) }
                                }
                            }
                        }
                    }
                    Text { visible: root.compsOpen; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                        text: root.appInfo.installed ? "Python and its packages are built into MediaVault and update with it. libmpv, libVLC and the shader update on their own, into your MediaVault folder."
                                                     : "Running from source: Update uses pip for Python packages. libmpv, libVLC and the shader download into bin/." }
                }

                // Advanced
                ColumnLayout {
                    visible: root.sectionName === "Advanced"
                    Layout.fillWidth: true
                    spacing: 12
                    Heading { title: "Advanced"; sub: "For building and testing MediaVault itself. You do not need anything here to use it."; Layout.rightMargin: 48 }
                    Toggle {
                        Layout.fillWidth: true
                        text: "Developer mode"
                        hint: "Adds the Nightly channel under Updates. Turning this off puts you back on Stable if you were on Nightly."
                        checked: root.developer
                        onToggled: { root.developer = checked; Backend.setSetting("developer_mode", checked ? "1" : "0"); root.channels = Backend.updateChannels() }
                    }
                }

                // Backups
                ColumnLayout {
                    visible: root.sectionName === "Backups"
                    Layout.fillWidth: true
                    spacing: 10
                    Heading { title: "Backup & Move"; sub: "Keep your library safe, or take it to a new drive or computer. Your video files are never changed."; Layout.rightMargin: 48 }
                    Rectangle {                  // one card, three jobs
                        Layout.fillWidth: true
                        implicitHeight: jobs.implicitHeight
                        radius: 14; color: Theme.slate; border.color: Theme.line
                        ColumnLayout {
                            id: jobs
                            anchors { left: parent.left; right: parent.right }
                            spacing: 0
                            Repeater {
                                model: [["Back up", (root.lastBackup ? "Last backup " + root.lastBackup + ". " : "") + "Happens by itself every week.", [["Back up now", "now"]]],
                                        ["New computer", "Save everything to one file, then open it on the other computer.", [["Open a file\u2026", "open"], ["Save to a file\u2026", "save"]]],
                                        ["New drive or folder", "Copy your videos to the new place, then point to them. Tags, notes and history follow.", [["Change location\u2026", "move"]]]]
                                Item {
                                    Layout.fillWidth: true
                                    implicitHeight: Math.max(66, jobText.implicitHeight + 28)
                                    Rectangle { visible: index > 0; x: 16; width: parent.width - 16; height: 1; color: Theme.line }
                                    ColumnLayout {
                                        id: jobText
                                        anchors { left: parent.left; leftMargin: 16; right: jobButtons.left; rightMargin: 16; verticalCenter: parent.verticalCenter }
                                        spacing: 3
                                        Text { Layout.fillWidth: true; text: modelData[0]; color: Theme.text; font.pixelSize: 14; font.weight: Font.DemiBold; elide: Text.ElideRight }
                                        Text { Layout.fillWidth: true; text: modelData[1]; color: Theme.faint; font.pixelSize: 12; wrapMode: Text.Wrap }
                                    }
                                    Row {
                                        id: jobButtons
                                        anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                                        spacing: 8
                                        Repeater {
                                            model: modelData[2]
                                            GlassButton { small: true; label: modelData[0]
                                                onClicked: ({ now: Backend.backupNow, open: Backend.openBackupFile, save: Backend.exportPortable, move: Backend.movePlaces })[modelData[1]]() }
                                        }
                                    }
                                }
                            }
                        }
                    }
                    Caption { text: "YOUR BACKUPS" }
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 12
                        text: "The newest 8 are kept, with your tags, notes, history, settings and the pictures you chose yourself. Name one to keep it for good." }
                    Repeater {
                        model: root.backups
                        Rectangle {
                            id: bk
                            Layout.fillWidth: true
                            implicitHeight: 56
                            radius: 10; color: Theme.slate; border.color: editing ? Theme.blue : Theme.line
                            property bool editing: false
                            property bool asking: false              // Delete takes two clicks
                            function save() { if (Backend.renameBackup(modelData.file, nameEdit.text)) root.backups = Backend.backups(); editing = false }
                            RowLayout {
                                anchors { fill: parent; leftMargin: 14; rightMargin: 8 }
                                spacing: 8
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2
                                    visible: !bk.editing
                                    Row {
                                        id: nameRow
                                        Layout.fillWidth: true
                                        spacing: 6
                                        Text { text: modelData.name || modelData.when; color: Theme.text; font.pixelSize: 13; font.weight: Font.DemiBold
                                            width: Math.min(implicitWidth, nameRow.width - 50); elide: Text.ElideRight }
                                        Rectangle { visible: modelData.name !== ""; width: keptText.implicitWidth + 10; height: 16; radius: 4
                                            anchors.verticalCenter: parent.verticalCenter
                                            color: "transparent"; border.color: Theme.green
                                            Text { id: keptText; anchors.centerIn: parent; text: "KEPT"; color: Theme.green; font.family: Theme.mono; font.pixelSize: 8; font.weight: Font.Bold } }
                                    }
                                    Text { text: (modelData.name ? modelData.when + "  \u00B7  " : "") + modelData.size + (modelData.note ? "  \u00B7  " + modelData.note : ""); color: Theme.faint; font.pixelSize: 11 }
                                }
                                Field {
                                    id: nameEdit
                                    visible: bk.editing
                                    Layout.fillWidth: true
                                    placeholderText: "A name, like Before the cleanup (empty: no name)"
                                    onAccepted: bk.save()
                                    Keys.onEscapePressed: bk.editing = false
                                }
                                Row {                      // a Row: hidden buttons take no room
                                    spacing: 8
                                    GlassButton { small: true; visible: bk.editing; primary: true; label: "Save"; onClicked: bk.save() }
                                    GlassButton { small: true; visible: bk.editing; label: "Cancel"; onClicked: bk.editing = false }
                                    GlassButton { small: true; visible: !bk.editing; label: "Rename"
                                        onClicked: { nameEdit.text = modelData.name; bk.editing = true; nameEdit.forceActiveFocus(); nameEdit.selectAll() } }
                                    GlassButton { small: true; visible: !bk.editing; label: "Restore"; onClicked: Backend.restoreBackup(modelData.file) }
                                    GlassButton { small: true; visible: !bk.editing; label: bk.asking ? "Delete it?" : "Delete"; glyphColor: Theme.red
                                        tip: "Delete this backup from disk"
                                        onClicked: {
                                            if (!bk.asking) { bk.asking = true; askReset.restart(); return }
                                            bk.asking = false
                                            if (Backend.deleteBackup(modelData.file)) root.backups = Backend.backups()
                                        }
                                        Timer { id: askReset; interval: 4000; onTriggered: bk.asking = false } }
                                }
                            }
                        }
                    }
                    Text { visible: root.backups.length === 0; text: "No backups yet."; color: Theme.faint; font.pixelSize: 13 }
                }
            }
        }

        // close
        Rectangle {
            anchors { top: parent.top; right: parent.right; margins: 16 }
            width: 34; height: 34; radius: 17
            color: closeArea.containsMouse ? Qt.rgba(1, 1, 1, 0.20) : Theme.fillHover
            scale: closeArea.pressed ? 0.94 : 1
            Behavior on scale { NumberAnimation { duration: 120 * Theme.motion } }
            Text { anchors.centerIn: parent; text: "✕"; color: "#B3FFFFFF"; font.pixelSize: 14 }
            MouseArea { id: closeArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.close() }
        }
    }
}
