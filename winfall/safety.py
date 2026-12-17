"""Safety gate: every command passes through here before the executor sees it."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from .commands import Command

# Words that make a step (or the planner's stated reason) need a human yes.
RISKY_WORDS = re.compile(
    r"\b(send|submit|post|publish|delete|remove|erase|wipe|format|uninstall|pay|payment|"
    r"purchase|buy|checkout|order|transfer|wire|withdraw|password|passcode|pin|otp|"
    r"credit card|card number|cvv|ssn|shutdown|restart|reboot|sign out|log ?out|"
    r"rm -rf|del /|rmdir|reg delete|diskpart|bcdedit)\b",
    re.I,
)
# Key combos that close, delete, lock or run things.
RISKY_KEYS = {
    ("alt", "f4"), ("ctrl", "w"), ("ctrl", "shift", "w"), ("delete",), ("shift", "delete"),
    ("ctrl", "alt", "delete"), ("win", "l"), ("win", "r"), ("win", "x"), ("ctrl", "enter"),
}
# Things the agent never does, even with a yes.
BLOCKED_TEXT = re.compile(r"(format\s+[a-z]:|rm\s+-rf\s+/|del\s+/[sq].*\\\*|diskpart|bcdedit|cipher\s+/w)", re.I)


@dataclass
class Verdict:
    allow: bool
    needs_confirm: bool
    reason: str = ""


def assess(cmd: Command, context: str = "") -> Verdict:
    """Classify one command. `context` is the planner's pending `confirm` reason, if any."""
    if cmd.name == "type" and BLOCKED_TEXT.search(cmd.text):
        return Verdict(False, False, "blocked: destructive system command")
    if cmd.name in ("say", "done", "wait", "move", "scroll", "confirm"):
        return Verdict(True, False)
    if context:
        return Verdict(True, True, context)
    if cmd.name == "press" and tuple(cmd.args) in RISKY_KEYS:
        return Verdict(True, True, f"key combo {'+'.join(cmd.args)}")
    if cmd.name in ("type", "open") and RISKY_WORDS.search(cmd.text):
        return Verdict(True, True, f"{cmd.name} text looks sensitive")
    return Verdict(True, False)


class Gate:
    """Holds the confirm callback and tracks planner `confirm` lines."""

    def __init__(self, ask: Callable[[str], bool], live: bool):
        self.ask = ask
        self.live = live
        self.pending_reason = ""

    def check(self, cmd: Command) -> tuple[bool, str]:
        """Return (run_it, note)."""
        if cmd.name == "confirm":
            self.pending_reason = cmd.text or "planner asked for confirmation"
            return False, f"next step flagged: {self.pending_reason}"
        v = assess(cmd, self.pending_reason)
        if cmd.name not in ("say", "wait"):
            self.pending_reason = ""  # a confirm covers exactly the next action
        if not v.allow:
            return False, v.reason
        if v.needs_confirm and self.live:
            if not self.ask(f"About to run: {cmd}  ({v.reason}). Allow?"):
                return False, "declined by user"
            return True, "approved by user"
        return True, v.reason
