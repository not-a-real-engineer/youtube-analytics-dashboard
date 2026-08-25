#!/usr/bin/env python3
"""Pull public YouTube statistics for your channel + competitors (V2).

Uses the YouTube Data API v3 (https://developers.google.com/youtube/v3) with a
simple API key. Reads channel IDs from channels.json, upserts one row per channel
per day into history.csv (idempotent — re-running the same day replaces), and
fetches recent public comments across your channel into comments.json for the
dashboard's "audience voice" section.

Standard library only. Python 3.8+.

Environment:
    YT_API_KEY   Your YouTube Data API v3 key.

Usage:
    export YT_API_KEY=...
    python3 yt_stats.py                 # uses channels.json, writes history.csv (+ comments.json)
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
import urllib.error

DATA_API = "https://www.googleapis.com/youtube/v3/channels"
COMMENTS_API = "https://www.googleapis.com/youtube/v3/commentThreads"
HISTORY_FIELDS = ["date", "channel_id", "title", "subs", "views", "videos"]


def load_config(path):
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    channels = []
    if cfg.get("self"):
        channels.append(cfg["self"])
    channels.extend(cfg.get("competitors", []))
    # de-dupe by channel_id, preserve order
    seen, out = set(), []
    for c in channels:
        cid = c["channel_id"]
        if cid not in seen:
            seen.add(cid)
            out.append(c)
    if not out:
        sys.exit("No channels found in config (need 'self' and/or 'competitors').")
    own = cfg["self"]["channel_id"] if cfg.get("self") else None
    return own, out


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
        try:
            with urllib.request.urlopen(f"{DATA_API}?{params}", timeout=30) as resp:
                payload = json.load(resp)
        except urllib.error.HTTPError as e:
            sys.exit(f"\nYouTube Data API error {e.code}:\n"
                     f"{e.read().decode('utf-8', 'replace')[:700]}\n\n"
                     f"Common fixes: enable 'YouTube Data API v3'; check YT_API_KEY is correct "
                     f"and unrestricted; ensure it has no surrounding quotes/spaces.")
        for item in payload.get("items", []):
            stats = item.get("statistics", {})
            results[item["id"]] = {
                "title": item.get("snippet", {}).get("title", item["id"]),
                "subs": int(stats.get("subscriberCount", 0)),
                "views": int(stats.get("viewCount", 0)),
                "videos": int(stats.get("videoCount", 0)),
            }
    return results


def fetch_comments(channel_id, api_key, titles_cache="video_titles.json", limit=40):
    """Recent public comments across the channel (~1 unit). Returns None on error
    (comments disabled or endpoint unavailable) so it never breaks the stats run."""
    params = urllib.parse.urlencode({
        "part": "snippet", "allThreadsRelatedToChannelId": channel_id,
        "order": "time", "maxResults": min(limit, 100),
        "textFormat": "plainText", "key": api_key,
    })
    try:
        with urllib.request.urlopen(f"{COMMENTS_API}?{params}", timeout=20) as resp:
            data = json.load(resp)
    except Exception:
        return None
    titles = {}
    if os.path.exists(titles_cache):
        try:
            titles = json.load(open(titles_cache, encoding="utf-8"))
        except Exception:
            titles = {}
    out = []
    for item in data.get("items", []):
        s = item["snippet"]["topLevelComment"]["snippet"]
        vid = s.get("videoId", "")
        out.append({
            "author": s.get("authorDisplayName", ""),
            "text": s.get("textDisplay", ""),
            "likes": int(s.get("likeCount", 0)),
            "published": (s.get("publishedAt", "") or "")[:10],
            "video_id": vid,
            "video_title": titles.get(vid, vid),
            "reply_count": int(item["snippet"].get("totalReplyCount", 0)),
        })
    return out


def upsert_history(path, date, rows):
    """Write one row per channel per day. Re-running a day replaces its rows."""
    existing = []
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as fh:
            existing = list(csv.DictReader(fh))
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
    ap.add_argument("--comments-out", default="comments.json", help="comments JSON to write")
    ap.add_argument("--no-comments", action="store_true", help="skip the comments pull")
    args = ap.parse_args()

    api_key = os.environ.get("YT_API_KEY")
    if not api_key:
        sys.exit("Set YT_API_KEY (see README). Aborting.")

    own_id, channels = load_config(args.config)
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
            "date": today, "channel_id": cid,
            "title": override_title or s["title"],
            "subs": s["subs"], "views": s["views"], "videos": s["videos"],
        })

    if not rows:
        sys.exit("No stats fetched — check YT_API_KEY and channel IDs.")

    upsert_history(args.out, today, rows)
    print(f"Wrote {len(rows)} rows to {args.out} for {today}.")

    # Recent comments (audience voice).
    if own_id and not args.no_comments:
        comments = fetch_comments(own_id, api_key)
        if comments is not None:
            with open(args.comments_out, "w", encoding="utf-8") as fh:
                json.dump({"generated": today, "comments": comments}, fh,
                          ensure_ascii=False, indent=2)
            print(f"Wrote {len(comments)} comments to {args.comments_out}.")
        else:
            print("Comments unavailable (disabled or API error) — skipped.")


if __name__ == "__main__":
    main()
