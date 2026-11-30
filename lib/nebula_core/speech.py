"""Speaking and listening for voice-first tools (Jarvis).

speak(text)  -> a handle with .alive()/.stop(); uses Nebula's own voice (Piper, then espeak/festival/termux-tts) so it sounds like the rest of Nebula
listen()     -> text from the microphone via Termux:API's speech-to-text, or None
Test hooks: NEBULA_TTS_CMD (a command to run instead of speaking), NEBULA_STT_CMD (a command whose stdout is the heard text).
"""
import os
import shlex
import shutil
import subprocess
import time

from . import paths

_SPEAK = r'''
source "$NEBULA_HOME/lib/ui.sh" 2>/dev/null
source "$NEBULA_HOME/lib/voice.sh" 2>/dev/null
if voice::onnx_ready; then voice::_onnx_say "$1" || voice::_legacy_say "$1"; else voice::_legacy_say "$1"; fi
'''


class Handle:
    def __init__(self, proc=None, until=0.0):
        self.proc, self.until = proc, until

    def alive(self):
        if self.proc is not None:
            return self.proc.poll() is None
        return time.time() < self.until          # silent mode: pretend to speak for a natural time

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except OSError:
                pass
        self.until = 0.0


def muted():
    return os.environ.get("NEBULA_VOICE", "1") == "0"


def can_speak():
    if os.environ.get("NEBULA_TTS_CMD"):
        return True
    return any(shutil.which(c) for c in ("espeak", "espeak-ng", "festival", "termux-tts-speak")) or os.path.exists(os.path.join(paths.cfg(), "voices"))


def can_listen():
    return bool(os.environ.get("NEBULA_STT_CMD") or shutil.which("termux-speech-to-text"))


def reading_time(text):
    return max(1.2, len(text.split()) * 0.36)


def speak(text, force_silent=False):
    text = (text or "").strip()
    if not text:
        return Handle()
    if force_silent or muted():
        return Handle(until=time.time() + reading_time(text))
    cmd = os.environ.get("NEBULA_TTS_CMD")
    try:
        if cmd:
            return Handle(subprocess.Popen(shlex.split(cmd) + [text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        if not can_speak():
            return Handle(until=time.time() + reading_time(text))
        env = dict(os.environ, NEBULA_HOME=paths.home(), NEBULA_CFG=paths.cfg())
        return Handle(subprocess.Popen(["bash", "-c", _SPEAK, "_", text], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    except OSError:
        return Handle(until=time.time() + reading_time(text))


def listen(timeout=25):
    cmd = os.environ.get("NEBULA_STT_CMD")
    try:
        if cmd:
            r = subprocess.run(shlex.split(cmd), capture_output=True, text=True, timeout=timeout)
        elif shutil.which("termux-speech-to-text"):
            r = subprocess.run(["termux-speech-to-text"], capture_output=True, text=True, timeout=timeout)
        else:
            return None
        t = (r.stdout or "").strip()
        return t or None
    except (subprocess.TimeoutExpired, OSError):
        return None
