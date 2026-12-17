"""The command language the planner writes: one command per line.

    click X Y            double_click X Y      right_click X Y      move X Y
    drag X1 Y1 X2 Y2     scroll up|down [N]    type "text"          press KEY[+KEY...]
    open "App name"      wait SECONDS          confirm "why"        say "message"
    done "summary"

Coordinates are pixels in the screenshot the planner was shown.
"""
from __future__ import annotations

import shlex
from dataclasses import dataclass, field

POINT_CMDS = {"click", "double_click", "right_click", "move"}
TEXT_CMDS = {"type", "open", "confirm", "say", "done", "heard"}
ALL_CMDS = POINT_CMDS | TEXT_CMDS | {"drag", "scroll", "press", "wait"}

KEY_ALIASES = {
    "cmd": "win", "command": "win", "super": "win", "meta": "win",
    "control": "ctrl", "option": "alt", "return": "enter", "esc": "escape",
    "del": "delete", "pgup": "pageup", "pgdn": "pagedown",
}


class CommandError(ValueError):
    pass


@dataclass
class Command:
    name: str
    args: list = field(default_factory=list)
    raw: str = ""

    @property
    def text(self) -> str:
        return self.args[0] if self.name in TEXT_CMDS and self.args else ""

    def __str__(self) -> str:
        return self.raw or f"{self.name} {' '.join(map(str, self.args))}".strip()


def _ints(parts: list[str], n: int, name: str) -> list[int]:
    if len(parts) != n:
        raise CommandError(f"{name} needs {n} numbers, got {len(parts)}")
    try:
        return [int(round(float(p))) for p in parts]
    except ValueError:
        raise CommandError(f"{name}: coordinates must be numbers") from None


NAMED_KEYS = {
    "enter", "tab", "space", "backspace", "delete", "escape", "up", "down", "left", "right",
    "home", "end", "pageup", "pagedown", "insert", "ctrl", "shift", "alt", "win", "capslock",
    "printscreen", "apps", "volumeup", "volumedown", "volumemute", "playpause", "nexttrack",
    "prevtrack", "numlock", "scrolllock", "pause",
} | {f"f{i}" for i in range(1, 25)}


def normalize_keys(spec: str) -> list[str]:
    keys = [k.strip().lower() for k in spec.replace(" ", "+").split("+") if k.strip()]
    if not keys:
        raise CommandError("press needs at least one key")
    keys = [KEY_ALIASES.get(k, k) for k in keys]
    for k in keys:
        if len(k) != 1 and k not in NAMED_KEYS:
            raise CommandError(f"unknown key {k!r}")
    return keys


def parse_line(line: str) -> Command | None:
    """Parse one line. Blank lines and # comments return None."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    line = line.lstrip("-*• ").strip()  # tolerate bullet lists
    if not line:
        return None
    try:
        parts = shlex.split(line, posix=True)
    except ValueError as e:
        raise CommandError(f"cannot parse {line!r}: {e}") from None
    if not parts:
        return None
    name, rest = parts[0].lower(), parts[1:]
    name = {"doubleclick": "double_click", "rightclick": "right_click", "key": "press",
            "hotkey": "press", "launch": "open", "finish": "done"}.get(name, name)
    if name not in ALL_CMDS:
        raise CommandError(f"unknown command {parts[0]!r}")

    if name in POINT_CMDS:
        args = _ints(rest, 2, name)
    elif name == "drag":
        args = _ints(rest, 4, name)
    elif name == "scroll":
        if not rest or rest[0].lower() not in ("up", "down", "left", "right"):
            raise CommandError("scroll needs a direction: up, down, left or right")
        amount = _ints(rest[1:], 1, name)[0] if len(rest) > 1 else 5
        args = [rest[0].lower(), max(1, min(amount, 50))]
    elif name == "press":
        if not rest:
            raise CommandError("press needs a key")
        args = normalize_keys("+".join(rest))
    elif name == "wait":
        try:
            secs = float(rest[0]) if rest else 1.0
        except ValueError:
            raise CommandError("wait needs a number of seconds") from None
        args = [max(0.0, min(secs, 30.0))]
    else:  # text commands
        if name in ("type", "open") and not rest:
            raise CommandError(f"{name} needs text")
        text = " ".join(rest)
        if name == "type":
            text = text.replace("\\n", "\n").replace("\\t", "\t")
        args = [text]
    return Command(name, args, line)


def parse_plan(text: str) -> tuple[list[Command], list[str]]:
    """Parse a whole planner reply. Returns (commands, errors)."""
    cmds, errors = [], []
    for line in text.splitlines():
        try:
            cmd = parse_line(line)
        except CommandError as e:
            errors.append(str(e))
            continue
        if cmd:
            cmds.append(cmd)
    return cmds, errors
