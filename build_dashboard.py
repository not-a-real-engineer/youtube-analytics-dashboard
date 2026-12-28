#!/usr/bin/env python3
"""Render a self-contained dashboard.html from local data (V2).

Reads history.csv (public channel stats over time), analytics_latest.json (your
private analytics) and, if present, comments.json, then emits ONE static HTML file
with inline CSS + a tiny inline sort script — no external assets, no dependencies,
nothing leaves your machine.

  python3 build_dashboard.py            # from history.csv + analytics_latest.json
  python3 build_dashboard.py --demo     # from sample_data/ (fictional dataset)

Charts follow a simple dataviz method: magnitude rankings are single-hue horizontal
bars with rounded data-ends, direct value labels and native SVG hover tooltips;
series identity never rides on colour alone. Standard library only. Python 3.8+.
"""
import argparse
import csv
import json
import math
import os
import datetime

# --- Config -----------------------------------------------------------------
DASHBOARD_TITLE = "YouTube Analytics"   # shown in the header + <title>
ACCENT = "#3B82F6"                      # single chart hue (any hex)
# ---------------------------------------------------------------------------

ACCENT_HI = "#60A5FA"
UP = "#7fd6a6"                          # change in the good direction
DOWN = "#e58a72"

# Friendly labels for YouTube's traffic-source / device / country codes.
TRAFFIC_LABELS = {
    "YT_SEARCH": "YouTube search", "SUGGESTED_VIDEO": "Suggested videos",
    "RELATED_VIDEO": "Suggested videos",
    "PLAYLIST": "Playlists", "YT_PLAYLIST_PAGE": "Playlist pages",
    "YT_CHANNEL": "Channel page", "EXT_URL": "External sites",
    "NO_LINK_OTHER": "Direct / unknown", "NO_LINK_EMBEDDED": "Embedded players",
    "SUBSCRIBER": "Home / subscriptions", "NOTIFICATION": "Notifications",
    "YT_OTHER_PAGE": "Other YouTube", "HASHTAGS": "Hashtags",
    "SHORTS": "Shorts feed", "ADVERTISING": "Advertising",
    "END_SCREEN": "End screens", "ANNOTATION": "Cards / end screens",
    "CAMPAIGN_CARD": "Campaign cards", "SOUND_PAGE": "Sound page",
}
DEVICE_LABELS = {"MOBILE": "Mobile", "DESKTOP": "Desktop", "TABLET": "Tablet",
                 "TV": "TV screen", "GAME_CONSOLE": "Game console", "UNKNOWN": "Unknown"}
COUNTRY = {
    "US": "United States", "GB": "United Kingdom", "DE": "Germany", "FR": "France",
    "IT": "Italy", "ES": "Spain", "CA": "Canada", "AU": "Australia", "NL": "Netherlands",
    "BR": "Brazil", "IN": "India", "MX": "Mexico", "PL": "Poland", "SE": "Sweden",
    "CH": "Switzerland", "AT": "Austria", "BE": "Belgium", "PT": "Portugal",
    "IE": "Ireland", "NO": "Norway", "DK": "Denmark", "FI": "Finland", "JP": "Japan",
    "KR": "South Korea", "TR": "Turkey", "GR": "Greece", "RO": "Romania",
    "AE": "UAE", "SG": "Singapore", "NZ": "New Zealand", "ZA": "South Africa",
}


# --- data loading -----------------------------------------------------------

