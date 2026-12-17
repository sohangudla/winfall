"""Push-to-talk: hold a hotkey, speak, release; the words become a task."""
from __future__ import annotations

import io
import queue
import threading
import time
import wave

RATE = 16000


class Recorder:
    """Records the default microphone between start() and stop()."""

    def __init__(self):
        import pyaudio
        self.pa = pyaudio.PyAudio()
        self.fmt = pyaudio.paInt16
        self.frames: list[bytes] = []
        self.stream = None
        self.started = 0.0

        self.recording = False
        self._pre: list[bytes] = []  # last ~0.3 s before the key press, so first words aren't cut

        def cb(data, *_):
            if self.recording:
                self.frames.append(data)
            else:
                self._pre = (self._pre + [data])[-5:]
            return (None, pyaudio.paContinue)

        self.stream = self.pa.open(format=self.fmt, channels=1, rate=RATE, input=True,
                                   frames_per_buffer=1024, stream_callback=cb)

    def start(self):
        self.frames = list(self._pre)
        self.started = time.monotonic()
        self.recording = True

    def stop(self) -> tuple[bytes, float]:
        """Return (wav bytes, seconds recorded)."""
        if not self.recording:
            return b"", 0.0
        self.recording = False
        secs = len(b"".join(self.frames)) / (RATE * 2)  # real audio captured
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(b"".join(self.frames))
        return buf.getvalue(), secs


class PushToTalk:
    """Calls on_start when the hotkey goes down and on_stop when it is released.

    Hotkeys look like "ctrl+space", "f8", "ctrl+alt+v".
    """

    def __init__(self, hotkey: str, on_start, on_stop):
        from pynput import keyboard
        self.kb = keyboard
        parts = [p.strip().lower() for p in hotkey.split("+")]
        self.main = self._key(parts[-1])
        self.mods = {self._mod(p) for p in parts[:-1]}
        self.held: set = set()
        self.active = False
        self.on_start, self.on_stop = on_start, on_stop
        self.listener = keyboard.Listener(on_press=self._press, on_release=self._release,
                                          daemon=True)

    def _key(self, name):
        k = self.kb.Key
        if hasattr(k, name):
            return getattr(k, name)
        if len(name) == 1 and name.isalnum():  # Windows virtual-key code for letters/digits
            return self.kb.KeyCode(vk=ord(name.upper()), char=name)
        return self.kb.KeyCode.from_char(name)

    def _mod(self, name):
        return {"ctrl": "ctrl", "control": "ctrl", "alt": "alt", "shift": "shift",
                "win": "cmd", "cmd": "cmd"}[name]

    def _modname(self, key):
        k = self.kb.Key
        for name in ("ctrl", "alt", "shift", "cmd"):
            if key in (getattr(k, name), getattr(k, name + "_l", None), getattr(k, name + "_r", None)):
                return name
        return None

    def _same(self, key):
        if key == self.main:
            return True
        # with ctrl held, letters arrive as control characters; compare virtual keys
        vk = getattr(key, "vk", None)
        return vk is not None and vk == getattr(self.main, "vk", -1)

    def _press(self, key):
        m = self._modname(key)
        if m:
            self.held.add(m)
            return
        if not self.active and self._same(key) and self.mods <= self.held:
            self.active = True
            self.on_start()

    def _release(self, key):
        m = self._modname(key)
        if m:
            self.held.discard(m)
        if self.active and (self._same(key) or (m and m in self.mods)):
            self.active = False
            self.on_stop()

    def start(self):
        self.listener.start()

    def stop(self):
        self.listener.stop()


_stt = None


def transcribe_gemini(wav: bytes, planner=None) -> str:
    """Speech to text with Gemini (uses GEMINI_API_KEY). Reuses `planner` if it is Gemini."""
    global _stt
    from google.genai import types

    from .planner import GeminiPlanner
    if planner is not None and isinstance(planner, GeminiPlanner):
        g = planner
    else:
        _stt = _stt or GeminiPlanner()
        g = _stt
    contents = [
        types.Part.from_bytes(data=wav, mime_type="audio/wav"),
        "Transcribe this voice command exactly as spoken, in its own language. "
        "Reply with only the words. If there is no clear speech, reply with nothing.",
    ]
    resp = g._generate(contents, temperature=0)
    return (resp.text or "").strip().strip('"')


def listen_loop(hotkey: str, handle_task, log=print, transcribe=transcribe_gemini):
    """Wait for push-to-talk utterances and pass each transcript to handle_task(text)."""
    rec = Recorder()
    clips: "queue.Queue[tuple[bytes, float]]" = queue.Queue()
    busy = threading.Event()

    def start():
        if busy.is_set():
            return
        log("  ● listening... (release to send)")
        rec.start()

    def stop():
        if not rec.recording:
            return
        clips.put(rec.stop())

    ptt = PushToTalk(hotkey, start, stop)
    ptt.start()
    log(f"Hold {hotkey.upper()} and speak; release to run it. Esc Esc stops a task, Ctrl+C quits.")
    try:
        while True:
            try:
                wav, secs = clips.get(timeout=0.25)
            except queue.Empty:
                continue
            if secs < 0.6:
                log("  (too short; hold the key while you speak)")
                continue
            busy.set()
            try:
                if transcribe is None:  # the planner hears the audio itself (one request)
                    log("  thinking...")
                    handle_task(None, wav)
                    continue
                log("  transcribing...")
                t0 = time.perf_counter()
                text = transcribe(wav)
                if not text:
                    log("  (didn't catch that)")
                    continue
                log(f'  heard: "{text}"  ({time.perf_counter() - t0:.1f}s)')
                handle_task(text, None)
            except Exception as e:  # keep listening after a failed request
                log(f"  ! {type(e).__name__}: {str(e)[:200]}")
            finally:
                busy.clear()
                log(f"\nReady. Hold {hotkey.upper()} to speak.")
    finally:
        ptt.stop()
