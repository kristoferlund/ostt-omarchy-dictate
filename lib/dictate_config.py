"""Reads and edits dictate.toml for ostt-dictate: the [apps] table, pause_media
(true unless set to false), and live_typing (false unless set to true).

    dictate_config.py apps <config>              JSON {"apps": {class: entry}, "invalid": [class],
                                                 "pause_media": bool or null, "live_typing": bool or null}
    dictate_config.py lookup <config>            JSON entry of the class on stdin, or {}
    dictate_config.py start-info <config>        JSON {"pause_media": bool, "live_typing": bool,
                                                 "app": entry, "error": str} for the class on stdin
    dictate_config.py map <config> (<class>|-|--stdin) [<action> [--screenshot]]
    dictate_config.py pause-media <config>       true or false; true if not valid
    dictate_config.py pause-media <config> on|off
    dictate_config.py live-typing <config>       true or false; false if not valid
    dictate_config.py live-typing <config> on|off

An entry is {"action": str, "screenshot": bool}. Errors are printed as one
line on stderr with exit status 1.
"""

import fcntl
import json
import os
import re
import sys
import tempfile
import tomllib

EXAMPLE = '{ action = "ghostwriter", screenshot = true }'


class ConfigError(Exception):
    pass


def load(path):
    """The parsed file, or {} if it does not exist."""
    try:
        with open(path, "rb") as f:
            document = tomllib.load(f)
    except FileNotFoundError:
        return {}
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path} is not valid TOML: {e}") from e
    if not isinstance(document.get("apps", {}), dict):
        raise ConfigError(f"[apps] in {path} must be a table")
    return document


def entry(value):
    """A valid entry, or None."""
    if (isinstance(value, dict) and isinstance(value.get("action"), str)
            and isinstance(value.get("screenshot", False), bool)):
        return {"action": value["action"], "screenshot": value.get("screenshot", False)}
    return None


def pause_media(document):
    """Whether dictation pauses media players, or None if the value is not valid."""
    value = document.get("pause_media", True)
    return value if isinstance(value, bool) else None


def live_typing(document):
    """Whether streaming models type live into the focused app, or None if not
    valid. Off unless the user turns it on: typed keys go to whichever window
    has focus, so it is opt-in."""
    value = document.get("live_typing", False)
    return value if isinstance(value, bool) else None


def apps(path):
    """Every app's entry; a malformed entry affects only its own app."""
    document = load(path)
    valid, invalid = {}, []
    for app, value in document.get("apps", {}).items():
        if (parsed := entry(value)) is not None:
            valid[app] = parsed
        else:
            invalid.append(app)
    return {
        "apps": valid,
        "invalid": invalid,
        "pause_media": pause_media(document),
        "live_typing": live_typing(document),
    }


def lookup(path, app):
    """One app's entry, or {} if it has none."""
    value = load(path).get("apps", {}).get(app)
    if value is None:
        return {}
    if (parsed := entry(value)) is None:
        raise ConfigError(f"An [apps] entry in {path} is not valid; it must look like {EXAMPLE}")
    return parsed


def start_info(path, app):
    """Combined pause_media, live_typing and app lookup so `ostt-dictate start` forks python once."""
    try:
        document = load(path)
    except ConfigError as e:
        return {"pause_media": True, "live_typing": False, "app": {}, "error": str(e)}
    pm = pause_media(document) is not False
    lt = live_typing(document) is True
    if not app:
        return {"pause_media": pm, "live_typing": lt, "app": {}, "error": ""}
    value = document.get("apps", {}).get(app)
    if value is None:
        return {"pause_media": pm, "live_typing": lt, "app": {}, "error": ""}
    if (parsed := entry(value)) is None:
        return {
            "pause_media": pm,
            "live_typing": lt,
            "app": {},
            "error": f"An [apps] entry in {path} is not valid; it must look like {EXAMPLE}",
        }
    return {"pause_media": pm, "live_typing": lt, "app": parsed, "error": ""}


def _key_of(line):
    """The key a one-line `key = value` defines, or None."""
    try:
        parsed = tomllib.loads(line)
    except tomllib.TOMLDecodeError:
        return None
    return next(iter(parsed)) if len(parsed) == 1 else None


def edit(text, app, new_entry):
    """`text` with app's line under [apps] replaced, added or removed.

    Only that line changes, so the rest of the file stays as written. The
    result must parse to the original document with just that entry changed;
    anything else (an [apps] this cannot edit line by line) is refused.
    """
    try:
        before = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"not valid TOML: {e}") from e
    if not isinstance(before.get("apps", {}), dict):
        raise ConfigError("[apps] must be a table")
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()

    header = re.compile(r"\s*\[\s*apps\s*\]\s*(#.*)?")
    start = next((i for i, line in enumerate(lines) if header.fullmatch(line)), None)
    if start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append("[apps]")
        start = len(lines) - 1
    end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")),
               len(lines))
    section = [line for line in lines[start + 1:end] if _key_of(line) != app]
    if new_entry:
        last_key = max((i for i, line in enumerate(section) if _key_of(line) is not None), default=-1)
        value = json.dumps(new_entry["action"], ensure_ascii=False)
        flag = "true" if new_entry["screenshot"] else "false"
        section.insert(last_key + 1,
                       f"{json.dumps(app, ensure_ascii=False)} = {{ action = {value}, screenshot = {flag} }}")
    result = newline.join(lines[:start + 1] + section + lines[end:]) + newline

    expected = dict(before)
    expected["apps"] = dict(before.get("apps", {}))
    if new_entry:
        expected["apps"][app] = new_entry
    else:
        expected["apps"].pop(app, None)
    try:
        after = tomllib.loads(result)
    except tomllib.TOMLDecodeError:
        after = None
    if after != expected:
        raise ConfigError(f"could not change {app} safely; edit [apps] by hand")
    return result


