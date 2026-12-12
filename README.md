# Learner AI Guide

A desktop screen watcher for learners. It runs quietly while you work in **VS Code, Excel, a SQL tool (SSMS, Azure Data Studio, MySQL Workbench, DBeaver, pgAdmin, DataGrip) or Power BI Desktop**. When you pause, it takes a screenshot of that window, sends it to an AI vision model, and shows a small always-on-top popup that explains:

- what's wrong and why,
- how to fix it (with corrected code when useful),
- one tip to improve.

It also keeps a private log of every mistake and gives the learner a **daily performance score** (0 to 100, grade A to D) with an end-of-day report.

You can choose the AI with `PROVIDER` in `.env`:

- **`gemini`** (default): Google's Gemini API free tier (`gemini-3.5-flash-lite`, about 3 to 7 seconds per check). Get a free key at https://aistudio.google.com/apikey and put it after `GEMINI_API_KEY=` in `.env`. If Google is busy, it retries and falls back to `gemini-3.1-flash-lite` / `gemini-3.6-flash`.
- **`ollama`**: a free vision model that runs on your own computer through [Ollama](https://ollama.com). No API key, no usage limits, and screenshots never leave your PC. Slower on a computer without a graphics card.
- **`grok`**: xAI's Grok API (`grok-4.7`). Fast and accurate, but it needs an API key and credits.

## Setup (Windows, macOS or Linux)

1. Install Python 3.10 or newer (on Windows tick "Add python to PATH"; on Linux also install `python3-tk` and `xdotool`).
2. Open a terminal in this folder and run:
   ```
   python -m venv .venv
   .venv\Scripts\activate        # Windows
   source .venv/bin/activate     # macOS / Linux
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` (keep it private, never share or commit it). Then set up **one** of the two options below.

### Option A: free local model (Ollama)

1. Download and install Ollama from https://ollama.com/download (Windows, macOS or Linux). It runs in the background after installing.
2. Download the vision model (about 3.3 GB, one time) in a terminal:
   ```
   ollama pull qwen3-vl:4b-instruct
   ```
3. In `.env` set `PROVIDER=ollama`. That's it.

Which model to pick (set `OLLAMA_MODEL`):

| Model | Download | Good for |
|---|---|---|
| `qwen3-vl:2b` | ~2 GB | Slow or older PCs, 8 GB RAM |
| `qwen3-vl:4b-instruct` (default) | ~3.3 GB | 16 GB RAM, no graphics card |
| `qwen3-vl:8b` | ~6 GB | Better accuracy; a graphics card with 8 GB+ helps a lot |

On a laptop without a graphics card, expect roughly 30 seconds to 2 minutes per review. The first review is slowest while the model loads. If it is too slow, try `qwen3-vl:2b` or `MAX_IMAGE_SIDE=800`. Very small fonts are harder to read for local models, so zooming VS Code in a step (Ctrl +) helps.

### Option B: Grok API

Get an API key at https://console.x.ai, put it after `XAI_API_KEY=` in `.env`, and set `PROVIDER=grok`.
4. macOS only: allow your terminal under System Settings > Privacy & Security > **Screen Recording** and **Accessibility**.

## Troubleshooting

- "Can't reach Ollama": open the Ollama app (or run `ollama serve`), then start again.
- "The model ... isn't downloaded yet": run the `ollama pull` command it prints.
- "took longer than 300s": use a smaller model, lower `MAX_IMAGE_SIDE`, or raise `OLLAMA_TIMEOUT`.
- Grok "429": you hit your xAI limit or ran out of credits. Switch to `PROVIDER=ollama`.

## Run

```
python run.py          # starts the watcher and the popup window
python run.py --once   # quick test: one screenshot, feedback printed in the terminal
```

```
python run.py --report             # open today's performance report
python run.py --report 2026-12-09  # report for a past day
```

Popup: the top right shows **today's score and grade**, the tiles show checks, mistakes and fixes. **Check now** reviews right away, **Pause** stops all capturing until you press Resume, **Copy fix** copies the corrected code, and **Today's report** opens the full report. Closing the window quits (and saves today's report).

## Daily performance score

Every review and mistake is saved on this PC in `data/progress.db` (nothing is uploaded). A mistake counts as **fixed** when a later check of the same window shows no issue (or a different one). If the same type of mistake comes back, it counts as a **repeat**.

The score (0 to 100) is: 45% clean checks + 30% mistakes fixed + 25% seriousness (errors cost more than tips, fixed ones cost less, repeats cost extra). Grades: A 85+, B 70+, C 55+, D below.

At `DAY_END_TIME` (default 20:00) the report opens in your browser and the popup shows the day's score. Reports are saved in `reports/YYYY-MM-DD.html`, and include mistakes by type and app, a 7-day score trend, what to focus on tomorrow, and every mistake with its fixed status.

## How it works

1. Every 2 s it checks which window is focused (window title + process name).
2. If it's one of the supported apps, it takes a screenshot of just that window and compares it with the last one locally.
3. Once the screen has stopped changing for 4 s (you paused typing) and it changed since the last review, it sends a downscaled JPEG to the chosen model: Ollama on your PC (`localhost:11434/api/chat`) or Grok (`https://api.x.ai/v1/responses`).
4. The model replies with JSON (has_issue, title, mistake, fix, corrected_code, tip), which the popup shows. The same issue isn't repeated, and when you fix it you'll see "Looks good now".

## Privacy and cost controls

- Nothing is captured unless a supported app is the focused window. Browsers, chat and email are ignored.
- Windows whose title contains words like `password`, `login`, `bank`, `.env`, `secret` are skipped. Add your own with `BLOCKED_TITLE_WORDS`.
- Screenshots stay in memory and are not saved to disk (unless you set `DEBUG_SAVE=true`). With Ollama they never leave your computer. Grok requests are sent with `store: false`.
- At most one AI call every 20 s (`MIN_CALL_INTERVAL`), and only after the screen changes. Each call sends one image of about 1600 px.

## Settings (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `PROVIDER` | `gemini` if a Gemini key is set, else `grok` if an xAI key is set, else `ollama` | Which AI to use |
| `GEMINI_API_KEY` | | Your Gemini key (only for `gemini`) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Main Gemini model |
| `GEMINI_FALLBACK_MODELS` | `gemini-3.1-flash-lite,gemini-3.6-flash` | Tried when the main one is busy |
| `DAY_END_TIME` | `20:00` | When the daily report pops up |
| `OLLAMA_MODEL` | `qwen3-vl:4b-instruct` | Any Ollama model with vision |
| `OLLAMA_HOST_URL` | `http://localhost:11434` | Where Ollama is running |
| `OLLAMA_TIMEOUT` | `300` | Seconds to wait for a local answer |
| `OLLAMA_NUM_CTX` | `8192` | Context size for the local model |
| `XAI_API_KEY` | | Your Grok API key (only for `grok`) |
| `GROK_MODEL` | `grok-4.7` | Any Grok model with image input |
| `LEARNER_LEVEL` | `beginner` | Changes how explanations are worded (e.g. `intermediate`) |
| `POLL_INTERVAL` | `2` | Seconds between local screen checks |
| `SETTLE_SECONDS` | `4` | How long the screen must be still before a review |
| `MIN_CALL_INTERVAL` | `20` | Minimum seconds between Grok calls |
| `MAX_IMAGE_SIDE` | `1024` Ollama / `1600` Grok | Longest side of the image sent, in px |
| `BLOCKED_TITLE_WORDS` | | Extra comma-separated words that block capture |
| `DEBUG_SAVE` | `false` | Save sent screenshots to `debug_captures/` |

## Adding another app

Add a `TargetApp` entry in `learner_guide/apps.py` with its process name, window title words, and what Grok should focus on.

## Files

- `run.py`: entry point
- `learner_guide/active_window.py`: focused window detection per OS
- `learner_guide/capture.py`: screenshots and change detection
- `learner_guide/reviewer.py`: tutor prompt and feedback format (shared)
- `learner_guide/ollama_client.py`: local model via Ollama
- `learner_guide/grok_client.py`: Grok API call
- `learner_guide/gemini_client.py`: Gemini API call (with retry and fallback)
- `learner_guide/tracker.py`: local mistake log and daily score
- `learner_guide/report.py`: end-of-day HTML report
- `learner_guide/watcher.py`: background loop (throttling, privacy checks)
- `learner_guide/overlay.py`: always-on-top popup
