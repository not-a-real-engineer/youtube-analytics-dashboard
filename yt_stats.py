#!/usr/bin/env python3
"""Pull public YouTube statistics for your channel + competitors.

Uses the YouTube Data API v3 (https://developers.google.com/youtube/v3) with a
simple API key. Reads channel IDs from channels.json and upserts one row per
channel per day into history.csv (idempotent — re-running the same day replaces).

Standard library only. Python 3.8+.

Environment:
    YT_API_KEY   Your YouTube Data API v3 key.

Usage:
    export YT_API_KEY=...
    python3 yt_stats.py                 # uses channels.json, writes history.csv
    python3 yt_stats.py --config c.json --out data.csv
"""
import argparse
import csv
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request

DATA_API = "https://www.googleapis.com/youtube/v3/channels"
HISTORY_FIELDS = ["date", "channel_id", "title", "subs", "views", "videos"]


def load_config(path):
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    channels = []
    if cfg.get("self"):
        channels.append(cfg["self"])
    channels.extend(cfg.get("competitors", []))
    if not channels:
        sys.exit("No channels found in config (need 'self' and/or 'competitors').")
    return channels


def fetch_stats(channel_ids, api_key):
    """Return {channel_id: {title, subs, views, videos}} for up to 50 ids/call."""
    results = {}
    for i in range(0, len(channel_ids), 50):
        batch = channel_ids[i:i + 50]
        params = urllib.parse.urlencode({
            "part": "snippet,statistics",
            "id": ",".join(batch),
            "key": api_key,
        })
        url = f"{DATA_API}?{params}"
        with urllib.request.urlopen(url, timeout=30) as resp:
            payload = json.load(resp)
        for item in payload.get("items", []):
            stats = item.get("statistics", {})
            results[item["id"]] = {
                "title": item.get("snippet", {}).get("title", item["id"]),
                "subs": int(stats.get("subscriberCount", 0)),
                "views": int(stats.get("viewCount", 0)),
                "videos": int(stats.get("videoCount", 0)),
            }
    return results


def upsert_history(path, date, rows):
    """Write one row per channel per day. Re-running a day replaces its rows."""
    existing = []
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as fh:
            existing = list(csv.DictReader(fh))
    # Drop any existing rows for the channels we're writing on this date.
    writing = {(date, r["channel_id"]) for r in rows}
    kept = [r for r in existing if (r["date"], r["channel_id"]) not in writing]
    merged = kept + rows
    merged.sort(key=lambda r: (r["date"], -int(r["subs"])))
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=HISTORY_FIELDS)
        writer.writeheader()
        writer.writerows(merged)


def main():
    ap = argparse.ArgumentParser(description="Pull public YouTube channel stats.")
    ap.add_argument("--config", default="channels.json", help="channels config JSON")
    ap.add_argument("--out", default="history.csv", help="history CSV to upsert into")
    args = ap.parse_args()

    api_key = os.environ.get("YT_API_KEY")
    if not api_key:
        sys.exit("Set YT_API_KEY (see README). Aborting.")

    channels = load_config(args.config)
    by_id = {c["channel_id"]: c.get("title") for c in channels}
    stats = fetch_stats(list(by_id), api_key)

    today = dt.date.today().isoformat()
    rows = []
    for cid, override_title in by_id.items():
        s = stats.get(cid)
        if not s:
            print(f"warning: no data for {cid} (bad id or key?)", file=sys.stderr)
            continue
        rows.append({
            "date": today,
            "channel_id": cid,
            "title": override_title or s["title"],
            "subs": s["subs"],
            "views": s["views"],
            "videos": s["videos"],
        })

    if not rows:
        sys.exit("No stats fetched — check YT_API_KEY and channel IDs.")

    upsert_history(args.out, today, rows)
    print(f"Wrote {len(rows)} rows to {args.out} for {today}.")


if __name__ == "__main__":
    main()
