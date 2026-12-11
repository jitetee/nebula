"""Nebula as an MCP server (Model Context Protocol): any MCP-capable AI app can use your phone's folders and Nebula's tools.

  nebula mcp serve            speak MCP over stdin/stdout (the AI app starts this; see `nebula mcp client`)
  nebula mcp allow <folder>   let the AI work inside a folder      mcp deny <folder>   take it away
  nebula mcp mode ask|readonly|trusted      ask = every change needs your OK on the phone (default)
  nebula mcp status · log [n] · tools · client · add/remove/servers (use other MCP servers from ant and Jarvis)

Safety, in order of strictness: (1) only folders you allowed; (2) secrets are never reachable (ssh/gpg keys, tokens, Nebula's own
credentials, .env files) even inside an allowed folder; (3) every write, move, trash or command asks you on the phone with a dialog
(Termux:API) unless the folder is trusted, and with no way to ask it says no; (4) "delete" only ever moves to the Trash, where Files/
`restore` can bring it back; (5) every call is written to $NEBULA_CFG/mcp.log.
Standard library only. The protocol is JSON-RPC 2.0, one message per line.
"""
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid

from . import paths

PROTOCOLS = ("2024-11-05", "2025-03-26", "2025-06-18")
NEBULA_SAFE = {"about", "help", "battery", "ip", "weather", "sysinfo", "news", "joke", "fact", "define", "crypto", "calc", "notes", "check", "doctor", "history", "accounts", "ai"}
PROTECTED_PARTS = {".ssh", ".gnupg", ".aws", ".ant", ".kube", ".docker", ".netrc", ".git-credentials", "github-copilot", ".npmrc", ".pypirc"}
PROTECTED_NAMES = ("id_rsa", "id_ed25519", "id_ecdsa", "*.pem", "*.key", "*.p12", "*.keystore", ".env", ".env.*", "*.kdbx", "credentials*.json", "service-account*.json")


def home():
    return os.path.realpath(os.path.expanduser("~"))


def cfg_file():
    return os.path.join(paths.cfg(), "mcp.json")


def log_file():
    return os.path.join(paths.cfg(), "mcp.log")


def load():
    d = {"mode": "ask", "roots": [], "trusted": [], "max_read": 200000, "max_write": 1000000, "servers": {}}
    try:
        d.update(json.load(open(cfg_file(), encoding="utf-8")))
    except (OSError, ValueError):
        pass
    if not d["roots"]:
        base = os.path.join(home(), "storage")
        d["roots"] = [base if os.path.isdir(base) else os.path.join(home(), "projects")]
    return d


