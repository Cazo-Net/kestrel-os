// The open panel: the switch, the block and the private browser.
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3

Item {
    id: panel

    required property var hub
    readonly property var now: hub.now
    readonly property bool busy: hub.running !== ""
    readonly property bool active: now.vpn !== null
    readonly property int gap: Kirigami.Units.largeSpacing

    Layout.minimumWidth: Kirigami.Units.gridUnit * 20
    Layout.preferredWidth: Layout.minimumWidth
    Layout.maximumWidth: Layout.minimumWidth
    Layout.minimumHeight: column.implicitHeight + gap * 2
    Layout.preferredHeight: Layout.minimumHeight
    Layout.maximumHeight: Layout.minimumHeight

    // The keyboard starts at the switch, or at "Add a VPN" when there is none yet. Only who uses it sees a frame there.
    // Plasma fades that frame out when the panel closes. The closed panel draws nothing, so that never ended, and the
    // bar woke up 62 times a second from then on.
    function takeFocus() {
        if (hub.expanded) {
            (power.visible ? power : add).forceActiveFocus(hub.byKeys ? Qt.ShortcutFocusReason : Qt.OtherFocusReason);
        }
    }
    Component.onCompleted: takeFocus()
    Connections {
        target: panel.hub
        function onExpandedChanged() { Qt.callLater(panel.takeFocus); }
        function onKnownChanged() { Qt.callLater(panel.takeFocus); }
    }

    component Words: PC3.Label {
        Layout.fillWidth: true
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
    }
    component Note: Words {
        font: Kirigami.Theme.smallFont
        opacity: 0.75
    }
    component Line: Rectangle {
        Layout.fillWidth: true
        implicitHeight: 1
        color: Kirigami.Theme.textColor
        opacity: 0.14
    }

    ColumnLayout {
        id: column
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: panel.gap }
        spacing: panel.gap

        RowLayout {
            spacing: panel.gap
            Kirigami.Icon {
                source: panel.hub.symbol
                isMask: true
                color: panel.hub.ink
                Layout.preferredWidth: Kirigami.Units.iconSizes.medium
                Layout.preferredHeight: Kirigami.Units.iconSizes.medium
            }
            ColumnLayout {
                spacing: 0
                PC3.Label { text: "VPN"; font.weight: Font.DemiBold }
                Words { text: panel.busy ? "Working…" : panel.now.title }
            }
            PC3.Switch {
                id: power
                visible: panel.hub.known.length > 0 || panel.active
                enabled: !panel.busy
                Accessible.name: "VPN"
                // A click changes nothing here by itself: the switch follows the real state.
                checked: panel.active
                onClicked: {
                    panel.hub.change(panel.active ? "off" : `on ${choice.uuid}`);
                    checked = Qt.binding(() => panel.active);
                }
            }
        }
        Note {
            visible: text !== ""
            text: panel.now.detail
        }
        RowLayout {
            visible: panel.hub.address !== ""
            spacing: panel.gap
            ColumnLayout {
                spacing: 0
                Note { text: "Your address in the VPN" }
                Words { text: panel.hub.address; font.family: "monospace"; wrapMode: Text.WrapAnywhere }
            }
            PC3.Button {
                text: panel.hub.copied ? "Copied" : "Copy"
                icon.name: panel.hub.copied ? "dialog-ok-apply" : "edit-copy"
                Accessible.name: "Copy your address in the VPN"
                onClicked: panel.hub.copyAddress()
            }
        }
        Words {
            visible: text !== ""
            text: panel.hub.problem
            color: Kirigami.Theme.negativeTextColor
        }

        PC3.ComboBox {
            id: choice
            readonly property string uuid: currentIndex >= 0 && /^[0-9a-f-]{36}$/.test(panel.hub.known[currentIndex]?.uuid ?? "") ? panel.hub.known[currentIndex].uuid : ""
            visible: panel.hub.known.length > 1
            enabled: !panel.busy
            Layout.fillWidth: true
            Accessible.name: "Which VPN"
            model: panel.hub.known.map(each => each.name)
            onModelChanged: currentIndex = Math.max(0, panel.hub.known.findIndex(each => each.active), panel.hub.known.some(each => each.active) ? 0 : panel.hub.known.findIndex(each => each.last))
            onActivated: if (panel.active && !panel.hub.known[currentIndex].active) panel.hub.change(`on ${uuid}`)
        }
        PC3.CheckBox {
            id: block
            visible: power.visible || checked
            enabled: !panel.busy
            text: "Block everything outside the VPN"
            checked: panel.now.block !== "off"
            onClicked: {
                panel.hub.change(`block ${panel.now.block === "off" ? "on" : "off"}`);
                checked = Qt.binding(() => panel.now.block !== "off");
            }
        }
        PC3.Button {
            id: add
            visible: !power.visible
            text: "Add a VPN…"
            icon.name: "list-add"
            Layout.fillWidth: true
            onClicked: panel.hub.open("window")
        }

        Line {}
        PC3.Button {
            text: "Open private browser"
            icon.name: "valcon-private-browser"
            Layout.fillWidth: true
            onClicked: panel.hub.open("browse")
        }
        Note { text: "Only this browser uses the Tor network. Your scans and other programs don't." }
        PC3.ToolButton {
            text: "More privacy settings"
            icon.name: "configure"
            Layout.alignment: Qt.AlignRight
            onClicked: panel.hub.open("window")
        }
    }
}