def _edit_top_level_bool(text, key, value):
    """`text` with its top-level boolean `key` line replaced, or added before
    the first table. Refused, like edit(), unless only that value changes."""
    try:
        before = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"not valid TOML: {e}") from e
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    line = f"{key} = {'true' if value else 'false'}"
    first_table = next((i for i, text_line in enumerate(lines) if text_line.lstrip().startswith("[")), len(lines))
    current = next((i for i in range(first_table) if _key_of(lines[i]) == key), None)
    if current is not None:
        lines[current] = line
    elif first_table < len(lines):
        # Insert directly before the blank line preceding the first table when present.
        insert_at = first_table
        while insert_at > 0 and not lines[insert_at - 1].strip():
            insert_at -= 1
        if insert_at < first_table:
            lines.insert(insert_at, line)
        else:
            lines[first_table:first_table] = [line, ""]
    else:
        lines.append(line)
    result = newline.join(lines) + newline

    try:
        after = tomllib.loads(result)
    except tomllib.TOMLDecodeError:
        after = None
    if after != {**before, key: value}:
        raise ConfigError(f"could not change {key} safely; edit it by hand")
    return result


def edit_pause_media(text, value):
    """`text` with its top-level pause_media line replaced, or added before
    the first table. Refused, like edit(), unless only that value changes."""
    return _edit_top_level_bool(text, "pause_media", value)


def edit_live_typing(text, value):
    """`text` with its top-level live_typing line replaced, or added before
    the first table. Refused, like edit(), unless only that value changes."""
    return _edit_top_level_bool(text, "live_typing", value)


def change(path, edit_text):
    """Applies edit_text to the file, replacing it in one rename."""
    target = os.path.realpath(path)
    parent = os.path.dirname(target) or "."
    os.makedirs(parent, mode=0o700, exist_ok=True)
    # Serialize concurrent writers with an exclusive flock on the parent dir
    # so no extra lock file is left behind in the config directory.
    dir_fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(dir_fd, fcntl.LOCK_EX)
        try:
            with open(target, newline="") as f:
                text = f.read()
        except FileNotFoundError:
            text = ""
        try:
            result = edit_text(text)
        except ConfigError as e:
            raise ConfigError(f"{path}: {e}") from e
        fd, tmp = tempfile.mkstemp(dir=parent, prefix=".dictate.")
        try:
            with os.fdopen(fd, "w", newline="") as f:
                f.write(result)
            os.replace(tmp, target)
        except BaseException:
            os.unlink(tmp)
            raise
    finally:
        os.close(dir_fd)


def map_app(path, app, action, screenshot):
    """Sets or clears one app's entry."""
    new_entry = {"action": action, "screenshot": screenshot} if action else None
    change(path, lambda text: edit(text, app, new_entry))


def _read_app_stdin():
    """Reads one app class from stdin without waiting for EOF."""
    return sys.stdin.readline().rstrip("\r\n")


def main(args):
    usage_map = "Usage: ostt-dictate map (<class>|-|--stdin) [<action> [--screenshot]]"
    if args[:1] == ["map"] and len(args) >= 3:
        app = _read_app_stdin() if args[2] in ("-", "--stdin") else args[2]
        if not app:
            raise ConfigError(usage_map)
        args = ["map", args[1], app, *args[3:]]
    match args:
        case ["apps", path]:
            print(json.dumps(apps(path)))
        case ["lookup", path]:
            # The app comes on stdin, out of sight of other users.
            print(json.dumps(lookup(path, _read_app_stdin())))
        case ["start-info", path]:
            print(json.dumps(start_info(path, _read_app_stdin())))
        case ["map", path, app]:
            map_app(path, app, "", False)
        case ["map", path, app, action] if not action.startswith("-"):
            map_app(path, app, action, False)
        case ["map", path, app, action, "--screenshot"] if not action.startswith("-"):
            map_app(path, app, action, True)
        case ["map", *_]:
            raise ConfigError(usage_map)
        case ["pause-media", path]:
            print(json.dumps(pause_media(load(path)) is not False))
        case ["pause-media", path, ("on" | "off") as value]:
            change(path, lambda text: edit_pause_media(text, value == "on"))
        case ["pause-media", *_]:
            raise ConfigError("Usage: ostt-dictate pause-media [on|off]")
        case ["live-typing", path]:
            print(json.dumps(live_typing(load(path)) is True))
        case ["live-typing", path, ("on" | "off") as value]:
            change(path, lambda text: edit_live_typing(text, value == "on"))
        case ["live-typing", *_]:
            raise ConfigError("Usage: ostt-dictate live-typing [on|off]")
        case _:
            raise ConfigError("Usage: dictate_config.py apps|lookup|map ... (see its docstring)")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (ConfigError, OSError) as e:
        print(e, file=sys.stderr)
        sys.exit(1)
