#!/usr/bin/env python3
"""Pull YOUR private YouTube analytics: watch time, retention, discovery (V2).

Uses the YouTube Analytics API (https://developers.google.com/youtube/analytics)
with OAuth 2.0. The OAuth flow is hand-rolled with the standard library only — an
installed-app "loopback" flow: a throwaway localhost HTTP server on an ephemeral
port catches the redirect (with a CSRF state check), exchanges the code, and caches
the refresh token in token.json.

Pulls the owner-only metrics the public Data API can't return, and enriches them:
  • core totals: views, watch time, avg view duration/%, subs gained/lost, likes/shares/comments
  • top videos by watch time — with subs-gained per video AND real titles (Data API key,
    cached in video_titles.json)
  • traffic sources, top YouTube search terms, geography, device types
  • a real daily watch-time / views series (a trend, not snapshot-to-snapshot)
  • playlist performance and audience-retention curves for the top videos
Optional extras fail soft — one unsupported dimension never aborts the run.

Standard library only. Python 3.8+.

Usage:
    python3 yt_analytics.py                 # last 28 days -> analytics_latest.json
    python3 yt_analytics.py --days 90
Title resolution also uses YT_API_KEY from the environment when present.
"""
import argparse
import csv
import datetime as dt
import glob
import http.server
import json
import os
import secrets
import sys
import threading
import urllib.parse
import urllib.request
import urllib.error
import webbrowser

AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"
REPORTS = "https://youtubeanalytics.googleapis.com/v2/reports"
DATA_VIDEOS = "https://www.googleapis.com/youtube/v3/videos"
REDIRECT_HOST = "127.0.0.1"


# --- OAuth (loopback, stdlib) ----------------------------------------------

def load_client_secret(path_glob="client_secret*.json"):
    files = glob.glob(path_glob)
    if not files:
        sys.exit("Missing client_secret*.json (OAuth Desktop client). See README.")
    with open(files[0], encoding="utf-8") as fh:
        data = json.load(fh)
    node = data.get("installed") or data.get("web")
    if not node:
        sys.exit("client_secret.json missing 'installed'/'web' block.")
    return node["client_id"], node["client_secret"]


class _CodeHandler(http.server.BaseHTTPRequestHandler):
    """Catches the OAuth redirect and stashes the authorization code."""
    def do_GET(self):  # noqa: N802
        params = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        self.server.auth_code = params.get("code", [None])[0]
        self.server.auth_state = params.get("state", [None])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        ok = self.server.auth_code is not None
        msg = "Authorized. You can close this tab." if ok else "Authorization failed."
        self.wfile.write(f"<html><body><h3>{msg}</h3></body></html>".encode())

    def log_message(self, *args):
        pass


def run_oauth_flow(client_id, client_secret):
    server = http.server.HTTPServer((REDIRECT_HOST, 0), _CodeHandler)
    server.auth_code = server.auth_state = None
    port = server.server_address[1]
    redirect_uri = f"http://{REDIRECT_HOST}:{port}/"
    state = secrets.token_urlsafe(16)
    auth_url = f"{AUTH_URI}?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code",
        "scope": SCOPE, "state": state, "access_type": "offline", "prompt": "consent",
    })
    print("Opening browser for Google authorization...")
    print(f"If it doesn't open, visit:\n  {auth_url}\n")
    webbrowser.open(auth_url)
    thread = threading.Thread(target=server.handle_request)
    thread.start()
    thread.join(timeout=300)
    server.server_close()
    if not server.auth_code:
        sys.exit("Did not receive an authorization code (timed out?).")
    if server.auth_state != state:
        sys.exit("OAuth state mismatch — aborting for safety.")
    return _token_request({
        "code": server.auth_code, "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": redirect_uri, "grant_type": "authorization_code",
    })


