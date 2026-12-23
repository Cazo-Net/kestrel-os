// The power button at the end of the bar. Plasma's own draws a larger icon than its neighbours have.
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.plasma.private.sessions as Sessions
import com.cazonet.valcon as Valcon

PlasmoidItem {
    id: power

    readonly property bool vertical: Plasmoid.formFactor === PlasmaCore.Types.Vertical

    Sessions.SessionManagement { id: session }
    Plasmoid.constraintHints: Plasmoid.CanFillArea

    preferredRepresentation: fullRepresentation
    fullRepresentation: MouseArea {
        id: button
        Layout.minimumWidth: power.vertical ? -1 : 34
        Layout.maximumWidth: power.vertical ? Infinity : 34
        Layout.minimumHeight: power.vertical ? 34 : -1
        Layout.maximumHeight: power.vertical ? 34 : Infinity
        hoverEnabled: true
        activeFocusOnTab: true
        Accessible.name: tip.mainText
        Accessible.role: Accessible.Button
        Keys.onReturnPressed: clicked(null)
        onClicked: session.requestLogoutPrompt()

        Rectangle {
            anchors.fill: parent
            color: Qt.alpha(Kirigami.Theme.textColor, button.containsMouse || button.activeFocus ? 0.08 : 0)
        }
        Valcon.LineIcon {
            anchors.centerIn: parent
            width: 18
            height: 18
            line: "power"
            color: Kirigami.Theme.textColor
        }
        PlasmaCore.ToolTipArea {
            id: tip
            anchors.fill: parent
            mainText: i18n("Shut down…")
            subText: i18n("Restart and log out are there too")
        }
    }
}
