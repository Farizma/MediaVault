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
    // Fix actor: the same name on every site, and the ids they already have here; pick the right person
    // editing the page yourself: details, other names, biography (kept; a look-up does not overwrite them)
    property bool editing: false
    property var editFacts: []
    property var labelIdeas: []                    // labels to add: all MediaVault uses, less those on this page
    function refreshLabels() {                     // only suggestions: editing opens even if this fails
        try { labelIdeas = Backend.actorLabels(editFacts.filter(function(f) { return String(f[0]).trim() })) || [] }
        catch (e) { labelIdeas = [] }
    }
    function startEdit() {
        // "?" is an empty field; Born and Died without the age the page adds
        editFacts = (info.facts || []).map(function(f) {
            var v = f[1] === "?" ? "" : /^(Born|Died)$/.test(f[0]) ? String(f[1]).replace(/\s*\(aged? \d+\)$/, "") : f[1]
            return [f[0], v]
        })
        if (!editFacts.length) editFacts = [["", ""]]
        refreshLabels()
        aliasEdit.text = (info.aliases || []).join(", ")
        bioEdit.text = info.bio || ""
        editing = true
    }
    function setFact(i, part, v) { editFacts[i][part] = v; if (part === 0) refreshLabels() }   // in place: fields keep focus
    function addFact(label) {
        editFacts = editFacts.filter(function(f) { return String(f[0]).trim() || String(f[1]).trim() }).concat([[label, ""]])
        refreshLabels()
    }
    function saveEdit() {
        var facts = editFacts.filter(function(f) { return String(f[0]).trim() && String(f[1]).trim() })
        var names = aliasEdit.text.split(",").map(function(x) { return x.trim() }).filter(function(x) { return x })
        page = Backend.editActor(page.id, page.name, { facts: facts, aliases: names, bio: bioEdit.text })
        editing = false
    }
    property bool fixing: false
    property string fixStep: "search"        // "search": pick matches; "choose": each part from any of them
    property var picks: []
    property var details: []                  // what each pick says (step 2)
    property bool detailing: false
    property bool searching: false
    property var found: []
    property var searchErrors: []
    property string token: ""
    function isPicked(r) { return picks.some(function(p) { return p.pid === r.pid }) }
    function togglePick(r) {
        picks = isPicked(r) ? picks.filter(function(p) { return p.pid !== r.pid }) : picks.concat([r])
    }
    function toChoose() {
        fixStep = "choose"; detailing = true; details = []
        token = String(Date.now())
        Backend.actorDetails(token, picks)
    }
    function applyChoice(choice) {
        page = Backend.applyActor(page.id, page.name, choice)
        photo = page.photo || ""
        fixing = false; fixStep = "search"; picks = []; details = []
        loading = false
    }
    function startFix() {
        fixStep = "search"; picks = []; details = []
        fixing = true
        fixField.text = page.name
        search()
    }
    function search() {
        token = String(Date.now()); searching = true; found = []; searchErrors = []
        Backend.actorSearch(token, fixField.text, page.id)
    }
    signal openTitle(string key)
    signal photoAsked(var id, string name, string url, string path, var fullArea, var faceArea, var from)   // the photo editor
    function photoSaved(photoUrl, faceUrl) {        // back from the editor: show the new photo and face at once
        photo = ""; photo = photoUrl
        page = Object.assign({}, page, { face: "", framed: true })
        page = Object.assign({}, page, { face: faceUrl })
    }
    component Caption: Text { color: Theme.faint; font.family: Theme.mono; font.pixelSize: 11; font.letterSpacing: 0.8 }

    function show(id, name, source) {
        fixing = false; editing = false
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
        function onActorDetailsReady(token, out) {
            if (token !== root.token) return
            root.detailing = false
            var info = root.page.info || {}
            var now = { pid: root.page.id, name: root.page.name, label: "Now", source: root.page.source, now: true, local: true,
                        photo: root.photo || root.page.face || "", bio: info.bio || "", facts: info.facts || [],
                        aliases: info.aliases || [], links: info.links || [] }
            root.details = [now].concat(out)
        }
        function onActorSearchReady(token, out) {
            if (token !== root.token) return
            root.searching = false
            root.found = out.results || []
            root.searchErrors = out.errors || []
        }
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
    ColumnLayout {                                     // Fix actor, step 2
        Layout.fillWidth: true
        visible: root.fixing && root.fixStep === "choose"
        spacing: 10
        Text { text: "Choose what their page shows"; color: Theme.text; font.pixelSize: 15; font.weight: Font.Bold }
        Text { visible: root.detailing; text: "Looking up each match\u2026"; color: Theme.faint; font.pixelSize: 12 }
        ActorChoose {
            Layout.fillWidth: true
            visible: !root.detailing && root.details.length > 0
            sources: root.details
            onBack: root.fixStep = "search"
            onApply: (choice) => root.applyChoice(choice)
        }
    }
    RowLayout {
        Layout.fillWidth: true
        visible: !(root.fixing && root.fixStep === "choose")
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
                GlassButton { id: changeBtn; Layout.fillWidth: true; small: true; label: "Change photo"
                    tip: "Choose a picture, then frame it for this page and for their face in Cast"
                    onClicked: { var f = Backend.chooseActorPicture(root.page.name)
                        if (f.path) root.photoAsked(root.page.id, root.page.name, f.url, f.path, [], [], changeBtn) } }
                GlassButton { id: cropBtn; small: true; label: "Crop"
                    visible: root.photo !== "" || (root.page.face || "") !== ""
                    tip: "Frame their photo again: the whole area here, and just the face for Cast"
                    onClicked: { var s = Backend.actorPhotoSource(root.page.id, root.page.name)
                        if (s.path) root.photoAsked(root.page.id, root.page.name, s.url, s.path, s.full, s.face, cropBtn) } }
                GlassButton { small: true; label: "Fix"; tip: "Wrong person, or details missing? Search every site and pick the right one"
                    active: root.fixing; onClicked: root.fixing ? root.fixing = false : root.startFix() }
                GlassButton { small: true; label: "↻"; tip: "Look up their details again"
                    visible: root.page.source !== "custom"
                    onClicked: { root.loading = true; Backend.loadActor(root.page.id, root.page.name, true) } }
            }
        }

        // ---- Fix actor: search every site, pick who they are (in place of the details while open)
        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            visible: root.fixing
            spacing: 10
            Text { text: "Who is this?"; color: Theme.text; font.pixelSize: 15; font.weight: Font.Bold }
            Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 12
                text: "Pick one match or several, then Next: choose each part of their page (name, photo, biography, details) from any of them. Every title they are in here is linked to the one you choose, also after later scrapes." }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Field { id: fixField; Layout.fillWidth: true; placeholderText: "Name"; onAccepted: root.search() }
                GlassButton { small: true; label: "Search"; onClicked: root.search() }
            }
            Text { visible: root.searching; text: "Searching TMDB, AniList and ThePornDB…"; color: Theme.faint; font.pixelSize: 12 }
            Text { Layout.fillWidth: true; visible: !root.searching && root.searchErrors.length > 0; wrapMode: Text.Wrap
                text: root.searchErrors.join("\n"); color: Theme.amber; font.pixelSize: 11 }
            Text { visible: !root.searching && root.found.length === 0 && root.token !== ""; text: "Nobody found. Try another spelling."
                color: Theme.faint; font.pixelSize: 12 }
            ListView {                                      // 5½ rows at most; the half row says "more below"
                id: foundList
                SmoothWheel { view: foundList; step: 160 }
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(contentHeight, 5 * 72 + 32)
                visible: count > 0
                model: root.found
                spacing: 8
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: foundList.contentHeight > foundList.height ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded }
                delegate: Rectangle {
                    width: foundList.width - (foundList.contentHeight > foundList.height ? 14 : 0)
                    height: 64
                    radius: 12
                    readonly property bool picked: root.isPicked(modelData)
                    color: hitHover.hovered ? Theme.fillHover : Theme.fill
                    border.color: picked ? Theme.blue : hitHover.hovered ? Qt.rgba(1, 1, 1, 0.22) : Theme.line
                    border.width: picked ? 2 : 1
                    scale: hitTap.pressed ? 0.98 : 1
                    Behavior on scale { NumberAnimation { duration: 120 * Theme.motion; easing.type: Easing.OutCubic } }
                    Behavior on border.color { ColorAnimation { duration: 140 * Theme.motion } }
                    Rectangle {
                        id: hitFace
                        x: 10; anchors.verticalCenter: parent.verticalCenter
                        width: 44; height: 44; radius: 22; color: Theme.slate; clip: true
                        Image { anchors.fill: parent; source: modelData.photo; fillMode: Image.PreserveAspectCrop; asynchronous: true
                            sourceSize: Qt.size(88, 88); visible: modelData.photo !== ""; verticalAlignment: Image.AlignTop }
                        Text { anchors.centerIn: parent; visible: modelData.photo === ""; color: "#99FFFFFF"; font.pixelSize: 14; font.weight: Font.Bold
                            text: modelData.name.split(" ").filter(function(w) { return w.length }).slice(0, 2).map(function(w) { return w[0] }).join("") }
                    }
                    Column {
                        anchors { left: hitFace.right; leftMargin: 12; right: srcTag.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
                        spacing: 3
                        Text { width: parent.width; text: modelData.name; color: Theme.text; font.pixelSize: 13; font.weight: Font.DemiBold; elide: Text.ElideRight }
                        Text { width: parent.width; text: modelData.detail || ""; color: Theme.faint; font.pixelSize: 11; elide: Text.ElideRight }
                    }
                    Rectangle {
                        id: srcTag
                        anchors { right: pickDot.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
                        width: srcText.implicitWidth + 12; height: 20; radius: 5
                        color: "transparent"; border.color: modelData.local ? Theme.green : Theme.line
                        Text { id: srcText; anchors.centerIn: parent; text: (modelData.local ? "HERE · " : "") + modelData.label.toUpperCase()
                            color: modelData.local ? Theme.green : Theme.muted; font.family: Theme.mono; font.pixelSize: 9; font.weight: Font.Bold }
                    }
                    Rectangle {                                     // picked
                        id: pickDot
                        anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                        width: 20; height: 20; radius: 10
                        color: parent.picked ? Theme.blue : "transparent"; border.color: parent.picked ? Theme.blue : Theme.line
                        Text { anchors.centerIn: parent; visible: parent.parent.picked; text: "\u2713"; color: "#FFFFFF"; font.pixelSize: 11; font.weight: Font.Bold }
                    }
                    HoverHandler { id: hitHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { id: hitTap; onTapped: root.togglePick(modelData) }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 4
                spacing: 8
                Text { text: root.picks.length === 0 ? "Pick one or more" : root.picks.length + " picked"; color: Theme.faint; font.pixelSize: 12 }
                Item { Layout.fillWidth: true }
                GlassButton { small: true; label: "Cancel"; onClicked: root.fixing = false }
                GlassButton { small: true; primary: true; label: "Next"; enabled: root.picks.length > 0; opacity: enabled ? 1 : 0.45
                    onClicked: root.toChoose() }
            }
        }

        // ---- who they are
        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            visible: !root.fixing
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

            RowLayout {
                Layout.fillWidth: true
                visible: !root.editing
                Item { Layout.fillWidth: true }
                GlassButton { small: true; label: "Edit details"; tip: "Change, add or remove their details, other names and biography"
                    onClicked: root.startEdit() }
            }
            GridLayout {                                    // their details (click one to edit)
                Layout.fillWidth: true
                visible: (root.info.facts || []).length > 0 && !root.editing
                columns: 2
                columnSpacing: 18; rowSpacing: 7
                Repeater {
                    model: (root.info.facts || []).reduce(function(a, f) { return a.concat([[0, f[0]], [1, f[1]]]) }, [])
                    Copyable {
                        Layout.fillWidth: modelData[0] === 1
                        Layout.alignment: Qt.AlignTop
                        text: modelData[0] === 0 ? modelData[1].toUpperCase() : modelData[1]
                        color: modelData[0] === 0 ? Theme.faint : modelData[1] === "?" ? Theme.muted : Theme.text
                        font.pixelSize: modelData[0] === 0 ? 10 : 13
                        font.family: modelData[0] === 0 ? Theme.mono : Qt.application.font.family
                        font.letterSpacing: modelData[0] === 0 ? 0.8 : 0
                        topPadding: modelData[0] === 0 ? 2 : 0
                        wrapMode: Text.Wrap
                    }
                }
            }

            ColumnLayout {                                  // editing: every detail a field of its own
                Layout.fillWidth: true
                visible: root.editing
                spacing: 8
                Caption { text: "DETAILS" }
                Repeater {
                    model: root.editFacts.length
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Field { Layout.preferredWidth: 140; placeholderText: "Label, e.g. Birthplace"; text: root.editFacts[index][0]
                            onTextEdited: root.setFact(index, 0, text) }
                        Field { Layout.fillWidth: true; text: root.editFacts[index][1]
                            placeholderText: /^(Born|Died)$/i.test(root.editFacts[index][0]) ? "A date, e.g. 1990-03-14 or 14 March 1990"
                                           : ({ birthplace: "e.g. Tokyo, Japan", height: "e.g. 160 cm", weight: "e.g. 48 kg",
                                                measurements: "e.g. B84 W58 H86", "cup size": "e.g. D" })[String(root.editFacts[index][0]).toLowerCase()]
                                             || "Value"
                            onTextEdited: root.setFact(index, 1, text) }
                        GlassButton { small: true; label: "\u2715"; tip: "Remove this detail"
                            onClicked: { var f = root.editFacts.slice(); f.splice(index, 1); root.editFacts = f; root.refreshLabels() } }
                    }
                }
                Flow {                                      // one tap adds a detail with that label
                    Layout.fillWidth: true
                    spacing: 6
                    Repeater {
                        model: root.labelIdeas
                        Rectangle {
                            required property string modelData
                            width: ideaText.implicitWidth + 22; height: 26; radius: 13
                            color: ideaHover.hovered ? Qt.rgba(1, 1, 1, 0.12) : Qt.rgba(1, 1, 1, 0.06)
                            border.color: Qt.rgba(1, 1, 1, 0.14)
                            Behavior on color { ColorAnimation { duration: 120 * Theme.motion } }
                            scale: ideaTap.pressed ? 0.95 : 1
                            Behavior on scale { NumberAnimation { duration: 100 * Theme.motion; easing.type: Easing.OutCubic } }
                            Text { id: ideaText; anchors.centerIn: parent; text: "+ " + parent.modelData; color: Theme.text; font.pixelSize: 12 }
                            HoverHandler { id: ideaHover; cursorShape: Qt.PointingHandCursor }
                            TapHandler { id: ideaTap; onTapped: root.addFact(parent.modelData) }
                        }
                    }
                    GlassButton { small: true; label: "+ Other detail"; onClicked: root.addFact("") }
                }
                Caption { text: "OTHER NAMES"; Layout.topMargin: 6 }
                Field { id: aliasEdit; Layout.fillWidth: true; placeholderText: "Separated by commas, e.g. Runa, Luna Sato" }
                Caption { text: "BIOGRAPHY"; Layout.topMargin: 6 }
                Area { id: bioEdit; Layout.fillWidth: true; Layout.preferredHeight: 140; placeholderText: "A few lines about them" }
                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 4
                    spacing: 8
                    Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.faint; font.pixelSize: 11
                        text: "Your changes are kept: a look-up does not overwrite them." }
                    GlassButton { small: true; label: "Cancel"; onClicked: root.editing = false }
                    GlassButton { small: true; primary: true; label: "Save"; onClicked: root.saveEdit() }
                }
            }

            Copyable {
                Layout.fillWidth: true
                visible: (root.info.aliases || []).length > 0 && !root.editing
                text: "Also known as " + (root.info.aliases || []).join(", ")
                color: Theme.faint; font.pixelSize: 12
            }

            ColumnLayout {                                  // biography: a few lines, More shows it all
                Layout.fillWidth: true
                visible: (root.info.bio || "") !== "" && !root.editing
                spacing: 4
                Caption { text: "BIOGRAPHY" }
                Item {                                      // six lines until More; the text in it can be selected
                    Layout.fillWidth: true
                    implicitHeight: root.bioOpen ? bio.implicitHeight : Math.min(bio.implicitHeight, Math.ceil(bioLine.height * 6))
                    clip: true
                    Copyable { id: bio; width: parent.width; text: root.info.bio || ""; color: "#D9FFFFFF" }
                    TextMetrics { id: bioLine; font: bio.font; text: "Hg" }
                }
                Text {
                    visible: bio.implicitHeight > Math.ceil(bioLine.height * 6) + 2 || root.bioOpen
                    text: root.bioOpen ? "Less" : "More"
                    color: Theme.blue; font.pixelSize: 12; font.weight: Font.DemiBold
                    MouseArea { anchors.fill: parent; anchors.margins: -6; cursorShape: Qt.PointingHandCursor; onClicked: root.bioOpen = !root.bioOpen }
                }
            }

            Text {
                Layout.fillWidth: true
                visible: !root.loading && !root.editing && !(root.info.facts || []).length && !(root.info.bio)
                text: root.page.source === "custom" ? "An actor you added. Their page shows your photo and the titles they are in."
                    : root.page.source === "tpdb" || root.page.source === "tmdb" ? "No details found. Their site may need an API key (Settings › Privacy & Services › Integrations)."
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

    // ---- every title of theirs in the vault, newest first (out of the way while choosing)
    ColumnLayout {
        Layout.fillWidth: true
        visible: !(root.fixing && root.fixStep === "choose")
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