def _token_request(params):
    req = urllib.request.Request(TOKEN_URI, data=urllib.parse.urlencode(params).encode())
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def get_access_token(token_path="token.json"):
    client_id, client_secret = load_client_secret()
    token = {}
    if os.path.exists(token_path):
        with open(token_path, encoding="utf-8") as fh:
            token = json.load(fh)
    if token.get("refresh_token"):
        try:
            refreshed = _token_request({
                "client_id": client_id, "client_secret": client_secret,
                "refresh_token": token["refresh_token"], "grant_type": "refresh_token",
            })
            refreshed.setdefault("refresh_token", token["refresh_token"])
            token = refreshed
        except urllib.error.HTTPError:
            # Refresh token expired/revoked (often: consent screen still in "Testing",
            # which Google expires after 7 days). Drop it and re-consent in the browser.
            print("Saved authorization expired — re-authorizing in the browser…")
            try:
                os.remove(token_path)
            except OSError:
                pass
            token = run_oauth_flow(client_id, client_secret)
    else:
        token = run_oauth_flow(client_id, client_secret)
        if not token.get("refresh_token"):
            sys.exit("No refresh_token returned; re-run consent with prompt=consent.")
    with open(token_path, "w", encoding="utf-8") as fh:
        json.dump(token, fh, indent=2)
    os.chmod(token_path, 0o600)
    return token["access_token"]


# --- Analytics reports ------------------------------------------------------

