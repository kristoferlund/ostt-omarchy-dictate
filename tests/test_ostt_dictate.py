"""End-to-end integration tests for bin/ostt-dictate using temporary PATH stubs.

Run with: python3 -m unittest discover -s tests -v
"""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest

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

        self.dictate_toml = os.path.join(self.config_home, "ostt", "dictate.toml")
        os.makedirs(os.path.dirname(self.dictate_toml), mode=0o700, exist_ok=True)

        self.env = {
            **os.environ,
            "PATH": f"{self.stub_bin}:{os.environ['PATH']}",
            "XDG_RUNTIME_DIR": self.runtime,
            "XDG_CONFIG_HOME": self.config_home,
            "HOME": self.home,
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
import os, signal, sys, time

out = ""
args = sys.argv[1:]
for i, arg in enumerate(args):
    if arg == "pcm_s16le" and i + 1 < len(args):
        out = args[i + 1]
        break

state = os.environ["STUB_STATE"]

def handle_stop(signum, frame):
    try:
        with open(os.path.join(state, "wav_bytes"), encoding="utf-8") as f:
            n = int(f.read().strip())
    except OSError:
        n = 16000
    if out:
        with open(out, "wb") as f:
            f.write(b"\\0" * n)
    sys.exit(0)

signal.signal(signal.SIGINT, handle_stop)
signal.signal(signal.SIGTERM, handle_stop)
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
    [[ ${2:-} == - ]] && cat >"$STUB_STATE/process_stdin"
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

    def test_tap_guard_cancels_short_recording_quietly(self):
        self.set_state("wav_bytes", "100")
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.assertEqual(self.run_dictate("status").stdout.strip(), "idle")
        calls = self.read_state("ostt_calls.log") or ""
        self.assertNotIn("transcribe", calls)
        self.assertIsNone(self.read_state("paste.log"))
        self.assertIsNone(self.read_state("notify.log"))

    def test_cancel_during_recording_and_transcribing(self):
        # Cancel while recording.
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("cancel").returncode, 0)
        self.assertEqual(self.run_dictate("status").stdout.strip(), "idle")
        self.assertFalse(os.path.exists(os.path.join(self.runtime, "ostt-dictate", "recording.wav")))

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

    def test_legacy_ostt_without_paste_uses_single_transcribe_paste_call(self):
        # OSTT 0.0.34/0.0.35 must paste through OSTT itself, so the user's
        # [output.paste] settings (paste key, clipboard restore) still apply.
        self.set_state("paste_supported", "0")
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")
        calls = self.read_state("ostt_calls.log") or ""
        self.assertRegex(calls, r"(?m)^transcribe \S+ --paste$")
        self.assertNotIn("process 1", calls)
        self.assertIsNone(self.read_state("paste.log"))
        self.assertIsNone(self.read_state("wl_copy.log"))
        self.assertIsNone(self.read_state("wtype.log"))

    def test_failed_focus_query_still_pastes(self):
        # An empty answer from hyprctl is not a window change.
        self.set_state("switch_window_on_transcribe", "")
        self.assertEqual(self.run_dictate("start").returncode, 0)
        self.assertEqual(self.run_dictate("stop").returncode, 0)
        self.wait_for_status("idle")
        self.assertEqual(self.read_state("paste.log"), "Hello world")
        self.assertIsNone(self.read_state("wl_copy.log"))
        self.assertNotIn("Window changed", self.read_state("notify.log") or "")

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
        self.assertIn("Agent 'claude' failed (exit code 1): Not logged in", notify)
        self.assertIn("ostt process 1 ghostwriter --attach", notify)
        # Screenshot kept for retry.
        self.assertTrue(os.path.exists(os.path.join(self.runtime, "ostt-dictate", "context.jpg")))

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
        self.assertRegex(calls, r"(?m)^process - ghostwriter$")
        self.assertEqual(self.read_state("process_stdin"), "Hello world")
        self.assertEqual(self.read_state("paste.log"), "Polished words")

    def test_processing_uses_the_newest_history_entry_before_ostt_0_0_37(self):
        self.set_state("ostt_version", "0.0.36")
        self._dictate_with_action()
        calls = self.read_state("ostt_calls.log") or ""
        self.assertRegex(calls, r"(?m)^process 1 ghostwriter$")
        self.assertIsNone(self.read_state("process_stdin"))
        self.assertEqual(self.read_state("paste.log"), "Polished words")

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


if __name__ == "__main__":
    unittest.main()
