import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kquickcontrolsaddons as KQuickControlsAddons
import org.kde.plasma.components as PlasmaComponents3
import org.kde.notificationmanager as NotificationManager

import "../components" as Components

// A notification as Valcon draws it, on the desktop and in the list behind the bell: the icon on the
// left, beside it who writes, what and the buttons. A line at the bottom shows how long it still stays.
BaseDelegate {
    id: delegateRoot

    readonly property bool onDesktop: modelInterface.maximumLineCount > 0
    readonly property bool critical: modelInterface.urgency === NotificationManager.Notifications.CriticalUrgency
    readonly property bool counting: onDesktop && !critical && modelInterface.timeout > 0
    readonly property int edge: Kirigami.Units.largeSpacing

    Layout.preferredWidth: footerLoader.item ? footerLoader.item.implicitWidth + sign.width + columnSpacing + 2 * edge : -1

    body: bodyLabel
    icon: icon
    footer: footerLoader.item
    columns: 2
    columnSpacing: Kirigami.Units.largeSpacing + Kirigami.Units.smallSpacing

    Accessible.role: onDesktop ? Accessible.Notification : Accessible.NoRole

    Item {
        id: sign
        Layout.row: 0
        Layout.column: 0
        Layout.rowSpan: 4
        Layout.alignment: Qt.AlignTop
        Layout.leftMargin: delegateRoot.onDesktop ? delegateRoot.edge : 0
        Layout.topMargin: delegateRoot.edge + Kirigami.Units.smallSpacing
        Layout.preferredWidth: Kirigami.Units.iconSizes.large
        Layout.preferredHeight: Kirigami.Units.iconSizes.large

        Components.Icon {
            id: icon
            anchors.fill: parent
            modelInterface: delegateRoot.modelInterface
        }
        Kirigami.Icon {
            anchors.fill: parent
            visible: !icon.visible
            source: delegateRoot.modelInterface.applicationIconSource || "notifications-symbolic"
            fallback: "notifications-symbolic"
        }
    }

    RowLayout {
        Layout.row: 0
        Layout.column: 1
        Layout.fillWidth: true
        Layout.topMargin: delegateRoot.onDesktop ? Kirigami.Units.smallSpacing : 0
        spacing: Kirigami.Units.smallSpacing

        Kirigami.Icon {     // whose picture the large one is, such as a messenger's
            Layout.preferredWidth: Kirigami.Units.iconSizes.small
            Layout.preferredHeight: Kirigami.Units.iconSizes.small
            source: delegateRoot.modelInterface.applicationIconSource
            visible: icon.visible && valid && source != delegateRoot.modelInterface.icon
        }
        PlasmaComponents3.Label {
            Layout.fillWidth: true
            text: delegateRoot.modelInterface.applicationName
                  + (delegateRoot.modelInterface.originName ? " · " + delegateRoot.modelInterface.originName : "")
            textFormat: Text.PlainText
            elide: Text.ElideMiddle
            maximumLineCount: 1
            font: Kirigami.Theme.smallFont
            color: delegateRoot.critical ? Kirigami.Theme.negativeTextColor : Kirigami.Theme.textColor
            opacity: delegateRoot.critical ? 1 : 0.75
        }
        Components.HeadingButtons {
            modelInterface: delegateRoot.modelInterface
        }
    }

    Components.Summary {
        id: summary
        Layout.row: 1
        Layout.column: 1
        Layout.fillWidth: true
        Layout.rightMargin: delegateRoot.edge
        modelInterface: delegateRoot.modelInterface

        KQuickControlsAddons.MouseEventListener {
            anchors.fill: parent
            visible: delegateRoot.modelInterface.hasDefaultAction && !delegateRoot.hasBodyText
            onClicked: delegateRoot.modelInterface.defaultActionInvoked()
        }
    }

    KQuickControlsAddons.MouseEventListener {
        Layout.row: 2
        Layout.column: 1
        Layout.fillWidth: true
        Layout.fillHeight: delegateRoot.onDesktop
        Layout.rightMargin: delegateRoot.edge
        Layout.topMargin: 2
        Layout.maximumHeight: delegateRoot.onDesktop ? Kirigami.Units.gridUnit * delegateRoot.modelInterface.maximumLineCount : Number.POSITIVE_INFINITY
        implicitWidth: -1       // the text must not widen the notification, or both wait for each other
        implicitHeight: scroll.implicitHeight
        visible: delegateRoot.hasBodyText
        onClicked: {
            if (delegateRoot.modelInterface.hasDefaultAction) {
                delegateRoot.modelInterface.defaultActionInvoked();
            }
        }

        PlasmaComponents3.ScrollView {
            id: scroll
            anchors.fill: parent
            implicitWidth: 0
            implicitHeight: bodyLabel.implicitHeight
            contentWidth: bodyLabel.width
            contentHeight: bodyLabel.implicitHeight
            PlasmaComponents3.ScrollBar.vertical.visible: delegateRoot.onDesktop && bodyLabel.implicitHeight > parent.Layout.maximumHeight
            PlasmaComponents3.ScrollBar.horizontal.visible: false

            Components.Body {
                id: bodyLabel
                width: scroll.width
                opacity: 0.8
                modelInterface: delegateRoot.modelInterface
                Accessible.ignored: true    // the notification itself is described
            }
        }
    }

    Components.FooterLoader {
        id: footerLoader
        Layout.row: 3
        Layout.column: 1
        Layout.fillWidth: true
        Layout.rightMargin: delegateRoot.edge
        Layout.topMargin: Kirigami.Units.largeSpacing
        modelInterface: delegateRoot.modelInterface
        iconContainerItem: icon
    }

    Rectangle {     // how long it stays
        Layout.row: 4
        Layout.column: 0
        Layout.columnSpan: 2
        Layout.fillWidth: true
        Layout.topMargin: delegateRoot.edge
        Layout.leftMargin: delegateRoot.edge
        Layout.rightMargin: delegateRoot.edge
        Layout.bottomMargin: Kirigami.Units.smallSpacing
        implicitHeight: 2
        radius: 1
        color: delegateRoot.counting ? Qt.alpha(Kirigami.Theme.textColor, 0.08) : "transparent"
        visible: delegateRoot.onDesktop

        Rectangle {
            anchors.left: parent.left
            visible: delegateRoot.counting
            width: Math.round(parent.width * Math.min(1, delegateRoot.modelInterface.remainingTime / delegateRoot.modelInterface.timeout))
            height: parent.height
            radius: 1
            color: Kirigami.Theme.highlightColor
        }
    }
}
