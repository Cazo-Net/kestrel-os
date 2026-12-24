/* SPDX-FileCopyrightText: 2026 CAZO NET
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import org.kde.spectacle.private

/**
 * A card with a heading in the accent color around settings.
 */
T.Control {
    id: root
    property string title
    default property alias settings: column.data

    padding: 16
    bottomPadding: 14
    implicitWidth: implicitContentWidth + leftPadding + rightPadding
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
    background: LitCard { }
    contentItem: ColumnLayout {
        id: column
        spacing: 10
        Text {
            text: root.title
            textFormat: Text.PlainText
            font.family: root.font.family
            font.pointSize: root.font.pointSize * 1.05
            font.weight: Font.DemiBold
            color: root.background.accent
        }
    }
}
