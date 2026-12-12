"""Small always-on-top window that shows the AI's suggestions and today's progress."""
from __future__ import annotations

import queue
import time
import tkinter as tk
import webbrowser
from datetime import date, datetime
from tkinter import font as tkfont

from .reviewer import Feedback
from .watcher import Watcher

# Palette (dark, calm, high contrast)
BG = "#0f1117"
SURFACE = "#171a23"
SURFACE_2 = "#1f2330"
BORDER = "#2a2f3d"
FG = "#eef0f6"
MUTED = "#9aa1b2"
FAINT = "#6b7285"
ACCENT = "#6c8cff"
ACCENT_HOVER = "#8aa3ff"
CODE_BG = "#0b0d12"
SEV = {"error": "#ef5b5b", "warning": "#f0a43a", "tip": "#5aa9ff", "ok": "#34c38f"}
SEV_LABEL = {"error": "ERROR", "warning": "WARNING", "tip": "TIP", "ok": "ALL GOOD"}
GRADE_COLOR = {"A": "#34c38f", "B": "#6c8cff", "C": "#f0a43a", "D": "#ef5b5b", "-": FAINT}


class FlatButton(tk.Label):
    """A flat, rounded-looking button that works the same on every Windows theme."""

    def __init__(self, master, text: str, command, primary: bool = False, **kw) -> None:
        self._bg = ACCENT if primary else SURFACE_2
        self._hover = ACCENT_HOVER if primary else BORDER
        super().__init__(master, text=text, bg=self._bg, fg="#ffffff" if primary else FG,
                         font=("Segoe UI Semibold", 9), padx=12, pady=5, cursor="hand2", **kw)
        self._command = command
        self.bind("<Enter>", lambda e: self.configure(bg=self._hover))
        self.bind("<Leave>", lambda e: self.configure(bg=self._bg))
        self.bind("<Button-1>", lambda e: self._command())

    def set_text(self, text: str) -> None:
        self.configure(text=text)


