#!/usr/bin/env python3
"""GUI and dev-plugin tests: drives every full-screen app in a pseudo-terminal and the dev plugins against mock GitHub / Firebase / AI.
   python3 tools/test_gui.py        (needs: pip install pyte; the player test also needs mpv and is skipped without it)"""
import json, os, shutil, socket, subprocess, sys, tempfile, time

H = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(H, "tools"))
from drive import Session  # noqa

T = tempfile.mkdtemp(prefix="nebgui")
PASS = FAIL = 0
procs = []


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


CUR = [""]


def ok(name, cond, detail=None):
    global PASS, FAIL
    PASS += bool(cond); FAIL += (not cond)
    print(("  ✔ " if cond else "  ✖ ") + name)
    if not cond and os.environ.get("GITHUB_ACTIONS"):
        d = ""
        try:
            d = detail() if callable(detail) else (detail or "")
        except Exception as e:
            d = "detail failed: %s" % e
        d = d.replace("%", "%25").replace("\r", "").replace("\n", "%0A")[:1500]
        print("::error title=GUI test failed::%s: %s%%0A%s" % (CUR[0], name, d))


def section(t):
    CUR[0] = t
    print("\n" + t)


def until(fn, secs=6):
    end = time.time() + secs
    while time.time() < end:
        try:
            if fn():
                return True
        except Exception:
            pass
        time.sleep(0.2)
    try:
        return bool(fn())
    except Exception:
        return False


def start(*a):
    p = subprocess.Popen(list(a), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); procs.append(p); return p


def gone(s, secs=6):
    end = time.time() + secs
    while time.time() < end:
        s.pump(0.2)
        if not s.alive():
            return True
    return False


def seen(s, text, secs=6):
    """Poll the screen for text (slow phones and busy CI need a moment)."""
    end = time.time() + secs
    while time.time() < end:
        if text in s.text():
            return True
        s.pump(0.2)
    return text in s.text()


def idle(s, secs=15):
    """Wait until Jarvis is not working on a request (so the next one is not ignored)."""
    end = time.time() + secs
    while time.time() < end:
        s.pump(0.3)
        t = s.text()
        if "Thinking" not in t and "Working" not in t and "wants to act" not in t:
            return True
    return False


def base_env(extra=None):
    e = dict(NEBULA_CFG=os.path.join(T, "cfg"), NEBULA_HOME=H, HOME=os.path.join(T, "home"), PYTHONPATH=":".join([os.path.join(H, "lib"), os.path.join(H, "apps/gui")] + [os.path.join(H, "plugins", p) for p in ("repo", "gitx", "fire", "accounts", "project")]),
             GIT_AUTHOR_NAME="T", GIT_AUTHOR_EMAIL="t@x", GIT_COMMITTER_NAME="T", GIT_COMMITTER_EMAIL="t@x")
    e.update(extra or {})
    return e


