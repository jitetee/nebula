"""repo: GitHub repositories with full CRUD, as a full-screen app (mouse/touch) and as plain commands."""
import argparse
import os
import shutil
import subprocess
import sys
import webbrowser

from nebula_core import ai, devtools as dt, help as nhelp

ICO = icons.get


def me():
    return dt.gh("GET", "/user")["login"]


def full(name):
    return name if "/" in name else "%s/%s" % (me(), name)


def whoami_info():
    u, hd = dt.gh("GET", "/user", want_headers=True)
    h = {k.lower(): v for k, v in hd.items()}
    scopes = h.get("x-oauth-scopes")
    return {"login": u["login"], "name": u.get("name") or "", "scopes": scopes, "expires": h.get("github-authentication-token-expiration"),
            "kind": "classic token" if scopes is not None else "fine-grained token", "rate": h.get("x-ratelimit-remaining"), "source": dt.token()[1]}


def list_repos(limit=300):
    out, page = [], 1
    while len(out) < limit:
        r = dt.gh("GET", "/user/repos?per_page=100&sort=updated&page=%d" % page)
        out += r
        if len(r) < 100:
            break
        page += 1
    return out


def create_repo(name, desc="", private=False, readme=False, gitignore="", license_=""):
    body = {"name": name, "description": desc, "private": private, "auto_init": bool(readme or gitignore or license_)}
    if gitignore:
        body["gitignore_template"] = gitignore
    if license_:
        body["license_template"] = license_
    return dt.gh("POST", "/user/repos", body)


def edit_repo(slug, **kw):
    return dt.gh("PATCH", "/repos/" + slug, {k: v for k, v in kw.items() if v is not None})


def delete_repo(slug):
    dt.gh("DELETE", "/repos/" + slug)


def branches(slug):
    return dt.gh("GET", "/repos/%s/branches?per_page=100" % slug)


def pulls(slug):
    return dt.gh("GET", "/repos/%s/pulls?state=open&per_page=50" % slug)


def merge_check(slug, n):
    """(ok, summary lines, warnings) before merging pull request n."""
    pr = dt.gh("GET", "/repos/%s/pulls/%s" % (slug, n))
    lines = ["#%s  %s" % (pr["number"], pr["title"]), "%s → %s" % (pr["head"]["ref"], pr["base"]["ref"]),
             "%s commit(s), %s file(s), +%s −%s" % (pr.get("commits", "?"), pr.get("changed_files", "?"), pr.get("additions", "?"), pr.get("deletions", "?"))]
    warn, ok = [], True
    ms = pr.get("mergeable_state")
    if pr.get("mergeable") is False or ms == "dirty":
        ok = False; warn.append("It has merge conflicts. Resolve them first (gitx can help).")
    elif ms == "blocked":
        ok = False; warn.append("Blocked: required checks or reviews are missing.")
    elif ms == "behind":
        warn.append("The branch is behind %s: consider updating it first." % pr["base"]["ref"])
    elif ms == "unstable":
        warn.append("Some checks are failing.")
    if pr.get("state") != "open":
        ok = False; warn.append("It is not open.")
    return ok, lines, warn


def merge_pr(slug, n, method="merge"):
    return dt.gh("PUT", "/repos/%s/pulls/%s/merge" % (slug, n), {"merge_method": method})


def say(msg):
    print(msg)


# ── plain commands ──
def need_login():
    if not dt.token()[0]:
        print("✖ Not logged in to GitHub. Run:  repo login")
        return True
    return False


def login(tok=None):
    import getpass
    t = tok or (getpass.getpass("Paste a GitHub token (input hidden): ") if sys.stdin.isatty() else sys.stdin.readline().strip())
    if not t:
        print("✖ Nothing entered"); return 1
    try:
        u = dt.gh("GET", "/user", tok=t)
    except dt.GitHubError as e:
        print("✖ %s" % e); return 1
    dt.save_token(t)
    print("✔ Logged in as %s. Token saved (mode 600) in Nebula's data folder." % u["login"])
    return 0


def cmd_whoami():
    try:
        w = whoami_info()
    except dt.GitHubError as e:
        print("✖ %s" % e); return 1
    print("✔ %s%s" % (w["login"], " (%s)" % w["name"] if w["name"] else ""))
    print("  token: %s from %s" % (w["kind"], w["source"]))
    if w["scopes"] is not None:
        print("  scopes: %s" % (w["scopes"] or "(none)"))
        if "delete_repo" not in w["scopes"]:
            print("  note: no delete_repo scope, so `repo delete` will be refused")
    if w["expires"]:
        print("  expires: %s" % w["expires"])
    return 0


