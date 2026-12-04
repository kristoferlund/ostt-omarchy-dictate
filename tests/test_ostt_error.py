"""Tests for lib/ostt-error.sh. Run with: python3 -m unittest discover tests"""

import os
import signal
import subprocess
import tempfile
import time
import unittest

LIB = os.path.join(os.path.dirname(__file__), "..", "lib", "ostt-error.sh")


def ostt_error(stderr, fallback=""):
    return subprocess.run(
        ["bash", "-c", 'source "$0"; ostt_error "$1" "$2"', LIB, stderr, fallback],
        capture_output=True, text=True, check=True,
    ).stdout


def ostt_cause(stderr, fallback=""):
    return subprocess.run(
        ["bash", "-c", 'source "$0"; ostt_cause "$1" "$2"', LIB, stderr, fallback],
        capture_output=True, text=True, check=True,
    ).stdout


def ostt_notify_safe(text):
    return subprocess.run(
        ["bash", "-c", 'source "$0"; ostt_notify_safe "$1"', LIB, text],
        capture_output=True, text=True, check=True,
    ).stdout


class OsttError(unittest.TestCase):
    """Notifications show ostt's error as the README's scripting contract
    describes it: `Error: ` and its causes, or clap's `error: `, without the
    log lines around them."""

    def test_keeps_the_message_and_its_causes(self):
        stderr = (
            "2026-10-24 INFO starting\n"
            "Error: Processing failed, so the transcription was output unprocessed\n"
            "\n"
            "Caused by:\n"
            "    0: Agent 'claude' failed (exit code 1):\n"
            "    1: Not logged in\n"
        )
        self.assertEqual(
            ostt_error(stderr),
            "Processing failed, so the transcription was output unprocessed\n"
            "Agent 'claude' failed (exit code 1):\n"
            "Not logged in",
        )

    def test_a_single_cause_has_no_number(self):
        stderr = "Error: No model selected\n\nCaused by:\n    run ostt model\n"
        self.assertEqual(ostt_error(stderr), "No model selected\nrun ostt model")

    def test_a_command_line_error_from_clap(self):
        stderr = "error: unrecognized subcommand 'agent'\n\nUsage: ostt [OPTIONS]\n"
        self.assertEqual(ostt_error(stderr), "unrecognized subcommand 'agent'")

    def test_falls_back_to_the_last_line_then_the_default(self):
        self.assertEqual(ostt_error("something\nwent wrong\n\n"), "went wrong")
        self.assertEqual(ostt_error("", "Transcription failed."), "Transcription failed.")

    def test_a_long_error_is_cut(self):
        self.assertEqual(len(ostt_error("Error: " + "x" * 1000)), 401)

    def test_structured_json_error_extracts_message_and_causes(self):
        stderr = '{"error":{"kind":"streaming_not_supported","message":"Model does not support streaming.","causes":["Pick a streaming model in ostt model"]}}\n'
        self.assertEqual(
            ostt_error(stderr),
            "Model does not support streaming.\nPick a streaming model in ostt model",
        )
        no_causes = '{"error":{"kind":"no_model_selected","message":"No model selected.","causes":[]}}\n'
        self.assertEqual(ostt_error(no_causes), "No model selected.")

    def test_structured_json_error_with_prefixed_warning_and_provider_cause(self):
        stderr = (
            "Warning: Failed to cleanup old logs: permission denied\n"
            '{"error":{"kind":"provider_error","message":"Transcription failed","causes":["Daemon connection refused","Underlying detail"]}}\n'
        )
        self.assertEqual(
            ostt_error(stderr),
            "Transcription failed: Daemon connection refused\nUnderlying detail",
        )

    def test_ostt_cause_omits_agent_stderr_after_colon(self):
        stderr = (
            "Error: Processing failed, so the transcription was output unprocessed\n"
            "\n"
            "Caused by:\n"
            "    0: Agent 'claude' failed (exit code 1):\n"
            "    1: Sensitive stderr output\n"
        )
        res = ostt_cause(stderr, "Fallback")
        self.assertEqual(
            res,
            "Agent 'claude' failed (exit code 1). See ostt logs for details.",
        )
        self.assertNotIn("Sensitive stderr", res)

    def test_ostt_cause_keeps_single_cause_and_falls_back(self):
        stderr = (
            "Error: Processing failed, so the transcription was output unprocessed\n"
            "\n"
            "Caused by:\n"
            "    Action timed out after 60s\n"
        )
        self.assertEqual(ostt_cause(stderr, "Fallback"), "Action timed out after 60s")
        direct = (
            "Error: Agent 'claude' failed (exit code 1):\n"
            "\n"
            "Caused by:\n"
            "    Not logged in\n"
        )
        self.assertEqual(
            ostt_cause(direct, "Fallback"),
            "Agent 'claude' failed (exit code 1). See ostt logs for details.",
        )
        self.assertEqual(ostt_cause("Error: Only wrapper\n", "Fallback"), "Only wrapper")
        self.assertEqual(ostt_cause("", "Fallback"), "Fallback")

    def test_ostt_notify_safe_redacts_urls_and_raw_bodies(self):
        url_err = "Deepgram network error: error sending request for url (https://api.deepgram.com/v1/listen?keywords=SecretName:5&token=abc)"
        safe_url = ostt_notify_safe(url_err)
        self.assertNotIn("SecretName", safe_url)
        self.assertNotIn("token=abc", safe_url)
        self.assertIn("[url redacted]", safe_url)

        body_err = "OpenAI API error (status 400 Bad Request): {\"error\":\"echoed secret prompt\"}"
        safe_body = ostt_notify_safe(body_err)
        self.assertNotIn("echoed secret prompt", safe_body)
        self.assertIn("See ostt logs for details.", safe_body)


def stdout_or_stderr(script):
    result = subprocess.run(
        ["bash", "-c", 'source "$0"; stdout_or_stderr bash -c "$1"', LIB, script],
        capture_output=True, text=True,
    )
    return result.returncode, result.stdout


class StdoutOrStderr(unittest.TestCase):
    """JSON from ostt is parsed only when the command worked, and then
    without the warnings ostt may print on stderr."""

    def test_success_is_stdout_alone(self):
        self.assertEqual(stdout_or_stderr("echo '[]'; echo warning >&2"), (0, "[]\n"))

    def test_failure_is_stderr_with_the_status(self):
        self.assertEqual(stdout_or_stderr("echo partial; echo 'Error: bad' >&2; exit 2"), (2, "Error: bad\n"))

    def test_cleans_up_temp_file_on_sigterm(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "TMPDIR": tmp}
            proc = subprocess.Popen(
                ["bash", "-c", 'source "$0"; stdout_or_stderr bash -c "echo ready >&2; exec sleep 30"', LIB],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                start_new_session=True,
            )
            try:
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    files = os.listdir(tmp)
                    if files and os.path.getsize(os.path.join(tmp, files[0])) > 0:
                        break
                    time.sleep(0.02)
                self.assertTrue(os.listdir(tmp), "expected mktemp file while command runs")
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=3)
                # Wait for the subshell running the EXIT/TERM trap to finish.
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    try:
                        os.killpg(proc.pid, 0)
                    except ProcessLookupError:
                        break
                    time.sleep(0.02)
            finally:
                proc.stdout.close()
                proc.stderr.close()
            self.assertEqual(os.listdir(tmp), [])


if __name__ == "__main__":
    unittest.main()
