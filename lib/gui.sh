#!/usr/bin/env bash
# nebula — graphical terminal apps: files, monitor, player, gui (tile launcher), svn (media saver). Built on nebula_core.tui.
# Mouse/touch and keyboard. They run as `python3 -m nebula_gui.<name>` with apps/gui and lib on the path.

gui::run() {   # gui::run <module> [args…]
  command -v python3 >/dev/null 2>&1 || { ui::say_status ERR "python3 is needed:  pkg install python"; return 1; }
  [[ -t 0 && -t 1 ]] || { ui::say_status ERR "$1 needs a real terminal (it is a full-screen app)."; return 1; }
  local mod=$1; shift
  NEBULA_HOME="$NEBULA_HOME" NEBULA_CFG="$NEBULA_CFG" PYTHONPATH="$NEBULA_HOME/apps/gui:$NEBULA_HOME/lib${PYTHONPATH:+:$PYTHONPATH}" \
    python3 -m "nebula_gui.$mod" "$@"
}

cmd::files()   { gui::run files "$@"; }
cmd::monitor() { gui::run monitor "$@"; }
cmd::player()  { gui::run player "$@"; }
cmd::gui()     { gui::run launcher "$@"; }
cmd::svn() {
  command -v python3 >/dev/null 2>&1 || { ui::say_status ERR "python3 is needed:  pkg install python"; return 1; }
  NEBULA_HOME="$NEBULA_HOME" NEBULA_CFG="$NEBULA_CFG" PYTHONPATH="$NEBULA_HOME/apps/gui:$NEBULA_HOME/lib${PYTHONPATH:+:$PYTHONPATH}" \
    python3 -m nebula_gui.svn "$@"
}

cmd::jarvis()   { gui::run jarvis "$@"; }
cmd::agent()    { cmd::jarvis "$@"; }   # alias-of: jarvis
cmd::backdrop() { gui::run backdrop "$@"; }

# GUI first: "gui" (default) or "shell". Choose with `ui gui|shell`, or NEBULA_UI.
gui::mode() { local v=${NEBULA_UI:-}; [[ -z $v && -r $NEBULA_CFG/ui ]] && v=$(<"$NEBULA_CFG/ui"); printf '%s' "${v:-gui}"; }
gui::home() {
  [[ $(gui::mode) == gui && -t 0 && -t 1 ]] && command -v python3 >/dev/null 2>&1 || return 0
  cmd::gui || true
}
cmd::ui() {
  case "${1:-status}" in
    gui|shell) mkdir -p "$NEBULA_CFG"; printf '%s\n' "$1" >"$NEBULA_CFG/ui"; ui::say_status OK "Nebula will open in $1 mode ($( [[ $1 == gui ]] && echo 'home screen first' || echo 'classic prompt'))" ;;
    status|"") ui::say_status INFO "Nebula opens in $(gui::mode) mode.  Change it:  ui gui  |  ui shell" ;;
    *) cmd::help ui ;;
  esac
}
