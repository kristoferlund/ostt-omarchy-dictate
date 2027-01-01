# Changelog

All notable changes to OSTT Dictation for Omarchy are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html). The version in `manifest.json` matches the latest release.

## [Unreleased]

### Changed

- OSTT now keeps the audio of your dictations itself (`ostt transcribe --save-recording`), so the plugin no longer writes to OSTT's recordings. This needs OSTT 0.0.41. With an older OSTT, dictation works, but `ostt retry` and `ostt replay` do not find new dictations.
- When a streaming dictation fails, the notification now tells you how to retry it, as it does for other dictations.
- The recording of a failed dictation is kept for a week in `~/.local/state/ostt-dictate/failed`, not only until the next dictation.
- `dictate.toml` moved from OSTT's folder to `~/.config/ostt-dictate/dictate.toml`. Yours is moved for you.
- The setup adds its processing actions with `ostt process add` instead of editing `ostt.toml` itself. This needs OSTT 0.0.41.
- When no words come back, a notification says so and the recording is kept, instead of nothing happening.
- If the model turns out not to stream, your words are transcribed when you stop, instead of dictation failing.

### Fixed

- Cancelling a streaming dictation while recording no longer leaves its text in `ostt history`.
- The retry command in a notification no longer picks up the recording or screenshot of a later dictation.
- An accidental tap of the dictation key is now also ignored with a streaming model.

## [0.3.3] - 2026-12-09

### Fixed

- Batch and streaming dictations now save audio in OSTT's shared recording archive, so `ostt retry` and `ostt replay` use recent dictations instead of old CLI recordings. The archive follows OSTT's XDG location, private permissions, UTC filenames and ten-recording retention. Audio survives transcription failures; cancelling while recording still discards it.

## [0.3.2] - 2026-12-08

### Changed

- The setup and plugin updates offer a newer OSTT release from the AUR when one is out, even if your OSTT is new enough for dictation, so new models (such as Cohere Transcribe in OSTT 0.0.40) and fixes reach you. You can skip it. Before, they updated OSTT only when it was older than the plugin needs.

## [0.3.1] - 2026-12-08

### Changed

- **Type while speaking** is now off by default, and stays off if `dictate.toml` cannot be read. A virtual keyboard types into whichever window has focus, so typing live is something you turn on. If you turned it on before, it stays on. Turn it on in the bar card, or set `live_typing = true` in `dictate.toml`.
- Type while speaking types one word at a time and checks before each word that the window you started in still has focus. Before, it checked once per chunk of words.

### Fixed

- Updating the plugin now also offers to update OSTT when the new version needs a newer one. Before, the update named the OSTT it required but left the older OSTT in place.
- When your OSTT is older than the plugin needs, dictation tells you once, with how to update it. This also covers updates from 0.3.0 and earlier, which do not offer the OSTT update yet.

## [0.3.0] - 2026-12-07

### Added

- Streaming dictation support for streaming-capable local OSTT models (`ostt transcribe - --stream --format jsonl`). Audio pipes straight from `ffmpeg` into OSTT while you speak so transcription finishes with near-zero delay when you stop.
- **Type while speaking** switch in the bar card (`live_typing` in `dictate.toml`, on by default): types committed words directly into the focused window over `wtype -` stdin (keeping words out of process arguments), with per-chunk window focus checks, clipboard fallback on window switch, and `ostt paste` fallback if `wtype` fails. Turn it off to stream silently and paste once you stop. Apps with a processing action always stream silently in the background before processing and pasting.

### Changed

- Requires OSTT 0.0.38, which adds streaming transcription. The setup offers to update an older OSTT. With an older OSTT, dictation keeps working, recording first and transcribing when you stop.
- Dictation pastes or types only when it can confirm that the window you started in is still focused. When it cannot, the text goes to the clipboard and a notification tells you. This includes older OSTT versions without `ostt paste`.
- While you dictate with **Type while speaking**, switching to another window pauses typing. Returning catches up the missing words. If dictation ends while another window is focused, the full text goes to the clipboard.

### Security

- Notifications no longer show window class names, URLs, or error output from agents and commands, which can carry private details.
- Temporary transcript and log files are removed when dictation is cancelled or starts again.
- A screenshot for a processing action is taken only when the starting window is confirmed.
- Self-update checks that the update is a fast-forward of the installed version and validates the commit it records.

## [0.2.0] - 2026-12-02

### Added

- A simpler setup. It installs or updates OSTT, then offers three local speech models (Parakeet Ultra, recommended; Whisper Small; Whisper Base) and downloads the one you choose, showing its progress. You can switch to any other model, local or cloud, with `ostt model`. The setup ends with a summary of the keys.
- Updates from the bar. A dot on the microphone means a new version is available: right-click it and choose Update. You see what is new, and the shell restarts so the new version is fully loaded.
- Dictation pastes only into the window you started in. If you switch windows while it transcribes or processes, the text goes to the clipboard instead, and a notification tells you.
- The popup and the bar show when an AI action is processing your words, and the popup shows which action is used and whether a screenshot goes with it.

