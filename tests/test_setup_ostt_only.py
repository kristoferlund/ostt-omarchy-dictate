"""Tests for `omarchy-install-dictation-ostt --ostt-only`, which the plugin's
update runs to bring an older OSTT up to the version the plugin needs, or to
a newer release of its AUR package.

Run with: python3 -m unittest discover -s tests -v
"""

import os
import re
import stat
import subprocess
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SETUP = os.path.join(ROOT, "bin", "omarchy-install-dictation-ostt")

with open(os.path.join(ROOT, "lib", "ostt-version.sh"), encoding="utf-8") as f:
    MIN_VERSION = re.search(r"^ostt_min_version=(\S+)$", f.read(), re.M).group(1)

STUBS = {
    # OSTT whose version is in $STUB_STATE/ostt_version; yay "updates" it.
    "ostt": """#!/bin/bash
printf '%s\\n' "$*" >>"$STUB_STATE/ostt.log"
case "$1" in
  --version) echo "ostt $(cat "$STUB_STATE/ostt_version")" ;;
  model) echo "whisper/base" ;;
  daemon) echo "Service: installed" ;;
esac
""",
    "omarchy-cmd-missing": """#!/bin/bash
! command -v "$1" >/dev/null
""",
    "omarchy-hw-vulkan": "#!/bin/bash\nexit 1\n",
    "omarchy-i18n": "#!/bin/bash\necho \"$1\"\n",
    # Answers gum confirm from $STUB_STATE/confirm (0 yes, 1 no); runs the
    # command after -- for gum spin.
    "gum": """#!/bin/bash
printf '%s\\n' "$*" >>"$STUB_STATE/gum.log"
case "$1" in
  confirm) exit "$(cat "$STUB_STATE/confirm")" ;;
  spin) while [[ $1 != -- ]]; do shift; done; shift; exec "$@" ;;
esac
""",
    "sudo": """#!/bin/bash
[[ $1 == -v || $1 == -n ]] && exit 0
exec "$@"
""",
    # ostt-bin is installed and owns everything; there is no CUDA.
    "pacman": """#!/bin/bash
case "$1" in
  -Qqo) [[ $2 == */bin/ostt ]] && echo ostt-bin; exit 0 ;;
  -Q) [[ ${2:-} == cuda ]] && exit 1; exit 0 ;;
esac
""",
    "yay": """#!/bin/bash
printf '%s\\n' "$*" >>"$STUB_STATE/yay.log"
[[ -f $STUB_STATE/yay_fail ]] && exit 1
cp "$STUB_STATE/new_version" "$STUB_STATE/ostt_version"
""",
    # The AUR's RPC, answering with the version in $STUB_STATE/aur_version,
    # or unreachable without it.
    "curl": """#!/bin/bash
printf '%s\\n' "$*" >>"$STUB_STATE/curl.log"
[[ -f $STUB_STATE/aur_version ]] || exit 7
printf '{"results":[{"Version":"%s-1"}]}\\n' "$(cat "$STUB_STATE/aur_version")"
""",
    # The sudo keepalive's sleep would hold the test's output pipe open.
    "sleep": "#!/bin/bash\nexec /usr/bin/sleep 0.01\n",
    "systemctl": """#!/bin/bash
printf '%s\\n' "$*" >>"$STUB_STATE/systemctl.log"
""",
}


