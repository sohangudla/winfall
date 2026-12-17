"""The observe -> plan -> gate -> act loop."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from . import instant
from .commands import parse_plan
from .safety import Gate


POINTER = {"click", "double_click", "right_click", "drag", "move"}
SCREEN_KEYS = {"enter", "win", "tab", "escape", "f5", "t", "w", "n"}


def changes_screen(cmd) -> bool:
    """Commands after which earlier screenshot coordinates can no longer be trusted."""
    if cmd.name in ("open", "click", "double_click", "right_click", "drag"):
        return True
    if cmd.name == "press":
        return bool(set(cmd.args) & SCREEN_KEYS) or "alt" in cmd.args or "ctrl" in cmd.args
    return False


@dataclass
class Result:
    status: str                 # done | stopped | max_steps | error
    summary: str = ""
    history: list[str] = field(default_factory=list)


class Agent:
    def __init__(self, planner, executor, gate: Gate, capture, log=print,
                 max_steps: int = 15, stop_event: threading.Event | None = None,
                 settle: float = 0.4):
        self.planner, self.executor, self.gate, self.capture = planner, executor, gate, capture
        self.log, self.max_steps, self.settle = log, max_steps, settle
        self.stop = stop_event or threading.Event()

    def run(self, task: str, audio: bytes | None = None) -> Result:
        history: list[str] = []
        if audio is not None:
            return self._run_steps(task, history, audio)

        # Instant path: no screenshot, no model call.
        cmd = instant.match(task)
        if cmd and cmd.name not in ("click", "double_click", "right_click", "move", "drag"):
            ok, note = self.gate.check(cmd)
            if not ok:
                return Result("done", f"skipped: {note}", [f"{cmd} -> {note}"])
            out = self.executor.run(cmd, None)
            return Result("done", f"instant: {cmd} ({out})", [f"{cmd} -> {out}"])

        return self._run_steps(task, history, None)

    def _run_steps(self, task: str, history: list[str], audio: bytes | None) -> Result:
        for step in range(1, self.max_steps + 1):
            if self.stop.is_set():
                return Result("stopped", "stopped by Esc Esc", history)
            frame = self.capture()
            to_frame = getattr(self.planner, "coord_frame", None)
            act_frame = to_frame(frame) if to_frame else frame
            self.log(f"step {step}: planning...")
            t0 = time.perf_counter()
            if audio is not None:
                reply = self.planner.plan(task, history, frame, audio=audio)
                audio = None
            else:
                reply = self.planner.plan(task, history, frame)
            self.log(f"  (model answered in {time.perf_counter() - t0:.1f}s)")
            cmds, errors = parse_plan(reply)
            for e in errors:
                self.log(f"  ! {e}")
                history.append(f"(your line was rejected: {e})")
            if not cmds:
                history.append("(no valid commands; write commands from the list)")
                continue
            changed = False  # has this turn already changed what is on screen?
            for cmd in cmds:
                if self.stop.is_set():
                    return Result("stopped", "stopped by Esc Esc", history)
                if cmd.name == "heard":
                    if not cmd.text.strip():
                        return Result("done", "didn't catch that", history)
                    task = cmd.text
                    self.log(f'  heard: "{task}"')
                    continue
                if cmd.name == "say":
                    self.log(f"  Winfall: {cmd.text}")
                    history.append(str(cmd))
                    continue
                if cmd.name == "done":
                    history.append(str(cmd))
                    return Result("done", cmd.text, history)
                if changed and cmd.name in POINTER:
                    # The model chose these coordinates from a screenshot that is now out of
                    # date (e.g. Chrome's profile picker had not opened yet). Look again first.
                    self.log(f"  - {cmd}  [deferred: screen changed, taking a new screenshot]")
                    history.append(f"(stopped before `{cmd}`: the screen changed, so look at the "
                                   "new screenshot and give fresh coordinates)")
                    break
                ok, note = self.gate.check(cmd)
                if not ok:
                    self.log(f"  - {cmd}  [{note}]")
                    history.append(f"{cmd} -> not run: {note}")
                    if note == "declined by user":
                        return Result("stopped", "user declined a step", history)
                    continue
                try:
                    out = self.executor.run(cmd, act_frame)
                except Exception as e:  # e.g. pyautogui fail-safe
                    return Result("error", f"{type(e).__name__}: {e}", history)
                history.append(f"{cmd} -> {out}")
                if changes_screen(cmd):
                    changed = True
            time.sleep(self.settle)
        return Result("max_steps", f"stopped after {self.max_steps} steps", history)
