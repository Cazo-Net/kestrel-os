import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3
import com.cazonet.valcon as Valcon

// What the search found, the best result first.
ListView {
    id: list

    readonly property var found: launcher.runnerModel.count > 0 ? launcher.runnerModel.modelForRow(0) : null
    property bool complete     // the search for the current text is done
    property bool chosen       // the user picked a result, so a later one does not take its place
    // Without any result KDE offers to search the web. Enter alone must not send the words there.
    // The first search after the login can end before its results come, so what comes is looked at.
    property bool ended        // the search ended without a result
    property bool web: true    // the first one leads to no app, file or setting
    readonly property bool offered: ended && web && count < 2

    function move(step) {
        sheet.pointing = false;
        choose(currentIndex + step);
    }
    function choose(index) {
        chosen = true;
        currentIndex = Math.max(0, Math.min(index, count - 1));
    }
    function start() {
        const row = chosen ? currentIndex : offered ? -1 : 0;
        // A few results, such as the examples of the help, only change what is typed.
        if (row >= 0 && row < count && model.trigger(row, "", null)) {
            launcher.close();
        }
    }
    // Enter can come before the search is done. The best result then starts once it is known.
    function accept() {
        complete || chosen ? start() : early.restart();
    }
    function selectBest() {
        if (!chosen) {
            currentIndex = offered ? -1 : 0;
        }
    }

    Timer {
        id: early
        interval: 500
        onTriggered: list.start()
    }
    Connections {
        target: launcher.runnerModel
        function onQueryChanged() {
            early.stop();
            list.complete = list.chosen = list.ended = sheet.pointing = false;
            list.web = true;
            list.selectBest();
        }
        function onQueryFinished() {
            list.complete = true;
            list.ended = list.count === 0;
            list.selectBest();
            if (early.running) {
                early.stop();
                list.start();
            }
        }
    }

    clip: true
    model: visible ? found : null
    boundsBehavior: Flickable.StopAtBounds
    highlightMoveDuration: 0
    onCurrentIndexChanged: Qt.callLater(selectBest)
    onCountChanged: Qt.callLater(selectBest)
    onOfferedChanged: Qt.callLater(selectBest)
    PC3.ScrollBar.vertical: PC3.ScrollBar { id: bar }

    header: Item {
        visible: list.offered && list.count > 0
        width: list.width
        height: visible ? hint.height + 24 : 0
        Text {
            id: hint
            width: parent.width
            leftPadding: 14
            text: i18n("Nothing found on this computer. Press ↓ and Enter to search the web.")
            elide: Text.ElideRight
            color: Kirigami.Theme.disabledTextColor
            renderType: Text.NativeRendering
            font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size }
        }
    }
    delegate: MouseArea {
        id: result
        required property int index
        required property var model
        Component.onCompleted: if (index === 0) list.web = !model.url && !model.description
        readonly property string app: String(model.favoriteId ?? "").replace(/^applications:/, "")
        readonly property bool current: ListView.isCurrentItem
        readonly property color ink: current ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.textColor

        // Beside the scroll bar, not below it
        x: sheet.mirrored ? list.width - width : 0
        width: list.width - (bar.visible ? bar.width : 0)
        height: 58
        hoverEnabled: true
        onContainsMouseChanged: if (containsMouse && sheet.pointing) list.choose(index)
        onPositionChanged: if (sheet.pointing) list.choose(index)
        onClicked: {
            list.choose(index);
            list.start();
        }
        Accessible.role: Accessible.MenuItem
        Accessible.name: model.display ?? ""

        Rectangle {
            anchors.fill: parent
            visible: result.current
            color: Kirigami.Theme.highlightColor
        }
        Valcon.LineIcon {
            id: icon
            x: 14
            anchors.verticalCenter: parent.verticalCenter
            width: 28
            height: 28
            line: list.offered ? "world" : Valcon.Apps.line(result.app)
            picture: result.model.decoration
            color: result.ink
            // Icons of files and settings are made for the window's color, and could vanish on the selection.
            mask: result.current && !result.app
        }
        Column {
            anchors { left: icon.right; leftMargin: 16; right: kind.left; rightMargin: 16; verticalCenter: parent.verticalCenter }
            Text {
                width: parent.width
                text: result.model.display ?? ""
                textFormat: Text.PlainText
                elide: Text.ElideRight
                color: result.ink
                renderType: Text.NativeRendering
                font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size * 1.23; weight: result.current ? Font.DemiBold : Font.Normal }
            }
            Text {
                width: parent.width
                visible: text.length > 0
                text: result.model.description ?? ""
                textFormat: Text.PlainText
                elide: Text.ElideMiddle
                color: Qt.alpha(result.ink, 0.7)
                renderType: Text.NativeRendering
                font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size }
            }
        }
        Text {
            id: kind
            anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
            text: list.offered ? i18n("Web") : result.model.group ?? ""
            textFormat: Text.PlainText
            color: Qt.alpha(result.ink, 0.65)
            renderType: Text.NativeRendering
            font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size }
        }
    }

    Text {
        anchors.centerIn: parent
        visible: list.visible && list.complete && list.count === 0
        text: i18n("Nothing found")
        color: Kirigami.Theme.disabledTextColor
        renderType: Text.NativeRendering
        font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size * 1.23 }
    }
}