def load_history(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8"))) if os.path.exists(path) else []
    for r in rows:
        r["subs"], r["views"], r["videos"] = int(r["subs"]), int(r["views"]), int(r["videos"])
    return rows


def load_json(path):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None


def load_pulls(path, days):
    """Past extractions with the same window length, oldest first (analytics_history.csv)."""
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        rows = [{k: (v if k == "date" else float(v or 0)) for k, v in r.items()}
                for r in csv.DictReader(fh)]
    return sorted((r for r in rows if r["days"] == days), key=lambda r: r["date"])


def own_channel_id(demo, config="channels.json"):
    """Which channel_id in history.csv is 'you' — for flagging the own bar."""
    if demo:
        return "DEMOSELF"
    cfg = load_json(config)
    if cfg and cfg.get("self"):
        return cfg["self"].get("channel_id")
    return None


# --- helpers ----------------------------------------------------------------

def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def fmt_hms(sec):
    sec = int(sec)
    return f"{sec // 60}m {sec % 60}s"


def fmt_date(iso):
    """ISO 'YYYY-MM-DD' -> 'DD.MM.YYYY'; pass anything else through unchanged."""
    p = str(iso).split("-")
    return f"{p[2]}.{p[1]}.{p[0]}" if len(p) == 3 else str(iso)


# --- charts (inline SVG) ----------------------------------------------------

def bar_chart(items):
    """items: [(label, value, is_own)] -> horizontal-bar SVG (competitor ranking)."""
    if not items:
        return ""
    mx = max(v for _, v, _ in items) or 1
    rh, gap, top, bw, lw = 30, 12, 10, 620, 230
    h = top + len(items) * (rh + gap)
    W = lw + bw + 130
    out = [f'<svg viewBox="0 0 {W} {h}" width="100%" role="img" aria-label="ranked bar chart">']
    for i, (label, val, own) in enumerate(items):
        y = top + i * (rh + gap)
        w = max(3, bw * val / mx)
        col = ACCENT if own else "#334155"
        tcol = "#e2e8f0" if own else "rgba(226,232,240,0.72)"
        out.append(f'<text x="{lw-12}" y="{y+rh*0.68}" text-anchor="end" fill="{tcol}" '
                   f'font-size="15" font-weight="{700 if own else 500}">{esc(label[:28])}</text>')
        out.append(f'<rect x="{lw}" y="{y}" width="{w:.1f}" height="{rh}" rx="6" fill="{col}">'
                   f'<title>{esc(label)}: {val:,}</title></rect>')
        out.append(f'<text x="{lw+w+10:.1f}" y="{y+rh*0.68}" fill="{tcol}" font-size="14">{val:,}</text>')
    out.append("</svg>")
    return "".join(out)


def magnitude_bars(items, value_fmt=lambda v: f"{v:,}", show_share=True):
    """items: [(label, value)] single-hue magnitude ranking with % share + hover."""
    items = [(l, v) for l, v in items if v]
    if not items:
        return '<div class="muted">No data in this window.</div>'
    mx = max(v for _, v in items) or 1
    tot = sum(v for _, v in items) or 1
    rh, gap, top, bw, lw = 26, 11, 8, 560, 210
    h = top + len(items) * (rh + gap)
    W = lw + bw + 170
    out = [f'<svg viewBox="0 0 {W} {h}" width="100%" role="img" aria-label="magnitude ranking">']
    for i, (label, val) in enumerate(items):
        y = top + i * (rh + gap)
        w = max(3, bw * val / mx)
        share = f" · {100*val/tot:.0f}%" if show_share else ""
        out.append(f'<text x="{lw-12}" y="{y+rh*0.66}" text-anchor="end" fill="rgba(226,232,240,0.82)" '
                   f'font-size="14">{esc(label[:26])}</text>')
        out.append(f'<rect x="{lw}" y="{y}" width="{w:.1f}" height="{rh}" rx="5" fill="{ACCENT}">'
                   f'<title>{esc(label)}: {value_fmt(val)}{share}</title></rect>')
        out.append(f'<text x="{lw+w+10:.1f}" y="{y+rh*0.66}" fill="rgba(226,232,240,0.72)" '
                   f'font-size="13">{value_fmt(val)}{share}</text>')
    out.append("</svg>")
    return "".join(out)


def _nice_num(x, round_):
    if x <= 0:
        return 1
    exp = math.floor(math.log10(x))
    f = x / 10 ** exp
    if round_:
        nf = 1 if f < 1.5 else 2 if f < 3 else 5 if f < 7 else 10
    else:
        nf = 1 if f <= 1 else 2 if f <= 2 else 5 if f <= 5 else 10
    return nf * 10 ** exp


def _nice_ticks(lo, hi, n=5):
    """Round axis bounds + tick list covering [lo, hi] with ~n intervals."""
    if hi <= lo:
        hi = lo + 1
    step = _nice_num((hi - lo) / max(n - 1, 1), True) or 1
    nlo = math.floor(lo / step) * step
    nhi = math.ceil(hi / step) * step
    ticks, v = [], nlo
    while v <= nhi + step * 0.5:
        ticks.append(round(v, 6))
        v += step
    return nlo, nhi, step, ticks


def line_chart(points, unit="subs"):
    """points: [(date_str, value)] -> value-over-time SVG with a labelled y-axis,
    recessive gridlines and hover dots."""
    W, H = 760, 250
    padL, padR, padT, padB = 62, 24, 18, 34
    if len(points) < 2:
        note = "one snapshot so far — the line grows on each refresh"
        dot = ""
        if points:
            dot = (f'<circle cx="{W/2}" cy="{H/2}" r="6" fill="{ACCENT}"/>'
                   f'<text x="{W/2}" y="{H/2-16}" text-anchor="middle" fill="#e2e8f0" '
                   f'font-size="15">{points[0][1]:,} {unit}</text>')
        return (f'<svg viewBox="0 0 {W} {H}" width="100%">{dot}'
                f'<text x="{W/2}" y="{H-14}" text-anchor="middle" fill="rgba(226,232,240,0.5)" '
                f'font-size="13">{note}</text></svg>')
    vals = [v for _, v in points]
    nlo, nhi, step, ticks = _nice_ticks(min(vals), max(vals))
    span = (nhi - nlo) or 1
    n = len(points)
    def X(i): return padL + (W - padL - padR) * i / (n - 1)
    def Y(v): return H - padB - (H - padT - padB) * (v - nlo) / span
    def lbl(v): return f"{v:,.0f}" if step >= 1 else f"{v:,.1f}"

    grid = "".join(
        f'<line x1="{padL}" y1="{Y(t):.1f}" x2="{W-padR}" y2="{Y(t):.1f}" '
        f'stroke="rgba(226,232,240,0.09)" stroke-width="1"/>'
        f'<text x="{padL-10}" y="{Y(t)+4:.1f}" text-anchor="end" '
        f'fill="rgba(226,232,240,0.5)" font-size="12">{lbl(t)}</text>'
        for t in ticks)
    path = " ".join(f"{'M' if i==0 else 'L'}{X(i):.1f},{Y(v):.1f}" for i, (_, v) in enumerate(points))
    area = (f"M{X(0):.1f},{Y(nlo):.1f} " +
            " ".join(f"L{X(i):.1f},{Y(v):.1f}" for i, (_, v) in enumerate(points)) +
            f" L{X(n-1):.1f},{Y(nlo):.1f} Z")
    # Sparse series: label every point. Dense series: label only the latest value
    # (the start date is already on the x-axis) so no label crowds the y-axis.
    show_pts = range(n) if n <= 8 else (n - 1,)
    def _lbl_pos(i):
        # Nudge endpoint labels inward so they never sit on the y-axis / right edge.
        if i == 0:
            return X(i) + 7, "start"
        if i == n - 1:
            return X(i) - 7, "end"
        return X(i), "middle"
    def _dot(i, d, v):
        circ = (f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="4" fill="{ACCENT_HI}">'
                f'<title>{fmt_date(d)}: {v:,} {unit}</title></circle>')
        if i not in show_pts:
            return circ
        lx, anc = _lbl_pos(i)
        return circ + (f'<text x="{lx:.1f}" y="{Y(v)-10:.1f}" text-anchor="{anc}" '
                       f'fill="rgba(226,232,240,0.75)" font-size="11">{v:,}</text>')
    dots = "".join(_dot(i, d, v) for i, (d, v) in enumerate(points))
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="trend over time">'
            f'{grid}'
            f'<path d="{area}" fill="{ACCENT}" opacity="0.12"/>'
            f'<path d="{path}" fill="none" stroke="{ACCENT}" stroke-width="2.5"/>{dots}'
            f'<text x="{padL}" y="{H-10}" fill="rgba(226,232,240,0.5)" font-size="12">{fmt_date(points[0][0])}</text>'
            f'<text x="{W-padR}" y="{H-10}" text-anchor="end" fill="rgba(226,232,240,0.5)" '
            f'font-size="12">{fmt_date(points[-1][0])}</text></svg>')


