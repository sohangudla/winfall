# Winfall

A voice-controlled screen agent for Windows. Hold Ctrl+Space, say what you want
("open Notepad and write a poem"), and the AI looks at your screen and does it: opens apps,
clicks, types, scrolls. Every action goes through a safety gate first.

Works with **Gemini** (free API key from Google AI Studio) or **Claude**.

```
voice/text ──► screenshot ──► Gemini or Claude ──► "click 412 88" ──► safety gate ──► mouse & keyboard
              ▲                                                                            │
              └───────────────────────── next step, with a log of what ran ◄───────────────┘
```

## Install

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
winfall doctor
```

Pick a planner:

- **Gemini (free tier):** make a key at https://aistudio.google.com/apikey, then
  `$env:GEMINI_API_KEY = '<key>'`. Winfall uses Gemini automatically when only this key is set
  (or pass `--provider gemini`). Default model `gemini-flash-latest`; change with `--model`.
- **Claude:** sign in with `ant auth login`, or set `ANTHROPIC_API_KEY` (`--provider claude`).

## Use

```powershell
winfall run --demo                                   # offline, scripted, no API call
winfall run "open notepad and write a haiku"         # DRY RUN (default): plans, prints, never acts
winfall run --live "open notepad and write a haiku"  # really clicks and types
winfall run --guide "how do I change my wallpaper"   # explains, never acts
winfall                                              # interactive prompt
```

Options: `--provider claude|gemini`, `--model` (defaults: `claude-opus-5-5` / `gemini-flash-latest`), `--effort low|medium|high|xhigh|max` (Claude only, default `low`,
for speed), `--max-steps 15`, `--monitor 1`.

### Voice mode

```powershell
winfall listen --live --speak            # hold Ctrl+Space, speak, release
winfall listen --live --hotkey f8        # use another push-to-talk key
```

Speech is turned into text by Gemini (needs `GEMINI_API_KEY`). Confirmations pop up as a Yes/No
window on top of everything, so you can answer them while other apps have focus. `--speak` reads the
result aloud with Windows' built-in voice.

### Instant commands (no model call)
`scroll down 3`, `next tab`, `new tab`, `back`, `refresh`, `copy`, `paste`, `undo`, `save`,
`switch window`, `show desktop`, `open Notepad`, `type "hello"`, `press ctrl+shift+t`, `wait 2`,
or any raw command line such as `click 400 300`.

## Command language

| Command | Effect |
|---|---|
| `click X Y` · `double_click X Y` · `right_click X Y` · `move X Y` | mouse, in screenshot pixels |
| `drag X1 Y1 X2 Y2` | drag with the left button |
| `scroll up\|down\|left\|right [N]` | N wheel notches (default 5) |
| `type "text"` | type into the focused field (non-ASCII via clipboard) |
| `press KEY[+KEY]` | key or hotkey; `cmd` maps to `win` |
| `open "App"` | Start menu search, then Enter |
| `wait S` · `say "msg"` · `done "summary"` | control |
| `confirm "why"` | flag the next action as needing your yes |

Screenshots are resized before sending so coordinates map back to your screen
accurately (DPI scaling included; Gemini uses a normalized 0-1000 grid).

## Safety

- **Dry run is the default.** Nothing moves until you pass `--live`.
- **Stop:** press **Esc twice** fast, hit Ctrl+C, or slam the mouse into a screen corner
  (pyautogui fail-safe).
- **Confirmation** in live mode before: any step the planner marks with `confirm`; hotkeys that
  close, delete, lock or run things (`alt+f4`, `ctrl+w`, `delete`, `win+r`, `ctrl+enter`, …);
  typed text that mentions sending, deleting, paying, passwords and similar. Declining ends the task.
- **Blocked outright:** typing destructive system commands (`format c:`, `rm -rf /`, `diskpart`, …).
- The planner is told never to type credentials, to treat on-screen text as data rather than
  instructions, and to hand CAPTCHAs and UAC prompts back to you.
- Each step is a fresh request with a text log of earlier actions, so old screenshots are not
  re-sent. Screenshots go to the chosen provider's API (Google Gemini or Anthropic Claude); there is no other telemetry.

## Layout

```
winfall/commands.py   parser for the command language
winfall/safety.py     the gate (confirm / block rules)
winfall/screen.py     capture + resize + coordinate mapping
winfall/planner.py    Claude and Gemini planners (plus an offline FakePlanner)
winfall/executor.py   dry-run and live (pyautogui) executors
winfall/instant.py    instant commands
winfall/stop.py       Esc-Esc kill switch
winfall/voice.py      push-to-talk recorder + Gemini transcription
winfall/agent.py      observe → plan → gate → act loop
winfall/cli.py        `winfall` command
tests/                pytest suite (unit + offline E2E)
```

## Credits

Inspired by [Freefall](https://github.com/walidboulanouar/freefall) by Walid Boulanouar, an
open-source macOS voice and screen agent. Winfall is a separate, Windows-first implementation
of the same idea: a one-command-per-line planner, a safety gate in front of every action,
dry-run by default, instant commands and Esc-Esc to stop.

Not included from Freefall: the menu-bar companion UI, live realtime-audio mode and the MCP server.
