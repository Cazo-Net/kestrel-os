import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3
import com.cazonet.valcon as Valcon

// The search on its own, for those who start everything with the keyboard. The results are the
// same as in the Start menu. The window keeps one size, and the card in it grows with what is found.
FocusScope {
    id: sheet

    // In Arabic, Hebrew, Persian and Urdu everything stands the other way round, as in the bar.
    readonly property bool mirrored: Qt.application.layoutDirection === Qt.RightToLeft
    LayoutMirroring.enabled: mirrored
    LayoutMirroring.childrenInherit: true

    readonly property bool searching: launcher.query.trim().length > 0
    readonly property real size: Kirigami.Theme.defaultFont.pointSize
    readonly property int row: Math.max(54, sheet.size * 4.9)
    readonly property int most: 8          // results without scrolling
    readonly property int line: 64          // the height of the line to type in
    readonly property int high: line + most * row + 18
    readonly property int filled: Math.min(most, Math.max(1, results.count)) * row + results.headerItem.height
    property bool pointing     // the pointer moved since the last key: only then it selects

    function appear() {
        pointing = pointer.known = false;
        search.forceActiveFocus();
        come.restart();
    }

    NumberAnimation {
        id: come
        target: card
        property: "shift"
        from: 1
        to: 0
        duration: Kirigami.Units.longDuration
        easing.type: Easing.OutCubic
    }
    HoverHandler {
        id: pointer
        property bool known
        property point last
        onPointChanged: {
            const at = point.scenePosition;
            if (known && (at.x !== last.x || at.y !== last.y)) {
                sheet.pointing = true;
            }
            known = true;
            last = at;
        }
    }
    MouseArea {     // beside the card is the desktop, as far as anyone can see
        anchors.fill: parent
        onPressed: launcher.close()
    }

    Keys.onEscapePressed: sheet.searching ? launcher.query = "" : launcher.close()

    Valcon.Card {
        id: card
        property real shift
        y: Math.round(-16 * shift)
        opacity: 1 - shift
        width: parent.width
        height: Math.min(parent.height, sheet.line + (sheet.searching ? sheet.filled + 18 : 0))
        Behavior on height { enabled: !come.running; NumberAnimation { duration: Kirigami.Units.shortDuration; easing.type: Easing.OutCubic } }
        radius: 18
        cut: 0
        clip: true

        MouseArea { anchors.fill: parent }

        Valcon.LineIcon {
            anchors { left: parent.left; leftMargin: 22 }
            y: Math.round((sheet.line - height) / 2)
            width: 24
            height: 24
            line: "search"
            color: Kirigami.Theme.highlightColor
        }
        PC3.TextField {
            id: search
            anchors { left: parent.left; leftMargin: 58 }
            width: parent.width - 78
            height: sheet.line
            focus: true
            leftPadding: 0
            rightPadding: 0
            font { pointSize: sheet.size * 1.45; weight: Font.Normal }
            placeholderText: i18n("Apps, files, settings, or 12 × 7")
            text: launcher.query
            onTextEdited: launcher.query = text
            Accessible.name: i18n("Search for anything")
            Keys.onDownPressed: results.move(1)
            Keys.onUpPressed: results.move(-1)
            onAccepted: if (sheet.searching) results.accept()
            background: null
        }
        Rectangle {
            x: 1
            y: sheet.line - 1
            width: parent.width - 2
            height: 1
            visible: sheet.searching
            color: Qt.alpha(Kirigami.Theme.textColor, 0.11)
        }
        Results {
            id: results
            x: 10
            y: sheet.line + 8
            width: parent.width - 20
            height: Math.min(sheet.filled, card.height - y - 1)
            visible: sheet.searching
        }
    }
}
