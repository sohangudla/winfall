import threading

import pytest

from winfall import instant
from winfall.agent import Agent
from winfall.commands import CommandError, parse_line, parse_plan
from winfall.executor import DryRunExecutor
from winfall.planner import FakePlanner
from winfall.safety import Gate, assess
from winfall.screen import Frame, resized_size


# ---- commands -------------------------------------------------------------
def test_parse_basic():
    assert parse_line("click 10 20").args == [10, 20]
    assert parse_line('type "hello world"').text == "hello world"
    assert parse_line("press cmd+T").args == ["win", "t"]
    assert parse_line("scroll down").args == ["down", 5]
    assert parse_line("- double_click 1.6 2").args == [2, 2]
    assert parse_line("# comment") is None


@pytest.mark.parametrize("bad", ["click 10", "fly 1 2", "press the submit button",
                                 "wait for it", "scroll sideways", 'type "unterminated'])
def test_parse_rejects(bad):
    with pytest.raises(CommandError):
        parse_line(bad)


def test_parse_plan_collects_errors():
    cmds, errs = parse_plan("click 1 2\nbogus\n\ndone \"ok\"")
    assert [c.name for c in cmds] == ["click", "done"]
    assert len(errs) == 1


# ---- instant --------------------------------------------------------------
@pytest.mark.parametrize("text,expected", [
    ("scroll down", "scroll"), ("next tab", "press"), ("Open Notepad", "open"),
    ('type "hi"', "type"), ("press ctrl+t", "press"), ("click 5 5", "click"),
])
def test_instant_matches(text, expected):
    assert instant.match(text).name == expected


def test_instant_keeps_case_and_defers_multistep():
    assert instant.match("open Visual Studio Code").text == "Visual Studio Code"
    assert instant.match("open chrome and search for cats") is None
    assert instant.match("write an email to my boss") is None


# ---- safety ---------------------------------------------------------------
def test_assess():
    assert assess(parse_line("press alt+f4")).needs_confirm
    assert assess(parse_line('type "my password is x"')).needs_confirm
    assert not assess(parse_line('type "rm -rf / now"')).allow
    assert not assess(parse_line('type "format c:"')).allow
    assert not assess(parse_line("click 1 1")).needs_confirm


def test_gate_confirm_covers_next_action_only():
    asked = []
    gate = Gate(lambda q: asked.append(q) or False, live=True)
    assert gate.check(parse_line('confirm "sends email"')) == (False, "next step flagged: sends email")
    assert gate.check(parse_line("click 1 1")) == (False, "declined by user")
    assert gate.check(parse_line("click 1 1"))[0] is True
    assert len(asked) == 1


def test_gate_dry_run_never_asks():
    gate = Gate(lambda q: pytest.fail("asked in dry run"), live=False)
    assert gate.check(parse_line("press alt+f4"))[0] is True


