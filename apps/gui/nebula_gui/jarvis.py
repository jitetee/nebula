"""Jarvis: talk to Nebula. An animated face, voice in and out, and an agent that can edit, rename, move, trash and search files,
run Nebula commands, and open apps, asking before anything risky.

  jarvis                 the face (v = talk, t = type, m = mute, a = auto-approve edits, ? = help)
  jarvis "text"          one request without the face; answers in the terminal (--yes approves actions)
Uses the AI you chose (nebula ai status); the same agent, tools and sessions as `ant`.
"""
import curses
import os
import queue
import re
import subprocess
import sys
import textwrap
import threading
import time

from nebula_core import ai, face, help as nhelp, icons, paths, speech, tui

from .runner import ask_and_run, run_command

ICO = icons.get
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07")
PERSONA = (
    "\n\nYou are NEBULA, the voice assistant of the user's Android phone (Termux), in the spirit of Jarvis: calm, capable, concise. "
    "Act with tools first: read, search and edit files; move_path to rename or move; trash_path to delete (never delete forever unless the user insists); "
    "the nebula tool for phone and Nebula features (battery, weather, ip, svn <link>, ...); open_app to open Files, Player, Monitor and other full-screen apps. "
    "Then reply in 1 to 3 short spoken sentences, plain text, no markdown, past tense for what you did. Ask a short question only if essential. "
    "Home is ~ and phone storage is ~/storage."
)


def _ant():
    ai._ant()
    from ant import store, tools
    from ant.agent import run_turn
    from ant.providers import ProviderError
    return store, tools, run_turn, ProviderError


class Log:
    """Where run_turn's prints go: lines into the UI queue."""
    def __init__(self, q):
        self.q, self.buf = q, ""

    def write(self, t):
        self.buf += t
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            line = ANSI.sub("", line).rstrip()
            if line.strip():
                self.q.put(("log", line))
        return len(t)

    def flush(self):
        pass

    def isatty(self):
        return False


