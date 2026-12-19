# Operations

How the app runs at home, and how to change it. Server commands assume:

```
ssh media@container-node-1.tailffeb2f.ts.net
cd /mnt/ssd1/appdata/wardrobe
```

## Running setup

App: `https://wardrobe.tailffeb2f.ts.net`, reachable only on the tailnet. No ports are open on the host.

```
iPhone / Mac ── Tailscale ── wardrobe-ts (HTTPS) ── nginx ─┬─ frontend :3000
                                                           └─ backend  :8000 ── postgres, redis
worker, image-worker ── redis, postgres
backend, worker ── Ollama on the Mac, 192.168.2.111:11434 (home LAN)
```

| Service | Job |
|---|---|
| wardrobe-ts | Tailscale sidecar. Ends HTTPS and passes 443 to nginx |
| nginx | Shares wardrobe-ts's network. Sends `/api/` to the backend and the rest to the frontend |
| backend | API |
| worker | AI tagging, body photo analysis, scheduled notifications, wash reminders |
| image-worker | Rotation and background removal |
| frontend | Web app |
| postgres, redis | Database and job queue |

| Path in `/mnt/ssd1/appdata/wardrobe/` | Content | Back up? |
|---|---|---|
| `postgres/` | Database | yes, with `pg_dump` |
| `uploads/` | Photos | yes |
| `private/` | Body and face photos. Mounted in backend and worker only | yes, encrypted or at home only |
| `.env` | Secrets, from the first switch on | yes, in a password manager |
| `ts-config/`, `ts-state/` | Tailscale config and identity | no |
| `redis/`, `rembg_models/` | Queue and models | no |
| `src/` | Clone of this repo. nginx config is mounted from here | no |

Login is the simple email login (`DEBUG=true`, `DEV_MODE=true`). Anyone on the tailnet can log in as anyone, so never turn on Tailscale Funnel.

## To do now: replace the leaked key

The live `SECRET_KEY` was committed in `deploy/START_HERE.md` (commit `b6833c7`) and pushed to GitHub. `NEXTAUTH_SECRET` has the same value. It signs logins and photo links. The file is cleaned, but the key stays in git history, so it must be replaced on the server.

1. Run this twice and keep both results: `openssl rand -hex 32`
2. Open the compose file: `sudo nano docker-compose.yml` (or `compose.yml`, whichever is there)
3. Put the first value in `SECRET_KEY` and the second in `NEXTAUTH_SECRET`. Save.
4. Restart:
   ```
   sudo docker compose up -d
   sudo docker compose restart nginx
   ```
5. Log in again on every device.

Update `deploy/docker-compose.yml` on the Mac too if you use it as a reference. Git ignores it.

## First switch to our own build (start of Phase 1)

Until this is done, the server runs upstream images and `deploy.sh` refuses to run.

1. Back up the database:
   ```
   sudo sh -c 'docker compose exec -T postgres pg_dump -U wardrobe -Fc wardrobe > before-phase1.dump'
   ls -lh before-phase1.dump
   ```
2. Get the newest source: `sudo git -C src pull --ff-only`
3. Create the secrets file, with the values from the current compose file. The database password must stay the same.
   ```
   sudo cp src/deploy/.env.example .env
   sudo chmod 600 .env
   sudo nano .env
   ```
4. Move the old compose file aside (use its real name):
   ```
   sudo mv docker-compose.yml compose.upstream.bak
   sudo chmod 600 compose.upstream.bak
   ```
5. On the Mac: `./scripts/deploy.sh`

The first build is slow, because it downloads dependencies and the background-removal model.

**Going back to upstream images:**
```
sudo docker compose --project-directory . -f compose.upstream.bak up -d
sudo docker compose --project-directory . -f compose.upstream.bak restart nginx
```
Do not run migrations there. The Phase 1 migration only adds tables and columns with defaults, so upstream images should still run on the migrated database. They do not know the new clothing types and occasions, though. If something breaks, restore the dump.

## Deploying

Commit and push to `main`, then run `./scripts/deploy.sh` on the Mac. It asks for the server's sudo password once.

It checks that everything is committed and pushed, pulls on the server, builds, starts, migrates, restarts nginx and checks health. If the build fails, the running app is not touched. If a migration fails, the new containers are already running, so fix it or go back.

`deploy.sh` overwrites `compose.yml` on the server. Change `deploy/docker-compose.build.yml` in the repo instead.

## Everyday commands

| Task | Command |
|---|---|
| Status | `sudo docker compose ps` |
| Logs | `sudo docker compose logs --tail 50 backend` |
| Migrations | `sudo docker compose exec backend alembic upgrade head` |
| Restart all | `sudo docker compose restart` |
| AI reachable? | `sudo docker compose exec backend curl -s http://192.168.2.111:11434/api/tags` |

In a browser: `/api/v1/health` (app), `/api/v1/health/ai` (is the AI reachable), `/api/v1/capabilities` (is AI switched on, not whether it answers).

## Ollama on the Mac

- Vision `qwen3-vl:8b-instruct`, text `qwen2.5:14b`. Check with `ollama list`.
- Ollama must listen on the network: `launchctl setenv OLLAMA_HOST "0.0.0.0"`, then quit and reopen Ollama. A Mac restart forgets this.
- Keep the Mac's IP fixed in the router. If it changes, update `AI_BASE_URL`.
- With the Mac asleep or away, photos are saved but tagging fails after a few tries. Use "Re-analyze with AI" on the item later.
- Body data only goes to local AI: private and Tailscale addresses, `localhost`, `*.ts.net`, and any hostname listed in `AI_LOCAL_HOSTS` in the server's `.env`. With no such address, those features fail instead of using the cloud.
- Suggestions: rules build the outfits, the AI only ranks them. Without an answer in 25 seconds the rules' order is used. `OUTFIT_ENGINE_ENABLED=false` in `.env` goes back to upstream's AI-built outfits.
- Body photo analysis waits while the Mac is off and tries again after 5, 10, 20, 40, then every 60 minutes.
- A cloud endpoint under Settings → AI now gets clothing data only. Wait for Phase 4 all the same, because upstream sends the one `AI_API_KEY` to every endpoint.

## Problems

| Symptom | Fix |
|---|---|
| 502 on every API call | `sudo docker compose restart nginx`. nginx keeps the old backend address |
| Error 500 after an update | Migrations are missing, run them |
| NumPy or "illegal instruction" crash | The Proxmox CPU type must be `host` |
| Items stay untagged | Check that the AI is reachable, then run "Re-analyze with AI" |
| Site does not open | Check that Tailscale is on, then the `wardrobe-ts` logs |
