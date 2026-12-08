"""Tests for lib/dictate_config.py. Run with: python3 -m unittest discover tests"""

import io
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))
import dictate_config as dc  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "lib", "dictate_config.py")

ENTRY = {"action": "ghostwriter", "screenshot": True}


class Edit(unittest.TestCase):
    """dictate.toml is the user's file: an edit changes one app and keeps
    everything else as written, or refuses."""

    def test_keeps_comments_and_other_sections(self):
        text = '# mine\n[apps] # apps\n"foot" = { action = "clean" }\n\n[other]\nk = 1\n'
        result = dc.edit(text, "Slack", ENTRY)
        self.assertEqual(
            result,
            '# mine\n[apps] # apps\n"foot" = { action = "clean" }\n'
            '"Slack" = { action = "ghostwriter", screenshot = true }\n\n[other]\nk = 1\n',
        )

    def test_replaces_and_removes_an_entry(self):
        text = '[apps]\n"Slack" = { action = "clean" }\n'
        self.assertIn('"Slack" = { action = "ghostwriter", screenshot = true }', dc.edit(text, "Slack", ENTRY))
        self.assertEqual(dc.edit(text, "Slack", None), "[apps]\n")

    def test_keeps_crlf_line_endings(self):
        result = dc.edit('[apps]\r\n"a" = { action = "x" }\r\n', "b", ENTRY)
        self.assertEqual(result.count("\r\n"), 3)
        self.assertNotIn("\n", result.replace("\r\n", ""))

    def test_leaves_keys_with_toml_only_escapes_alone(self):
        text = '[apps]\n"K\\U0001F600" = { action = "x" }\n'
        result = dc.edit(text, "Slack", ENTRY)
        self.assertTrue(result.startswith(text))

    def test_creates_the_table_in_an_empty_file(self):
        self.assertEqual(
            dc.edit("", "Slack", ENTRY),
            '[apps]\n"Slack" = { action = "ghostwriter", screenshot = true }\n',
        )

    def test_refuses_an_edit_that_would_change_anything_else(self):
        # The line looks like Slack's entry but belongs to a multi-line string.
        text = '[apps]\nnote = """\n"Slack" = "x"\n"""\n"Slack" = { action = "clean" }\n'
        with self.assertRaises(dc.ConfigError):
            dc.edit(text, "Slack", None)

    def test_refuses_invalid_toml(self):
        with self.assertRaises(dc.ConfigError):
            dc.edit("[apps\n", "Slack", ENTRY)


class EditPauseMedia(unittest.TestCase):
    """pause_media is a top-level key: it must go before the first table, or
    TOML would read it as an app under [apps]."""

    def test_adds_it_before_the_first_table(self):
        text = '# mine\n[apps]\n"foot" = { action = "clean" }\n'
        self.assertEqual(dc.edit_pause_media(text, False),
                         '# mine\npause_media = false\n\n[apps]\n"foot" = { action = "clean" }\n')

    def test_replaces_it_in_place(self):
        text = 'pause_media = true # mine\n\n[apps]\n'
        self.assertEqual(dc.edit_pause_media(text, False), 'pause_media = false\n\n[apps]\n')

    def test_leaves_a_pause_media_app_alone(self):
        text = '[apps]\npause_media = { action = "clean" }\n'
        result = dc.edit_pause_media(text, False)
        self.assertEqual(tomllib.loads(result),
                         {"pause_media": False, "apps": {"pause_media": {"action": "clean"}}})

    def test_writes_an_empty_file(self):
        self.assertEqual(dc.edit_pause_media("", True), "pause_media = true\n")


class EditLiveTyping(unittest.TestCase):
    def test_adds_and_replaces_live_typing_alongside_pause_media(self):
        text = 'pause_media = false\n\n[apps]\n"foot" = { action = "clean" }\n'
        updated = dc.edit_live_typing(text, False)
        self.assertEqual(
            tomllib.loads(updated),
            {"pause_media": False, "live_typing": False, "apps": {"foot": {"action": "clean"}}},
        )
        self.assertEqual(
            tomllib.loads(dc.edit_live_typing(updated, True)),
            {"pause_media": False, "live_typing": True, "apps": {"foot": {"action": "clean"}}},
        )


