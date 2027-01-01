# shellcheck shell=bash
# Sourced by ostt-dictate and the setup: where the plugin keeps its own files.
# OSTT's folders are OSTT's; what the plugin needs there goes through `ostt`.

plugin_config_dir="${XDG_CONFIG_HOME:-$HOME/.config}/ostt-dictate"
plugin_config="$plugin_config_dir/dictate.toml"
# Recordings of dictations that failed. Screenshots never leave the runtime folder.
# shellcheck disable=SC2034 # Used by ostt-dictate.
failed_dir="${XDG_STATE_HOME:-$HOME/.local/state}/ostt-dictate/failed"

# Moves dictate.toml from OSTT's config folder, where it was until 0.3.3. If
# it cannot be moved, it is used where it is.
move_plugin_config() {
  local old="${plugin_config_dir%/*}/ostt/dictate.toml"
  [[ -e $old && ! -e $plugin_config && ! -L $plugin_config ]] || return 0
  mkdir -p "$plugin_config_dir" 2>/dev/null || true
  if [[ -L ${old%/*} ]]; then
    # The folder is the user's own, such as dotfiles: leave the file there.
    ln -s "$(realpath "$old")" "$plugin_config" 2>/dev/null || true
  elif [[ -L $old ]]; then
    # A link may be relative to the folder it is in.
    if ln -s "$(realpath "$old")" "$plugin_config" 2>/dev/null; then
      rm -f "$old"
    fi
  else
    mv -n "$old" "$plugin_config" 2>/dev/null || true
  fi
  [[ -e $plugin_config ]] || plugin_config=$old
}
