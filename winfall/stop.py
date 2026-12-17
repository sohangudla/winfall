"""Kill switch: press Esc twice within 0.6 s to stop everything."""
from __future__ import annotations

import threading
import time


class EscStop:
    def __init__(self, window: float = 0.6, on_stop=None):
        self.event = threading.Event()
        self.window = window
        self.on_stop = on_stop
        self._last = 0.0
        self._listener = None

    def start(self) -> bool:
        try:
            from pynput import keyboard
        except ImportError:
            return False

        def on_press(key):
            if key == keyboard.Key.esc:
                now = time.monotonic()
                if now - self._last <= self.window:
                    self.event.set()
                    if self.on_stop:
                        self.on_stop()
                self._last = now

        self._listener = keyboard.Listener(on_press=on_press, daemon=True)
        self._listener.start()
        return True

    def stop(self):
        if self._listener:
            self._listener.stop()
