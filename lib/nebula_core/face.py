"""Nebula's animated face: a digital intelligence on a monitor between two spinning tape reels.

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
