# shellcheck shell=bash
# Sourced by the setup, the update and ostt-dictate: the one place that says
# which OSTT the plugin needs.

# The oldest OSTT dictation fully works with: 0.0.36 adds `ostt paste` and
# `ostt model current`, which dictation and the setup rely on, 0.0.37
# `ostt process -`, so processing gets exactly the dictated text, 0.0.38
# streaming transcription (`ostt transcribe - --stream`), and 0.0.41
# `ostt transcribe --save-recording`, which keeps the audio for `ostt retry`,
# and `ostt process add`, with which the setup adds its actions.
# shellcheck disable=SC2034 # Used by the scripts that source this file.
ostt_min_version=0.0.41

# Prints the installed OSTT's version without the build suffix, e.g. 0.0.35
# for 0.0.35-vulkan, or fails if there is no OSTT or no version.
ostt_version() {
  local version
  version=$(ostt --version 2>/dev/null) || return 1
  version=${version#ostt }
  version=${version%%-*}
  [[ $version =~ ^[0-9]+(\.[0-9]+)*$ ]] || return 1
  printf '%s\n' "$version"
}

# True if the installed OSTT is version $1 or later.
ostt_at_least() {
  local version
  version=$(ostt_version) || return 1
  [[ $(printf '%s\n' "$1" "$version" | LC_ALL=C sort -V | head -n 1) == "$1" ]]
}
