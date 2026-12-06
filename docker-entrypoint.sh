#!/bin/sh
# Start with the example scores the first time the library is empty.
set -e
mkdir -p "$SHEETRUNNER_LIBRARY"
if [ -z "$(ls -A "$SHEETRUNNER_LIBRARY")" ]; then
  cp /app/examples/*.pdf "$SHEETRUNNER_LIBRARY"/
fi
cd /app/server
exec env/bin/python -m uvicorn main:app --host "$HOST" --port "$PORT"
