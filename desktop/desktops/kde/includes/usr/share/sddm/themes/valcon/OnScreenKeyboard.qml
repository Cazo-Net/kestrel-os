import QtQuick
import QtQuick.VirtualKeyboard

// Loaded by Main.qml. Without a panel of our own, Qt would open its keyboard over the whole
// login screen whenever a field has focus.
InputPanel {
    property bool wanted
    visible: wanted && active
}
