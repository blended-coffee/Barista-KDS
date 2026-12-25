import QtQuick
import QtQuick.Controls
import "."

Item {
    GridView {
        id: grid
        objectName: "recall"
        anchors { fill: parent; leftMargin: 20; rightMargin: 4 }
        cellWidth: Math.floor(width / Math.max(2, Math.floor(width / 300)))
        cellHeight: 380
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        model: backend.recall
        delegate: Item {
            id: cell
            required property int index
            required property string ticketId
            required property string title
            required property string server
            required property string number
            required property double sentMs
            required property var lines
            required property var teams
            required property string step
            width: grid.cellWidth; height: grid.cellHeight
            onXChanged: card.settle()
            onYChanged: card.settle()
            TicketCard {
                id: card
                objectName: "card"
                recalling: true
                width: parent.width - 16; height: parent.height - 16
                index: cell.index; ticketId: cell.ticketId; title: cell.title; server: cell.server; number: cell.number
                sentMs: cell.sentMs; lines: cell.lines; teams: cell.teams; step: cell.step
            }
        }
    }
    Label { anchors.centerIn: parent; visible: grid.count === 0; text: "No completed orders to recall"; font.pixelSize: Theme.title; color: Theme.muted }
}
