#!/usr/bin/env bash
# nebula plugin — tag and publish a GitHub release with notes from your commits
_plugin_release_dir="$NEBULA_PLUGIN_DIR"

cmd::release() {
  command -v python3 >/dev/null 2>&1 || { ui::say_status ERR "python3 is needed:  pkg install python"; return 1; }
  NEBULA_HOME="$NEBULA_HOME" NEBULA_CFG="$NEBULA_CFG" PYTHONPATH="$NEBULA_HOME/lib:$_plugin_release_dir${PYTHONPATH:+:$PYTHONPATH}" python3 "$_plugin_release_dir/release.py" "$@"
}
