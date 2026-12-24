/* SPDX-FileCopyrightText: 2026 CAZO NET
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import org.kde.kirigami as Kirigami
import org.kde.spectacle.private

/**
 * A way to take a picture or a film, as a card. The line at its foot fills while a delay runs.
 */
T.DelayButton {
    id: root
    property string iconName
    property string note
    property bool large: false

    delay: 1
    transition: null
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    padding: large ? 16 : 12
    implicitWidth: Math.max(large ? 148 : 124, implicitContentWidth + leftPadding + rightPadding)
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
    Accessible.name: text
    Accessible.description: note

    background: LitCard {
        cut: root.large ? 22 : 16
        radius: root.large ? 14 : 12
        lift: root.down ? 0.02 : root.hovered ? 0.05 : 0
        warm: root.progress > 0 ? 0.2 : root.hovered ? 0.1 : 0
        framed: root.visualFocus
        Rectangle {
            x: 14
            y: parent.height - 3
            height: 2
            width: (parent.width - 28 - parent.cut) * root.progress
            color: root.background.accent
        }
    }

    contentItem: ColumnLayout {
        spacing: root.large ? 10 : 6
        Kirigami.Icon {
            source: root.iconName
            isMask: true
            color: root.background.accent
            Layout.preferredWidth: root.large ? 32 : 22
            Layout.preferredHeight: Layout.preferredWidth
        }
        Text {
            Layout.fillWidth: true
            text: root.text
            textFormat: Text.PlainText
            font.family: root.font.family
            font.pointSize: root.font.pointSize
            font.weight: Font.DemiBold
            color: root.palette.windowText
            wrapMode: Text.Wrap
            maximumLineCount: 2
        }
        Text {
            Layout.fillWidth: true
            visible: root.large && text.length > 0
            text: root.note.split(", ")[0]
            textFormat: Text.PlainText
            font.family: root.font.family
            font.pointSize: root.font.pointSize * 0.85
            color: root.palette.placeholderText
            elide: Text.ElideRight
        }
        Item {
            Layout.fillHeight: true
        }
    }
}