def save(d):
    os.makedirs(paths.cfg(), exist_ok=True)
    with open(cfg_file(), "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)


def audit(tool, summary, decision):
    try:
        os.makedirs(paths.cfg(), exist_ok=True)
        with open(log_file(), "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "tool": tool, "what": summary[:300], "decision": decision}) + "\n")
    except OSError:
        pass


class Denied(Exception):
    pass


def real(p):
    return os.path.realpath(os.path.expanduser(p))


def under(path, root):
    root = real(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def protected(path):
    parts = set(path.split(os.sep))
    if parts & PROTECTED_PARTS:
        return True
    base = os.path.basename(path)
    if any(fnmatch.fnmatch(base, pat) for pat in PROTECTED_NAMES):
        return True
    for secret in (paths.cfg(), os.path.join(paths.home(), "data")):
        if under(path, secret) and "trash" not in path.split(os.sep):
            return True
    return False


def check_path(p, cfg, must_exist=False):
    rp = real(p)
    if not any(under(rp, r) for r in cfg["roots"]):
        raise Denied("%s is outside the folders you allowed (%s). Allow it with: nebula mcp allow <folder>" % (p, ", ".join(cfg["roots"])))
    if protected(rp):
        raise Denied("%s is protected (keys, tokens or credentials are never shared with an AI)" % p)
    if must_exist and not os.path.lexists(rp):
        raise Denied("not found: %s" % p)
    return rp


def approve(cfg, tool, summary, targets=()):
    """True if the user (or policy) allows this change."""
    mode = cfg.get("mode", "ask")
    if mode == "readonly":
        raise Denied("the MCP server is read-only. To allow changes: nebula mcp mode ask")
    if mode == "trusted" and targets and all(any(under(t, tr) for tr in cfg.get("trusted", [])) for t in targets):
        audit(tool, summary, "allowed (trusted folder)")
        return True
    env = os.environ.get("NEBULA_MCP_APPROVE")
    if env in ("yes", "no"):
        ok = env == "yes"
    elif shutil.which("termux-dialog"):
        try:
            r = subprocess.run(["termux-dialog", "confirm", "-t", "Nebula MCP: allow this?", "-i", summary[:300]], capture_output=True, text=True, timeout=120)
            ok = json.loads(r.stdout or "{}").get("text") == "yes"
        except (subprocess.TimeoutExpired, ValueError, OSError):
            ok = False
    else:
        raise Denied("I cannot ask you on the phone (needs Termux:API: pkg install termux-api and the Termux:API app). Mark a folder trusted or fix that.")
    audit(tool, summary, "allowed" if ok else "denied by user")
    if not ok:
        raise Denied("the user said no")
    return True


def human(n):
    n = float(n)
    for u in ("B", "K", "M", "G"):
        if n < 1024 or u == "G":
            return ("%d%s" % (n, u)) if u == "B" else ("%.1f%s" % (n, u))
        n /= 1024


# ── tools ──
def t_roots(a, cfg):
    return "mode: %s\nallowed folders:\n%s\ntrusted (no prompt): %s" % (cfg["mode"], "\n".join("  " + r for r in cfg["roots"]), ", ".join(cfg.get("trusted", [])) or "none")


def t_list_dir(a, cfg):
    p = check_path(a.get("path", "."), cfg, True)
    out = []
    for n in sorted(os.listdir(p))[:500]:
        fp = os.path.join(p, n)
        if protected(real(fp)):
            continue
        try:
            st = os.lstat(fp)
        except OSError:
            continue
        out.append("%s %8s  %s" % ("d" if os.path.isdir(fp) else "-", "" if os.path.isdir(fp) else human(st.st_size), n))
    return "\n".join(out) or "(empty)"


def t_file_info(a, cfg):
    p = check_path(a["path"], cfg, True)
    st = os.stat(p)
    return "%s\n%s, %d bytes, modified %s, mode %o" % (p, "folder" if os.path.isdir(p) else "file", st.st_size, time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)), st.st_mode & 0o777)


def t_read_file(a, cfg):
    p = check_path(a["path"], cfg, True)
    if os.path.isdir(p):
        raise Denied("that is a folder; use list_dir")
    off, lim = int(a.get("offset", 0)), min(int(a.get("limit", cfg["max_read"])), cfg["max_read"])
    with open(p, "rb") as f:
        head = f.read(4096)
        if b"\0" in head:
            raise Denied("binary file (%s): not readable as text" % human(os.path.getsize(p)))
        f.seek(off)
        data = f.read(lim)
    txt = data.decode("utf-8", "replace")
    more = os.path.getsize(p) - off - len(data)
    return txt + ("\n[... %d more bytes: call again with offset=%d]" % (more, off + len(data)) if more > 0 else "")


def t_find_files(a, cfg):
    root = check_path(a.get("path", "."), cfg, True)
    pat, out = a["glob"], []
    for r, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not protected(real(os.path.join(r, d)))]
        for n in files + dirs:
            if fnmatch.fnmatch(n, pat) and not protected(real(os.path.join(r, n))):
                out.append(os.path.relpath(os.path.join(r, n), root))
        if len(out) >= 200:
            break
    return "\n".join(out[:200]) or "no matches"


def t_search_files(a, cfg):
    root = check_path(a.get("path", "."), cfg, True)
    rx = re.compile(a["pattern"], re.I if a.get("ignore_case", True) else 0)
    gl, out = a.get("glob", "*"), []
    for r, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__") and not protected(real(os.path.join(r, d)))]
        for n in files:
            fp = os.path.join(r, n)
            if not fnmatch.fnmatch(n, gl) or protected(real(fp)):
                continue
            try:
                if os.path.getsize(fp) > 2_000_000:
                    continue
                with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                    for i, ln in enumerate(f, 1):
                        if rx.search(ln):
                            out.append("%s:%d: %s" % (os.path.relpath(fp, root), i, ln.strip()[:200]))
                            if len(out) >= int(a.get("max_results", 100)):
                                return "\n".join(out) + "\n[stopped at max_results]"
            except OSError:
                pass
    return "\n".join(out) or "no matches"


