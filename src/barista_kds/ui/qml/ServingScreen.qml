import QtQuick
import QtQuick.Controls
import "."

// Finished orders the customer hasn't got yet, as shown on the customer display.
Item {
    GridView {
        id: grid
        objectName: "serving"
        anchors { fill: parent; leftMargin: 20; rightMargin: 4 }
        cellWidth: Math.floor(width / Math.max(2, Math.floor(width / 300)))
        cellHeight: 210
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        model: backend.serving
        delegate: Item {
            id: cell
            required property int index
            required property string ticketId
            required property string title
            required property string number
            required property double sentMs
            readonly property int minutes: Math.max(0, Math.floor((backend.now - sentMs) / 60000))
            width: grid.cellWidth; height: grid.cellHeight

            // As on the orders: the next card slides into this place, so ignore a double tap.
            property bool settled: false
            function settle() { settled = false; pause.restart() }
            onXChanged: settle()
            onYChanged: settle()
            Component.onCompleted: settle()
            Timer { id: pause; interval: 450; onTriggered: cell.settled = true }

            Rectangle {
                width: parent.width - 16; height: parent.height - 16
                radius: Theme.radius; color: Theme.surface
                Label { x: 16; y: 10; text: cell.number; font.pixelSize: 42; font.weight: Font.Bold }
                Rectangle {
                    visible: cell.index < 10
                    anchors { right: parent.right; rightMargin: 14 }
                    y: 14; width: 28; height: 26; radius: 7
                    color: "transparent"; border.width: 1.5; border.color: Theme.ink
                    Label { anchors.centerIn: parent; text: (cell.index + 1) % 10; font.weight: Font.Bold }
                }
                Label { x: 16; y: 66; width: parent.width - 32; text: cell.title; font.pixelSize: 20; font.weight: Font.DemiBold }
                Label { x: 16; y: 94; text: cell.minutes < 1 ? "Ready just now" : "Ready for " + cell.minutes + " min"; color: Theme.muted }
                PosButton {
                    objectName: "served"
                    anchors { bottom: parent.bottom; left: parent.left; right: parent.right; margins: 12 }
                    implicitHeight: 54; primary: true
                    text: "Served"; font.pixelSize: 19; font.weight: Font.DemiBold
                    onClicked: if (cell.settled) backend.served(cell.ticketId)
                }
            }
        }
    }
    Label { anchors.centerIn: parent; visible: grid.count === 0; text: "No finished orders waiting for a customer"; font.pixelSize: Theme.title; color: Theme.muted }
}
