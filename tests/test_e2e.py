"""End-to-end tests for Winfall (CLI, voice push-to-talk, safety popups, Esc-Esc stop, Gemini & Claude planners)."""
from __future__ import annotations

import base64
import io
import os
import subprocess
import sys
import threading
import time
import types
import wave
from pathlib import Path

import pytest
from PIL import Image
from pynput.keyboard import Key

from winfall import cli, planner as planner_mod
from winfall.agent import Agent
from winfall.commands import parse_line
from winfall.executor import DryRunExecutor, LiveExecutor
from winfall.planner import ClaudePlanner, GeminiPlanner
from winfall.safety import Gate
from winfall.screen import Frame
from winfall.stop import EscStop
from winfall.voice import RATE, PushToTalk, listen_loop

ROOT = Path(__file__).resolve().parent.parent


def _make_wav(seconds: float = 0.8) -> bytes:
    buf = io.BytesIO()
    n_samples = int(RATE * seconds)
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"\x01\x00" * n_samples)
    return buf.getvalue()


def _make_jpeg_frame(width: int = 1280, height: int = 720, screen_w: int = 1920, screen_h: int = 1080) -> Frame:
    img = Image.new("RGB", (width, height), color=(30, 40, 50))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=70)
    return Frame(base64.b64encode(buf.getvalue()).decode(), width, height, screen_w, screen_h, mime="image/jpeg")


def _fake_pyautogui(events: list):
    pg = types.ModuleType("pyautogui")
    pg.FAILSAFE = False
    pg.PAUSE = 0.0
    pg.click = lambda x, y: events.append(("click", x, y))
    pg.doubleClick = lambda x, y: events.append(("doubleClick", x, y))
    pg.rightClick = lambda x, y: events.append(("rightClick", x, y))
    pg.moveTo = lambda x, y, duration=0: events.append(("moveTo", x, y))
    pg.dragTo = lambda x, y, duration=0, button="left": events.append(("dragTo", x, y, button))
    pg.scroll = lambda n: events.append(("scroll", n))
    pg.hscroll = lambda n: events.append(("hscroll", n))
    pg.write = lambda text, interval=0: events.append(("write", text))
    pg.press = lambda key: events.append(("press", key))
    pg.hotkey = lambda *keys: events.append(("hotkey", keys))
    return pg


def _fake_pyperclip(initial: str = "prior-clip"):
    state = {"val": initial}
    clip = types.ModuleType("pyperclip")
    clip.paste = lambda: state["val"]
    clip.copy = lambda v: state.__setitem__("val", v)
    return clip, state


# ---- CLI subprocess E2E ---------------------------------------------------
def test_e2e_cli_version_and_demo_subprocess():
    ver = subprocess.run([sys.executable, "-m", "winfall", "--version"],
                         cwd=ROOT, capture_output=True, text=True, check=True)
    assert ver.stdout.strip() == "0.1.0"

    res = subprocess.run([sys.executable, "-m", "winfall", "run", "--demo"],
                         cwd=ROOT, capture_output=True, text=True, check=True)
    out = res.stdout
    assert "winfall [DRY RUN] provider=demo model=demo" in out
    assert "Winfall: Demo mode: no model is called." in out
    assert "[dry-run] move 200 200 -> screen (200, 200)" in out
    assert "[dry-run] click 200 200 -> screen (200, 200)" in out
    assert 'confirm "this would send a message"' in out
    assert "=> done: Demo finished." in out


def test_e2e_cli_instant_command_subprocess():
    res = subprocess.run([sys.executable, "-m", "winfall", "run", "scroll down 3"],
                         cwd=ROOT, capture_output=True, text=True, check=True)
    assert "instant: scroll down 3 (ok (dry run))" in res.stdout


def test_e2e_cli_doctor_reports_deps_and_keys():
    res = subprocess.run([sys.executable, "-m", "winfall", "doctor"],
                         cwd=ROOT, capture_output=True, text=True)
    # In headless/locked sessions BitBlt may fail with exit code 1, but all imports & key checks must report cleanly.
    assert res.returncode in (0, 1)
    assert "ok  google.genai" in res.stdout
    assert "ok  pyautogui" in res.stdout
    assert "GEMINI_API_KEY" in res.stdout
    assert "ANTHROPIC_API_KEY" in res.stdout


def test_e2e_cli_listen_requires_gemini_key():
    env = {k: v for k, v in os.environ.items() if k not in ("GEMINI_API_KEY", "GOOGLE_API_KEY")}
    res = subprocess.run([sys.executable, "-m", "winfall", "listen"],
                         cwd=ROOT, env=env, capture_output=True, text=True)
    assert res.returncode == 2
    assert "GEMINI_API_KEY" in res.stdout