def t_write_file(a, cfg):
    p = check_path(a["path"], cfg)
    data = a["content"]
    if len(data.encode()) > cfg["max_write"]:
        raise Denied("too large (limit %s)" % human(cfg["max_write"]))
    exists = os.path.exists(p)
    approve(cfg, "write_file", "%s %s (%s)" % ("Overwrite" if exists else "Create", p, human(len(data.encode()))), [p])
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(data)
    return "wrote %s (%s)" % (p, human(len(data.encode())))


def t_edit_file(a, cfg):
    p = check_path(a["path"], cfg, True)
    s = open(p, encoding="utf-8").read()
    n = s.count(a["old"])
    if n == 0:
        raise Denied("the text to replace was not found")
    if n > 1 and not a.get("replace_all"):
        raise Denied("the text appears %d times; make it more specific or set replace_all" % n)
    approve(cfg, "edit_file", "Edit %s: replace %d occurrence(s)\n- %s\n+ %s" % (p, n if a.get("replace_all") else 1, a["old"][:80], a["new"][:80]), [p])
    open(p, "w", encoding="utf-8").write(s.replace(a["old"], a["new"]))
    return "edited %s (%d replacement%s)" % (p, n, "" if n == 1 else "s")


def t_make_dir(a, cfg):
    p = check_path(a["path"], cfg)
    approve(cfg, "make_dir", "Create folder %s" % p, [p])
    os.makedirs(p, exist_ok=True)
    return "created " + p


def t_move_path(a, cfg):
    s_, d_ = check_path(a["src"], cfg, True), check_path(a["dst"], cfg)
    if os.path.isdir(d_) and not os.path.isdir(s_):
        d_ = os.path.join(d_, os.path.basename(s_))
    if os.path.lexists(d_) and not a.get("overwrite"):
        raise Denied("%s already exists (set overwrite to replace it)" % d_)
    approve(cfg, "move_path", "Move/rename\n%s\n-> %s" % (s_, d_), [s_, d_])
    os.makedirs(os.path.dirname(d_) or ".", exist_ok=True)
    shutil.move(s_, d_)
    return "moved %s -> %s" % (s_, d_)


def t_trash_path(a, cfg):
    p = check_path(a["path"], cfg, True)
    approve(cfg, "trash_path", "Move to Trash: %s" % p, [p])
    base = os.path.join(paths.cfg(), "trash")
    os.makedirs(base, exist_ok=True)
    tid = uuid.uuid4().hex[:12]
    shutil.move(p, os.path.join(base, tid))
    json.dump({"orig": p, "when": time.time()}, open(os.path.join(base, tid + ".info"), "w"))
    return "moved to the Trash (recoverable): %s" % p


def t_nebula(a, cfg):
    args = [str(x) for x in a.get("args", [])]
    if not args:
        raise Denied("give a command, e.g. [\"battery\"]")
    if args[0] not in NEBULA_SAFE or (args[0] == "ai" and len(args) > 1 and args[1] != "status"):
        approve(cfg, "nebula", "Run: nebula " + " ".join(args), [])
    env = dict(os.environ, NEBULA_NO_AUTH="1", NEBULA_VOICE="0", NEBULA_SOUNDS="0", NO_COLOR="1")
    r = subprocess.run(["bash", os.path.join(paths.home(), "bin", "nebula")] + args, capture_output=True, text=True, timeout=120, env=env, stdin=subprocess.DEVNULL)
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    return (out[:8000] or "(no output)") + ("" if r.returncode == 0 else "\n[exit %d]" % r.returncode)


def t_nebula_help(a, cfg):
    from . import help as nh
    topic = (a.get("topic") or "").strip()
    if topic:
        return nh.render(topic, color=False) or "no help for '%s'" % topic
    return "\n".join("%-12s %s" % (e["name"], e["summary"]) for e in sorted(nh.load().values(), key=lambda x: x["name"]))


