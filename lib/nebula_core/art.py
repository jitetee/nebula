"""ASCII art backdrops for terminals that cannot show a background image. Shown dim in the empty middle of every Nebula GUI.

`nebula backdrop` chooses one (or off); setting: $NEBULA_BACKDROP or $NEBULA_CFG/backdrop. All art is original and uses box/block glyphs only.
"""
import math
import os

from . import paths

DEFAULT = "nebula"

ROBOT = r"""
                 ╷
             ╭───┴───╮
       ╭─────┤ ▄▄▄▄▄ ├─────╮
       │     ╰───────╯     │
    ╭──┴──╮ ╭───────────╮ ╭──┴──╮
    │▐▌▐▌▐│ │           │ │▌▐▌▐▌│
    │▐▌▐▌▐│ │  ◉     ◉  │ │▌▐▌▐▌│
    │▐▌▐▌▐│ │           │ │▌▐▌▐▌│
    ╰──┬──╯ │     ▲     │ ╰──┬──╯
       │    │           │    │
       │    │  ╭─────╮  │    │
       │    │  │▁▂▃▂▁│  │    │
       │    │  ╰─────╯  │    │
       │    ╰─────┬─────╯    │
       ╰────╮  ╭──┴──╮  ╭────╯
            ╰──┤░░░░░├──╯
               ╰─────╯
""".strip("\n").split("\n")


def _grid(w, h):
    return [[" "] * w for _ in range(h)]


def _planet():
    w, h = 44, 17
    g = _grid(w, h)
    cx, cy, r = w // 2, h // 2, 6.0
    shade = "░▒▓█"
    for y in range(h):
        for x in range(w):
            dx, dy = (x - cx) / 2.0, y - cy          # characters are about twice as tall as wide
            d = math.hypot(dx, dy)
            if d <= r:
                lit = (dx * -0.5 + dy * -0.6) / r      # light from upper left
                g[y][x] = shade[max(0, min(3, int((lit + 1) / 2 * 4)))]
    for x in range(w):                                # the ring: a flattened ellipse, passing in front of the planet below the middle
        t = (x - cx) / 21.0
        if abs(t) <= 1:
            for sign in (-1, 1):
                y = int(round(cy + sign * math.sqrt(1 - t * t) * 2.6 - (x - cx) * 0.12))
                if 0 <= y < h and (sign == 1 or g[y][x] == " "):
                    g[y][x] = "─" if abs(t) < 0.95 else "·"
    return ["".join(r).rstrip() for r in g]


def _nebula():
    w, h = 50, 19
    g = _grid(w, h)
    cx, cy = w / 2, h / 2
    rank = {" ": 0, "·": 1, ":": 2, "+": 3, "*": 4}
    for arm in range(3):
        a = 0.0
        while a < 19.5:
            r = 0.7 + 0.56 * a
            ch = "*" if r < 3 else "+" if r < 5.5 else ":" if r < 8.5 else "·"
            for da, dr in ((0, 0), (0.16, 0.25), (-0.16, -0.25), (0.3, 0.6), (-0.3, -0.6)):
                ang = a + arm * 2 * math.pi / 3 + da
                x = int(round(cx + math.cos(ang) * (r + dr) * 2.1))
                y = int(round(cy + math.sin(ang) * (r + dr) * 0.78))
                c = ch if (da, dr) == (0, 0) else ("·" if ch != "*" else "+")
                if 0 <= x < w and 0 <= y < h and rank[c] > rank[g[y][x]]:
                    g[y][x] = c
            a += 0.02
    for dy, row in enumerate(("▄█▄", "███", "▀█▀")):   # bright core
        for dx, ch in enumerate(row):
            g[int(cy) - 1 + dy][int(cx) - 1 + dx] = ch
    return ["".join(r).rstrip() for r in g]


def _eye():
    w, h = 44, 15
    g = _grid(w, h)
    cx, cy = w / 2, h / 2
    for x in range(w):
        t = (x - cx) / 21.0
        if abs(t) <= 1:
            half = (1 - t * t) ** 0.8 * 6.2
            for sign in (-1, 1):
                y = int(round(cy + sign * half))
                if 0 <= y < h:
                    g[y][x] = "─" if abs(t) < 0.9 else ("╲" if (sign == -1) == (t < 0) else "╱")
    for y in range(h):
        for x in range(w):
            d = math.hypot((x - cx) / 2.0, y - cy)
            if d <= 3.2:
                g[y][x] = "█" if d <= 1.4 else "▓" if d <= 2.3 else "▒"
    g[int(cy) - 1][int(cx) - 2] = "▀"
    return ["".join(r).rstrip() for r in g]


ART = {"robot": ROBOT, "planet": _planet(), "nebula": _nebula(), "eye": _eye()}


def names():
    return list(ART)


def get(name):
    return ART.get(name) or ART[DEFAULT]


def _file():
    return os.path.join(paths.cfg(), "backdrop")


def current():
    """Name of the active backdrop, or 'off'."""
    v = os.environ.get("NEBULA_BACKDROP")
    if not v:
        try:
            v = open(_file(), encoding="utf-8").read().strip()
        except OSError:
            v = ""
    v = (v or DEFAULT).lower()
    return v if v == "off" or v in ART else DEFAULT


def set_current(name):
    if name != "off" and name not in ART:
        raise ValueError("backdrop must be one of: off, " + ", ".join(ART))
    os.makedirs(paths.cfg(), exist_ok=True)
    with open(_file(), "w", encoding="utf-8") as f:
        f.write(name + "\n")


def size(lines):
    return max((len(l) for l in lines), default=0), len(lines)