def retention_chart(curve):
    """curve: [[posRatio 0-1, audienceWatchRatio, relPerf], ...] -> retention-curve SVG.
    1.0 (dashed) = that moment is watched once per view; rewatching can push it higher."""
    curve = [c for c in curve if c and c[1] is not None]
    if len(curve) < 2:
        return '<div class="muted">Not enough data for a retention curve.</div>'
    W, H, padL, padR, padT, padB = 760, 170, 46, 26, 16, 28
    ymax = max(1.05, max(c[1] for c in curve))
    def X(r): return padL + (W - padL - padR) * r
    def Y(v): return H - padB - (H - padT - padB) * (v / ymax)
    ref = (f'<line x1="{padL}" y1="{Y(1.0):.1f}" x2="{W-padR}" y2="{Y(1.0):.1f}" '
           f'stroke="rgba(226,232,240,0.28)" stroke-width="1" stroke-dasharray="4 4"/>'
           f'<text x="{W-padR}" y="{Y(1.0)-4:.1f}" text-anchor="end" '
           f'fill="rgba(226,232,240,0.45)" font-size="10">once per view (1.0)</text>')
    path = " ".join(f"{'M' if i==0 else 'L'}{X(c[0]):.1f},{Y(c[1]):.1f}" for i, c in enumerate(curve))
    area = (f"M{X(curve[0][0]):.1f},{H-padB} " +
            " ".join(f"L{X(c[0]):.1f},{Y(c[1]):.1f}" for c in curve) +
            f" L{X(curve[-1][0]):.1f},{H-padB} Z")
    xl = "".join(
        f'<text x="{X(t):.1f}" y="{H-8}" text-anchor="{a}" fill="rgba(226,232,240,0.5)" '
        f'font-size="11">{int(t*100)}%</text>'
        for t, a in ((0.0, "start"), (0.5, "middle"), (1.0, "end")))
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="retention curve">'
            f'{ref}<path d="{area}" fill="{ACCENT}" opacity="0.12"/>'
            f'<path d="{path}" fill="none" stroke="{ACCENT}" stroke-width="2"/>{xl}</svg>')


