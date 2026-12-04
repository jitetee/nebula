"""svn: save video or audio from a link (YouTube, TikTok, Instagram, X, Facebook, Reddit, Vimeo, SoundCloud and ~1000 more) with yt-dlp.

  svn <link>            guided steps: check the link, video or audio, quality, folder, download
  svn <link> -a         audio (mp3) with defaults          svn <link> -v 720   video at 720p
  svn <link> --list     show every available format        svn history · --update · --doctor · sites
Save only what you have the right to, and follow each site's terms.
"""
import argparse
import curses
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import urlparse

from nebula_core import help as nhelp, paths

URL_RE = re.compile(r"https?://[^\s<>\"']+")
SITES = "YouTube (videos, shorts, music), TikTok, Instagram (public posts/reels; private needs --cookies), Facebook, X/Twitter, Reddit, Vimeo, Dailymotion, Twitch (clips/VODs), SoundCloud, Bandcamp, Pinterest, Snapchat spotlight, LinkedIn, Streamable, Imgur, Bilibili and ~1000 more (yt-dlp --list-extractors)."


# ── helpers ──
def ytdlp_cmd():
    e = os.environ.get("NEBULA_SVN_YTDLP")
    if e:
        return e.split()
    w = shutil.which("yt-dlp")
    if w:
        return [w]
    try:
        import yt_dlp  # noqa
        return [sys.executable, "-m", "yt_dlp"]
    except ImportError:
        return None


def has_ffmpeg():
    return bool(shutil.which("ffmpeg"))


def clipboard():
    for c in (["termux-clipboard-get"], ["wl-paste"], ["xclip", "-o", "-selection", "clipboard"], ["pbpaste"]):
        if shutil.which(c[0]):
            try:
                out = subprocess.run(c, capture_output=True, text=True, timeout=3).stdout
                m = URL_RE.search(out)
                if m:
                    return m.group(0)
            except Exception:
                pass
    return ""


def clean_url(u):
    m = URL_RE.search(u or "")
    return m.group(0).rstrip(".,)") if m else (u or "").strip()


def out_dirs(kind):
    h = os.path.expanduser("~")
    sub = {"video": "movies", "audio": "music"}.get(kind, "pictures")
    cands = []
    for base in (os.path.join(h, "storage", sub), os.path.join(h, "storage", "downloads"), os.path.join(h, "storage", "shared", "Download"), os.path.join(h, "Downloads")):
        if os.path.isdir(base):
            cands.append(os.path.join(base, "Nebula") if "storage" in base and sub in base or base.endswith("Download") or base.endswith("Downloads") else base)
    cands.append(os.path.join(h, "nebula-media"))
    out = []
    for c in cands:
        if c not in out:
            out.append(c)
    return out


def friendly_error(text):
    t = text.lower()
    if "private" in t or "login" in t or "sign in" in t or "cookies" in t:
        return "This one needs a login (private, age-gated or members-only). Try  svn <link> --cookies cookies.txt"
    if "unsupported url" in t:
        return "That link is not a video page. Open the video itself and copy its link."
    if "429" in t or "rate" in t:
        return "The site is rate-limiting you. Wait a minute and try again."
    if "404" in t or "http error 4" in t and "not found" in t:
        return "That link does not exist (404). Check it and try again."
    if "not available" in t or "removed" in t or "unavailable" in t:
        return "That video is not available (removed, or blocked in your country)."
    if "network" in t or "resolve" in t or "connection" in t or "timed out" in t:
        return "No connection. Check your internet and try again."
    last = [l for l in text.strip().splitlines() if l.strip()]
    return (last[-1] if last else "unknown error")[:200]


