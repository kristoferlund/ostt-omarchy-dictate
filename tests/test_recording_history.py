"""Compatibility with OSTT's shared recording archive."""

import importlib.util
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import wave

SPEC = importlib.util.spec_from_file_location(
    "recording_history", Path(__file__).resolve().parents[1] / "lib/recording_history.py"
)
history = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(history)


class RecordingHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "recording.wav"
        with wave.open(str(self.source), "wb") as audio:
            audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            audio.writeframes(b"\x01\x00" * 8000)
        self.env = patch.dict(os.environ, {"HOME": str(self.root / "home")}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_default_and_xdg_archive_are_private_and_preserve_audio(self):
        for data in (self.root / "home/.local/share", self.root / "custom"):
            with self.subTest(data=data):
                if data.name == "custom":
                    os.environ["XDG_DATA_HOME"] = str(data)
                archive = data / "ostt/recordings"
                archive.mkdir(parents=True)
                archive.chmod(0o755)
                archive.parent.chmod(0o755)
                saved = history.save_recording(self.source)
                self.assertEqual(saved.parent, archive)
                self.assertEqual(saved.read_bytes(), self.source.read_bytes())
                self.assertEqual(stat.S_IMODE(saved.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(archive.stat().st_mode), 0o700)
                self.assertEqual(stat.S_IMODE(archive.parent.stat().st_mode), 0o700)
                self.assertEqual(list(archive.iterdir()), [saved])

    def test_shared_retention_uses_mtime_not_old_local_time_names(self):
        directory = self.root / "home/.local/share/ostt/recordings"
        directory.mkdir(parents=True)
        old = []
        for i in range(13):
            # Future-looking local filenames must not outrank a fresh dictation.
            path = directory / f"ostt-recording-20990101-120000-{i:03}.mp3"
            path.write_bytes(b"old audio")
            os.utime(path, (1000 + i, 1000 + i))
            old.append(path)
        unrelated = directory / "other.wav"
        unrelated.write_bytes(b"leave alone")
        saved = history.save_recording(self.source)
        self.assertTrue(saved.exists())
        self.assertTrue(unrelated.exists())
        self.assertEqual(len(list(directory.glob("ostt-recording-*"))), 10)
        self.assertTrue(all(not p.exists() for p in old[:4]))
        self.assertTrue(all(p.exists() for p in old[4:]))

    def test_same_millisecond_never_overwrites_another_recording(self):
        now = history.datetime.now(history.timezone.utc)
        with patch.object(history, "datetime") as clock:
            clock.now.return_value = now
            first = history.save_recording(self.source)
            second = history.save_recording(self.source)
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_invalid_or_empty_capture_never_changes_archive(self):
        saved = history.save_recording(self.source)
        for content in (b"", b"not a wav"):
            self.source.write_bytes(content)
            with self.assertRaises((wave.Error, EOFError)):
                history.save_recording(self.source)
        with wave.open(str(self.source), "wb") as audio:
            audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        with self.assertRaises(ValueError):
            history.save_recording(self.source)
        self.assertEqual(list(saved.parent.iterdir()), [saved])


if __name__ == "__main__":
    unittest.main()
