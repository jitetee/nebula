"""Backdrop: ASCII art behind every Nebula GUI, for terminals that cannot show a background image.

  backdrop              pick one with a live preview          backdrop robot | planet | nebula | eye | off
  backdrop show [name]  full-screen art + clock (a screensaver; any key leaves)
"""
import curses
import random
import sys
import time

from nebula_core import art, help as nhelp, icons, tui

ICO = icons.get


class Picker(tui.App):
    tick_ms = 400

    def __init__(self):
        self.names = ["off"] + art.names()
        cur = art.current()
        self.cur = self.names.index(cur) if cur in self.names else 1
        self.msg = ""

    def key(self, ui, k):
        n = len(self.names)
        if k in (ord("q"), 27):
            return False
        if k in (curses.KEY_DOWN, ord("j")):
            self.cur = min(n - 1, self.cur + 1)
        elif k in (curses.KEY_UP, ord("k")):
            self.cur = max(0, self.cur - 1)
        elif k in tui.ENTER or k == ord(" "):
            art.set_current(self.names[self.cur]); self.msg = "Backdrop: %s" % self.names[self.cur]
        elif k == ord("s"):
            tui.run_nested(ui, Show(self.names[self.cur] if self.names[self.cur] != "off" else art.names()[0]))
        return True

    def pick(self, i):
        self.cur = i

    def draw(self, ui):
        W, H = ui.w, ui.h
        ui.text(0, 0, " " * W, "bar"); ui.text(0, 1, ICO("star") + "  Backdrop", "bar")
        lw = 16
        ui.fill(1, 0, H - 2, lw, "panel")
        ui.text(1, 1, "CHOOSE", "panel_dim", lw - 2)
        active = art.current()
        for i, nm in enumerate(self.names):
            ui.text(2 + i, 0, (" %s%s" % (nm, "  ✔" if nm == active else "")).ljust(lw), "sel" if i == self.cur else "panel", lw)
            ui.region(2 + i, 0, 1, lw, (lambda ii: (lambda: self.pick(ii)))(i))
        nm = self.names[self.cur]
        if nm == "off":
            ui.text(H // 2, lw + 4, "No art behind the screens.", "dim", W - lw - 6)
        else:
            lines = art.get(nm)
            aw, ah = art.size(lines)
            x0 = lw + max(1, (W - lw - aw) // 2)
            y0 = 1 + max(0, (H - 3 - ah) // 2)
            for i, ln in enumerate(lines):
                ui.text(y0 + i, x0, ln, "primary", W - x0)
        ui.text(H - 1, 1, (self.msg + "   " if self.msg else "") + "↑↓ preview · Enter use it · s screensaver · q quit", "accent" if self.msg else "dim", W - 2)


class Show(tui.App):
    tick_ms = 350

    def __init__(self, name):
        self.name = name
        self.stars = None
        self.rng = random.Random(7)

    def key(self, ui, k):
        return False

    def draw(self, ui):
        W, H = ui.w, ui.h
        if self.stars is None or self.stars[0] != (W, H):
            self.stars = ((W, H), [(self.rng.randrange(H), self.rng.randrange(W)) for _ in range(max(10, W * H // 60))])
        for i, (y, x) in enumerate(self.stars[1]):
            on = (int(time.time() * 2) + i) % 5
            ui.text(y, x, "·✦+"[on] if on < 3 else " ", "dim", 1)
        lines = art.get(self.name)
        aw, ah = art.size(lines)
        y0 = max(1, (H - ah) // 2 - 1)
        for i, ln in enumerate(lines):
            ui.text(y0 + i, max(0, (W - aw) // 2), ln, "primary", W)
        ui.text(min(H - 2, y0 + ah + 1), max(0, (W - 6) // 2), "NEBULA", "second", 6)
        clock = time.strftime("%H:%M")
        ui.text(min(H - 1, y0 + ah + 2), max(0, (W - 5) // 2), clock, "dim", 5)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    nhelp.maybe_help("backdrop", argv)
    if not argv:
        tui.run(Picker()); return 0
    if argv[0] == "show":
        tui.run(Show(argv[1] if len(argv) > 1 and argv[1] in art.names() else (art.current() if art.current() != "off" else art.names()[0]))); return 0
    if argv[0] in ("list", "--list"):
        cur = art.current()
        for n in ["off"] + art.names():
            print("%s %s" % ("●" if n == cur else "○", n))
        return 0
    try:
        art.set_current(argv[0])
    except ValueError as e:
        print(e, file=sys.stderr); return 2
    print("Backdrop: %s" % argv[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
