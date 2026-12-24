#!/bin/sh
# Daily backup of the menu-mcp database (recipes, plans, votes, preferences, OAuth tokens).
# Uses SQLite's online backup, safe while the server runs. Run it from the repo directory, e.g. cron:
#   17 3 * * * cd /path/to/menu-mcp && sh deploy/backup.sh ~/backups/menu-mcp 30
# Arguments: destination directory (default ./backups), days to keep (default 30).
set -eu

DEST=${1:-./backups}
KEEP_DAYS=${2:-30}
CONTAINER=${CONTAINER:-menu-mcp}
TMP=.backup-in-progress.sqlite

mkdir -p "$DEST" && chmod 700 "$DEST"
docker exec "$CONTAINER" python -c "
import sqlite3
src = sqlite3.connect('/data/menu-mcp.sqlite')
dst = sqlite3.connect('/data/$TMP')
src.backup(dst)
dst.close()
"
# The backup holds OAuth tokens: owner-only.
install -m 600 "data/$TMP" "$DEST/menu-mcp-$(date +%F).sqlite"
rm -f "data/$TMP"
find "$DEST" -name 'menu-mcp-*.sqlite' -mtime +"$KEEP_DAYS" -delete
