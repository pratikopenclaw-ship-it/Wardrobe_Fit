#!/usr/bin/env bash
# FORK (spec §1): check or restore a backup made by scripts/backup.sh. Runs in the backup
# container: sudo docker compose exec backup /scripts/restore.sh check
#
#   restore.sh list                  the backups, newest last
#   restore.sh check [BACKUP]        restore into a scratch database and compare it with the
#                                    backup's manifest and photos. Changes nothing.
#   restore.sh replace BACKUP --yes  make BACKUP the live data. Stop backend, worker and
#                                    image-worker first. The current database is kept, renamed
#                                    to <name>_before_<time>, and no photo is deleted.
set -euo pipefail

BACKUP_DIR=${BACKUP_DIR:-/backup}
DATA_DIR=${DATA_DIR:-/data}
DB=${PGDATABASE:-wardrobe}
NAME='20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9][0-9][0-9][0-9][0-9]Z'
SCRATCH="${DB}_restore_check"

log() { echo "restore: $*"; }
fail() { log "FAILED: $*"; exit 1; }
sql() { psql -X -v ON_ERROR_STOP=1 -Atq "$@"; }
backups() { find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name "$NAME" | sort; }
manifest() { sed -n "s/^$1=//p" "$backup/manifest"; }

pick() {
  if [ -n "${1:-}" ]; then
    backup="$BACKUP_DIR/$(basename "$1")"
    [ -d "$backup" ] || fail "no backup $1 (see: restore.sh list)"
  else
    backup=$(backups | tail -n 1)
    [ -n "$backup" ] || fail "no backup in $BACKUP_DIR"
  fi
  [ -f "$backup/db.dump" ] && [ -f "$backup/manifest" ] || fail "$backup is incomplete"
}

# Restores the dump into a new database and compares it with the manifest.
load() {
  local target=$1
  dropdb --if-exists --maintenance-db=postgres "$target"
  createdb --maintenance-db=postgres "$target"
  pg_restore --no-owner --exit-on-error --dbname="$target" "$backup/db.dump" \
    || fail "the database could not be restored"
  local problems=0 expected found
  expected=$(manifest alembic)
  found=$(sql -d "$target" -c 'select version_num from alembic_version' 2>/dev/null || echo none)
  [ "$expected" = "$found" ] || { log "schema $found, the backup says $expected"; problems=1; }
  for table in users clothing_items item_images outfits wash_history store_checks; do
    expected=$(manifest "rows.$table")
    found=$(sql -d "$target" -c "select count(*) from $table" 2>/dev/null || echo none)
    if [ "$expected" != "$found" ]; then log "$table: $found rows, the backup says $expected"; problems=1; fi
  done
  return $problems
}

# Every photo the database names must be in the backup. One that the live folder lacks as well
# was already missing before the backup, so it is only reported.
photos() {
  local target=$1 missing=0 lost=0 path
  while IFS= read -r path; do
    [ -n "$path" ] || continue
    [ -f "$backup/uploads/$path" ] && continue
    if [ -f "$DATA_DIR/uploads/$path" ]; then
      lost=$((lost + 1)); [ "$lost" -le 5 ] && log "not in the backup: $path"
    else
      missing=$((missing + 1))
    fi
  done < <(sql -d "$target" -c "
    select unnest(array[image_path, thumbnail_path, medium_path, original_image_path])
      from clothing_items
    union
    select unnest(array[image_path, thumbnail_path, medium_path]) from item_images")
  [ "$missing" -eq 0 ] || log "$missing photos are missing in the live folder too (not a backup problem)"
  for dir in uploads private; do
    local expected found
    expected=$(manifest "files.$dir")
    found=$(find "$backup/$dir" -type f 2>/dev/null | wc -l | tr -d ' ')
    [ "$expected" = "$found" ] || { log "$dir: $found files, the backup says $expected"; lost=$((lost + 1)); }
  done
  [ "$lost" -eq 0 ]
}

case "${1:-}" in
  list)
    backups | while read -r b; do echo "$(basename "$b")  $(du -sh "$b" | cut -f1)"; done
    ;;
  check)
    pick "${2:-}"
    log "checking $(basename "$backup")"
    trap 'dropdb --if-exists --maintenance-db=postgres "$SCRATCH"' EXIT
    ok=1
    load "$SCRATCH" || ok=0
    photos "$SCRATCH" || ok=0
    result=$([ "$ok" = 1 ] && echo passed || echo failed)
    echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $result" >> "$backup/restore-check"
    [ "$ok" = 1 ] || fail "$(basename "$backup") did not pass the check"
    log "passed: $(manifest rows.clothing_items) items, $(manifest rows.outfits) outfits, $(manifest files.uploads) photo files"
    ;;
  replace)
    [ -n "${2:-}" ] || fail "say which backup (see: restore.sh list)"
    pick "$2"
    [ "${3:-}" = "--yes" ] || fail "this replaces the live data with $(basename "$backup"). Add --yes to go on"
    others=$(sql -d postgres -c "select count(*) from pg_stat_activity where datname = '$DB' and pid <> pg_backend_pid()")
    [ "$others" = 0 ] || fail "$others connections to $DB. Stop backend, worker and image-worker first"
    new="${DB}_restore_new"
    load "$new" || fail "$(basename "$backup") does not match its manifest, nothing was changed"
    kept="${DB}_before_$(date -u +%Y%m%d%H%M%S)"
    if [ "$(sql -d postgres -c "select count(*) from pg_database where datname = '$DB'")" = 1 ]; then
      sql -d postgres -c "alter database \"$DB\" rename to \"$kept\""
      log "the old database is kept as $kept"
    fi
    sql -d postgres -c "alter database \"$new\" rename to \"$DB\""
    for dir in uploads private; do
      [ -d "$backup/$dir" ] || continue
      mkdir -p "$DATA_DIR/$dir"
      rsync -a "$backup/$dir/" "$DATA_DIR/$dir/"
    done
    log "done. Start the stack again, then run: alembic upgrade head"
    ;;
  *)
    sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
    exit 2
    ;;
esac
