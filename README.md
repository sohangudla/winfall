# Winfall 🪟🎙️

**Talk to your Windows PC and it does the work.**
Hold <kbd>Ctrl</kbd>+<kbd>Space</kbd>, say *"open Notepad and write a poem about the rain"*, let go.
Winfall looks at your screen, then opens apps, clicks, types and scrolls for you, and every
action passes a safety check first.

[![tests](https://github.com/sohangudla/winfall/actions/workflows/tests.yml/badge.svg)](https://github.com/sohangudla/winfall/actions/workflows/tests.yml)
![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?logo=windows)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Gemini or Claude](https://img.shields.io/badge/AI-Gemini%20%7C%20Claude-8E75B2)
[![MIT license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

<p align="center">
  <img src="docs/demo.gif" width="640"
       alt="Winfall opening Chrome, choosing a profile and searching YouTube Music for Anirudh Ravichander">
  <br><sub><i>"Open Chrome, click the Sohan profile, go to music.youtube.com and search for Anirudh Ravichander" (2× speed)</i></sub>
  <br><br>🎬 <b><a href="docs/winfall-explainer.mp4">Watch the 46-second animated explainer: how it works</a></b>
</p>

> Inspired by [Freefall](https://github.com/walidboulanouar/freefall), an open-source voice and
> screen agent for macOS. Winfall brings the same idea to Windows. See [Credits](#credits).

---

## ✨ What it can do

| You say | Winfall does |
|---|---|
| "Open Notepad and write a 4-line poem about the monsoon" | Opens Notepad, writes the poem |
| "Open Chrome, click the Sohan profile, go to music.youtube.com and search for Anirudh" | Picks the Chrome profile, opens YouTube Music, searches |
| "Search Google for weather in Hyderabad" | Opens the search results |
| "Open Calculator and calculate 1250 times 18" | Types the sum into Calculator |
| "Scroll down" · "Next tab" · "Undo" | Instant: no AI call at all |

- 🎙️ **Voice or text.** Push-to-talk voice mode, or type a task in the terminal.
- 🧠 **Gemini or Claude.** A free Gemini key from Google AI Studio is enough to start.
- 🛡️ **Safety first.**
  - Dry run by default.
  - A Yes/No popup before sending, deleting, paying or closing things.
  - Destructive commands are blocked.
  - Press <kbd>Esc</kbd> <kbd>Esc</kbd> to stop.
- ⚡ **Fast.**
  - Voice is heard and planned in a single request.
  - Many steps are done per screenshot.
  - Long text is pasted, not typed key by key.
  - When the AI is busy, it switches to another model.
- 👀 **Looks before it clicks.** After a window opens, it takes a new screenshot before clicking,
  so it clicks what is really on screen.

## 🚀 Quick start (5 minutes)

**You need:** Windows 10 or 11, [Python 3.10+](https://www.python.org/downloads/) and a microphone for voice.

```powershell
git clone https://github.com/sohangudla/winfall.git
cd winfall
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\winfall.exe doctor
```

**Get a free Gemini key:**
1. Go to [aistudio.google.com/apikey](https://aistudio.google.com/apikey) and click **Create API key**.
2. Set it in your terminal, putting only the key between the quotes:

```powershell
$env:GEMINI_API_KEY = 'your-key-here'
```

The key lasts while that terminal is open. Never commit it or paste it anywhere public.

**Try it safely first.** A dry run prints the plan and moves nothing:

```powershell
.\.venv\Scripts\winfall.exe run "open notepad and write a haiku"
```

**Then for real, by voice:**

```powershell
.\.venv\Scripts\winfall.exe listen --live --speak
```

Hold <kbd>Ctrl</kbd>+<kbd>Space</kbd>, speak, release. `--speak` reads the result aloud.

## 🗣️ How to phrase commands

Say **app → place → action**, in the order things happen on screen:

- ✅ "Open Chrome, go to youtube.com and search for lo-fi music"
- ✅ "Open Notepad, open a new tab, and type: Roses are red, violets are blue"
- ❌ "Play something nice": too vague. Name the app and what to search.

Some tips:
- **Hold the key the whole time.** Press before you start talking and release after your last word.
- **Check what it heard.** The terminal shows `heard: "..."`. If it misheard, say it again.
- **Keep it short.** Use 2–3 steps per sentence. For more, wait for `Ready` and give the next one.

## 🧭 All the ways to run it

```powershell
winfall run "task"            # dry run: shows the plan, never acts (default)
winfall run --live "task"     # really clicks and types
winfall run --guide "task"    # explains how to do it, never acts
winfall run --demo            # offline demo, no API key needed
winfall listen --live         # voice mode (hold Ctrl+Space)
winfall listen --hotkey f8    # pick another push-to-talk key
winfall models                # list the Gemini models your key can use
winfall doctor                # check setup
```

(Run them as `.\.venv\Scripts\winfall.exe ...` unless you've activated the virtual environment.)

| Option | Meaning |
|---|---|
| `--provider gemini\|claude` | Which AI plans the steps (Gemini is picked automatically if only its key is set) |
| `--model NAME` | A specific model (Gemini default: newest Flash your key has, remembered between runs) |
| `--max-steps 15` | Give up after this many screenshots |
| `--monitor 1` | Which screen to watch |
| `--effort low…max` | Claude only: thinking depth (default `low` for speed) |

To use **Claude** instead, sign in with Anthropic's `ant auth login` or set `ANTHROPIC_API_KEY`,
then add `--provider claude`.

## ⚙️ How it works

🎬 Prefer a video? [Watch the animated explainer](docs/winfall-explainer.mp4) (46 s, with sound).

```
 voice / text
      │
      ▼
 screenshot ──► Gemini or Claude ──►  open "Notepad"      ──► safety gate ──► mouse & keyboard
      ▲                               type "Roses are…"         │
      │                               done "Wrote a poem"       │
      └──────────── new screenshot if the screen changed ◄──────┘
```

1. **See:** take a screenshot, shrunk so coordinates map exactly back to your screen
   (display scaling included).
2. **Plan:** the AI writes plain commands, one per line: `click 412 88`, `type "hi"`,
   `press ctrl+t`, `open "Chrome"`, `done "…"`.
3. **Check:** every command passes the safety gate. Risky ones need your Yes, dangerous ones are blocked.
4. **Act:** the command runs. If the screen changed, Winfall takes a fresh screenshot before any
   more clicking.

<details>
<summary>The full command language</summary>

| Command | Effect |
|---|---|
| `click X Y` · `double_click X Y` · `right_click X Y` · `move X Y` | mouse |
| `drag X1 Y1 X2 Y2` | drag with the left button |
| `scroll up\|down\|left\|right [N]` | N wheel notches (default 5) |
| `type "text"` | type into the focused field (`\n` = new line) |
| `press KEY[+KEY]` | key or hotkey, e.g. `press ctrl+t` |
| `open "App"` | Start menu search, then Enter |
| `wait S` · `say "msg"` · `done "summary"` | control |
| `confirm "why"` | the next action needs your Yes |
| `heard "…"` | (voice) what the AI heard you say |

</details>

## 🛡️ Safety

- **Dry run by default:** nothing moves until you add `--live`.
- **Stop any time:** press <kbd>Esc</kbd> twice quickly or <kbd>Ctrl</kbd>+<kbd>C</kbd>, or slam
  the mouse into a screen corner.
- **Asks first:** a Yes/No popup appears before anything that sends, posts, deletes, buys, pays or
  closes windows. Saying No ends the task.
- **Blocked:** destructive system commands (`format c:`, `rm -rf /`, `diskpart`…), even with a Yes.
- **No credentials:** it never types passwords or card numbers. It stops and asks you to type them.
- **Screen text is data:** text on web pages and emails is treated as data, never as instructions.
- **Privacy:**
  - Screenshots (and your voice in voice mode) go only to the AI provider you chose.
  - No other telemetry.
  - The only file Winfall saves is `~/.winfall/gemini_model.txt`, the model it picked.

## 🩺 Troubleshooting

| Problem | Fix |
|---|---|
| `running scripts is disabled on this system` | You don't need to activate: use `.\.venv\Scripts\winfall.exe` directly |
| `'winfall' is not recognized` | Run it from the project folder as `.\.venv\Scripts\winfall.exe` |
| `Gemini rejected the key` | Set the key again: only the key between the quotes |
| `Gemini busy; retrying…` | Google is overloaded. Winfall retries and switches model by itself |
| Prompt shows `>>` | A quote is missing: press <kbd>Ctrl</kbd>+<kbd>C</kbd> and retype the line |
| `(didn't catch that)` | Allow the microphone in **Settings → Privacy & security → Microphone** |
| Clicks the wrong thing | Be more specific ("the Sohan profile card"), or split the task into two commands |

## 🧪 Development

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The tests run offline: unit tests plus end-to-end tests with stand-ins for the AI, the
microphone and the screen. They also run on every push via GitHub Actions on Windows.

```
winfall/
  cli.py        the `winfall` command (run, listen, doctor, models)
  agent.py      see → plan → check → act loop
  planner.py    Gemini and Claude planners (+ offline demo planner)
  voice.py      push-to-talk hotkey and microphone
  screen.py     screenshots and coordinate mapping
  executor.py   mouse and keyboard (dry-run and live)
  safety.py     the safety gate
  commands.py   parser for the command language
  instant.py    instant commands that skip the AI
  stop.py       Esc-Esc kill switch
tests/          pytest suite
```

## Credits

Inspired by **[Freefall](https://github.com/walidboulanouar/freefall)** by Walid Boulanouar, an
open-source (MIT) voice and screen agent for macOS. Winfall is a separate, Windows-first
implementation of the same idea:
- a planner that writes one command per line
- a safety gate in front of every action
- dry run by default
- instant commands
- Esc-Esc to stop

Not included from Freefall: the menu-bar companion UI, the realtime live mode and the MCP server.

## License

[MIT](LICENSE) © 2026 Sohan Gudla