def sparkline(vals, w=132, h=34):
    """Tiny trend line; the last dot is coloured by the last move."""
    if len(vals) < 2:
        return '<div class="muted">one pull so far</div>'
    lo, span, pad = min(vals), (max(vals) - min(vals)) or 1, 3
    pts = [(pad + (w - 2 * pad) * i / (len(vals) - 1), h - pad - (h - 2 * pad) * (v - lo) / span)
           for i, v in enumerate(vals)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    return (f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="trend">'
            f'<polyline points="{line}" fill="none" stroke="{ACCENT}" stroke-width="1.6"/>'
            f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="2.6" '
            f'fill="{UP if vals[-1] >= vals[-2] else DOWN}"/></svg>')


def delta(cur, prev, fmt):
    """Change since the previous pull, with an arrow so it never relies on colour alone."""
    if prev is None or cur is None:
        return ""
    d = cur - prev
    if not d:
        return '<span class="muted">no change</span>'
    return f'<span style="color:{UP if d > 0 else DOWN}">{"▲" if d > 0 else "▼"} {fmt(abs(d))}</span>'


def pulls_view(pulls, own_rows):
    """Compare every past pull: a card per metric, then a table with changes."""
    if not pulls:
        return ('<div class="hint">Nothing to compare yet. Each run of yt_analytics.py adds a '
                'row to analytics_history.csv, and this tab fills in.</div>')
    subs = {r["date"]: r["subs"] for r in own_rows}
    days = int(pulls[0]["days"])
    whole, pct = (lambda v: f"{v:,.0f}"), (lambda v: f"{v:.1f}%")
    cols = [("Subscribers", [subs.get(p["date"]) for p in pulls], whole),
            (f"Views ({days}d)", [p["views"] for p in pulls], whole),
            (f"Watch hours ({days}d)", [p["watch_hours"] for p in pulls], whole),
            ("Avg view %", [p["avg_view_pct"] for p in pulls], pct),
            ("Avg view duration", [p["avg_view_duration_s"] for p in pulls], fmt_hms),
            (f"Net subs ({days}d)", [p["subs_gained"] - p["subs_lost"] for p in pulls], whole),
            (f"Comments ({days}d)", [p["comments"] for p in pulls], whole)]
    cards = []
    for name, vals, fmt in cols:
        known = [v for v in vals if v is not None]
        if known:
            cards.append(f'<div class="kpi"><div class="kpi-lbl">{esc(name)}</div>'
                         f'<div class="kpi-val">{fmt(known[-1])}</div>{sparkline(known)}'
                         f'<div class="kpi-sub">{delta(known[-1], known[-2], fmt) if len(known) > 1 else ""}'
                         f'</div></div>')
    head = "".join(f'<th class="num">{esc(name)}</th>' for name, _, _ in cols)
    body = []
    for i in reversed(range(len(pulls))):
        cells = "".join(
            f'<td class="num">{"—" if vals[i] is None else fmt(vals[i])}<br>'
            f'<small>{delta(vals[i], vals[i - 1] if i else None, fmt)}</small></td>'
            for _, vals, fmt in cols)
        body.append(f'<tr><td>{fmt_date(pulls[i]["date"])}</td>{cells}</tr>')
    return (f'<h2>Pull by pull · {days}-day window</h2><div class="kpis">{"".join(cards)}</div>'
            + section("Every pull", f'<div class="scroll"><table><thead><tr><th>Pull</th>{head}</tr>'
                      f'</thead><tbody>{"".join(body)}</tbody></table></div>',
                      "Newest first. The small number is the change since the pull before it. "
                      "Pulls closer together than the window overlap, so they share days."))


def kpi(label, value, sub=""):
    sub_html = f'<div class="kpi-sub">{esc(sub)}</div>' if sub else ""
    return (f'<div class="kpi"><div class="kpi-val">{value}</div>'
            f'<div class="kpi-lbl">{esc(label)}</div>{sub_html}</div>')


def section(title, body, note=""):
    n = f'<div class="hint">{esc(note)}</div>' if note else ""
    return f'<h2>{esc(title)}</h2>{n}<div class="card">{body}</div>'


# --- page assembly ----------------------------------------------------------

def build_html(hist, an, com, own_id, pulls=()):
    today = datetime.date.today().isoformat()

    latest_date = max((r["date"] for r in hist), default=None)
    latest = sorted([r for r in hist if r["date"] == latest_date], key=lambda r: r["subs"], reverse=True)
    bars = [(r["title"], r["subs"], r["channel_id"] == own_id) for r in latest]
    own_series = sorted([(r["date"], r["subs"]) for r in hist if r["channel_id"] == own_id])
    latest_v = sorted([r for r in hist if r["date"] == latest_date], key=lambda r: r["views"], reverse=True)
    view_bars = [(r["title"], r["views"], r["channel_id"] == own_id) for r in latest_v]
    own_views_series = sorted([(r["date"], r["views"]) for r in hist if r["channel_id"] == own_id])

    # ---- KPI rows ----
    kpis = kpis2 = ""
    if an:
        m = an["metrics"]
        wh = m.get("estimatedMinutesWatched", 0) / 60
        kpis = "".join([
            kpi("Watch time", f"{wh:,.0f} h", f"~{wh/max(an['days'],1):.1f} h/day · {an['days']}d"),
            kpi("Avg view duration", fmt_hms(m.get("averageViewDuration", 0)), "per view"),
            kpi("Avg view %", f"{m.get('averageViewPercentage',0):.1f}%", "of runtime watched"),
            kpi("Subs gained", f"+{int(m.get('subscribersGained',0))}",
                f"{int(m.get('subscribersLost',0))} lost · net "
                f"{int(m.get('subscribersGained',0))-int(m.get('subscribersLost',0)):+d}"),
            kpi("Views", f"{int(m.get('views',0)):,}", f"{an['days']}d"),
        ])
        extras = []
        if m.get("likes") is not None:
            extras.append(kpi("Likes", f"{int(m.get('likes',0)):,}"))
        if m.get("comments") is not None:
            extras.append(kpi("Comments", f"{int(m.get('comments',0)):,}"))
        if m.get("shares") is not None:
            extras.append(kpi("Shares", f"{int(m.get('shares',0)):,}"))
        pl = an.get("playlists")
        if pl:
            extras.append(kpi("Playlist starts", f"{int(pl.get('playlistStarts',0)):,}",
                              "sessions begun in a playlist"))
            extras.append(kpi("Avg time in playlist", fmt_hms(pl.get("averageTimeInPlaylist", 0) * 60),
                              "per playlist session"))
        kpis2 = "".join(extras)

    # ---- top videos (sortable) ----
    tv = "No analytics yet."
    if an and an.get("top_videos"):
        rows = []
        for v in an["top_videos"]:
            vid, mins, views, avgpct = v[0], v[1], v[2], v[3]
            subs = v[4] if len(v) > 4 else 0
            title = v[5] if len(v) > 5 else vid
            hrs = mins / 60
            rows.append(
                f'<tr>'
                f'<td><a href="https://youtu.be/{esc(vid)}" target="_blank" rel="noopener">{esc(title)}</a></td>'
                f'<td class="num" data-v="{hrs:.3f}">{hrs:,.1f} h</td>'
                f'<td class="num" data-v="{int(views)}">{int(views):,}</td>'
                f'<td class="num" data-v="{avgpct:.3f}">{avgpct:.1f}%</td>'
                f'<td class="num" data-v="{int(subs)}">{int(subs):+d}</td>'
                f'</tr>')
        tv = (
            '<table id="topvids"><thead><tr>'
            '<th data-c="0">Video</th>'
            '<th class="num sortable" data-c="1">Watch time ▾</th>'
            '<th class="num sortable" data-c="2">Views</th>'
            '<th class="num sortable" data-c="3">Avg %</th>'
            '<th class="num sortable" data-c="4">Subs</th>'
            '</tr></thead><tbody>' + "".join(rows) + '</tbody></table>')

    # ---- discovery: traffic / search / geo / devices / daily ----
    traffic_html = search_html = geo_html = dev_html = daily_html = ""
    if an:
        ts = [(TRAFFIC_LABELS.get(t, t.title().replace("_", " ")), v)
              for t, v, *_ in an.get("traffic_sources", [])]
        if ts:
            traffic_html = section(
                "How viewers find you · traffic sources", magnitude_bars(ts),
                "Search, home and suggested views are YouTube showing you to people.")

        st = an.get("search_terms", [])
        if st:
            srows = "".join(
                f'<tr><td>{esc(term)}</td><td class="num">{v:,}</td></tr>' for term, v in st)
            search_html = section(
                "Top YouTube search terms → your videos",
                f'<table><thead><tr><th>Search term</th><th class="num">Views</th></tr></thead>'
                f'<tbody>{srows}</tbody></table>',
                "The exact queries bringing people in — mirror the winners in titles.")

        geo = [(COUNTRY.get(c, c), v) for c, v, *_ in an.get("geography", [])]
        if geo:
            geo_html = section("Where viewers are · top countries", magnitude_bars(geo))

        dev = [(DEVICE_LABELS.get(d, d.title()), v) for d, v in an.get("devices", [])]
        if dev:
            dev_html = section("Devices", magnitude_bars(dev))

        daily = an.get("daily", [])
        if len(daily) >= 2:
            pts = [(d[0], round(d[2] / 60, 1)) for d in daily]  # minutes -> hours
            daily_html = section(
                f"Daily watch-hours · {an['days']}-day window", line_chart(pts, unit="h"),
                "Day-by-day trend from this pull — spot the spikes and what published near them.")

    # ---- retention curves ----
    ret_html = ""
    if an and an.get("retention"):
        blocks = []
        for r in an["retention"]:
            rel = [c[2] for c in r["curve"] if len(c) > 2 and c[2] is not None]
            relnote = f' · vs similar videos: {sum(rel)/len(rel)*100:.0f}th percentile' if rel else ""
            blocks.append(
                f'<div style="color:var(--mut);font-size:13px;margin-bottom:6px">'
                f'{esc(r["title"][:64])}{relnote}</div>{retention_chart(r["curve"])}')
        ret_html = section(
            "Audience retention · top videos by watch time",
            '<div style="display:flex;flex-direction:column;gap:24px">' + "".join(blocks) + "</div>",
            "0% = video start, 100% = end. Higher = more of the audience still watching; a "
            "steep early drop means the intro loses people. Dashed line = watched once per view.")

    # ---- comments ----
    com_html = ""
    if com and com.get("comments"):
        rows = []
        for c in com["comments"][:30]:
            meta = f'{esc(c.get("author",""))} · {fmt_date(c.get("published",""))}'
            if c.get("likes"):
                meta += f' · ♥ {c["likes"]}'
            if c.get("reply_count"):
                meta += f' · {c["reply_count"]} repl'
            vt = esc((c.get("video_title") or "")[:56])
            rows.append(
                f'<div style="padding:12px 2px;border-bottom:1px solid rgba(226,232,240,.07)">'
                f'<div style="font-size:13px;color:var(--mut)">{meta}</div>'
                f'<div style="margin:4px 0">{esc((c.get("text") or "")[:400])}</div>'
                f'<div style="font-size:12px;color:var(--mut)">on {vt}</div></div>')
        com_html = section(
            f"Recent comments · audience voice ({len(com['comments'])})",
            "".join(rows),
            "The actual words viewers leave. Pulled fresh each refresh.")

    own_now = next((r["subs"] for r in latest if r["channel_id"] == own_id), "—")
    own_now_s = f"{own_now:,}" if isinstance(own_now, int) else own_now
    window = f' · window {fmt_date(an["start"])} → {fmt_date(an["end"])}' if an else ''

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(DASHBOARD_TITLE)}</title>
<style>
  :root{{--teal:{ACCENT};--bg:#0f172a;--card:#1e293b;--ink:#e2e8f0;--mut:#94a3b8}}
  *{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--ink);
    font-family:-apple-system,BlinkMacSystemFont,Helvetica,Arial,sans-serif;line-height:1.4}}
  .wrap{{max-width:1040px;margin:0 auto;padding:32px 22px 60px}}
  header{{display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:8px}}
  h1{{font-size:30px;margin:0;letter-spacing:.5px}} h1 span{{color:var(--teal)}}
  .date{{color:var(--mut);font-size:14px}}
  h2{{font-size:15px;text-transform:uppercase;letter-spacing:1.5px;color:var(--mut);margin:38px 0 6px;font-weight:600}}
  .hint{{color:var(--mut);font-size:13px;margin:0 0 12px;max-width:70ch}}
  .kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px}}
  .kpis+.kpis{{margin-top:14px}}
  .kpi{{background:var(--card);border:1px solid rgba(226,232,240,.08);border-radius:16px;padding:18px}}
  .kpi svg{{display:block;max-width:100%;margin-top:6px}}
  .kpi-val{{font-size:28px;font-weight:700;color:var(--teal)}}
  .kpi-lbl{{font-size:14px;margin-top:4px}} .kpi-sub{{font-size:12px;color:var(--mut);margin-top:4px}}
  .card{{background:var(--card);border:1px solid rgba(226,232,240,.08);border-radius:16px;padding:20px 22px}}
  .muted{{color:var(--mut);font-size:14px}}
  table{{width:100%;border-collapse:collapse;font-size:15px}}
  th,td{{text-align:left;padding:10px 8px;border-bottom:1px solid rgba(226,232,240,.07)}}
  th{{color:var(--mut);font-weight:600;font-size:13px}} .num{{text-align:right;font-variant-numeric:tabular-nums}}
  th.sortable{{cursor:pointer;user-select:none}} th.sortable:hover{{color:var(--ink)}}
  tbody tr:last-child td{{border-bottom:none}}
  td a{{color:var(--ink);text-decoration:none;border-bottom:1px solid rgba(226,232,240,.18)}}
  td a:hover{{color:var(--teal);border-color:var(--teal)}}
  rect,circle{{transition:opacity .12s}} rect:hover,circle:hover{{opacity:.82}}
  .scroll{{overflow-x:auto}} small{{font-size:12px}}
  nav{{display:flex;flex-wrap:wrap;gap:6px;margin:22px 0 0}}
  nav button{{background:none;color:var(--mut);border:1px solid rgba(226,232,240,.14);border-radius:999px;
    padding:7px 15px;font:inherit;font-size:14px;cursor:pointer}}
  nav button[aria-selected=true]{{background:var(--card);color:var(--ink);border-color:var(--teal)}}
  .foot{{color:var(--mut);font-size:12px;margin-top:30px}}
