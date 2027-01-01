# OSTT Dictation for Omarchy

![OSTT Dictation: the bar card choosing an action per app (plain transcription, Text cleanup or Ghostwriter), with the screenshot and media pause switches, above the recording pill](preview.png)

Make [OSTT](https://ostt.ai) the dictation tool behind Omarchy's own dictation
keys. Hold Right Alt or F9 and speak; OSTT transcribes on your own machine, or
with a cloud model if you prefer, and pastes the text into the app you are
typing in. No terminal opens.

In the apps you choose, dictation also takes instructions. Say "reply saying I
can't make it" in Slack, and **Ghostwriter**, running on the AI agent you
already use, reads the window and writes the reply.

📖 **[Documentation](https://ostt.ai/guide/platforms/omarchy-dictation)** ·
[Overview](https://ostt.ai/omarchy) · [OSTT](https://github.com/kristoferlund/ostt)

## Features

- Works with Omarchy's dictation keys, and is listed in **Setup > Defaults > Dictation**
- Local transcription with Parakeet, Whisper, Moonshine, or Voxtral, with GPU support, or any cloud model OSTT supports
- Live streaming dictation when a streaming local model is selected: types committed words into the focused window as you speak, or streams silently in the background to paste with near-zero wait when you stop
- A recording popup with a live level meter, and cancel and finish buttons
- A bar widget that shows when OSTT is recording or transcribing
- Context-aware dictation per app: a processing action, and optionally a screenshot of the window
- Ghostwriter and Text cleanup actions, running on Claude Code, Codex, OpenCode or another agent CLI, with its tools switched off
- Falls back to your words as heard when the agent fails, so nothing is lost

## Requirements

- Omarchy 4.5 or later
- OSTT 0.0.41 or later; the setup installs or updates OSTT if needed
- For context-aware dictation, an agent CLI you are signed in to that reads the prompt from stdin, so other users on the computer cannot see your words: Claude Code, Codex, OpenCode, Gemini CLI and others, but not GitHub Copilot. `ostt agent list` shows them

## Install

```bash
omarchy plugin add https://github.com/kristoferlund/ostt-omarchy-dictate.git --enable
```

Then click the microphone that appears in the bar. It opens the setup in a
terminal, which:

- installs OSTT if it is missing, with `ffmpeg`, `python`, `wtype` and `grim`.
  It picks the build for your hardware: `ostt-cuda-bin` when Arch's `cuda` 13
  is installed and the NVIDIA GPU supports it, `ostt-vulkan-bin` where Vulkan
  works, and `ostt-bin` otherwise;
- asks for a transcription model if none is selected, and for a local model
  offers to keep it loaded so dictation starts instantly;
- offers context-aware dictation;
- makes OSTT Omarchy's dictation backend.

Afterwards OSTT is listed in Setup > Defaults > Dictation. Selecting it there
runs the setup again, to finish one you stopped or to change your answers.
Running `~/.config/omarchy/plugins/io.github.kristoferlund.ostt-dictate/install`
does the same.

## Use

| Key | Action |
| --- | --- |
| Right Alt or F9 (hold) | Record while held, paste on release |
| Super + Ctrl + X | Start, or stop and paste |
| Super + Ctrl + Alt + X | Cancel without pasting |

OSTT records from the default input device; pick it in Omarchy's audio
settings.

While you dictate, a pill at the bottom of the screen shows a live level meter
between two buttons: ✕ cancels the recording, and ✓ stops it and transcribes.
During transcription the meter becomes a moving wave and the ✓ a spinner; the
pill fades out once the text is pasted. It takes its colors from your theme,
and never takes keyboard focus, so the text lands in the app you were typing
in.

Music and videos that are playing pause while you record, and play on when
you stop or cancel; players you had paused stay paused. Turn this off with the
switch at the bottom of the widget's app list, or with `pause_media = false` at
the top of `~/.config/ostt-dictate/dictate.toml`. It works with players that support
MPRIS, which most do.

When a streaming local model is selected in `ostt model`, OSTT streams audio
live as you speak. By default your words are pasted once you stop. Turn on
**Type while speaking** in the widget's right-click menu, or set
`live_typing = true` in `~/.config/ostt-dictate/dictate.toml`, to have words typed
into the window you started in as you speak, via `wtype -`. Typing goes one
word at a time, and the plugin checks before each word that this window still
has focus. If you switch to another window while speaking, typing pauses, and
it catches up when you return. If you finish in a different window, the full
transcript goes to the clipboard instead. If `wtype` fails, the plugin falls
back to `ostt paste`.

Type while speaking is off by default because a virtual keyboard types into
whichever window has focus: if you switch windows in the moment a word is
being typed, that word can land in the other window.
Apps with a processing action always stream silently in the background so your
words are processed before pasting.

If the model turns out not to stream, your words are transcribed when you stop.
If streaming fails while you speak, the recording stops and a notification says
so.

A failed transcription keeps the recording in
`~/.local/state/ostt-dictate/failed`, readable only by you, and the
notification tells you how to retry it. So does one in which no words were
heard. Recordings older than a week are deleted at the next dictation. A screenshot that goes with it is kept
only until the next dictation, and never on disk. If only the processing action fails, OSTT pastes your words as
heard and the notification says why.

## Context-Aware Dictation

In apps you choose, dictation sends your words to a processing action, and if
you allow it, a screenshot of the window too. Every other app keeps plain
transcription. No screenshot is taken unless you turn it on for that app.

The setup offers it, and adds two processing actions to
`~/.config/ostt/ostt.toml` using the agent and model you pick. Edit their
prompts there:

- **Ghostwriter** (`ghostwriter`) tidies up your words and carries out spoken
  instructions such as "finish this sentence as a haiku" or "reply saying I
  can't make it". With the screenshot on, it also matches names, terms and
  tone on screen.
- **Text cleanup** (`clean`) only fixes misheard words, punctuation and filler.

If you already have an action with one of those ids, the setup uses it as it
is. The actions run the agent with a 60-second limit (`timeout_secs`), and name
its program by the path the setup found (`tool_binary`), so dictation finds it
whatever PATH the desktop session has. If the agent later moves (an upgrade
into a new version folder, say) and dictation says its program is not found,
correct or remove `tool_binary` in those actions.

### Choose the Apps

Right-click the microphone in the bar. The card lists the apps on the visible
workspaces, and any already set up, with their current settings. Click a row,
or move to it with the arrow keys and press Enter, to expand it and choose one
of your processing actions, and whether to send a screenshot. The choice
applies to every window of that app.

It is saved in `~/.config/ostt-dictate/dictate.toml` by Hyprland window class, which
you can also edit by hand (`screenshot` defaults to `false`):

```toml
[apps]
"Slack" = { action = "ghostwriter", screenshot = true }
"thunderbird" = { action = "my-own-action" }
```

Any processing action works, including your own. A bash action gets the
screenshot's path in `$OSTT_ATTACHMENT`.

### Agents and Screenshots

The setup offers the agents OSTT knows how to run with their tools switched
off, so text on screen can't make them run commands or touch files, and that
read your words from stdin, where other users on the computer can't see them:
every built-in agent but GitHub Copilot. [Agents](https://ostt.ai/reference/agents)
describes how each one runs. An action on an agent that takes the prompt as an
argument is never run, even one written by hand: apps set to it are dictated
without it, with a notification. The card
offers the screenshot only for actions that can use it, and an app set by hand
to send one to an action that cannot is dictated without it, with a
notification. If something is wrong with an app's entry, or the screenshot
fails, that dictation falls back to plain transcription and a notification
says why.

The agent takes a few seconds, and the text is pasted into whichever window is
focused when it finishes. Super + Ctrl + Alt + X cancels a dictation that is
taking too long.

The screenshot is a capture of the window's area of the screen, so anything on
top of it, such as a notification, is included. It is kept in
`$XDG_RUNTIME_DIR/ostt-dictate` (readable only by you) until the dictation
finishes, and after a failure until the next dictation, so the retry command in
the notification works.

## Retry and replay

OSTT keeps the audio of your dictations, streaming or not, with its own
recordings (`ostt transcribe --save-recording`, OSTT 0.0.41 or later). The ten
most recent recordings are kept, readable only by you. Use `ostt retry` or
`ostt replay` for the latest recording, or append an index such as
`ostt retry 2` for an earlier one.

Audio is kept even if transcription fails. Cancelling while recording discards
that recording; cancelling transcription after stopping keeps it for retry.
Transcription text continues to appear in `ostt history`.

## Bar Widget

| State | Icon |
| --- | --- |
| Not set up | Microphone; click it to run the setup |
| Idle | Dimmed microphone |
| Recording | Microphone in the bar's alert color |
| Transcribing | Hourglass |
| Failed | Crossed-out microphone for 15 seconds; the tooltip has the error |

Left-click starts dictation, or stops it and pastes into the focused app.
Right-click cancels a recording or a pending transcription; otherwise it opens
the list of apps with their processing action and screenshot setting, and the
switch for pausing media while recording.

| Setting | Default | Meaning |
| --- | --- | --- |
| `hideWhenIdle` | `false` | Show the widget only while recording, transcribing, or right after an error |

## Update

When a new version is available, a dot appears on the microphone in the bar.
Right-click it and choose **Update**. A terminal shows what is new, and asks
before it updates the plugin. It then links any new scripts, offers to update
OSTT when a newer release is out, and restarts the shell, so the new
widget and popup are loaded. The plugin checks for a new version a
minute after the shell starts, then every six hours.

Version 0.1.3 and earlier have no update check. To update from those once,
run `omarchy plugin update io.github.kristoferlund.ostt-dictate`, then
`omarchy restart shell`. Later updates show up on the microphone.

To update from a terminal instead:

```bash
~/.config/omarchy/plugins/io.github.kristoferlund.ostt-dictate/update
```

`omarchy plugin update` alone updates the files but neither links new scripts
nor restarts the shell, so the old widget and popup stay loaded until you run
`omarchy restart shell`.

OSTT itself is a package, and updates with `omarchy update`. The setup
(**Setup > Defaults > Dictation > OSTT**) and plugin updates also offer a
newer OSTT release from the AUR when there is one, so you get its newest
models and fixes; you can skip it. If your OSTT is older than the plugin
needs, dictation tells you once and keeps working: recording first and
transcribing when you stop.

## Remove

```bash
~/.config/omarchy/plugins/io.github.kristoferlund.ostt-dictate/uninstall
omarchy plugin remove io.github.kristoferlund.ostt-dictate
```

`uninstall` switches dictation away from OSTT and removes the scripts. OSTT
itself stays installed (remove it with `omarchy pkg remove ostt-bin`, or the
package you have), and so do `~/.config/ostt-dictate/dictate.toml`, recordings of
failed dictations in `~/.local/state/ostt-dictate`, and the `ghostwriter` and
`clean` actions in `ostt.toml`.

## Command Line

`ostt-dictate` is the recorder behind the keys, the popup and the widget:

```
ostt-dictate start | stop | toggle | cancel
ostt-dictate status [--json] [--follow]
ostt-dictate levels
ostt-dictate apps
ostt-dictate map <class> [<action> [--screenshot]]
ostt-dictate pause-media [on|off]
ostt-dictate live-typing [on|off]
```

Each command returns at once; recording and transcription run in the
background. `status --json --follow` prints a line such as
`{"state":"recording"}` whenever the state changes. The states are `idle`,
`recording`, `transcribing`, `processing` and `error`. `levels` follows the input level as
ffmpeg's `RMS_level` lines in dBFS, for the popup's meter. `apps` prints, as
JSON, OSTT's processing actions, the apps on the visible workspaces or in
`dictate.toml` with their settings, `pauseMedia` and `liveTyping`, for the card; `map` sets or clears one
app's action and screenshot, changing only that line of `dictate.toml`.
`pause-media` shows or sets whether recording pauses media players; `live-typing`
shows or sets whether streaming models type committed words live as you speak.

## How It Fits Together

| Part | What it does |
| --- | --- |
| `bin/ostt-dictate` | Records from the default microphone without a terminal, streams PCM into `ostt transcribe - --stream --format jsonl` for streaming models (or records WAV for batch models), and delivers text via `wtype -` / `ostt paste` |
| `bin/omarchy-*-dictation-ostt` | The Omarchy dictation backend: run `ostt-dictate` from Omarchy's keys, set it up, and remove it |
| `Popup.qml`, `Pill.qml` | The recording popup |
| `Widget.qml` | The bar widget and the per-app card |
| `lib/` | `dictate.toml` handling (`dictate_config.py`), streaming JSONL consumer & live typing (`stream_worker.py`), where the plugin keeps its files (`paths.sh`), and OSTT error messages (`ostt-error.sh`) |
| `i18n/` | The widget's and card's text in English, Simplified Chinese, Mexican Spanish, Brazilian Portuguese, German and Russian; other languages fall back to English |
| `actions/` | The processing actions the setup adds to OSTT |
| `install`, `uninstall` | Link the scripts into `~/.local/bin` and list OSTT in Omarchy's dictation menu, or undo that |

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the
development setup, the checks to run before a pull request, and guidelines,
and [CHANGELOG.md](CHANGELOG.md) for release history. Report security issues
privately as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
