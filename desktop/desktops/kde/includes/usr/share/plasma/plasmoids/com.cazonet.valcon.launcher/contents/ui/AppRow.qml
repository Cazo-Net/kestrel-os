import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.plasma.extras as PlasmaExtras
import org.kde.plasma.plasmoid
import com.cazonet.valcon as Valcon

// One application in the launcher: a line icon and the name. The chosen one is amber.
MouseArea {
    id: row

    required property int index
    required property var model
    readonly property bool isEntry: true
    readonly property string app: String(model.favoriteId ?? "").replace(/^applications:/, "")
    readonly property bool chosen: sheet.current === row
    readonly property color ink: chosen ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.textColor

    signal started()
    // The open sheet has the keyboard, and KWin gives it to the new window only from there. So close last.
    function start() {
        started();
        launcher.close();
    }

    height: 46
    hoverEnabled: true
    acceptedButtons: Qt.LeftButton | Qt.RightButton
    onContainsMouseChanged: if (containsMouse && sheet.pointing) sheet.current = row
    onPositionChanged: if (sheet.pointing) sheet.current = row
    onClicked: mouse => mouse.button === Qt.RightButton ? menu.open(mouse.x, mouse.y) : start()
    Accessible.role: Accessible.MenuItem
    Accessible.name: model.display ?? ""

    Rectangle {
        anchors.fill: parent
        visible: row.chosen
        color: Kirigami.Theme.highlightColor
    }
    Valcon.LineIcon {
        id: icon
        x: 14
        anchors.verticalCenter: parent.verticalCenter
        line: Valcon.Apps.line(row.app)
        picture: row.model.decoration
        color: row.ink
    }
    Text {
        anchors { left: icon.right; leftMargin: 14; right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
        text: row.model.display ?? ""
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: row.ink
        renderType: Text.NativeRendering
        font {
            family: Kirigami.Theme.defaultFont.family
            pointSize: sheet.size * 1.23
            weight: row.chosen ? Font.DemiBold : Font.Normal
        }
    }

    PlasmaExtras.Menu {
        id: menu
        visualParent: row
        PlasmaExtras.MenuItem {
            // The applications of the bar are kept by the widget com.cazonet.valcon.tasks.
            readonly property var bar: Plasmoid.containment.applets.find(applet => applet.pluginName === "com.cazonet.valcon.tasks")
            readonly property string address: `applications:${row.app}`
            readonly property bool kept: bar?.configuration.launchers.includes(address) ?? false
            visible: Boolean(bar) && row.app.length > 0
            text: kept ? i18n("Remove from the bar") : i18n("Keep in the bar")
            icon: kept ? "window-unpin" : "window-pin"
            onClicked: bar.configuration.launchers = kept ? bar.configuration.launchers.filter(known => known !== address)
                                                          : [...bar.configuration.launchers, address]
        }
    }
}
