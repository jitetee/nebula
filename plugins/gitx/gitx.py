"""gitx: interactive git with an advisor and safety checks."""
import argparse
import os
import re
import subprocess
import sys

from nebula_core import ai, devtools as dt, help as nhelp, icons

ICO = icons.get
PROTECTED = ("main", "master", "production", "prod", "release", "develop")
SECRET_RE = re.compile(r"(AKIA[0-9A-Z]{16}|-----BEGIN (RSA |EC |OPENSSH |)PRIVATE KEY-----|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AIza[0-9A-Za-z_\-]{30,}|sk-[A-Za-z0-9]{32,}|xox[baprs]-[A-Za-z0-9-]{10,})")


def G(args, cwd=None):
    return dt.git(args, cwd)


def state(cwd=None):
    """Everything the dashboard and advisor need, from one `git status` call plus a few cheap ones."""
    rc, out, _ = G(["status", "--porcelain=v2", "--branch"], cwd)
    s = dict(branch="", upstream="", ahead=0, behind=0, staged=[], unstaged=[], untracked=[], conflicts=[], detached=False, oid="")
    for ln in out.splitlines():
        if ln.startswith("# branch.head "):
            s["branch"] = ln.split(" ", 2)[2]; s["detached"] = s["branch"] == "(detached)"
        elif ln.startswith("# branch.upstream "):
            s["upstream"] = ln.split(" ", 2)[2]
        elif ln.startswith("# branch.ab "):
            m = re.match(r"# branch.ab \+(\d+) -(\d+)", ln)
            if m:
                s["ahead"], s["behind"] = int(m.group(1)), int(m.group(2))
        elif ln.startswith("1 ") or ln.startswith("2 "):
            xy, path = ln.split(" ")[1], ln.split(" ", 8)[-1] if ln.startswith("1 ") else ln.split(" ", 9)[-1].split("\t")[0]
            if xy[0] != ".":
                s["staged"].append((xy[0], path))
            if xy[1] != ".":
                s["unstaged"].append((xy[1], path))
        elif ln.startswith("u "):
            s["conflicts"].append(ln.split(" ", 10)[-1])
        elif ln.startswith("? "):
            s["untracked"].append(("?", ln[2:]))
    _, st, _ = G(["stash", "list"], cwd)
    s["stashes"] = len([l for l in st.splitlines() if l])
    _, lg, _ = G(["log", "--oneline", "--decorate=short", "-8"], cwd)
    s["log"] = lg.splitlines()
    s["has_commits"] = G(["rev-parse", "HEAD"], cwd)[0] == 0
    s["remote"] = bool(G(["remote"], cwd)[1].strip())
    return s


def staged_secrets(cwd=None):
    _, d, _ = G(["diff", "--cached", "-U0"], cwd)
    hits = []
    cur = ""
    for ln in d.splitlines():
        if ln.startswith("+++ b/"):
            cur = ln[6:]
        elif ln.startswith("+") and SECRET_RE.search(ln):
            hits.append(cur)
    return sorted(set(hits))


def big_staged(cwd=None, mb=50):
    out = []
    root = dt.repo_root(cwd) or "."
    for _, p in state(cwd)["staged"]:
        try:
            if os.path.getsize(os.path.join(root, p)) > mb * 1024 * 1024:
                out.append(p)
        except OSError:
            pass
    return out


