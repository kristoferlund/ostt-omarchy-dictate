"""Consumes `ostt transcribe - --stream --format jsonl` events on stdin,
optionally live-typing committed deltas into the original focused Wayland
window via `wtype -`, and writes a structured summary JSON for `ostt-dictate`.

Spoken text is always passed to `wtype -` over stdin (never argv), keeping
transcripts out of `/proc/<pid>/cmdline`.
"""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import tempfile


def active_window_address():
    """Returns Hyprland's active window address, or "" if unavailable."""
    try:
        res = subprocess.run(
            ["hyprctl", "activewindow", "-j"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if res.returncode != 0 or not res.stdout.strip():
        return ""
    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError:
        return ""
    if not isinstance(data, dict):
        return ""
    addr = data.get("address")
    return addr if isinstance(addr, str) else ""


def focus_matches(target, query_window=active_window_address):
    """True only when target is known and matches the current active window."""
    if not target:
        return False
    now = query_window()
    return bool(now) and now == target


def type_delta_wtype(delta):
    """Types `delta` via `wtype -` (stdin). Returns True on success."""
    if not delta:
        return True
    try:
        res = subprocess.run(
            ["wtype", "-"],
            input=delta.encode("utf-8"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return res.returncode == 0


# A word with the whitespace before it, or trailing whitespace on its own.
_WORD = re.compile(r"\s*\S+|\s+")


def type_words(text, target, query_window, type_fn):
    """Types `text` one word at a time, checking before each word that the
    window dictation started in still has focus. A virtual keyboard types into
    whatever has focus, so this keeps a window switch from receiving more than
    the word already in flight.

    Returns (typed, status): `typed` is the prefix of `text` that was typed,
    and `status` is "done", "focus_lost" or "failed"."""
    typed = ""
    for match in _WORD.finditer(text):
        if not focus_matches(target, query_window=query_window):
            return typed, "focus_lost"
        if not type_fn(match.group()):
            return typed, "failed"
        typed += match.group()
    return typed, "done"


def _casefold_prefix_end(text, prefix):
    """If `text` starts with `prefix` case-insensitively (handling characters
    whose casefold changes length, e.g. 'İ'), returns the character index in
    `text` immediately after the matched prefix; otherwise returns None."""
    target = prefix.casefold()
    if not target:
        return 0
    acc = ""
    for idx, ch in enumerate(text, start=1):
        acc += ch.casefold()
        if acc == target:
            return idx
        if not target.startswith(acc):
            return None
    return None


def remaining_suffix(final_text, typed):
    """Computes the untyped suffix of `final_text` after `typed` without ever
    requesting backspaces or duplicating already-typed text."""
    if not final_text:
        return ""
    if not typed:
        return final_text
    typed_clean = typed.rstrip()
    if not typed_clean:
        return final_text
    for candidate in (final_text, final_text.lstrip()):
        if candidate.startswith(typed_clean):
            return candidate[len(typed_clean):]
        end = _casefold_prefix_end(candidate, typed_clean)
        if end is not None:
            return candidate[end:]
    return ""


def process_stream(
    lines,
    *,
    live_typing=False,
    target="",
    has_action=False,
    query_window=active_window_address,
    type_fn=type_delta_wtype,
):
    """Consumes JSONL lines from `ostt transcribe - --stream --format jsonl`.

    Returns a dict:
      - `final_text`: str (empty string if no final text was emitted)
      - `has_final`: bool (whether a `final` event was received)
      - `typed`: str (text already injected via `type_fn`)
      - `focus_changed`: bool
      - `wtype_failed`: bool
      - `outcome`: "done" | "deliver" | "clipboard_focus_changed" | "clipboard_unverified_window"
      - `deliver_text`: str (text for bash to paste/deliver or copy on focus change)
    """
    can_live = bool(live_typing and not has_action)
    typed = ""
    wtype_failed = False
    final_text = ""
    has_final = False

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("event")
        if kind == "partial":
            if can_live and not wtype_failed:
                # Hold back trailing whitespace until followed by a non-space
                # character so punctuation inserted before a space still extends
                # cleanly without stalling live typing.
                committed = str(event.get("committed") or "").strip()
                if committed and committed.startswith(typed) and len(committed) > len(typed):
                    # Pause typing while another window has focus, and catch up
                    # automatically if focus returns to the original window.
                    done, status = type_words(
                        committed[len(typed):], target, query_window, type_fn
                    )
                    typed += done
                    if status == "failed":
                        wtype_failed = True
        elif kind == "final":
            has_final = True
            final_text = str(event.get("text") or "")

    # Decide final delivery for the caller.
    if not has_final or not final_text:
        return {
            "final_text": final_text,
            "has_final": has_final,
            "typed": typed,
            "focus_changed": False,
            "wtype_failed": wtype_failed,
            "outcome": "done",
            "deliver_text": "",
        }

    # Processing actions always run on full final_text and deliver via ostt-dictate.
    if has_action:
        return {
            "final_text": final_text,
            "has_final": has_final,
            "typed": "",
            "focus_changed": False,
            "wtype_failed": False,
            "outcome": "deliver",
            "deliver_text": final_text,
        }

    # Nothing was live-typed yet (live typing off, wtype failed on first chunk,
    # another window was focused during partials, or short utterance only in final).
    # ostt-dictate checks current focus before pasting vs. copying to clipboard.
    if not typed:
        return {
            "final_text": final_text,
            "has_final": has_final,
            "typed": "",
            "focus_changed": False,
            "wtype_failed": wtype_failed,
            "outcome": "deliver",
            "deliver_text": final_text,
        }

    # Some text was already live-typed. Require a positive window match before
    # typing or pasting the remaining suffix; otherwise copy the full text.
    now = query_window() if target else ""
    if not target or not now:
        return {
            "final_text": final_text,
            "has_final": has_final,
            "typed": typed,
            "focus_changed": False,
            "wtype_failed": wtype_failed,
            "outcome": "clipboard_unverified_window",
            "deliver_text": final_text,
        }
    if now != target:
        return {
            "final_text": final_text,
            "has_final": has_final,
            "typed": typed,
            "focus_changed": True,
            "wtype_failed": wtype_failed,
            "outcome": "clipboard_focus_changed",
            "deliver_text": final_text,
        }

    suffix = remaining_suffix(final_text, typed)
    if not suffix:
        return {
            "final_text": final_text,
            "has_final": has_final,
            "typed": typed,
            "focus_changed": False,
            "wtype_failed": wtype_failed,
            "outcome": "done",
            "deliver_text": "",
        }

    if wtype_failed:
        return {
            "final_text": final_text,
            "has_final": has_final,
            "typed": typed,
            "focus_changed": False,
            "wtype_failed": True,
            "outcome": "deliver",
            "deliver_text": suffix,
        }

    done, status = type_words(suffix, target, query_window, type_fn)
    typed += done
    if status == "focus_lost":
        return {
            "final_text": final_text,
            "has_final": has_final,
            "typed": typed,
            "focus_changed": True,
            "wtype_failed": wtype_failed,
            "outcome": "clipboard_focus_changed",
            "deliver_text": final_text,
        }
    if status == "done":
        return {
            "final_text": final_text,
            "has_final": has_final,
            "typed": typed,
            "focus_changed": False,
            "wtype_failed": False,
            "outcome": "done",
            "deliver_text": "",
        }

    # Final wtype failed: fall back to pasting the untyped rest via ostt paste.
    return {
        "final_text": final_text,
        "has_final": has_final,
        "typed": typed,
        "focus_changed": False,
        "wtype_failed": True,
        "outcome": "deliver",
        "deliver_text": suffix[len(done):],
    }


def write_result_atomic(path, result):
    parent = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(dir=parent, prefix=".stream-result.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", default="")
    parser.add_argument("--result", required=True)
    parser.add_argument("--live-typing", action="store_true")
    parser.add_argument("--has-action", action="store_true")
    args = parser.parse_args(argv)

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    signal.signal(signal.SIGINT, lambda *_: sys.exit(130))

    result = process_stream(
        sys.stdin,
        live_typing=args.live_typing,
        target=args.target,
        has_action=args.has_action,
    )
    write_result_atomic(args.result, result)


if __name__ == "__main__":
    main()
