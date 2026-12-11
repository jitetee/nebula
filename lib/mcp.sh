#!/usr/bin/env bash
# nebula — mcp: Nebula as an MCP server (any AI app can use your phone's folders and Nebula's tools, with your approval) and client (ant/Jarvis use other MCP servers). Code: lib/nebula_core/mcp.py

cmd::mcp() {
  command -v python3 >/dev/null 2>&1 || { ui::say_status ERR "python3 is needed:  pkg install python"; return 1; }
  NEBULA_HOME="$NEBULA_HOME" NEBULA_CFG="$NEBULA_CFG" PYTHONPATH="$NEBULA_HOME/lib${PYTHONPATH:+:$PYTHONPATH}" python3 -m nebula_core.mcp "$@"
}
