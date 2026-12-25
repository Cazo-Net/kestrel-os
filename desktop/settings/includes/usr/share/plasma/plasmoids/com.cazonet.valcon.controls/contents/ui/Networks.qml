// The networks in range. Names come from strangers' routers, so they are plain text.
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3
import org.kde.plasma.networkmanagement as PlasmaNM

ColumnLayout {
    id: networks

    required property var hub
    signal back

    spacing: Kirigami.Units.smallSpacing

    RowLayout {
        PC3.ToolButton {
            icon.name: "go-previous-symbolic"
            text: "Back"
            display: PC3.AbstractButton.IconOnly
            onClicked: networks.back()
        }
        Kirigami.Heading { level: 3; text: "Networks"; Layout.fillWidth: true }
        PC3.Switch {
            visible: networks.hub.wifiThere
            text: "Wi-Fi"
            checked: networks.hub.enabled_.wirelessEnabled
            onToggled: networks.hub.handler.enableWireless(checked)
        }
    }

    PC3.ScrollView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        ListView {
            id: list
            clip: true
            currentIndex: -1
            model: PlasmaNM.AppletProxyModel {
                sourceModel: PlasmaNM.NetworkModel {}
            }
            delegate: ColumnLayout {
                id: entry

                required property int index
                required property var model
                readonly property bool used: model.ConnectionState === PlasmaNM.Enums.Activated
                readonly property bool busy: model.ConnectionState === PlasmaNM.Enums.Activating
                readonly property bool known: !!model.Uuid
                readonly property bool simple: [PlasmaNM.Enums.StaticWep, PlasmaNM.Enums.WpaPsk, PlasmaNM.Enums.Wpa2Psk, PlasmaNM.Enums.SAE].includes(model.SecurityType)
                readonly property bool open: model.SecurityType === PlasmaNM.Enums.NoneSecurity || model.SecurityType === PlasmaNM.Enums.UnknownSecurity
                readonly property bool asking: list.currentIndex === index && !used
                property real down: 0
                property real up: 0
                property real lastDown: 0
                property real lastUp: 0

                function press() {
                    const handler = networks.hub.handler;
                    if (used || busy) {
                        handler.deactivateConnection(model.ConnectionPath, model.DevicePath);
                    } else if (known) {
                        handler.activateConnection(model.ConnectionPath, model.DevicePath, model.SpecificPath);
                    } else if (simple) {
                        list.currentIndex = asking ? -1 : index;
                    } else if (open) {
                        handler.addAndActivateConnection(model.DevicePath, model.SpecificPath);
                    } else {   // a company network with a user name
                        networks.hub.settings("network");
                    }
                }
                function join() {
                    if (secret.text !== "") {
                        networks.hub.handler.addAndActivateConnection(model.DevicePath, model.SpecificPath, secret.text);
                        secret.text = "";
                        list.currentIndex = -1;
                    }
                }
                function speed(bytes) {
                    return bytes < 1e6 ? `${(bytes / 1e3).toFixed(0)} kB/s` : `${(bytes / 1e6).toFixed(1)} MB/s`;
                }

                width: ListView.view.width
                spacing: 0

                Timer {
                    running: entry.used && networks.visible && networks.hub.expanded
                    interval: 2000
                    repeat: true
                    triggeredOnStart: true
                    onTriggered: {
                        if (entry.lastDown > 0) {
                            entry.down = Math.max(0, entry.model.RxBytes - entry.lastDown) / 2;
                            entry.up = Math.max(0, entry.model.TxBytes - entry.lastUp) / 2;
                        }
                        entry.lastDown = entry.model.RxBytes;
                        entry.lastUp = entry.model.TxBytes;
                    }
                }

                PC3.ItemDelegate {
                    Layout.fillWidth: true
                    Accessible.name: entry.model.ItemUniqueName
                    onClicked: entry.press()
                    contentItem: RowLayout {
                        spacing: Kirigami.Units.largeSpacing
                        Kirigami.Icon {
                            source: entry.model.ConnectionIcon + "-symbolic"
                            Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
                            Layout.preferredHeight: Kirigami.Units.iconSizes.smallMedium
                        }
                        ColumnLayout {
                            spacing: 0
                            PC3.Label {
                                Layout.fillWidth: true
                                text: entry.model.ItemUniqueName
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                font.weight: entry.used ? Font.DemiBold : Font.Normal
                            }
                            PC3.Label {
                                Layout.fillWidth: true
                                text: entry.used ? `Down ${entry.speed(entry.down)}, up ${entry.speed(entry.up)}` : entry.busy ? "Connecting…"
                                    : entry.known ? "Saved" : entry.open ? "Open: others can read what is not encrypted" : entry.simple ? "Needs a password" : "Needs a user name and password"
                                opacity: 0.75
                                elide: Text.ElideRight
                                font: Kirigami.Theme.smallFont
                            }
                        }
                        PC3.Label { text: entry.used || entry.busy ? "Disconnect" : "Connect"; opacity: 0.8; font: Kirigami.Theme.smallFont }
                    }
                }
                PC3.Button {
                    visible: entry.used && networks.hub.traffic
                    Layout.leftMargin: Kirigami.Units.gridUnit * 2
                    icon.name: "valcon-monitor"
                    text: "Live traffic"
                    onClicked: networks.hub.start("/usr/bin/valcon-monitor --traffic")
                }
                RowLayout {
                    visible: entry.asking
                    Layout.fillWidth: true
                    Layout.margins: Kirigami.Units.smallSpacing
                    PC3.TextField {
                        id: secret
                        Layout.fillWidth: true
                        placeholderText: "Password"
                        echoMode: TextInput.Password
                        onVisibleChanged: visible ? forceActiveFocus() : clear()
                        onAccepted: entry.join()
                    }
                    PC3.Button { text: "Join"; enabled: secret.text.length >= 5; onClicked: entry.join() }
                }
            }
            PC3.Label {
                anchors.centerIn: parent
                visible: list.count === 0
                text: "No network in range"
                opacity: 0.75
            }
        }
    }

    Timer {
        running: networks.visible && networks.hub.expanded && networks.hub.wifiThere
        interval: 10200
        repeat: true
        triggeredOnStart: true
        onTriggered: networks.hub.handler.requestScan()
    }
}
