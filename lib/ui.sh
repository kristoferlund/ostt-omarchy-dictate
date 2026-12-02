# shellcheck shell=bash
# Sourced by the setup and the update: how they talk to the user.

confirm() {
  gum confirm --affirmative "$(omarchy-i18n common.yes)" --negative "$(omarchy-i18n common.no)" "$1"
}

# Omarchy exports the theme's gum colors (the floating terminal does this, and
# sourcing it again keeps them current after a theme switch). The theme's
# accent marks what should stand out, so the setup matches the desktop.
# shellcheck disable=SC1091
source omarchy-restart-gum 2>/dev/null || true

# Prints the escape sequence for a #rrggbb foreground color.
hex_color() {
  local h=${1#\#}
  [[ $h =~ ^[0-9a-fA-F]{6}$ ]] || return 1
  printf '\033[38;2;%d;%d;%dm' "0x${h:0:2}" "0x${h:2:2}" "0x${h:4:2}"
}

# The scripts that source this use the colors directly.
# shellcheck disable=SC2034
bold="" accent="" muted="" green="" red="" reset=""
if [[ -t 1 ]]; then
  bold=$'\033[1m'
  reset=$'\033[0m'
  green=$'\033[32m'
  red=$'\033[31m'
  accent=$(hex_color "${GUM_CONFIRM_PROMPT_FOREGROUND:-}") || accent=$'\033[33m'
  muted=$(hex_color "${GUM_INPUT_PLACEHOLDER_FOREGROUND:-}") || muted=$'\033[2m'
fi

# Prints a paragraph wrapped at word boundaries, at most 80 columns wide.
# **text** is printed bold, and {{text}} (commands, files, menu paths) bold in
# the theme's accent color. Spaces inside either are kept from wrapping.
say() {
  local cols
  # At most say_width (80 unless set) columns, e.g. less for indented text.
  local max=${say_width:-80}
  cols=$(tput cols 2>/dev/null) || cols=80
  (( cols > max )) && cols=$max
  awk '{
    out = ""; inside = 0
    for (i = 1; i <= length($0); i++) {
      two = substr($0, i, 2)
      if (two == "**" || two == "{{" || two == "}}") {
        inside = (two == "}}") ? 0 : (two == "**" ? !inside : 1)
        out = out two; i++; continue
      }
      c = substr($0, i, 1)
      out = out ((c == " " && inside) ? "\001" : c)
    }
    print out
  }' <<<"$1" | fold -s -w "$cols" | tr '\001' ' ' |
    sed -e "s/{{\([^}]*\)}}/${accent}${bold}\1${reset}/g" \
      -e "s/\*\*\([^*]*\)\*\*/${bold}\1${reset}/g"
}

# Starts a step of the setup: a blank line, then its explanation.
step() {
  echo
  say "$1"
}

# Starts a part of the setup with a heading in the theme's accent color.
section() {
  echo
  printf '%s%s%s%s\n' "$accent" "$bold" "$1" "$reset"
}

# A finished step, with a green check mark.
ok() {
  printf '%s✓%s ' "$green" "$reset"
  say "$1"
}

# A failed step, with a red cross.
failed() {
  printf '%s✗%s ' "$red" "$reset"
  say "$1"
}
