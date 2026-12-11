#!/usr/bin/env bash
# nebula plugin — open a pull request with an AI-written title and description
_plugin_pr_dir="$NEBULA_PLUGIN_DIR"

cmd::pr() {
  command -v python3 >/dev/null 2>&1 || { ui::say_status ERR "python3 is needed:  pkg install python"; return 1; }
  NEBULA_HOME="$NEBULA_HOME" NEBULA_CFG="$NEBULA_CFG" PYTHONPATH="$NEBULA_HOME/lib:$_plugin_pr_dir${PYTHONPATH:+:$PYTHONPATH}" python3 "$_plugin_pr_dir/pr.py" "$@"
}
