// The clock of the bar: the hours above the minutes, and the date below. It takes the place of
// DigitalClock.qml in a copy of Plasma's clock, which brings the calendar and the time zones.
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.plasma.private.digitalclock

MouseArea {
    id: main

    readonly property bool vertical: Plasmoid.formFactor === PlasmaCore.Types.Vertical
    readonly property date now: root.currentDateTimeInSelectedTimeZone
    // The settings of Plasma's clock: always 12 hours, as in the user's region, or always 24.
    readonly property bool twelve: Plasmoid.configuration.use24hFormat === Qt.Unchecked
        || (Plasmoid.configuration.use24hFormat === Qt.PartiallyChecked && /[aA]/.test(Qt.locale().timeFormat(Locale.ShortFormat)))

    readonly property bool seconds: Plasmoid.configuration.showSeconds === 2

    // Plasma's calendar and tooltip ask the clock for these.
    readonly property string timeFormat: twelve ? "h:mm ap" : "HH:mm"
    readonly property string timeFormatWithSeconds: twelve ? "h:mm:ss ap" : "HH:mm:ss"
    readonly property var dateFormatter: time => Qt.formatDate(time, Qt.locale(), Locale.ShortFormat)

    property bool wasExpanded

    Layout.minimumHeight: vertical ? content.implicitHeight + 32 : -1
    Layout.maximumHeight: vertical ? Layout.minimumHeight : Infinity
    Layout.minimumWidth: vertical ? -1 : content.implicitWidth + 24
    Layout.maximumWidth: vertical ? Infinity : Layout.minimumWidth

    Accessible.role: Accessible.Button
    Accessible.onPressAction: root.expanded = !root.expanded
    Keys.onReturnPressed: root.expanded = !root.expanded
    onPressed: wasExpanded = root.expanded
    onClicked: root.expanded = !wasExpanded

    Connections {
        target: Plasmoid
        function onContextualActionsAboutToShow() {
            ClipboardMenu.secondsIncluded = false;
            ClipboardMenu.currentDate = main.now;
        }
    }

    component Line: Text {
        Layout.alignment: Qt.AlignHCenter
        color: Kirigami.Theme.textColor
        renderType: Text.NativeRendering
        textFormat: Text.PlainText
    }

    Rectangle {
        anchors.fill: parent
        color: Qt.alpha(Kirigami.Theme.textColor, main.containsMouse || main.activeFocus || root.expanded ? 0.07 : 0)
    }
    ColumnLayout {
        id: content
        anchors { centerIn: parent; verticalCenterOffset: main.vertical ? -6 : 0 }
        spacing: 0
        GridLayout {
            Layout.alignment: Qt.AlignHCenter
            flow: main.vertical ? GridLayout.TopToBottom : GridLayout.LeftToRight
            rowSpacing: 0
            columnSpacing: 0
            Repeater {
                model: main.vertical ? [main.twelve ? "h ap" : "HH", "mm"].concat(main.seconds ? ["ss"] : []) : [main.seconds ? main.timeFormatWithSeconds : main.timeFormat]
                // As high as the digits and a small gap, without the font's own space around them
                Item {
                    id: part
                    required property string modelData
                    Layout.alignment: Qt.AlignHCenter
                    implicitWidth: digits.implicitWidth
                    implicitHeight: Math.round(digits.font.pixelSize * 1.08)
                    Line {
                        id: digits
                        y: -Math.round(font.pixelSize * 0.255)
                        text: Qt.formatTime(main.now, part.modelData).replace(/\s*[^\d:]+$/, "")
                        font {
                            family: Kirigami.Theme.defaultFont.family
                            pointSize: Kirigami.Theme.defaultFont.pointSize * (main.vertical ? 1.84 : 1.3)
                            weight: Font.Medium
                        }
                    }
                }
            }
        }
        Line {
            Layout.topMargin: main.vertical ? 7 : 0
            text: (main.twelve ? Qt.formatTime(main.now, "AP") + (main.vertical ? "\n" : "  ") : "") + Qt.formatDate(main.now, "d MMM")
            horizontalAlignment: Text.AlignHCenter
            color: Kirigami.Theme.disabledTextColor
            font {
                family: Kirigami.Theme.defaultFont.family
                pointSize: Kirigami.Theme.defaultFont.pointSize * 0.85
            }
        }
    }
}
