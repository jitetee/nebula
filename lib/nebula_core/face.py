"""Nebula's animated faces. Three styles (choose with `f` in jarvis, or NEBULA_FACE / $NEBULA_CFG/face):
  zola     a face made of falling vertical green streaks on a retro monitor (the digitised-mind look)   <- default
  hud      concentric rotating rings with a pulsing core (the Iron-Man HUD look; try `palette ocean` for blue)
  monitor  the simple monitor between two tape reels

The original face below is the "monitor" style: a digital intelligence on a monitor between two spinning tape reels.

    rows = face.render("talking", time.time())     # list of rows; each row is a list of (text, role) segments
States: idle (blinks, looks around), listening (wide eyes, live waveform), thinking (eyes scan, scan-bar, fast reels),
talking (mouth moves, waveform), happy, error. Roles map to palette colours in the GUI: border, primary, second, accent, dim, danger.
Only box-drawing and block glyphs that Nebula Mono has.
"""
import math

REELS = "◐◓◑◒"
BARS = " ▁▂▃▄▅▆▇█"
IN = 22            # inner width of the monitor
WIDTH_FULL, WIDTH_COMPACT, HEIGHT = 38, 24, 14


def _eye(kind, pupil):
    p = max(0, min(3, pupil))
    mid = [" "] * 4
    mid[p] = "●" if kind == "wide" else "◉"
    if kind == "blink":
        return ["      ", "├────┤", "      "]
    if kind == "error":
        return ["╭────╮", "│ ╳╳ │", "╰────╯"]
    if kind == "happy":
        return ["      ", "╭────╮", "╰────╯"]
    return ["╭────╮", "│" + "".join(mid) + "│", "╰────╯"]


MOUTHS = {
    "closed": ["", "╶──────────╴", ""],
    "slight": ["", "╭──────────╮", "╰──────────╯"],
    "open": ["╭──────────╮", "│          │", "╰──────────╯"],
    "small": ["", "╭──╮", "╰──╯"],
    "smile": ["", "╰──────────╯", ""],
}