</style></head><body><div class="wrap">
  <header><h1>{esc(DASHBOARD_TITLE)}</h1><div class="date">generated {fmt_date(today)}</div></header>
  <div class="date">You: <b style="color:var(--ink)">{own_now_s} subscribers</b>{window}</div>

  <nav role="tablist" hidden></nav>

  <section data-tab="Overview">
  <h2>Your channel · last {an['days'] if an else 28} days</h2>
  <div class="kpis">{kpis or '<div class="kpi"><div class="kpi-lbl">Run ./refresh.sh (or --demo) to populate</div></div>'}</div>
  {f'<div class="kpis">{kpis2}</div>' if kpis2 else ''}

  {daily_html}
  </section>

  <section data-tab="Pulls">
  {pulls_view(pulls, [r for r in hist if r["channel_id"] == own_id])}
  </section>

  <section data-tab="Videos">
  <h2>Top videos by watch time</h2>
  <div class="hint">Titles resolved via the Data API. Click a numeric header to re-sort.</div>
  <div class="card">{tv}</div>

  {ret_html}
  </section>

  <section data-tab="Discovery">
  {traffic_html or '<h2>Discovery</h2><div class="hint">No data yet.</div>'}
  {search_html}
  {geo_html}
  {dev_html}
  </section>

  <section data-tab="Audience">
  {com_html or '<h2>Comments</h2><div class="hint">No comments yet.</div>'}
  </section>

  <section data-tab="Competitors">
  <h2>Subscribers over time</h2>
  <div class="card">{line_chart(own_series)}</div>

  <h2>Competitive landscape · subscribers ({fmt_date(latest_date) if latest_date else 'n/a'})</h2>
  <div class="card">{bar_chart(bars)}</div>

  <h2>Views over time</h2>
  <div class="card">{line_chart(own_views_series, unit="views")}</div>

  <h2>Competitive landscape · total views ({fmt_date(latest_date) if latest_date else 'n/a'})</h2>
  <div class="card">{bar_chart(view_bars)}</div>
  </section>

  <div class="foot">Local dashboard · built from history.csv + analytics_latest.json · nothing leaves this machine.</div>
