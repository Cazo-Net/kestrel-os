// Without 3D, KSvg 6.13 keeps the dock and the marks of menus in the old color when the colors change: it
// draws them once more before the new colors arrive, and then finds those pictures again. Later versions
// repaired it. Here its store of pictures is emptied the moment the new colors arrive.
import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.ksvg as KSvg

Item {
    readonly property string colors: [Kirigami.Theme.backgroundColor, Kirigami.Theme.textColor, Kirigami.Theme.highlightColor].join()

    onColorsChanged: if (GraphicsInfo.api === GraphicsInfo.Software) {
        // KSvg empties it when the folder changes.
        const folder = KSvg.ImageSet.basePath;
        KSvg.ImageSet.basePath = "";
        KSvg.ImageSet.basePath = folder;
    }
}