# ---- Voice + Screen + Gemini + LiveExecutor E2E ---------------------------
def test_e2e_ctrl_space_voice_open_notepad_and_write_poem(monkeypatch, tmp_path):
    """Full pipeline: Ctrl+Space -> WAV audio -> GeminiPlanner (audio + screenshot) -> LiveExecutor -> TTS."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(planner_mod, "MODEL_CACHE", tmp_path / "gemini_model.txt")

    events: list = []
    fake_pg = _fake_pyautogui(events)
    fake_clip, clip_state = _fake_pyperclip("original-clipboard")
    monkeypatch.setitem(sys.modules, "pyautogui", fake_pg)
    monkeypatch.setitem(sys.modules, "pyperclip", fake_clip)

    spoken: list[str] = []
    monkeypatch.setattr(cli, "_speak", lambda text: spoken.append(text))

    # Fake screen capture returning a valid JPEG Frame
    frame = _make_jpeg_frame()
    monkeypatch.setattr("winfall.screen.capture", lambda *a, **k: frame)

    # Fake Gemini SDK calls and capture outgoing payload
    captured_calls: list = []
    replies = [
        'heard "open Notepad and write a poem"\n'
        'open "Notepad"\n'
        'wait 0.05\n'
        'type "Roses are red,\\nViolets are blue"\n'
        'done "Opened Notepad and wrote a poem."'
    ]

    class FakeGeminiClient:
        class Models:
            @staticmethod
            def generate_content(model, contents, config):
                captured_calls.append((model, contents, config))
                return types.SimpleNamespace(text=replies.pop(0))

        models = Models()

    import google.genai as genai
    monkeypatch.setattr(genai, "Client", lambda **kw: FakeGeminiClient())

    # Speed up LiveExecutor.open sleeps during E2E
    monkeypatch.setattr(time, "sleep", lambda s: None)

    # Fake Recorder producing real 0.8s WAV audio and fake Listener driving Ctrl+Space
    wav_bytes = _make_wav(0.8)
    holder: dict[str, PushToTalk] = {}

    class FakeRecorder:
        def __init__(self):
            self.recording = False

        def start(self):
            self.recording = True

        def stop(self):
            self.recording = False
            return wav_bytes, 0.8

    class FakeListener:
        def __init__(self, on_press=None, on_release=None, daemon=True):
            self.on_press = on_press
            self.on_release = on_release

        def start(self):
            pass

        def stop(self):
            pass

    monkeypatch.setattr("winfall.voice.Recorder", FakeRecorder)
    monkeypatch.setattr("pynput.keyboard.Listener", FakeListener)

    real_ptt_init = PushToTalk.__init__

    def capture_ptt(self, hotkey, on_start, on_stop):
        real_ptt_init(self, hotkey, on_start, on_stop)
        holder["ptt"] = self

    monkeypatch.setattr("winfall.voice.PushToTalk.__init__", capture_ptt)

    # Build real agent via cli.build_agent with --live and --provider gemini
    args = types.SimpleNamespace(
        live=True, guide=False, demo=False, provider="gemini",
        model="gemini-flash-latest", effort="low", max_steps=5, monitor=1,
        hotkey="ctrl+space", speak=True,
    )
    logs: list[str] = []
    agent, stopper = cli.build_agent(args, log=logs.append, ask=lambda q: True)
    agent.settle = 0.0

    def handle(text, wav):
        cli.run_task(agent, text or "", speak=True, audio=None if text else wav)
        raise KeyboardInterrupt  # exit listen_loop cleanly after 1 utterance

    def trigger_ctrl_space():
        while "ptt" not in holder:
            time.sleep(0.01)
        ptt = holder["ptt"]
        ptt._press(Key.ctrl_l)
        ptt._press(Key.space)
        ptt._release(Key.space)
        ptt._release(Key.ctrl_l)

    t = threading.Thread(target=trigger_ctrl_space, daemon=True)
    t.start()
    try:
        with pytest.raises(KeyboardInterrupt):
            listen_loop("ctrl+space", handle, log=logs.append, transcribe=None)
    finally:
        stopper.stop()

    # Verify Gemini received BOTH the WAV audio and the JPEG screenshot
    assert len(captured_calls) == 1
    model_used, contents, _ = captured_calls[0]
    assert model_used == "gemini-flash-latest"
    mime_types = [getattr(getattr(p, "inline_data", None), "mime_type", None) for p in contents]
    assert "audio/wav" in mime_types
    assert "image/jpeg" in mime_types

    # Verify LiveExecutor opened Notepad and pasted the poem via clipboard, then restored clipboard
    assert ("press", "win") in events
    assert ("write", "Notepad") in events
    assert ("press", "enter") in events
    assert ("hotkey", ("ctrl", "v")) in events
    assert clip_state["val"] == "original-clipboard"

    # Verify TTS spoke the final summary
    assert len(spoken) == 1 and "Opened Notepad and wrote a poem." in spoken[0]


# ---- Safety popup + block E2E ---------------------------------------------
def test_e2e_safety_popup_approve_decline_and_block(monkeypatch):
    events: list = []
    monkeypatch.setitem(sys.modules, "pyautogui", _fake_pyautogui(events))

    popup_calls: list[tuple] = []
    answers = iter([6, 7])  # IDYES=6, IDNO=7

    fake_user32 = types.SimpleNamespace(
        MessageBoxW=lambda hwnd, text, caption, flags: (
            popup_calls.append((text, caption, flags)) or next(answers)
        )
    )
    monkeypatch.setattr("ctypes.windll", types.SimpleNamespace(user32=fake_user32), raising=False)

    script = [
        'confirm "send email to boss"\npress ctrl+enter',
        'type "format c:"',
        'press alt+f4',
        'click 50 50\ndone "should not reach"',
    ]

    class ScriptedPlanner:
        def plan(self, task, history, frame):
            return script.pop(0)

    logs: list[str] = []
    agent = Agent(
        ScriptedPlanner(),
        LiveExecutor(logs.append),
        Gate(cli._popup_ask, live=True),
        lambda: Frame("", 100, 100, 100, 100),
        logs.append,
        settle=0.0,
    )
    res = agent.run("send email and close")

    assert res.status == "stopped"
    assert res.summary == "user declined a step"
    # First popup approved ctrl+enter; format c: blocked with NO popup; alt+f4 declined by second popup
    assert len(popup_calls) == 2
    assert "send email to boss" in popup_calls[0][0]
    assert popup_calls[0][1] == "Winfall: allow this step?"
    assert popup_calls[0][2] == (0x4 | 0x30 | 0x40000 | 0x10000)
    assert "alt+f4" in popup_calls[1][0]

    assert ("hotkey", ("ctrl", "enter")) in events
    assert ("hotkey", ("alt", "f4")) not in events
    assert ("click", 50, 50) not in events
    assert any("blocked: destructive system command" in h for h in res.history)


# ---- Esc Esc kill switch E2E ----------------------------------------------
def test_e2e_esc_esc_kill_switch_stops_live_agent(monkeypatch):
    events: list = []
    monkeypatch.setitem(sys.modules, "pyautogui", _fake_pyautogui(events))

    captured_on_press = {}

    class FakeListener:
        def __init__(self, on_press=None, daemon=True):
            captured_on_press["fn"] = on_press

        def start(self):
            pass

        def stop(self):
            pass

    monkeypatch.setattr("pynput.keyboard.Listener", FakeListener)

    stopped_logs: list[str] = []
    stopper = EscStop(window=0.6, on_stop=lambda: stopped_logs.append("stopped"))
    assert stopper.start()

    class SlowPlanner:
        def plan(self, task, history, frame):
            return 'wait 2.0\nclick 100 100\ndone "finished"'

    agent = Agent(
        SlowPlanner(),
        LiveExecutor(stopped_logs.append, stopper.event),
        Gate(lambda q: True, live=True),
        lambda: Frame("", 100, 100, 100, 100),
        stopped_logs.append,
        stop_event=stopper.event,
        settle=0.0,
    )

    def fire_esc_esc():
        time.sleep(0.1)
        captured_on_press["fn"](Key.esc)
        time.sleep(0.05)
        captured_on_press["fn"](Key.esc)

    t0 = time.perf_counter()
    threading.Thread(target=fire_esc_esc, daemon=True).start()
    res = agent.run("slow task")
    elapsed = time.perf_counter() - t0
    stopper.stop()

    assert res.status == "stopped"
    assert elapsed < 1.0
    assert ("click", 100, 100) not in events
    assert "stopped" in stopped_logs


# ---- Gemini fallback & model selection E2E --------------------------------
def test_e2e_gemini_404_and_busy_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(planner_mod, "MODEL_CACHE", tmp_path / "gemini_model.txt")
    monkeypatch.setattr(time, "sleep", lambda s: None)

    from google.genai import errors

    class FakeModels:
        def list(self):
            return [
                types.SimpleNamespace(name="models/gemini-2.5-flash", supported_actions=["generateContent"]),
                types.SimpleNamespace(name="models/gemini-2.0-flash", supported_actions=["generateContent"]),
                types.SimpleNamespace(name="models/gemini-2.5-flash-tts", supported_actions=["generateContent"]),
            ]

    import google.genai as genai
    monkeypatch.setattr(genai, "Client", lambda **kw: types.SimpleNamespace(models=FakeModels()))

    gp = GeminiPlanner()
    calls: list[str] = []

    def fake_call(model, contents, config):
        calls.append(model)
        if model == "gemini-flash-latest":
            raise errors.APIError(404, {"error": {"message": "not found"}})
        if model == "gemini-2.5-flash":
            raise errors.APIError(503, {"error": {"message": "overloaded"}})
        return types.SimpleNamespace(text='click 500 500\ndone "ok"')

    monkeypatch.setattr(gp, "_call", fake_call)
    logs: list[str] = []
    agent = Agent(
        gp,
        DryRunExecutor(logs.append),
        Gate(lambda q: True, live=False),
        lambda: _make_jpeg_frame(1280, 720, 1920, 1080),
        logs.append,
        settle=0.0,
    )
    res = agent.run("click center")
    assert res.status == "done"
    assert calls == ["gemini-flash-latest", "gemini-2.5-flash", "gemini-2.5-flash", "gemini-2.0-flash"]
    assert any("(960, 540)" in line for line in logs)
    assert (tmp_path / "gemini_model.txt").read_text() == "gemini-2.0-flash"


# ---- ClaudePlanner E2E ----------------------------------------------------
def test_e2e_claude_planner_guide_and_refusal(monkeypatch):
    captured: list[dict] = []

    class FakeBetaMessages:
        def create(self, **kwargs):
            captured.append(kwargs)
            if "guide" in kwargs["system"].lower() and "GUIDE MODE" in kwargs["system"]:
                return types.SimpleNamespace(
                    stop_reason="end_turn",
                    content=[types.SimpleNamespace(type="text", text='move 100 100\nsay "Click Start"\ndone "explained"')],
                )
            return types.SimpleNamespace(stop_reason="refusal", content=[])

    fake_client = types.SimpleNamespace(beta=types.SimpleNamespace(messages=FakeBetaMessages()))
    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda: fake_client)

    cp_guide = ClaudePlanner(guide=True)
    logs: list[str] = []
    agent = Agent(
        cp_guide,
        DryRunExecutor(logs.append),
        Gate(lambda q: True, live=False),
        lambda: _make_jpeg_frame(960, 540, 1920, 1080),
        logs.append,
        settle=0.0,
    )
    res = agent.run("how do I open settings")
    assert res.status == "done" and res.summary == "explained"
    assert "GUIDE MODE" in captured[0]["system"]
    assert any("(200, 200)" in line for line in logs)

    cp_refuse = ClaudePlanner(guide=False)
    agent2 = Agent(
        cp_refuse,
        DryRunExecutor(logs.append),
        Gate(lambda q: True, live=False),
        lambda: _make_jpeg_frame(960, 540, 1920, 1080),
        logs.append,
        settle=0.0,
    )
    res2 = agent2.run("something disallowed")
    assert res2.status == "done" and "declined" in res2.summary


# ---- Interactive REPL + API error handling + parser edge cases E2E --------
def test_e2e_cli_repl_and_api_error(monkeypatch, capsys):
    _inputs = iter(["scroll down", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(_inputs))
    rc = cli.main(["run"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "instant: scroll down 5" in out

    # Empty argv list uses run interactive mode instead of leaking pytest sys.argv
    _inputs = iter([""])
    assert cli.main([]) == 0

    # Gemini auth error returns exit code 2 cleanly
    from google.genai import errors
    monkeypatch.setenv("GEMINI_API_KEY", "bad-key")
    monkeypatch.setattr("winfall.screen.capture", lambda *a, **k: _make_jpeg_frame())

    class BadClient:
        class Models:
            @staticmethod
            def generate_content(**kw):
                raise errors.APIError(401, {"error": {"message": "API key not valid"}})

        models = Models()

    import google.genai as genai
    monkeypatch.setattr(genai, "Client", lambda **kw: BadClient())
    rc2 = cli.main(["run", "--provider", "gemini", "open notepad and write a poem"])
    out2 = capsys.readouterr().out
    assert rc2 == 2
    assert "Gemini rejected the key" in out2


def test_e2e_bullet_only_lines_do_not_crash():
    assert parse_line("-") is None
    assert parse_line("---") is None
    assert parse_line("• ") is None
