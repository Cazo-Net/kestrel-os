/*
    The lock screen of Valcon, in the style of its login screen.
    How it talks to the authenticator follows Plasma's lock screen, by Aleix Pol Gonzalez,
    David Edmundson and others.

    SPDX-License-Identifier: GPL-3.0-only
*/
import QtQuick
import QtQuick.Controls.Basic as Controls
import QtQuick.Layouts
import org.kde.breeze.components as Breeze
import org.kde.kirigami as Kirigami
import org.kde.kscreenlocker as ScreenLocker
import org.kde.plasma.private.keyboardindicator as KeyboardIndicator
import org.kde.plasma.private.sessions
import org.kde.plasma.workspace.components as Workspace
import org.kde.plasma.workspace.keyboardlayout as Keyboards

MouseArea {
    id: root

    // Set and called by kscreenlocker.
    property bool viewVisible
    property bool suspendToRamSupported
    property bool suspendToDiskSupported
    signal suspendToRam
    signal suspendToDisk

    // At rest there is only the wallpaper and the clock. The card comes when someone is there.
    property bool awake
    property bool moved
    property string message
    property bool failed
    // Authentication succeeded without a password, so a button is enough.
    property bool passwordless
    readonly property bool busy: password.text.length > 0 || passwordless || Keyboards.KWinVirtualKeyboard.visible

    readonly property color panel: Kirigami.Theme.backgroundColor
    readonly property color ink: Kirigami.Theme.textColor
    readonly property color accent: Kirigami.Theme.highlightColor

    LayoutMirroring.enabled: Qt.application.layoutDirection === Qt.RightToLeft
    LayoutMirroring.childrenInherit: true
    Kirigami.Theme.inherit: false
    Kirigami.Theme.colorSet: Kirigami.Theme.Window

    hoverEnabled: true
    cursorShape: awake ? Qt.ArrowCursor : Qt.BlankCursor

    function wake() {
        awake = true;
        if (!busy) {
            rest.restart();
        }
    }
    function sleep() {
        awake = false;
        clear();
    }
    function clear() {
        password.clear();
        PasswordSync.password = "";
        password.forceActiveFocus();
    }
    function say(text, isError) {
        if (text) {
            message = text;
            failed = isError;
            forget.restart();
        }
    }
    function unlock() {
        if (awake && !pause.running) {
            authenticator.respond(password.text);
        }
    }

    onAwakeChanged: authenticator.startAuthenticating()
    onBusyChanged: {
        if (busy) {
            rest.stop();
            awake = true;
        } else {
            rest.restart();
        }
    }
    onPressed: wake()
    onPositionChanged: {
        // The first event only tells where the pointer is.
        if (moved) {
            wake();
        }
        moved = true;
    }

    Timer {
        id: rest
        interval: 10000
        onTriggered: root.sleep()
    }
    Timer {
        id: forget
        interval: 4000
        onTriggered: root.message = ""
    }
    Timer {
        // Wait before the next attempt, as Plasma does.
        id: pause
        interval: 3000
        onTriggered: {
            root.clear();
            authenticator.startAuthenticating();
        }
    }

    Connections {
        target: authenticator
        function onFailed(kind) {
            if (kind !== 0) { // a fingerprint or a smartcard, not the password
                return;
            }
            root.say(i18nd("plasma_shell_org.kde.plasma.desktop", "Unlocking failed"), true);
            shake.restart();
            pause.restart();
        }
        function onSucceeded() {
            if (authenticator.hadPrompt) {
                Qt.quit();
            } else {
                root.passwordless = true;
                root.wake();
            }
        }
        function onInfoMessageChanged() {
            root.say(authenticator.infoMessage, false);
        }
        function onErrorMessageChanged() {
            root.say(authenticator.errorMessage, true);
        }
        function onPromptChanged() {
            root.say(authenticator.prompt, false);
        }
        function onPromptForSecretChanged() {
            password.forceActiveFocus();
        }
    }
    SessionManagement {
        id: session
        onAboutToSuspend: root.clear()
    }
    KeyboardIndicator.KeyState {
        id: capsLock
        key: Qt.Key_CapsLock
    }

    component RoundButton: Controls.AbstractButton {
        id: button
        property color fill: Qt.alpha(root.ink, 0.10)
        property color sign: root.ink
        property real size: 44
        implicitWidth: size
        implicitHeight: size
        hoverEnabled: true
        focusPolicy: Qt.TabFocus
        Accessible.name: text
        Keys.onReturnPressed: click()
        Keys.onEnterPressed: click()
        background: Rectangle {
            radius: height / 2
            color: button.down ? Qt.darker(button.fill, 1.3) : button.hovered ? Qt.lighter(button.fill, 1.25) : button.fill
            border.width: button.visualFocus ? 2 : 1
            border.color: button.visualFocus ? root.accent : Qt.alpha(button.sign, 0.14)
            Behavior on color { ColorAnimation { duration: 120 } }
        }
        contentItem: Item {
            Kirigami.Icon {
                anchors.centerIn: parent
                width: 22
                height: 22
                source: button.icon.name
                color: button.sign
                isMask: true
            }
        }
        Controls.ToolTip.visible: hovered && text
        Controls.ToolTip.delay: 600
        Controls.ToolTip.text: text
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.alpha(root.panel, 0.45) }
            GradientStop { position: 0.4; color: Qt.alpha(root.panel, 0) }
            GradientStop { position: 1; color: Qt.alpha(root.panel, 0.25) }
        }
    }
    Rectangle {
        anchors.fill: parent
        color: Qt.alpha(root.panel, 0.2)
        opacity: root.awake ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
    }

    Column {
        id: clock
        property date now: new Date()
        visible: config.alwaysShowClock || root.awake
        anchors { left: parent.left; top: parent.top; leftMargin: 56; topMargin: 44 }
        spacing: 2
        Timer {
            interval: 1000; running: clock.visible; repeat: true
            onTriggered: clock.now = new Date()
        }
        Text {
            text: Qt.formatTime(clock.now, Qt.locale().timeFormat(Locale.ShortFormat))
            color: root.ink
            font { family: Kirigami.Theme.defaultFont.family; pixelSize: 64; weight: Font.DemiBold }
        }
        Text {
            leftPadding: 4
            // The long date of the language, without the year where that comes last.
            text: clock.now.toLocaleDateString(Qt.locale(), Qt.locale().dateFormat(Locale.LongFormat).replace(/([^y])[,\s]*('[^']*')?[,\s]*y+.*$/, "$1"))
            color: root.ink
            font { family: Kirigami.Theme.defaultFont.family; pixelSize: 20; weight: Font.Medium }
        }
    }

    Rectangle {
        id: card
        property real slide: 0
        readonly property real keyboardHeight: Keyboards.KWinVirtualKeyboard.visible ? Qt.inputMethod.keyboardRectangle.height : 0
        x: (root.width - width) / 2 + slide
        y: Math.min(root.height * 0.45, root.height - height - keyboardHeight - 24) + (root.awake ? 0 : 24)
        width: 400
        height: form.implicitHeight + 64
        radius: 18
        color: Qt.alpha(root.panel, 0.94)
        border.color: Qt.alpha(root.ink, 0.18)
        opacity: root.awake ? 1 : 0
        // Not hidden: a key pressed while the screen rests must already reach the password.
        Behavior on opacity { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
        Behavior on y { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

        SequentialAnimation {
            id: shake
            NumberAnimation { target: card; property: "slide"; to: 10; duration: 50 }
            NumberAnimation { target: card; property: "slide"; to: -8; duration: 80 }
            NumberAnimation { target: card; property: "slide"; to: 0; duration: 80; easing.type: Easing.OutCubic }
        }

        ColumnLayout {
            id: form
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 32 }
            spacing: 14

            Kirigami.Icon {
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 84
                Layout.preferredHeight: 84
                visible: !picture.visible
                source: "valcon"
            }
            Kirigami.ShadowedImage {
                id: picture
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 84
                Layout.preferredHeight: 84
                visible: kscreenlocker_userImage !== ""
                radius: 42
                source: visible ? "file://" + kscreenlocker_userImage.split("/").map(encodeURIComponent).join("/") : ""
                fillMode: Image.PreserveAspectCrop
                border { width: 2; color: root.accent }
            }
            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                textFormat: Text.PlainText
                text: kscreenlocker_userName
                color: root.ink
                font { family: Kirigami.Theme.defaultFont.family; pixelSize: 24; weight: Font.DemiBold }
            }

            RowLayout {
                Layout.topMargin: 6
                spacing: 10
                Controls.TextField {
                    id: password
                    Layout.fillWidth: true
                    visible: !root.passwordless
                    focus: true
                    enabled: !pause.running
                    implicitHeight: 46
                    leftPadding: 14
                    rightPadding: 14
                    text: PasswordSync.password
                    onTextEdited: PasswordSync.password = text
                    placeholderText: i18nd("plasma_shell_org.kde.plasma.desktop", "Password")
                    echoMode: TextInput.Password
                    passwordCharacter: "•"
                    // No blinking while nobody is looking.
                    cursorVisible: root.awake && activeFocus
                    color: root.ink
                    placeholderTextColor: Qt.alpha(root.ink, 0.55)
                    selectionColor: root.accent
                    selectedTextColor: Kirigami.Theme.highlightedTextColor
                    font { family: Kirigami.Theme.defaultFont.family; pixelSize: 15 }
                    background: Rectangle {
                        radius: 10
                        color: Qt.alpha(root.ink, 0.06)
                        border.width: password.activeFocus ? 1.5 : 1
                        border.color: password.activeFocus ? root.accent : Qt.alpha(root.ink, 0.16)
                    }
                    Keys.priority: Keys.BeforeItem
                    Keys.onPressed: event => {
                        if (event.key === Qt.Key_Escape) {
                            // kscreenlocker switches the screen off.
                            root.sleep();
                        } else if (!root.awake) {
                            // Return only brings the card. Anything else is the start of the password.
                            event.accepted = event.key === Qt.Key_Return || event.key === Qt.Key_Enter;
                            root.wake();
                            return;
                        }
                        event.accepted = false;
                    }
                    onAccepted: root.unlock()
                }
                Item {
                    Layout.fillWidth: true
                    visible: root.passwordless
                }
                RoundButton {
                    size: 46
                    text: i18nd("plasma_shell_org.kde.plasma.desktop", "Unlock")
                    icon.name: root.passwordless ? "object-unlocked" : root.LayoutMirroring.enabled ? "valcon-enter-rtl" : "valcon-enter"
                    fill: root.accent
                    sign: Kirigami.Theme.highlightedTextColor
                    enabled: !pause.running
                    opacity: enabled ? 1 : 0.5
                    onClicked: root.passwordless ? Qt.quit() : root.unlock()
                }
                Item {
                    Layout.fillWidth: true
                    visible: root.passwordless
                }
            }
            Text {
                readonly property int kinds: authenticator.authenticatorTypes
                Layout.fillWidth: true
                Layout.minimumHeight: 20
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
                text: root.message
                      || (capsLock.locked ? i18nd("plasma_shell_org.kde.plasma.desktop", "Caps Lock is on") : "")
                      || (kinds & ScreenLocker.Authenticator.Fingerprint
                          ? i18nd("plasma_shell_org.kde.plasma.desktop", "(or scan your fingerprint on the reader)") : "")
                      || (kinds & ScreenLocker.Authenticator.Smartcard
                          ? i18nd("plasma_shell_org.kde.plasma.desktop", "(or scan your smartcard)") : "")
                color: root.message && root.failed ? Kirigami.Theme.negativeTextColor : root.message ? root.ink : root.accent
                font { family: Kirigami.Theme.defaultFont.family; pixelSize: 13 }
            }
            Loader {
                Layout.fillWidth: true
                Layout.preferredHeight: item?.visible ? item.implicitHeight : 0
                visible: item?.visible ?? false
                active: config.showMediaControls
                source: "MediaControls.qml"
                // MediaControls.qml stops this timer of Plasma's lock screen when it is used.
                readonly property Timer fadeoutTimer: rest
            }
        }
    }

    RowLayout {
        anchors { left: parent.left; bottom: parent.bottom; margins: 28 }
        spacing: 12
        opacity: card.opacity
        enabled: root.awake
        RoundButton {
            visible: layouts.hasMultipleKeyboardLayouts
            text: layouts.layoutNames.longName
            icon.name: "input-keyboard"
            onClicked: layouts.keyboardLayout.switchToNextLayout()
            Workspace.KeyboardLayoutSwitcher {
                id: layouts
                anchors.fill: parent
                acceptedButtons: Qt.NoButton
            }
        }
        RoundButton {
            visible: Keyboards.KWinVirtualKeyboard.available
            text: i18ndc("plasma_shell_org.kde.plasma.desktop", "Button to show/hide virtual keyboard", "Virtual Keyboard")
            icon.name: Keyboards.KWinVirtualKeyboard.visible ? "input-keyboard-virtual-on" : "input-keyboard-virtual"
            onClicked: {
                password.forceActiveFocus();
                Keyboards.KWinVirtualKeyboard.enabled = true;
                Keyboards.KWinVirtualKeyboard.visible ? Qt.inputMethod.hide() : Qt.inputMethod.show();
            }
        }
        Breeze.Battery {}
    }
    RowLayout {
        anchors { right: parent.right; bottom: parent.bottom; margins: 28 }
        spacing: 12
        opacity: card.opacity
        enabled: root.awake
        RoundButton {
            visible: session.canSwitchUser
            text: i18nd("plasma_shell_org.kde.plasma.desktop", "Switch &User").replace("&", "")
            icon.name: "system-switch-user"
            onClicked: session.switchUser()
        }
        RoundButton {
            visible: root.suspendToRamSupported
            text: i18nd("plasma_shell_org.kde.plasma.desktop", "Slee&p").replace("&", "")
            icon.name: "system-suspend"
            onClicked: root.suspendToRam()
        }
        RoundButton {
            visible: root.suspendToDiskSupported
            text: i18nd("plasma_shell_org.kde.plasma.desktop", "&Hibernate").replace("&", "")
            icon.name: "system-suspend-hibernate"
            onClicked: root.suspendToDisk()
        }
    }

    Loader {
        active: root.viewVisible
        source: "LockOsd.qml"
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 24 }
    }

    opacity: 0
    NumberAnimation on opacity { to: 1; duration: 300; easing.type: Easing.OutCubic }
}
