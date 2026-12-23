#!/usr/bin/env bash
# Deploy the pushed commit to the home server. Run on the Mac, from anywhere in the repo.
# Asks once for the server's sudo password. First-time setup: docs/OPS.md.
set -euo pipefail

SERVER_USER="${SERVER_USER:-media}"
SERVER_HOST="${SERVER_HOST:-container-node-1.tailffeb2f.ts.net}"
# Production runs main. The test bed (Wardrobe_Fit, branch dev) is deployed by hand on the server.
APP_DIR="${APP_DIR:-/mnt/ssd1/appdata/wardrobe}"

die() { echo "deploy: $*" >&2; exit 1; }

cd "$(git rev-parse --show-toplevel)"

[ -z "$(git status --porcelain)" ] || die "uncommitted changes, commit or stash them first"
branch="$(git rev-parse --abbrev-ref HEAD)"
[ "$branch" = "main" ] || die "on branch '$branch', deploys run from main"
git fetch --quiet origin main
commit="$(git rev-parse HEAD)"
[ "$commit" = "$(git rev-parse origin/main)" ] || die "main and origin/main differ, push or pull first"

# Runs as root on the server. $1 = app dir, $2 = commit to deploy.
IFS= read -r -d "" remote_script <<'REMOTE' || true
set -euo pipefail
app_dir="$1"; commit="$2"
marker="# Managed by scripts/deploy.sh."
die() { echo "deploy (server): $*" >&2; exit 1; }

cd "$app_dir"
[ -f .env ] || die "$app_dir/.env is missing, see 'New folder' in docs/OPS.md"
if grep -q CHANGE_ME .env; then die ".env still has CHANGE_ME values"; fi
for f in compose.yaml compose.yml docker-compose.yaml docker-compose.yml; do
  [ -e "$f" ] || continue
  head -n 1 "$f" | grep -qF "$marker" ||
    die "$f was not written by deploy.sh, see 'New folder' in docs/OPS.md"
done

echo "==> Updating source"
git -C src pull --ff-only
[ "$(git -C src rev-parse HEAD)" = "$commit" ] || die "server source is not at $commit"

# Validated and built before anything running is touched.
new=src/deploy/docker-compose.build.yml
docker compose --project-directory "$app_dir" -f "$new" config --quiet
echo "==> Building images"
docker compose --project-directory "$app_dir" -f "$new" build

cp "$new" compose.yml
echo "==> Starting containers"
docker compose up -d
echo "==> Applying migrations"
docker compose exec -T backend alembic upgrade head
# nginx caches the backend's IP at startup, so a recreated backend would return 502.
echo "==> Restarting nginx"
docker compose restart nginx

echo "==> Waiting for the app"
for _ in $(seq 1 30); do
  if docker compose exec -T nginx wget -q -O /dev/null http://127.0.0.1/health; then
    docker compose ps
    echo "Deployed $commit"
    exit 0
  fi
  sleep 2
done
docker compose ps
die "health check failed, see: docker compose logs --tail 50 backend nginx"
REMOTE

# Passed as an argument, not on stdin, so that sudo can use the terminal for its password.
encoded="$(printf '%s' "$remote_script" | base64 | tr -d '\n')"
echo "Deploying $commit to $SERVER_USER@$SERVER_HOST"
ssh -t "$SERVER_USER@$SERVER_HOST" \
  "sudo bash -c \"\$(echo $encoded | base64 -d)\" deploy '$APP_DIR' '$commit'"
