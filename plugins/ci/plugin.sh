#!/usr/bin/env bash
# nebula plugin — GitHub Actions at a glance: status, why a run failed, re-run, watch
_plugin_ci_dir="$NEBULA_PLUGIN_DIR"

cmd::ci() {
  command -v python3 >/dev/null 2>&1 || { ui::say_status ERR "python3 is needed:  pkg install python"; return 1; }
  NEBULA_HOME="$NEBULA_HOME" NEBULA_CFG="$NEBULA_CFG" PYTHONPATH="$NEBULA_HOME/lib:$_plugin_ci_dir${PYTHONPATH:+:$PYTHONPATH}" python3 "$_plugin_ci_dir/ci.py" "$@"
}