def advise(s, cwd=None):
    """[(level 'bad'|'warn'|'ok'|'info', text, key)] most important first."""
    a = []
    if s["conflicts"]:
        a.append(("bad", "Fix merge conflicts in %d file(s), then stage them and commit." % len(s["conflicts"]), "x"))
    if s["detached"]:
        a.append(("warn", "You are on a detached HEAD. Make a branch (b) before committing or you may lose work.", "b"))
    sec = staged_secrets(cwd) if s["staged"] else []
    if sec:
        a.append(("bad", "Possible secret in staged changes (%s). Unstage it before committing." % ", ".join(sec[:2]), "space"))
    big = big_staged(cwd) if s["staged"] else []
    if big:
        a.append(("warn", "Large file staged (%s, over 50 MB). GitHub rejects files over 100 MB." % big[0], "space"))
    if s["staged"]:
        a.append(("info", "%d file(s) staged. Commit them (c)." % len(s["staged"]), "c"))
    if s["unstaged"] or s["untracked"]:
        a.append(("info", "%d changed file(s) not staged. Stage (Space/a) then commit (c)." % (len(s["unstaged"]) + len(s["untracked"])), "a"))
        if s["branch"] in PROTECTED:
            a.append(("warn", "You are editing directly on %s. A feature branch (b) keeps it safe." % s["branch"], "b"))
    if s["has_commits"] and not s["upstream"] and not s["detached"]:
        a.append(("info", ("Publish this branch: push will set its upstream (P)." if s["remote"] else "No remote yet: git remote add origin <url>"), "P"))
    elif s["ahead"] and s["behind"]:
        a.append(("warn", "Diverged: %d ahead, %d behind. Pull with rebase (p), then push. Do not force-push." % (s["ahead"], s["behind"]), "p"))
    elif s["behind"]:
        a.append(("info", "%d new commit(s) upstream. Pull (p)." % s["behind"], "p"))
    elif s["ahead"]:
        a.append(("info", "%d commit(s) not pushed yet. Push (P)." % s["ahead"], "P"))
    if not a:
        a.append(("ok", "All clean and in sync with %s." % (s["upstream"] or "nothing yet"), ""))
    order = {"bad": 0, "warn": 1, "info": 2, "ok": 3}
    return sorted(a, key=lambda x: order[x[0]])


def merge_check(target, cwd=None):
    """(can_merge, info lines, conflicted files). Never changes your files."""
    _, cnt, _ = G(["rev-list", "--count", "HEAD..%s" % target], cwd)
    _, stat, _ = G(["diff", "--stat", "HEAD...%s" % target], cwd)
    lines = ["%s commit(s) would come in from %s" % (cnt.strip() or "0", target)] + [l for l in stat.strip().splitlines()[-6:]]
    rc, out, err = G(["merge-tree", "--write-tree", "--name-only", "HEAD", target], cwd)
    conflicts = []
    if rc == 1:
        conflicts = [l for l in out.splitlines()[1:] if l and not l.startswith(("Auto-merging", "CONFLICT"))][:20]
        conflicts = conflicts or ["(see git status after merging)"]
    elif rc not in (0, 1):    # older git without merge-tree --write-tree: try a real merge and undo it
        r, _, _ = G(["merge", "--no-commit", "--no-ff", target], cwd)
        if r != 0:
            _, u, _ = G(["diff", "--name-only", "--diff-filter=U"], cwd)
            conflicts = u.split() or ["(conflicts)"]
        G(["merge", "--abort"], cwd)
    return (not conflicts, lines, conflicts)


def force_info(branch, cwd=None):
    """What a force-push would throw away: commits on the remote that you do not have."""
    G(["fetch", "--quiet"], cwd)
    rc, out, _ = G(["rev-list", "--oneline", "%s..origin/%s" % (branch, branch)], cwd)
    return out.splitlines() if rc == 0 else []


def suggest_message(cwd=None):
    _, d, _ = G(["diff", "--cached", "--stat"], cwd)
    _, p, _ = G(["diff", "--cached", "-U1"], cwd)
    q = "Write ONE git commit message (imperative mood, max 70 chars, no quotes, no period) for these staged changes.\n\n%s\n\n%s" % (d[:1200], p[:3500])
    return ai.ask(q, "Reply with only the commit message.").strip().splitlines()[0].strip("`\"' ")[:100]


def ask_repo(question, cwd=None):
    return ai.ask("You are a senior engineer helping with this project. Use only this context; say what you cannot tell.\n\n%s\n\nQuestion: %s" % (dt.project_context(cwd), question), "Be concrete and short. Give commands when useful.")


