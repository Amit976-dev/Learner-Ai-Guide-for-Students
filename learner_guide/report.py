"""Build the end-of-day performance report as a single local HTML file."""
from __future__ import annotations

import html
from datetime import date, datetime
from pathlib import Path

from .tracker import CATEGORIES, CATEGORY_ADVICE, ROOT, DayReport, Tracker

REPORTS_DIR = ROOT / "reports"

SEV_LABEL = {"error": "Error", "warning": "Warning", "tip": "Tip"}


def _e(s: object) -> str:
    return html.escape(str(s or ""))


def _verdict(rep: DayReport) -> str:
    if rep.score is None:
        return "No reviews were recorded on this day."
    if rep.score >= 85:
        return "Excellent day. Few mistakes, and you fixed what came up."
    if rep.score >= 70:
        return "Good work. A few mistakes slipped in, and most were fixed."
    if rep.score >= 55:
        return "Decent progress. Focus on the mistake types below to move up a grade."
    return "A tough day, which is normal while learning. Review the mistakes below and try again tomorrow."


def _bars(counts: dict[str, int], labels: dict[str, str] | None = None) -> str:
    if not counts:
        return '<p class="muted">Nothing to show.</p>'
    top = max(counts.values())
    rows = []
    for key, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        name = (labels or {}).get(key, key)
        pct = max(4, round(100 * n / top))
        rows.append(f'<div class="bar"><span class="bl">{_e(name)}</span>'
                    f'<span class="bt"><span class="bf" style="width:{pct}%"></span></span>'
                    f'<span class="bn">{n}</span></div>')
    return "".join(rows)


def _trend(points: list[tuple[date, int | None]]) -> str:
    w, h, pad = 380, 170, 22
    xs = [pad + i * (w - 2 * pad) / max(1, len(points) - 1) for i in range(len(points))]
    dots, labels, path = [], [], []
    for x, (d, s) in zip(xs, points):
        labels.append(f'<text x="{x:.0f}" y="{h - 4}" class="ax">{d:%a}</text>')
        if s is None:
            continue
        y = pad + (100 - s) * (h - 2 * pad - 12) / 100
        path.append(f"{x:.0f},{y:.0f}")
        dots.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="4" class="pt"/>'
                    f'<text x="{x:.0f}" y="{y - 9:.0f}" class="pv">{s}</text>')
    line = f'<polyline points="{" ".join(path)}" class="ln"/>' if len(path) > 1 else ""
    return (f'<svg viewBox="0 0 {w} {h}" class="trend" role="img" aria-label="Score over the last 7 days">'
            f'{line}{"".join(dots)}{"".join(labels)}</svg>')


