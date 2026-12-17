"""Executors: DryRun prints what it would do; Live drives the real mouse and keyboard."""
from __future__ import annotations

import time

from .commands import Command
from .screen import Frame


class DryRunExecutor:
    live = False

    def __init__(self, log=print):
        self.log = log

    def run(self, cmd: Command, frame: Frame | None) -> str:
        where = ""
        if frame and cmd.name in ("click", "double_click", "right_click", "move"):
            where = f" -> screen {frame.to_screen(*cmd.args)}"
        self.log(f"  [dry-run] {cmd}{where}")
        return "ok (dry run)"


class LiveExecutor:
    live = True

    def __init__(self, log=print, stop_event=None):
        import pyautogui
        pyautogui.FAILSAFE = True   # slam the mouse into a corner to abort
        pyautogui.PAUSE = 0.02
        self.pg = pyautogui
        self.log = log
        self.stop = stop_event

    def _xy(self, frame: Frame | None, x: int, y: int):
        return frame.to_screen(x, y) if frame else (x, y)

    def _type(self, text: str):
        if text.isascii() and len(text) <= 12 and "\n" not in text:
            self.pg.write(text, interval=0.0)
            return
        import pyperclip  # long or non-ASCII text: paste via clipboard (instant), then restore it
        old = pyperclip.paste()
        pyperclip.copy(text)
        self.pg.hotkey("ctrl", "v")
        time.sleep(0.1)
        pyperclip.copy(old)

    def run(self, cmd: Command, frame: Frame | None) -> str:
        if self.stop is not None and self.stop.is_set():
            return "stopped"
        pg, n, a = self.pg, cmd.name, cmd.args
        self.log(f"  [live] {cmd}")
        if n == "click":
            pg.click(*self._xy(frame, *a))
        elif n == "double_click":
            pg.doubleClick(*self._xy(frame, *a))
        elif n == "right_click":
            pg.rightClick(*self._xy(frame, *a))
        elif n == "move":
            pg.moveTo(*self._xy(frame, *a), duration=0.05)
        elif n == "drag":
            x1, y1 = self._xy(frame, a[0], a[1])
            x2, y2 = self._xy(frame, a[2], a[3])
            pg.moveTo(x1, y1)
            pg.dragTo(x2, y2, duration=0.25, button="left")
        elif n == "scroll":
            direction, amount = a
            clicks = amount * 120
            if direction in ("up", "down"):
                pg.scroll(clicks if direction == "up" else -clicks)
            else:
                pg.hscroll(clicks if direction == "right" else -clicks)
        elif n == "type":
            self._type(cmd.text)
        elif n == "press":
            pg.hotkey(*a) if len(a) > 1 else pg.press(a[0])
        elif n == "open":
            pg.press("win")
            time.sleep(0.4)
            pg.write(cmd.text, interval=0.0)
            time.sleep(0.6)
            pg.press("enter")
            time.sleep(0.8)
        elif n == "wait":
            end = time.time() + a[0]
            while time.time() < end and not (self.stop and self.stop.is_set()):
                time.sleep(0.05)
        return "ok"
