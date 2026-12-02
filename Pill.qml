import QtQuick
import QtQuick.Shapes
import qs.Commons
import qs.Commons as Commons

// The recording pill: cancel on the left, a live level meter, and a check on
// the right that stops recording and transcribes. While OSTT
// transcribes, the meter becomes a travelling wave and the check a spinner.
// Popup.qml feeds it and runs the actions; this file only draws.
Item {
  id: pill

  // recording | transcribing | processing
  property string phase: "recording"
  // Input levels from 0 to 1, oldest first; the newest bar is on the right.
  property var levels: []
  // Optional active processing action label and screenshot indicator.
  property string actionLabel: ""
  property bool hasScreenshot: false

  signal cancelClicked()
  signal confirmClicked()

  readonly property bool recording: phase === "recording"
  readonly property bool processing: phase === "processing"
  readonly property bool showBadge: actionLabel !== "" || hasScreenshot
  readonly property int bars: 22
  readonly property int pillHeight: Style.space(32)
  readonly property int button: Style.space(23)
  readonly property int inset: Math.round((pillHeight - button) / 2)
  readonly property int gap: Style.space(9)
  readonly property int barWidth: Math.max(2, Style.space(3))
  readonly property int barGap: Math.max(2, Style.space(3))
  readonly property int meterHeight: Style.space(17)
  // The theme's colors for popups, so the pill looks like Omarchy's own.
  readonly property color surface: Commons.Color.popups.background
  readonly property color ink: Commons.Color.popups.text

  implicitWidth: card.width
  implicitHeight: card.height

  // Drives the transcribing wave and spinner.
  property real wavePhase: 0
  NumberAnimation on wavePhase {
    running: !pill.recording && pill.visible
    from: 0
    to: 1
    duration: 1400
    loops: Animation.Infinite
  }

  function levelAt(index) {
    if (!recording) {
      var x = 2 * Math.PI * (wavePhase - index / bars)
      return 0.15 + 0.3 * (0.5 + 0.5 * Math.sin(x))
    }
    // Pad on the left until there is enough history to fill the meter.
    var offset = bars - levels.length
    return index < offset ? 0 : levels[index - offset]
  }

  // A soft shadow, drawn as rings that grow fainter outward.
  Repeater {
    model: 6
    Rectangle {
      required property int index
      readonly property int spread: Style.space(2) * (index + 1)
      x: card.x - spread
      y: card.y - spread + Style.space(3)
      width: card.width + 2 * spread
      height: card.height + 2 * spread
      radius: height / 2
      color: Qt.rgba(0, 0, 0, 0.07 - index * 0.01)
    }
  }

  Rectangle {
    id: card
    width: pill.inset + pill.button + pill.gap + meter.width + (pill.showBadge ? pill.gap + badge.width : 0) + pill.gap + pill.button + pill.inset
    height: pill.pillHeight
    radius: height / 2
    color: pill.surface
    border.width: 1
    border.color: Util.alpha(pill.ink, 0.08)
    Behavior on width { NumberAnimation { duration: Style.duration(140); easing.type: Easing.OutCubic } }

    // Cancel: discard the recording, or the pending transcription.
    Rectangle {
      id: cancel
      x: pill.inset
      anchors.verticalCenter: parent.verticalCenter
      width: pill.button
      height: width
      radius: width / 2
      color: Util.alpha(pill.ink, cancelArea.containsMouse ? 0.2 : 0.1)
      scale: cancelArea.pressed ? 0.92 : 1
      Behavior on color { ColorAnimation { duration: Style.duration(120) } }
      Behavior on scale { NumberAnimation { duration: Style.duration(90) } }

      Repeater {
        model: [45, -45]
        Rectangle {
          required property var modelData
          anchors.centerIn: parent
          width: Math.round(cancel.width * 0.42)
          height: Math.max(2, Style.space(2))
          radius: height / 2
          rotation: modelData
          color: pill.ink
          antialiasing: true
        }
      }

      MouseArea {
        id: cancelArea
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: pill.cancelClicked()
      }
    }

    Row {
      id: meter
      x: cancel.x + cancel.width + pill.gap
      anchors.verticalCenter: parent.verticalCenter
      height: pill.meterHeight
      spacing: pill.barGap

      Repeater {
        model: pill.bars

        Rectangle {
          required property int index
          readonly property real level: Math.max(0, Math.min(1, pill.levelAt(index)))

          y: Math.round((pill.meterHeight - height) / 2)
          width: pill.barWidth
          height: Math.max(pill.barWidth, Math.round(pill.meterHeight * level))
          radius: width / 2
          color: pill.processing ? Commons.Color.accent : pill.ink
          // Older bars fade a little, so the meter reads left to right.
          opacity: pill.recording ? 0.35 + 0.65 * (index + 1) / pill.bars : 0.6

          Behavior on height {
            enabled: pill.recording
            NumberAnimation { duration: Style.duration(80); easing.type: Easing.OutQuad }
          }
        }
      }
    }

    // Subtle confirmation badge when a processing action or screenshot is active.
    Rectangle {
      id: badge
      visible: pill.showBadge
      x: meter.x + meter.width + pill.gap
      anchors.verticalCenter: parent.verticalCenter
      height: pill.button
      width: pill.showBadge ? badgeRow.implicitWidth + Style.space(12) : 0
      radius: height / 2
      color: pill.processing ? Util.alpha(Commons.Color.accent, 0.2) : Util.alpha(pill.ink, 0.1)
      Behavior on color { ColorAnimation { duration: Style.duration(160) } }

      Row {
        id: badgeRow
        anchors.centerIn: parent
        spacing: Style.space(4)

        Text {
          anchors.verticalCenter: parent.verticalCenter
          visible: pill.hasScreenshot
          textFormat: Text.PlainText
          text: "󰄀"
          color: pill.processing ? Commons.Color.accent : pill.ink
          opacity: 0.85
          font.pixelSize: Style.font.caption
        }
        Text {
          anchors.verticalCenter: parent.verticalCenter
          visible: pill.actionLabel !== ""
          width: Math.min(implicitWidth, Style.space(110))
          elide: Text.ElideRight
          maximumLineCount: 1
          textFormat: Text.PlainText
          text: pill.actionLabel
          color: pill.processing ? Commons.Color.accent : pill.ink
          opacity: 0.85
          font.pixelSize: Style.font.caption
        }
      }
    }

    // Confirm: stop recording and transcribe. A spinner while transcribing or processing.
    Rectangle {
      id: confirm
      x: (pill.showBadge ? badge.x + badge.width : meter.x + meter.width) + pill.gap
      anchors.verticalCenter: parent.verticalCenter
      width: pill.button
      height: width
      radius: width / 2
      color: Util.alpha(pill.ink, pill.recording && confirmArea.containsMouse ? 0.2 : 0.1)
      scale: confirmArea.pressed ? 0.92 : 1
      Behavior on color { ColorAnimation { duration: Style.duration(160) } }
      Behavior on scale { NumberAnimation { duration: Style.duration(90) } }

      Shape {
        anchors.fill: parent
        visible: pill.recording
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
          strokeColor: pill.ink
          strokeWidth: Math.max(2, Style.space(2.5))
          fillColor: "transparent"
          capStyle: ShapePath.RoundCap
          joinStyle: ShapePath.RoundJoin
          startX: confirm.width * 0.3; startY: confirm.height * 0.52
          PathLine { x: confirm.width * 0.44; y: confirm.height * 0.66 }
          PathLine { x: confirm.width * 0.71; y: confirm.height * 0.37 }
        }
      }

      Shape {
        anchors.fill: parent
        visible: !pill.recording
        rotation: pill.wavePhase * 720
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
          strokeColor: pill.processing ? Commons.Color.accent : pill.ink
          strokeWidth: Math.max(2, Style.space(2.5))
          fillColor: "transparent"
          capStyle: ShapePath.RoundCap
          PathAngleArc {
            centerX: confirm.width / 2; centerY: confirm.height / 2
            radiusX: confirm.width * 0.26; radiusY: radiusX
            startAngle: 0; sweepAngle: 270
          }
        }
      }

      MouseArea {
        id: confirmArea
        anchors.fill: parent
        enabled: pill.recording
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: pill.confirmClicked()
      }
    }
  }
}
