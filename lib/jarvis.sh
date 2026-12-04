#!/usr/bin/env bash
# nebula — jarvis (voice agent with an animated face) and svn (save media from links). Python apps in apps/gui/nebula_gui.

gui::run() {   # gui::run <module> [args…]
  command -v python3 >/dev/null 2>&1 || { ui::say_status ERR "python3 is needed:  pkg install python"; return 1; }
  local mod=$1; shift
  NEBULA_HOME="$NEBULA_HOME" NEBULA_CFG="$NEBULA_CFG" PYTHONPATH="$NEBULA_HOME/apps/gui:$NEBULA_HOME/lib${PYTHONPATH:+:$PYTHONPATH}" \
    python3 -m "nebula_gui.$mod" "$@"
}

cmd::jarvis() { gui::run jarvis "$@"; }
cmd::agent()  { cmd::jarvis "$@"; }   # alias-of: jarvis
cmd::svn()    { gui::run svn "$@"; }
