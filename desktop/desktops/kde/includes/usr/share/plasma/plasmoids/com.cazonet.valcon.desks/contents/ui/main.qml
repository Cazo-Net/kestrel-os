// The numbers of the desks (virtual desktops). A click or the wheel changes the desk.
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.taskmanager as TaskManager

PlasmoidItem {
    id: root

    readonly property bool vertical: Plasmoid.formFactor === PlasmaCore.Types.Vertical

    preferredRepresentation: fullRepresentation
    Plasmoid.constraintHints: Plasmoid.CanFillArea
    Plasmoid.status: Plasmoid.configuration.shown && desks.numberOfDesktops > 1 ? PlasmaCore.Types.PassiveStatus : PlasmaCore.Types.HiddenStatus
    Plasmoid.contextualActions: [
        PlasmaCore.Action {
            text: i18n("Add a desk")
            icon.name: "list-add"
            enabled: desks.numberOfDesktops < 20
            onTriggered: desks.requestCreateDesktop(desks.numberOfDesktops)
        },
        PlasmaCore.Action {
            text: i18n("Remove the last desk")
            icon.name: "list-remove"
            enabled: desks.numberOfDesktops > 1
            onTriggered: desks.requestRemoveDesktop(desks.numberOfDesktops - 1)
        }
    ]

    TaskManager.VirtualDesktopInfo { id: desks }

    fullRepresentation: MouseArea {
        id: area
        property int turned

        Layout.minimumHeight: root.vertical ? content.implicitHeight + 24 : -1
        Layout.maximumHeight: root.vertical ? Layout.minimumHeight : Infinity
        Layout.minimumWidth: root.vertical ? -1 : content.implicitWidth + 20
        Layout.maximumWidth: root.vertical ? Infinity : Layout.minimumWidth
        onWheel: wheel => {
            turned += wheel.angleDelta.y;
            const at = desks.desktopIds.indexOf(desks.currentDesktop);
            const next = at - Math.trunc(turned / 120);
            turned %= 120;
            if (next !== at && next >= 0 && next < desks.numberOfDesktops) {
                desks.requestActivate(desks.desktopIds[next]);
            }
        }

        Column {
            id: content
            anchors.centerIn: parent
            spacing: 2
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                visible: root.vertical
                text: i18n("Desk")
                color: Kirigami.Theme.disabledTextColor
                renderType: Text.NativeRendering
                font {
                    family: Kirigami.Theme.defaultFont.family
                    pointSize: Kirigami.Theme.defaultFont.pointSize * 0.85
                }
            }
            Grid {
                anchors.horizontalCenter: parent.horizontalCenter
                columns: root.vertical ? 4 : desks.numberOfDesktops
                columnSpacing: 2
                rowSpacing: 2
                Repeater {
                    model: desks.numberOfDesktops
                    delegate: Rectangle {
                        id: desk
                        required property int index
                        readonly property bool current: desks.desktopIds[index] === desks.currentDesktop
                        width: 14
                        height: 26
                        radius: 5
                        color: current ? Kirigami.Theme.highlightColor : Qt.alpha(Kirigami.Theme.textColor, pointer.containsMouse ? 0.1 : 0)
                        Text {
                            anchors.centerIn: parent
                            text: desk.index + 1
                            color: desk.current ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.disabledTextColor
                            renderType: Text.NativeRendering
                            font {
                                family: Kirigami.Theme.defaultFont.family
                                pointSize: Kirigami.Theme.defaultFont.pointSize * (desk.index > 8 ? 0.7 : 0.89)
                                weight: Font.DemiBold
                            }
                        }
                        PlasmaCore.ToolTipArea {
                            anchors.fill: parent
                            location: Plasmoid.location
                            mainText: desks.desktopNames[desk.index] ?? ""
                            textFormat: Text.PlainText
                            MouseArea {
                                id: pointer
                                anchors.fill: parent
                                hoverEnabled: true
                                Accessible.role: Accessible.Button
                                Accessible.name: parent.mainText
                                onClicked: desks.requestActivate(desks.desktopIds[desk.index])
                            }
                        }
                    }
                }
            }
        }
    }
}
