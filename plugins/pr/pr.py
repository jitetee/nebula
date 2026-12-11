"""pr: open a pull request with an AI-written title and description."""
import argparse
import sys

from nebula_core import ai, devtools as dt, help as nhelp

SYS = "You write pull request descriptions for busy reviewers. Plain, specific, no fluff, no emojis."


def gather(base):
    root = dt.repo_root()
    _, log, _ = dt.git(["log", "--format=%s", "%s..HEAD" % base], root)
    _, stat, _ = dt.git(["diff", "--stat", "%s...HEAD" % base], root)
    _, patch, _ = dt.git(["diff", "-U1", "%s...HEAD" % base], root)
    return [l for l in log.splitlines() if l], stat.strip(), patch[:6000]


def write(base):
    commits, stat, patch = gather(base)
    if not commits:
        return None
    fallback_title = commits[-1] if len(commits) == 1 else "%s (+%d more)" % (commits[-1], len(commits) - 1)
    fallback_body = "## Changes\n" + "\n".join("- " + c for c in reversed(commits)) + "\n\n```\n" + stat + "\n```"
    try:
        out = ai.ask("Write a pull request title and description for these changes.\nFirst line: the title (max 70 chars, imperative). Then a blank line, then markdown with: "
                     "## Summary (2-4 bullets), ## Changes (by area), ## Testing (what to check).\n\nCOMMITS:\n%s\n\nDIFFSTAT:\n%s\n\nPATCH (trimmed):\n%s" % ("\n".join(commits), stat, patch), SYS)
        title, _, body = out.strip().partition("\n")
        return title.strip(" #*`\"'")[:100] or fallback_title, body.strip() or fallback_body
    except ai.AIError:
        return fallback_title, fallback_body


def main():
    argv = sys.argv[1:]
    nhelp.maybe_help("pr", argv)
    ap = argparse.ArgumentParser(prog="pr", add_help=False)
    ap.add_argument("cmd", nargs="?", default="new"); ap.add_argument("args", nargs="*")
    ap.add_argument("--base", default="main"); ap.add_argument("--draft", action="store_true"); ap.add_argument("--yes", action="store_true"); ap.add_argument("--title")
    a = ap.parse_args(argv)
    if not dt.in_repo():
        print("✖ not a git repository"); return 1
    s = dt.remote_slug()
    _, br, _ = dt.git(["rev-parse", "--abbrev-ref", "HEAD"]); br = br.strip()
    try:
        if a.cmd in ("new", "describe"):
            if br == a.base:
                print("✖ you are on %s. Make a branch first (gitx → b), commit, then run pr new." % a.base); return 1
            tb = write(a.base)
            if not tb:
                print("✖ no commits on %s that are not on %s yet" % (br, a.base)); return 1
            title, body = a.title or tb[0], tb[1]
            print("TITLE: %s\n\n%s\n" % (title, body))
            if a.cmd == "describe":
                return 0
            if not s:
                print("✖ origin is not a GitHub remote"); return 1
            if not (a.yes or (sys.stdin.isatty() and input("Open this pull request%s? [y/N] " % (" as a DRAFT" if a.draft else "")).lower().startswith("y"))):
                print("cancelled"); return 1
            if dt.git(["rev-parse", "--abbrev-ref", "@{u}"])[0] != 0:
                rc, out, err = dt.git(["push", "-u", "origin", br])
                if rc:
                    print("✖ push failed:\n%s" % (err or out).strip()); return 1
                print("✔ pushed %s" % br)
            r = dt.gh("POST", "/repos/%s/pulls" % s, {"title": title, "head": br, "base": a.base, "body": body, "draft": a.draft})
            print("✔ pull request #%s: %s" % (r["number"], r["html_url"])); return 0
        if a.cmd == "checks":
            n = a.args[0] if a.args else None
            sha = dt.git(["rev-parse", "HEAD"])[1].strip()
            if n:
                sha = dt.gh("GET", "/repos/%s/pulls/%s" % (s, n))["head"]["sha"] if "sha" in dt.gh("GET", "/repos/%s/pulls/%s" % (s, n)).get("head", {}) else sha
            for c in dt.gh("GET", "/repos/%s/commits/%s/check-runs" % (s, sha))["check_runs"]:
                print("%s %s" % ({"success": "✔", "failure": "✖"}.get(c.get("conclusion"), "…"), c["name"]))
            return 0
        print("✖ unknown: pr %s" % a.cmd); return 2
    except dt.GitHubError as e:
        print("✖ %s" % e); return 1


if __name__ == "__main__":
    sys.exit(main())
