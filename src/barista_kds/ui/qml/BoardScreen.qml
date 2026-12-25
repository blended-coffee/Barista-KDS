import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."

Item {
    id: screen
    signal openSetup()
    readonly property int columns: Math.max(2, Math.floor(grid.width / 300))
    readonly property int rows: grid.height > 800 ? 2 : 1
    // Every ticket on a page has a number key, so ten at most.
    readonly property int perPage: Math.min(10, columns * rows)
    onPerPageChanged: backend.setPageSize(perPage)
    Component.onCompleted: backend.setPageSize(perPage)

    ListView {
        id: filter
        objectName: "filter"
        readonly property bool all: backend.groups.every(g => g.on)
        anchors { top: parent.top; left: parent.left; right: parent.right; leftMargin: 20; rightMargin: 20 }
        height: visible ? Theme.control + 16 : 0
        visible: backend.groups.length > 1
        orientation: ListView.Horizontal
        spacing: 8; clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: [""].concat(backend.groups.map(g => g.name))
        delegate: Chip {
            required property string modelData
            objectName: "filter-" + modelData
            text: modelData || "All"
            current: modelData ? !filter.all && backend.groups.some(g => g.name === modelData && g.on) : filter.all
            onClicked: backend.filterGroup(modelData)
        }
    }
    GridView {
        id: grid
        objectName: "board"
        anchors { top: filter.bottom; bottom: parent.bottom; left: parent.left; right: parent.right; leftMargin: 20; rightMargin: 4; bottomMargin: 4 }
        cellWidth: Math.floor(width / Math.min(screen.columns, Math.ceil(screen.perPage / screen.rows)))
        cellHeight: Math.floor(height / screen.rows)
        interactive: false
        model: backend.board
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
                width: parent.width - 16; height: parent.height - 16
                index: cell.index; ticketId: cell.ticketId; title: cell.title; server: cell.server; number: cell.number
                sentMs: cell.sentMs; lines: cell.lines; teams: cell.teams; step: cell.step
            }
        }
    }
    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(parent.width - 80, 560)
        visible: grid.count === 0
        spacing: 12
        readonly property bool setup: backend.status.state === "setup"
        Label {
            Layout.alignment: Qt.AlignHCenter
            text: parent.setup ? "Not connected yet" : backend.status.state === "online" ? "No orders waiting" : backend.status.state === "offline" ? "Can't show new orders" : "Connecting"
            font.pixelSize: 28; font.weight: Font.DemiBold
        }
        Label {
            Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
            visible: text !== ""
            text: parent.setup ? "Enter the site and API key in Setup." : backend.status.state === "online" ? "New orders appear here by themselves." : ""
            color: Theme.muted; font.pixelSize: 17
        }
        PosButton { visible: parent.setup; Layout.alignment: Qt.AlignHCenter; primary: true; text: "Open Setup"; onClicked: screen.openSetup() }
    }
}
