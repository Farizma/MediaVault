import QtQuick
import QtQuick.Window

Window {
    id: win
    visible: true
    width: 1360
    height: 860
    minimumWidth: 960
    minimumHeight: 640
    title: "Media Vault"
    color: Theme.black
    // closing the library window ends Media Vault (the player too). Handled here, not by connecting Python to
    // `closing`: PySide cannot pass the QQuickCloseEvent, so that slot failed and Media Vault stayed running hidden.
    onClosing: Backend.windowClosing()

    Loader {
        id: screen
        anchors { fill: parent; topMargin: moved.height }
        source: Backend.needsSetup ? "Wizard.qml" : "Dashboard.qml"
        onLoaded: if (!Backend.needsSetup) Backend.reload()
        scale: intro.zoom                      // the opening zooms the view in through the vault
        transformOrigin: Item.Center
        visible: !Backend.locked               // nothing of the library shows (or takes keys) while locked
    }
    // the app has a new name (2.0.0 and later): said once per start, until closed, when that version is out (the update
    // check runs a minute after the start). GitHub sends the old address on.
    Rectangle {
        id: moved
        property bool closed: false
        property bool out: false
        Connections { target: Backend; function onComponentsChecked(rows) { moved.out = rows.length > 0 && rows[0].id === "app" && rows[0].status === "update" } }
        width: parent.width
        height: visible ? 52 : 0
        visible: out && !closed && !Backend.needsSetup && !Backend.locked
        color: Theme.blue
        Column {
            anchors { left: parent.left; leftMargin: 24; right: getIt.left; rightMargin: 16; verticalCenter: parent.verticalCenter }
            spacing: 1
            Text { width: parent.width; elide: Text.ElideRight; color: Theme.onBlue; font.pixelSize: 14; font.weight: Font.Bold
                text: "Media Vault is now called MediaVault Collector" }
            Text { width: parent.width; elide: Text.ElideRight; color: Theme.onBlue; opacity: 0.85; font.pixelSize: 12
                text: "Get the latest version from GitHub to keep receiving updates. Your library and settings stay as they are." }
        }
        GlassButton {
            id: getIt
            anchors { right: closeIt.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
            small: true; primary: true; label: "Download from GitHub"
            onClicked: Backend.openLink(Backend.appInfo().page + "/latest")
        }
        GlassButton {
            id: closeIt
            anchors { right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter }
            small: true; label: "\u2715"; tip: "Hide until the next start"
            onClicked: moved.closed = true
        }
    }
    // Privacy lock: sign in first; the vault opens once you have
    LockScreen { anchors.fill: parent; z: 2000 }        // above the vault opening too
    // the opening: the vault spins until the library is loaded, then opens onto the dashboard and zooms in
    VaultIntro {
        id: intro
        anchors.fill: parent
        ready: Backend.startupReady && screen.status === Loader.Ready && !Backend.locked
    }
    // the size it goes back to from maximised (saved between sessions by the app)
    property rect normalGeo: Qt.rect(x, y, width, height)
    function keepNormal() { if (visibility === Window.Windowed) normalGeo = Qt.rect(x, y, width, height) }
    onXChanged: keepNormal()
    onYChanged: keepNormal()
    onWidthChanged: keepNormal()
    onHeightChanged: keepNormal()
    property int restoreTo: Window.Windowed       // minimised for picture in picture: come back as it was
    onVisibilityChanged: if (win.visibility === Window.Minimized) Backend.windowMinimized()     // Settings > Privacy can lock here
    Connections {
        target: Backend
        function onRaiseWindow() {
            if (win.visibility === Window.Minimized || win.visibility === Window.Hidden) win.visibility = win.restoreTo
            win.raise(); win.requestActivate()
        }
        function onMinimizeWindow() {
            if (win.visibility !== Window.Minimized) win.restoreTo = win.visibility === Window.Maximized ? Window.Maximized : Window.Windowed
            win.showMinimized()
        }
    }
}
