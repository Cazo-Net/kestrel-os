import QtQuick
import org.kde.kirigami as Kirigami
import com.cazonet.valcon as Valcon

// One of the last files.
MouseArea {
    id: file

    required property int index
    required property var model
    readonly property bool isEntry: true
    readonly property bool chosen: sheet.current === file
    readonly property color ink: chosen ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.textColor

    function start() {
        launcher.close();
        launcher.files.trigger(index, "", null);
    }

    height: 58
    hoverEnabled: true
    onContainsMouseChanged: if (containsMouse && sheet.pointing) sheet.current = file
    onPositionChanged: if (sheet.pointing) sheet.current = file
    onClicked: start()
    Accessible.role: Accessible.MenuItem
    Accessible.name: model.display ?? ""

    Rectangle {
        anchors { fill: parent; leftMargin: -14 }
        visible: file.chosen
        color: Kirigami.Theme.highlightColor
    }
    Valcon.LineIcon {
        id: icon
        anchors.verticalCenter: parent.verticalCenter
        width: 30
        height: 30
        line: Valcon.Apps.file(file.model.display ?? "")
        color: file.chosen ? file.ink : Qt.alpha(file.ink, 0.75)
    }
    Column {
        anchors { left: icon.right; leftMargin: 14; right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
        Text {
            width: parent.width
            text: file.model.display ?? ""
            textFormat: Text.PlainText
            elide: Text.ElideMiddle
            color: file.ink
            renderType: Text.NativeRendering
            font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size * 1.23 }
        }
        Text {
            width: parent.width
            visible: text.length > 0
            text: file.model.description ?? ""
            textFormat: Text.PlainText
            elide: Text.ElideMiddle
            color: Qt.alpha(file.ink, 0.65)
            renderType: Text.NativeRendering
            font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size }
        }
    }
}
