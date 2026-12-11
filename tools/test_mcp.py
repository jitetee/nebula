#!/usr/bin/env python3
"""Fast safety + protocol test for the MCP server (no network, no AI). Run: python3 tools/test_mcp.py"""
import json, os, subprocess, sys, tempfile

H = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = tempfile.mkdtemp()
ROOT, CFG, HOME = os.path.join(T, "root"), os.path.join(T, "cfg"), os.path.join(T, "home")
for d in (ROOT, CFG, HOME, os.path.join(ROOT, ".ssh")):
    os.makedirs(d, exist_ok=True)
open(os.path.join(ROOT, "notes.txt"), "w").write("hello mcp\n")
open(os.path.join(ROOT, ".env"), "w").write("SECRET=1\n")
open(os.path.join(ROOT, ".ssh", "id_rsa"), "w").write("KEY\n")
open(os.path.join(T, "outside.txt"), "w").write("outside\n")
os.symlink(os.path.join(T, "outside.txt"), os.path.join(ROOT, "link.txt"))
json.dump({"mode": "ask", "roots": [ROOT]}, open(os.path.join(CFG, "mcp.json"), "w"))
BASE = dict(os.environ, NEBULA_HOME=H, NEBULA_CFG=CFG, HOME=HOME, PYTHONPATH=os.path.join(H, "lib"))
bad = []


def rpc(msgs, extra=None, cmd=None):
    env = dict(BASE, **(extra or {}))
    p = subprocess.run(cmd or [sys.executable, "-m", "nebula_core.mcp", "serve"], input="\n".join(json.dumps(m) for m in msgs) + "\n", capture_output=True, text=True, env=env, timeout=60)
    return [json.loads(l) for l in p.stdout.splitlines() if l.strip()]


def call(name, args, extra=None):
    r = rpc([{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}], extra)[0]["result"]
    return r["isError"], r["content"][0]["text"]


def ok(name, cond):
    print(("  ✔ " if cond else "  ✖ ") + name)
    if not cond:
        bad.append(name)


init = rpc([{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 3, "method": "nope"}])
ok("initialize + one answer per request (notifications get none)", len(init) == 3 and init[0]["result"]["serverInfo"]["name"] == "nebula")
names = [t["name"] for t in init[1]["result"]["tools"]]
ok("tools listed with schemas", {"read_file", "write_file", "trash_path", "nebula", "roots"} <= set(names))
ok("unknown method -> JSON-RPC error", init[2]["error"]["code"] == -32601)
e, t = call("read_file", {"path": os.path.join(ROOT, "notes.txt")}); ok("reads inside an allowed folder", not e and "hello mcp" in t)
e, t = call("read_file", {"path": os.path.join(T, "outside.txt")}); ok("refuses a file outside the allowed folders", e and "outside" in t)
e, t = call("read_file", {"path": os.path.join(ROOT, "..", "outside.txt")}); ok("refuses ../ escape", e)
e, t = call("read_file", {"path": os.path.join(ROOT, "link.txt")}); ok("refuses a symlink that points outside", e)
e, t = call("read_file", {"path": os.path.join(ROOT, ".env")}); ok(".env is never readable", e and "protected" in t)
e, t = call("read_file", {"path": os.path.join(ROOT, ".ssh", "id_rsa")}); ok("ssh keys are never readable", e and "protected" in t)
e, t = call("list_dir", {"path": ROOT}); ok("listing hides secrets", not e and "notes.txt" in t and ".env" not in t and "id_rsa" not in t)
new = os.path.join(ROOT, "new.txt")
e, t = call("write_file", {"path": new, "content": "x"}, {"NEBULA_MCP_APPROVE": "no"}); ok("write refused when the user says no", e and not os.path.exists(new))
e, t = call("write_file", {"path": new, "content": "x"}, {"NEBULA_MCP_APPROVE": "yes"}); ok("write allowed when the user says yes", not e and os.path.exists(new))
e, t = call("write_file", {"path": new, "content": "x"}, {"PATH": "/usr/bin:/bin"}); ok("with no way to ask, the answer is no", e)
e, t = call("move_path", {"src": new, "dst": os.path.join(ROOT, "moved.txt")}, {"NEBULA_MCP_APPROVE": "yes"}); ok("rename with approval", not e and os.path.exists(os.path.join(ROOT, "moved.txt")))
e, t = call("trash_path", {"path": os.path.join(ROOT, "moved.txt")}, {"NEBULA_MCP_APPROVE": "yes"})
ok("delete = recoverable Trash", not e and not os.path.exists(os.path.join(ROOT, "moved.txt")) and any(f.endswith(".info") for f in os.listdir(os.path.join(CFG, "trash"))))
e, t = call("edit_file", {"path": os.path.join(ROOT, "notes.txt"), "old": "hello", "new": "bye"}, {"NEBULA_MCP_APPROVE": "yes"}); ok("edit with approval", not e and "bye mcp" in open(os.path.join(ROOT, "notes.txt")).read())
json.dump({"mode": "readonly", "roots": [ROOT]}, open(os.path.join(CFG, "mcp.json"), "w"))
e, t = call("write_file", {"path": os.path.join(ROOT, "z.txt"), "content": "x"}, {"NEBULA_MCP_APPROVE": "yes"}); ok("readonly mode refuses even when approved", e and "read-only" in t)
json.dump({"mode": "ask", "roots": [ROOT]}, open(os.path.join(CFG, "mcp.json"), "w"))
e, t = call("nebula", {"args": ["help", "ai"]}); ok("safe Nebula command runs without a prompt", not e and "backend" in t)
e, t = call("nebula", {"args": ["svn", "https://x.y"]}, {"NEBULA_MCP_APPROVE": "no"}); ok("other Nebula commands need approval", e)
e, t = call("nebula_help", {}); ok("nebula_help lists commands", not e and "svn" in t)
log = open(os.path.join(CFG, "mcp.log")).read()
ok("audit log records allowed and refused calls", "denied by user" in log and "refused" in log and '"allowed"' in log)
bash = rpc([{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}], cmd=["bash", os.path.join(H, "bin", "nebula"), "mcp", "serve"])
ok("`nebula mcp serve` prints only protocol messages", len(bash) == 1 and bash[0]["result"]["serverInfo"]["name"] == "nebula")
json.dump({"mode": "ask", "roots": [ROOT], "servers": {"self": {"command": sys.executable, "args": ["-m", "nebula_core.mcp", "serve"]}}}, open(os.path.join(CFG, "mcp.json"), "w"))
cl = subprocess.run([sys.executable, "-m", "nebula_core.mcp", "call", "self", "roots"], capture_output=True, text=True, env=BASE, timeout=60)
ok("client: calls a tool on another MCP server", cl.returncode == 0 and "allowed folders" in cl.stdout)
print("\n  %s" % ("all passed" if not bad else "%d failed" % len(bad)))
sys.exit(1 if bad else 0)
