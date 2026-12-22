// The applications of the bar: Home, the pinned ones and those with an open window.
import QtQuick
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid

PlasmoidItem {
    id: bar

    preferredRepresentation: fullRepresentation
    fullRepresentation: Entries {}
    Plasmoid.constraintHints: Plasmoid.CanFillArea
}
