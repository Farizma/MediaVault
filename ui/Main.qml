import QtQuick
import QtQuick.Window

Window {
    id: win
    visible: true
    width: 1360
    height: 860
    minimumWidth: 960
    minimumHeight: 640
    title: "MediaVault Collector"
    color: Theme.black
    // The window shows with only the vault in it; main.py builds the rest behind the spinning dial, then sets this.
    // Backend does not exist before it, so nothing here may touch Backend until then.
    property bool booted: false
    // closing the library window ends MediaVault (the player too). Handled here, not by connecting Python to
    // `closing`: PySide cannot pass the QQuickCloseEvent, so that slot failed and MediaVault stayed running hidden.
    onClosing: if (win.booted) Backend.windowClosing()

    Loader {
        id: screen
        anchors.fill: parent
        source: !win.booted ? "" : Backend.needsSetup ? "Wizard.qml" : "Dashboard.qml"     // Dashboard.start() fills it
        scale: intro.zoom                      // the opening zooms the view in through the vault
        transformOrigin: Item.Center
        visible: win.booted && !Backend.locked               // nothing of the library shows (or takes keys) while locked
    }
    // Privacy lock: sign in first; the vault opens once you have
    Loader { anchors.fill: parent; z: 2000; active: win.booted; source: "LockScreen.qml" }        // above the vault opening too
    // the opening: the vault spins until the library is loaded, then opens onto the dashboard and zooms in
    VaultIntro {
        id: intro
        anchors.fill: parent
        ready: win.booted && Backend.startupReady && screen.status === Loader.Ready && !Backend.locked
    }
    // the size it goes back to from maximised (saved between sessions by the app)
    property rect normalGeo: Qt.rect(x, y, width, height)
    function keepNormal() { if (visibility === Window.Windowed) normalGeo = Qt.rect(x, y, width, height) }
    onXChanged: keepNormal()
    onYChanged: keepNormal()
    onWidthChanged: keepNormal()
    onHeightChanged: keepNormal()
    property int restoreTo: Window.Windowed       // minimised for picture in picture: come back as it was
    onVisibilityChanged: if (win.booted && win.visibility === Window.Minimized) Backend.windowMinimized()     // Settings > Privacy & Services > Lock can lock here
    Connections {
        target: win.booted ? Backend : null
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