class Read(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "dictate.toml")

    def tearDown(self):
        self.dir.cleanup()

    def write(self, text):
        with open(self.path, "w") as f:
            f.write(text)

    def test_a_malformed_entry_affects_only_its_app(self):
        self.write('[apps]\nSlack = { action = "ghostwriter", screenshot = true }\nOld = "ghostwriter"\n')
        self.assertEqual(
            dc.apps(self.path),
            {"apps": {"Slack": ENTRY}, "invalid": ["Old"], "pause_media": True, "live_typing": False},
        )
        self.assertEqual(dc.lookup(self.path, "Slack"), ENTRY)
        self.assertEqual(dc.lookup(self.path, "Firefox"), {})
        with self.assertRaises(dc.ConfigError) as ctx:
            dc.lookup(self.path, "Old")
        self.assertNotIn("Old", str(ctx.exception))

    def test_a_missing_file_has_no_apps(self):
        self.assertEqual(
            dc.apps(self.path),
            {"apps": {}, "invalid": [], "pause_media": True, "live_typing": False},
        )

    def test_screenshot_defaults_to_off(self):
        self.write('[apps]\nfoot = { action = "clean" }\n')
        self.assertEqual(dc.lookup(self.path, "foot"), {"action": "clean", "screenshot": False})

    def test_start_info_combines_pause_media_and_lookup(self):
        self.write('pause_media = false\nlive_typing = false\n[apps]\nSlack = { action = "ghostwriter", screenshot = true }\nBad = "x"\n')
        self.assertEqual(
            dc.start_info(self.path, "Slack"),
            {"pause_media": False, "live_typing": False, "app": ENTRY, "error": ""},
        )
        self.assertEqual(
            dc.start_info(self.path, "Firefox"),
            {"pause_media": False, "live_typing": False, "app": {}, "error": ""},
        )
        bad = dc.start_info(self.path, "Bad")
        self.assertFalse(bad["pause_media"])
        self.assertFalse(bad["live_typing"])
        self.assertEqual(bad["app"], {})
        self.assertIn("not valid", bad["error"])
        self.assertNotIn("Bad", bad["error"])

    # Which apps send screenshots to an agent is the user's own business, even
    # in a file an older setup left readable by others.
    def test_map_writes_atomically_and_privately(self):
        self.write('[apps]\n')
        os.chmod(self.path, 0o644)
        dc.map_app(self.path, "Slack", "ghostwriter", True)
        with open(self.path, "rb") as f:
            self.assertEqual(tomllib.load(f)["apps"]["Slack"], ENTRY)
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        self.assertEqual(os.listdir(self.dir.name), ["dictate.toml"])

    def test_pause_media_is_on_unless_set_to_false(self):
        self.assertIs(dc.pause_media({}), True)
        self.assertIs(dc.pause_media({"pause_media": False}), False)
        # Not valid: reported by apps, and dictation still pauses.
        self.write('pause_media = "no"\n')
        self.assertIsNone(dc.apps(self.path)["pause_media"])

    def test_pause_media_switch_keeps_the_apps(self):
        self.write('[apps]\nfoot = { action = "clean" }\n')
        dc.main(["pause-media", self.path, "off"])
        with open(self.path, "rb") as f:
            self.assertEqual(tomllib.load(f), {"pause_media": False, "apps": {"foot": {"action": "clean"}}})
        with self.assertRaises(dc.ConfigError):
            dc.main(["pause-media", self.path, "maybe"])

    def test_live_typing_stays_off_when_the_config_cannot_be_read(self):
        self.write('live_typing = true\n[apps\n')
        self.assertIs(dc.start_info(self.path, "foot")["live_typing"], False)
        self.write('live_typing = "yes"\n')
        self.assertIs(dc.start_info(self.path, "foot")["live_typing"], False)

    def test_live_typing_switch_defaults_off_and_persists(self):
        self.assertIs(dc.live_typing({}), False)
        self.write('[apps]\nfoot = { action = "clean" }\n')
        dc.main(["live-typing", self.path, "on"])
        with open(self.path, "rb") as f:
            self.assertEqual(tomllib.load(f), {"live_typing": True, "apps": {"foot": {"action": "clean"}}})
        with self.assertRaises(dc.ConfigError):
            dc.main(["live-typing", self.path, "maybe"])

    def test_map_refuses_an_option_as_the_action_or_no_class(self):
        with self.assertRaises(dc.ConfigError):
            dc.main(["map", self.path, "Slack", "--screenshot"])
        with self.assertRaises(dc.ConfigError):
            dc.main(["map", self.path, "", "clean"])

    def test_map_reads_class_from_stdin(self):
        with mock.patch("sys.stdin", io.StringIO("Slack\n")):
            dc.main(["map", self.path, "--stdin", "ghostwriter", "--screenshot"])
        self.assertEqual(dc.lookup(self.path, "Slack"), ENTRY)

        with mock.patch("sys.stdin", io.StringIO("Slack\n")):
            dc.main(["map", self.path, "-"])
        self.assertEqual(dc.lookup(self.path, "Slack"), {})

        with mock.patch("sys.stdin", io.StringIO("\n")):
            with self.assertRaises(dc.ConfigError):
                dc.main(["map", self.path, "--stdin", "clean"])

    def test_map_stdin_does_not_wait_for_eof(self):
        proc = subprocess.Popen(
            [sys.executable, SCRIPT, "map", self.path, "--stdin", "clean"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True,
        )
        try:
            proc.stdin.write("Firefox\n")
            proc.stdin.flush()
            self.assertEqual(proc.wait(timeout=3), 0)
        finally:
            proc.stdin.close()
            proc.stdout.close()
            proc.stderr.close()
        self.assertEqual(dc.lookup(self.path, "Firefox"), {"action": "clean", "screenshot": False})

    def test_concurrent_map_calls_do_not_lose_updates(self):
        apps = [f"App{i}" for i in range(8)]
        procs = [
            subprocess.Popen(
                [sys.executable, SCRIPT, "map", self.path, "--stdin", "clean"],
                stdin=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            for _ in apps
        ]
        for proc, app in zip(procs, apps):
            proc.stdin.write(app + "\n")
            proc.stdin.close()
        for proc in procs:
            self.assertEqual(proc.wait(timeout=5), 0, proc.stderr.read())
            proc.stderr.close()
        saved = dc.apps(self.path)["apps"]
        self.assertEqual(set(saved), set(apps))
        self.assertEqual(os.listdir(self.dir.name), ["dictate.toml"])


if __name__ == "__main__":
    unittest.main()
