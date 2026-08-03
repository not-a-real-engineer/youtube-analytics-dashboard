# youtube-analytics-dashboard

A free, dependency-free, self-owned YouTube analytics tool with a local dashboard. Track any
channel's **public** stats + your **own private** analytics (watch time, retention, top videos)
straight from the official Google APIs — no SaaS, no subscription, nothing leaves your machine.

**~500 lines of Python. Standard library only. No `pip install`.**

![Demo dashboard](docs/demo.png)

> The screenshot above is the built-in **demo** render (`build_dashboard.py --demo`) using a
> fictional dataset — no real channel data.

## Features

- **Public stats** for your channel and any competitors (subscribers, views, video count) via
  the YouTube Data API v3.
- **Your private analytics** — views, watch time, average view duration, retention %, subscriber
  gains/losses, and top videos by watch time — via the YouTube Analytics API.
- **Local history** — one idempotent row per channel per day, upserted into a plain CSV.
- **Self-contained dashboard** — a single static `dashboard.html` with inline CSS, no JS deps.
- **Zero dependencies** — Python 3.8+ standard library only.
- **Private by design** — all secrets and data are gitignored; no telemetry; runs offline
  except for the API calls you make.

## Setup

1. Create a project in the [Google Cloud Console](https://console.cloud.google.com/).
2. Enable **YouTube Data API v3** and **YouTube Analytics API**.
3. Create an **API key** (for public stats) and an **OAuth client ID → Desktop app** (for your
   private analytics). Download the OAuth client as `client_secret.json` into this folder.
4. On the OAuth **consent screen**, add your own Google account as a **test user**.

## Usage

```bash
export YT_API_KEY="your-data-api-key"
cp channels.example.json channels.json   # then edit in your channel IDs
./refresh.sh                             # pull → rebuild → open dashboard.html
```

Run pieces individually if you prefer:

```bash
python3 yt_stats.py          # public stats  -> history.csv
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
- **Two APIs, one dashboard.** The **Data API v3** returns public channel statistics for any
  channel ID (no user consent required — just an API key). The **Analytics API** returns *your*
  private metrics for `channel==MINE` (OAuth required). The dashboard merges both.
- **Free quota.** The Data API grants **10,000 units/day** free; a `channels.list` call costs a
  single unit, so tracking dozens of channels daily costs almost nothing.
- **Idempotent local history.** `yt_stats.py` upserts by `(date, channel_id)` — re-running on the
  same day replaces that day's rows instead of appending duplicates, so `history.csv` stays clean.
- **Static output.** `build_dashboard.py` emits one HTML file with inline CSS and no JavaScript
  dependencies — open it directly, commit nothing, share only a screenshot.

## Privacy

Everything runs locally. `.gitignore` excludes every secret and all generated data —
`token.json`, `client_secret*.json`, `channels.json`, `.env`, `*.key`, `history.csv`,
`analytics_latest.json`, `analytics_history.csv`, and `dashboard.html`. Only source code, the
example config, the fictional `sample_data/`, and docs are ever committed. There is no telemetry
and no third-party service — your data never leaves your machine.

## License

[MIT](LICENSE).
