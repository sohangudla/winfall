"""winfall: a Freefall-style screen agent for Windows.

    winfall run "open notepad and write a haiku"          # dry run (default)
    winfall run --live "open notepad and write a haiku"   # really acts
    winfall run --guide "how do I change my wallpaper"    # explains, never acts
    winfall run --demo                                    # offline, no API call
    winfall                                               # interactive prompt
    winfall doctor                                        # check setup
"""
from __future__ import annotations

import argparse
import sys

from . import __version__


def _ask(prompt: str) -> bool:
    try:
        return input(f"\n  ?? {prompt} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def _popup_ask(prompt: str) -> bool:
    """Yes/No dialog on top of every window, so it works while other apps have focus."""
    try:
        import ctypes
        MB_YESNO, MB_ICONWARNING, MB_TOPMOST, MB_SETFOREGROUND, IDYES = 0x4, 0x30, 0x40000, 0x10000, 6
        return ctypes.windll.user32.MessageBoxW(
            None, prompt, "Winfall: allow this step?",
            MB_YESNO | MB_ICONWARNING | MB_TOPMOST | MB_SETFOREGROUND) == IDYES
    except Exception:
        return _ask(prompt)


def _speak(text: str):
    """Say `text` with Windows' built-in voice (no extra install)."""
    import os
    import subprocess
    env = dict(os.environ, WINFALL_SAY=text[:400])
    subprocess.Popen(
        ["powershell", "-NoProfile", "-Command",
         "Add-Type -AssemblyName System.Speech; "
         "(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak($env:WINFALL_SAY)"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _api_error_message(e: Exception) -> str | None:
    """A one-line explanation for API errors, without importing either SDK up front."""
    mod, name = type(e).__module__, type(e).__name__
    if isinstance(e, TypeError) and "authentication" in str(e):
        return ("no Claude credentials found. Sign in with `ant auth login`, or set "
                "$env:ANTHROPIC_API_KEY = '<your key>'")
    if mod.startswith("anthropic"):
        if name == "AuthenticationError":
            return "Claude rejected the credentials (401). Check or renew your key / sign-in."
        if name == "APIConnectionError":
            return "could not reach the Claude API. Check your internet connection."
        return f"Claude API error {getattr(e, 'status_code', '')}: {getattr(e, 'message', e)}"
    if mod.startswith("google"):
        code = getattr(e, "code", "")
        msg = getattr(e, "message", "") or str(e)
        if code in (401, 403) or "API key" in msg:
            return ("Gemini rejected the key. Make one at aistudio.google.com/apikey and set "
                    "$env:GEMINI_API_KEY = '<your key>'")
        return f"Gemini API error {code}: {msg[:300]}"
    return None


def doctor() -> int:
    import importlib
    import os
    ok = True
    print(f"winfall {__version__} on {sys.platform}, Python {sys.version.split()[0]}")
    if sys.platform != "win32":
        print("  ! built for Windows; other systems may partly work")
    for mod in ("anthropic", "google.genai", "mss", "PIL", "pyautogui", "pynput", "pyperclip",
                "pyaudio"):
        try:
            importlib.import_module(mod)
            print(f"  ok  {mod}")
        except Exception as e:
            ok = False
            print(f"  !!  {mod}: {e}")
    creds = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
    gcreds = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    print("  ok  GEMINI_API_KEY set" if gcreds else
          "  ..  no GEMINI_API_KEY; get a free key at aistudio.google.com/apikey")
    print("  ok  ANTHROPIC_API_KEY set" if creds else
          "  ..  no ANTHROPIC_API_KEY; fine if you signed in with `ant auth login`")
    try:
        from .screen import capture
        f = capture()
        print(f"  ok  screen capture {f.screen_w}x{f.screen_h} -> sent as {f.width}x{f.height}")
    except Exception as e:
        ok = False
        print(f"  !!  screen capture: {e}")
    return 0 if ok else 1


def build_agent(args, log=print, ask=None):
    from .agent import Agent
    from .executor import DryRunExecutor, LiveExecutor
    from .planner import ClaudePlanner, FakePlanner
    from .safety import Gate
    from .stop import EscStop

    live = args.live and not args.guide and not args.demo  # demo never acts
    stopper = EscStop(on_stop=lambda: log("\n  [Esc Esc] stopping..."))
    listening = stopper.start()
    if args.demo:
        planner = FakePlanner()
    elif args.provider == "gemini":
        from .planner import GeminiPlanner
        planner = GeminiPlanner(model=args.model, guide=args.guide)
    else:
        planner = ClaudePlanner(model=args.model or "claude-opus-5-5", effort=args.effort,
                                guide=args.guide)
    executor = LiveExecutor(log, stopper.event) if live else DryRunExecutor(log)
    if args.demo:
        from .screen import Frame
        capture = lambda: Frame("", 1280, 720, 1280, 720)  # noqa: E731
    else:
        from .screen import capture as cap
        opts = getattr(planner, "capture_opts", {})
        capture = lambda: cap(args.monitor, **opts)  # noqa: E731
    agent = Agent(planner, executor, Gate(ask or _ask, live), capture, log,
                  max_steps=args.max_steps, stop_event=stopper.event)
    mode = "GUIDE" if args.guide else ("LIVE" if live else "DRY RUN")
    log(f"winfall [{mode}] provider={'demo' if args.demo else args.provider} model={getattr(planner, 'model', 'demo')}"
        + ("  (Esc Esc to stop, or slam the mouse into a corner)" if listening and live else ""))
    return agent, stopper


def run_task(agent, task: str, speak: bool = False, audio: bytes | None = None) -> int:
    import time
    t0 = time.perf_counter()
    try:
        res = agent.run(task, audio=audio)
    except Exception as e:
        msg = _api_error_message(e)
        if msg is None:
            raise
        print(f"\n=> {msg}")
        return 2
    res.summary = f"{res.summary}  ({time.perf_counter() - t0:.1f}s)"
    print(f"\n=> {res.status}: {res.summary}")
    if speak and res.summary:
        _speak(res.summary)
    return 0 if res.status == "done" else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="winfall", description="Voice and screen agent for Windows.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="run one task (or start a prompt if none given)")
    r.add_argument("task", nargs="*", help="what to do")
    lp = sub.add_parser("listen", help="voice mode: hold a hotkey, speak, release")
    lp.add_argument("--hotkey", default="ctrl+space", help='push-to-talk key, e.g. "ctrl+space", "f8"')
    lp.add_argument("--speak", action="store_true", help="say the result out loud")
    for r in (r, lp):
      r.add_argument("--live", action="store_true", help="really move the mouse and type (asks before risky steps)")
      r.add_argument("--guide", action="store_true", help="explain and point; never act")
      r.add_argument("--demo", action="store_true", help="offline scripted planner, no API call")
      r.add_argument("--provider", choices=["claude", "gemini"], default=None,
                     help="planner backend (default: gemini if GEMINI_API_KEY is set and no Anthropic key)")
      r.add_argument("--model", default=None, help="model id (default per provider)")
      r.add_argument("--effort", default="low", choices=["low", "medium", "high", "xhigh", "max"])
      r.add_argument("--max-steps", type=int, default=15)
      r.add_argument("--monitor", type=int, default=1, help="1 = primary monitor")
    sub.add_parser("doctor", help="check dependencies, credentials and screen capture")
    sub.add_parser("models", help="list Gemini models your key can use")
    args = p.parse_args(argv)

    if args.cmd == "doctor":
        return doctor()
    if args.cmd == "models":
        from .planner import GeminiPlanner
        g = GeminiPlanner()
        for n in g.list_models():
            print(n)
        print(f"\nwinfall would pick: {g.pick_model()}")
        return 0
    if args.cmd is None:
        args = p.parse_args(["run"] + (sys.argv[1:] if argv is None else argv))

    if args.provider is None:
        import os
        has_gemini = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        has_claude = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
        args.provider = "gemini" if has_gemini and not has_claude else "claude"
    if args.cmd == "listen":
        return listen(args)
    agent, stopper = build_agent(args)
    try:
        if args.task or args.demo:
            return run_task(agent, " ".join(args.task) or "demo")
        print("Type a task (or an instant command like 'scroll down', 'new tab'). Empty line quits.")
        while True:
            try:
                task = input("\nwinfall> ").strip()
            except EOFError:
                break
            if not task:
                break
            agent.stop.clear()
            run_task(agent, task)
        return 0
    except KeyboardInterrupt:
        print("\n=> stopped (Ctrl+C)")
        return 130
    finally:
        stopper.stop()


def listen(args) -> int:
    import os

    from .voice import listen_loop, transcribe_gemini
    if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
        print("Voice mode turns speech into text with Gemini: set $env:GEMINI_API_KEY first.")
        return 2
    args.demo = False
    agent, stopper = build_agent(args, ask=_popup_ask)

    from .planner import GeminiPlanner
    hears = isinstance(agent.planner, GeminiPlanner)  # Gemini takes audio directly

    def handle(text, wav):
        agent.stop.clear()
        run_task(agent, text or "", speak=args.speak, audio=None if text else wav)

    try:
        listen_loop(args.hotkey, handle,
                    transcribe=None if hears else (lambda wav: transcribe_gemini(wav)))
    except KeyboardInterrupt:
        print("\n=> voice mode off")
    finally:
        stopper.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
