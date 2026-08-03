#!/usr/bin/env bash
# One command: pull public stats -> pull your analytics -> rebuild -> open.
# Requires: YT_API_KEY in the environment, channels.json, client_secret.json.
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"

echo "==> Public stats (Data API)"
"$PY" yt_stats.py

echo "==> Your analytics (Analytics API, OAuth)"
if [ -f client_secret.json ]; then
  "$PY" yt_analytics.py
else
  echo "    (skipping: no client_secret.json — public stats only)"
fi

echo "==> Building dashboard"
"$PY" build_dashboard.py

# Open in the default browser (macOS: open, Linux: xdg-open).
if command -v open >/dev/null 2>&1; then
  open dashboard.html
elif command -v xdg-open >/dev/null 2>&1; then
  xdg-open dashboard.html
fi
echo "Done."
