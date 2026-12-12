"""Keeps a local log of every review and mistake, and scores each day.

Everything is stored on this PC in data/progress.db (SQLite). Nothing is uploaded.

How a mistake is tracked:
- A new mistake is logged when the AI reports an issue that differs (by category)
  from the one still open in the same window.
- It counts as fixed when a later review of that window shows no issue, or a
  different issue (the AI always reports the most important one).
- If the same kind of mistake comes back later it is logged again, and counts
  as a repeat in the report.
"""
from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from .reviewer import Feedback

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "progress.db"

CATEGORIES = {
    "syntax": "Syntax",
    "type": "Data types",
    "logic": "Logic",
    "naming": "Names & typos",
    "runtime": "Runtime errors",
    "formula": "Excel formulas",
    "reference": "Cell references",
    "sql": "SQL queries",
    "dax": "DAX / Power Query",
    "data": "Data & modelling",
    "practice": "Best practice",
    "other": "Other",
}

# What to practise when a category keeps coming up.
CATEGORY_ADVICE = {
    "syntax": "Slow down at the end of each line: check colons after if/for/def, closing brackets and quotes.",
    "type": "Before joining or comparing values, ask what type each one is. Use str(), int() or float() deliberately.",
    "logic": "Trace your code by hand with a small example and write down each variable's value.",
    "naming": "Pick clear names and reuse them with autocomplete (Ctrl+Space) instead of retyping.",
    "runtime": "Read the last line of the error first, then the line number it points to.",
    "formula": "Build formulas in small steps and use Formulas > Evaluate Formula to see each part.",
    "reference": "Press F4 to add $ anchors before copying a formula across cells.",
    "sql": "Write SELECT ... FROM first, run it, then add WHERE, JOIN and GROUP BY one at a time.",
    "dax": "Check filter context: test measures in a simple table visual before using them in charts.",
    "data": "Check data types and relationships in the model view before building visuals.",
    "practice": "Keep code readable: small steps, clear names, and a quick comment for tricky parts.",
    "other": "Review each mistake once more at the end of the day and note why it happened.",
}

PENALTY = {"error": 8.0, "warning": 4.0, "tip": 1.0}


def normalize_category(raw: str) -> str:
    raw = (raw or "").strip().lower()
    if raw in CATEGORIES:
        return raw
    for key in CATEGORIES:
        if key in raw:
            return key
    aliases = {"indent": "syntax", "bracket": "syntax", "colon": "syntax", "typo": "naming",
               "spell": "naming", "name": "naming", "error": "runtime", "join": "sql",
               "query": "sql", "measure": "dax", "power query": "dax", "style": "practice"}
    for word, key in aliases.items():
        if word in raw:
            return key
    return "other"


@dataclass
class DayReport:
    day: date
    checks: int = 0
    clean_checks: int = 0
    mistakes: list[dict] = field(default_factory=list)
    score: int | None = None
    grade: str = "-"
    accuracy: float = 0.0
    fix_rate: float = 0.0
    by_category: dict[str, int] = field(default_factory=dict)
    by_app: dict[str, int] = field(default_factory=dict)
    by_severity: dict[str, int] = field(default_factory=dict)
    repeats: int = 0
    tips: list[str] = field(default_factory=list)
    first_ts: str = ""
    last_ts: str = ""

    @property
    def fixed(self) -> int:
        return sum(1 for m in self.mistakes if m["fixed"])


def grade_for(score: int) -> str:
    return "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 55 else "D"


