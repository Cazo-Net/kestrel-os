import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.plasma5support as P5Support
import org.kde.plasma.plasmoid
import org.kde.plasma.private.kicker as Kicker
import com.cazonet.valcon as Valcon
import com.cazonet.valcon.system as System

// Valcon's home screen: the clock, a strip with what matters now, and the search. It lies between
// the wallpaper and the widgets. The hook 0605-valcon-home puts it into a copy of Plasma's desktop.
Item {
    id: home

    readonly property bool small: width < 1500 || height < 860
    readonly property int margin: small ? 48 : 94
    readonly property real size: Kirigami.Theme.defaultFont.pointSize * (small ? 0.92 : 1)
    readonly property color back: Kirigami.Theme.backgroundColor
    readonly property color ink: Kirigami.Theme.textColor
    readonly property color line: Kirigami.ColorUtils.linearInterpolation(back, ink, 0.14)

    Kirigami.Theme.inherit: false
    Kirigami.Theme.colorSet: Kirigami.Theme.Window
    anchors.fill: parent

    component Words: Text {
        color: home.ink
        textFormat: Text.PlainText
        elide: Text.ElideRight
        renderType: Text.NativeRendering
        font { family: Kirigami.Theme.defaultFont.family; pointSize: home.size * 1.23 }
    }
    component Quiet: Words {
        color: Kirigami.Theme.disabledTextColor
        font.pointSize: home.size * 1.02
    }

    // Where the hidden bar is.
    Rectangle {
        anchors.verticalCenter: parent.verticalCenter
        width: 5
        height: 200
        color: Kirigami.Theme.highlightColor
    }

    P5Support.DataSource {
        id: clock
        readonly property date now: data["Local"]?.DateTime ?? new Date()
        engine: "time"
        connectedSources: ["Local"]
        interval: 60000
        intervalAlignment: P5Support.Types.AlignToMinute
    }
    Column {
        x: home.margin
        y: home.small ? 54 : 88
        spacing: home.small ? 18 : 28
        visible: Plasmoid.configuration.homeClock
        // As high as the digits, without the font's space above and below them
        Item {
            width: digits.width
            height: digits.font.pixelSize * 0.693
            Text {
                id: digits
                y: -font.pixelSize * 0.442
                text: Qt.formatTime(clock.now, /[aA]/.test(Qt.locale().timeFormat(Locale.ShortFormat)) ? "h:mm" : "HH:mm")
                color: Kirigami.ColorUtils.linearInterpolation(home.ink, "white", 0.6)
                renderType: Text.NativeRendering
                font { family: "Saira Valcon Clock"; pixelSize: home.small ? 110 : 150; letterSpacing: -2 }
            }
        }
        Words {
            leftPadding: 6
            text: Qt.formatDate(clock.now, "dddd d MMMM")
            font.pointSize: home.size * 1.57
        }
    }

    // The strip, with two of its corners cut off.
    Item {
        id: strip
        anchors { left: parent.left; right: parent.right; bottom: search.top; margins: home.margin; bottomMargin: home.small ? 14 : 24 }
        height: home.small ? 164 : 196
        visible: Plasmoid.configuration.homeStrip

        Canvas {
            anchors.fill: parent
            readonly property color fill: Kirigami.ColorUtils.linearInterpolation(home.back, home.ink, 0.012)
            onFillChanged: requestPaint()
            onPaint: {
                const c = getContext("2d");
                c.reset();
                c.fillStyle = fill;
                c.beginPath();
                c.moveTo(0, 0);
                c.lineTo(width - 22, 0);
                c.lineTo(width, 22);
                c.lineTo(width, height);
                c.lineTo(22, height);
                c.lineTo(0, height - 22);
                c.fill();
            }
        }
        RowLayout {
            anchors.fill: parent
            spacing: 0

            Part {
                Layout.preferredWidth: 560
                first: true
                title: i18n("Continue where you stopped")
                visible: Plasmoid.configuration.homeContinue

                System.Work { id: work }
                MouseArea {
                    id: last
                    readonly property bool task: work.title.length > 0
                    // The first of the recent files: its name and its folder
                    readonly property string file: files.count > 0 ? files.data(files.index(0, 0), Qt.DisplayRole) ?? "" : ""
                    readonly property string folder: files.count > 0 ? files.data(files.index(0, 0), Qt.UserRole + 1) ?? "" : ""
                    width: parent.width
                    height: words.height
                    enabled: task || file.length > 0
                    cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onClicked: {
                        if (!task) {
                            files.trigger(0, "", null);
                        } else if (/^[\w.-]+$/.test(work.app)) {
                            Qt.openUrlExternally(`applications:${work.app}.desktop`);
                        }
                    }
                    Column {
                        id: words
                        width: parent.width
                        spacing: 8
                        Words {
                            width: parent.width
                            text: last.task ? work.title : last.file || i18n("Nothing open yet")
                            font { pointSize: home.size * (home.small ? 1.7 : 2.05); weight: Font.Medium }
                        }
                        Row {
                            visible: last.task && work.progress >= 0
                            spacing: 16
                            Bar { anchors.verticalCenter: parent.verticalCenter; width: 300; height: 8; share: work.progress; tone: Kirigami.Theme.highlightColor }
                            Words { text: `${work.progress}%` }
                        }
                        Quiet {
                            width: parent.width
                            text: last.task ? work.text : last.file ? last.folder : i18n("The last thing you worked on shows up here")
                        }
                    }
                }
            }
            Part {
                title: i18n("Recent files")
                visible: Plasmoid.configuration.homeFiles

                Repeater {
                    model: files
                    delegate: MouseArea {
                        required property int index
                        required property var model
                        visible: index < 3
                        width: parent.width
                        height: visible ? (home.small ? 30 : 34) : 0
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: files.trigger(index, "", null)
                        Valcon.LineIcon {
                            id: icon
                            anchors.verticalCenter: parent.verticalCenter
                            width: 20
                            height: 20
                            line: Valcon.Apps.file(parent.model.display ?? "")
                            color: Kirigami.Theme.disabledTextColor
                        }
                        Words {
                            anchors { left: icon.right; leftMargin: 12; right: parent.right; verticalCenter: parent.verticalCenter }
                            text: parent.model.display ?? ""
                            elide: Text.ElideMiddle
                            color: parent.containsMouse ? Kirigami.Theme.highlightColor : home.ink
                        }
                    }
                }
                Quiet { visible: files.count === 0; text: i18n("No files yet") }
            }
            Today {
                visible: Plasmoid.configuration.homeToday
            }
            Part {
                title: i18n("This computer")
                visible: Plasmoid.configuration.homeComputer

                System.Load { id: load; running: strip.visible }
                Repeater {
                    model: [[i18n("Processor"), load.processor], [i18n("Memory"), load.memory], [i18n("Disk"), load.disk]]
                    delegate: Item {
                        required property var modelData
                        width: parent.width
                        height: home.small ? 30 : 34
                        Words { id: what; anchors.verticalCenter: parent.verticalCenter; width: 110; text: parent.modelData[0] }
                        Bar { anchors { left: what.right; right: number.left; rightMargin: 14; verticalCenter: parent.verticalCenter } height: 4; share: parent.modelData[1] }
                        Words { id: number; anchors { right: parent.right; rightMargin: Math.max(0, parent.width - 312); verticalCenter: parent.verticalCenter } width: 48; text: `${parent.modelData[1]}%` }
                    }
                }
            }
        }
    }

    Kicker.RecentUsageModel {
        id: files
        shownItems: Kicker.RecentUsageModel.OnlyDocs
        ordering: Kicker.RecentUsageModel.Recent
    }

    MouseArea {
        id: search
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: home.margin; rightMargin: home.margin; bottomMargin: home.small ? 24 : 40 }
        height: visible ? (home.small ? 54 : 64) : 0
        visible: Plasmoid.configuration.homeSearch
        hoverEnabled: true
        cursorShape: Qt.IBeamCursor
        onClicked: System.Shell.openLauncher()
        Accessible.role: Accessible.Button
        Accessible.name: hint.text

        Rectangle {
            anchors.fill: parent
            color: Kirigami.ColorUtils.linearInterpolation(home.back, home.ink, 0.012)
            border { width: 1; color: parent.containsMouse ? Kirigami.Theme.highlightColor : Kirigami.ColorUtils.linearInterpolation(home.back, home.ink, 0.22) }
        }
        Valcon.LineIcon {
            id: glass
            anchors { left: parent.left; leftMargin: 24; verticalCenter: parent.verticalCenter }
            line: "search"
            color: Kirigami.Theme.highlightColor
        }
        Words {
            id: hint
            anchors { left: glass.right; leftMargin: 18; verticalCenter: parent.verticalCenter }
            text: i18n("Open an app, find a file, or type a command")
            color: Qt.alpha(home.ink, 0.72)
            font.pointSize: home.size * 1.43
        }
        Rectangle {
            anchors { right: parent.right; rightMargin: 24; verticalCenter: parent.verticalCenter }
            width: key.implicitWidth + 16
            height: key.implicitHeight + 6
            color: "transparent"
            border { width: 1; color: Kirigami.ColorUtils.linearInterpolation(home.back, home.ink, 0.2) }
            Text {
                id: key
                anchors.centerIn: parent
                text: "Win"
                color: Qt.alpha(home.ink, 0.72)
                renderType: Text.NativeRendering
                font { family: "JetBrains Mono"; pointSize: home.size * 0.82; weight: Font.Medium }
            }
        }
    }

    // One part of the strip. The narrow ones share the width.
    component Part: Item {
        id: part
        property string title
        property bool first
        default property alias content: rows.data
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredWidth: 390
        Rectangle {
            visible: !part.first
            width: 1
            height: parent.height
            color: home.line
        }
        Quiet {
            id: heading
            x: home.small ? 20 : 28
            y: home.small ? 16 : 24
            text: part.title
        }
        Column {
            id: rows
            anchors { left: heading.left; right: parent.right; rightMargin: heading.x; top: heading.bottom; topMargin: home.small ? 6 : 10 }
        }
    }
    component Bar: Rectangle {
        id: bar
        property int share
        property color tone: Qt.alpha(home.ink, 0.88)
        color: Qt.alpha(home.ink, 0.14)
        Rectangle {
            width: parent.width * Math.max(0, Math.min(bar.share, 100)) / 100
            height: parent.height
            color: bar.tone
        }
    }

    // A short list for the day. A line can begin with a time.
    component Today: Part {
        id: today
        readonly property var lines: Plasmoid.configuration.homeList
        title: i18n("Today")
        Repeater {
            model: today.lines
            delegate: MouseArea {
                required property int index
                required property string modelData
                readonly property var parts: modelData.match(/^(\d{1,2}[:.]\d\d)\s+(.*)$/) ?? ["", "", modelData]
                visible: index < 3
                width: parent.width
                height: visible ? (home.small ? 30 : 34) : 0
                hoverEnabled: true
                Accessible.role: Accessible.CheckBox
                Accessible.name: modelData
                onClicked: Plasmoid.configuration.homeList = today.lines.filter((_, i) => i !== index)
                Words { id: when; anchors.verticalCenter: parent.verticalCenter; width: text.length ? 62 : 0; text: parent.parts[1]; color: Kirigami.Theme.highlightColor }
                Words {
                    anchors { left: when.right; right: parent.right; verticalCenter: parent.verticalCenter }
                    text: parent.parts[2]
                    font.strikeout: parent.containsMouse
                }
            }
        }
        TextInput {
            id: entry
            visible: today.lines.length < 3
            width: parent.width
            height: home.small ? 30 : 34
            verticalAlignment: TextInput.AlignVCenter
            color: home.ink
            selectionColor: Kirigami.Theme.highlightColor
            maximumLength: 80
            clip: true
            renderType: Text.NativeRendering
            font { family: Kirigami.Theme.defaultFont.family; pointSize: home.size * 1.23 }
            onAccepted: {
                const text = entry.text.trim();
                if (text.length) {
                    Plasmoid.configuration.homeList = [...today.lines, text].sort((a, b) => (parseFloat(a) || 99) - (parseFloat(b) || 99));
                    entry.clear();
                }
            }
            Quiet {
                anchors.verticalCenter: parent.verticalCenter
                visible: !entry.text.length && !entry.activeFocus
                text: today.lines.length ? i18n("Add a line") : i18n("Add a line, such as 15:00 Client call")
            }
        }
    }
}
