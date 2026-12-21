#!/usr/bin/env bash
# FORK (spec §1): back up the database and the photos. Runs every night in the backup container,
# or by hand on the server: sudo docker compose exec backup /scripts/backup.sh
#
# Each backup is a folder named by its UTC time: db.dump, uploads/, private/ and a manifest.
# Photos that did not change are hard links to the previous backup, so a backup costs only the
# new photos. The newest BACKUP_KEEP backups are kept. Restore: scripts/restore.sh.
set -euo pipefail

BACKUP_DIR=${BACKUP_DIR:-/backup}
DATA_DIR=${DATA_DIR:-/data}
KEEP=${BACKUP_KEEP:-14}
NAME='20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9][0-9][0-9][0-9][0-9]Z'

log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) backup: $*"; }
fail() { log "FAILED: $*"; exit 1; }
sql() { psql -X -v ON_ERROR_STOP=1 -Atqc "$1"; }
backups() { find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name "$NAME" | sort; }

[[ "$KEEP" =~ ^[1-9][0-9]*$ ]] || fail "BACKUP_KEEP must be a whole number from 1"
[ -d "$BACKUP_DIR" ] && [ -w "$BACKUP_DIR" ] || fail "$BACKUP_DIR is missing or not writable"

stamp=$(date -u +%Y-%m-%dT%H%M%SZ)
work="$BACKUP_DIR/.partial-$stamp"
# Only a backup that finished gets its real name, so a half one is never restored or kept.
find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name ".partial-$NAME" -exec rm -rf {} +
mkdir "$work"
previous=$(backups | tail -n 1)

log "database"
pg_dump --format=custom --file="$work/db.dump"
pg_restore --list "$work/db.dump" > /dev/null || fail "the dump cannot be read"

for dir in uploads private; do
  [ -d "$DATA_DIR/$dir" ] || continue
  log "$dir"
  link=()
  [ -n "$previous" ] && [ -d "$previous/$dir" ] && link=(--link-dest="$previous/$dir")
  rsync -a --delete ${link[@]+"${link[@]}"} "$DATA_DIR/$dir/" "$work/$dir/"
done

{
  echo "created=$stamp"
  echo "alembic=$(sql 'select version_num from alembic_version' 2>/dev/null || echo none)"
  for table in users clothing_items item_images outfits wash_history store_checks; do
    echo "rows.$table=$(sql "select count(*) from $table" 2>/dev/null || echo none)"
  done
  for dir in uploads private; do
    echo "files.$dir=$(find "$work/$dir" -type f 2>/dev/null | wc -l | tr -d ' ')"
  done
} > "$work/manifest"

mv "$work" "$BACKUP_DIR/$stamp"
log "done: $BACKUP_DIR/$stamp ($(du -sh "$BACKUP_DIR/$stamp/db.dump" | cut -f1) database)"

count=$(backups | wc -l | tr -d ' ')
if [ "$count" -gt "$KEEP" ]; then
  backups | head -n "$((count - KEEP))" | while read -r old; do
    log "removing the old backup $old"
    rm -rf "$old"
  done
fi
