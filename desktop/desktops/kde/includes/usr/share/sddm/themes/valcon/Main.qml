import QtQuick
import QtQuick.Controls.Basic as Controls
import QtQuick.Layouts
import SddmComponents 2.0

Rectangle {
    id: root
    width: 1920
    height: 1080
    color: config.panel

    property int session: sessionModel.lastIndex
    property string sessionName
    property string message
    property bool busy

    TextConstants { id: strings }

    function login() {
        if (busy || !user.text.length)
            return;
        busy = true;
        message = "";
        sddm.login(user.text, password.text, session);
    }

    Connections {
        target: sddm
        function onLoginFailed() {
            root.busy = false;
            root.message = strings.loginFailed;
            password.clear();
            password.forceActiveFocus();
            shake.restart();
        }
        function onLoginSucceeded() {
            leave.start();
        }
        function onInformationMessage(text) {
            root.message = text;
        }
    }

    Image {
        anchors.fill: parent
        source: config.background
        sourceSize: Qt.size(root.width, root.height)
        fillMode: Image.PreserveAspectCrop
        asynchronous: false
    }
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.alpha(config.panel, 0.30) }
            GradientStop { position: 0.45; color: Qt.alpha(config.panel, 0.20) }
            GradientStop { position: 1; color: Qt.alpha(config.panel, 0.85) }
        }
    }

    Column {
        id: clock
        property date now: new Date()
        anchors { left: parent.left; top: parent.top; leftMargin: 56; topMargin: 44 }
        spacing: 2
        Timer {
            interval: 1000; running: true; repeat: true
            onTriggered: clock.now = new Date()
        }
        Text {
            text: Qt.formatTime(clock.now, Qt.locale().timeFormat(Locale.ShortFormat))
            color: config.clock
            font { family: config.font; pixelSize: 64; weight: Font.DemiBold }
        }
        Text {
            leftPadding: 4
            text: clock.now.toLocaleDateString(Qt.locale(), "dddd, MMMM d")
            color: config.clock
            font { family: config.font; pixelSize: 20; weight: Font.Medium }
        }
    }

    Rectangle {
        id: card
        property real slide: 0
        x: (root.width - width) / 2 + slide
        y: Math.min(root.height * 0.45, root.height - height - (screenKeyboard.shown ? screenKeyboard.height : 0) - 24)
        Behavior on y { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        width: 400
        height: form.implicitHeight + 64
        radius: 18
        color: Qt.alpha(config.panel, 0.94)
        border.color: Qt.alpha(config.text, 0.18)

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

            Image {
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 84
                Layout.preferredHeight: 84
                source: config.logo
                sourceSize: Qt.size(168, 168)
            }
            Text {
                Layout.alignment: Qt.AlignHCenter
                text: "Valcon OS"
                color: config.text
                font { family: config.font; pixelSize: 24; weight: Font.DemiBold }
            }

            Field {
                id: user
                Layout.fillWidth: true
                Layout.topMargin: 6
                placeholderText: strings.userName
                text: userModel.lastUser
                KeyNavigation.tab: password
                onAccepted: password.forceActiveFocus()
            }
            RowLayout {
                spacing: 10
                Field {
                    id: password
                    Layout.fillWidth: true
                    placeholderText: strings.password
                    echoMode: TextInput.Password
                    enabled: !root.busy
                    onAccepted: root.login()
                }
                IconButton {
                    size: 46
                    text: strings.login
                    path: "M5 12 H19 M13 6 L19 12 L13 18"
                    ink: config.onAccent
                    fill: config.accent
                    enabled: !root.busy
                    opacity: enabled ? 1 : 0.5
                    onClicked: root.login()
                }
            }
            Text {
                Layout.fillWidth: true
                Layout.preferredHeight: 20
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                text: root.message || (keyboard.capsLock ? strings.capslockWarning : "")
                color: root.message ? config.error : config.accent
                font { family: config.font; pixelSize: 13 }
            }
        }
    }

    RowLayout {
        anchors { left: parent.left; bottom: parent.bottom; margins: 28 }
        spacing: 8
        Picker {
            model: sessionModel
            currentIndex: root.session
            currentText: strings.session.replace(/:?\s*$/, "") + ": " + root.sessionName
            onPicked: index => root.session = index
        }
        Picker {
            model: keyboard.layouts
            textRole: "longName"
            currentIndex: keyboard.currentLayout
            currentText: keyboard.layouts[keyboard.currentLayout]?.longName ?? ""
            onPicked: index => keyboard.currentLayout = index
        }
        IconButton {
            visible: screenKeyboard.status === Loader.Ready
            size: 38
            text: qsTr("On-screen keyboard")
            path: "M3 6 H21 V18 H3 Z M7 10 H7.01 M12 10 H12.01 M17 10 H17.01 M8 14 H16"
            ink: screenKeyboard.wanted ? config.accent : config.text
            onClicked: {
                screenKeyboard.wanted = !screenKeyboard.wanted;
                password.forceActiveFocus();
                if (screenKeyboard.wanted)
                    Qt.inputMethod.show();
            }
        }
    }
    Instantiator {
        model: sessionModel
        Binding {
            required property int index
            required property string name
            target: root
            property: "sessionName"
            value: name
            when: index === root.session
            restoreMode: Binding.RestoreNone
        }
    }

    RowLayout {
        anchors { right: parent.right; bottom: parent.bottom; margins: 28 }
        spacing: 12
        IconButton {
            visible: sddm.canSuspend
            text: strings.suspend
            path: "M20 14.5 A8.5 8.5 0 1 1 9.5 4 A7 7 0 0 0 20 14.5 Z"
            onClicked: sddm.suspend()
        }
        IconButton {
            visible: sddm.canReboot
            text: strings.reboot
            path: "M19.5 12 A7.5 7.5 0 1 1 17 6.4 M17.5 2.5 V6.8 H13.2"
            onClicked: sddm.reboot()
        }
        IconButton {
            visible: sddm.canPowerOff
            text: strings.shutdown
            path: "M12 3 V11 M7 6 A8 8 0 1 0 17 6"
            onClicked: sddm.powerOff()
        }
    }

    Loader {
        id: screenKeyboard
        property bool wanted
        readonly property bool shown: item?.visible ?? false
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        source: "OnScreenKeyboard.qml"
        onLoaded: item.wanted = Qt.binding(() => wanted)
    }

    // Fade in on arrival and out into the session.
    Rectangle {
        id: curtain
        anchors.fill: parent
        color: config.panel
        NumberAnimation on opacity { from: 1; to: 0; duration: 350; easing.type: Easing.OutCubic }
        NumberAnimation { id: leave; target: curtain; property: "opacity"; to: 1; duration: 250 }
    }

    Component.onCompleted: (user.text.length ? password : user).forceActiveFocus()
}