</div>
<script>
  // Tabs. Without JavaScript every section simply stays visible.
  (function(){{
    var nav = document.querySelector('nav'), secs = document.querySelectorAll('section[data-tab]');
    function show(name){{
      secs.forEach(function(s){{ s.hidden = s.dataset.tab !== name; }});
      nav.querySelectorAll('button').forEach(function(b){{
        b.setAttribute('aria-selected', b.textContent === name); }});
    }}
    secs.forEach(function(s){{
      var b = document.createElement('button');
      b.textContent = s.dataset.tab; b.setAttribute('role', 'tab');
      b.addEventListener('click', function(){{ show(s.dataset.tab); }});
      nav.appendChild(b);
    }});
    nav.hidden = false; show('Overview');
  }})();
  // Click-to-sort the top-videos table on any numeric column.
  (function(){{
    var t = document.getElementById('topvids'); if(!t) return;
    t.querySelectorAll('th.sortable').forEach(function(th){{
      th.addEventListener('click', function(){{
        var c = +th.dataset.c, tb = t.tBodies[0];
        var rows = Array.prototype.slice.call(tb.rows);
        var asc = th.dataset.asc === '1'; th.dataset.asc = asc ? '0' : '1';
        rows.sort(function(a,b){{
          var x = +a.cells[c].dataset.v, y = +b.cells[c].dataset.v;
          return asc ? x-y : y-x;
        }});
        t.querySelectorAll('th').forEach(function(h){{
          h.textContent = h.textContent.replace(/ [▾▴]$/,'');
        }});
        th.textContent += asc ? ' ▴' : ' ▾';
        rows.forEach(function(r){{ tb.appendChild(r); }});
      }});
    }});
  }})();
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser(description="Render dashboard.html from local data.")
    ap.add_argument("--demo", action="store_true", help="render the fictional sample dataset")
    ap.add_argument("--history", default="history.csv")
    ap.add_argument("--analytics", default="analytics_latest.json")
    ap.add_argument("--comments", default="comments.json")
    ap.add_argument("--pulls", default="analytics_history.csv")
    ap.add_argument("--out", default="dashboard.html")
    args = ap.parse_args()

    if args.demo:
        base = "sample_data"
        history_path = os.path.join(base, "history.csv")
        analytics_path = os.path.join(base, "analytics_latest.json")
        comments_path = os.path.join(base, "comments.json")
        pulls_path = os.path.join(base, "analytics_history.csv")
    else:
        history_path, analytics_path, comments_path = args.history, args.analytics, args.comments
        pulls_path = args.pulls

    hist = load_history(history_path)
    an = load_json(analytics_path)
    com = load_json(comments_path)
    own_id = own_channel_id(args.demo)

    pulls = load_pulls(pulls_path, an["days"] if an else 28)

    html = build_html(hist, an, com, own_id, pulls)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(f"Wrote {args.out}" + (" (demo)" if args.demo else "")
          + f" · {len(hist)} history rows" + (", analytics ✓" if an else "")
          + (", comments ✓" if com else ""))


if __name__ == "__main__":
    main()