class Jarvis(tui.App):
    tick_ms = 80

    def __init__(self, yolo=False):
        self.t0 = time.time()
        self.q = queue.Queue()
        self.log = []                       # (who, text)
        self.activity = ""
        self.busy = self.listening = False
        self.speaking = None
        self.muted = speech.muted()
        self.mode = "acceptEdits" if yolo else "default"
        self.history, self.sid = [], None
        self.err_until = self.happy_until = 0.0
        self.last_tool = ""
        self.msg = ""
        self.ready = False
        self.queued = []
        self.tool_names = set()
        self.style = face.style_name()

    # ── setup ──
    def start(self, ui):
        try:
            store, tools, _, _ = _ant()
            cfg = store.load()
            self.ready = bool(store.has_key(cfg, cfg["provider"]))
            self.who = "%s · %s" % (cfg["provider"], cfg["model"])
            self.sid = store.new_session_id()
            tools.HOOKS["open_app"] = lambda app, args: self.q.put(("open", app, args))
            self.tool_names = {t["name"] for t in tools.TOOL_SCHEMAS}
        except Exception as e:
            self.who, self.msg = "?", "AI not ready: %s" % e
        if not self.ready:
            self.say_sys("No AI key yet. Run  ai setup  (or  ant  then /setup).")
            self.err_until = time.time() + 6
        else:
            self.greet()

    def greet(self):
        h = time.localtime().tm_hour
        g = "Good morning" if h < 12 else "Good afternoon" if h < 18 else "Good evening"
        txt = "%s. Nebula is online. How can I help?" % g
        self.log.append(("nebula", txt))
        self.speaking = speech.speak(txt, force_silent=self.muted)

    def say_sys(self, t):
        self.log.append(("sys", t))

    # ── the agent ──
    def send(self, text):
        text = (text or "").strip()
        if not text:
            return
        if text[0] in ":!":                 # ":battery" or "!battery" runs a Nebula command directly
            self.log.append(("you", text))
            return self.q.put(("cmd", text[1:]))
        if self.busy:
            self.queued.append(text)       # typed while I am working: do it right after, never drop it
            self.log.append(("sys", "queued: %s" % text))
            return
        if not self.ready:
            self.say_sys("No AI key yet. Run  ai setup  first."); self.err_until = time.time() + 4
            return
        self.log.append(("you", text))
        self.busy, self.activity = True, "thinking"
        if self.speaking:
            self.speaking.stop()
        threading.Thread(target=self.work, args=(text,), daemon=True).start()

    def work(self, text):
        store, tools, run_turn, ProviderError = _ant()
        import json
        cfg = store.load()
        cfg["mode"] = self.mode
        cfg["systemPrompt"] = (cfg.get("systemPrompt") or __import__("ant.__main__", fromlist=["x"]).system_prompt()) + PERSONA
        created = int(time.time() * 1000)

        def persist(h, first_user=None):
            store.save_session(self.sid, {"cwd": os.getcwd(), "provider": cfg["provider"], "model": cfg["model"], "history": h, "firstMessage": text[:120], "createdAt": created})

        def confirm(msg):
            evt, box = threading.Event(), {}
            self.q.put(("confirm", ANSI.sub("", msg).strip(), evt, box))
            evt.wait()
            return bool(box.get("ok"))

        real = sys.stdout, sys.stderr
        sys.stdout = sys.stderr = Log(self.q)
        err = ""
        try:
            run_turn(cfg, self.history, text, confirm, self.sid, persist, {})
        except ProviderError as e:
            err = str(e)
        except Exception as e:
            err = "%s: %s" % (type(e).__name__, e)
        finally:
            sys.stdout, sys.stderr = real
        final = ""
        for m in reversed(self.history):
            if m.get("role") == "assistant" and (m.get("content") or "").strip():
                final = re.sub(r"<thought>[\s\S]*?</thought>", "", m["content"]).strip()
                break
        self.q.put(("done", final, err))

    def listen_now(self):
        if self.busy or self.listening:
            return
        if not speech.can_listen():
            self.say_sys("Voice input needs Termux:API.  pkg install termux-api  and install the Termux:API app. You can type with t.")
            return
        if self.speaking:
            self.speaking.stop()
        self.listening = True

        def go():
            t = speech.listen()
            self.q.put(("heard", t))
        threading.Thread(target=go, daemon=True).start()

    # ── events ──
    def tick(self, ui):
        while True:
            try:
                ev = self.q.get_nowait()
            except queue.Empty:
                break
            k = ev[0]
            if k == "log":
                line = ev[1].strip(" ┃▸").strip()
                if line.split(" ")[0] in self.tool_names:          # a real tool call: show it and remember it for the approval dialog
                    self.last_tool = line
                    self.activity = line[:60]
                    self.log.append(("tool", line))
                elif "┃" not in ev[1] and len(line) > 2:          # every other step of the run, like the CLI prints (assistant text is shown as the answer)
                    self.log.append(("log", line))
                self.log = self.log[-300:]
            elif k == "cmd":
                run_command(ui, ev[1])
            elif k == "confirm":
                what = self.last_tool or ev[1]
                ev[3]["ok"] = ui.confirm("Allow this?\n\n%s" % what, "Allow", "Deny", title="Nebula wants to act", danger=bool(re.search(r"trash|delete|rm |bash|nebula|move", what)))
                ev[2].set()
            elif k == "open":
                self.open_app(ui, ev[1], ev[2])
            elif k == "heard":
                self.listening = False
                if ev[1]:
                    self.send(ev[1])
                else:
                    self.say_sys("I did not catch that.")
            elif k == "done":
                self.busy, self.activity = False, ""
                if ev[2]:
                    self.log.append(("sys", ev[2])); self.err_until = time.time() + 5
                elif ev[1]:
                    self.log.append(("nebula", ev[1]))
                    self.speaking = speech.speak(ev[1], force_silent=self.muted)
                    self.happy_until = time.time() + 1.0
                if self.queued:
                    self.send(self.queued.pop(0))

    def open_app(self, ui, app, args):
        env = dict(os.environ, NEBULA_HOME=paths.home(), NEBULA_CFG=paths.cfg())
        cmd = ["bash", os.path.join(paths.home(), "bin", "nebula"), app] + ([a for a in args.split()] if args else [])
        ui.suspend(lambda: subprocess.call(cmd, env=env))

    def state(self):
        now = time.time()
        if now < self.err_until:
            return "error"
        if self.busy:
            return "thinking"
        if self.listening:
            return "listening"
        if self.speaking and self.speaking.alive():
            return "talking"
        if now < self.happy_until:
            return "happy"
        return "idle"

    def key(self, ui, k):
        if k in (ord("q"), 27):
            if self.speaking:
                self.speaking.stop()
            return False
        if k == ord("v"):
            self.listen_now()
        elif k in (ord("t"), *tui.ENTER):
            q = ui.prompt("Ask Nebula", "", "ask anything · start with : to run a command (:battery, :svn <link> -a)")
            if q:
                self.send(q)
        elif k in (ord(":"), ord("!")):
            ask_and_run(ui)
        elif k == ord("m"):
            self.muted = not self.muted
            if self.muted and self.speaking:
                self.speaking.stop()
            self.msg = "Voice off" if self.muted else "Voice on"
        elif k == ord("s"):
            if self.speaking:
                self.speaking.stop()
        elif k == ord("a"):
            self.mode = "acceptEdits" if self.mode == "default" else "default"
            self.msg = "Auto-approve file edits: %s" % ("ON" if self.mode == "acceptEdits" else "off (asks first)")
        elif k == ord("f"):
            self.style = face.STYLES[(face.STYLES.index(self.style) + 1) % len(face.STYLES)]
            face.set_style(self.style); self.msg = "Face: %s" % self.style
        elif k == ord("c"):
            self.log, self.history = [], []
        elif k == ord("?"):
            ui.pager("Jarvis help", (nhelp.render("jarvis", color=False) or "").split("\n"))
        return True

    # ── drawing ──
    def draw(self, ui):
        W, H = ui.w, ui.h
        t = time.time() - self.t0
        st = self.state()
        ui.text(0, 0, " " * W, "bar"); ui.text(0, 1, "%s  Nebula" % ICO("sparkle"), "bar")
        right = "%s %s  %s" % ("🔇" if False else (ICO("volume") if not self.muted else "x"), "auto-edit" if self.mode == "acceptEdits" else "asks first", getattr(self, "who", ""))
        ui.text(0, max(12, W - tui.width(right) - 2), right, "bar", W - 14)
        top = 1
        rows = face.render_style(self.style, st, t, H - 11, W, min(1.0, t / 1.6))
        if rows:
            fw = sum(len(x) for x, _ in rows[0])
            x0 = max(0, (W - fw) // 2)
            for i, row in enumerate(rows):
                x = x0
                for text, role in row:
                    ui.text(top + i, x, text, role, W - x)
                    x += len(text)
            fh = len(rows)
        else:                                       # short screen: a one-line face
            eye = {"thinking": "◉  ◉", "listening": "●  ●", "error": "╳  ╳"}.get(st, "◉  ◉")
            mouth = ["╶──╴", "╭──╮", "╭╌╌╮"][int(t * 8) % 3] if st == "talking" else "╶──╴"
            ui.text(1, max(0, (W - 22) // 2), "[ %s  %s ]" % (eye, mouth), "primary" if st != "error" else "danger")
            fh = 1
        sy = top + fh + 1
        label = {"idle": "Ready", "listening": "Listening…", "thinking": ("Working: " + self.activity) if self.activity and self.activity != "thinking" else "Thinking…", "talking": "Speaking", "happy": "Done", "error": "Something went wrong"}[st]
        ui.text(sy, max(0, (W - tui.width(label)) // 2), tui.clip(label, W - 2), {"error": "danger", "thinking": "accent", "listening": "primary", "talking": "second"}.get(st, "dim"), W - 2)
        # transcript
        ty0, ty1 = sy + 2, H - 3
        lines = []
        for who, text in self.log[-30:]:
            col, pre = {"you": ("second", "you  "), "nebula": ("primary", "     "), "tool": ("accent", " ▸ "), "sys": ("accent", " ! "), "log": ("dim", "   · ")}[who]
            for j, wl in enumerate(textwrap.wrap(text, max(10, W - 8)) or [""]):
                lines.append(((pre if j == 0 else " " * len(pre)) + wl, col))
        for i, (txt, col) in enumerate(lines[-(ty1 - ty0):] if ty1 > ty0 else []):
            ui.text(ty0 + i, 2, txt, col, W - 4)
        # buttons
        x = 1
        for ic, lab, cb in (("sparkle", "Talk", self.listen_now), ("terminal", "Type", lambda: self.key(ui, ord("t"))), ("volume", "Voice", lambda: self.key(ui, ord("m"))),
                            ("stop", "Stop", lambda: self.key(ui, ord("s"))), ("gear", "Auto", lambda: self.key(ui, ord("a")))):
            t_ = ICO(ic) if W < 50 else "%s %s" % (ICO(ic), lab)
            x += ui.button(H - 2, x, t_, cb, "sel" if (lab == "Talk" and st == "listening") else "panel") + 0
        ui.text(H - 1, 1, (self.msg + "   " if self.msg else "") + "v talk · t type · : cmd · f face · m mute · ? help · q quit", "accent" if self.msg else "dim", W - 2)

    def click(self, ui, y, x, double):
        pass


# ── one request without the face ──
def once(text, yes=False):
    try:
        store, tools, run_turn, ProviderError = _ant()
    except Exception as e:
        print("✖ %s" % e); return 1
    cfg = store.load()
    if not store.has_key(cfg, cfg["provider"]):
        print("✖ No AI key yet. Run:  ai setup"); return 1
    cfg["mode"] = "acceptEdits" if yes else "default"
    cfg["systemPrompt"] = (cfg.get("systemPrompt") or __import__("ant.__main__", fromlist=["x"]).system_prompt()) + PERSONA
    hist = []

    def confirm(msg):
        if yes:
            return True
        if not sys.stdin.isatty():
            return False
        return input(ANSI.sub("", msg) + " [y/N] ").lower().startswith("y")
    try:
        run_turn(cfg, hist, text, confirm, store.new_session_id(), None, {})
    except ProviderError as e:
        print("✖ %s" % e); return 1
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    nhelp.maybe_help("jarvis", argv)
    yes = "--yes" in argv or "-y" in argv
    if "--face" in argv:                      # jarvis --face zola|hud|monitor
        i = argv.index("--face")
        if i + 1 < len(argv) and argv[i + 1] in face.STYLES:
            face.set_style(argv[i + 1])
        del argv[i:i + 2]
    argv = [a for a in argv if a not in ("--yes", "-y", "--text")]
    if argv or not (sys.stdin.isatty() and sys.stdout.isatty()):
        if not argv:
            print("jarvis needs a terminal for the face. Try:  jarvis \"what is my battery?\""); return 2
        return once(" ".join(argv), yes)
    tui.run(Jarvis(yolo=yes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
