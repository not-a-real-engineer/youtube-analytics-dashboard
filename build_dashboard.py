#!/usr/bin/env python3
"""Render a self-contained dashboard.html from local data.

Reads history.csv (public channel stats over time) and analytics_latest.json
(your private analytics) and emits a single static HTML file with inline CSS —
no external assets, no JavaScript dependencies, nothing leaves your machine.

  python3 build_dashboard.py            # from history.csv + analytics_latest.json
  python3 build_dashboard.py --demo     # from sample_data/ (fictional dataset)

Standard library only. Python 3.8+.
"""
import argparse
import csv
import html
import json
import os

# --- Config -----------------------------------------------------------------
DASHBOARD_TITLE = "YouTube Analytics"
ACCENT = "#3B82F6"
# ---------------------------------------------------------------------------


def read_history(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def read_analytics(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def latest_snapshot(history):
    """Rows for the most recent date, sorted by subscribers desc."""
    if not history:
        return []
    latest = max(r["date"] for r in history)
    rows = [r for r in history if r["date"] == latest]
    rows.sort(key=lambda r: int(r["subs"]), reverse=True)
    return rows


def fmt_int(n):
    return f"{int(n):,}"


def fmt_compact(n):
    n = int(n)
    for unit, size in (("B", 1_000_000_000), ("M", 1_000_000), ("K", 1_000)):
        if abs(n) >= size:
            return f"{n / size:.1f}{unit}".replace(".0", "")
    return str(n)


def fmt_duration(seconds):
    seconds = int(seconds)
    m, s = divmod(seconds, 60)
    return f"{m}m {s:02d}s"


def resolve_titles(analytics, demo):
    """Return {video_id: label}. In demo, prefer the embedded map."""
    if not analytics:
        return {}
    return dict(analytics.get("video_titles", {}))


def stat_card(label, value, sub=""):
    sub_html = f'<div class="stat-sub">{html.escape(sub)}</div>' if sub else ""
    return (
        '<div class="card stat">'
        f'<div class="stat-label">{html.escape(label)}</div>'
        f'<div class="stat-value">{html.escape(str(value))}</div>'
        f'{sub_html}</div>'
    )


def bar_row(title, value, max_value, sub):
    pct = (value / max_value * 100) if max_value else 0
    return (
        '<div class="bar-row">'
        f'<div class="bar-title">{html.escape(title)}</div>'
        '<div class="bar-track">'
        f'<div class="bar-fill" style="width:{pct:.1f}%"></div></div>'
        f'<div class="bar-val">{html.escape(sub)}</div>'
        '</div>'
    )


def build_html(history, analytics, titles):
    snapshot = latest_snapshot(history)
    parts = []

    # --- Your private analytics ---
    if analytics:
        m = analytics["metrics"]
        gained = m["subscribersGained"]
        lost = m["subscribersLost"]
        net = gained - lost
        parts.append('<h2>Your channel · last {} days</h2>'.format(analytics["days"]))
        parts.append('<div class="grid">')
        parts.append(stat_card("Views", fmt_compact(m["views"]), fmt_int(m["views"])))
        parts.append(stat_card(
            "Watch time",
            f'{fmt_compact(m["estimatedMinutesWatched"])} min',
            f'{m["estimatedMinutesWatched"] // 60:,} hours',
        ))
        parts.append(stat_card(
            "Avg view duration",
            fmt_duration(m["averageViewDuration"]),
            f'{m["averageViewPercentage"]}% of video',
        ))
        parts.append(stat_card(
            "Net subscribers",
            f"+{net}" if net >= 0 else str(net),
            f"+{gained} gained · -{lost} lost",
        ))
        parts.append('</div>')

        top = analytics.get("top_videos", [])
        if top:
            max_min = max((v[1] for v in top), default=1)
            parts.append('<h2>Top videos by watch time</h2>')
            parts.append('<div class="card">')
            for vid, minutes, views, retention in top:
                label = titles.get(vid, vid)
                sub = f"{fmt_compact(minutes)} min · {fmt_compact(views)} views · {retention}%"
                parts.append(bar_row(label, minutes, max_min, sub))
            parts.append('</div>')

    # --- Public leaderboard ---
    if snapshot:
        max_subs = max(int(r["subs"]) for r in snapshot)
        as_of = snapshot[0]["date"]
        parts.append(f'<h2>Channels tracked · as of {html.escape(as_of)}</h2>')
        parts.append('<div class="card">')
        parts.append(
            '<table><thead><tr>'
            '<th>Channel</th><th class="num">Subscribers</th>'
            '<th class="num">Views</th><th class="num">Videos</th>'
            '<th class="share">Share of subs</th>'
            '</tr></thead><tbody>'
        )
        for r in snapshot:
            subs = int(r["subs"])
            pct = subs / max_subs * 100 if max_subs else 0
            parts.append(
                '<tr>'
                f'<td>{html.escape(r["title"])}</td>'
                f'<td class="num">{fmt_int(subs)}</td>'
                f'<td class="num">{fmt_compact(r["views"])}</td>'
                f'<td class="num">{fmt_int(r["videos"])}</td>'
                '<td class="share"><div class="bar-track mini">'
                f'<div class="bar-fill" style="width:{pct:.1f}%"></div></div></td>'
                '</tr>'
            )
        parts.append('</tbody></table></div>')

    if not parts:
        parts.append('<div class="card"><p>No data yet. Run '
                     '<code>./refresh.sh</code> or <code>--demo</code>.</p></div>')

    return "\n".join(parts)


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
:root {{ --accent: {accent}; }}
* {{ box-sizing: border-box; }}
body {{
  margin: 0; padding: 2rem 1rem 4rem;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  background: #0f172a; color: #e2e8f0; line-height: 1.5;
}}
.wrap {{ max-width: 960px; margin: 0 auto; }}
header {{ margin-bottom: 2rem; }}
h1 {{ font-size: 1.6rem; margin: 0 0 .25rem; }}
.subtitle {{ color: #94a3b8; font-size: .95rem; }}
h2 {{ font-size: 1.05rem; margin: 2rem 0 .75rem; color: #cbd5e1; font-weight: 600; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 1rem; }}
.card {{
  background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 1.1rem 1.25rem;
}}
.stat-label {{ color: #94a3b8; font-size: .8rem; text-transform: uppercase; letter-spacing: .04em; }}
.stat-value {{ font-size: 1.9rem; font-weight: 700; margin: .2rem 0 .1rem; color: #f8fafc; }}
.stat-sub {{ color: #94a3b8; font-size: .85rem; }}
.bar-row {{ display: grid; grid-template-columns: 1fr 2fr auto; gap: .75rem; align-items: center; padding: .45rem 0; }}
.bar-row + .bar-row {{ border-top: 1px solid #273449; }}
.bar-title {{ font-size: .92rem; color: #e2e8f0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.bar-track {{ background: #0f172a; border-radius: 6px; height: 10px; overflow: hidden; }}
.bar-track.mini {{ height: 8px; width: 120px; }}
.bar-fill {{ background: var(--accent); height: 100%; border-radius: 6px; }}
.bar-val {{ font-size: .82rem; color: #94a3b8; white-space: nowrap; text-align: right; }}
table {{ width: 100%; border-collapse: collapse; font-size: .92rem; }}
th, td {{ text-align: left; padding: .55rem .5rem; }}
th {{ color: #94a3b8; font-weight: 600; font-size: .78rem; text-transform: uppercase; letter-spacing: .03em; border-bottom: 1px solid #334155; }}
tbody tr + tr td {{ border-top: 1px solid #273449; }}
td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
th.share, td.share {{ text-align: right; }}
td.share {{ width: 130px; }}
code {{ background: #0f172a; padding: .1rem .35rem; border-radius: 4px; }}
footer {{ margin-top: 3rem; color: #64748b; font-size: .8rem; text-align: center; }}
</style>
</head>
<body>
<div class="wrap">
<header>
  <h1>{title}</h1>
  <div class="subtitle">Self-hosted · generated locally · {generated}</div>
</header>
{body}
<footer>Built with youtube-analytics-dashboard · dependency-free Python · your data stays on your machine</footer>
</div>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description="Render dashboard.html from local data.")
    ap.add_argument("--demo", action="store_true", help="render the fictional sample dataset")
    ap.add_argument("--history", default="history.csv")
    ap.add_argument("--analytics", default="analytics_latest.json")
    ap.add_argument("--out", default="dashboard.html")
    args = ap.parse_args()

    if args.demo:
        history_path = os.path.join("sample_data", "history.csv")
        analytics_path = os.path.join("sample_data", "analytics_latest.json")
        out_path = args.out
    else:
        history_path, analytics_path, out_path = args.history, args.analytics, args.out

    history = read_history(history_path)
    analytics = read_analytics(analytics_path)
    titles = resolve_titles(analytics, args.demo)

    generated = (analytics or {}).get("generated") or (
        latest_snapshot(history)[0]["date"] if history else "no data")

    body = build_html(history, analytics, titles)
    page = PAGE.format(title=html.escape(DASHBOARD_TITLE), accent=ACCENT,
                       generated=html.escape(str(generated)), body=body)

    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"Wrote {out_path}"
          + (" (demo)" if args.demo else "")
          + f" · {len(history)} history rows"
          + (", analytics ✓" if analytics else ""))


if __name__ == "__main__":
    main()
