#!/bin/sh
# Start the crossword app + hint helper, then open it in the browser.
# Works from any folder (also when double-clicked). Stop with Ctrl+C.
cd "$(dirname "$0")" || exit 1
URL=http://127.0.0.1:8765

# Already running? Just open the app.
if curl -s -m 2 "$URL/health" >/dev/null 2>&1; then
  xdg-open "$URL"
  exit 0
fi

# Open the browser once the helper is up; the helper itself runs in the
# foreground (exec), so Ctrl+C or closing the terminal stops it.
(sleep 1; xdg-open "$URL") &
exec python3 hint-server.py