def human_dur(s):
    if not s:
        return "?"
    s = int(s)
    h, r = divmod(s, 3600)
    return ("%d:%02d:%02d" % (h, r // 60, r % 60)) if h else ("%d:%02d" % (r // 60, r % 60))


def video_heights(info):
    """[(height, approx_bytes)] best first."""
    best = {}
    audio = max([f.get("filesize") or f.get("filesize_approx") or 0 for f in info.get("formats", []) if f.get("vcodec") in (None, "none") and f.get("acodec") not in (None, "none")] or [0])
    for f in info.get("formats", []):
        h = f.get("height")
        if not h or f.get("vcodec") in (None, "none"):
            continue
        sz = (f.get("filesize") or f.get("filesize_approx") or 0)
        if f.get("acodec") in (None, "none"):
            sz += audio
        best[h] = max(best.get(h, 0), sz)
    return sorted(best.items(), reverse=True)


def build_args(info_kind, quality, fmt, outdir, template, cookies=None, playlist=False, ffmpeg=True, items=None):
    a = ["--newline", "--progress", "--no-colors", "--no-warnings", "--windows-filenames", "--retries", "5", "--fragment-retries", "5", "--socket-timeout", "20", "-N", "4",
         "--embed-metadata", "--progress-template", "download:NEBPROG|%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s",
         "--print", "after_move:NEBFILE|%(filepath)s", "-o", os.path.join(outdir, template)]
    a += ["--yes-playlist"] if playlist else ["--no-playlist"]
    if items:
        a += ["--playlist-items", items]
    if cookies:
        a += ["--cookies", cookies]
    if info_kind == "video":
        h = quality
        cap = "[height<=%s]" % h if h else ""
        if ffmpeg:
            a += ["-f", "bv*%s[vcodec^=avc1]+ba[ext=m4a]/bv*%s+ba/b%s/b" % (cap, cap, cap), "--merge-output-format", "mp4"]
        else:
            a += ["-f", "b%s[ext=mp4]/b%s/b" % (cap, cap)]
    elif info_kind == "audio":
        if ffmpeg:
            if fmt == "mp3":
                a += ["-f", "ba/b", "-x", "--audio-format", "mp3", "--audio-quality", {None: "0"}.get(quality, "%sK" % quality)]
            else:
                a += ["-f", "ba[ext=m4a]/ba/b" if fmt == "m4a" else "ba/b", "-x", "--audio-format", fmt]
        else:
            a += ["-f", "ba[ext=m4a]/ba/b"]
    else:
        a += ["--skip-download", "--write-thumbnail"] + (["--convert-thumbnails", "jpg"] if ffmpeg else [])
    return a


class Job:
    """One yt-dlp run in a thread; the UI reads its fields."""
    def __init__(self, cmd, url):
        self.cmd, self.url = cmd, url
        self.pct, self.speed, self.eta, self.done_b, self.total_b = 0.0, "", "", 0, 0
        self.stage, self.files, self.log, self.error, self.finished = "starting", [], [], "", False
        self.proc = None
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()

    def run(self):
        try:
            self.proc = subprocess.Popen(self.cmd + [self.url], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        except OSError as e:
            self.error = str(e); self.finished = True; return
        for ln in self.proc.stdout:
            ln = ln.rstrip("\n")
            if ln.startswith("NEBPROG|") or ln.startswith("download:NEBPROG|"):
                p = ln.split("NEBPROG|", 1)[1].split("|")
                try:
                    self.pct = float(p[0].strip().rstrip("%") or 0)
                except ValueError:
                    pass
                self.speed, self.eta = p[1].strip(), p[2].strip()
                for v in (p[4], p[5]):
                    try:
                        self.total_b = int(float(v)); break
                    except (ValueError, IndexError):
                        pass
                try:
                    self.done_b = int(float(p[3]))
                except (ValueError, IndexError):
                    pass
                self.stage = "downloading"
            elif ln.startswith("NEBFILE|"):
                self.files.append(ln.split("|", 1)[1]); self.stage = "finishing"
            else:
                self.log.append(ln)
                if "[Merger]" in ln or "[ExtractAudio]" in ln or "[VideoConvertor]" in ln or "[Metadata]" in ln or "[ThumbnailsConvertor]" in ln:
                    self.stage = "converting"
        rc = self.proc.wait()
        if rc != 0 and not self.files:
            self.error = friendly_error("\n".join(self.log))
        self.finished = True

    def cancel(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()


def fetch_info(url, cookies=None, timeout=60):
    cmd = ytdlp_cmd()
    a = cmd + ["-J", "--no-warnings", "--flat-playlist"] + (["--cookies", cookies] if cookies else []) + [url]
    r = subprocess.run(a, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(friendly_error(r.stderr or r.stdout))
    try:
        return json.loads(r.stdout)
    except ValueError:
        raise RuntimeError("Could not read the link's details")


def history_file():
    d = os.path.join(paths.cfg(), "svn")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "history.jsonl")


def remember(url, title, path):
    try:
        with open(history_file(), "a", encoding="utf-8") as f:
            f.write(json.dumps({"url": url, "title": title, "path": path, "when": int(time.time())}) + "\n")
    except OSError:
        pass


def read_history():
    out = []
    try:
        for ln in open(history_file(), encoding="utf-8"):
            try:
                out.append(json.loads(ln))
            except ValueError:
                pass
    except OSError:
        pass
    return out[::-1]


# ── the guided steps, in the plain terminal ──
def human(n):
    n = float(n)
    for u in ("B", "K", "M", "G", "T"):
        if n < 1024 or u == "T":
            return ("%d%s" % (n, u)) if u == "B" else ("%.1f%s" % (n, u))
        n /= 1024


def pick(title, options, default=0):
    print("\n%s" % title)
    for i, (label, note) in enumerate(options, 1):
        print("  %d  %s%s" % (i, label, ("    " + note) if note else ""))
    while True:
        r = input("Choose [%d]: " % (default + 1)).strip()
        if not r:
            return default
        if r.isdigit() and 1 <= int(r) <= len(options):
            return int(r) - 1
        print("  type a number from the list")


def guided(url="", cookies=None):
    """Ask step by step (link, video or audio, quality, folder), then download. Same engine as the flags."""
    if not ytdlp_cmd():
        print("✖ svn needs the downloader yt-dlp.\n  Termux:   pkg install yt-dlp ffmpeg\n  Anywhere: pip install -U yt-dlp\n  Then run svn again (svn --doctor checks everything).")
        return 1
    try:
        if not url:
            cb = clipboard()
            url = clean_url(input("Paste the link%s: " % (" (Enter = use the copied link)" if cb else "")).strip() or cb)
        if not url.startswith("http"):
            print("✖ that does not look like a link"); return 2
        print("Checking %s …" % urlparse(url).netloc.replace("www.", ""))
        info = fetch_info(url, cookies)
        print("\n  %s\n  %s  ·  %s" % (info.get("title", "?"), info.get("uploader") or info.get("channel") or info.get("extractor_key", ""), human_dur(info.get("duration"))))
        playlist = False
        if info.get("_type") == "playlist" and info.get("entries"):
            playlist = pick("This is a playlist (%d items)" % len(info["entries"]), [("Whole playlist", ""), ("Only the first video", "")]) == 0
        kind, fmt = [("video", "mp4"), ("audio", "mp3"), ("audio", "m4a"), ("audio", "opus"), ("thumb", "jpg")][pick(
            "What do you want to save?", [("Video (MP4)", "with sound"), ("Audio (MP3)", "works everywhere"), ("Audio (M4A)", "no re-encode, fastest"), ("Audio (OPUS)", "small, great quality"), ("Picture", "the thumbnail")])]
        quality = None
        if kind == "video":
            hs = [(h, sz) for h, sz in video_heights(info) if h >= 144]
            i = pick("Quality", [("Best available", "")] + [("%dp" % h, ("~" + human(sz)) if sz else "") for h, sz in hs])
            quality = None if i == 0 else hs[i - 1][0]
        elif kind == "audio" and fmt == "mp3":
            quality = [None, 320, 192, 128, 64][pick("Audio quality", [("Best", ""), ("320 kbps", ""), ("192 kbps", ""), ("128 kbps", ""), ("64 kbps", "voice, tiny")])]
        dirs = out_dirs(kind)
        i = pick("Save to", [(d, "") for d in dirs] + [("Somewhere else…", "")])
        outdir = dirs[i] if i < len(dirs) else os.path.expanduser(input("Folder: ").strip() or dirs[0])
    except RuntimeError as e:
        print("✖ %s" % e); return 1
    except (KeyboardInterrupt, EOFError):
        print(); return 130
    print()
    return run_plain(url, kind, quality, fmt, outdir, cookies, playlist)


# ── command line ──
def doctor():
    yd = ytdlp_cmd()
    print("svn doctor")
    if yd:
        v = subprocess.run(yd + ["--version"], capture_output=True, text=True).stdout.strip()
        print("  ✔ yt-dlp %s" % v)
    else:
        print("  ✖ yt-dlp missing → pkg install yt-dlp   (or pip install -U yt-dlp)")
    print("  %s ffmpeg %s" % ("✔" if has_ffmpeg() else "✖", "found" if has_ffmpeg() else "missing → pkg install ffmpeg  (needed for MP3 and high-quality video)"))
    d = out_dirs("video")[0]
    shared = os.path.isdir(os.path.expanduser("~/storage"))
    print("  %s phone storage %s" % ("✔" if shared else "✖", "linked (~/storage)" if shared else "not linked → run: termux-setup-storage"))
    print("  saves to: %s" % d)
    print("  %s clipboard link %s" % ("✔" if shutil.which("termux-clipboard-get") else "○", "available" if shutil.which("termux-clipboard-get") else "needs Termux:API (optional)"))
    return 0 if yd else 1


def list_formats(url, cookies):
    try:
        info = fetch_info(url, cookies)
    except Exception as e:
        print("✖ %s" % e); return 1
    print("%s\n  %s  ·  %s" % (info.get("title", "?"), info.get("uploader", ""), human_dur(info.get("duration"))))
    print("\n  VIDEO   " + ("  ".join("%dp (~%s)" % (h, human(s) if s else "?") for h, s in video_heights(info)) or "best available"))
    abrs = sorted({int(f.get("abr")) for f in info.get("formats", []) if f.get("abr") and f.get("vcodec") in (None, "none")}, reverse=True)
    print("  AUDIO   " + (", ".join("%dk" % a for a in abrs) or "best") + "   →  mp3 / m4a / opus")
    return 0


def run_plain(url, kind, quality, fmt, outdir, cookies, playlist):
    yd = ytdlp_cmd()
    if not yd:
        print("✖ yt-dlp is missing: pkg install yt-dlp ffmpeg"); return 1
    outdir = os.path.expanduser(outdir or out_dirs(kind)[0])
    os.makedirs(outdir, exist_ok=True)
    args = build_args(kind, quality, fmt, outdir, "%(title).80s [%(id)s].%(ext)s", cookies, playlist, has_ffmpeg())
    print("→ %s  (%s%s) into %s" % (url, kind, (" " + str(quality) + ("p" if kind == "video" else "k")) if quality else " best", outdir))
    job = Job(yd + args, url)
    last = -1
    while not job.finished:
        time.sleep(0.3)
        if int(job.pct) != last and job.stage == "downloading":
            last = int(job.pct)
            sys.stdout.write("\r  %5.1f%%  %s  ETA %s   " % (job.pct, job.speed, job.eta)); sys.stdout.flush()
    print()
    if job.error:
        print("✖ %s" % job.error); return 1
    for f in job.files:
        print("✔ saved %s" % f); remember(url, os.path.basename(f), f)
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    nhelp.maybe_help("svn", argv)
    ap = argparse.ArgumentParser(prog="svn", add_help=False)
    ap.add_argument("urls", nargs="*")
    ap.add_argument("-a", "--audio", action="store_true")
    ap.add_argument("-v", "--video", nargs="?", const="best")
    ap.add_argument("-f", "--format")
    ap.add_argument("-q", "--quality")
    ap.add_argument("-o", "--out")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--cookies")
    ap.add_argument("-y", "--yes", action="store_true")
    ap.add_argument("--playlist", action="store_true")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--doctor", action="store_true")
    a = ap.parse_args(argv)
    words = [u for u in a.urls]
    if words[:1] == ["history"]:
        h = read_history()
        if not h:
            print("Nothing saved yet."); return 0
        for e in h[:30]:
            print("%s  %s\n    %s" % (time.strftime("%Y-%m-%d %H:%M", time.localtime(e.get("when", 0))), e.get("title", "")[:60], e.get("path", "")))
        return 0
    if words[:1] == ["sites"]:
        print(SITES); return 0
    if a.doctor or words[:1] == ["doctor"]:
        return doctor()
    if a.update or words[:1] == ["update"]:
        cmd = [sys.executable, "-m", "pip", "install", "-U", "yt-dlp"] if not shutil.which("pkg") else ["pkg", "upgrade", "-y", "yt-dlp"]
        print("Updating yt-dlp: " + " ".join(cmd)); return subprocess.call(cmd)
    urls = [clean_url(u) for u in words if u.startswith("http") or "." in u]
    if a.list and urls:
        return list_formats(urls[0], a.cookies)
    kind = "audio" if a.audio or (a.format in ("mp3", "m4a", "opus")) else ("video" if (a.video or a.format == "mp4" or a.yes) else None)
    if kind and urls:
        fmt = a.format or ("mp3" if kind == "audio" else "mp4")
        q = a.quality or (a.video if a.video not in (None, "best") else None)
        q = int(re.sub(r"\D", "", str(q))) if q else None
        rc = 0
        for u in urls:
            rc = run_plain(u, kind, q, fmt, a.out, a.cookies, a.playlist) or rc
        return rc
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("svn needs a terminal for the questions. Use flags instead: svn <link> -a  or  svn <link> -v 720"); return 2
    return guided(urls[0] if urls else "", a.cookies)


if __name__ == "__main__":
    sys.exit(main())