class Overlay:
    def __init__(self, watcher: Watcher, events: "queue.Queue", tracker=None,
                 day_end: str = "20:00") -> None:
        self.watcher = watcher
        self.events = events
        self.tracker = tracker
        self.day_end = day_end
        self._status_text = ""
        self._review_started: float | None = None
        self._last_code = ""
        self._eod_done_for: date | None = None

        self.root = tk.Tk()
        self.root.title("Learner AI Guide")
        self.root.attributes("-topmost", True)
        self.root.configure(bg=BG)
        self._dark_title_bar()
        w, h = 440, 560
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"{w}x{h}+{sw - w - 24}+{max(20, sh - h - 70)}")
        self.root.minsize(360, 420)
        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self._quit)
        if tracker is not None:
            self._show_stats(tracker.day_report())
        self.root.after(200, self._poll)
        self.root.after(5000, self._check_end_of_day)

    def _dark_title_bar(self) -> None:
        """Ask Windows 10/11 for a dark title bar to match the window (ignored elsewhere)."""
        try:
            import ctypes
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            value = ctypes.c_int(1)
            for attr in (20, 19):   # DWMWA_USE_IMMERSIVE_DARK_MODE (new, old builds)
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                    break
        except Exception:
            pass

    # -- layout -------------------------------------------------------------
    def _build(self) -> None:
        pad = {"padx": 14}

        # Header: name + provider on the left, today's score on the right
        head = tk.Frame(self.root, bg=BG)
        head.pack(fill="x", pady=(14, 10), **pad)
        left = tk.Frame(head, bg=BG)
        left.pack(side="left")
        tk.Label(left, text="Learner AI Guide", bg=BG, fg=FG,
                 font=("Segoe UI Semibold", 13)).pack(anchor="w")
        tk.Label(left, text=self.watcher.client.name, bg=BG, fg=FAINT,
                 font=("Segoe UI", 8)).pack(anchor="w")
        self.score_box = tk.Frame(head, bg=SURFACE, highlightthickness=1,
                                  highlightbackground=BORDER)
        self.score_box.pack(side="right")
        self.score_lbl = tk.Label(self.score_box, text="–", bg=SURFACE, fg=FG,
                                  font=("Segoe UI Semibold", 16), padx=10)
        self.score_lbl.pack(side="left")
        right = tk.Frame(self.score_box, bg=SURFACE)
        right.pack(side="left", padx=(0, 10), pady=4)
        tk.Label(right, text="TODAY", bg=SURFACE, fg=FAINT,
                 font=("Segoe UI Semibold", 7)).pack(anchor="w")
        self.grade_lbl = tk.Label(right, text="Grade –", bg=SURFACE, fg=FAINT,
                                  font=("Segoe UI Semibold", 9))
        self.grade_lbl.pack(anchor="w")

        # Stats tiles
        tiles = tk.Frame(self.root, bg=BG)
        tiles.pack(fill="x", pady=(0, 10), **pad)
        self.tile_vals = {}
        for i, (key, label) in enumerate((("checks", "Checks"), ("mistakes", "Mistakes"),
                                          ("fixed", "Fixed"))):
            t = tk.Frame(tiles, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER)
            t.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0))
            tiles.grid_columnconfigure(i, weight=1, uniform="t")
            v = tk.Label(t, text="0", bg=SURFACE, fg=FG, font=("Segoe UI Semibold", 14))
            v.pack(anchor="w", padx=10, pady=(6, 0))
            tk.Label(t, text=label, bg=SURFACE, fg=MUTED, font=("Segoe UI", 8)).pack(
                anchor="w", padx=10, pady=(0, 6))
            self.tile_vals[key] = v

        # Status line with a coloured dot
        st = tk.Frame(self.root, bg=BG)
        st.pack(fill="x", pady=(0, 8), **pad)
        self.dot = tk.Canvas(st, width=10, height=10, bg=BG, highlightthickness=0)
        self.dot_id = self.dot.create_oval(1, 1, 9, 9, fill=FAINT, outline="")
        self.dot.pack(side="left", padx=(0, 8))
        self.status = tk.Label(st, text="Starting...", bg=BG, fg=MUTED, font=("Segoe UI", 9),
                               anchor="w", justify="left", wraplength=380)
        self.status.pack(side="left", fill="x", expand=True)

        # Feedback card
        card = tk.Frame(self.root, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER)
        card.pack(fill="both", expand=True, **pad)
        self.stripe = tk.Frame(card, bg=FAINT, width=4)
        self.stripe.pack(side="left", fill="y")
        inner = tk.Frame(card, bg=SURFACE)
        inner.pack(side="left", fill="both", expand=True)
        top = tk.Frame(inner, bg=SURFACE)
        top.pack(fill="x", padx=12, pady=(12, 4))
        self.chip = tk.Label(top, text="READY", bg=SURFACE_2, fg=MUTED,
                             font=("Segoe UI Semibold", 7), padx=7, pady=2)
        self.chip.pack(side="left")
        self.app_lbl = tk.Label(top, text="", bg=SURFACE, fg=FAINT, font=("Segoe UI", 8))
        self.app_lbl.pack(side="left", padx=8)
        self.copy_btn = FlatButton(top, "Copy fix", self._copy_code)
        self.title_lbl = tk.Label(inner, text="Waiting for your first pause",
                                  bg=SURFACE, fg=FG, font=("Segoe UI Semibold", 12),
                                  anchor="w", justify="left", wraplength=370)
        self.title_lbl.pack(fill="x", padx=12, pady=(2, 6))

        body = tk.Frame(inner, bg=SURFACE)
        body.pack(fill="both", expand=True, padx=(12, 4), pady=(0, 10))
        self.text = tk.Text(body, bg=SURFACE, fg=FG, wrap="word", relief="flat",
                            font=("Segoe UI", 10), padx=0, pady=0, height=8,
                            insertbackground=FG, borderwidth=0, highlightthickness=0,
                            spacing1=1, spacing3=2, cursor="arrow")
        scroll = tk.Scrollbar(body, command=self.text.yview, width=10)
        self.text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.tag_configure("h", font=("Segoe UI Semibold", 8), foreground=MUTED,
                                spacing1=8, spacing3=2)
        self.text.tag_configure("code", font=("Cascadia Mono", 9)
                                if "Cascadia Mono" in tkfont.families() else ("Consolas", 9),
                                background=CODE_BG, foreground="#d7e1ff",
                                lmargin1=8, lmargin2=8, rmargin=8, spacing1=4, spacing3=4)
        self.text.tag_configure("muted", foreground=MUTED)
        self._show_text([("Open VS Code, Excel, a SQL tool or Power BI and start working. "
                          "When you pause, I'll check your screen and explain any mistake here.",
                          "muted")])

        # Footer buttons
        foot = tk.Frame(self.root, bg=BG)
        foot.pack(fill="x", pady=12, **pad)
        FlatButton(foot, "Check now", self.watcher.check_now, primary=True).pack(side="left")
        self.pause_btn = FlatButton(foot, "Pause", self._toggle)
        self.pause_btn.pack(side="left", padx=6)
        FlatButton(foot, "Today's report", self._open_report).pack(side="right")

    # -- rendering ----------------------------------------------------------
    def _show_text(self, parts: list[tuple[str, str]]) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for chunk, tag in parts:
            self.text.insert("end", chunk, tag)
        self.text.configure(state="disabled")
        self.text.yview_moveto(0)

    def _set_card(self, kind: str, title: str, app_label: str = "") -> None:
        color = SEV.get(kind, SEV["tip"])
        self.stripe.configure(bg=color)
        self.chip.configure(text=SEV_LABEL.get(kind, kind.upper()), bg=color, fg="#0f1117")
        self.app_lbl.configure(text=f"{app_label} · {datetime.now():%H:%M}" if app_label else "")
        self.title_lbl.configure(text=title)

    def _show_feedback(self, app_label: str, fb: Feedback) -> None:
        if fb.has_issue:
            kind = fb.severity if fb.severity in SEV else "warning"
        else:
            kind = "warning" if fb.severity == "warning" else "ok"
        self._set_card(kind, fb.title or "Suggestion", app_label)
        parts: list[tuple[str, str]] = []
        if fb.mistake:
            heading = "WHAT'S WRONG" if fb.has_issue else "RESULT"
            parts += [(heading + "\n", "h"), (fb.mistake + "\n", "")]
        if fb.fix:
            parts += [("HOW TO FIX IT\n", "h"), (fb.fix + "\n", "")]
        if fb.corrected_code:
            parts += [("CORRECTED\n", "h"), (fb.corrected_code.strip() + "\n", "code")]
        if fb.tip:
            parts += [("TIP TO IMPROVE\n", "h"), (fb.tip + "\n", "")]
        self._show_text(parts)
        self._last_code = fb.corrected_code.strip()
        if self._last_code:
            self.copy_btn.pack(side="right")
        else:
            self.copy_btn.pack_forget()
        if fb.has_issue:
            self.root.bell()
            self.root.deiconify()
            self.root.lift()

    def _show_stats(self, rep) -> None:
        self.tile_vals["checks"].configure(text=str(rep.checks))
        self.tile_vals["mistakes"].configure(text=str(len(rep.mistakes)))
        self.tile_vals["fixed"].configure(text=str(rep.fixed))
        if rep.score is None:
            self.score_lbl.configure(text="–", fg=FG)
            self.grade_lbl.configure(text="Grade –", fg=FAINT)
        else:
            color = GRADE_COLOR.get(rep.grade, FG)
            self.score_lbl.configure(text=str(rep.score), fg=color)
            self.grade_lbl.configure(text=f"Grade {rep.grade}", fg=color)

    def _set_dot(self, status: str) -> None:
        s = status.lower()
        color = (SEV["warning"] if s.startswith("reviewing") else
                 FAINT if s.startswith(("paused", "waiting", "skipped")) else
                 SEV["error"] if ("error" in s or "can't" in s or "busy" in s or "limit" in s) else
                 SEV["ok"])
        self.dot.itemconfigure(self.dot_id, fill=color)

    # -- actions ------------------------------------------------------------
    def _copy_code(self) -> None:
        if self._last_code:
            self.root.clipboard_clear()
            self.root.clipboard_append(self._last_code)
            self.copy_btn.set_text("Copied")
            self.root.after(1500, lambda: self.copy_btn.set_text("Copy fix"))

    def _toggle(self) -> None:
        paused = self.watcher.toggle_pause()
        self.pause_btn.set_text("Resume" if paused else "Pause")

    def _write_report(self):
        if self.tracker is None:
            return None
        from .report import write_report
        return write_report(self.tracker)

    def _open_report(self) -> None:
        path = self._write_report()
        if path:
            webbrowser.open(path.as_uri())

    def _check_end_of_day(self) -> None:
        """At DAY_END_TIME, save today's report, open it and show the score in the popup."""
        try:
            hh, mm = (int(x) for x in self.day_end.split(":"))
            now = datetime.now()
            if (self.tracker is not None and self._eod_done_for != now.date()
                    and (now.hour, now.minute) >= (hh, mm)):
                self._eod_done_for = now.date()
                rep = self.tracker.day_report()
                if rep.checks:
                    self._open_report()
                    self._set_card("ok" if (rep.score or 0) >= 70 else "warning",
                                   f"Today's score: {rep.score}/100 (Grade {rep.grade})")
                    self._show_text([
                        ("TODAY\n", "h"),
                        (f"{rep.checks} screens checked, {len(rep.mistakes)} mistakes found, "
                         f"{rep.fixed} fixed.\n", ""),
                        ("The full report has opened in your browser.\n", "muted")])
                    self.copy_btn.pack_forget()
        finally:
            self.root.after(30000, self._check_end_of_day)

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "status":
                    self._status_text = payload
                    self._review_started = (time.monotonic()
                                            if payload.startswith("Reviewing") else None)
                    self.status.configure(text=payload)
                    self._set_dot(payload)
                elif kind == "feedback":
                    self._show_feedback(*payload)
                elif kind == "stats":
                    self._show_stats(payload)
        except queue.Empty:
            pass
        if self._review_started is not None:
            secs = int(time.monotonic() - self._review_started)
            hint = " (on CPU this takes 1-3 min)" if "local model" in self._status_text else ""
            self.status.configure(text=f"{self._status_text} {secs}s{hint}")
        self.root.after(200, self._poll)

    def _quit(self) -> None:
        self.watcher.stop()
        try:
            self._write_report()   # keep today's report up to date
        except Exception:
            pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()
