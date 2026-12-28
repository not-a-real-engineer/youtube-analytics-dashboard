# youtube-analytics-dashboard

A free, dependency-free, self-owned YouTube analytics tool with a local dashboard. Track any
channel's **public** stats + your **own private** analytics — watch time, retention curves,
traffic sources, search terms, geography, devices, top videos, and audience comments —
straight from the official Google APIs. No SaaS, no subscription, nothing leaves your machine.

**Standard library only. No `pip install`. Python 3.8+.**

![Demo dashboard, Overview tab](docs/demo.png)

<p align="center">
  <img src="docs/demo-pulls.png" width="32%" alt="Pulls tab: each past pull compared with the one before">
  <img src="docs/demo-videos.png" width="32%" alt="Videos tab: top videos and retention curves">
  <img src="docs/demo-competitive.png" width="32%" alt="Competitors tab: trends and channel ranking">
</p>

> All screenshots are the built-in **demo** render (`build_dashboard.py --demo`) using a
> fictional dataset — no real channel data.

## Features

- **Public stats** for your channel and any competitors (subscribers, views, video count),
  with subscriber/view **trend lines** and a **competitive-landscape** ranking.
- **Your private analytics** via the YouTube Analytics API:
  - watch time, average view duration, retention %, subscriber gains/losses, likes/shares/comments
  - **top videos** by watch time (sortable table, real titles, subs gained per video)
  - **audience-retention curves** for your top videos (with vs-peers percentile)
  - **discovery**: traffic sources, top YouTube search terms, geography, device types
  - a real **daily watch-hours** trend, plus playlist performance
- **Pull-by-pull comparison** — every past pull side by side, with what went up or down since the
  one before.
- **Audience comments** — the actual words viewers leave, pulled fresh each refresh.
- **Local history** — one idempotent row per channel per day, in a plain CSV.
- **Self-contained dashboard** — a single static `dashboard.html` (inline CSS + a tiny script
  for tabs and sorting), no external assets, no runtime dependencies.
- **Zero-terminal mode** — `serve.py` opens a local control page: paste your API key once, click
  Refresh, watch the dashboard rebuild.
- **Private by design** — every secret and all generated data is gitignored; no telemetry.

## Setup

1. Create a project in the [Google Cloud Console](https://console.cloud.google.com/).
2. Enable **YouTube Data API v3** and **YouTube Analytics API**.
3. Create an **API key** (for public stats) and an **OAuth client ID → Desktop app** (for your
   private analytics). Download the OAuth client as `client_secret.json` into this folder.
4. On the OAuth **consent screen**, add your own Google account as a **test user**.

While the consent screen is in **Testing**, Google expires the saved authorization after 7 days.
The next pull then opens the consent page in your browser again; approve it and the pull continues.
Google's documented way around this is to publish the app; that has not been tested with this tool.

## Usage

```bash
export YT_API_KEY="your-data-api-key"
cp channels.example.json channels.json   # then edit in your channel IDs
./refresh.sh                             # pull → rebuild → open dashboard.html
```

Or run the zero-terminal control page (paste the key in the browser, no shell env needed):

```bash
python3 serve.py                         # opens http://localhost:8765
```

Run the pieces individually if you prefer:

```bash
python3 yt_stats.py          # public stats  -> history.csv (+ comments.json)
python3 yt_analytics.py      # your analytics -> analytics_latest.json (opens browser once)
python3 build_dashboard.py   # renders        -> dashboard.html
```

**Demo (no API keys needed):**

```bash
python3 build_dashboard.py --demo   # renders dashboard.html from sample_data/
```

## How it works

- **Loopback OAuth 2.0, hand-rolled.** `yt_analytics.py` runs the installed-app flow with only
  the standard library: it binds a throwaway `http.server` on `127.0.0.1:<random port>`, opens
  Google's consent URL in your browser, catches the redirect (with a CSRF `state` check),
  exchanges the code for tokens, and caches the **refresh token** in `token.json` (chmod 600).
  Subsequent runs silently refresh — no browser needed.
- **Two APIs, one dashboard.** The **Data API v3** returns public channel statistics and recent
  comments for any channel ID (just an API key). The **Analytics API** returns *your* private
  metrics for `channel==MINE` (OAuth): watch time, retention curves, traffic sources, search
  terms, geography, devices, daily series. The dashboard merges both.
- **Fail-soft enrichment.** The core totals call is fatal-on-error so a broken token is obvious;
  every optional report (retention, geography, …) fails soft, so one unsupported dimension never
  aborts the run.
- **Free quota.** The Data API grants **10,000 units/day** free; a `channels.list` call costs a
  single unit, so tracking dozens of channels daily costs almost nothing.
- **Idempotent local history.** `yt_stats.py` upserts by `(date, channel_id)` — re-running on the
  same day replaces that day's rows instead of appending duplicates, so `history.csv` stays clean.
- **Charts from scratch.** Every chart is inline SVG generated in Python — magnitude bars, a
  labelled line chart with "nice" axis ticks, and retention curves — no charting library. Series
  identity never rides on colour alone; value labels are direct and hover tooltips are native SVG.
- **Static output.** `build_dashboard.py` emits one HTML file with inline CSS and a tiny inline
  script — open it directly, commit nothing, share only a screenshot.

- **Local page, local only.** `serve.py` listens on localhost and refuses requests that come from
  other websites.

## Configuration

The dashboard title and accent colour are constants at the top of `build_dashboard.py`
(`DASHBOARD_TITLE`, `ACCENT`). Channel IDs live in `channels.json` (gitignored); copy
`channels.example.json` and fill in your own.

## Privacy

Everything runs locally. `.gitignore` excludes every secret and all generated data —
`token.json`, `client_secret*.json`, `channels.json`, `.yt_api_key`, `.env`, `*.key`,
`history.csv`, `analytics_latest.json`, `analytics_history.csv`, `comments.json`,
`video_titles.json`, and `dashboard.html`. Only source code, the example config, the fictional
`sample_data/`, and docs are ever committed. There is no telemetry and no third-party service —
your data never leaves your machine.

## License

[MIT](LICENSE).
