"""fire: Firebase assistant on top of the official Firebase CLI."""
import argparse
import json
import os
import shlex
import subprocess
import sys

from nebula_core import ai, devtools as dt, help as nhelp, icons

ICO = icons.get


def fb_cmd():
    e = os.environ.get("FIREBASE_BIN")
    if e:
        return shlex.split(e)
    p = dt.which("firebase")
    return [p] if p else None


def fb(args, cwd=None, timeout=300):
    c = fb_cmd()
    if not c:
        raise RuntimeError("The Firebase CLI is not installed. Run:  npm install -g firebase-tools")
    r = subprocess.run(c + args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return r.returncode, (r.stdout + r.stderr)


def find_root(start=None):
    d = os.path.abspath(start or os.getcwd())
    while True:
        if os.path.isfile(os.path.join(d, "firebase.json")):
            return d
        n = os.path.dirname(d)
        if n == d:
            return None
        d = n


def account():
    try:
        rc, out = fb(["login:list"])
    except RuntimeError as e:
        return None, str(e)
    for ln in out.splitlines():
        if "Logged in as" in ln:
            return ln.split("Logged in as", 1)[1].strip(), ""
    return None, "Not logged in. Run:  fire login"


def projects():
    rc, out = fb(["projects:list", "--json"])
    try:
        return [(p["projectId"], p.get("displayName", "")) for p in json.loads(out[out.index("{"):])["result"]]
    except (ValueError, KeyError):
        return []


def rc_projects(root):
    try:
        return json.load(open(os.path.join(root, ".firebaserc"))).get("projects", {})
    except (OSError, ValueError):
        return {}


def default_project(root):
    return rc_projects(root).get("default") or next(iter(rc_projects(root).values()), None)


def targets(root):
    """[{key, label, files:[...], note, risky}] from firebase.json."""
    try:
        cfg = json.load(open(os.path.join(root, "firebase.json")))
    except (OSError, ValueError):
        return []
    out = []

    def one(v):
        return v[0] if isinstance(v, list) and v else v

    h = one(cfg.get("hosting"))
    if h:
        pub = h.get("public", "public")
        n = sum(len(f) for _, _, f in os.walk(os.path.join(root, pub))) if os.path.isdir(os.path.join(root, pub)) else 0
        out.append(dict(key="hosting", label="Hosting", files=[pub], note="%s/ (%d files)" % (pub, n), risky=False, problem=("The folder “%s” is missing: build your site first." % pub) if not os.path.isdir(os.path.join(root, pub)) else ("“%s” is empty." % pub if n == 0 else "")))
    f = one(cfg.get("functions"))
    if f:
        src = f.get("source", "functions") if isinstance(f, dict) else "functions"
        nm = os.path.isdir(os.path.join(root, src, "node_modules"))
        out.append(dict(key="functions", label="Functions", files=[src], note="%s/ (code that runs on Google's servers, can cost money)" % src, risky=False, problem="" if nm or not os.path.isdir(os.path.join(root, src)) else "Run npm install in %s/ first." % src))
    for key, label in (("firestore", "Firestore rules"), ("storage", "Storage rules"), ("database", "Realtime Database rules")):
        v = cfg.get(key)
        if v:
            v = one(v)
            rules = (v.get("rules") if isinstance(v, dict) else None) or {"firestore": "firestore.rules", "storage": "storage.rules", "database": "database.rules.json"}[key]
            out.append(dict(key=key, label=label, files=[rules] + ([v["indexes"]] if isinstance(v, dict) and v.get("indexes") else []), note="%s: decides who can read and write your data" % rules, risky=True,
                            problem="" if os.path.isfile(os.path.join(root, rules)) else "%s is missing." % rules))
    return out


def changed(root, files):
    """True if those files have uncommitted changes."""
    if not dt.in_repo(root):
        return False
    rc, out, _ = dt.git(["status", "--porcelain", "--"] + files, root)
    return bool(out.strip())


def advice(root, ts):
    a = []
    if dt.in_repo(root):
        _, br, _ = dt.git(["rev-parse", "--abbrev-ref", "HEAD"], root)
        br = br.strip()
        if br not in ("main", "master"):
            a.append(("warn", "You are on branch “%s”, not main. Deploy from main unless this is on purpose." % br))
        _, st, _ = dt.git(["status", "--porcelain"], root)
        if st.strip():
            a.append(("warn", "You have uncommitted changes. Commit them (gitx) so you can roll back this deploy."))
        _, ab, _ = dt.git(["rev-list", "--count", "@{u}..HEAD"], root)
        if ab.strip().isdigit() and int(ab) > 0:
            a.append(("info", "%s commit(s) not pushed yet." % ab.strip()))
    for t in ts:
        if t["problem"]:
            a.append(("bad", "%s: %s" % (t["label"], t["problem"])))
        elif changed(root, t["files"]):
            a.append(("info", "%s changed since the last commit." % t["label"]))
    return a or [("ok", "Nothing blocks a deploy.")]


def deploy(root, keys, project, preview=None, log=None):
    only = ",".join({"firestore": "firestore", "storage": "storage", "database": "database"}.get(k, k) for k in keys)
    args = (["hosting:channel:deploy", preview, "--expires", "7d"] if preview else ["deploy", "--only", only]) + (["--project", project] if project else []) + ["--non-interactive"]
    rc, out = fb(args, root, timeout=900)
    return rc, out


def status_lines(root):
    acct, why = account()
    lines = ["Account   %s" % (acct or "✖ " + why)]
    if not root:
        return lines + ["Project   (no firebase.json here or above)"]
    lines.append("Project   %s   (config: %s)" % (default_project(root) or "none set: fire use <project>", os.path.relpath(os.path.join(root, "firebase.json"))))
    ts = targets(root)
    for t in ts:
        lines.append("  %-24s %s%s" % (t["label"], t["note"], "   ✎ changed" if changed(root, t["files"]) else ""))
    for lvl, text in advice(root, ts):
        lines.append("  %s %s" % ({"bad": "✖", "warn": "⚠", "info": "▸", "ok": "✔"}[lvl], text))
    return lines


def cli(a):
    root = find_root()
    if a.cmd in (None, "status"):
        print("\n".join(status_lines(root))); return 0
    if a.cmd == "login":
        c = fb_cmd()
        if not c:
            print("✖ Firebase CLI missing: npm install -g firebase-tools"); return 1
        return subprocess.call(c + ["login", "--no-localhost"])
    if a.cmd == "projects":
        try:
            for pid, name in projects():
                print("  %-28s %s" % (pid, name))
        except RuntimeError as e:
            print("✖ %s" % e); return 1
        return 0
    if a.cmd == "use":
        if not root or not a.args:
            print("✖ run inside a Firebase project folder: fire use <project-id>"); return 2
        rc = rc_projects(root); rc["default"] = a.args[0]
        json.dump({"projects": rc}, open(os.path.join(root, ".firebaserc"), "w"), indent=2); print("✔ default project: %s" % a.args[0]); return 0
    if a.cmd in ("deploy", "preview"):
        if not root:
            print("✖ no firebase.json found here or above"); return 1
        acct, why = account()
        if not acct:
            print("✖ %s" % why); return 1
        ts = {t["key"]: t for t in targets(root)}
        keys = [k for k in (a.args if a.cmd == "deploy" else ["hosting"]) if k in ts] if (a.args or a.cmd == "preview") else list(ts)
        unknown = [k for k in (a.args if a.cmd == "deploy" else []) if k not in ts]
        if unknown:
            print("✖ not in your firebase.json: %s (have: %s)" % (", ".join(unknown), ", ".join(ts) or "nothing")); return 2
        for k in keys:
            if ts[k]["problem"]:
                print("✖ %s: %s" % (ts[k]["label"], ts[k]["problem"])); return 1
        proj = a.project or default_project(root)
        print("Deploying %s to %s as %s%s" % (", ".join(keys), proj or "(default)", acct, "  [PREVIEW]" if a.cmd == "preview" else ""))
        if any(ts[k]["risky"] for k in keys) and not a.yes:
            typed = input("Rules decide who can read your data. Type  rules  to continue: ").strip() if sys.stdin.isatty() else ""
            if typed != "rules":
                print("✖ cancelled"); return 1
        elif not a.yes and not (sys.stdin.isatty() and input("Continue? [y/N] ").lower().startswith("y")):
            print("cancelled"); return 1
        rc, out = deploy(root, keys, proj, preview=(a.args[0] if a.cmd == "preview" and a.args else "preview") if a.cmd == "preview" else None)
        print(out.strip()); return rc
    if a.cmd == "ask":
        try:
            ctx = dt.project_context(root or os.getcwd()) + "\n\nFirebase status:\n" + "\n".join(status_lines(root))
            print(ai.ask("You help someone deploy a Firebase project. Use only this context.\n\n%s\n\nQuestion: %s" % (ctx, " ".join(a.args) or "Should I deploy now, and what?"), "Be concrete and short."))
            return 0
        except (ai.AIError, RuntimeError) as e:
            print("✖ %s" % e); return 1
    return 2


def main():
    argv = sys.argv[1:]
    nhelp.maybe_help("fire", argv)
    ap = argparse.ArgumentParser(prog="fire", add_help=False)
    ap.add_argument("cmd", nargs="?"); ap.add_argument("args", nargs="*"); ap.add_argument("--project"); ap.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    return cli(a)


if __name__ == "__main__":
    sys.exit(main())
