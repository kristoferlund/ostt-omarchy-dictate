"""Save dictations in the archive used by OSTT's retry and replay commands.

Matches OSTT's app_dirs, recording/storage and recording/recording_history:
XDG data directory, private files, UTC millisecond names, and ten recordings
ordered by mtime (filename breaks ties). WAV keeps the captured audio lossless.
"""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import shutil
import sys
import tempfile
import wave


def private_dir(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.lstat().st_uid != os.geteuid() or path.stat().st_uid != os.geteuid():
        raise PermissionError(f"{path} is not a directory of your own")
    path.chmod(0o700)


def save_recording(source):
    # Never publish an empty or unfinished capture as the newest recording.
    with wave.open(str(source), "rb") as audio:
        if audio.getnframes() == 0:
            raise ValueError("Recording contains no audio")

    data = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "ostt"
    private_dir(data)
    directory = data / "recordings"
    private_dir(directory)

    # Runtime and data directories can be on different filesystems. Copy to a
    # private temporary file, then publish atomically without overwriting audio.
    timestamp = datetime.now(timezone.utc)
    with tempfile.NamedTemporaryFile(prefix=".ostt-", suffix=".wav", dir=directory) as temp:
        with open(source, "rb") as audio:
            shutil.copyfileobj(audio, temp)
        temp.flush()
        os.fsync(temp.fileno())
        while True:
            name = timestamp.strftime("ostt-recording-%Y%m%d-%H%M%S-") + f"{timestamp.microsecond // 1000:03}.wav"
            saved = directory / name
            try:
                os.link(temp.name, saved)
                break
            except FileExistsError:
                timestamp += timedelta(milliseconds=1)

    # Like OSTT, protect the just-saved file and prune only after a real save.
    recordings = sorted(
        (p for p in directory.iterdir() if p.is_file() and p.name.startswith("ostt-recording-")),
        key=lambda p: (p.stat().st_mtime_ns, p.name),
    )
    excess = len(recordings) - 10
    for path in recordings:
        if excess <= 0:
            break
        if path == saved:
            continue
        try:
            path.unlink()
            excess -= 1
        except OSError as error:
            print(f"Could not prune old recording: {error}", file=sys.stderr)
    return saved


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(save_recording(Path(sys.argv[1])))
    except (OSError, ValueError, wave.Error, EOFError) as error:
        print(f"Could not save recording for retry/replay: {error}", file=sys.stderr)
        sys.exit(1)
