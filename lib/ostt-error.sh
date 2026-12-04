# shellcheck shell=bash
# Sourced by the bin scripts.

# The error in ostt's stderr ($1): structured JSON errors (`{"error":{...}}`)
# from `--format json`/`--format jsonl`; otherwise from its "Error: " line on,
# without the prefix and the "Caused by:" layout (causes indented by four
# spaces, and numbered when there are several); for invalid arguments, the
# "error: " line; its last line if there is neither; or $2.
ostt_error() {
  local error="" json_err=""
  if command -v jq >/dev/null 2>&1; then
    json_err=$(jq -Rrs '
      ([fromjson? // empty] + (split("\n") | map(fromjson?)))
      | map(select(type == "object" and (.error | type == "object") and (.error.message | type == "string")))
      | last // empty
      | (.error.message) as $msg
      | ((.error.causes // []) | map(select(type == "string" and length > 0))) as $causes
      | if ($msg == "Transcription failed" and ($causes | length) > 0) then
          (["Transcription failed: " + ($causes[0] | split("\n")[0])] + $causes[1:]) | join("\n")
        else
          ([$msg] + $causes) | join("\n")
        end
    ' <<<"$1" 2>/dev/null) || json_err=""
  fi
  if [[ $json_err ]]; then
    error=$json_err
  else
    error=$(sed -n '/^Error: /,$p' <<<"$1" |
      sed -e '1s/^Error: //' -e '/^Caused by:$/d' -e 's/^    \([0-9][0-9]*: \)\{0,1\}//' -e '/^$/d')
  fi
  [[ $error ]] || error=$(sed -n 's/^error: //p' <<<"$1" | head -n1)
  [[ $error ]] || error=$(grep -v '^[[:space:]]*$' <<<"$1" | tail -n1)
  error=${error:-${2:-}}
  (( ${#error} > 400 )) && error="${error:0:400}…"
  printf '%s' "$error"
}

# The specific cause behind a processing failure (from `ostt transcribe
# --process` or `ostt process`): drops a leading "Processing failed..." wrapper
# line if present and, when the next line ends with a colon (e.g.
# "Agent 'claude' failed (exit code 1):"), joins the line after it so the
# actual reason is not truncated off.
ostt_cause() {
  local full causes first second
  full=$(ostt_error "$1")
  causes=$full
  if [[ $full == Processing\ failed*$'\n'* ]]; then
    causes=$(sed 1d <<<"$full")
  fi
  if [[ $causes ]]; then
    first=${causes%%$'\n'*}
    if [[ $first == *: && $causes == *$'\n'* ]]; then
      second=${causes#*$'\n'}
      second=${second%%$'\n'*}
      printf '%s %s' "$first" "$second"
    else
      printf '%s' "$first"
    fi
  else
    printf '%s' "${2:-}"
  fi
}

# Runs a command and prints its output, or, if it fails, its error output
# instead, with its exit status. Keeping the two apart keeps a warning on
# stderr out of JSON on stdout.
stdout_or_stderr() (
  local errors="" output status
  trap '[[ $errors ]] && rm -f "$errors"' EXIT
  trap '[[ $errors ]] && rm -f "$errors"; exit 130' INT
  trap '[[ $errors ]] && rm -f "$errors"; exit 143' TERM
  errors=$(mktemp) || return 1
  output=$("$@" 2>"$errors")
  status=$?
  if (( status == 0 )); then printf '%s\n' "$output"; else cat "$errors"; fi
  return "$status"
)
