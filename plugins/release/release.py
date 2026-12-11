"""release: tag and publish a GitHub release with notes from your commits."""
import argparse
import re
import sys

from nebula_core import ai, devtools as dt, help as nhelp


def notes(prev, commits, version):
    raw = "\n".join("- " + c for c in commits)
    try:
        return ai.ask("Write release notes for version %s from these commit subjects. Group into 'What's new', 'Improvements', 'Fixes' (skip empty groups). "
                      "Plain language for users, one line each, no commit hashes, no emojis. Output markdown only.\n\n%s" % (version, raw), "You write clear release notes.").strip()
    except ai.AIError:
        return "## Changes since %s\n\n%s" % (prev or "the start", raw)


def main():
    argv = sys.argv[1:]
    nhelp.maybe_help("release", argv)
    ap = argparse.ArgumentParser(prog="release", add_help=False)
    ap.add_argument("version", nargs="?"); ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--pre", action="store_true")
    ap.add_argument("--draft", action="store_true"); ap.add_argument("--yes", action="store_true"); ap.add_argument("--confirm")
    a = ap.parse_args(argv)
    if not a.version:
        print("✖ which version? e.g.  release 1.4.0   (see: release --help)"); return 2
    if not dt.in_repo():
        print("✖ not a git repository"); return 1
    ver = a.version.lstrip("v")
    if not re.match(r"^\d+\.\d+\.\d+([-.][0-9A-Za-z.]+)?$", ver):
        print("✖ version should look like 1.4.0"); return 2
    tag = "v" + ver
    root = dt.repo_root()
    slug = dt.remote_slug(root)
    problems = []
    if dt.git(["status", "--porcelain"], root)[1].strip():
        problems.append("you have uncommitted changes (commit or stash them first)")
    if dt.git(["rev-parse", "-q", "--verify", "refs/tags/" + tag], root)[0] == 0:
        problems.append("tag %s already exists" % tag)
    if not slug:
        problems.append("origin is not a GitHub remote")
    br = dt.git(["rev-parse", "--abbrev-ref", "HEAD"], root)[1].strip()
    prev = dt.git(["describe", "--tags", "--abbrev=0"], root)[1].strip() or None
    rng = "%s..HEAD" % prev if prev else "HEAD"
    commits = [l for l in dt.git(["log", "--format=%s", rng], root)[1].splitlines() if l]
    if not commits:
        problems.append("no new commits since %s" % prev)
    print("Release %s of %s\n  branch: %s%s\n  since:  %s (%d commits)" % (tag, slug or "?", br, "   ⚠ not main/master" if br not in ("main", "master") else "", prev or "the beginning", len(commits)))
    for p in problems:
        print("  ✖ %s" % p)
    if problems:
        return 1
    body = notes(prev, commits, tag)
    print("\n--- release notes ---\n%s\n---------------------" % body)
    if a.dry_run:
        print("\n(dry run: nothing was tagged or published)"); return 0
    typed = a.confirm if a.confirm is not None else ("release" if a.yes else (input('Type  release  to tag, push and publish %s: ' % tag).strip() if sys.stdin.isatty() else ""))
    if typed != "release":
        print("✖ cancelled"); return 1
    for args in (["tag", "-a", tag, "-m", "Release " + tag], ["push", "origin", tag]):
        rc, out, err = dt.git(args, root)
        if rc:
            print("✖ git %s failed:\n%s" % (" ".join(args), (err or out).strip())); return 1
    try:
        r = dt.gh("POST", "/repos/%s/releases" % slug, {"tag_name": tag, "name": tag, "body": body, "draft": a.draft, "prerelease": a.pre or "-" in ver})
    except dt.GitHubError as e:
        print("✔ tag %s pushed, but creating the GitHub release failed: %s" % (tag, e)); return 1
    print("✔ released %s\n  %s" % (tag, r["html_url"])); return 0


if __name__ == "__main__":
    sys.exit(main())