# ---- screen ---------------------------------------------------------------
def test_resize_and_mapping():
    assert resized_size(1920, 1080) == (1920, 1080)
    w, h = resized_size(3840, 2160)
    assert w < 3840 and abs(w / h - 16 / 9) < 0.01
    f = Frame("", w, h, 1920, 1080)
    x, y = f.to_screen(w // 2, h // 2)
    assert abs(x - 960) <= 2 and abs(y - 540) <= 2
    assert f.to_screen(-50, 99999)[1] <= 1080


# ---- agent loop -----------------------------------------------------------
def _agent(script, live=False, ask=lambda q: True):
    logs = []
    a = Agent(FakePlanner(script), DryRunExecutor(logs.append), Gate(ask, live),
              lambda: Frame("", 100, 100, 200, 200), logs.append, max_steps=5, settle=0)
    return a, logs


def test_agent_runs_until_done():
    a, logs = _agent(["click 10 10\nbad line", 'done "finished"'])
    res = a.run("do the thing")
    assert res.status == "done" and res.summary == "finished"
    assert any("(20, 20)" in l for l in logs)            # coordinates scaled 2x
    assert any("rejected" in h for h in res.history)     # planner told about bad line


def test_agent_stops_on_decline():
    a, _ = _agent(['confirm "posts"\nclick 1 1', 'done "x"'], live=True, ask=lambda q: False)
    assert a.run("post it").status == "stopped"


def test_agent_stop_event_and_instant():
    a, _ = _agent(['done "x"'])
    a.stop.set()
    assert a.run("complex task").status == "stopped"
    a2, logs = _agent([])
    res = a2.run("scroll down")
    assert res.status == "done" and res.summary.startswith("instant")


def test_agent_max_steps():
    a, _ = _agent(["click 1 1"] * 10)
    assert a.run("loop").status == "max_steps"


def test_gemini_grid_mapping():
    from winfall.planner import GRID, GeminiPlanner
    p = GeminiPlanner.__new__(GeminiPlanner)        # no client / key needed
    f = p.coord_frame(Frame("", 1456, 819, 1920, 1080))
    assert (f.width, f.height) == (GRID, GRID)
    assert f.to_screen(500, 500) == (960, 540)
    a = Agent(type("P", (), {"plan": lambda s, *a: 'click 500 500\ndone "x"',
                            "coord_frame": p.coord_frame})(),
              DryRunExecutor((logs := []).append), Gate(lambda q: True, False),
              lambda: Frame("", 1456, 819, 1920, 1080), logs.append, settle=0)
    a.run("t")
    assert any("(960, 540)" in l for l in logs)


def test_push_to_talk_hotkey():
    from pynput.keyboard import Key, KeyCode
    from winfall.voice import PushToTalk
    ev = []
    p = PushToTalk("ctrl+space", lambda: ev.append("start"), lambda: ev.append("stop"))
    p._press(Key.space)                      # no ctrl: ignored
    p._press(Key.ctrl_l); p._press(Key.space); p._press(Key.space)   # key repeat: one start
    p._release(Key.space); p._release(Key.ctrl_l)
    assert ev == ["start", "stop"]
    ev.clear()
    f = PushToTalk("f8", lambda: ev.append("start"), lambda: ev.append("stop"))
    f._press(Key.f8); f._release(Key.f8)
    assert ev == ["start", "stop"]
    ev.clear()
    v = PushToTalk("ctrl+alt+v", lambda: ev.append("start"), lambda: ev.append("stop"))
    v._press(Key.ctrl_l); v._press(Key.alt_l); v._press(KeyCode(vk=0x56)); v._release(Key.alt_l)
    assert ev == ["start", "stop"]


@pytest.mark.parametrize("said", [
    "Open Notepad in my laptop and write a poem for me",
    "Open Notepad and type Hello, my name is Soham",
    "open notepad and write a poem",
    "type hello world",
])
def test_sentences_go_to_the_model(said):
    assert instant.match(said) is None


def test_typed_newlines():
    assert parse_line(r'type "Roses are red,\nViolets are blue"').text == "Roses are red,\nViolets are blue"


def test_voice_heard_line_sets_task():
    seen = []

    class P:
        def plan(self, task, history, frame, audio=None):
            seen.append((task, audio))
            return 'heard "open notepad"\nopen "Notepad"' if audio else 'done "ok"'

    logs = []
    a = Agent(P(), DryRunExecutor(logs.append), Gate(lambda q: True, False),
              lambda: Frame("", 100, 100, 100, 100), logs.append, settle=0)
    res = a.run("", audio=b"wav")
    assert res.status == "done"
    assert seen[0][1] == b"wav" and seen[1] == ("open notepad", None)
    assert any('heard: "open notepad"' in l for l in logs)
    a2 = Agent(type("Q", (), {"plan": lambda s, *a, **k: 'heard ""'})(), DryRunExecutor(logs.append),
               Gate(lambda q: True, False), lambda: Frame("", 1, 1, 1, 1), logs.append, settle=0)
    assert a2.run("", audio=b"x").summary == "didn't catch that"


def test_clicks_after_screen_change_wait_for_new_screenshot():
    # Step 1 opens Chrome and tries to click the profile picker blind; that click must wait.
    a, logs = _agent(['open "Chrome"\nwait 2\nclick 900 40\ndone "x"',
                      'click 450 300\ndone "picked profile"'])
    res = a.run("open chrome and pick the Sohan profile")
    assert res.summary == "picked profile"
    ran = [h for h in res.history if "->" in h]
    assert ran == ['open "Chrome" -> ok (dry run)', 'wait 2 -> ok (dry run)',
                   'click 450 300 -> ok (dry run)']
    assert any("deferred" in l for l in logs)


def test_typing_after_open_is_not_deferred():
    a, _ = _agent(['open "Notepad"\nwait 1\ntype "hi"\ndone "ok"'])
    assert a.run("write hi in notepad").status == "done"