class Tracker:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(db_path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY, ts TEXT, day TEXT, app TEXT, has_issue INTEGER);
            CREATE TABLE IF NOT EXISTS mistakes (
                id INTEGER PRIMARY KEY, ts TEXT, day TEXT, app TEXT, window TEXT,
                category TEXT, severity TEXT, title TEXT, mistake TEXT, fix TEXT, tip TEXT,
                seen INTEGER DEFAULT 1, fixed INTEGER DEFAULT 0, fixed_ts TEXT);
            CREATE INDEX IF NOT EXISTS ix_m_day ON mistakes(day);
            CREATE INDEX IF NOT EXISTS ix_r_day ON reviews(day);
        """)
        self._db.commit()
        self._open: dict[str, int] = {}   # window title -> open mistake id

    # -- recording ----------------------------------------------------------
    def record(self, app_label: str, window: str, fb: Feedback,
               now: datetime | None = None) -> bool:
        """Log one finished review. Returns True if a NEW mistake was logged."""
        now = now or datetime.now()
        ts, day = now.isoformat(timespec="seconds"), now.date().isoformat()
        key = window.strip().lower()
        new = False
        with self._lock:
            self._db.execute("INSERT INTO reviews (ts, day, app, has_issue) VALUES (?,?,?,?)",
                             (ts, day, app_label, int(fb.has_issue)))
            open_id = self._open.get(key)
            open_row = (self._db.execute("SELECT * FROM mistakes WHERE id=?", (open_id,)).fetchone()
                        if open_id else None)
            if fb.has_issue:
                cat = normalize_category(fb.category)
                if open_row and open_row["category"] == cat:
                    self._db.execute("UPDATE mistakes SET seen = seen + 1 WHERE id=?", (open_id,))
                else:
                    if open_row:
                        self._mark_fixed(open_id, ts)
                    cur = self._db.execute(
                        "INSERT INTO mistakes (ts, day, app, window, category, severity, title, "
                        "mistake, fix, tip) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (ts, day, app_label, window, cat, _sev(fb.severity), fb.title,
                         fb.mistake, fb.fix, fb.tip))
                    self._open[key] = cur.lastrowid
                    new = True
            elif open_row:
                self._mark_fixed(open_id, ts)
                self._open.pop(key, None)
            self._db.commit()
        return new

    def _mark_fixed(self, mistake_id: int, ts: str) -> None:
        self._db.execute("UPDATE mistakes SET fixed=1, fixed_ts=? WHERE id=? AND fixed=0",
                         (ts, mistake_id))

    # -- reporting ----------------------------------------------------------
    def day_report(self, day: date | None = None) -> DayReport:
        day = day or date.today()
        d = day.isoformat()
        with self._lock:
            reviews = self._db.execute(
                "SELECT ts, has_issue FROM reviews WHERE day=? ORDER BY ts", (d,)).fetchall()
            rows = [dict(r) for r in self._db.execute(
                "SELECT * FROM mistakes WHERE day=? ORDER BY ts", (d,)).fetchall()]
            earlier = {r["category"] for r in self._db.execute(
                "SELECT DISTINCT category FROM mistakes WHERE day<?", (d,)).fetchall()}
        rep = DayReport(day=day, mistakes=rows)
        rep.checks = len(reviews)
        rep.clean_checks = sum(1 for r in reviews if not r["has_issue"])
        if reviews:
            rep.first_ts, rep.last_ts = reviews[0]["ts"], reviews[-1]["ts"]
        seen_today: dict[str, int] = {}
        for m in rows:
            rep.by_category[m["category"]] = rep.by_category.get(m["category"], 0) + 1
            rep.by_app[m["app"]] = rep.by_app.get(m["app"], 0) + 1
            rep.by_severity[m["severity"]] = rep.by_severity.get(m["severity"], 0) + 1
            seen_today[m["category"]] = seen_today.get(m["category"], 0) + 1
            if seen_today[m["category"]] > 1 or m["category"] in earlier:
                rep.repeats += 1
            if m["tip"] and m["tip"] not in rep.tips:
                rep.tips.append(m["tip"])
        if rep.checks:
            rep.accuracy = rep.clean_checks / rep.checks
            rep.fix_rate = rep.fixed / len(rows) if rows else 1.0
            penalty = sum(PENALTY.get(m["severity"], 4.0) * (0.4 if m["fixed"] else 1.0)
                          for m in rows)
            penalty += 2.0 * rep.repeats
            care = max(0.0, 100.0 - penalty)
            rep.score = round(0.45 * rep.accuracy * 100 + 0.30 * rep.fix_rate * 100 + 0.25 * care)
            rep.grade = grade_for(rep.score)
        return rep

    def recent_scores(self, days: int = 7, until: date | None = None) -> list[tuple[date, int | None]]:
        until = until or date.today()
        out = []
        for i in range(days - 1, -1, -1):
            d = until - timedelta(days=i)
            out.append((d, self.day_report(d).score))
        return out


def _sev(s: str) -> str:
    s = (s or "").lower()
    return s if s in PENALTY else "warning"
