#!/bin/sh
# Start the crossword app + hint helper, then open it in the browser.
# Works from any folder (also when double-clicked). Stop with Ctrl+C.
#   ./startHint.sh               start the helper and open the app
#   ./startHint.sh --no-browser  start the helper only
cd "$(dirname "$0")" || exit 1
URL=http://127.0.0.1:8765

BROWSER=1
case "$1" in
  '') ;;
  --no-browser) BROWSER=0 ;;
  *) echo "usage: $0 [--no-browser]" >&2; exit 2 ;;
esac

# Already running? Just open the app.
if curl -s -m 2 "$URL/health" >/dev/null 2>&1; then
  if [ "$BROWSER" = 1 ]; then
    xdg-open "$URL"
  else
    echo "The hint helper is already running at $URL"
  fi
  exit 0
fi

# Open the browser once the helper is up; the helper itself runs in the
# foreground (exec), so Ctrl+C or closing the terminal stops it.
if [ "$BROWSER" = 1 ]; then
  (sleep 1; xdg-open "$URL") &
fi
exec python3 hint-server.py
