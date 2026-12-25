// The VPN: whether traffic really goes through it, and the VPNs to choose from.
// Their names come from files of others, so they are plain text.
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3
import com.cazonet.valcon as Valcon

ColumnLayout {
    id: vpn

    required property var hub
    signal back

    readonly property var now: hub.vpn
    readonly property bool fine: now.state === "on"
    readonly property bool doubt: !!now.warn
    readonly property color tone: doubt ? Kirigami.Theme.neutralTextColor : fine ? Kirigami.Theme.highlightColor : Kirigami.Theme.textColor
    readonly property var ways: ({ vpn: "through the VPN", outside: "outside the VPN", blocked: "blocked", none: "not there" })
    property string busy: ""        // the id of the VPN that is being turned on or off

    function turn(each) {
        if (/^[0-9a-f-]{36}$/.test(each.id)) {
            busy = each.id;
            hub.quick(each.on ? "vpn off" : `vpn on ${each.id}`);
        }
    }
    onNowChanged: busy = ""

    spacing: Kirigami.Units.smallSpacing

    Head {
        title: "VPN"
        onBack: vpn.back()
    }

    Item {
        Layout.fillWidth: true
        implicitHeight: state.implicitHeight + 28
        Valcon.Card {
            anchors.fill: parent
            radius: 12
            warm: vpn.fine ? 0.3 : 0
            edge: vpn.doubt ? Kirigami.Theme.neutralTextColor : vpn.fine ? Qt.alpha(Kirigami.Theme.highlightColor, 0.27) : over(0.17)
        }
        ColumnLayout {
            id: state
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 }
            spacing: 10
            RowLayout {
                spacing: 12
                Kirigami.Icon {
                    source: "network-vpn-symbolic"
                    isMask: true
                    color: vpn.tone
                    Layout.preferredWidth: Kirigami.Units.iconSizes.medium
                    Layout.preferredHeight: Kirigami.Units.iconSizes.medium
                    Layout.alignment: Qt.AlignTop
                }
                ColumnLayout {
                    spacing: 2
                    PC3.Label {
                        Layout.fillWidth: true
                        text: vpn.now.name && vpn.fine ? `On: ${vpn.now.name}` : vpn.now.title
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        font.weight: Font.DemiBold
                        font.pixelSize: Kirigami.Theme.defaultFont.pixelSize + 2
                    }
                    PC3.Label {
                        Layout.fillWidth: true
                        visible: text !== ""
                        text: vpn.now.detail ?? ""
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        opacity: 0.8
                        font: Kirigami.Theme.smallFont
                    }
                }
                PC3.Switch {
                    visible: !!vpn.now.on || (vpn.now.known ?? []).length > 0     // nothing to turn on without a VPN
                    enabled: vpn.busy === ""
                    Layout.alignment: Qt.AlignTop
                    Accessible.name: "VPN"
                    checked: !!vpn.now.on
                    onToggled: {
                        vpn.busy = "all";
                        vpn.hub.quick(vpn.now.on ? "vpn off" : "vpn on");
                    }
                }
            }
            // Where each kind of traffic goes now.
            Flow {
                Layout.fillWidth: true
                visible: !!vpn.now.routes && vpn.now.state !== "off"
                spacing: 6
                Repeater {
                    model: Object.keys(vpn.now.routes ?? {})
                    Mark {
                        required property string modelData
                        readonly property string way: vpn.now.routes[modelData]
                        text: `${modelData} ${vpn.ways[way] ?? way}`
                        ink: way === "outside" ? Kirigami.Theme.neutralTextColor : way === "vpn" ? Kirigami.Theme.highlightColor : Kirigami.Theme.textColor
                    }
                }
            }
        }
    }

    PC3.ScrollView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        ListView {
            id: list
            clip: true
            spacing: 2
            model: vpn.now.known ?? []
            delegate: PC3.ItemDelegate {
                id: line
                required property var modelData
                width: ListView.view.width
                enabled: vpn.busy === ""
                Accessible.name: modelData.name
                Accessible.description: modelData.on ? "On" : "Off"
                onClicked: vpn.turn(modelData)
                contentItem: RowLayout {
                    spacing: Kirigami.Units.largeSpacing
                    Rectangle {
                        width: 8
                        height: 8
                        radius: 4
                        color: line.modelData.on ? Kirigami.Theme.highlightColor : "transparent"
                        border.color: line.modelData.on ? Kirigami.Theme.highlightColor : Qt.alpha(Kirigami.Theme.textColor, 0.45)
                        Layout.leftMargin: 5
                        Layout.rightMargin: 5
                    }
                    ColumnLayout {
                        spacing: 0
                        PC3.Label {
                            Layout.fillWidth: true
                            text: line.modelData.name
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            font.weight: line.modelData.on ? Font.DemiBold : Font.Normal
                        }
                        PC3.Label {
                            Layout.fillWidth: true
                            text: vpn.busy === line.modelData.id ? "Working…" : line.modelData.on ? "In use" : "Off"
                            opacity: 0.75
                            font: Kirigami.Theme.smallFont
                        }
                    }
                    PC3.Label {
                        visible: (line.hovered || line.visualFocus) && vpn.busy === ""
                        text: line.modelData.on ? "Turn off" : "Turn on"
                        color: Kirigami.Theme.highlightColor
                        font: Kirigami.Theme.smallFont
                    }
                }
            }
            PC3.Label {
                anchors.centerIn: parent
                width: parent.width - 40
                visible: list.count === 0
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                text: "No VPN added yet. Add the file from your VPN service in the settings."
                opacity: 0.75
            }
        }
    }

    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Kirigami.Theme.textColor; opacity: 0.13 }
    RowLayout {
        spacing: Kirigami.Units.smallSpacing
        PC3.Label {
            Layout.fillWidth: true
            visible: !!vpn.now.block
            elide: Text.ElideRight
            text: ({ on: "Traffic outside the VPN is blocked", off: "Nothing is blocked outside the VPN", paused: "The block rests while you sign in" })[vpn.now.block] ?? "The block can't be confirmed"
            opacity: 0.8
            font: Kirigami.Theme.smallFont
        }
        Item { Layout.fillWidth: true; visible: !vpn.now.block }
        PC3.ToolButton {
            icon.name: "configure-symbolic"
            text: "VPN settings"
            onClicked: vpn.hub.settings("vpn")
        }
    }
}
