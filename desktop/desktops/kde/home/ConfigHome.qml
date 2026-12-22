import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kcmutils as KCM
import org.kde.kirigami as Kirigami

// What the home screen shows.
KCM.SimpleKCM {
    property alias cfg_homeClock: clock.checked
    property alias cfg_homeStrip: strip.checked
    property alias cfg_homeContinue: work.checked
    property alias cfg_homeFiles: files.checked
    property alias cfg_homeToday: today.checked
    property alias cfg_homeComputer: computer.checked
    property alias cfg_homeSearch: search.checked

    Kirigami.FormLayout {
        QQC2.CheckBox { id: clock; Kirigami.FormData.label: i18n("Show:"); text: i18n("Clock and date") }
        QQC2.CheckBox { id: search; text: i18n("Search") }
        QQC2.CheckBox { id: strip; text: i18n("The strip above the search") }
        QQC2.CheckBox { id: work; Kirigami.FormData.label: i18n("On the strip:"); enabled: strip.checked; text: i18n("What you worked on last, which can name a client") }
        QQC2.CheckBox { id: files; enabled: strip.checked; text: i18n("Recent files") }
        QQC2.CheckBox { id: today; enabled: strip.checked; text: i18n("Today") }
        QQC2.CheckBox { id: computer; enabled: strip.checked; text: i18n("This computer") }
    }
}
