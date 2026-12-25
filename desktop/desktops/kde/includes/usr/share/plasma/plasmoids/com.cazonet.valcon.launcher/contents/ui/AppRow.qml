import QtQuick
import org.kde.kirigami as Kirigami
import com.cazonet.valcon as Valcon

// One pinned application: its icon, its name, and what it is for.
App {
    id: row

    height: Math.max(60, Math.ceil(sheet.size * 3.8))     // two lines of large letters need more

    Rectangle {
        anchors { fill: parent; topMargin: 1; bottomMargin: 1 }
        radius: 10
        color: Qt.alpha(Kirigami.Theme.textColor, row.chosen ? 0.1 : 0)
    }
    Kirigami.Icon {
        id: icon
        anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter }
        width: 44
        height: 44
        source: row.entry.decoration
        roundToIconSize: false
        animated: false
    }
    Column {
        anchors { left: icon.right; leftMargin: 14; right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
        Text {
            width: parent.width
            text: Valcon.Apps.name(row.app, row.entry.display ?? "")
            textFormat: Text.PlainText
            horizontalAlignment: Text.AlignLeft     // also for a name in another script
            elide: Text.ElideRight
            color: Kirigami.Theme.textColor
            renderType: Text.NativeRendering
            font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size * 1.06; weight: Font.DemiBold }
        }
        Text {
            width: parent.width
            visible: text.length > 0
            text: Valcon.Apps.purpose(row.app, row.entry.description ?? "")
            textFormat: Text.PlainText
            horizontalAlignment: Text.AlignLeft     // also for a name in another script
            elide: Text.ElideRight
            color: row.chosen ? Qt.alpha(Kirigami.Theme.textColor, 0.75) : Kirigami.Theme.disabledTextColor
            renderType: Text.NativeRendering
            font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size * 0.92 }
        }
    }
}