def fmt_repo(r):
    return "%s %-28s %-7s ★%-4s %s" % ("🔒" if r["private"] else "  ", r["full_name"], "private" if r["private"] else "public", r["stargazers_count"], (r.get("description") or "")[:40])


def main_cli(a):
    c = a.cmd
    if c == "login":
        return login(a.args[0] if a.args else None)
    if c == "logout":
        print("✔ token removed" if dt.forget_token() else "(no saved token)"); return 0
    if need_login():
        return 1
    try:
        if c == "whoami":
            return cmd_whoami()
        if c == "list":
            for r in list_repos():
                print(fmt_repo(r))
            return 0
        if c == "view":
            r = dt.gh("GET", "/repos/" + full(a.args[0]))
            print("%s\n  %s\n  %s · default branch %s · ★%s · forks %s · issues %s%s\n  %s" % (r["full_name"], r.get("description") or "(no description)",
                  "private" if r["private"] else "public", r["default_branch"], r["stargazers_count"], r["forks_count"], r["open_issues_count"],
                  " · ARCHIVED" if r["archived"] else "", r["html_url"]))
            return 0
        if c == "create":
            r = create_repo(a.args[0], a.desc or "", a.private, a.readme)
            print("✔ created %s\n  %s" % (r["full_name"], r["html_url"])); return 0
        if c == "edit":
            slug = full(a.args[0])
            r = edit_repo(slug, description=a.desc, private=True if a.private else (False if a.public else None), homepage=a.homepage, name=a.rename)
            print("✔ updated %s" % r["full_name"]); return 0
        if c == "archive":
            r = edit_repo(full(a.args[0]), archived=not a.undo)
            print("✔ %s is now %s" % (r["full_name"], "active" if a.undo else "archived (read-only)")); return 0
        if c == "delete":
            slug = full(a.args[0])
            typed = a.confirm
            if typed is None and sys.stdin.isatty():
                print("This permanently deletes %s, including issues and pull requests." % slug)
                typed = input("Type the full name to confirm: ").strip()
            if typed != slug:
                print("✖ cancelled (the name did not match)"); return 1
            delete_repo(slug); print("✔ deleted %s" % slug); return 0
        if c == "prs":
            for p in pulls(full(a.args[0])):
                print("#%-4s %-40s %s → %s  by %s" % (p["number"], p["title"][:40], p["head"]["ref"], p["base"]["ref"], p["user"]["login"]))
            return 0
        if c == "merge":
            slug, n = full(a.args[0]), a.args[1]
            ok, lines, warn = merge_check(slug, n)
            print("\n".join(lines))
            for w in warn:
                print("  ⚠ " + w)
            if not ok:
                print("✖ not merging"); return 1
            if not (a.yes or (sys.stdin.isatty() and input("Merge now? [y/N] ").lower().startswith("y"))):
                print("cancelled"); return 1
            merge_pr(slug, n, "squash" if a.squash else "rebase" if a.rebase else "merge"); print("✔ merged #%s" % n); return 0
        if c == "ask":
            q = " ".join(a.args)
            ctx = dt.project_context()
            print(ai.ask("You are a senior engineer. Answer using only this project context.\n\n%s\n\nQuestion: %s" % (ctx, q), "Be concrete and short."))
            return 0
    except dt.GitHubError as e:
        print("✖ %s" % e); return 1
    except ai.AIError as e:
        print("✖ %s" % e); return 1
    except IndexError:
        print("✖ missing argument. See: repo --help"); return 2
    return 2


def main():
    argv = sys.argv[1:]
    nhelp.maybe_help("repo", argv)
    ap = argparse.ArgumentParser(prog="repo", add_help=False)
    ap.add_argument("cmd", nargs="?")
    ap.add_argument("args", nargs="*")
    ap.add_argument("--desc"); ap.add_argument("--private", action="store_true"); ap.add_argument("--public", action="store_true")
    ap.add_argument("--readme", action="store_true"); ap.add_argument("--homepage"); ap.add_argument("--rename")
    ap.add_argument("--undo", action="store_true"); ap.add_argument("--confirm"); ap.add_argument("--yes", action="store_true")
    ap.add_argument("--squash", action="store_true"); ap.add_argument("--rebase", action="store_true")
    a = ap.parse_args(argv)
    if not a.cmd:
        print(nhelp.render("repo", color=sys.stdout.isatty()) or "repo list | create | edit | delete | login"); return 0
    return main_cli(a)


if __name__ == "__main__":
    sys.exit(main())
