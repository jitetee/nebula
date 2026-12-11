#!/usr/bin/env python3
"""Fast test for ci / pr / release against a mock GitHub, a mock AI and a real local git repo. Run: python3 tools/test_devops.py"""
import json, os, shutil, socket, subprocess, sys, tempfile, time

H = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = tempfile.mkdtemp()
procs, bad = [], []


def port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def ok(name, cond):
    print(("  ✔ " if cond else "  ✖ ") + name)
    if not cond:
        bad.append(name)


gp, ap = port(), port()
for script, p in (("mock_github.py", gp), ("mock_ai_server.py", ap)):
    procs.append(subprocess.Popen([sys.executable, os.path.join(H, "tools", script), str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
time.sleep(1)
os.makedirs(os.path.join(T, "home", ".ant"))
open(os.path.join(T, "home", ".ant", "config.json"), "w").write('{"provider":"generic","model":"mock","keys":{"generic":"k"},"baseUrl":"http://127.0.0.1:%d/v1"}' % ap)
ENV = dict(os.environ, NEBULA_HOME=H, NEBULA_CFG=os.path.join(T, "cfg"), HOME=os.path.join(T, "home"), GITHUB_API_URL="http://127.0.0.1:%d" % gp, GITHUB_TOKEN="mocktoken",
           PYTHONPATH=os.path.join(H, "lib"), GIT_AUTHOR_NAME="T", GIT_AUTHOR_EMAIL="t@x", GIT_COMMITTER_NAME="T", GIT_COMMITTER_EMAIL="t@x")
W = os.path.join(T, "w"); BARE = os.path.join(T, "bare.git"); os.makedirs(W)


def sh(c, cwd=W):
    return subprocess.run(c, shell=True, cwd=cwd, capture_output=True, text=True, env=ENV)


def run(plugin, *a, inp=None):
    r = subprocess.run([sys.executable, os.path.join(H, "plugins", plugin, plugin + ".py"), *a], cwd=W, capture_output=True, text=True, env=ENV, input=inp, timeout=60)
    return r.returncode, r.stdout + r.stderr


try:
    sh("git init -q --bare %s -b main" % BARE)
    sh("git init -q -b main && git remote add origin https://github.com/mockuser/hello.git && git config remote.origin.pushurl %s" % BARE)
    open(os.path.join(W, "a.txt"), "w").write("1\n"); sh("git add -A; git commit -qm 'initial'; git tag v1.0.0; git push -q origin main")
    rc, o = run("ci"); ok("ci lists runs, newest failed -> exit 1", rc == 1 and "✖" in o and "✔" in o and "ci why" in o)
    rc, o = run("ci", "why"); ok("ci why: failed step, annotation and log line", "run tests" in o and "expected 200 got 500" in o and "FAILED test_login" in o)
    rc, o = run("ci", "ask"); ok("ci ask uses the AI backend", rc == 0 and "MOCK" in o)
    rc, o = run("ci", "rerun", "--yes"); ok("ci rerun", rc == 0 and "re-running" in o)
    rc, o = run("ci", "run", "full-suite.yml"); ok("ci run (workflow_dispatch)", rc == 0 and "started" in o)
    rc, o = run("pr", "new"); ok("pr refuses to run on the base branch", rc != 0 and "main" in o)
    sh("git switch -q -c feat"); open(os.path.join(W, "b.txt"), "w").write("2\n"); sh("git add -A; git commit -qm 'add b'")
    rc, o = run("pr", "describe"); ok("pr describe prints a title and body, opens nothing", rc == 0 and "TITLE:" in o and "Summary" in o or "Changes" in o)
    rc, o = run("pr", "new"); ok("pr new asks first (no tty = cancelled)", rc != 0 and "cancelled" in o)
    rc, o = run("pr", "new", "--yes", "--draft"); ok("pr new pushes the branch and opens the PR", rc == 0 and "pull request #8" in o and "feat" in sh("git branch --list", BARE).stdout)
    rc, o = run("pr", "checks"); ok("pr checks", rc == 0 and "✖ ci / checks" in o)
    sh("git switch -q main; git merge -q feat; git push -q origin main")
    rc, o = run("release", "1.1.0", "--dry-run"); ok("release dry run shows the notes and tags nothing", rc == 0 and "dry run" in o and "v1.1.0" not in sh("git tag").stdout)
    open(os.path.join(W, "dirty.txt"), "w").write("x")
    rc, o = run("release", "1.1.0", "--yes"); ok("release refuses a dirty tree", rc != 0 and "uncommitted" in o)
    os.remove(os.path.join(W, "dirty.txt"))
    rc, o = run("release", "1.0.0", "--yes"); ok("release refuses an existing tag", rc != 0 and "already exists" in o)
    rc, o = run("release", "1.1.0"); ok("release asks for typed confirmation (no tty = cancelled)", rc != 0 and "cancelled" in o and "v1.1.0" not in sh("git tag").stdout)
    rc, o = run("release", "1.1.0", "--yes"); ok("release tags, pushes and publishes", rc == 0 and "releases/tag/v1.1.0" in o and "v1.1.0" in sh("git tag", BARE).stdout)
    rc, o = run("release", "banana"); ok("bad version is explained", rc != 0 and "1.4.0" in o)
finally:
    for p in procs:
        p.terminate()
    shutil.rmtree(T, ignore_errors=True)
print("\n  %s" % ("all passed" if not bad else "%d failed: %s" % (len(bad), "; ".join(bad))))
sys.exit(1 if bad else 0)
