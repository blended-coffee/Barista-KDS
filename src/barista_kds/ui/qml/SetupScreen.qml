import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."

Flickable {
    id: screen
    contentHeight: page.height + 40
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

    component Section: Rectangle {
        default property alias content: inner.data
        property string heading
        property string hint
        Layout.fillWidth: true
        implicitHeight: inner.implicitHeight + 40
        radius: Theme.radius; color: Theme.surface
        ColumnLayout {
            id: inner
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 20 }
            spacing: 12
            Label { text: heading; font.pixelSize: Theme.title; font.weight: Font.DemiBold }
            Label { visible: hint !== ""; text: hint; color: Theme.muted; Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone }
        }
    }
    component Choice: Chip {
        required property var modelData
        text: (modelData.on ? "✓  " : "") + modelData.name
        current: modelData.on
        rest: Theme.raised
        Accessible.checked: modelData.on
    }
    component Stepper: RowLayout {
        id: stepper
        property string label
        property int value
        signal step(int by)
        spacing: 8
        Label { text: stepper.label; Layout.preferredWidth: 150 }
        PosButton { text: "−"; Accessible.name: stepper.label + ", less"; onClicked: stepper.step(-1) }
        Label { text: stepper.value + " min"; Layout.preferredWidth: 64; horizontalAlignment: Text.AlignHCenter; font.weight: Font.DemiBold }
        PosButton { text: "+"; Accessible.name: stepper.label + ", more"; onClicked: stepper.step(1) }
    }

    ColumnLayout {
        id: page
        width: Math.min(760, screen.width - 40)
        x: (screen.width - width) / 2
        spacing: Theme.gap

        Section {
            heading: "Connection"
            hint: "The ERPNext site with barista_app. In ERPNext, open the user for this display and generate an API key and secret."
            Field { id: url; objectName: "url"; Layout.fillWidth: true; placeholderText: "Site address, such as https://shop.example.com"; text: backend.setup.siteUrl; inputMethodHints: Qt.ImhUrlCharactersOnly }
            RowLayout {
                spacing: 12
                Field { id: key; objectName: "key"; Layout.fillWidth: true; Layout.preferredWidth: 1; placeholderText: "API key"; text: backend.setup.apiKey }
                Field { id: secret; objectName: "secret"; Layout.fillWidth: true; Layout.preferredWidth: 1; echoMode: TextInput.Password; placeholderText: backend.setup.siteUrl ? "API secret, saved" : "API secret" }
            }
            PosButton {
                objectName: "connect"
                primary: true; enabled: !backend.busy
                text: backend.busy ? "Connecting" : "Connect"
                onClicked: { backend.connectSite(url.text, key.text, secret.text); secret.clear() }
            }
        }
        Section {
            heading: "This display"
            Label { text: "Name" }
            Field { id: name; objectName: "displayName"; Layout.fillWidth: true; placeholderText: "Name, such as Kitchen or Bar"; text: backend.setup.displayName; maximumLength: 60; onEditingFinished: backend.setDisplayName(text) }
            Label { visible: profiles.count > 0; text: "Show orders from" }
            Flow {
                Layout.fillWidth: true; spacing: 8
                Repeater { id: profiles; model: backend.setup.profiles; Choice { onClicked: backend.showProfile(modelData.name, !modelData.on) } }
            }
            Label { visible: groups.count > 0; text: "Show these items" }
            Flow {
                Layout.fillWidth: true; spacing: 8
                Repeater { id: groups; model: backend.groups; Choice { objectName: "group-" + modelData.name; onClicked: backend.showGroup(modelData.name, !modelData.on) } }
            }
            Label { visible: groups.count > 0; color: Theme.muted; Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone; text: "Make sure each group is shown on at least one display. New groups are shown until you turn them off." }
        }
        Section {
            heading: "Alerts"
            Stepper { label: "Amber after"; value: backend.setup.warnMinutes; onStep: by => backend.setMinutes(value + by, backend.setup.lateMinutes) }
            Stepper { label: "Red after"; value: backend.setup.lateMinutes; onStep: by => backend.setMinutes(backend.setup.warnMinutes, value + by) }
            RowLayout {
                spacing: 8
                Label { text: "New order sound"; Layout.preferredWidth: 150 }
                Chip { text: "On"; rest: Theme.raised; current: backend.setup.sound; onClicked: backend.setSound(true) }
                Chip { text: "Off"; rest: Theme.raised; current: !backend.setup.sound; onClicked: backend.setSound(false) }
                PosButton { text: "Play"; plain: true; enabled: backend.setup.sound; onClicked: backend.testSound() }
            }
        }
    }
}
