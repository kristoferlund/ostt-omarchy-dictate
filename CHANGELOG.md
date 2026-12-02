# Changelog

All notable changes to OSTT Dictation for Omarchy are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html). The version in `manifest.json` matches the latest release.

## [Unreleased]

### Added

- Focus-safe pasting: dictation captures the focused Hyprland window at start and verifies it right before pasting via `ostt paste`. OSTT 0.0.34/0.0.35, which have no `ostt paste`, keep the single `ostt transcribe --paste` call, so their paste settings still apply. If focus changed during transcription or AI processing, the text is copied to the clipboard without overwriting it and a notification tells you.
- Distinct `"processing"` phase across `ostt-dictate status`, the bar widget, and the recording popup (accented spinner and wave), plus a subtle action/screenshot badge on the recording pill when context-aware dictation is active.
- The bar widget tells you when a new version of the plugin is available: a dot on the microphone, and an Update button when you right-click it. Updating shows what is new, updates the plugin, links any new scripts and restarts the shell, so the new version is fully loaded.
- The setup offers three local speech models inline (Parakeet Ultra, recommended; Whisper Small; Whisper Base), downloads the chosen one with a progress line, and offers to try again if the download fails. It no longer opens the full `ostt model` picker, whose screen hid the setup's instructions. Other models, local or cloud, can be chosen later with `ostt model`.
- The setup ends with a framed summary and OSTT's logo: dictation keys, the cancel key, where to choose context-aware apps, and how to change the model.
- End-to-end integration tests for `ostt-dictate` and expanded CI lints (`luac -p`, `actions/*.toml` template validation, `manifest.json`/`CHANGELOG.md` version check, and `qmllint` syntax verification).

### Changed

- The setup's output is clearer: headings, commands and paths in the theme's accent color, a check mark for each finished step, the answers to its questions shown, and package installs behind a spinner with one password prompt (the full output goes to a log, whose end is shown if the install fails).
- The setup requires OSTT 0.0.37, which brings `ostt paste`, `ostt model current` and `ostt process -`, and offers to update older versions.
- `ostt-dictate status --follow` now uses `inotifywait` with pure-bash process checks and a pure-bash fallback instead of polling forks, eliminating idle and recording fork storms.
- Reduced `ostt-dictate start` latency by combining `dictate_config.py` startup reads, collapsing redundant `jq` invocations, and summoning the popup before pausing media players.

### Fixed

- Processing a dictation (context-aware dictation) works on exactly the text just dictated: with OSTT 0.0.37 the transcript goes to `ostt process` on stdin. Before, OSTT processed its newest history entry, which could be a different transcription saved in between.

- The setup removes OSTT files that no package owns (such as zsh completions from `sudo ostt completions install`), which made the package install fail with "exists in filesystem".
- A setup that failed halfway no longer counts as done: the bar widget treats setup as finished only once OSTT is the selected dictation, and checks again when a click would start a dictation.
- The status watcher exits when the plugin is uninstalled, and its `inotifywait` no longer outlives it, which left orphaned processes after each shell restart.
- The setup restarts the OSTT daemon only for local models, and no longer prints systemd's output.
- Setup and dictation start now verify that `ostt model current` returns a valid `provider/model` instead of only checking its exit code, preventing fresh setups and recordings from proceeding without a model selected.
- App classes, window metadata, and OSTT errors are kept out of `/proc/<pid>/cmdline` in `ostt-dictate apps` and `ostt-dictate map`, and concurrent writes to `dictate.toml` are serialized with `flock`.
- The focused window is re-verified immediately before taking a screenshot (and captured before pausing media), preventing a window switch from capturing an unintended app.
- Fixed `ostt-dictate` lifecycle edge cases: empty `hyprctl monitors` output in `apps`, bounded PGID teardown on `cancel`, worker PID handoff races and lock FD leaks on `stop`, truncated exit-3 processing failure notifications, accidental short key taps (`< 0.2s`), and error state reporting on startup failures.
- Installer and uninstall safety: `shortcuts.lua` is copied instead of symlinked, `cuda_fits` requires CUDA 13 specifically, `ostt_current` validates numeric versions, conflicting OSTT packages are replaced atomically, temporary `ostt.toml` copies and `ostt-error.sh` temp files are cleaned up via traps, `omarchy-menu.jsonc` uses `XDG_CONFIG_HOME` and atomic replacement, and `uninstall` cleans up the runtime directory.
- Actions running on `prompt_in_args` agents (such as GitHub Copilot) are now marked unavailable with a clear reason in `ostt-dictate apps` and the bar widget card instead of being selectable.
- Fixed the recording popup staying stuck on screen if its status process exits unexpectedly, and reset stale bars/phase when restarting dictation during the popup fade-out.
- Fixed bar widget state bugs: gated the status follower on setup completion without duplicate 5-second timers, resolved the `mapProc` stderr/exit race and spawn-failure handling, skipped disabled options during keyboard navigation, guarded `root.bar` null references, and elided multi-line errors in the card header while keeping the full error in the tooltip.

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

[0.1.3]: https://github.com/kristoferlund/ostt-omarchy-dictate/releases/tag/v0.1.3
[0.1.2]: https://github.com/kristoferlund/ostt-omarchy-dictate/releases/tag/v0.1.2
[0.1.1]: https://github.com/kristoferlund/ostt-omarchy-dictate/releases/tag/v0.1.1
[0.1.0]: https://github.com/kristoferlund/ostt-omarchy-dictate/releases/tag/v0.1.0
