/*
    What Valcon shows before it shuts down, restarts or logs out.
    Everything that is not drawn here follows Plasma's logout screen, by Aleix Pol Gonzalez.

    SPDX-License-Identifier: GPL-3.0-only
*/
import QtQuick
import QtQuick.Controls.Basic as Controls
import QtQuick.Layouts
import org.kde.coreaddons as KCoreAddons
import org.kde.kirigami as Kirigami
import org.kde.plasma.private.sessions
import "countdown.js" as Countdown

Item {
    id: root
    width: screenGeometry.width
    height: screenGeometry.height

    // Plasma acts on these.
    signal logoutRequested
    signal haltRequested
    signal haltUpdateRequested
    signal suspendRequested(int spdMethod)
    signal rebootRequested
    signal rebootRequested2(int opt)
    signal rebootUpdateRequested
    signal cancelRequested
    signal lockScreenRequested
    signal cancelSoftwareUpdateRequested

    readonly property string domain: "plasma_lookandfeel_org.kde.lookandfeel"
    readonly property bool all: sdtype === ShutdownType.ShutdownTypeDefault
    readonly property bool restarts: sdtype === ShutdownType.ShutdownTypeReboot
    readonly property bool leaves: sdtype === ShutdownType.ShutdownTypeNone
    readonly property bool halts: !all && !restarts && !leaves
    readonly property color panel: Kirigami.Theme.backgroundColor
    readonly property color ink: Kirigami.Theme.textColor
    readonly property color accent: Kirigami.Theme.highlightColor
    readonly property Item wanted: restarts ? restart : leaves ? logout : halt
    property int seconds: 30

    Kirigami.Theme.inherit: false
    Kirigami.Theme.colorSet: Kirigami.Theme.Window
    LayoutMirroring.enabled: Qt.application.layoutDirection === Qt.RightToLeft
    LayoutMirroring.childrenInherit: true

    KCoreAddons.KUser { id: user }
    SessionsModel {
        id: sessions
        includeUnusedSessions: false
    }
    Controls.Action {
        shortcut: "Escape"
        onTriggered: root.cancelRequested()
    }
    Timer {
        // Someone who asked for one thing gets it after a while. Choosing something else stops that.
        id: countdown
        interval: 1000
        repeat: true
        running: !root.all
        onTriggered: {
            if (--root.seconds > 0) {
                return;
            }
            stop();
            root.wanted.click();
        }
        Component.onCompleted: Countdown.timers.push(countdown)
    }

    component Choice: Controls.AbstractButton {
        id: choice
        readonly property bool chosen: activeFocus || hovered
        Layout.preferredWidth: Math.max(108, label.implicitWidth + 28)
        Layout.preferredHeight: 108
        hoverEnabled: true
        Accessible.name: label.text
        Keys.onReturnPressed: click()
        Keys.onEnterPressed: click()
        Keys.onLeftPressed: step(LayoutMirroring.enabled)
        Keys.onRightPressed: step(!LayoutMirroring.enabled)
        onHoveredChanged: {
            if (hovered) {
                forceActiveFocus();
            }
        }
        onActiveFocusChanged: {
            if (activeFocus && choice !== root.wanted) {
                Countdown.stop();
            }
        }
        function step(forward) {
            nextItemInFocusChain(forward).forceActiveFocus(Qt.TabFocusReason);
        }
        background: Rectangle {
            radius: 14
            color: choice.chosen ? root.accent : Qt.alpha(root.ink, 0.06)
            border.color: choice.chosen ? "transparent" : Qt.alpha(root.ink, 0.12)
            scale: choice.down ? 0.97 : 1
            Behavior on color { ColorAnimation { duration: 120 } }
            Behavior on scale { NumberAnimation { duration: 80 } }
        }
        contentItem: Item {
            readonly property color sign: choice.chosen ? Kirigami.Theme.highlightedTextColor : root.ink
            Kirigami.Icon {
                anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 16 }
                width: 34
                height: 34
                source: choice.icon.name
                color: parent.sign
                isMask: true
            }
            Text {
                id: label
                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 10 }
                text: choice.Kirigami.MnemonicData.richTextLabel
                textFormat: Text.StyledText
                color: parent.sign
                font { family: Kirigami.Theme.defaultFont.family; pixelSize: 14; weight: Font.Medium }
            }
        }
        Kirigami.MnemonicData.enabled: enabled && visible
        Kirigami.MnemonicData.controlType: Kirigami.MnemonicData.SecondaryControl
        Kirigami.MnemonicData.label: text
        Shortcut {
            sequence: choice.Kirigami.MnemonicData.sequence
            onActivated: choice.click()
        }
    }

    Rectangle {
        anchors.fill: parent
        color: Qt.alpha(root.panel, 0.62)
    }
    MouseArea {
        anchors.fill: parent
        onClicked: root.cancelRequested()
    }

    Rectangle {
        anchors.centerIn: parent
        width: Math.max(420, body.implicitWidth + 72)
        height: body.implicitHeight + 64
        radius: 18
        color: Qt.alpha(root.panel, 0.94)
        border.color: Qt.alpha(root.ink, 0.18)
        // The space between the buttons does not close the screen.
        MouseArea { anchors.fill: parent }

        ColumnLayout {
            id: body
            anchors.centerIn: parent
            spacing: 10

            Kirigami.Icon {
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 72
                Layout.preferredHeight: 72
                source: "valcon"
            }
            Line {
                font { pixelSize: 22; weight: Font.DemiBold }
                text: root.all || !countdown.running ? user.fullName || user.loginName
                    : root.restarts ? (softwareUpdatePending
                        ? i18ndp(root.domain, "Installing software updates and restarting in 1 second", "Installing software updates and restarting in %1 seconds", root.seconds)
                        : i18ndp(root.domain, "Restarting in 1 second", "Restarting in %1 seconds", root.seconds))
                    : root.leaves ? i18ndp(root.domain, "Logging out in 1 second", "Logging out in %1 seconds", root.seconds)
                    : softwareUpdatePending
                        ? i18ndp(root.domain, "Installing software updates and shutting down in 1 second", "Installing software updates and shutting down in %1 seconds", root.seconds)
                        : i18ndp(root.domain, "Shutting down in 1 second", "Shutting down in %1 seconds", root.seconds)
            }
            Line {
                visible: sessions.count > 1 && !root.leaves
                text: i18ndp(root.domain, "One other user is currently logged in. If the computer is shut down or restarted, that user may lose work.",
                             "%1 other users are currently logged in. If the computer is shut down or restarted, those users may lose work.", sessions.count - 1)
            }
            Line {
                visible: rebootToFirmwareSetup
                text: i18nd(root.domain, "When restarted, the computer will enter the firmware setup screen.")
            }
            Line {
                visible: rebootToBootLoaderMenu
                text: i18nd(root.domain, "When restarted, the computer will enter the boot loader menu.")
            }

            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: 14
                spacing: 12
                Choice {
                    visible: root.all && spdMethods.SuspendState
                    icon.name: "system-suspend"
                    text: i18ndc(root.domain, "Suspend to RAM", "Slee&p")
                    onClicked: root.suspendRequested(2)
                }
                Choice {
                    visible: root.all && spdMethods.HibernateState
                    icon.name: "system-suspend-hibernate"
                    text: i18nd(root.domain, "&Hibernate")
                    onClicked: root.suspendRequested(4)
                }
                Choice {
                    id: restart
                    visible: maysd && (root.all || root.restarts)
                    focus: root.wanted === restart
                    icon.name: "system-reboot"
                    text: softwareUpdatePending ? i18ndc(root.domain, "@action:button Keep short", "Install Updates and Restart") : i18nd(root.domain, "&Restart")
                    onClicked: softwareUpdatePending ? root.rebootUpdateRequested() : root.rebootRequested()
                }
                Choice {
                    visible: restart.visible && softwareUpdatePending
                    icon.name: "system-reboot"
                    text: i18nd(root.domain, "&Restart")
                    onClicked: root.rebootRequested()
                }
                Choice {
                    id: halt
                    visible: maysd && (root.all || root.halts)
                    focus: root.wanted === halt
                    icon.name: "system-shutdown"
                    text: softwareUpdatePending ? i18ndc(root.domain, "@action:button Keep short", "Install Updates and Shut Down") : i18nd(root.domain, "&Shut Down")
                    onClicked: softwareUpdatePending ? root.haltUpdateRequested() : root.haltRequested()
                }
                Choice {
                    visible: halt.visible && softwareUpdatePending
                    icon.name: "system-shutdown"
                    text: i18nd(root.domain, "&Shut Down")
                    onClicked: root.haltRequested()
                }
                Choice {
                    id: logout
                    visible: canLogout && (root.all || root.leaves)
                    focus: root.wanted === logout
                    icon.name: "system-log-out"
                    text: i18nd(root.domain, "&Log Out")
                    onClicked: root.logoutRequested()
                }
                Choice {
                    icon.name: "window-close"
                    text: i18nd(root.domain, "&Cancel")
                    onClicked: root.cancelRequested()
                }
            }
        }
    }

    component Line: Text {
        Layout.alignment: Qt.AlignHCenter
        Layout.fillWidth: true
        Layout.maximumWidth: 560
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
        color: root.ink
        font { family: Kirigami.Theme.defaultFont.family; pixelSize: 14 }
    }

    opacity: 0
    NumberAnimation on opacity { to: 1; duration: 180; easing.type: Easing.OutCubic }
}