def build_html(rep: DayReport, history: list[tuple[date, int | None]]) -> str:
    score = "–" if rep.score is None else str(rep.score)
    prev = [s for d, s in history[:-1] if s is not None]
    delta = ""
    if rep.score is not None and prev:
        diff = rep.score - prev[-1]
        sign = "+" if diff >= 0 else ""
        delta = f'<span class="delta {"up" if diff >= 0 else "down"}">{sign}{diff} vs last active day</span>'
    hours = ""
    if rep.first_ts and rep.last_ts:
        hours = (f"{datetime.fromisoformat(rep.first_ts):%H:%M} – "
                 f"{datetime.fromisoformat(rep.last_ts):%H:%M}")

    focus = sorted(rep.by_category.items(), key=lambda kv: -kv[1])[:3]
    focus_html = "".join(
        f'<li><b>{_e(CATEGORIES.get(k, k))}</b> ({n}x): {_e(CATEGORY_ADVICE.get(k, ""))}</li>'
        for k, n in focus) or "<li>No mistakes today, keep it up.</li>"
    tips_html = "".join(f"<li>{_e(t)}</li>" for t in rep.tips[:4]) or "<li>–</li>"

    rows = []
    for m in rep.mistakes:
        t = datetime.fromisoformat(m["ts"]).strftime("%H:%M")
        status = ('<span class="ok">Fixed</span>' if m["fixed"]
                  else '<span class="open">Not fixed</span>')
        rows.append(
            f'<tr><td>{t}</td><td>{_e(m["app"])}</td>'
            f'<td><span class="sev {m["severity"]}">{SEV_LABEL.get(m["severity"], "")}</span></td>'
            f'<td>{_e(CATEGORIES.get(m["category"], m["category"]))}</td>'
            f'<td><b>{_e(m["title"])}</b><div class="muted small">{_e(m["mistake"])}</div></td>'
            f'<td>{status}</td></tr>')
    table = ("".join(rows) if rows else
             '<tr><td colspan="6" class="muted">No mistakes recorded.</td></tr>')

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Learning report – {rep.day:%d %b %Y}</title>
<style>
:root{{--bg:#f5f6fa;--card:#fff;--ink:#1d2330;--muted:#6b7385;--line:#e6e8ef;--accent:#4f6bed;
--ok:#1f9d63;--warn:#d98b12;--err:#d64545;--tip:#3b82f6}}
*{{box-sizing:border-box}}body{{margin:0;font:15px/1.5 "Segoe UI",system-ui,sans-serif;background:var(--bg);color:var(--ink)}}
.wrap{{max-width:980px;margin:0 auto;padding:32px 20px 48px}}
h1{{font-size:26px;margin:0}}h2{{font-size:16px;margin:0 0 12px}}
.muted{{color:var(--muted)}}.small{{font-size:13px}}
.head{{display:flex;justify-content:space-between;align-items:flex-end;margin-bottom:20px;gap:16px;flex-wrap:wrap}}
.grid{{display:grid;grid-template-columns:repeat(12,1fr);gap:16px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px}}
.hero{{grid-column:span 5;display:flex;gap:20px;align-items:center}}
.ring{{width:132px;height:132px;border-radius:50%;display:grid;place-items:center;flex:none;
background:conic-gradient(var(--accent) calc({rep.score or 0}*1%),var(--line) 0)}}
.ring div{{width:108px;height:108px;border-radius:50%;background:var(--card);display:grid;place-items:center;text-align:center}}
.ring b{{font-size:36px;line-height:1;color:var(--ink)}}.ring span{{font-size:11px;color:var(--muted)}}
.grade{{display:inline-block;font-weight:700;font-size:20px;background:#eef1fd;color:var(--accent);border-radius:8px;padding:2px 10px}}
.delta{{display:block;font-size:13px;margin-top:6px}}.up{{color:var(--ok)}}.down{{color:var(--err)}}
.stats{{grid-column:span 7;display:grid;grid-template-columns:repeat(2,1fr);gap:12px}}
.stat{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}}
.stat b{{display:block;font-size:26px}}.stat span{{color:var(--muted);font-size:13px}}
.half{{grid-column:span 6}}.full{{grid-column:span 12}}
.bar{{display:grid;grid-template-columns:140px 1fr 32px;align-items:center;gap:10px;margin:8px 0}}
.bt{{background:var(--line);border-radius:6px;height:10px;overflow:hidden}}.bf{{display:block;height:100%;background:var(--accent);border-radius:6px}}
.bn{{text-align:right;font-weight:600}}
.trend{{width:100%;height:auto}}.ln{{fill:none;stroke:var(--accent);stroke-width:2.5}}.pt{{fill:var(--accent)}}
.pv{{font-size:11px;text-anchor:middle;fill:var(--ink)}}.ax{{font-size:11px;text-anchor:middle;fill:var(--muted)}}
ul{{margin:0;padding-left:18px}}li{{margin:6px 0}}
table{{width:100%;border-collapse:collapse}}th,td{{text-align:left;padding:10px 8px;border-top:1px solid var(--line);vertical-align:top}}
th{{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em;border-top:0}}
.sev{{font-size:12px;font-weight:600;padding:2px 8px;border-radius:999px;color:#fff}}
.sev.error{{background:var(--err)}}.sev.warning{{background:var(--warn)}}.sev.tip{{background:var(--tip)}}
.ok{{color:var(--ok);font-weight:600}}.open{{color:var(--err);font-weight:600}}
@media(max-width:760px){{.hero,.stats,.half{{grid-column:span 12}}.stats{{grid-template-columns:repeat(2,1fr)}}}}
@media print{{body{{background:#fff}}.card,.stat{{break-inside:avoid}}}}
</style></head><body><div class="wrap">
<div class="head"><div><div class="muted small">Learner AI Guide · Daily performance report</div>
<h1>{rep.day:%A, %d %B %Y}</h1></div><div class="muted small">{_e(hours)}</div></div>
<div class="grid">
 <div class="card hero"><div class="ring"><div><span><b>{score}</b><br>out of 100</span></div></div>
  <div><span class="grade">Grade {rep.grade}</span>{delta}<p>{_e(_verdict(rep))}</p></div></div>
 <div class="stats">
  <div class="stat"><b>{rep.checks}</b><span>Screens checked</span></div>
  <div class="stat"><b>{len(rep.mistakes)}</b><span>Mistakes found</span></div>
  <div class="stat"><b>{rep.fixed}</b><span>Fixed ({round(rep.fix_rate * 100) if rep.mistakes else 100}%)</span></div>
  <div class="stat"><b>{round(rep.accuracy * 100)}%</b><span>Clean checks</span></div>
 </div>
 <div class="card half"><h2>Mistakes by type</h2>{_bars(rep.by_category, CATEGORIES)}</div>
 <div class="card half"><h2>Mistakes by app</h2>{_bars(rep.by_app)}
  <h2 style="margin-top:18px">By severity</h2>{_bars({SEV_LABEL.get(k, k): v for k, v in rep.by_severity.items()})}</div>
 <div class="card half"><h2>Focus for tomorrow</h2><ul>{focus_html}</ul>
  <p class="muted small">Repeated mistakes today: {rep.repeats}</p></div>
 <div class="card half"><h2>Score over the last 7 days</h2>{_trend(history)}</div>
 <div class="card full"><h2>Tips from today's reviews</h2><ul>{tips_html}</ul></div>
 <div class="card full"><h2>Every mistake today</h2><table>
  <tr><th>Time</th><th>App</th><th>Severity</th><th>Type</th><th>Mistake</th><th>Status</th></tr>{table}</table></div>
</div>
<p class="muted small">How the score works: 45% clean checks, 30% mistakes fixed, 25% how serious the mistakes were
(errors cost more than tips, fixed ones cost less, repeats cost extra). All data stays on this PC.</p>
</div></body></html>"""


def write_report(tracker: Tracker, day: date | None = None) -> Path:
    day = day or date.today()
    rep = tracker.day_report(day)
    history = tracker.recent_scores(7, until=day)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / f"{day.isoformat()}.html"
    path.write_text(build_html(rep, history), encoding="utf-8")
    return path
