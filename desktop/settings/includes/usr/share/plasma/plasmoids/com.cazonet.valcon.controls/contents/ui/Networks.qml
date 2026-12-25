// The networks in range. Names come from strangers' routers, so they are plain text.
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3
import org.kde.plasma.networkmanagement as PlasmaNM
import com.cazonet.valcon as Valcon

ColumnLayout {
    id: networks

    required property var hub
    signal back

    spacing: Kirigami.Units.smallSpacing

    Head {
        title: "Networks"
        onBack: networks.back()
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
            spacing: 2
            property string inUse: ""       // the heading over the networks in use: their card says it already
            section.property: "Section"
            section.delegate: Item {
                id: heading
                required property string section
                readonly property bool shown: section !== "" && section !== list.inUse
                width: ListView.view.width
                height: shown ? words.implicitHeight + 14 : 0
                PC3.Label {
                    id: words
                    visible: heading.shown
                    x: 10
                    y: 10
                    text: heading.section
                    textFormat: Text.PlainText
                    color: Kirigami.Theme.highlightColor
                    font: Kirigami.Theme.smallFont
                }
            }
            model: PlasmaNM.AppletProxyModel {
                sourceModel: PlasmaNM.NetworkModel { id: source }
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
                // The first network in use shows its line; more of them, such as a cable beside Wi-Fi, stay small.
                readonly property bool first: index === 0
                // NetworkManager counts what a device carries only while someone asks for it.
                readonly property bool measured: used && networks.visible && networks.hub.expanded
                onMeasuredChanged: source.setDeviceStatisticsRefreshRateMs(model.DevicePath, measured ? 2000 : 0)
                Component.onCompleted: if (measured) source.setDeviceStatisticsRefreshRateMs(model.DevicePath, 2000)
                Component.onDestruction: if (measured) source.setDeviceStatisticsRefreshRateMs(model.DevicePath, 0)
                readonly property bool wireless: model.Type === PlasmaNM.Enums.Wireless
                readonly property string kind: ({ [PlasmaNM.Enums.StaticWep]: "WEP", [PlasmaNM.Enums.WpaPsk]: "WPA", [PlasmaNM.Enums.WpaEap]: "WPA",
                    [PlasmaNM.Enums.Wpa2Psk]: "WPA2", [PlasmaNM.Enums.Wpa2Eap]: "WPA2", [PlasmaNM.Enums.SAE]: "WPA3" })[model.SecurityType] ?? ""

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

                width: ListView.view.width - 14      // beside the bar that scrolls
                Binding {
                    when: entry.index === 0
                    target: list
                    property: "inUse"
                    value: entry.used ? entry.model.Section : ""
                }
                spacing: 0

                Timer {
                    running: entry.measured
                    interval: 2000
                    repeat: true
                    triggeredOnStart: true
                    onTriggered: {
                        if (entry.lastDown > 0) {
                            entry.down = Math.max(0, entry.model.RxBytes - entry.lastDown) / 2;
                            entry.up = Math.max(0, entry.model.TxBytes - entry.lastUp) / 2;
                            graph.down = graph.add(graph.down, entry.down);
                            graph.up = graph.add(graph.up, entry.up);
                        }
                        entry.lastDown = entry.model.RxBytes;
                        entry.lastUp = entry.model.TxBytes;
                    }
                }

                // The network in use: a card with what it carries.
                Item {
                    visible: entry.used
                    Layout.fillWidth: true
                    Layout.bottomMargin: 4
                    implicitHeight: visible ? inUse.implicitHeight + 24 : 0
                    Valcon.Card { anchors.fill: parent; radius: 12; warm: 0.3 }
                    ColumnLayout {
                        id: inUse
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 12 }
                        spacing: 8
                        RowLayout {
                            spacing: Kirigami.Units.largeSpacing
                            Signal {
                                visible: entry.wireless
                                strength: entry.model.Signal
                                ink: Kirigami.Theme.highlightColor
                            }
                            Kirigami.Icon {
                                visible: !entry.wireless
                                source: entry.model.ConnectionIcon + "-symbolic"
                                isMask: true
                                color: Kirigami.Theme.highlightColor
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
                                    font.weight: Font.DemiBold
                                    font.pixelSize: Kirigami.Theme.defaultFont.pixelSize + 2
                                }
                                PC3.Label {
                                    text: (entry.open && entry.wireless ? "Connected. Open: others can read what is not encrypted" : "Connected")
                                        + (entry.first ? "" : `, down ${entry.speed(entry.down)}, up ${entry.speed(entry.up)}`)
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                    opacity: 0.75
                                    font: Kirigami.Theme.smallFont
                                }
                            }
                            Mark { visible: entry.kind !== ""; text: entry.kind }
                            PC3.ToolButton {
                                visible: !entry.first
                                text: "Disconnect"
                                Accessible.name: `Disconnect ${entry.model.ItemUniqueName}`
                                onClicked: entry.press()
                            }
                        }
                        Graph { id: graph; visible: entry.first; Layout.fillWidth: true }
                        Flow {
                            visible: entry.first      // side by side, or below each other with large letters
                            Layout.fillWidth: true
                            spacing: 6
                            Row {
                                spacing: 6
                                rightPadding: 8
                                Rectangle { width: 10; height: 2; color: Kirigami.Theme.highlightColor; anchors.verticalCenter: parent.verticalCenter }
                                PC3.Label { text: `Down ${entry.speed(entry.down)}`; font: Kirigami.Theme.smallFont }
                            }
                            Row {
                                spacing: 6
                                Rectangle { width: 10; height: 2; color: Kirigami.Theme.textColor; opacity: 0.45; anchors.verticalCenter: parent.verticalCenter }
                                PC3.Label { text: `Up ${entry.speed(entry.up)}`; font: Kirigami.Theme.smallFont }
                            }
                        }
                        RowLayout {
                            visible: entry.first
                            spacing: Kirigami.Units.smallSpacing
                            Item { Layout.fillWidth: true }
                            PC3.ToolButton {
                                visible: networks.hub.traffic
                                text: "Live traffic"
                                onClicked: networks.hub.start("/usr/bin/valcon-monitor --traffic")
                            }
                            PC3.ToolButton {
                                text: "Disconnect"
                                Accessible.name: `Disconnect ${entry.model.ItemUniqueName}`
                                onClicked: entry.press()
                            }
                        }
                    }
                }
                // Every other network: one line.
                PC3.ItemDelegate {
                    id: line
                    visible: !entry.used
                    Layout.fillWidth: true
                    Accessible.name: entry.model.ItemUniqueName
                    onClicked: entry.press()
                    contentItem: RowLayout {
                        spacing: Kirigami.Units.largeSpacing
                        Signal {
                            visible: entry.wireless
                            strength: entry.model.Signal
                        }
                        Kirigami.Icon {
                            visible: !entry.wireless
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
                            }
                            PC3.Label {
                                Layout.fillWidth: true
                                text: entry.busy ? "Connecting…" : entry.known ? "Saved" : entry.open ? "Open: others can read what is not encrypted"
                                    : entry.simple ? "Needs a password" : "Needs a user name and password"
                                opacity: 0.75
                                elide: Text.ElideRight
                                font: Kirigami.Theme.smallFont
                            }
                        }
                        Kirigami.Icon {
                            visible: entry.wireless && !entry.open && !(line.hovered || line.visualFocus || entry.busy)
                            source: "object-locked-symbolic"
                            opacity: 0.6
                            Layout.preferredWidth: Kirigami.Units.iconSizes.small
                            Layout.preferredHeight: Kirigami.Units.iconSizes.small
                        }
                        PC3.Label {
                            visible: line.hovered || line.visualFocus || entry.busy
                            text: entry.busy ? "Cancel" : "Connect"
                            color: Kirigami.Theme.highlightColor
                            font: Kirigami.Theme.smallFont
                        }
                    }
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