# ── plain commands ──
def cli(a):
    cwd = os.getcwd()
    if not dt.in_repo(cwd):
        print("✖ This folder is not a git repository. Run:  git init"); return 1
    s = state(cwd)
    if a.cmd == "status":
        print("%s %s%s" % (ICO("branch"), s["branch"], ("  ↑%d ↓%d" % (s["ahead"], s["behind"])) if s["upstream"] else "  (no upstream)"))
        print("  staged %d · modified %d · untracked %d%s" % (len(s["staged"]), len(s["unstaged"]), len(s["untracked"]), " · CONFLICTS %d" % len(s["conflicts"]) if s["conflicts"] else ""))
        return 0
    if a.cmd == "advise":
        for lvl, text, _ in advise(s, cwd):
            print("  %s %s" % ({"bad": "✖", "warn": "⚠", "info": "▸", "ok": "✔"}[lvl], text))
        return 0
    if a.cmd == "commit":
        if a.all:
            G(["add", "-A"], cwd)
        sec = staged_secrets(cwd)
        if sec and not a.force_secrets:
            print("✖ possible secret in: %s. Unstage it, or use --force-secrets if you are sure." % ", ".join(sec)); return 1
        msg = a.message
        if not msg:
            try:
                msg = suggest_message(cwd); print("AI suggests: %s" % msg)
            except ai.AIError as e:
                print("✖ give a message with -m (%s)" % e); return 1
        rc, out, err = G(["commit", "-m", msg], cwd)
        print((out or err).strip().splitlines()[0] if (out or err).strip() else ""); return rc
    if a.cmd == "push":
        if s["behind"] and not a.no_check:
            print("✖ the remote has %d commit(s) you do not have. Pull first:  git pull --rebase" % s["behind"]); return 1
        args = ["push"] + ([] if s["upstream"] else ["-u", "origin", s["branch"]])
        rc, out, err = G(args, cwd); print((out + err).strip()); return rc
    if a.cmd == "force":
        lost = force_info(s["branch"], cwd)
        print("A force-push replaces origin/%s with your version." % s["branch"])
        print("Commits on the remote that would be LOST: %d" % len(lost))
        for l in lost[:8]:
            print("   - " + l)
        if s["branch"] in PROTECTED:
            print("⚠ %s is a protected-looking branch name." % s["branch"])
        typed = a.confirm if a.confirm is not None else (input("Type the branch name to force-push: ").strip() if sys.stdin.isatty() else "")
        if typed != s["branch"]:
            print("✖ cancelled (name did not match)"); return 1
        rc, out, err = G(["push", "--force-with-lease"], cwd); print((out + err).strip()); return rc
    if a.cmd == "merge":
        if not a.args:
            print("✖ which branch? gitx merge <branch>"); return 2
        ok, lines, conflicts = merge_check(a.args[0], cwd)
        print("\n".join(lines))
        if conflicts:
            print("✖ would conflict in:\n   " + "\n   ".join(conflicts)); return 1
        print("✔ no conflicts predicted")
        if a.check:
            return 0
        if not (a.yes or (sys.stdin.isatty() and input("Merge now? [y/N] ").lower().startswith("y"))):
            print("cancelled"); return 1
        rc, out, err = G(["merge", "--no-edit", a.args[0]], cwd); print((out + err).strip().splitlines()[-1] if (out + err).strip() else ""); return rc
    if a.cmd == "ask":
        try:
            print(ask_repo(" ".join(a.args), cwd)); return 0
        except ai.AIError as e:
            print("✖ %s" % e); return 1
    return 2


def main():
    argv = sys.argv[1:]
    nhelp.maybe_help("gitx", argv)
    ap = argparse.ArgumentParser(prog="gitx", add_help=False)
    ap.add_argument("cmd", nargs="?"); ap.add_argument("args", nargs="*")
    ap.add_argument("-m", "--message"); ap.add_argument("-a", "--all", action="store_true"); ap.add_argument("--check", action="store_true")
    ap.add_argument("--yes", action="store_true"); ap.add_argument("--confirm"); ap.add_argument("--no-check", action="store_true"); ap.add_argument("--force-secrets", action="store_true")
    a = ap.parse_args(argv)
    if not a.cmd:
        a.cmd = "advise"                    # bare `gitx` tells you what to do next
    return cli(a)


if __name__ == "__main__":
    sys.exit(main())
