import QtQuick

// A drawing in single lines, given as an SVG path on a 24 by 24 grid.
Image {
    property string path
    property color ink: config.muted
    property real size: 22

    width: size
    height: size
    sourceSize: Qt.size(size * Screen.devicePixelRatio, size * Screen.devicePixelRatio)
    source: path.length ? "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='" + path
                          + "' fill='none' stroke='" + String(ink).replace("#", "%23")
                          + "' stroke-width='1.6' stroke-linecap='round' stroke-linejoin='round'/></svg>" : ""
}