def _center(s, w=IN):
    pad = max(0, w - len(s))
    return " " * (pad // 2) + s + " " * (pad - pad // 2)


def _wave(t, n, amp, speed=9.0):
    out = ""
    for i in range(n):
        v = (math.sin(t * speed + i * 0.9) + math.sin(t * speed * 0.57 + i * 1.7) + 2) / 4 * amp
        out += BARS[max(0, min(8, int(v * 8)))]
    return out


def mouth_for(state, t):
    if state == "talking":
        v = abs(math.sin(t * 9.0) + math.sin(t * 5.3 + 1.0)) * 1.5
        return ["closed", "slight", "open"][int(v) % 3] if v > 0.35 else "closed"
    if state == "listening":
        return "small"
    if state in ("happy",):
        return "smile"
    if state == "error":
        return "closed"
    return "slight" if (t % 7.0) < 0.2 else "closed"


def render(state="idle", t=0.0, compact=False):
    """-> list of HEIGHT rows, each a list of (text, role)."""
    thinking = state == "thinking"
    # eyes
    blink = state == "idle" and (t % 4.3) < 0.16
    if state == "error":
        kind = "error"
    elif blink:
        kind = "blink"
    elif state == "listening":
        kind = "wide"
    elif state == "happy":
        kind = "happy"
    else:
        kind = "open"
    if thinking:
        pupil = int((math.sin(t * 2.4) + 1) * 1.5)
    elif state == "idle":
        pupil = int((math.sin(t * 0.5) + 1) * 1.5)
    else:
        pupil = 1
    le, re_ = _eye(kind, pupil), _eye(kind, pupil)
    mouth = MOUTHS[mouth_for(state, t)]
    # scan bar
    if thinking or state == "listening":
        pos = int((t * 14) % (IN + 6)) - 3
        bar = "".join("▓" if abs(i - pos) <= 1 else ("▒" if abs(i - pos) == 2 else "░") for i in range(IN))
        bar_role = "accent" if thinking else "primary"
    else:
        bar, bar_role = "░" * IN, "dim"
    # status row
    if state == "listening":
        low = _wave(t, IN, 0.9)
    elif state == "talking":
        low = _wave(t, IN, 0.7, 11.0)
    elif thinking:
        d = int(t * 3) % 4
        low = _center("·" * d + " " * (3 - d) + " working " + "·" * d)
    elif state == "error":
        low = _center("something went wrong")
    else:
        low = _center("N E B U L A")
    inner = [
        ("seg", bar, bar_role),
        ("seg", " " * IN, "dim"),
        ("eyes", 0), ("eyes", 1), ("eyes", 2),
        ("seg", " " * IN, "dim"),
        ("seg", _center("▲"), "dim"),
        ("seg", " " * IN, "dim"),
        ("mouth", 0), ("mouth", 1), ("mouth", 2),
        ("seg", low, "primary" if state in ("listening", "talking") else ("accent" if thinking else ("danger" if state == "error" else "dim"))),
    ]
    speed = 9 if thinking else (3 if state in ("talking", "listening") else 0.8)
    reel = REELS[int(t * speed) % 4]
    eye_role = "danger" if state == "error" else "primary"
    rows = []
    frame_top = [("╭" + "─" * IN + "╮", "border")]
    rows.append(frame_top)
    for kind_, *rest in inner:
        if kind_ == "seg":
            body = [(rest[0], rest[1])]
        elif kind_ == "eyes":
            i = rest[0]
            body = [("   ", "dim"), (le[i], eye_role), ("    ", "dim"), (re_[i], eye_role), ("   ", "dim")]
        else:
            m = _center(mouth[rest[0]])
            body = [(m, "second")]
        rows.append([("│", "border")] + body + [("│", "border")])
    rows.append([("╰" + "─" * 9 + "┬" + "─" * 2 + "┬" + "─" * 9 + "╯", "border")])
    if compact:
        return rows
    # reels beside the monitor (rows 4..6), with cables to the frame
    out = []
    blank = " " * 5
    for r, row in enumerate(rows):
        if r == 5:
            out.append([("╭───╮", "dim"), ("──", "border")] + row + [("──", "border"), ("╭───╮", "dim")])
        elif r == 6:
            out.append([("│ ", "dim"), (reel, "primary" if thinking else "second"), (" │", "dim"), ("  ", "dim")] + row + [("  ", "dim"), ("│ ", "dim"), (reel, "primary" if thinking else "second"), (" │", "dim")])
        elif r == 7:
            out.append([("╰───╯", "dim"), ("  ", "dim")] + row + [("  ", "dim"), ("╰───╯", "dim")])
        else:
            out.append([(blank + "  ", "dim")] + row + [("  " + blank, "dim")])
    return out


def text_frame(state="idle", t=0.0, compact=False):
    return "\n".join("".join(s for s, _ in row) for row in render(state, t, compact))


if __name__ == "__main__":
    import sys
    for st in (sys.argv[1:] or ["idle", "talking", "thinking", "listening", "happy", "error"]):
        print("== %s" % st); print(text_frame(st, 1.234))


# ───────────────────────── zola: a face made of vertical streaks ─────────────────────────
STYLES = ["zola", "hud", "monitor"]


def _h(a, b=0, c=0):
    n = (a * 374761393 + b * 668265263 + c * 2147483647) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return n ^ (n >> 16)


def _ell(dx, dy, rx, ry):
    return (dx / rx) ** 2 + (dy / ry) ** 2


def _face_intensity(x, y, zw, zh, state, t, talk, look, blink):
    """How bright the streaks are at this cell: skin bright, eye sockets and mouth dark, brows/nose shaded."""
    cx, cy = (zw - 1) / 2.0, (zh - 1) / 2.0 + 0.5
    rx, ry = zw * 0.40, zh * 0.47
    dx, dy = x - cx, y - cy
    e = _ell(dx, dy, rx, ry)
    if e >= 1.0:
        return 0.10 + 0.05 * math.sin(x * 0.7 + t)           # sparse rain around the head
    v = 0.82 + 0.16 * (1 - e) - 0.22 * max(0.0, (dy / ry)) ** 2 - 0.12 * abs(dx / rx) ** 3
    if e > 0.84:
        v += 0.18                                              # bright rim: the outline of the head
    # eyes
    for sgn in (-1, 1):
        ex, ey = sgn * 0.37 * rx, -0.17 * ry
        eyr = _ell(dx - ex, dy - ey, 0.19 * rx, 0.12 * ry)
        if eyr < 1.0:
            if blink or state == "happy" and False:
                v = 0.78 if abs(dy - ey) < 0.55 else 0.05
            else:
                v = 0.03
                px, py = ex + look[0] * 0.07 * rx, ey + look[1] * 0.04 * ry
                if _ell(dx - px, dy - py, 0.07 * rx, 0.045 * ry + 0.2) < 1.0:
                    v = 1.0                                    # the pupil
                if state == "listening" and eyr < 0.35:
                    v = 0.9
        elif eyr < 1.9:
            v = min(v, 0.45)                                   # shadow around the socket
        if abs(dy - (ey - 0.17 * ry)) < 0.55 and abs(dx - ex) < 0.22 * rx:
            v = min(v, 0.22)                                   # brow
    # nose
    if abs(dx) < 0.045 * rx + 0.35 and -0.08 * ry < dy < 0.20 * ry:
        v = min(v, 0.42)
    for sgn in (-1, 1):
        if _ell(dx - sgn * 0.075 * rx, dy - 0.23 * ry, 0.05 * rx + 0.3, 0.05 * ry + 0.25) < 1.0:
            v = min(v, 0.12)
    # mouth
    mw = 0.30 * rx
    my = 0.52 * ry
    curve = (-0.10 * ry * (dx / mw) ** 2) if state == "happy" else 0.0
    mh = 0.025 * ry + talk * 0.16 * ry
    md = dy - (my + curve)
    if abs(dx) <= mw:
        if abs(md) < mh + 0.45:
            v = 0.02 if abs(md) < mh * (1 - (dx / mw) ** 2) ** 0.5 + 0.3 else 0.95
        elif abs(md) < mh + 1.2:
            v = min(v, 0.6)
    return max(0.0, min(1.0, v))


def render_zola(state="idle", t=0.0, zw=40, zh=20):
    """-> list of rows of (text, role). A monitor bezel around zh rows of streaks, plus a label plate."""
    blink = state == "idle" and (t % 4.6) < 0.18
    if state == "thinking":
        look = (math.sin(t * 2.0), 0.0)
    elif state == "idle":
        look = (math.sin(t * 0.45), 0.0)
    else:
        look = (0.0, 0.0)
    talk = 0.0
    if state == "talking":
        talk = max(0.0, min(1.0, (math.sin(t * 9.0) + math.sin(t * 5.3 + 1.0) + 1.0) / 2.2))
    elif state == "listening":
        talk = 0.12
    glitch = state == "error"
    scan = int((t * 9) % (zh + 8)) - 4 if state in ("thinking", "listening") else -99
    frame = int(t * 7)
    rows = []
    rows.append([("╔" + "═" * zw + "╗", "border")])
    for y in range(zh):
        shift = 0
        if glitch and _h(y, frame) % 5 == 0:
            shift = (_h(y, frame, 3) % 5) - 2
        segs, cur, role = [], "", None
        for x in range(zw):
            xx = x - shift
            I = _face_intensity(xx, y, zw, zh, state, t, talk, look, blink) if 0 <= xx < zw else 0.1
            if abs(y - scan) <= 1:
                I = min(1.0, I + 0.45)
            L = 6 + _h(x, 1) % 9
            spd = 2.2 + (_h(x, 2) % 6) * 0.8
            off = _h(x, 3) % L
            pos = y - t * spd + off
            seg = math.floor(pos / L)
            k = pos - seg * L
            on = (_h(x, seg, 7) % 100) < 84
            vis = (_h(x, y, frame) % 100) / 100.0 < I * 1.12
            if not (on and vis) or I < 0.06:
                ch, rl = " ", "dim"
            else:
                head = k > L - 1.3
                if head and I > 0.35:
                    ch, rl = "┃", "primary"
                elif I > 0.80:
                    ch, rl = "┃", "primary"
                elif I > 0.50:
                    ch, rl = "│", "second"
                elif I > 0.22:
                    ch, rl = "╎", "border"
                else:
                    ch, rl = "¦", "border"
                if glitch:
                    rl = "danger"
                elif y % 2 == 1 and rl == "primary":
                    rl = "second"                                  # faint scanlines
            if rl != role and cur:
                segs.append((cur, role)); cur = ""
            role = rl
            cur += ch
        if cur:
            segs.append((cur, role))
        rows.append([("║", "border")] + segs + [("║", "border")])
    label = {"idle": "STANDING BY", "listening": "LISTENING", "thinking": "PROCESSING", "talking": "SPEAKING", "happy": "COMPLETE", "error": "SIGNAL LOST"}[state]
    led = "●" if int(t * 2) % 2 == 0 else "○"
    plate = " %s %s" % (led, label)
    plate = plate + " " * max(0, zw - len(plate) - 9) + "NEBULA-1 "
    rows.append([("╚" + "═" * zw + "╝", "border")])
    rows.append([(plate[:zw + 2].center(zw + 2), "accent" if state == "thinking" else ("danger" if state == "error" else "dim"))])
    return rows


# ───────────────────────── hud: rotating rings ─────────────────────────
def render_hud(state="idle", t=0.0, w=46, h=21, boot=1.0):
    """Concentric rotating rings around a pulsing core. boot (0..1) grows the rings at start-up."""
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    R = (h / 2.0 - 1.2) * max(0.05, boot)
    spin = {"thinking": 2.6, "listening": 1.2, "talking": 0.9}.get(state, 0.35)
    grid = [[(" ", "dim") for _ in range(w)] for _ in range(h)]
    orient = ["─", "╲", "│", "╱"]
    wave_n = 40

    def put(x, y, ch, role):
        xi, yi = int(round(x)), int(round(y))
        if 0 <= xi < w and 0 <= yi < h:
            grid[yi][xi] = (ch, role)

    def tangent(th):
        return orient[int(((th + math.pi / 2) % math.pi) / math.pi * 4) % 4]
    primary = "danger" if state == "error" else "primary"
    # outer dashed ring (clockwise), ticks ring (counter-clockwise), thin inner ring, arcs
    for i in range(240):
        th = i / 240.0 * 2 * math.pi
        x, y = cx + math.cos(th) * R * 2.0, cy + math.sin(th) * R
        if int(((th + t * spin) / (2 * math.pi)) * 36) % 2 == 0:
            put(x, y, tangent(th), primary)
    for i in range(180):
        th = i / 180.0 * 2 * math.pi
        r2 = R * 0.84
        x, y = cx + math.cos(th) * r2 * 2.0, cy + math.sin(th) * r2
        k = int(((th - t * spin * 0.7) / (2 * math.pi)) * 72) % 6
        if k == 0:
            put(x, y, "┼" if int(((th - t * spin * 0.7) / (2 * math.pi)) * 72) % 30 == 0 else "·", "accent" if state == "thinking" else "second")
    for i in range(200):
        th = i / 200.0 * 2 * math.pi
        r3 = R * 0.66
        x, y = cx + math.cos(th) * r3 * 2.0, cy + math.sin(th) * r3
        arc = ((th - t * spin * 1.6) % (2 * math.pi)) < (1.1 if state == "thinking" else 0.0)
        put(x, y, tangent(th), "accent" if arc else "border")
    # listening / speaking: radial bars between the core and the inner ring
    if state in ("listening", "talking"):
        for i in range(wave_n):
            th = i / wave_n * 2 * math.pi
            amp = (math.sin(t * 9 + i * 0.9) + math.sin(t * 5.1 + i * 1.7) + 2) / 4.0 * (1.0 if state == "listening" else 0.8)
            for rr in range(int(R * 0.30), int(R * 0.30 + 1 + amp * R * 0.28)):
                put(cx + math.cos(th) * rr * 2.0, cy + math.sin(th) * rr, tangent(th + math.pi / 2), primary)
    # core
    pulse = 0.25 + 0.04 * math.sin(t * 1.5)
    if state == "talking":
        pulse = 0.22 + 0.1 * abs(math.sin(t * 9.0) + math.sin(t * 5.3 + 1.0)) / 2
    core = R * pulse * 2.4
    shade = "░▒▓█"
    for y in range(h):
        for x in range(w):
            d = math.hypot((x - cx) / 2.0, y - cy)
            if d <= core:
                grid[y][x] = (shade[min(3, int((1 - d / max(core, 0.1)) * 4))], "accent" if state == "thinking" else primary)
    title = "N . E . B . U . L . A"
    label = {"idle": "STANDING BY", "listening": "LISTENING", "thinking": "PROCESSING", "talking": "SPEAKING", "happy": "COMPLETE", "error": "SYSTEM FAULT"}[state]
    if boot < 1.0:
        label = "INITIATING SYSTEM " + "." * (int(t * 5) % 4)
    rows = []
    for y in range(h):
        row, cur, role = [], "", None
        for x in range(w):
            ch, rl = grid[y][x]
            if rl != role and cur:
                row.append((cur, role)); cur = ""
            role = rl
            cur += ch
        row.append((cur, role))
        rows.append(row)
    rows.insert(0, [(title.center(w), "dim")])
    rows.append([(label.center(w), "accent" if state in ("thinking",) else ("danger" if state == "error" else "second"))])
    return rows


def render_style(style, state, t, avail_h, avail_w, boot=1.0):
    """Pick a size that fits the screen and render. Returns rows or None if there is no room (use the one-line face)."""
    if style == "zola":
        zh = min(20, avail_h - 4)
        zw = min(zh * 2, avail_w - 4)
        zw -= zw % 2
        if zh < 8 or zw < 14:
            return None
        return render_zola(state, t, zw, zh)
    if style == "hud":
        h = min(21, avail_h - 2)
        w = min(h * 2 + 4, avail_w - 2)
        if h < 9 or w < 20:
            return None
        return render_hud(state, t, w, h, boot)
    if avail_h >= HEIGHT:
        return render(state, t, avail_w < 44)
    return None


def style_name():
    import os
    from . import paths
    v = os.environ.get("NEBULA_FACE")
    if not v:
        try:
            v = open(os.path.join(paths.cfg(), "face"), encoding="utf-8").read().strip()
        except OSError:
            v = ""
    return v if v in STYLES else "zola"


def set_style(v):
    import os
    from . import paths
    os.makedirs(paths.cfg(), exist_ok=True)
    open(os.path.join(paths.cfg(), "face"), "w", encoding="utf-8").write(v + "\n")