class SetupOsttOnly(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.stub_bin = os.path.join(root, "bin")
        self.state = os.path.join(root, "state")
        home = os.path.join(root, "home")
        # The system's commands, without an OSTT this computer may have.
        tools = os.path.join(root, "tools")
        for d in (self.stub_bin, self.state, home, tools):
            os.makedirs(d)
        for name in os.listdir("/usr/bin"):
            if name != "ostt":
                os.symlink(os.path.join("/usr/bin", name), os.path.join(tools, name))
        for name, content in STUBS.items():
            path = os.path.join(self.stub_bin, name)
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        self.env = {
            "PATH": f"{self.stub_bin}:{tools}",
            "HOME": home,
            "XDG_CONFIG_HOME": os.path.join(home, ".config"),
            "STUB_STATE": self.state,
            "TERM": "dumb",
        }
        self.set_state("ostt_version", "0.0.37")
        self.set_state("new_version", MIN_VERSION)
        self.set_state("confirm", "0")

    def tearDown(self):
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

    def run_setup(self):
        return subprocess.run(
            [SETUP, "--ostt-only"], env=self.env, capture_output=True, text=True, timeout=30,
        )

    def test_current_ostt_is_left_alone_quietly(self):
        self.set_state("ostt_version", f"{MIN_VERSION}-vulkan")
        res = self.run_setup()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, "")
        self.assertIsNone(self.read_state("gum.log"))
        self.assertIsNone(self.read_state("yay.log"))

    def test_missing_ostt_is_not_installed(self):
        os.unlink(os.path.join(self.stub_bin, "ostt"))
        res = self.run_setup()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, "")
        self.assertIsNone(self.read_state("yay.log"))

    def test_older_ostt_is_updated_after_asking(self):
        res = self.run_setup()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(f"Your OSTT is version 0.0.37. Dictation needs {MIN_VERSION}", res.stdout)
        self.assertIn("Update OSTT now?", self.read_state("gum.log"))
        self.assertIn("ostt-bin", self.read_state("yay.log"))
        self.assertIn(f"Updated OSTT to {MIN_VERSION}", res.stdout)
        # The local model's daemon is restarted on the new OSTT.
        self.assertIn("restart ostt-daemon", self.read_state("systemctl.log") or "")
        # Only OSTT: no speech model, helpers or dictation backend steps.
        self.assertNotIn("Speech model", res.stdout)
        self.assertNotIn("This sets up OSTT", res.stdout)

    def test_declining_keeps_the_older_ostt(self):
        self.set_state("confirm", "1")
        res = self.run_setup()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("OSTT was not updated", res.stdout)
        self.assertIsNone(self.read_state("yay.log"))

    def test_failed_update_exits_nonzero(self):
        self.set_state("yay_fail", "")
        res = self.run_setup()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("OSTT could not be updated", res.stdout)

    def test_a_newer_release_is_offered_and_installed(self):
        self.set_state("ostt_version", f"{MIN_VERSION}-vulkan")
        self.set_state("aur_version", "9.9.9")
        self.set_state("new_version", "9.9.9")
        res = self.run_setup()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("arg[]=ostt-bin", self.read_state("curl.log"))
        self.assertIn(f"OSTT 9.9.9 is out", res.stdout)
        self.assertIn(f"You have {MIN_VERSION}", res.stdout)
        self.assertIn("Update OSTT now?", self.read_state("gum.log"))
        self.assertIn("ostt-bin", self.read_state("yay.log"))
        self.assertIn("Updated OSTT to 9.9.9", res.stdout)
        self.assertIn("restart ostt-daemon", self.read_state("systemctl.log") or "")

    def test_declining_a_newer_release_keeps_ostt_and_succeeds(self):
        self.set_state("ostt_version", MIN_VERSION)
        self.set_state("aur_version", "9.9.9")
        self.set_state("confirm", "1")
        res = self.run_setup()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(f"Keeping OSTT {MIN_VERSION}", res.stdout)
        self.assertIsNone(self.read_state("yay.log"))

    def test_the_latest_release_or_an_unreachable_aur_is_quiet(self):
        self.set_state("ostt_version", MIN_VERSION)
        for aur in (MIN_VERSION, None):
            if aur:
                self.set_state("aur_version", aur)
            else:
                os.unlink(os.path.join(self.state, "aur_version"))
            res = self.run_setup()
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stdout, "")
            self.assertIsNone(self.read_state("gum.log"))
            self.assertIsNone(self.read_state("yay.log"))

    def test_a_failed_update_to_a_newer_release_exits_nonzero(self):
        self.set_state("ostt_version", MIN_VERSION)
        self.set_state("aur_version", "9.9.9")
        self.set_state("yay_fail", "")
        res = self.run_setup()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("OSTT could not be updated", res.stdout)


if __name__ == "__main__":
    unittest.main()
