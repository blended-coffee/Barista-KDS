import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."

Rectangle {
    id: card
    required property int index
    required property string ticketId
    required property string title
    required property string server
    required property string number
    required property double sentMs
    required property var lines
    required property var teams
    required property string step
    property bool recalling: false

    readonly property int seconds: Math.max(0, Math.floor((backend.now - sentMs) / 1000))
    readonly property int level: recalling ? 0
        : seconds >= backend.setup.lateMinutes * 60 ? 2 : seconds >= backend.setup.warnMinutes * 60 ? 1 : 0
    readonly property color band: level === 2 ? Theme.bad : level === 1 ? Theme.warn : Theme.pressed
    readonly property color bandInk: level ? Theme.surface : Theme.ink
    readonly property string age: {
        const h = Math.floor(seconds / 3600), m = Math.floor(seconds / 60) % 60, s = seconds % 60
        const two = n => String(n).padStart(2, "0")
        return h ? h + ":" + two(m) + ":" + two(s) : m + ":" + two(s)
    }

    // When a ticket goes, the next slides into its place. Without this pause, a double tap would complete both.
    property bool settled: false
    function settle() { settled = false; pause.restart() }
    onXChanged: settle()
    onYChanged: settle()
    Component.onCompleted: settle()
    Timer { id: pause; interval: 450; onTriggered: card.settled = true }

    radius: Theme.radius
    color: Theme.surface

    Rectangle {
        id: head
        width: parent.width; height: 74
        radius: Theme.radius
        color: card.band
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.radius; color: parent.color }
        Label {
            x: 16; y: 11; width: parent.width - 32 - (badge.visible ? 38 : 0)
            text: card.title; color: card.bandInk; font.pixelSize: 22; font.weight: Font.Bold
        }
        Label {
            x: 16; y: 43; width: parent.width - clock.width - 44
            text: [card.number, card.server].filter(x => x).join("  ·  "); color: card.bandInk
        }
        Label {
            id: clock
            anchors { right: parent.right; rightMargin: 16 }
            y: 40; text: card.age; color: card.bandInk
            font.pixelSize: 19; font.weight: Font.DemiBold
        }
        Rectangle {
            id: badge
            visible: card.index < 10
            anchors { right: parent.right; rightMargin: 14 }
            y: 10; width: 28; height: 26; radius: 7
            color: "transparent"; border.width: 1.5; border.color: card.bandInk
            Label { anchors.centerIn: parent; text: (card.index + 1) % 10; color: card.bandInk; font.weight: Font.Bold }
        }
    }

    Flickable {
        id: flick
        objectName: "lines"
        anchors { top: head.bottom; bottom: foot.top; left: parent.left; right: parent.right; topMargin: 6; bottomMargin: 4 }
        contentHeight: column.height
        clip: true
        interactive: contentHeight > height
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        Column {
            id: column
            width: parent.width
            Repeater {
                id: repeater
                model: card.lines
                AbstractButton {
                    id: line
                    required property var modelData
                    width: column.width
                    height: Math.max(48, words.height + 18)
                    enabled: !card.recalling
                    focusPolicy: Qt.TabFocus
                    checkable: false
                    Accessible.name: (modelData.gone ? "Void " + modelData.voided : modelData.qty) + " " + modelData.name + (modelData.ready ? ", ready" : "")
                    onClicked: backend.toggleLine(card.ticketId, modelData.lineId)
                    background: Rectangle {
                        color: line.down ? Theme.pressed : "transparent"
                        border.width: line.visualFocus ? 2 : 0; border.color: Theme.accent
                    }
                    contentItem: Item {
                        opacity: line.modelData.ready ? 0.6 : 1
                        Label {
                            x: 12; y: 9; width: 34
                            horizontalAlignment: Text.AlignRight
                            text: line.modelData.ready ? "✓" : line.modelData.gone ? "" : line.modelData.qty
                            color: line.modelData.ready ? Theme.good : Theme.ink
                            font.pixelSize: 21; font.weight: Font.Bold
                            fontSizeMode: Text.HorizontalFit; minimumPixelSize: 12
                        }
                        Column {
                            id: words
                            x: 58; y: 9; width: parent.width - 72
                            Label {
                                width: parent.width; wrapMode: Text.Wrap; elide: Text.ElideNone
                                text: (line.modelData.ready && !line.modelData.gone ? line.modelData.qty + " " : "") + line.modelData.name
                                font.pixelSize: 21; font.weight: Font.DemiBold
                                font.strikeout: line.modelData.gone
                                color: line.modelData.gone ? Theme.muted : Theme.ink
                            }
                            Label {
                                visible: text !== ""; width: parent.width; wrapMode: Text.Wrap; elide: Text.ElideNone
                                text: line.modelData.note; font.pixelSize: 17; font.weight: Font.Medium; color: Theme.accent
                            }
                            Label {
                                visible: line.modelData.voided !== ""
                                text: "VOID " + line.modelData.voided
                                font.pixelSize: 17; font.weight: Font.Bold; color: Theme.bad
                            }
                        }
                    }
                }
            }
        }
    }
    Rectangle {
        // Nothing may be out of sight without saying so.
        readonly property int below: {
            const edge = flick.contentY + flick.height
            let n = 0
            for (let i = 0; i < repeater.count; i++) {
                const item = repeater.itemAt(i)
                if (item && item.y + item.height > edge + 8) n++
            }
            return n
        }
        objectName: "below"
        visible: below > 0
        anchors { bottom: flick.bottom; right: parent.right; rightMargin: 12 }
        width: more.implicitWidth + 28; height: 30; radius: 15
        color: Theme.ink
        Label { id: more; anchors.centerIn: parent; text: parent.below + " more below"; color: Theme.page; font.weight: Font.DemiBold }
    }

    Column {
        id: foot
        anchors { bottom: parent.bottom; left: parent.left; right: parent.right; margins: 12 }
        spacing: 8
        Flow {
            width: parent.width; leftPadding: 4; spacing: 12
            visible: card.teams.length > 0 && !card.recalling
            Repeater {
                model: card.teams
                Label {
                    required property var modelData
                    objectName: "team"
                    text: modelData.done ? "✓ " + modelData.name + " done" : modelData.name + " preparing"
                    color: modelData.done ? Theme.good : Theme.muted
                    font.pixelSize: 16; font.weight: modelData.done ? Font.Bold : Font.Medium
                }
            }
        }
        PosButton {
            objectName: "done"
            width: parent.width; implicitHeight: 56
            readonly property bool waiting: !card.recalling && card.step === "waiting"
            primary: !card.recalling && !waiting
            enabled: !waiting
            text: card.recalling ? "Recall" : waiting ? "Waiting for " + card.teams.filter(t => !t.done).map(t => t.name).join(", ")
                : card.step === "part" ? "Our part is done" : card.teams.length ? "Complete order" : "Done"
            font.pixelSize: 19; font.weight: Font.DemiBold
            onClicked: {
                if (!card.settled) return
                if (card.recalling) backend.recallTicket(card.ticketId)
                else backend.done(card.ticketId)
            }
        }
    }
}