os.makedirs(os.path.join(T, "home", ".ant"), exist_ok=True)
PY = sys.executable
try:
    section("Files")
    ft = os.path.join(T, "ft")
    for d in ("Documents", "Music", "Pictures"):
        os.makedirs(os.path.join(ft, d))
    open(os.path.join(ft, "notes.txt"), "w").write("hello"); open(os.path.join(ft, "Documents", "a.md"), "w").write("x")
    env = base_env()
    s = Session([PY, "-m", "nebula_gui.files", ft], cols=100, rows=28, env=env, cwd=ft)
    ok("lists folders and files", seen(s, "Documents/") and seen(s, "notes.txt"))
    s.keys("j"); s.keys("j"); s.keys(" "); ok("space ticks a row", seen(s, "1 selected"))
    s.click(30, 4, 0.05); s.click(30, 4); ok("double-tap opens a folder", seen(s, "a.md"), lambda: "screen:\n" + "\n".join(s.lines()[:9]))
    s.keys("\x7f"); s.keys("n"); s.keys("fresh.txt"); s.keys("\r"); ok("new file", until(lambda: os.path.exists(os.path.join(ft, "fresh.txt"))))
    s.keys("d"); s.keys("\r"); ok("delete goes to the trash", until(lambda: not os.path.exists(os.path.join(ft, "fresh.txt")) and any(f.endswith(".info") for f in os.listdir(os.path.join(T, "cfg", "trash")))))
    s.keys("t"); s.keys("R"); ok("restore from trash", until(lambda: os.path.exists(os.path.join(ft, "fresh.txt"))))
    s.keys("\x7f"); s.keys("/"); s.keys("note"); s.keys("\r"); ok("filter", seen(s, "notes.txt") and not s.has("Documents/"))
    s.keys("?"); ok("help pager", seen(s, "Files help")); s.keys("q"); s.keys("q"); s.keys("q"); ok("q quits", gone(s)); s.close()
    n = Session([PY, "-m", "nebula_gui.files", ft], cols=56, rows=26, env=env, cwd=ft); ok("phone width renders", seen(n, "Files") and seen(n, "notes.txt")); n.close()

    section("Monitor")
    s = Session([PY, "-m", "nebula_gui.monitor"], cols=64, rows=26, env=env, wait=2.0)
    ok("overview", seen(s, "CPU") and seen(s, "Memory")); s.keys("\t"); ok("processes tab", seen(s, "COMMAND")); s.keys("5"); ok("nebula tab", seen(s, "Version"))
    s.keys("q"); ok("q quits", gone(s)); s.close()

    section("Launcher")
    s = Session([PY, "-m", "nebula_gui.launcher"], cols=56, rows=26, env=env)
    ok("tiles", seen(s, "Files") and seen(s, "Download") and seen(s, "GitHub") and seen(s, "Firebase") and seen(s, "Shell")); s.keys("q"); ok("q quits", gone(s)); s.close()

    if shutil.which("mpv"):
        section("Player")
        mus = os.path.join(T, "mus"); os.makedirs(mus)
        import wave, struct, math
        for nme, f in (("Alpha Song", 440), ("Beta Song", 523)):
            w = wave.open(os.path.join(mus, nme + ".wav"), "w"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
            w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * f * i / 22050))) for i in range(22050 * 6))); w.close()
        s = Session([PY, "-m", "nebula_gui.player", mus], cols=64, rows=24, env=base_env({"NEBULA_PLAYER_AO": "null"}), wait=2.0)
        ok("library", seen(s, "Alpha Song") and seen(s, "2 tracks")); s.keys("\r", 1.5); ok("playback starts", seen(s, "Alpha Song") and not s.has("Nothing playing"))
        ok("progress advances", until(lambda: (s.pump(0.3) or True) and any(x in s.text() for x in ("0:01", "0:02", "0:03")), 8))
        s.keys("+", 0.4); ok("volume", seen(s, "75%")); s.keys("\t", 0.4); ok("queue tab", seen(s, "Queue (2)")); s.keys("q"); ok("q quits", gone(s, 8)); s.close()
    else:
        print("\nPlayer: skipped (mpv not installed)")

    section("svn (mock yt-dlp)")
    sh = os.path.join(T, "svnhome"); os.makedirs(os.path.join(sh, "storage", "movies"))
    e = base_env({"HOME": sh, "NEBULA_SVN_YTDLP": "%s %s" % (PY, os.path.join(H, "tools", "mock_ytdlp.py"))})
    URL = "https://youtube.com/shorts/6xhyB8Hlznc?si=e_Wmk5RLZ-I4FYkC"
    s = Session([PY, "-m", "nebula_gui.svn", URL], cols=56, rows=24, env=e, wait=2.0)
    ok("found card", seen(s, "Found it") and seen(s, "Mock Video Title")); s.keys("\r"); ok("type step", seen(s, "What do you want to save?"))
    s.keys("1"); ok("quality list", seen(s, "1080p") and seen(s, "720p")); s.keys("j"); s.keys("j"); s.keys("\r"); ok("save-to step", seen(s, "Where should it go?"))
    s.keys("\r", 0.8); ok("done screen", seen(s, "Saved", 20))
    ok("mp4 written", until(lambda: any(f.endswith(".mp4") for r, _, fs in os.walk(sh) for f in fs))); s.keys("q"); gone(s); s.close()
    s = Session([PY, "-m", "nebula_gui.svn", "https://instagram.com/p/private123"], cols=56, rows=24, env=e, wait=2.0)
    ok("private link gives a friendly error", seen(s, "needs a login")); s.close()
    out = subprocess.run([PY, "-m", "nebula_gui.svn", URL, "-a", "-o", os.path.join(T, "aud")], env=dict(os.environ, **e), capture_output=True, text=True, timeout=60)
    ok("non-interactive audio (-a)", out.returncode == 0 and any(f.endswith(".mp3") for f in os.listdir(os.path.join(T, "aud"))), lambda: "rc=%s\nout=%s\nerr=%s" % (out.returncode, out.stdout[-500:], out.stderr[-500:]))

    section("repo (mock GitHub)")
    gp = free_port(); start(PY, os.path.join(H, "tools", "mock_github.py"), str(gp)); time.sleep(1)
    re_ = base_env({"GITHUB_API_URL": "http://127.0.0.1:%d" % gp, "GITHUB_TOKEN": "", "GH_TOKEN": ""})

    def run(script, *a, cwd=None, env_=None, inp=None):
        r = subprocess.run([PY, os.path.join(H, "plugins", script, script + ".py"), *a], cwd=cwd or T, capture_output=True, text=True, env=dict(os.environ, **(env_ or re_)), input=inp, timeout=60)
        return r.returncode, r.stdout + r.stderr
    rc, o = run("repo", "list"); ok("not logged in is explained", rc != 0 and "repo login" in o)
    rc, o = run("repo", "login", "badtoken"); ok("bad token rejected", rc != 0)
    rc, o = run("repo", "login", "mocktoken"); ok("login", rc == 0 and "mockuser" in o)
    ok("token file is private (600)", oct(os.stat(os.path.join(T, "cfg", "auth", "github")).st_mode & 0o777) == "0o600")
    rc, o = run("repo", "whoami"); ok("whoami shows scopes", "delete_repo" in o)
    rc, o = run("repo", "create", "newrepo", "--private", "--desc", "x"); ok("create", rc == 0)
    rc, o = run("repo", "edit", "newrepo", "--desc", "Changed", "--public"); rc2, o2 = run("repo", "view", "newrepo"); ok("edit", rc == 0 and "Changed" in o2)
    rc, o = run("repo", "delete", "newrepo", "--confirm", "wrong"); ok("delete refused on wrong name", rc != 0)
    rc, o = run("repo", "delete", "newrepo", "--confirm", "mockuser/newrepo"); ok("delete with typed full name", rc == 0)
    rc, o = run("repo", "merge", "hello", "7", "--yes"); ok("PR merge with checks", rc == 0 and "merged #7" in o)
    s = Session([PY, os.path.join(H, "plugins/repo/repo.py")], cols=100, rows=26, env=dict(os.environ, **re_), wait=2.0)
    ok("full-screen repo list", seen(s, "hello") and seen(s, "secret")); s.keys("d"); ok("delete asks to type the full name", seen(s, "Type")); s.keys("\x1b"); s.keys("q"); s.close()

    section("gitx (real git)")
    wd = os.path.join(T, "gx"); os.makedirs(wd)
    ge = dict(os.environ, **base_env())
    def g(c, cwd=wd): return subprocess.run(c, shell=True, cwd=cwd, capture_output=True, text=True, env=ge)
    g("git init -q --bare remote.git -b main; git clone -q remote.git a; git clone -q remote.git b")
    for d in ("a", "b"):
        g("git config user.name T; git config user.email t@x", os.path.join(wd, d))
    A = os.path.join(wd, "a"); B = os.path.join(wd, "b")
    open(os.path.join(A, "f.txt"), "w").write("one\n"); g("git add -A; git commit -qm init; git push -q -u origin main", A)
    def gx(*a, cwd=A): return run("gitx", *a, cwd=cwd, env_=base_env())
    open(os.path.join(A, "f.txt"), "a").write("two\n"); g("git add f.txt", A); open(os.path.join(A, "key.txt"), "w").write("AWS=AKIAABCDEFGHIJKLMNOP\n"); g("git add key.txt", A)
    rc, o = gx("advise"); ok("advisor spots a secret in staged files", "secret" in o.lower() and "key.txt" in o)
    rc, o = gx("commit", "-m", "bad"); ok("commit refuses a secret", rc != 0)
    g("git reset -q key.txt; rm key.txt", A); rc, o = gx("commit", "-a", "-m", "add two"); ok("commit", rc == 0)
    rc, o = gx("push"); ok("push", rc == 0)
    open(os.path.join(B, "g.txt"), "w").write("g\n"); g("git pull -q; git add -A; git commit -qm bchange; git push -q", B)
    open(os.path.join(A, "h.txt"), "w").write("h\n"); gx("commit", "-a", "-m", "local"); g("git fetch -q", A)
    rc, o = gx("push"); ok("push refused when behind", rc != 0 and "Pull first" in o)
    rc, o = gx("force", "--confirm", "nope"); ok("force-push needs the typed branch name", rc != 0 and "cancelled" in o)
    g("git pull -q --rebase; git switch -q -c feat", A); open(os.path.join(A, "f.txt"), "w").write("feat\n"); g("git commit -qam f", A)
    g("git switch -q main", A); open(os.path.join(A, "f.txt"), "w").write("main\n"); g("git commit -qam m", A)
    rc, o = gx("merge", "feat", "--check"); ok("merge check predicts a conflict and changes nothing", rc != 0 and "f.txt" in o and g("git status --porcelain", A).stdout.strip() == "")

    section("fire, accounts, project (mock Firebase + AI)")
    ap = free_port(); start(PY, os.path.join(H, "tools", "mock_ai_server.py"), str(ap)); time.sleep(0.8)
    open(os.path.join(T, "home", ".ant", "config.json"), "w").write('{"provider":"generic","model":"mock","keys":{"generic":"k"},"baseUrl":"http://127.0.0.1:%d/v1"}' % ap)
    pj = os.path.join(T, "proj"); os.makedirs(os.path.join(pj, "public")); os.makedirs(os.path.join(pj, "functions"))
    json.dump({"hosting": {"public": "public"}, "firestore": {"rules": "firestore.rules"}}, open(os.path.join(pj, "firebase.json"), "w")); json.dump({"projects": {"default": "my-site-prod"}}, open(os.path.join(pj, ".firebaserc"), "w"))
    open(os.path.join(pj, "public", "index.html"), "w").write("hi"); open(os.path.join(pj, "firestore.rules"), "w").write("rules")
    g("git init -q -b main; git config user.name T; git config user.email t@x; git add -A; git commit -qm init", pj)
    fe = base_env({"GITHUB_API_URL": "http://127.0.0.1:%d" % gp, "GITHUB_TOKEN": "mocktoken", "FIREBASE_BIN": "%s %s" % (PY, os.path.join(H, "tools", "mock_firebase.py"))})
    rc, o = run("fire", "status", cwd=pj, env_=fe); ok("fire status", "dev@example.com" in o and "my-site-prod" in o and "Firestore rules" in o)
    rc, o = run("fire", "deploy", "hosting", "--yes", cwd=pj, env_=fe); ok("deploy hosting", rc == 0 and "my-site-prod.web.app" in o)
    rc, o = run("fire", "deploy", "firestore", cwd=pj, env_=fe, inp=""); ok("rules deploy needs typed confirmation", rc != 0 and "cancelled" in o)
    rc, o = run("fire", "deploy", "hosting", "--yes", cwd=pj, env_=dict(fe, MOCK_FB_LOGGED_OUT="1")); ok("deploy refuses when logged out", rc != 0 and "Not logged in" in o)
    rc, o = run("accounts", cwd=pj, env_=fe); ok("accounts checklist", "mockuser" in o and "dev@example.com" in o and "AI backend" in o)
    rc, o = run("project", "next", cwd=pj, env_=fe); ok("project next answers via the AI backend", rc == 0 and "MOCK" in o)
    s = Session([PY, os.path.join(H, "plugins/fire/fire.py")], cols=70, rows=24, env=dict(os.environ, **fe), cwd=pj, wait=2.5)
    ok("fire dashboard", seen(s, "Firebase") and seen(s, "WHAT TO DEPLOY")); s.keys("q"); s.close()

    section("Face, Jarvis, backdrop, GUI-first")
    sys.path.insert(0, os.path.join(H, "lib"))
    from nebula_core import face as nface, art as nart
    okf = True
    for st_ in ("idle", "listening", "thinking", "talking", "happy", "error"):
        for tt in (0.0, 0.7, 1.9, 4.25):
            for comp, w_ in ((False, nface.WIDTH_FULL), (True, nface.WIDTH_COMPACT)):
                rows_ = nface.render(st_, tt, comp)
                okf = okf and len(rows_) == nface.HEIGHT and all(sum(len(x) for x, _ in r) == w_ for r in rows_)
    ok("face frames are always the same size (6 states x 2 layouts)", okf)
    ok("four backdrops exist", sorted(nart.names()) == ["eye", "nebula", "planet", "robot"])
    work = os.path.join(T, "jw"); os.makedirs(work)
    je = base_env({"NEBULA_TTS_CMD": "sh -c 'sleep 3' _", "NEBULA_STT_CMD": "echo hello by voice", "NEBULA_NO_AUTH": "1", "NEBULA_VOICE": "1"})
    s = Session([PY, "-m", "nebula_gui.jarvis"], cols=60, rows=34, env=je, cwd=work, wait=2.0)
    ok("face and greeting", seen(s, "╭──────") and seen(s, "Nebula is online"))
    ok("speaks (status shows Speaking)", seen(s, "Speaking"))
    s.keys("t"); s.keys("hello there"); s.keys("\r"); ok("typed request is answered", seen(s, "MOCK: hello there", 12))
    s.keys("v"); ok("voice request is answered", seen(s, "MOCK: hello by voice", 12))
    src, dst = os.path.join(work, "notes.txt"), os.path.join(work, "ideas.txt")
    open(src, "w").write("x")
    s.keys("t"); s.keys("RENAME_DEMO %s %s" % (src, dst)); s.keys("\r")
    ok("asks before renaming", seen(s, "wants to act", 12))
    s.keys("y"); ok("renamed after approval", until(lambda: os.path.exists(dst) and not os.path.exists(src), 10)); ok("final answer shown", seen(s, "All done", 12)); idle(s)
    dst2 = os.path.join(work, "never.txt")
    s.keys("t"); s.keys("RENAME_DEMO %s %s" % (dst, dst2)); s.keys("\r"); seen(s, "wants to act", 12); s.keys("n"); idle(s)
    ok("denied: nothing changes", os.path.exists(dst) and not os.path.exists(dst2))
    s.keys("t"); s.keys("TRASH_DEMO %s" % dst); s.keys("\r"); seen(s, "wants to act", 12); s.keys("y")
    ok("trash is recoverable", until(lambda: not os.path.exists(dst) and any(f.endswith(".info") for f in os.listdir(os.path.join(T, "cfg", "trash"))), 10)); idle(s)
    s.keys("t"); s.keys("OPEN_DEMO monitor"); s.keys("\r"); seen(s, "wants to act", 12); s.keys("y")
    ok("open_app launches a full-screen app", seen(s, "Overview", 15)); s.keys("q")
    ok("back in Jarvis afterwards", seen(s, "Ready", 10) or seen(s, "Speaking", 3))
    s.keys("q"); ok("q quits", gone(s, 8)); s.close()
    one = subprocess.run([PY, "-m", "nebula_gui.jarvis", "hello from the terminal"], env=dict(os.environ, **je), capture_output=True, text=True, timeout=60)
    ok("one-shot jarvis \"text\"", one.returncode == 0 and "MOCK" in one.stdout)
    ar = subprocess.run([PY, "-m", "nebula_gui.backdrop", "robot"], env=dict(os.environ, **base_env()), capture_output=True, text=True)
    ok("backdrop robot is saved", ar.returncode == 0 and open(os.path.join(T, "cfg", "backdrop")).read().strip() == "robot")
    b = Session([PY, "-m", "nebula_gui.backdrop"], cols=80, rows=26, env=base_env(), wait=1.5)
    ok("picker lists art with a preview", seen(b, "planet") and seen(b, "◉")); b.keys("q"); b.close()
    l = Session([PY, "-m", "nebula_gui.launcher"], cols=56, rows=40, env=base_env({"NEBULA_BACKDROP": "robot"}), wait=1.5)
    ok("launcher shows Jarvis and the backdrop art", seen(l, "Jarvis") and seen(l, "░░░░░")); l.keys("q"); l.close()
    g = Session(["bash", os.path.join(H, "bin", "nebula")], cols=60, rows=34, env=base_env({"NEBULA_NO_AUTH": "1", "NEBULA_VOICE": "0", "NEBULA_SOUNDS": "0"}), wait=3.0)
    ok("opening Nebula shows the GUI home screen first", seen(g, "Jarvis", 40) and seen(g, "Download"))
    g.keys("s"); ok("s drops into the classic shell", until(lambda: "Download" not in g.text(), 15) and g.alive()); g.close()
    g = Session(["bash", os.path.join(H, "bin", "nebula")], cols=60, rows=34, env=base_env({"NEBULA_NO_AUTH": "1", "NEBULA_VOICE": "0", "NEBULA_SOUNDS": "0", "NEBULA_UI": "shell"}), wait=3.0)
    ok("NEBULA_UI=shell skips the GUI", until(lambda: g.alive(), 5) and "Download" not in g.text()); g.close()
    g = Session(["bash", os.path.join(H, "bin", "nebula"), "sysinfo"], cols=64, rows=26, env=base_env({"NEBULA_NO_AUTH": "1"}), wait=2.0)
    ok("sysinfo opens the Monitor GUI by default", seen(g, "Overview", 15)); g.keys("q"); g.close()
    txt = subprocess.run(["bash", os.path.join(H, "bin", "nebula"), "sysinfo", "--text"], env=dict(os.environ, **base_env({"NEBULA_NO_AUTH": "1"})), capture_output=True, text=True, timeout=60)
    ok("sysinfo --text keeps the classic output", txt.returncode == 0 and "Shell" in txt.stdout)
finally:
    for p in procs:
        p.terminate()
    shutil.rmtree(T, ignore_errors=True)
print("\n  %d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
