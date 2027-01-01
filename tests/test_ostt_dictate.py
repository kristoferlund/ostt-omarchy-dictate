"""End-to-end integration tests for bin/ostt-dictate using temporary PATH stubs.

Run with: python3 -m unittest discover -s tests -v
"""

import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import wave

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OSTT_DICTATE = os.path.join(ROOT, "bin", "ostt-dictate")


def write_executable(path, content):
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class OsttDictateIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.stub_bin = os.path.join(self.root, "bin")
        self.state = os.path.join(self.root, "state")
        self.runtime = os.path.join(self.root, "runtime")
        self.config_home = os.path.join(self.root, "config")
        self.home = os.path.join(self.root, "home")
        for d in (self.stub_bin, self.state, self.runtime, self.config_home, self.home):
            os.makedirs(d, mode=0o700, exist_ok=True)

        self.dictate_toml = os.path.join(self.config_home, "ostt-dictate", "dictate.toml")
        os.makedirs(os.path.dirname(self.dictate_toml), mode=0o700, exist_ok=True)
        os.makedirs(os.path.join(self.config_home, "ostt"), mode=0o700, exist_ok=True)

        self.env = {
            **os.environ,
            "PATH": f"{self.stub_bin}:{os.environ['PATH']}",
            "XDG_RUNTIME_DIR": self.runtime,
            "XDG_CONFIG_HOME": self.config_home,
            "XDG_DATA_HOME": os.path.join(self.home, ".local", "share"),
            "HOME": self.home,
            "XDG_CACHE_HOME": os.path.join(self.home, ".cache"),
            "XDG_STATE_HOME": os.path.join(self.home, ".local", "state"),
            "STUB_STATE": self.state,
        }

        self._install_stubs()
        self.set_state("model.txt", "whisper/tiny\n")
        self.set_state("model_exit", "0")
        self.set_state("wav_bytes", "16000")
        self.set_state("paste_supported", "1")
        self.set_state("active_window.json", json.dumps({
            "address": "0x111", "class": "Slack", "at": [10, 20], "size": [800, 600],
        }))
        self.set_state("clients.json", json.dumps([
            {"class": "Slack", "workspace": {"id": 1}, "title": "Secret DM Title"},
        ]))
        self.set_state("monitors.json", json.dumps([
            {"activeWorkspace": {"id": 1}},
        ]))
        self.set_state("process_list.json", json.dumps([
            {
                "id": "ghostwriter",
                "name": "Ghostwriter",
                "description": "Rewrite",
                "images": True,
                "prompt_in_args": False,
                "error": None,
            },
        ]))
        self.set_state("transcribe_out", "Hello world\n")
        self.set_state("transcribe_exit", "0")
        self.set_state("process_out", "Polished words\n")
        self.set_state("process_exit", "0")
        # The stub OSTT is older than the plugin needs: mark its outdated
        # notice as shown, so only the tests for it see the notice.
        self.outdated_notice = os.path.join(self.home, ".cache", "ostt-dictate", "outdated-notice")
        os.makedirs(os.path.dirname(self.outdated_notice), exist_ok=True)
        with open(self.outdated_notice, "w", encoding="utf-8") as f:
            f.write("0.0.36\n")

    def tearDown(self):
        # Ensure no stub background recorder or worker survives a test.
        self.run_dictate("cancel")
        self.tmp.cleanup()

    def set_state(self, name, value):
        with open(os.path.join(self.state, name), "w", encoding="utf-8") as f:
            f.write(value)

    def read_state(self, name):
        path = os.path.join(self.state, name)
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as f:
            return f.read()

    def remove_state(self, name):
        path = os.path.join(self.state, name)
        if os.path.exists(path):
            os.unlink(path)

    def run_dictate(self, *args, input_text=None):
        return subprocess.run(
            [OSTT_DICTATE, *args],
            env=self.env,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def wait_for_status(self, expected, timeout=5.0):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            res = self.run_dictate("status")
            last = res.stdout.strip()
            if last == expected:
                return last
            time.sleep(0.03)
        self.fail(f"Timed out waiting for status {expected!r}; last was {last!r}")

    def _install_stubs(self):
        real_jq = shutil.which("jq")
        self.assertIsNotNone(real_jq, "jq is required for tests")

        write_executable(os.path.join(self.stub_bin, "jq"), f"""#!/bin/bash
printf '%s\\n' "$*" >>"$STUB_STATE/jq_argv.log"
exec {real_jq} "$@"
""")

        write_executable(os.path.join(self.stub_bin, "ffmpeg"), f"""#!{sys.executable}
import os, signal, sys, time, wave

out = ""
wav_outputs = []
args = sys.argv[1:]
for i, arg in enumerate(args):
    if arg == "pcm_s16le" and i + 1 < len(args):
        dest = args[i + 1]
        if not out:
            out = dest
        if dest != "pipe:1":
            wav_outputs.append(dest)

state = os.environ["STUB_STATE"]
streamed = 0
levels = next((a.split(":file=")[1].split("[")[0] for a in args if ":file=" in a), None)

def write_levels(count):
    if os.path.exists(os.path.join(state, "no_levels")):
        return
    with open(levels, "a", encoding="utf-8") as f:
        f.write("lavfi.astats.Overall.RMS_level=-20\\n" * count)

if os.path.exists(os.path.join(state, "ffmpeg_fail")):
    delay_path = os.path.join(state, "ffmpeg_fail_delay")
    if os.path.exists(delay_path):
        with open(delay_path, encoding="utf-8") as f:
            time.sleep(float(f.read().strip()))
    with open(os.path.join(state, "ffmpeg_fail"), encoding="utf-8") as f:
        sys.stderr.write(f.read())
    sys.exit(1)

def handle_stop(signum, frame):
    try:
        with open(os.path.join(state, "wav_bytes"), encoding="utf-8") as f:
            n = int(f.read().strip())
    except OSError:
        n = 16000
    if out == "pipe:1":
        try:
            sys.stdout.buffer.write(b"\\0" * n)
            sys.stdout.buffer.flush()
        except BrokenPipeError:
            pass
    for dest in wav_outputs:
        with wave.open(dest, "wb") as f:
            f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            f.writeframes(b"\\0" * (streamed + n))
    sys.exit(0)

signal.signal(signal.SIGINT, handle_stop)
signal.signal(signal.SIGTERM, handle_stop)
if out == "pipe:1":
    while True:
        try:
            sys.stdout.buffer.write(b"\\0" * 3200)
            sys.stdout.buffer.flush()
            streamed += 3200
            write_levels(2)
        except BrokenPipeError:
            sys.stderr.write("[out#0/s16le @ 0x1] Error closing file: Broken pipe\\n")
            sys.exit(224)
        time.sleep(0.05)
while True:
    time.sleep(0.5)
""")

        write_executable(os.path.join(self.stub_bin, "hyprctl"), """#!/bin/bash
case "$1" in
  activewindow) cat "$STUB_STATE/active_window.json" 2>/dev/null ;;
  clients) cat "$STUB_STATE/clients.json" 2>/dev/null ;;
  monitors) cat "$STUB_STATE/monitors.json" 2>/dev/null ;;
esac
""")

        write_executable(os.path.join(self.stub_bin, "notify-send"), """#!/bin/bash
printf '%s\\n' "$*" >>"$STUB_STATE/notify.log"
""")

        write_executable(os.path.join(self.stub_bin, "wl-copy"), """#!/bin/bash
cat >"$STUB_STATE/wl_copy.log"
""")

        write_executable(os.path.join(self.stub_bin, "wtype"), """#!/bin/bash
printf '%s\\n' "$*" >>"$STUB_STATE/wtype.log"
if [[ ${1:-} == - ]]; then
  input=$(cat)
  printf '%s\\n' "$input" >>"$STUB_STATE/wtype_stdin.log"
  if [[ -f $STUB_STATE/wtype_fail ]]; then
    exit 1
  fi
fi
""")

        write_executable(os.path.join(self.stub_bin, "grim"), """#!/bin/bash
printf '%s\\n' "$*" >>"$STUB_STATE/grim.log"
printf 'JPEG' >"${!#}"
""")

        write_executable(os.path.join(self.stub_bin, "omarchy-shell"), """#!/bin/bash
printf '%s\\n' "$*" >>"$STUB_STATE/summon.log"
""")

        write_executable(os.path.join(self.stub_bin, "busctl"), """#!/bin/bash
exit 0
""")

        write_executable(os.path.join(self.stub_bin, "ostt"), """#!/bin/bash
printf '%s\\n' "$*" >>"$STUB_STATE/ostt_calls.log"
save_recording() {
  mkdir -p "$STUB_STATE/saved"
  cp "$1" "$(mktemp "$STUB_STATE/saved/XXXXXX")"
}
case "$1" in
  --version)
    echo "ostt $(cat "$STUB_STATE/ostt_version" 2>/dev/null || echo 0.0.36)"
    exit 0
    ;;
  model)
    rc=$(cat "$STUB_STATE/model_exit" 2>/dev/null || echo 0)
    if (( rc == 0 )); then
      [[ -f $STUB_STATE/model.txt ]] && cat "$STUB_STATE/model.txt"
    else
      [[ -f $STUB_STATE/model.txt ]] && cat "$STUB_STATE/model.txt" >&2
    fi
    exit "$rc"
    ;;
  process)
    if [[ ${2:-} == list ]]; then
      if [[ -f $STUB_STATE/process_list_err ]]; then
        cat "$STUB_STATE/process_list_err" >&2
        exit 1
      fi
      [[ -f $STUB_STATE/process_list.json ]] && cat "$STUB_STATE/process_list.json"
      exit 0
    fi
    shift
    proc_first=""
    for arg in "$@"; do
      case "$arg" in
        --attach=*|--) continue ;;
        *) proc_first="$arg"; break ;;
      esac
    done
    [[ $proc_first == - ]] && cat >"$STUB_STATE/process_stdin"
    : >"$STUB_STATE/process_started"
    if [[ -f $STUB_STATE/process_sleep ]]; then
      sleep "$(cat "$STUB_STATE/process_sleep")" &
      child=$!
      trap 'kill "$child" 2>/dev/null; exit 143' TERM INT
      wait "$child"
    fi
    rc=$(cat "$STUB_STATE/process_exit" 2>/dev/null || echo 0)
    if (( rc == 0 )); then
      [[ -f $STUB_STATE/process_out ]] && cat "$STUB_STATE/process_out"
    else
      [[ -f $STUB_STATE/process_err ]] && cat "$STUB_STATE/process_err" >&2
    fi
    exit "$rc"
    ;;
  transcribe)
    if [[ ${2:-} == --help ]]; then
      if [[ $(cat "$STUB_STATE/stream_supported" 2>/dev/null) == 1 ]]; then
        echo "  --stream  Stream audio from stdin"
      fi
      [[ -f $STUB_STATE/save_unsupported ]] || echo "  --save-recording  Keep the audio"
      exit 0
    fi
    if [[ " $* " == *" --stream "* ]]; then
      : >"$STUB_STATE/stream_started"
      if [[ -f $STUB_STATE/stream_fail_fast ]]; then
        [[ -f $STUB_STATE/transcribe_err ]] && cat "$STUB_STATE/transcribe_err" >&2
        exit "$(cat "$STUB_STATE/transcribe_exit" 2>/dev/null || echo 1)"
      fi
      if [[ -f $STUB_STATE/stream_partials ]]; then
        cat "$STUB_STATE/stream_partials"
      fi
      # Like ostt, keep the audio once it is complete, which one TERM makes it.
      trap : TERM
      cat >"$STUB_STATE/stream_pcm"
      [[ " $* " == *" --save-recording"* ]] && save_recording "$STUB_STATE/stream_pcm"
      if [[ -f $STUB_STATE/stream_finalize_sleep ]]; then
        : >"$STUB_STATE/stream_finalizing"
        sleep "$(cat "$STUB_STATE/stream_finalize_sleep")" &
        child=$!
        trap 'kill "$child" 2>/dev/null; exit 143' TERM INT
        wait "$child"
      fi
      if [[ -f $STUB_STATE/switch_window_on_transcribe ]]; then
        cat "$STUB_STATE/switch_window_on_transcribe" >"$STUB_STATE/active_window.json"
      fi
      rc=$(cat "$STUB_STATE/transcribe_exit" 2>/dev/null || echo 0)
      if (( rc == 0 )); then
        [[ -f $STUB_STATE/stream_final ]] && cat "$STUB_STATE/stream_final"
      else
        [[ -f $STUB_STATE/transcribe_err ]] && cat "$STUB_STATE/transcribe_err" >&2
      fi
      exit "$rc"
    fi
    [[ " $* " == *" --save-recording "* ]] && save_recording "${!#}"
    : >"$STUB_STATE/transcribe_started"
    if [[ -f $STUB_STATE/switch_window_on_transcribe ]]; then
      cat "$STUB_STATE/switch_window_on_transcribe" >"$STUB_STATE/active_window.json"
    fi
    if [[ -f $STUB_STATE/transcribe_sleep ]]; then
      sleep "$(cat "$STUB_STATE/transcribe_sleep")" &
      child=$!
      trap 'kill "$child" 2>/dev/null; exit 143' TERM INT
      wait "$child"
    fi
    rc=$(cat "$STUB_STATE/transcribe_exit" 2>/dev/null || echo 0)
    if (( rc == 0 )); then
      [[ -f $STUB_STATE/transcribe_out ]] && cat "$STUB_STATE/transcribe_out"
    else
      [[ -f $STUB_STATE/transcribe_err ]] && cat "$STUB_STATE/transcribe_err" >&2
    fi
    exit "$rc"
    ;;
  paste)
    if [[ ${2:-} == --help ]]; then
      [[ $(cat "$STUB_STATE/paste_supported" 2>/dev/null) == 1 ]] && exit 0
      exit 2
    fi
    cat >"$STUB_STATE/paste.log"
    exit 0
    ;;
esac
exit 1
""")

    def test_start_rejects_unset_model_with_exit_0(self):
        # OSTT 0.0.34/0.0.35 prints "No model selected." with exit code 0.
        self.set_state("model.txt", "No model selected.\n")
        self.set_state("model_exit", "0")
        res = self.run_dictate("start")
        self.assertNotEqual(res.returncode, 0)
        status = json.loads(self.run_dictate("status", "--json").stdout)
        self.assertEqual(status["state"], "error")
        self.assertIn("No transcription model is selected", status["error"])

        # Newer OSTT exits non-zero when unset.
        self.set_state("model.txt", "Error: No model selected\n")
        self.set_state("model_exit", "1")
        res = self.run_dictate("start")
        self.assertNotEqual(res.returncode, 0)
        status = json.loads(self.run_dictate("status", "--json").stdout)
        self.assertEqual(status["state"], "error")
        self.assertIn("No model selected", status["error"])

    def test_apps_handles_empty_monitors_prompt_in_args_and_hides_secrets_from_argv(self):
        with open(self.dictate_toml, "w", encoding="utf-8") as f:
            f.write('[apps]\n"SuperPrivateAppClass" = { action = "ghostwriter", screenshot = false }\n')
        # Empty hyprctl monitors output must not crash apps().
        self.set_state("monitors.json", "")
        self.set_state("process_list.json", json.dumps([
            {
                "id": "copilot",
                "name": "Copilot",
                "description": "Uses args",
                "images": False,
                "prompt_in_args": True,
                "error": None,
            },
            {
                "id": "ghostwriter",
                "name": "Ghostwriter",
                "description": "Safe",
                "images": True,
                "prompt_in_args": False,
                "error": None,
            },
        ]))
        res = self.run_dictate("apps")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        by_id = {a["id"]: a for a in data["actions"]}
        self.assertTrue(by_id["copilot"]["error"])
        self.assertIsNone(by_id["ghostwriter"]["error"])
        self.assertEqual([a["class"] for a in data["apps"]], ["SuperPrivateAppClass"])

        # Now trigger a multi-line error containing a secret and verify jq argv stays clean.
        self.remove_state("jq_argv.log")
        self.set_state("process_list_err", 'Error: Bad config\napi_key = "SECRET_API_KEY_12345"\n')
        res = self.run_dictate("apps")
        self.assertEqual(res.returncode, 0, res.stderr)
        jq_argv = self.read_state("jq_argv.log") or ""
        self.assertNotIn("SECRET_API_KEY_12345", jq_argv)
        self.assertNotIn("SuperPrivateAppClass", jq_argv)
        self.assertNotIn("Secret DM Title", jq_argv)

    def test_start_stop_lifecycle_and_same_window_paste(self):
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("status").stdout.strip(), "recording")
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")
        self.assertEqual(self.read_state("paste.log"), "Hello world")
        self.assertIsNone(self.read_state("wl_copy.log"))
        self.assertEqual(len(self.saved_recordings()), 1)
        self.assertFalse(self.audio.exists())

    @property
    def audio(self):
        return Path(self.runtime, "ostt-dictate", "recording.wav")

    def saved_recordings(self):
        """What ostt was asked to keep. The plugin itself stays out of OSTT's data."""
        self.assertFalse(Path(self.env["XDG_DATA_HOME"], "ostt").exists())
        return sorted(Path(self.state, "saved").glob("*"))

    def test_older_ostt_dictates_without_the_save_option(self):
        self.set_state("save_unsupported", "1")
        for streaming in (False, True):
            if streaming:
                self._enable_streaming_model()
                self.set_state("stream_final", json.dumps({"event": "final", "text": "Hello world"}) + "\n")
            self.remove_state("paste.log")
            self.assertEqual(self.run_dictate("start").returncode, 0)
            self.assertEqual(self.run_dictate("stop").returncode, 0)
            self.wait_for_status("idle")
            self.assertEqual(self.read_state("paste.log"), "Hello world")
            self.assertNotIn("--save-recording", self.read_state("ostt_calls.log"))

    @property
    def failed_recordings(self):
        return sorted(Path(self.home, ".local", "state", "ostt-dictate", "failed").glob("*"))

    def test_failed_transcription_keeps_its_audio_for_a_week(self):
        self.set_state("transcribe_exit", "1")
        self.set_state("transcribe_err", "Provider unavailable")
        self.assertEqual(self.run_dictate("map", "Slack", "ghostwriter", "--screenshot").returncode, 0)
        for streaming in (False, True):
            if streaming:
                self._enable_streaming_model()
            self.remove_state("notify.log")
            self.assertEqual(self.run_dictate("start").returncode, 0)
            self.assertEqual(self.run_dictate("stop").returncode, 0)
            self.wait_for_status("error")
            self.assertEqual(len(self.failed_recordings), 1 + streaming)
        newest = self.failed_recordings[-1]
        old = self.failed_recordings[0]
        self.assertEqual(stat.S_IMODE(newest.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(newest.parent.stat().st_mode), 0o700)
        command = self.read_state("notify.log").split("Retry with: ostt transcribe ")[1].split()
        self.assertIn(command[0], [str(path) for path in self.failed_recordings])
        self.assertEqual(command[1], "--process=ghostwriter")
        # Screenshots stay out of the disk, and only until the next dictation:
        # the command must not send that one's window instead.
        screenshot = Path(command[2].removeprefix("--attach="))
        self.assertEqual(screenshot.parent, Path(self.runtime, "ostt-dictate"))
        self.assertTrue(screenshot.exists())

        os.utime(old, (time.time() - 8 * 86400,) * 2)
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("cancel").returncode, 0)
        self.assertEqual(self.failed_recordings, [newest])
        self.assertFalse(screenshot.exists())

    def test_a_dictation_without_words_says_so_and_is_kept(self):
        self.set_state("transcribe_out", "")
        self.set_state("stream_final", json.dumps({"event": "final", "text": ""}) + "\n")
        for count, streaming in enumerate((False, True), 1):
            if streaming:
                self._enable_streaming_model()
            self.remove_state("notify.log")
            self.assertEqual(self.run_dictate("start").returncode, 0)
            self.assertEqual(self.run_dictate("stop").returncode, 0)
            self.wait_for_status("error")
            notice = self.read_state("notify.log")
            self.assertIn("No words were returned.", notice)
            self.assertEqual(len(self.failed_recordings), count)
            self.assertIn(str(self.failed_recordings[0].parent), notice)
            self.assertIsNone(self.read_state("paste.log"))

    def test_settings_in_a_linked_folder_stay_there(self):
        folder = Path(self.config_home, "ostt")
        dotfiles = Path(self.root, "dotfiles")
        folder.rename(dotfiles)
        folder.symlink_to(dotfiles)
        Path(dotfiles, "dictate.toml").write_text("pause_media = false\n", encoding="utf-8")
        self.assertEqual(self.run_dictate("pause-media", "on").returncode, 0)
        self.assertTrue(Path(self.dictate_toml).is_symlink())
        self.assertEqual(Path(dotfiles, "dictate.toml").read_text(encoding="utf-8"), "pause_media = true\n")

    def test_settings_move_out_of_ostts_folder_once(self):
        old = Path(self.config_home, "ostt", "dictate.toml")
        new = Path(self.dictate_toml)
        for linked in (False, True):
            with self.subTest(linked=linked):
                text = "pause_media = false\n"
                if linked:
                    target = Path(self.root, "dotfiles.toml")
                    target.write_text(text, encoding="utf-8")
                    old.symlink_to("../../dotfiles.toml")
                else:
                    old.write_text(text, encoding="utf-8")
                self.assertEqual(self.run_dictate("pause-media").stdout.strip(), "false")
                self.assertFalse(old.is_symlink() or old.exists())
                self.assertEqual(new.is_symlink(), linked)
                self.assertEqual(new.read_text(encoding="utf-8"), text)
                # Settings that are already there win.
                old.write_text("pause_media = true\n", encoding="utf-8")
                self.assertEqual(self.run_dictate("pause-media").stdout.strip(), "false")
                self.assertTrue(old.exists())
                old.unlink()
                new.unlink()

    def test_tap_guard_cancels_short_recording_quietly(self):
        self.set_state("wav_bytes", "100")
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.assertEqual(self.run_dictate("status").stdout.strip(), "idle")
        calls = self.read_state("ostt_calls.log") or ""
        self.assertNotIn("transcribe", calls)
        self.assertIsNone(self.read_state("paste.log"))
        self.assertIsNone(self.read_state("notify.log"))
        self.assertEqual(self.saved_recordings(), [])

    def test_cancel_during_recording_and_transcribing(self):
        # Cancel while recording.
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("cancel").returncode, 0)
        self.assertEqual(self.run_dictate("status").stdout.strip(), "idle")
        self.assertFalse(os.path.exists(os.path.join(self.runtime, "ostt-dictate", "recording.wav")))
        self.assertEqual(self.saved_recordings(), [])

        # Cancel while transcribing.
        self.set_state("transcribe_sleep", "10")
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        deadline = time.monotonic() + 3
        while not os.path.exists(os.path.join(self.state, "transcribe_started")) and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.run_dictate("status").stdout.strip(), "transcribing")
        self.assertEqual(self.run_dictate("cancel").returncode, 0)
        self.assertEqual(self.run_dictate("status").stdout.strip(), "idle")
        self.assertIsNone(self.read_state("paste.log"))
        self.assertEqual(len(self.saved_recordings()), 1)

    def test_focus_change_copies_to_clipboard_instead_of_pasting(self):
        self.set_state("switch_window_on_transcribe", json.dumps({
            "address": "0x222", "class": "foot", "at": [0, 0], "size": [600, 400],
        }))
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")
        self.assertIsNone(self.read_state("paste.log"))
        self.assertEqual(self.read_state("wl_copy.log"), "Hello world")
        self.assertIn("Window changed", self.read_state("notify.log") or "")

    def test_legacy_ostt_without_paste_copies_to_clipboard_instead_of_pasting(self):
        # OSTT 0.0.34/0.0.35 have no `ostt paste`, so we cannot verify window
        # focus after transcription before pasting; copy to clipboard instead.
        self.set_state("paste_supported", "0")
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")
        calls = self.read_state("ostt_calls.log") or ""
        self.assertRegex(calls, r"(?m)^transcribe \S+ -c$")
        self.assertNotIn("--paste", calls)
        self.assertNotIn("process 1", calls)
        self.assertIsNone(self.read_state("paste.log"))
        self.assertIsNone(self.read_state("wl_copy.log"))
        self.assertIsNone(self.read_state("wtype.log"))
        self.assertIn("Copied to clipboard", self.read_state("notify.log") or "")

    def test_failed_focus_query_copies_to_clipboard_instead_of_pasting(self):
        # A failed/empty focus query at finish must fail closed and require an
        # explicit paste rather than auto-pasting into an unverified window.
        self.set_state("switch_window_on_transcribe", "")
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")
        self.assertIsNone(self.read_state("paste.log"))
        self.assertEqual(self.read_state("wl_copy.log"), "Hello world")
        self.assertIn("Could not verify active window", self.read_state("notify.log") or "")

    def test_missing_initial_target_copies_to_clipboard_instead_of_pasting(self):
        # If the starting window could not be identified, do not auto-paste.
        self.set_state("active_window.json", "")
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")
        self.assertIsNone(self.read_state("paste.log"))
        self.assertEqual(self.read_state("wl_copy.log"), "Hello world")
        self.assertIn("Could not verify active window", self.read_state("notify.log") or "")

    def test_exit_3_processing_fallback_preserves_raw_paste_and_full_error(self):
        with open(self.dictate_toml, "w", encoding="utf-8") as f:
            f.write('[apps]\n"Slack" = { action = "ghostwriter", screenshot = true }\n')
        self.set_state("transcribe_out", "raw words\n")
        self.set_state("process_exit", "3")
        self.set_state(
            "process_err",
            "Error: Processing failed, so the transcription was output unprocessed\n"
            "\n"
            "Caused by:\n"
            "    0: Agent 'claude' failed (exit code 1):\n"
            "    1: Not logged in\n",
        )
        self.assertEqual(self.run_dictate("start").returncode, 0)
        rec_status = json.loads(self.run_dictate("status", "--json").stdout)
        self.assertEqual(rec_status, {"state": "recording", "action": "Ghostwriter", "screenshot": True})

        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")
        # Raw transcript was still pasted!
        self.assertEqual(self.read_state("paste.log"), "raw words")
        notify = self.read_state("notify.log") or ""
        self.assertIn("Processing failed, pasted as heard", notify)
        self.assertIn("Agent 'claude' failed (exit code 1)", notify)
        self.assertNotIn("Not logged in", notify)
        self.assertIn("ostt process 1 ghostwriter --attach", notify)
        # Screenshot kept for retry.
        kept = notify.split("ghostwriter --attach ")[1].split()[0]
        self.assertTrue(os.path.exists(kept))

    def test_processing_failure_with_window_change_emits_single_clipboard_notice(self):
        with open(self.dictate_toml, "w", encoding="utf-8") as f:
            f.write('[apps]\n"Slack" = { action = "ghostwriter", screenshot = false }\n')
        self.set_state("transcribe_out", "raw words\n")
        self.set_state("process_exit", "3")
        self.set_state("process_err", "Error: Processing failed\n\nCaused by:\n    Action timed out after 60s\n")
        self.set_state("switch_window_on_transcribe", json.dumps({
            "address": "0x222", "class": "foot", "at": [0, 0], "size": [600, 400],
        }))
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")
        self.assertIsNone(self.read_state("paste.log"))
        self.assertEqual(self.read_state("wl_copy.log"), "raw words")
        notify = self.read_state("notify.log") or ""
        self.assertIn("Processing failed, copied to clipboard", notify)
        self.assertNotIn("pasted as heard", notify)
        self.assertEqual(notify.count("Processing failed"), 1)

    def test_malformed_dictate_toml_entry_does_not_leak_window_class_to_notify(self):
        self.set_state("active_window.json", json.dumps({
            "address": "0x111", "class": "chrome-private.bank.example__-Default", "at": [0, 0], "size": [800, 600],
        }))
        with open(self.dictate_toml, "w", encoding="utf-8") as f:
            f.write('[apps]\n"chrome-private.bank.example__-Default" = "bad"\n')
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("cancel").returncode, 0)
        notify = self.read_state("notify.log") or ""
        self.assertIn("Dictating without context", notify)
        self.assertNotIn("chrome-private.bank.example", notify)

    def test_cancel_cleans_up_temp_transcript_and_error_files(self):
        runtime_dir = os.path.join(self.runtime, "ostt-dictate")
        os.makedirs(runtime_dir, mode=0o700, exist_ok=True)
        leftovers = ["transcript.txt", "processed.txt", "worker.err", "recorder.log"]
        for name in leftovers:
            with open(os.path.join(runtime_dir, name), "w", encoding="utf-8") as f:
                f.write("private text\n")
        self.assertEqual(self.run_dictate("cancel").returncode, 0)
        for name in leftovers:
            self.assertFalse(os.path.exists(os.path.join(runtime_dir, name)), f"{name} should be removed on cancel")

    def test_processing_phase_and_success_paste(self):
        with open(self.dictate_toml, "w", encoding="utf-8") as f:
            f.write('[apps]\n"Slack" = { action = "ghostwriter", screenshot = false }\n')
        self.set_state("process_sleep", "0.4")
        self.set_state("process_out", "Polished words\n")
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)

        deadline = time.monotonic() + 3
        while not os.path.exists(os.path.join(self.state, "process_started")) and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.run_dictate("status").stdout.strip(), "processing")
        self.wait_for_status("idle")
        self.assertEqual(self.read_state("paste.log"), "Polished words")

    def _dictate_with_action(self):
        with open(self.dictate_toml, "w", encoding="utf-8") as f:
            f.write('[apps]\n"Slack" = { action = "ghostwriter", screenshot = false }\n')
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")

    def test_processing_reads_the_transcript_on_stdin_with_ostt_0_0_37(self):
        self.set_state("ostt_version", "0.0.37-vulkan")
        self._dictate_with_action()
        calls = self.read_state("ostt_calls.log") or ""
        self.assertRegex(calls, r"(?m)^process -- - ghostwriter$")
        self.assertEqual(self.read_state("process_stdin"), "Hello world")
        self.assertEqual(self.read_state("paste.log"), "Polished words")

    def test_processing_uses_the_newest_history_entry_before_ostt_0_0_37(self):
        self.set_state("ostt_version", "0.0.36")
        self._dictate_with_action()
        calls = self.read_state("ostt_calls.log") or ""
        self.assertRegex(calls, r"(?m)^process -- 1 ghostwriter$")
        self.assertIsNone(self.read_state("process_stdin"))
        self.assertEqual(self.read_state("paste.log"), "Polished words")

    def test_outdated_ostt_is_noticed_once_per_version(self):
        os.unlink(self.outdated_notice)
        self.set_state("ostt_version", "0.0.37-vulkan")
        for _ in range(2):
            self.assertEqual(self.run_dictate("start").returncode, 0)
            self.assertEqual(self.run_dictate("cancel").returncode, 0)
        notices = [n for n in (self.read_state("notify.log") or "").splitlines() if "OSTT needs an update" in n]
        self.assertEqual(len(notices), 1)
        self.assertIn("you have 0.0.37", notices[0])

        self.set_state("ostt_version", "0.0.41")
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("cancel").returncode, 0)
        notices = [n for n in (self.read_state("notify.log") or "").splitlines() if "OSTT needs an update" in n]
        self.assertEqual(len(notices), 1)

    def test_status_follow_emits_transitions(self):
        proc = subprocess.Popen(
            [OSTT_DICTATE, "status", "--json", "--follow"],
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            first = json.loads(proc.stdout.readline())
            self.assertEqual(first["state"], "idle")

            self.assertEqual(self.run_dictate("start").returncode, 0)
            second = json.loads(proc.stdout.readline())
            self.assertEqual(second["state"], "recording")

            self.assertEqual(self.run_dictate("cancel").returncode, 0)
            third = json.loads(proc.stdout.readline())
            self.assertEqual(third["state"], "idle")
        finally:
            proc.terminate()
            proc.wait(timeout=3)
            proc.stdout.close()
            proc.stderr.close()

    def _enable_streaming_model(self):
        self.set_state("ostt_version", "0.0.41")
        self.set_state("stream_supported", "1")
        self.set_state("model.txt", json.dumps({
            "model": "parakeet/nemotron-3.5-asr-streaming-0.6b",
            "provider": "parakeet",
            "model_id": "nemotron-3.5-asr-streaming-0.6b",
            "local": True,
            "streaming": True,
        }) + "\n")

    def test_streaming_live_typing_types_deltas_over_stdin_and_final_suffix(self):
        self._enable_streaming_model()
        self.assertEqual(self.run_dictate("live-typing", "on").returncode, 0)
        self.set_state("stream_partials", (
            json.dumps({"event": "partial", "committed": "Hello", "tentative": " wor"}) + "\n"
            + json.dumps({"event": "partial", "committed": "Hello world", "tentative": ""}) + "\n"
        ))
        self.set_state("stream_final", json.dumps({
            "event": "final",
            "text": "Hello world!",
            "raw_text": "Hello world!",
            "model": "parakeet/nemotron-3.5-asr-streaming-0.6b",
            "provider": "parakeet",
            "model_id": "nemotron-3.5-asr-streaming-0.6b",
            "history_id": 1,
            "process": None,
            "timing": {"transcription_ms": 50, "process_ms": None},
        }) + "\n")

        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("status").stdout.strip(), "recording")
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and not os.path.exists(os.path.join(self.state, "wtype_stdin.log")):
            time.sleep(0.02)

        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")

        wtype_argv = (self.read_state("wtype.log") or "").splitlines()
        self.assertTrue(wtype_argv)
        self.assertTrue(all(line == "-" for line in wtype_argv), wtype_argv)
        typed_lines = (self.read_state("wtype_stdin.log") or "").splitlines()
        self.assertEqual("".join(typed_lines), "Hello world!")
        self.assertIsNone(self.read_state("paste.log"))

    def test_streaming_with_live_typing_off_pastes_once_at_stop(self):
        self._enable_streaming_model()
        # Off by default: opt-in, because typed keys go to whichever window has focus.
        apps_data = json.loads(self.run_dictate("apps").stdout)
        self.assertIs(apps_data["liveTyping"], False)

        self.set_state("stream_partials", json.dumps({"event": "partial", "committed": "Hello", "tentative": ""}) + "\n")
        self.set_state("stream_final", json.dumps({"event": "final", "text": "Hello world"}) + "\n")

        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")

        self.assertIsNone(self.read_state("wtype.log"))
        self.assertEqual(self.read_state("paste.log"), "Hello world")
        saved = self.saved_recordings()
        self.assertEqual(len(saved), 1)
        self.assertFalse(self.audio.exists())

    def test_streaming_with_app_action_skips_live_typing_and_processes_final(self):
        self._enable_streaming_model()
        self.assertEqual(self.run_dictate("map", "Slack", "ghostwriter", "--screenshot").returncode, 0)
        self.set_state("stream_partials", json.dumps({"event": "partial", "committed": "raw draft", "tentative": ""}) + "\n")
        self.set_state("stream_final", json.dumps({"event": "final", "text": "raw draft text"}) + "\n")

        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")

        self.assertIsNone(self.read_state("wtype.log"))
        self.assertEqual(self.read_state("process_stdin"), "raw draft text")
        self.assertEqual(self.read_state("paste.log"), "Polished words")

    def test_streaming_wtype_failure_falls_back_to_ostt_paste(self):
        self._enable_streaming_model()
        self.set_state("wtype_fail", "1")
        self.set_state("stream_partials", json.dumps({"event": "partial", "committed": "Hello", "tentative": ""}) + "\n")
        self.set_state("stream_final", json.dumps({"event": "final", "text": "Hello world"}) + "\n")

        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")

        self.assertEqual(self.read_state("paste.log"), "Hello world")

    def test_streaming_focus_change_stops_typing_and_copies_to_clipboard(self):
        self._enable_streaming_model()
        self.set_state("stream_partials", json.dumps({"event": "partial", "committed": "First part", "tentative": ""}) + "\n")
        self.set_state("stream_final", json.dumps({"event": "final", "text": "First part and more"}) + "\n")
        self.set_state("switch_window_on_transcribe", json.dumps({
            "address": "0x999", "class": "Firefox", "at": [0, 0], "size": [800, 600],
        }))

        self.assertEqual(self.run_dictate("start").returncode, 0)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and not os.path.exists(os.path.join(self.state, "wtype_stdin.log")):
            time.sleep(0.02)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")

        self.assertEqual(self.read_state("wl_copy.log"), "First part and more")
        self.assertIn("Window changed", self.read_state("notify.log") or "")
        self.assertIsNone(self.read_state("paste.log"))

    def test_streaming_cancel_stops_pipeline_cleanly(self):
        self._enable_streaming_model()
        self.set_state("stream_final", json.dumps({"event": "final", "text": "Should not paste"}) + "\n")

        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("status").stdout.strip(), "recording")
        self.assertEqual(self.run_dictate("cancel").returncode, 0)
        self.wait_for_status("idle")
        self.assertIsNone(self.read_state("paste.log"))
        self.assertEqual(self.saved_recordings(), [])

    def test_streaming_cancel_after_stop_keeps_audio_for_retry(self):
        self._enable_streaming_model()
        self.set_state("stream_finalize_sleep", "10")
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        deadline = time.monotonic() + 3
        while not Path(self.state, "stream_finalizing").exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(Path(self.state, "stream_finalizing").exists())
        self.assertEqual(self.run_dictate("cancel").returncode, 0)
        self.assertEqual(len(self.saved_recordings()), 1)
        self.assertIsNone(self.read_state("paste.log"))

    def test_streaming_json_error_reports_clean_message(self):
        self._enable_streaming_model()
        self.set_state("transcribe_exit", "1")
        self.set_state("transcribe_err", json.dumps({
            "error": {
                "kind": "transcription_failed",
                "message": "The model failed.",
                "causes": [],
            }
        }) + "\n")

        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("error")
        status = json.loads(self.run_dictate("status", "--json").stdout)
        self.assertIn("The model failed.", status["error"])
        self.assertEqual(len(self.saved_recordings()), 1)

    def test_model_that_turns_out_not_to_stream_is_transcribed_at_stop(self):
        self._enable_streaming_model()
        self.set_state("stream_fail_fast", "1")
        self.set_state("transcribe_exit", "1")
        # A driver may have written to stderr as well.
        self.set_state("transcribe_err", "ggml_vulkan: Found 1 device\n" + json.dumps({
            "error": {"kind": "streaming_not_supported", "message": "No streaming.", "causes": []}
        }) + "\n")
        self.assertEqual(self.run_dictate("start").returncode, 0)
        time.sleep(0.3)
        self.assertEqual(self.run_dictate("status").stdout.strip(), "recording")
        self.set_state("transcribe_exit", "0")
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")
        self.assertEqual(self.read_state("paste.log"), "Hello world")
        self.assertIsNone(self.read_state("notify.log"))
        # Spoken before and after the refusal: more than the stub's last chunk.
        with wave.open(str(self.saved_recordings()[0])) as f:
            self.assertGreater(f.getnframes(), 8000)
        self.assertEqual(len(self.saved_recordings()), 1)

        # Cancelling such a recording leaves nothing behind.
        self.remove_state("paste.log")
        self.set_state("transcribe_exit", "1")
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("cancel").returncode, 0)
        self.assertEqual(self.run_dictate("status").stdout.strip(), "idle")
        self.assertEqual(len(self.saved_recordings()), 1)
        self.assertIsNone(self.read_state("paste.log"))

    def test_streaming_tap_is_ignored_like_in_batch_mode(self):
        self._enable_streaming_model()
        self.set_state("stream_final", json.dumps({"event": "final", "text": "Thank you."}) + "\n")
        self.assertEqual(self.run_dictate("start").returncode, 0)
        # The microphone has delivered next to nothing.
        levels = Path(self.runtime, "ostt-dictate", "levels")
        self.set_state("no_levels", "1")
        levels.write_text("lavfi.astats.Overall.RMS_level=-20\n")
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.assertEqual(self.run_dictate("status").stdout.strip(), "idle")
        self.assertEqual(self.saved_recordings(), [])
        self.assertIsNone(self.read_state("paste.log"))
        self.assertIsNone(self.read_state("notify.log"))

    def test_streaming_short_tap_empty_stdin_is_ignored_quietly(self):
        self._enable_streaming_model()
        self.set_state("transcribe_exit", "1")
        self.set_state("transcribe_err", json.dumps({
            "error": {
                "kind": "invalid_arguments",
                "message": "No audio data received from stdin.",
                "causes": [],
            }
        }) + "\n")

        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")
        self.assertIsNone(self.read_state("notify.log"))
        self.assertIsNone(self.read_state("paste.log"))

    def test_streaming_ffmpeg_startup_failure_notifies_once_with_mic_error(self):
        self._enable_streaming_model()
        self.set_state("ffmpeg_fail", "pulse: No such audio device\n")
        self.set_state("transcribe_exit", "1")
        self.set_state("transcribe_err", json.dumps({
            "error": {
                "kind": "invalid_arguments",
                "message": "No audio data received from stdin.",
                "causes": [],
            }
        }) + "\n")

        res = self.run_dictate("start")
        self.assertNotEqual(res.returncode, 0)
        status = json.loads(self.run_dictate("status", "--json").stdout)
        self.assertEqual(status["state"], "error")
        self.assertIn("No such audio device", status["error"])
        notifications = (self.read_state("notify.log") or "").splitlines()
        self.assertEqual(len(notifications), 1, notifications)

    def test_streaming_delayed_ffmpeg_startup_failure_reports_mic_error(self):
        self._enable_streaming_model()
        self.set_state("ffmpeg_fail", "pulse: Device busy\n")
        self.set_state("ffmpeg_fail_delay", "0.05")
        self.set_state("transcribe_exit", "1")
        self.set_state("transcribe_err", json.dumps({
            "error": {
                "kind": "invalid_arguments",
                "message": "No audio data received from stdin.",
                "causes": [],
            }
        }) + "\n")

        res = self.run_dictate("start")
        self.assertNotEqual(res.returncode, 0)
        status = json.loads(self.run_dictate("status", "--json").stdout)
        self.assertEqual(status["state"], "error")
        self.assertIn("Device busy", status["error"])
        notifications = (self.read_state("notify.log") or "").splitlines()
        self.assertEqual(len(notifications), 1, notifications)

    def test_streaming_status_follow_emits_recording_with_pause_media_off(self):
        self._enable_streaming_model()
        self.assertEqual(self.run_dictate("pause-media", "off").returncode, 0)
        proc = subprocess.Popen(
            [OSTT_DICTATE, "status", "--json", "--follow"],
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            first = json.loads(proc.stdout.readline())
            self.assertEqual(first["state"], "idle")

            self.assertEqual(self.run_dictate("start").returncode, 0)
            second = json.loads(proc.stdout.readline())
            self.assertEqual(second["state"], "recording")

            self.assertEqual(self.run_dictate("cancel").returncode, 0)
            third = json.loads(proc.stdout.readline())
            self.assertEqual(third["state"], "idle")
        finally:
            proc.terminate()
            proc.wait(timeout=3)
            proc.stdout.close()
            proc.stderr.close()

    def test_streaming_fast_ostt_startup_failure_not_masked_by_ffmpeg_broken_pipe(self):
        self._enable_streaming_model()
        self.set_state("stream_fail_fast", "1")
        self.set_state("transcribe_exit", "1")
        self.set_state("transcribe_err", json.dumps({
            "error": {
                "kind": "model_not_downloaded",
                "message": "Local model 'nemotron-3.5-asr-streaming-0.6b' is not downloaded.",
                "causes": [],
            }
        }) + "\n")

        res = self.run_dictate("start")
        self.assertNotEqual(res.returncode, 0)
        status = json.loads(self.run_dictate("status", "--json").stdout)
        self.assertEqual(status["state"], "error")
        self.assertIn("is not downloaded", status["error"])
        self.assertNotIn("Broken pipe", status["error"])
        notifications = (self.read_state("notify.log") or "").splitlines()
        self.assertEqual(len(notifications), 1, notifications)


if __name__ == "__main__":
    unittest.main()
