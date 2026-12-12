"""Background loop: watch the active window, ask the AI when the learner pauses."""
from __future__ import annotations

import queue
import threading
import time
from datetime import datetime
from pathlib import Path

from .active_window import get_active_window
from .apps import TARGET_APPS, match_app
from .capture import ScreenCapturer, difference, thumbnail, to_data_url
from .config import Settings
from .reviewer import Feedback, ReviewError

WAITING_TEXT = "Waiting for " + ", ".join(a.label for a in TARGET_APPS)


class Watcher(threading.Thread):
    """Puts ("status", str), ("feedback", (app_label, Feedback)) and
    ("stats", DayReport) on `events`."""

    def __init__(self, settings: Settings, client, events: "queue.Queue",
                 tracker=None) -> None:
        super().__init__(daemon=True)
        self.tracker = tracker
        self.s = settings
        self.client = client
        self.events = events
        self.paused = threading.Event()
        self.stop_flag = threading.Event()
        self.force_flag = threading.Event()
        self._last_thumb = None
        self._last_change = 0.0
        self._last_sent_thumb = None
        self._last_call = 0.0
        self._last_signature = ""
        self._last_title = ""
        self._status = ""

    # -- controls used by the overlay ---------------------------------------
    def toggle_pause(self) -> bool:
        if self.paused.is_set():
            self.paused.clear()
        else:
            self.paused.set()
        return self.paused.is_set()

    def check_now(self) -> None:
        self.force_flag.set()

    def stop(self) -> None:
        self.stop_flag.set()

    # -- loop ---------------------------------------------------------------
    def _set_status(self, text: str) -> None:
        if text != self._status:
            self._status = text
            self.events.put(("status", text))

    def run(self) -> None:
        capturer = ScreenCapturer()   # mss must be created in the thread that uses it
        while not self.stop_flag.is_set():
            try:
                self._tick(capturer)
            except Exception as exc:  # keep running no matter what
                self._set_status(f"Error: {exc}")
            self.stop_flag.wait(self.s.poll_interval)

    def _tick(self, capturer: ScreenCapturer) -> None:
        if self.paused.is_set():
            self._set_status("Paused - nothing is being captured")
            return

        win = get_active_window()
        app = match_app(win.process_name, win.title) if win else None
        if app is None:
            self._last_thumb = None
            self._set_status(WAITING_TEXT)
            return

        low_title = win.title.lower()
        if any(word in low_title for word in self.s.blocked_title_words):
            self._set_status("Skipped: this window looks private")
            return

        img = capturer.grab(win.rect)
        thumb = thumbnail(img)
        now = time.monotonic()
        forced = self.force_flag.is_set()

        if difference(self._last_thumb, thumb) > self.s.change_threshold:
            self._last_thumb = thumb
            self._last_change = now
            if not forced:
                self._set_status(f"Watching {app.label}...")
                return

        settled = now - self._last_change >= self.s.settle_seconds
        changed_since_review = difference(self._last_sent_thumb, thumb) > self.s.change_threshold
        cooled_down = now - self._last_call >= self.s.min_call_interval

        if not forced:
            if not (settled and changed_since_review):
                return
            if not cooled_down:
                wait = int(self.s.min_call_interval - (now - self._last_call))
                self._set_status(f"Watching {app.label} (next review in {wait}s)")
                return

        self.force_flag.clear()
        self._last_call = now
        self._last_sent_thumb = thumb
        self._set_status(f"Reviewing your {app.label} screen with {self.client.name}...")

        if self.s.debug_save:
            out = Path("debug_captures")
            out.mkdir(exist_ok=True)
            img.save(out / f"{datetime.now():%Y%m%d-%H%M%S}-{app.key}.jpg", quality=85)

        try:
            fb = self.client.review(
                to_data_url(img, self.s.max_image_side), app, win.title, self._last_title
            )
        except ReviewError as exc:
            self._set_status(str(exc))
            self.events.put(("feedback", (app.label, Feedback(
                has_issue=False, severity="warning", title="Review failed",
                mistake=str(exc)))))
            return

        if self.tracker is not None:
            try:
                self.tracker.record(app.label, win.title, fb)
                self.events.put(("stats", self.tracker.day_report()))
            except Exception as exc:  # tracking must never stop the reviews
                self._set_status(f"Could not save progress: {exc}")

        if fb.has_issue:
            sig = fb.signature()
            if sig != self._last_signature or forced:
                self._last_signature = sig
                self._last_title = fb.title
                self.events.put(("feedback", (app.label, fb)))
            self._set_status(f"Watching {app.label} - last review at "
                             f"{datetime.now():%H:%M}")
        else:
            # Always show the result, so the learner knows the review finished.
            title = "Looks good now" if self._last_signature else "No mistakes spotted"
            self.events.put(("feedback", (app.label, Feedback(
                has_issue=False, title=title,
                mistake="I didn't find any mistakes on this screen. Nice work!",
                tip=fb.tip))))
            self._last_signature = ""
            self._last_title = ""
            self._set_status(f"Watching {app.label} - no issues spotted")
