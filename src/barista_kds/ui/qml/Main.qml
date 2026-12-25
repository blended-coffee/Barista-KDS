import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."

ApplicationWindow {
    id: window
    width: 1366; height: 820
    minimumWidth: 1024; minimumHeight: 600
    visible: true
    title: "Barista KDS"
    color: Theme.page

    property string screen: "board"
    readonly property bool dark: backend.dark
    onDarkChanged: Theme.dark = dark
    Component.onCompleted: Theme.dark = dark

    function show(name) { screen = name; scene.forceActiveFocus() }

    // Number keys, also sent by USB bump bars. They stay off in Setup, where numbers are typed.
    Repeater {
        model: 10
        Item {
            id: digit
            required property int index
            Shortcut {
                sequence: String((digit.index + 1) % 10)
                autoRepeat: false
                enabled: window.screen !== "setup"
                onActivated: backend.key(digit.index, window.screen)
            }
        }
    }
    Shortcut { sequence: "R"; autoRepeat: false; enabled: window.screen !== "setup"; onActivated: window.show(window.screen === "recall" ? "board" : "recall") }
    Shortcut { sequence: "S"; autoRepeat: false; enabled: window.screen !== "setup"; onActivated: window.show(window.screen === "serving" ? "board" : "serving") }
    Shortcut { sequence: "PgDown"; enabled: window.screen === "board"; onActivated: backend.turnPage(1) }
    Shortcut { sequence: "PgUp"; enabled: window.screen === "board"; onActivated: backend.turnPage(-1) }
    Shortcut { sequence: "Escape"; enabled: window.screen !== "board"; onActivated: window.show("board") }
    Shortcut {
        sequence: "F11"; autoRepeat: false
        onActivated: window.visibility = window.visibility === Window.FullScreen ? Window.Windowed : Window.FullScreen
    }

    Rectangle {
        id: scene
        anchors.fill: parent
        color: Theme.page
        focus: true

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 72
                Layout.leftMargin: 20; Layout.rightMargin: 12
                spacing: 4
                Label { text: backend.setup.displayName; Layout.maximumWidth: 360; font.pixelSize: 24; font.weight: Font.Bold; font.letterSpacing: -0.4 }
                Label {
                    objectName: "waiting"
                    leftPadding: 12
                    text: backend.waiting + (backend.waiting === 1 ? " order" : " orders")
                        + (backend.parked ? ", " + backend.parked + " waiting for other teams" : "")
                    color: Theme.muted; font.pixelSize: 18
                }
                Item { Layout.fillWidth: true }
                RowLayout {
                    visible: window.screen === "board" && backend.pages > 1
                    Layout.rightMargin: 12
                    PosButton { text: "Previous"; enabled: backend.page > 0; onClicked: backend.turnPage(-1) }
                    Label { text: "Page " + (backend.page + 1) + " of " + backend.pages; leftPadding: 8; rightPadding: 8; font.weight: Font.DemiBold }
                    PosButton { text: "Next"; enabled: backend.page < backend.pages - 1; onClicked: backend.turnPage(1) }
                }
                Rectangle { visible: online.visible; width: 9; height: 9; radius: 4.5; color: Theme.good }
                Label { id: online; visible: backend.status.state === "online"; text: "Connected"; color: Theme.muted; leftPadding: 4; rightPadding: 12 }
                PosButton { visible: window.screen !== "board"; text: "Orders"; plain: true; onClicked: window.show("board") }
                PosButton { objectName: "openServing"; visible: window.screen !== "serving"; text: "Serving" + (backend.servingCount ? " (" + backend.servingCount + ")" : ""); plain: true; onClicked: window.show("serving") }
                PosButton { visible: window.screen !== "recall"; text: "Recall"; plain: true; onClicked: window.show("recall") }
                PosButton { visible: window.screen !== "setup"; text: "Setup"; plain: true; onClicked: window.show("setup") }
                ThemeToggle {}
            }

            Rectangle {
                id: banner
                objectName: "banner"
                readonly property bool offline: backend.status.state === "offline"
                visible: offline || backend.status.problem !== ""
                Layout.fillWidth: true
                Layout.leftMargin: 20; Layout.rightMargin: 20; Layout.bottomMargin: 16
                implicitHeight: words.implicitHeight + 24
                radius: Theme.radius; color: Theme.bad
                ColumnLayout {
                    id: words
                    anchors { left: parent.left; right: again.left; verticalCenter: parent.verticalCenter; leftMargin: 18; rightMargin: 12 }
                    spacing: 2
                    Label {
                        objectName: "bannerText"
                        Layout.fillWidth: true; color: Theme.surface; font.pixelSize: 18; font.weight: Font.Bold
                        text: !banner.offline ? "Completed items aren't reaching the site"
                            : backend.status.since ? "Offline since " + backend.status.since + ". New orders won't appear." : "Offline. New orders won't appear."
                    }
                    Label {
                        Layout.fillWidth: true; color: Theme.surface; maximumLineCount: 2; wrapMode: Text.Wrap
                        text: backend.status.problem.replace(/[.\s]*$/, ".") + " What you complete is kept and sent later."
                    }
                }
                PosButton { id: again; anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter } text: "Try now"; onClicked: backend.retry() }
            }

            BoardScreen { visible: window.screen === "board"; Layout.fillWidth: true; Layout.fillHeight: true; onOpenSetup: window.show("setup") }
            ServingScreen { visible: window.screen === "serving"; Layout.fillWidth: true; Layout.fillHeight: true }
            RecallScreen { visible: window.screen === "recall"; Layout.fillWidth: true; Layout.fillHeight: true }
            SetupScreen { visible: window.screen === "setup"; Layout.fillWidth: true; Layout.fillHeight: true }
        }

        Rectangle {
            id: toast
            objectName: "toast"
            property string kind: "info"
            function show(k, text) { kind = k; toastText.text = text; opacity = 1; hide.interval = k === "team" ? 10000 : k === "bad" ? 7000 : 3500; hide.restart() }
            // At the top, as it would cover a card's button at the bottom.
            anchors { top: parent.top; topMargin: 70; right: parent.right; rightMargin: 20 }
            width: Math.min(toastText.implicitWidth + 52, 640)
            height: toastText.height + 32
            radius: Theme.radius
            color: Theme.ink
            opacity: 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: Theme.quick } }
            // The toast is inverted, so it uses fixed status colours that read on both.
            Rectangle { width: 8; height: 8; radius: 4; x: 18; y: 21; color: toast.kind === "bad" ? "#e5483d" : toast.kind === "good" || toast.kind === "team" ? "#2fae72" : Theme.muted }
            Label { id: toastText; x: 36; y: 16; width: Math.min(implicitWidth, 588); color: Theme.page; wrapMode: Text.Wrap; elide: Text.ElideNone }
            Timer { id: hide; onTriggered: toast.opacity = 0 }
            TapHandler { onTapped: toast.opacity = 0 }
            Connections { target: backend; function onMessage(kind, text) { toast.show(kind, text) } }
        }
    }
}