### Changed

- Requires OSTT 0.0.37. The setup offers to install or update it.
- The setup is calmer: packages install behind a spinner with one password prompt, and it shows only what needs your attention. If an install fails, it shows the end of the log and where the full log is.
- Dictation starts faster, and the bar widget no longer starts processes while nothing is happening.

### Fixed

- Processing works on exactly the text you just dictated, even if another transcription is saved in the meantime.
- The setup no longer fails when an old OSTT completion file is in the way ("exists in filesystem").
- A setup that stopped halfway no longer counts as done: clicking the microphone opens it again.
- Very short taps of the dictation key are ignored.
- The recording popup no longer gets stuck on screen, and the bar no longer shows an old state after the plugin is updated or removed.
- A screenshot is taken only of the window you dictate into, even if you switch windows as dictation starts.
- Actions on an agent that gets your words as command-line arguments, which other users on the computer can read, are shown as unavailable instead of being offered.
- App names, window details and errors are kept out of command-line arguments other users can read, and the setup and uninstall handle their files more safely.

## [0.1.3] - 2026-10-30

### Changed

- Requires OSTT 0.0.34, which makes everything it saves readable only by you from the moment it starts, including custom model URLs, which can be signed download links.

### Fixed

- The recording, screenshot and other files dictation keeps while it works, `dictate.toml`, and the `ostt.toml` the setup writes are readable only by you, whatever your umask.
- Notifications show only the first line of an error from OSTT. They reach `notify-send` as command-line arguments, which other users can read, and a config error quotes the line it is on below that, which can hold an API key.
- The app you dictate into is no longer passed in command-line arguments when dictation looks up its settings.

## [0.1.2] - 2026-10-29

### Changed

- The notification for an OSTT too old for context-aware dictation says how to update it.

## [0.1.1] - 2026-10-29

### Changed

- Requires OSTT 0.0.33, which keeps your dictation history, recordings, logs and API keys readable only by you. The setup offers to update an older OSTT.

### Fixed

- An action with no agent of its own that runs on GitHub Copilot through OSTT's `default_tool` is no longer run, as Copilot gets your words as a command-line argument.
- Without `XDG_RUNTIME_DIR`, dictation keeps the recording and screenshot in a folder under `/tmp` only if it is yours and not a link, so another user cannot read or swap it.
- Opening the widget's card no longer passes the titles of your windows in command-line arguments, where other users could read them.

## [0.1.0] - 2026-10-28

Initial release.

### Added

- OSTT as an Omarchy 4.5 dictation backend, listed in Setup > Defaults > Dictation and driven by Omarchy's dictation keys: hold Right Alt or F9, toggle with Super + Ctrl + X, cancel with Super + Ctrl + Alt + X.
- A setup, from the bar or the dictation menu, that installs OSTT from the AUR with the build for your hardware (CUDA, Vulkan or CPU), asks for a transcription model, offers to keep a local model loaded, and offers context-aware dictation. An OSTT older than 0.0.32 can be replaced by the AUR package, whether it came from another OSTT package, OSTT's install script, or both.
- A recording popup with a live level meter, and cancel and finish buttons, in the theme's colors. It never takes keyboard focus.
- Media players that are playing pause while you record and resume afterwards, with a switch in the widget's card to turn it off.
- A bar widget that shows whether OSTT is recording or transcribing, with a card for choosing each app's processing action and whether it gets a screenshot of the window.
- The widget and card follow the language picked under Setup > Language, in English, Simplified Chinese, Spanish, Brazilian Portuguese, German and Russian.
- Ghostwriter and Text cleanup processing actions, added to OSTT with the agent and model you choose.
- Actions on an agent that takes the prompt as a command-line argument, such as GitHub Copilot, are never run, since other users on the computer could read your words there. Apps set to one are dictated without it, with a notification.
- `ostt-dictate`, the recorder behind the keys, popup and widget, with `status --json --follow` for other tools.

[0.3.3]: https://github.com/kristoferlund/ostt-omarchy-dictate/releases/tag/v0.3.3
[0.3.2]: https://github.com/kristoferlund/ostt-omarchy-dictate/releases/tag/v0.3.2
[0.3.1]: https://github.com/kristoferlund/ostt-omarchy-dictate/releases/tag/v0.3.1
[0.3.0]: https://github.com/kristoferlund/ostt-omarchy-dictate/releases/tag/v0.3.0
[0.2.0]: https://github.com/kristoferlund/ostt-omarchy-dictate/releases/tag/v0.2.0
[0.1.3]: https://github.com/kristoferlund/ostt-omarchy-dictate/releases/tag/v0.1.3
[0.1.2]: https://github.com/kristoferlund/ostt-omarchy-dictate/releases/tag/v0.1.2
[0.1.1]: https://github.com/kristoferlund/ostt-omarchy-dictate/releases/tag/v0.1.1
[0.1.0]: https://github.com/kristoferlund/ostt-omarchy-dictate/releases/tag/v0.1.0
