"""ci: GitHub Actions in the terminal."""
import argparse
import re
import sys
import time

from nebula_core import ai, devtools as dt, help as nhelp

MARK = {"success": "✔", "failure": "✖", "cancelled": "○", "skipped": "○", "timed_out": "✖", None: "…"}


def ago(iso):
    try:
        t = time.mktime(time.strptime(iso, "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
    except (ValueError, TypeError):
        return ""
    d = max(0, time.time() - t)
    return "%dm ago" % (d // 60) if d < 3600 else "%dh ago" % (d // 3600) if d < 86400 else "%dd ago" % (d // 86400)


def slug(a):
    s = a.repo or dt.remote_slug()
    if not s:
        raise dt.GitHubError(0, "Not a GitHub repository here. Run it inside one, or pass --repo owner/name.")
    return s


def runs(s, n=6):
    return dt.gh("GET", "/repos/%s/actions/runs?per_page=%d" % (s, n))["workflow_runs"]


def pick(s, rid):
    rs = runs(s, 10)
    if rid:
        return next((r for r in rs if str(r["id"]) == str(rid)), None) or dt.gh("GET", "/repos/%s/actions/runs/%s" % (s, rid))
    return next((r for r in rs if r.get("conclusion") not in ("success", None)), rs[0] if rs else None)


def why(s, rid):
    r = pick(s, rid)
    if not r:
        return "No runs yet.", 1
    out = ["%s run %s (%s, %s): %s" % (MARK.get(r.get("conclusion"), "…"), r["id"], r["name"], r["head_sha"][:7], r.get("display_title", ""))]
    jobs = dt.gh("GET", "/repos/%s/actions/runs/%s/jobs" % (s, r["id"]))["jobs"]
    bad = [j for j in jobs if j.get("conclusion") not in ("success", "skipped", None)]
    if not bad:
        return "\n".join(out + ["Nothing failed in this run."]), 0
    for j in bad:
        steps = [x for x in j["steps"] if x.get("conclusion") == "failure"]
        out.append("\nJob “%s” failed%s" % (j["name"], (" at step: " + ", ".join(x["name"] for x in steps)) if steps else ""))
        try:
            for an in dt.gh("GET", "/repos/%s/check-runs/%s/annotations" % (s, j["id"])):
                out.append("  [%s] %s: %s" % (an.get("annotation_level"), an.get("title") or "", (an.get("message") or "").strip()[:300]))
        except dt.GitHubError:
            pass
        try:
            log = dt.gh_text("/repos/%s/actions/jobs/%s/logs" % (s, j["id"]))
            keep = [re.sub(r"^\S+Z ", "", l) for l in log.splitlines() if re.search(r"error|fail|Error|Traceback|assert|✖|exit code", l)]
            if keep:
                out.append("  log (error lines):")
                out += ["    " + l[:200] for l in keep[-12:]]
        except dt.GitHubError as e:
            out.append("  (log not available: %s)" % e)
    out.append("\n%s" % r.get("html_url", ""))
    return "\n".join(out), 1


def main():
    argv = sys.argv[1:]
    nhelp.maybe_help("ci", argv)
    ap = argparse.ArgumentParser(prog="ci", add_help=False)
    ap.add_argument("cmd", nargs="?", default="status"); ap.add_argument("args", nargs="*")
    ap.add_argument("--repo"); ap.add_argument("--ref", default="main"); ap.add_argument("--timeout", type=int, default=900); ap.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    try:
        s = slug(a)
        if a.cmd in ("status", "runs"):
            rs = runs(s)
            for r in rs:
                print("%s %-9s %-7s %-12s %-8s %s" % (MARK.get(r.get("conclusion"), "…"), r["head_sha"][:7], r["event"], r["head_branch"][:12], ago(r.get("created_at")), (r.get("display_title") or "")[:40]))
            if rs and rs[0].get("conclusion") == "failure":
                print("\n  The newest run failed. See why:  ci why")
            return 1 if rs and rs[0].get("conclusion") == "failure" else 0
        if a.cmd == "why":
            text, rc = why(s, a.args[0] if a.args else None); print(text); return rc
        if a.cmd == "ask":
            text, _ = why(s, a.args[0] if a.args else None)
            print(ai.ask("A GitHub Actions run failed. Explain the most likely cause in plain words and give the exact fix (commands or the line to change). Use only this.\n\n%s\n\n%s" % (text, dt.project_context()), "Be concrete and short."))
            return 0
        if a.cmd == "rerun":
            r = pick(s, a.args[0] if a.args else None)
            if not (a.yes or (sys.stdin.isatty() and input("Re-run the failed jobs of run %s? [y/N] " % r["id"]).lower().startswith("y"))):
                print("cancelled"); return 1
            dt.gh("POST", "/repos/%s/actions/runs/%s/rerun-failed-jobs" % (s, r["id"])); print("✔ re-running failed jobs of run %s" % r["id"]); return 0
        if a.cmd == "watch":
            end, last = time.time() + a.timeout, None
            while time.time() < end:
                r = runs(s, 1)[0]
                st = "%s %s" % (r["status"], r.get("conclusion") or "")
                if st != last:
                    print("%s  %s %s" % (time.strftime("%H:%M:%S"), r["head_sha"][:7], st.strip())); last = st
                if r["status"] == "completed":
                    print("%s %s" % (MARK.get(r.get("conclusion"), "…"), "passed" if r.get("conclusion") == "success" else "FAILED: run  ci why")); return 0 if r.get("conclusion") == "success" else 1
                time.sleep(10)
            print("… still running after %ds" % a.timeout); return 2
        if a.cmd == "run":
            if not a.args:
                print("✖ which workflow? ci run <file.yml>"); return 2
            dt.gh("POST", "/repos/%s/actions/workflows/%s/dispatches" % (s, a.args[0]), {"ref": a.ref}); print("✔ started %s on %s" % (a.args[0], a.ref)); return 0
        print("✖ unknown: ci %s  (see: ci --help)" % a.cmd); return 2
    except dt.GitHubError as e:
        print("✖ %s" % e); return 1
    except ai.AIError as e:
        print("✖ %s" % e); return 1


if __name__ == "__main__":
    sys.exit(main())
