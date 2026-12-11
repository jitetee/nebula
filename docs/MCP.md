# Nebula and MCP

MCP (Model Context Protocol) is how AI apps connect to tools. `nebula mcp serve` turns your phone into an MCP server.

## What an AI can do
`roots` (what it may use) · `list_dir` · `read_file` · `find_files` · `search_files` · `file_info` · `write_file` · `edit_file` · `make_dir` · `move_path` ·
`trash_path` · `nebula` (run a Nebula command) · `nebula_help` (discover commands: svn, repo, gitx, fire, ci, pr, release …).

## Safety, in layers
1. **Only folders you allow.** Default `~/storage` (your phone's shared storage). `nebula mcp allow ~/projects`, `nebula mcp deny <folder>`.
2. **Secrets are never reachable**, even inside an allowed folder: `.ssh`, `.gnupg`, `.aws`, `.ant`, tokens, `*.pem`, `*.key`, `.env`, Nebula's own credentials. `../` and symlinks pointing outside are refused.
3. **You approve every change.** `mcp mode ask` (default) shows a dialog on the phone for each write, edit, move, trash and non-read-only command (needs `pkg install termux-api` and the Termux:API app). No way to ask = no.
   `mcp mode readonly` lets the AI look but never change. `mcp mode trusted` plus `mcp trust <folder>` skips the dialog for that folder only.
4. **No permanent delete.** `trash_path` moves to Nebula's Trash; restore it from there.
5. **Everything is logged:** `nebula mcp log`.

## Connect an AI app
Run `nebula mcp client` for copy-paste setup. In short:
- An app running in Termux itself (Claude Code): `claude mcp add nebula -- nebula mcp serve`
- An app on your computer, over SSH to the phone (`pkg install openssh`, `sshd`, `passwd`):
  `{"mcpServers": {"nebula": {"command": "ssh", "args": ["-T", "-p", "8022", "USER@PHONE-IP", "nebula", "mcp", "serve"]}}}`
- Keep Termux awake while you work: `termux-wake-lock`.

## Use other MCP servers from Nebula
`nebula mcp add github npx -y @modelcontextprotocol/server-github` · `nebula mcp servers` · `nebula mcp call github <tool> '{"arg": 1}'`.
`ant` and Jarvis can use them through the `mcp` tool (listing is free; calling asks first).

## Not done yet
A network (HTTP) transport with a token, for clients that cannot use SSH. See `docs/ROADMAP.md`.
