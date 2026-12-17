"""Instant commands: common requests handled without any model call."""
from __future__ import annotations

import re

from .commands import Command, CommandError, parse_line

PHRASES = [
    (r"scroll (up|down|left|right)(?: (\d+))?", lambda m: f"scroll {m[1]} {m[2] or 5}"),
    (r"(?:go to )?next tab", lambda m: "press ctrl+tab"),
    (r"(?:go to )?previous tab|prev tab", lambda m: "press ctrl+shift+tab"),
    (r"new tab", lambda m: "press ctrl+t"),
    (r"(?:go )?back", lambda m: "press alt+left"),
    (r"(?:go )?forward", lambda m: "press alt+right"),
    (r"refresh|reload", lambda m: "press f5"),
    (r"copy", lambda m: "press ctrl+c"),
    (r"paste", lambda m: "press ctrl+v"),
    (r"undo", lambda m: "press ctrl+z"),
    (r"redo", lambda m: "press ctrl+y"),
    (r"select all", lambda m: "press ctrl+a"),
    (r"save", lambda m: "press ctrl+s"),
    (r"show desktop", lambda m: "press win+d"),
    (r"switch (?:app|window)", lambda m: "press alt+tab"),
    (r"(?:open|launch|start) ([\w.+\- ]{1,40})", lambda m: f'open "{m[1]}"'),
    (r"type \"(.+)\"", lambda m: 'type "' + m[1].replace('"', '\\"') + '"'),
    (r"press (.+)", lambda m: f"press {m[1]}"),
    (r"wait(?: (\d+(?:\.\d+)?))?(?: seconds?)?", lambda m: f"wait {m[1] or 1}"),
]


def match(text: str) -> Command | None:
    """Return a Command if `text` is an instant command, else None."""
    t = text.strip().rstrip(".!").strip()
    low = t.lower()
    for pattern, build in PHRASES:
        m = re.fullmatch(pattern, low)
        if m:
            if pattern.startswith("(?:open") and re.search(r"\b(and|then|search|find|for)\b", low):
                return None  # a multi-step request: let the planner handle it
            if pattern.startswith("(?:open") or pattern.startswith("type"):
                m = re.fullmatch(pattern, t, re.I)  # keep the user's casing
            try:
                return parse_line(build(m))
            except CommandError:
                return None
    # A raw command line typed by the user ("click 100 200", "press ctrl+t").
    # Free sentences ("open notepad and write a poem") go to the model instead.
    try:
        cmd = parse_line(t)
    except CommandError:
        return None
    if not cmd or cmd.name in ("done", "say", "confirm", "heard"):
        return None
    if cmd.name in ("open", "type") and '"' not in t:
        return None
    return cmd
