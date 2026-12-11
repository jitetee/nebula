# Roadmap

## Done in 0.13: Nebula and MCP (stdio server + client, see docs/MCP.md)
Still to do: an HTTP/SSE transport with a token, and exposing Ant skills as MCP prompts.

## (original plan)
Goal: let any AI that speaks MCP use your phone's files and Nebula's tools, and let Nebula's own agents use any MCP tool.
It is possible on Termux: MCP is JSON-RPC 2.0, so a small server needs only Python's standard library.

1. **`nebula mcp serve`**: Nebula as an MCP *server* (stdio first; a local HTTP/SSE port with a token for desktop clients over SSH or Tailscale).
   Tools: `read_file`, `write_file`, `edit_file`, `search`, `move_path`, `trash_path` (never hard-delete), `list_dir`, `nebula(args)`,
   `open_app`, plus the dev plugins (`repo`, `gitx`, `fire`, `project`) and `svn`. These are the tools `ant` and Jarvis already use.
2. **Safety model**: an allow-list of folders (default `~/storage` and your project folders), every write or command shown on the phone for approval
   (`ui.confirm`) unless a folder is marked trusted, a read-only mode, and an audit log in `$NEBULA_CFG/mcp.log`.
3. **`nebula mcp add <server>`**: Nebula as an MCP *client*: `ant` and Jarvis can call tools from any MCP server (GitHub, Firebase, filesystem, your own).
4. **Skills**: ant already has skills; expose them as MCP prompts/resources so other clients can reuse them.

## Open
- "Google docking app": needs a decision (Google Docs/Drive client, or an app dock). See the conversation.

## Ideas
See `docs/UI_IDEAS.md`.