def report(token, **params):
    """Fatal on error — used for the core call so a broken token is obvious."""
    params["ids"] = "channel==MINE"
    req = urllib.request.Request(f"{REPORTS}?{urllib.parse.urlencode(params)}",
                                 headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        sys.exit(f"\nYouTube Analytics API error {e.code}:\n"
                 f"{e.read().decode('utf-8', 'replace')[:700]}\n\n"
                 f"Check 'YouTube Analytics API' is enabled and you authorized the "
                 f"channel-owner account. If the token is stale, delete token.json and re-run.")


def report_soft(token, **params):
    """Never aborts — returns rows list (possibly empty) for optional extra reports."""
    params["ids"] = "channel==MINE"
    req = urllib.request.Request(f"{REPORTS}?{urllib.parse.urlencode(params)}",
                                 headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp).get("rows", []) or []
    except Exception:
        return []


def resolve_titles(ids, cache_path="video_titles.json"):
    """id -> title via the Data API key, cached so it also works offline afterwards."""
    cache = json.load(open(cache_path, encoding="utf-8")) if os.path.exists(cache_path) else {}
    key = os.environ.get("YT_API_KEY", "").strip()
    missing = [v for v in ids if v not in cache]
    if missing and key:
        for i in range(0, len(missing), 50):
            batch = missing[i:i + 50]
            q = urllib.parse.urlencode({"part": "snippet", "id": ",".join(batch), "key": key})
            try:
                with urllib.request.urlopen(f"{DATA_VIDEOS}?{q}", timeout=20) as r:
                    for item in json.load(r).get("items", []):
                        cache[item["id"]] = item["snippet"]["title"]
            except Exception:
                break
        try:
            json.dump(cache, open(cache_path, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
        except Exception:
            pass
    return cache


def main():
    ap = argparse.ArgumentParser(description="Pull your private YouTube analytics.")
    ap.add_argument("--days", type=int, default=28, help="lookback window (default 28)")
    ap.add_argument("--token", default="token.json")
    ap.add_argument("--out", default="analytics_latest.json")
    args = ap.parse_args()

    end = dt.date.today() - dt.timedelta(days=2)   # analytics lag ~2 days
    start = end - dt.timedelta(days=args.days - 1)  # both ends are counted
    s, e = start.isoformat(), end.isoformat()

    token = get_access_token(args.token)

    core = report(token, startDate=s, endDate=e,
                  metrics="views,estimatedMinutesWatched,averageViewDuration,"
                          "averageViewPercentage,subscribersGained,subscribersLost,"
                          "likes,shares,comments")
    cols = core.get("columnHeaders", [])
    vals = (core.get("rows") or [[0] * len(cols)])[0]
    m = {c["name"]: v for c, v in zip(cols, vals)}

    top = report_soft(token, startDate=s, endDate=e,
                      metrics="estimatedMinutesWatched,views,averageViewPercentage,subscribersGained",
                      dimensions="video", sort="-estimatedMinutesWatched", maxResults=15)
    daily = report_soft(token, startDate=s, endDate=e,
                        metrics="views,estimatedMinutesWatched", dimensions="day", sort="day")
    traffic = report_soft(token, startDate=s, endDate=e,
                          metrics="views,estimatedMinutesWatched",
                          dimensions="insightTrafficSourceType", sort="-views")
    search = report_soft(token, startDate=s, endDate=e, metrics="views",
                         dimensions="insightTrafficSourceDetail",
                         filters="insightTrafficSourceType==YT_SEARCH",
                         sort="-views", maxResults=15)
    geo = report_soft(token, startDate=s, endDate=e,
                      metrics="views,estimatedMinutesWatched",
                      dimensions="country", sort="-views", maxResults=10)
    dev = report_soft(token, startDate=s, endDate=e, metrics="views",
                      dimensions="deviceType", sort="-views")
    pl = report_soft(token, startDate=s, endDate=e,
                     metrics="playlistStarts,viewsPerPlaylistStart,averageTimeInPlaylist")

    titles = resolve_titles([r[0] for r in top])
    top_videos = [[r[0], r[1], r[2], r[3], (r[4] if len(r) > 4 else 0),
                   titles.get(r[0], r[0])] for r in top]

    # Retention curves for the top 3 videos by watch time.
    retention = []
    for r in top[:3]:
        vid = r[0]
        curve = report_soft(token, startDate=s, endDate=e,
                            metrics="audienceWatchRatio,relativeRetentionPerformance",
                            dimensions="elapsedVideoTimeRatio",
                            filters=f"video=={vid}", sort="elapsedVideoTimeRatio", maxResults=100)
        if curve:
            retention.append({
                "video_id": vid, "title": titles.get(vid, vid),
                "curve": [[round(c[0], 4), round(c[1], 4),
                           round(c[2], 4) if len(c) > 2 else None] for c in curve],
            })

    playlists = None
    if pl and pl[0]:
        playlists = {"playlistStarts": pl[0][0], "viewsPerPlaylistStart": pl[0][1],
                     "averageTimeInPlaylist": pl[0][2]}

    snap = {
        "generated": dt.date.today().isoformat(),
        "start": s, "end": e, "days": args.days,
        "metrics": {k: m.get(k, 0) for k in
                    ("views", "estimatedMinutesWatched", "averageViewDuration",
                     "averageViewPercentage", "subscribersGained", "subscribersLost",
                     "likes", "shares", "comments")},
        "top_videos": top_videos,
        "daily": [[r[0], int(r[1]), r[2]] for r in daily],
        "traffic_sources": [[r[0], int(r[1]), r[2]] for r in traffic],
        "search_terms": [[r[0], int(r[1])] for r in search],
        "geography": [[r[0], int(r[1]), r[2]] for r in geo],
        "devices": [[r[0], int(r[1])] for r in dev],
        "playlists": playlists,
        "retention": retention,
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(snap, fh, indent=2)

    # Append a compact daily row to analytics_history.csv (upsert by date+days).
    ah = "analytics_history.csv"
    header = ["date", "days", "views", "watch_hours", "avg_view_duration_s",
              "avg_view_pct", "subs_gained", "subs_lost", "likes", "shares", "comments"]
    today = snap["generated"]
    kept = []
    if os.path.exists(ah):
        with open(ah, encoding="utf-8") as fh:
            r = csv.reader(fh)
            next(r, None)
            kept = [row for row in r if row and not (row[0] == today and row[1] == str(args.days))]
    with open(ah, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(kept)
        w.writerow([today, args.days, int(m.get("views", 0)),
                    round(m.get("estimatedMinutesWatched", 0) / 60, 1),
                    int(m.get("averageViewDuration", 0)), round(m.get("averageViewPercentage", 0), 2),
                    int(m.get("subscribersGained", 0)), int(m.get("subscribersLost", 0)),
                    int(m.get("likes", 0)), int(m.get("shares", 0)), int(m.get("comments", 0))])

    print(f"Wrote {args.out} ({args.days}d: {int(m.get('views',0)):,} views) "
          f"+ appended {ah}.")


if __name__ == "__main__":
    main()
