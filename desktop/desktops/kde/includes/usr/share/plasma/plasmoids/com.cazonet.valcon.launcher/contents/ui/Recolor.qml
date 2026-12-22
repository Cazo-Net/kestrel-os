// Without 3D, KSvg 6.13 leaves the bar, pop-ups and marks in the old color when the colors change: it
// draws them once more before the new colors arrive, and then finds those pictures again, because it
// stores them by size and not by color. Later versions repaired it. When the style gets another name,
// KSvg empties its store and draws everything anew, so the name changes here for a moment.
import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.ksvg as KSvg

Item {
    readonly property string colors: [Kirigami.Theme.backgroundColor, Kirigami.Theme.textColor, Kirigami.Theme.highlightColor].join()

    onColorsChanged: if (GraphicsInfo.api === GraphicsInfo.Software) {
        const style = KSvg.ImageSet.imageSetName;
        KSvg.ImageSet.imageSetName = style === "valcon-dark" ? "valcon-light" : "valcon-dark";
        KSvg.ImageSet.imageSetName = style;
    }
}
