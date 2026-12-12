"""Start the Learner AI Guide.

    python run.py            # normal mode with the overlay window
    python run.py --once     # take one screenshot of the active app, print the AI's feedback, exit
"""
from __future__ import annotations

import argparse
import queue
import sys
import time

from learner_guide.config import Settings
from learner_guide.reviewer import ReviewError


def make_client(settings: Settings):
    if settings.provider == "grok":
        from learner_guide.grok_client import GrokClient
        return GrokClient(settings.api_key, settings.base_url, settings.model,
                          settings.learner_level)
    if settings.provider == "gemini":
        from learner_guide.gemini_client import GeminiClient
        return GeminiClient(settings.gemini_api_key, settings.gemini_base_url,
                            settings.gemini_model, settings.learner_level,
                            fallback_models=settings.gemini_fallback_models)
    if settings.provider == "ollama":
        from learner_guide.ollama_client import OllamaClient
        client = OllamaClient(settings.ollama_host, settings.ollama_model,
                              settings.learner_level, settings.ollama_timeout,
                              settings.ollama_num_ctx)
        client.check_ready()
        return client
    raise ReviewError(f"Unknown PROVIDER '{settings.provider}'. "
                      "Use 'gemini', 'ollama' or 'grok'.")


def run_once(settings: Settings, client) -> int:
    from learner_guide.active_window import get_active_window
    from learner_guide.apps import TARGET_APPS, match_app
    from learner_guide.capture import ScreenCapturer, to_data_url

    print("Switch to VS Code / Excel / SQL tool / Power BI. Capturing in 5 seconds...")
    time.sleep(5)
    win = get_active_window()
    app = (match_app(win.process_name, win.title) if win else None) or TARGET_APPS[0]
    print(f"Active window: {win.title if win else '?'!r} -> treating as {app.label}")
    img = ScreenCapturer().grab(win.rect if win else None)
    print(f"Asking {client.name}...")
    try:
        fb = client.review(to_data_url(img, settings.max_image_side), app,
                           win.title if win else "")
    except ReviewError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(fb)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="single check, printed to the console")
    parser.add_argument("--report", nargs="?", const="today", metavar="YYYY-MM-DD",
                        help="open the performance report for today (or a given day) and exit")
    args = parser.parse_args()

    if args.report:
        import webbrowser
        from datetime import date
        from learner_guide.report import write_report
        from learner_guide.tracker import Tracker
        day = date.today() if args.report == "today" else date.fromisoformat(args.report)
        path = write_report(Tracker(), day)
        print(f"Report saved to {path}")
        webbrowser.open(path.as_uri())
        return 0

    settings = Settings.load()
    try:
        client = make_client(settings)
    except ReviewError as exc:
        print(exc, file=sys.stderr)
        return 1

    print(f"Using {client.name}. Press Ctrl+C or close the popup to quit.")
    if args.once:
        return run_once(settings, client)

    from learner_guide.overlay import Overlay
    from learner_guide.watcher import Watcher

    from learner_guide.tracker import Tracker

    events: queue.Queue = queue.Queue()
    tracker = Tracker()
    watcher = Watcher(settings, client, events, tracker)
    overlay = Overlay(watcher, events, tracker, settings.day_end_time)
    watcher.start()
    overlay.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
