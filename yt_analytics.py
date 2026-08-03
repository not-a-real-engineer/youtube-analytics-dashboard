#!/usr/bin/env python3
"""Pull YOUR private YouTube analytics: watch time, retention, top videos.

Uses the YouTube Analytics API (https://developers.google.com/youtube/analytics)
with OAuth 2.0. The OAuth flow is hand-rolled with the standard library only —
an installed-app "loopback" flow: we spin up a throwaway localhost HTTP server,
open the consent URL in the browser, catch the redirect with the auth code,
exchange it for tokens, and cache the refresh token in token.json.

Standard library only. Python 3.8+.

Requires an OAuth Desktop client (client_secret.json) from Google Cloud, plus
the YouTube Analytics API enabled and your account added as a test user.

Usage:
    python3 yt_analytics.py                 # last 28 days -> analytics_latest.json
    python3 yt_analytics.py --days 90
"""
import argparse
import datetime as dt
import http.server
import json
import os
import secrets
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser

AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"
REPORTS_API = "https://youtubeanalytics.googleapis.com/v2/reports"
REDIRECT_HOST = "127.0.0.1"


def load_client_secret(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    node = data.get("installed") or data.get("web")
    if not node:
        sys.exit("client_secret.json missing 'installed'/'web' block.")
    return node["client_id"], node["client_secret"]


class _CodeHandler(http.server.BaseHTTPRequestHandler):
    """Catches the OAuth redirect and stashes the authorization code."""
    server_version = "yt-analytics/1.0"

    def do_GET(self):  # noqa: N802 (stdlib naming)
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        self.server.auth_code = params.get("code", [None])[0]
        self.server.auth_state = params.get("state", [None])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        ok = self.server.auth_code is not None
        msg = "Authorized. You can close this tab." if ok else "Authorization failed."
        self.wfile.write(f"<html><body><h3>{msg}</h3></body></html>".encode())

    def log_message(self, *args):  # silence request logging
        pass


def run_oauth_flow(client_id, client_secret):
    """Interactive loopback flow. Returns a token dict with a refresh_token."""
    # Bind to an ephemeral port so we can build the exact redirect_uri.
    server = http.server.HTTPServer((REDIRECT_HOST, 0), _CodeHandler)
    server.auth_code = None
    server.auth_state = None
    port = server.server_address[1]
    redirect_uri = f"http://{REDIRECT_HOST}:{port}/"
    state = secrets.token_urlsafe(16)

    auth_url = f"{AUTH_URI}?" + urllib.parse.urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "state": state,
        "access_type": "offline",
        "prompt": "consent",
    })

    print("Opening browser for Google authorization...")
    print(f"If it doesn't open, visit:\n  {auth_url}\n")
    webbrowser.open(auth_url)

    # Serve exactly one request (the redirect), then stop.
    thread = threading.Thread(target=server.handle_request)
    thread.start()
    thread.join(timeout=300)
    server.server_close()

    if not server.auth_code:
        sys.exit("Did not receive an authorization code (timed out?).")
    if server.auth_state != state:
        sys.exit("OAuth state mismatch — aborting for safety.")

    return exchange_code(client_id, client_secret, server.auth_code, redirect_uri)


def exchange_code(client_id, client_secret, code, redirect_uri):
    data = urllib.parse.urlencode({
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }).encode()
    req = urllib.request.Request(TOKEN_URI, data=data)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def refresh_access_token(client_id, client_secret, refresh_token):
    data = urllib.parse.urlencode({
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request(TOKEN_URI, data=data)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def get_access_token(client_secret_path, token_path):
    """Return a fresh access token, running the consent flow if needed."""
    client_id, client_secret = load_client_secret(client_secret_path)

    token = {}
    if os.path.exists(token_path):
        with open(token_path, encoding="utf-8") as fh:
            token = json.load(fh)

    if token.get("refresh_token"):
        refreshed = refresh_access_token(client_id, client_secret, token["refresh_token"])
        # A refresh response omits refresh_token; keep the stored one.
        refreshed.setdefault("refresh_token", token["refresh_token"])
        token = refreshed
    else:
        token = run_oauth_flow(client_id, client_secret)
        if not token.get("refresh_token"):
            sys.exit("No refresh_token returned; re-run consent with prompt=consent.")

    with open(token_path, "w", encoding="utf-8") as fh:
        json.dump(token, fh, indent=2)
    os.chmod(token_path, 0o600)
    return token["access_token"]


def api_get(url, access_token):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {access_token}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def query_summary(access_token, start, end):
    params = urllib.parse.urlencode({
        "ids": "channel==MINE",
        "startDate": start,
        "endDate": end,
        "metrics": ("views,estimatedMinutesWatched,averageViewDuration,"
                    "averageViewPercentage,subscribersGained,subscribersLost"),
    })
    data = api_get(f"{REPORTS_API}?{params}", access_token)
    cols = [h["name"] for h in data.get("columnHeaders", [])]
    row = data.get("rows", [[0] * len(cols)])[0]
    return dict(zip(cols, row))


def query_top_videos(access_token, start, end, limit=5):
    params = urllib.parse.urlencode({
        "ids": "channel==MINE",
        "startDate": start,
        "endDate": end,
        "metrics": "estimatedMinutesWatched,views,averageViewPercentage",
        "dimensions": "video",
        "sort": "-estimatedMinutesWatched",
        "maxResults": limit,
    })
    data = api_get(f"{REPORTS_API}?{params}", access_token)
    rows = []
    for r in data.get("rows", []):
        # [video_id, estimatedMinutesWatched, views, averageViewPercentage]
        rows.append([r[0], int(r[1]), int(r[2]), round(float(r[3]), 1)])
    return rows


def main():
    ap = argparse.ArgumentParser(description="Pull your private YouTube analytics.")
    ap.add_argument("--days", type=int, default=28, help="lookback window (default 28)")
    ap.add_argument("--client-secret", default="client_secret.json")
    ap.add_argument("--token", default="token.json")
    ap.add_argument("--out", default="analytics_latest.json")
    args = ap.parse_args()

    if not os.path.exists(args.client_secret):
        sys.exit(f"Missing {args.client_secret} (OAuth Desktop client). See README.")

    end = dt.date.today()
    start = end - dt.timedelta(days=args.days)

    access_token = get_access_token(args.client_secret, args.token)
    metrics = query_summary(access_token, start.isoformat(), end.isoformat())
    top_videos = query_top_videos(access_token, start.isoformat(), end.isoformat())

    out = {
        "generated": end.isoformat(),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "days": args.days,
        "metrics": {
            "views": int(metrics.get("views", 0)),
            "estimatedMinutesWatched": int(metrics.get("estimatedMinutesWatched", 0)),
            "averageViewDuration": int(metrics.get("averageViewDuration", 0)),
            "averageViewPercentage": round(float(metrics.get("averageViewPercentage", 0)), 1),
            "subscribersGained": int(metrics.get("subscribersGained", 0)),
            "subscribersLost": int(metrics.get("subscribersLost", 0)),
        },
        "top_videos": top_videos,
    }

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print(f"Wrote {args.out} ({args.days}d: {out['metrics']['views']} views).")


if __name__ == "__main__":
    main()