def _obj(props, req=()):
    return {"type": "object", "properties": props, "required": list(req)}


S = {"type": "string"}
TOOLS = {
    "roots": ("Show which folders you may use and whether changes need approval.", _obj({}), t_roots, True),
    "list_dir": ("List a folder.", _obj({"path": S}), t_list_dir, True),
    "file_info": ("Size and dates of a file or folder.", _obj({"path": S}, ["path"]), t_file_info, True),
    "read_file": ("Read a text file (offset/limit for big ones).", _obj({"path": S, "offset": {"type": "integer"}, "limit": {"type": "integer"}}, ["path"]), t_read_file, True),
    "find_files": ("Find files and folders by name pattern, e.g. *.pdf.", _obj({"glob": S, "path": S}, ["glob"]), t_find_files, True),
    "search_files": ("Search file contents with a regular expression.", _obj({"pattern": S, "path": S, "glob": S, "ignore_case": {"type": "boolean"}, "max_results": {"type": "integer"}}, ["pattern"]), t_search_files, True),
    "write_file": ("Create or overwrite a text file. Asks the user on their phone.", _obj({"path": S, "content": S}, ["path", "content"]), t_write_file, False),
    "edit_file": ("Replace text in a file (exactly one match unless replace_all). Asks the user.", _obj({"path": S, "old": S, "new": S, "replace_all": {"type": "boolean"}}, ["path", "old", "new"]), t_edit_file, False),
    "make_dir": ("Create a folder. Asks the user.", _obj({"path": S}, ["path"]), t_make_dir, False),
    "move_path": ("Rename or move a file or folder. Asks the user.", _obj({"src": S, "dst": S, "overwrite": {"type": "boolean"}}, ["src", "dst"]), t_move_path, False),
    "trash_path": ("Delete safely: move to the Nebula Trash, recoverable. Asks the user. There is no permanent delete.", _obj({"path": S}, ["path"]), t_trash_path, False),
    "nebula": ("Run a Nebula command, e.g. [\"battery\"], [\"weather\",\"nairobi\"], [\"svn\",\"<link>\",\"-a\"]. Read-only commands run directly; others ask the user.", _obj({"args": {"type": "array", "items": S}}, ["args"]), t_nebula, False),
    "nebula_help": ("List Nebula's commands, or explain one (topic).", _obj({"topic": S}), t_nebula_help, True),
}


def tool_list():
    return [{"name": n, "description": d, "inputSchema": sch, "annotations": {"readOnlyHint": ro, "destructiveHint": not ro and n in ("trash_path", "move_path", "nebula", "write_file", "edit_file")}}
            for n, (d, sch, _, ro) in TOOLS.items()]


def call(name, args):
    cfg = load()
    if name not in TOOLS:
        return {"content": [{"type": "text", "text": "unknown tool: %s" % name}], "isError": True}
    try:
        text = TOOLS[name][2](args or {}, cfg)
        if TOOLS[name][3]:
            audit(name, json.dumps(args or {})[:200], "ok")
        return {"content": [{"type": "text", "text": text}], "isError": False}
    except Denied as e:
        audit(name, json.dumps(args or {})[:200], "refused: %s" % e)
        return {"content": [{"type": "text", "text": "Not done: %s" % e}], "isError": True}
    except KeyError as e:
        return {"content": [{"type": "text", "text": "missing argument: %s" % e}], "isError": True}
    except Exception as e:
        return {"content": [{"type": "text", "text": "%s: %s" % (type(e).__name__, e)}], "isError": True}


INSTRUCTIONS = ("This is the user's Android phone (Termux), running Nebula. Call roots first to see which folders you may use. Changes ask the user on their phone, "
                "so tell them what you are about to do. Deleting means the Trash (recoverable). Secrets (keys, tokens, .env) are never available. "
                "Use nebula_help to discover Nebula commands (svn saves media from links, repo/gitx/fire/ci/pr/release for developers).")


