// The clock of the bar: the date and the time in one line, or below each other on a bar at a side.
// It takes the place of DigitalClock.qml in a copy of Plasma's clock, which brings the calendar and the time zones.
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

    // Most of the world puts the day before the month.
    readonly property string dayFormat: /^[^d]*M/.test(Qt.locale().dateFormat(Locale.ShortFormat)) ? "ddd, MMM d" : "ddd d MMM"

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
    Loader {
        id: content
        anchors.centerIn: parent
        sourceComponent: main.vertical ? tall : wide
    }
    Component {
        id: wide
        Line {
            text: main.now.toLocaleDateString(Qt.locale(), main.dayFormat) + "   "
                + main.now.toLocaleTimeString(Qt.locale(), main.seconds ? main.timeFormatWithSeconds : main.timeFormat).toUpperCase()
            font {
                family: Kirigami.Theme.defaultFont.family
                pointSize: Kirigami.Theme.defaultFont.pointSize
                weight: Font.Medium
            }
        }
    }
    Component {
        id: tall
        ColumnLayout {
            spacing: 0
            Repeater {
                model: [main.twelve ? "h ap" : "HH", "mm"].concat(main.seconds ? ["ss"] : [])
                Line {
                    required property string modelData
                    text: Qt.formatTime(main.now, modelData).replace(/\s*[^\d:]+$/, "")
                    font { family: Kirigami.Theme.defaultFont.family; pointSize: Kirigami.Theme.defaultFont.pointSize * 1.4; weight: Font.Medium }
                }
            }
            Line {
                text: (main.twelve ? main.now.toLocaleTimeString(Qt.locale(), "AP") + "\n" : "") + main.now.toLocaleDateString(Qt.locale(), "d MMM")
                horizontalAlignment: Text.AlignHCenter
                color: Kirigami.Theme.disabledTextColor
                font { family: Kirigami.Theme.defaultFont.family; pointSize: Kirigami.Theme.defaultFont.pointSize * 0.85 }
            }
        }
    }
}
