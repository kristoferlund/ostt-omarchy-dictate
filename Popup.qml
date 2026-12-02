import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Ui

// The recording popup. `ostt-dictate start` summons it; from then on it
// follows `ostt-dictate status --follow` and closes itself once the dictation
// is pasted, cancelled or has failed. It never takes keyboard focus, so the
// text still lands in the app you were typing in; only the pill takes clicks.
Item {
  id: root

  // Read by the shell: whether the popup is showing.
  property bool opened: false
  // The window stays mapped until the fade-out has finished.
  property bool mapped: false
  property string phase: "recording"
  property var levels: []
  property string actionLabel: ""
  property bool hasScreenshot: false

  function open(payloadJson) {
    closeTimer.stop()
    if (!root.opened) {
      root.levels = []
      root.phase = "recording"
      root.actionLabel = ""
      root.hasScreenshot = false
    }
    root.mapped = true
    root.opened = true
  }

  function close() {
    root.opened = false
    closeTimer.restart()
  }

  function apply(line) {
    var status
    try {
      status = JSON.parse(String(line))
    } catch (e) {
      return
    }
    var state = String(status.state || "idle")
    if (state === "recording" || state === "transcribing" || state === "processing") {
      root.phase = state
      root.actionLabel = String(status.action || "")
      root.hasScreenshot = status.screenshot === true
    } else if (root.opened) {
      // Idle or failed: OSTT has pasted, the user cancelled, or the error
      // went out as a notification. Nothing left to show.
      root.close()
    }
  }

  // RMS level in dBFS, as ffmpeg's astats prints it, to a bar height.
  function pushLevel(line) {
    var text = String(line)
    var mark = text.indexOf("RMS_level=")
    if (mark < 0) return
    var db = parseFloat(text.slice(mark + 10))
    if (isNaN(db)) db = -100
    var level = Math.max(0, Math.min(1, (db + 55) / 45))
    var next = root.levels.slice(-(pill.bars - 1))
    next.push(level)
    root.levels = next
  }

  Timer {
    id: closeTimer
    interval: Style.duration(220)
    onTriggered: root.mapped = false
  }

  Process {
    command: ["ostt-dictate", "status", "--json", "--follow"]
    running: root.mapped
    stdout: SplitParser {
      onRead: function(line) { root.apply(line) }
    }
    // If the follower exits or fails to spawn while shown, never leave the
    // pill stranded on screen.
    onRunningChanged: if (!running && root.mapped) root.close()
  }

  Process {
    command: ["ostt-dictate", "levels"]
    running: root.mapped && root.phase === "recording"
    stdout: SplitParser {
      onRead: function(line) { root.pushLevel(line) }
    }
  }

  OverlayWindow {
    shown: root.mapped
    shownKeyboardFocus: WlrKeyboardFocus.None
    WlrLayershell.namespace: "ostt-dictation"
    // Only the pill takes clicks; everywhere else they reach the desktop.
    mask: Region { item: pill }

    Pill {
      id: pill
      anchors.horizontalCenter: parent.horizontalCenter
      anchors.bottom: parent.bottom
      anchors.bottomMargin: Style.space(80)
      phase: root.phase
      levels: root.levels
      actionLabel: root.actionLabel
      hasScreenshot: root.hasScreenshot
      onCancelClicked: Quickshell.execDetached(["ostt-dictate", "cancel"])
      onConfirmClicked: Quickshell.execDetached(["ostt-dictate", "stop"])

      opacity: root.opened ? 1 : 0
      scale: root.opened ? 1 : 0.96
      Behavior on opacity { NumberAnimation { duration: Style.duration(180); easing.type: Easing.OutCubic } }
      Behavior on scale { NumberAnimation { duration: Style.duration(220); easing.type: Easing.Bezier; easing.bezierCurve: Style.easeOut } }
    }
  }
}
