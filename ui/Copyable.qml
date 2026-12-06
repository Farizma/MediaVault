// Text to read that you can also select and copy: drag over it, then Ctrl+C; a right-click copies the selection (or
// all of it when nothing is selected). It reads like a Text. Not for text on buttons, cards and other things you click.
import QtQuick

TextEdit {
    id: root
    readOnly: true
    selectByMouse: true
    textFormat: TextEdit.PlainText
    wrapMode: TextEdit.Wrap
    color: Theme.text
    font.pixelSize: 13
    selectionColor: Theme.blue
    selectedTextColor: "#FFFFFF"
    onActiveFocusChanged: if (!activeFocus) deselect()       // a click elsewhere clears the highlight
    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: Backend.copyPlain(root.selectedText !== "" ? root.selectedText : root.text)
    }
    HoverHandler { cursorShape: Qt.IBeamCursor }
}