def handle(msg):
    """One JSON-RPC message -> response dict or None (for notifications)."""
    mid, method, params = msg.get("id"), msg.get("method", ""), msg.get("params") or {}

    def ok(result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def err(code, text):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": text}}
    if mid is None:
        return None                                   # notifications (initialized, cancelled …) need no answer
    if method == "initialize":
        want = params.get("protocolVersion")
        ver = want if want in PROTOCOLS else PROTOCOLS[-1]
        try:
            v = open(os.path.join(paths.home(), "VERSION")).read().strip()
        except OSError:
            v = "0"
        return ok({"protocolVersion": ver, "capabilities": {"tools": {"listChanged": False}}, "serverInfo": {"name": "nebula", "version": v}, "instructions": INSTRUCTIONS})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": tool_list()})
    if method == "tools/call":
        if "name" not in params:
            return err(-32602, "name is required")
        return ok(call(params["name"], params.get("arguments")))
    if method in ("resources/list", "prompts/list"):
        return ok({"resources": [] if method.startswith("res") else None} if method.startswith("res") else {"prompts": []})
    return err(-32601, "method not found: %s" % method)


def serve(inp=None, out=None):
    inp, out = inp or sys.stdin, out or sys.stdout
    for line in inp:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            out.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}) + "\n"); out.flush()
            continue
        batch = msg if isinstance(msg, list) else [msg]
        res = [r for r in (handle(m) for m in batch if isinstance(m, dict)) if r is not None]
        if res:
            out.write(json.dumps(res if isinstance(msg, list) else res[0], ensure_ascii=False) + "\n"); out.flush()
    return 0


# ── client side: use other MCP servers from ant and Jarvis ──
class Client:
    def __init__(self, command, args=None, env=None):
        self.p = subprocess.Popen([command] + list(args or []), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=dict(os.environ, **(env or {})))
        self.n = 0
        self.rpc("initialize", {"protocolVersion": PROTOCOLS[-1], "capabilities": {}, "clientInfo": {"name": "nebula", "version": "1"}})
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"); self.p.stdin.flush()

    def rpc(self, method, params=None, timeout=60):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}}) + "\n"); self.p.stdin.flush()
        end = time.time() + timeout
        while time.time() < end:
            line = self.p.stdout.readline()
            if not line:
                break
            m = json.loads(line)
            if m.get("id") == self.n:
                if "error" in m:
                    raise RuntimeError(m["error"].get("message", "error"))
                return m.get("result")
        raise RuntimeError("no answer from the MCP server")

    def tools(self):
        return self.rpc("tools/list").get("tools", [])

    def call(self, name, args=None):
        r = self.rpc("tools/call", {"name": name, "arguments": args or {}}, 300)
        txt = "\n".join(c.get("text", "") for c in r.get("content", []) if c.get("type") == "text")
        return txt, bool(r.get("isError"))

    def close(self):
        try:
            self.p.stdin.close(); self.p.terminate()
        except OSError:
            pass


def use_server(name, tool=None, args=None):
    """Call a tool on a server from `nebula mcp add` (or list its tools when tool is None)."""
    s = load().get("servers", {}).get(name)
    if not s:
        raise RuntimeError("no MCP server called '%s'. Add one: nebula mcp add <name> <command> [args…]" % name)
    c = Client(s["command"], s.get("args"), s.get("env"))
    try:
        if tool is None:
            return "\n".join("%s: %s" % (t["name"], (t.get("description") or "").split("\n")[0]) for t in c.tools())
        txt, bad = c.call(tool, args)
        return ("[error] " if bad else "") + txt
    finally:
        c.close()


