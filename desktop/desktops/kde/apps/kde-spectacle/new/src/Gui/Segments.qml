/* SPDX-FileCopyrightText: 2026 CAZO NET
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import org.kde.kirigami as Kirigami
import org.kde.spectacle.private

/**
 * The choice between screenshots and recordings. The chosen one is a small lit card.
 */
T.Control {
    id: root
    property int currentIndex: 0
    property var entries: [
        {text: i18nc("@title:tab", "Screenshot"), icon: "camera-photo"},
        {text: i18nc("@title:tab", "Recording"), icon: "camera-video"}
    ]

    padding: 4
    implicitWidth: implicitContentWidth + leftPadding + rightPadding
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
    background: LitCard {
        radius: 12
        cut: 13
    }
    contentItem: RowLayout {
        spacing: 4
        Repeater {
            model: root.entries
            delegate: T.TabButton {
                id: entry
                required property var modelData
                required property int index
                Layout.fillWidth: true
                Layout.preferredWidth: implicitWidth
                checkable: false
                checked: root.currentIndex === index
                text: modelData.text
                hoverEnabled: true
                focusPolicy: Qt.StrongFocus
                leftPadding: 14
                rightPadding: 14
                topPadding: 7
                bottomPadding: 7
                implicitWidth: implicitContentWidth + leftPadding + rightPadding
                implicitHeight: implicitContentHeight + topPadding + bottomPadding
                onClicked: root.currentIndex = index
                background: LitCard {
                    radius: 9
                    cut: 10
                    opacity: entry.checked || entry.hovered || entry.visualFocus ? 1 : 0
                    warm: entry.checked ? 0.24 : 0
                    framed: entry.visualFocus
                }
                contentItem: RowLayout {
                    spacing: 8
                    Item {
                        Layout.fillWidth: true
                    }
                    Kirigami.Icon {
                        Layout.preferredWidth: 18
                        Layout.preferredHeight: 18
                        source: entry.modelData.icon
                        isMask: true
                        color: entry.checked ? entry.background.accent : entry.palette.windowText
                    }
                    Text {
                        text: entry.text
                        textFormat: Text.PlainText
                        font: entry.font
                        color: entry.palette.windowText
                    }
                    Item {
                        Layout.fillWidth: true
                    }
                }
            }
        }
    }
}