# ── command line ──
def cli(argv):
    cmd = argv[0] if argv else "status"
    cfg = load()
    if cmd == "serve":
        return serve()
    if cmd == "status":
        print("Nebula MCP server\n  mode: %s\n  allowed folders: %s\n  trusted: %s\n  protected: ssh/gpg keys, tokens, Nebula credentials, .env files (always)\n  log: %s\n  servers you use: %s" % (
            cfg["mode"], ", ".join(cfg["roots"]), ", ".join(cfg.get("trusted", [])) or "none", log_file(), ", ".join(cfg.get("servers", {})) or "none"))
        return 0
    if cmd in ("allow", "deny", "trust", "untrust"):
        if len(argv) < 2:
            print("usage: nebula mcp %s <folder>" % cmd); return 2
        p = real(argv[1])
        key = "roots" if cmd in ("allow", "deny") else "trusted"
        cur = [r for r in cfg[key] if real(r) != p]
        if cmd in ("allow", "trust"):
            if not os.path.isdir(p):
                print("✖ not a folder: %s" % p); return 1
            if cmd == "allow" and protected(p):
                print("✖ %s is protected and cannot be shared" % p); return 1
            cur.append(p)
        raw = json.load(open(cfg_file())) if os.path.exists(cfg_file()) else {}
        raw[key] = cur
        if cmd == "allow" and not raw.get("roots"):
            raw["roots"] = cur
        save({**raw})
        print("✔ %s %s" % ({"allow": "allowed", "deny": "removed", "trust": "trusted (no prompt)", "untrust": "no longer trusted"}[cmd], p)); return 0
    if cmd == "mode":
        if len(argv) < 2 or argv[1] not in ("ask", "readonly", "trusted"):
            print("current mode: %s\nusage: nebula mcp mode ask|readonly|trusted" % cfg["mode"]); return 0 if len(argv) < 2 else 2
        raw = json.load(open(cfg_file())) if os.path.exists(cfg_file()) else {}
        raw["mode"] = argv[1]; save(raw); print("✔ mode: %s" % argv[1]); return 0
    if cmd == "log":
        n = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 20
        try:
            for ln in open(log_file(), encoding="utf-8").read().splitlines()[-n:]:
                d = json.loads(ln); print("%s  %-12s %-22s %s" % (d["t"], d["tool"], d["decision"][:22], d["what"][:70].replace("\n", " ")))
        except OSError:
            print("(nothing logged yet)")
        return 0
    if cmd == "tools":
        for t in tool_list():
            print("%-13s %s%s" % (t["name"], "[read] " if t["annotations"]["readOnlyHint"] else "[asks] ", t["description"]))
        return 0
    if cmd == "client":
        exe = os.path.join(paths.home(), "bin", "nebula")
        print("Connect an AI app to this phone.\n\n1) An app running in Termux itself (e.g. Claude Code):\n     claude mcp add nebula -- nebula mcp serve\n")
        print("2) An app on another computer, over SSH (Termux: pkg install openssh; sshd; passwd). Add to its MCP config:")
        print(json.dumps({"mcpServers": {"nebula": {"command": "ssh", "args": ["-T", "-p", "8022", "USER@PHONE-IP", "nebula", "mcp", "serve"]}}}, indent=2))
        print("\n3) Any MCP client, command line:  %s mcp serve   (speaks MCP on stdin/stdout)\n\nNothing changes on the phone until you approve it in the dialog (mode ask). See: nebula mcp status" % exe)
        return 0
    if cmd == "add":
        if len(argv) < 3:
            print("usage: nebula mcp add <name> <command> [args…]"); return 2
        raw = json.load(open(cfg_file())) if os.path.exists(cfg_file()) else {}
        raw.setdefault("servers", {})[argv[1]] = {"command": argv[2], "args": argv[3:]}
        save(raw); print("✔ added %s. Try: nebula mcp servers · nebula mcp call %s <tool> '{json}'" % (argv[1], argv[1])); return 0
    if cmd == "remove":
        raw = json.load(open(cfg_file())) if os.path.exists(cfg_file()) else {}
        raw.get("servers", {}).pop(argv[1] if len(argv) > 1 else "", None); save(raw); print("✔ removed"); return 0
    if cmd == "servers":
        for n in cfg.get("servers", {}):
            try:
                print("%s\n%s" % (n, "\n".join("  " + l for l in use_server(n).splitlines())))
            except Exception as e:
                print("%s\n  ✖ %s" % (n, e))
        return 0
    if cmd == "call":
        try:
            print(use_server(argv[1], argv[2] if len(argv) > 2 else None, json.loads(argv[3]) if len(argv) > 3 else {}))
            return 0
        except Exception as e:
            print("✖ %s" % e); return 1
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
