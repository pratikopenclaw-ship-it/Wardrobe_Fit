# Operations

How the app runs at home, and how to change it. Server commands assume:

```
ssh media@container-node-1.tailffeb2f.ts.net
cd /mnt/ssd1/appdata/Wardrobe_Fit
```

## Running setup

App: `https://wardrobe-fit.tailffeb2f.ts.net`, reachable only on the tailnet. No ports are open on the host.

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
| backend | API, and reading the photos of the shop check |
| worker | AI tagging, body photo analysis, tomorrow's outfit at 22:00, scheduled notifications, wash reminders |
| backup | Nightly backup at 02:00 UTC to `BACKUP_DIR`, then a restore check |
| image-worker | Rotation and background removal |
| frontend | Web app |
| postgres, redis | Database and job queue |

| Path in `/mnt/ssd1/appdata/Wardrobe_Fit/` | Content | Back up? |
|---|---|---|
| `postgres/` | Database | nightly, by the backup service |
| `uploads/` | Photos | nightly |
| `private/` | Body, face and shop check photos. Mounted in backend, worker and backup only | nightly, to `Backup/` |
| `Backup/` | Nightly backups, the newest 14 | no |
| `.env` | Secrets, from `.env.example` | by hand, in a password manager. Never into the backup |
| `ts-config/`, `ts-state/` | Tailscale config and identity | no |
| `redis/`, `rembg_models/` | Queue and models | no |
| `src/` | Clone of this repo. nginx config is mounted from here | no |

Login is the simple email login (`DEBUG=true`, `DEV_MODE=true`). Anyone on the tailnet can log in as anyone, so never turn on Tailscale Funnel.

## New folder

Until 19 December 2026 the app ran upstream images from `/mnt/ssd1/appdata/wardrobe/`, at `https://wardrobe.tailffeb2f.ts.net`. Our own build gets its own folder, database, secrets and address, so the old one stays as a way back. The secrets are new, because the old `SECRET_KEY` was once pushed to GitHub (commit `b6833c7`).

1. Create a one-time auth key in the Tailscale admin console under Settings → Keys.
2. On the server, create the folder, source and Tailscale config:
   ```
   sudo mkdir -p /mnt/ssd1/appdata/Wardrobe_Fit
   cd /mnt/ssd1/appdata/Wardrobe_Fit
   sudo git clone https://github.com/pratikopenclaw-ship-it/Wardrobe_Fit.git src
   sudo mkdir -p ts-config ts-state postgres redis uploads private rembg_models
   sudo cp ../wardrobe/ts-config/wardrobe.json ts-config/
   ```
3. Create `.env` with new secrets, then paste the auth key after `TS_AUTHKEY=`:
   ```
   sudo install -m 600 src/deploy/.env.example .env
   for k in DB_PASSWORD SECRET_KEY NEXTAUTH; do sudo sed -i "s/=CHANGE_ME_$k$/=$(openssl rand -hex 32)/" .env; done
   sudo nano .env
   ```
4. Stop the old app but keep its database up, then copy the data:
   ```
   (cd ../wardrobe && sudo docker compose stop nginx frontend backend worker image-worker)
   sudo sh -c 'docker exec wardrobe_postgres pg_dump -U wardrobe -Fc wardrobe > from-old.dump'
   sudo cp -a ../wardrobe/uploads/. uploads/
   sudo docker compose --project-directory . -f src/deploy/docker-compose.build.yml up -d --wait postgres
   sudo sh -c 'docker compose --project-directory . -f src/deploy/docker-compose.build.yml exec -T postgres pg_restore -U wardrobe -d wardrobe --no-owner --exit-on-error < from-old.dump'
   ```
5. On the Mac: `./scripts/deploy.sh`
6. When everything works, remove the auth key from `.env` and stop the rest of the old app: `cd /mnt/ssd1/appdata/wardrobe && sudo docker compose stop`.

**Going back:** `cd /mnt/ssd1/appdata/wardrobe && sudo docker compose up -d && sudo docker compose restart nginx`. The old folder is never changed, but it does not get anything added in the new app.

## Production and test bed

Two copies of the app run side by side, each with its own folder, database, secrets and address:

| | Production | Test bed |
|---|---|---|
| Folder | `/mnt/ssd1/appdata/wardrobe` | `/mnt/ssd1/appdata/Wardrobe_Fit` |
| Branch in `src/` | `main` | `dev` |
| Address | `https://wardrobe.tailffeb2f.ts.net` | `https://wardrobe-fit.tailffeb2f.ts.net` |
| `.env` | `TS_HOSTNAME=wardrobe`, `IMAGE_TAG=prod`, Google sign-in (`OIDC_*`, `DEBUG=false`, `DEV_MODE=false`) | `TS_HOSTNAME=wardrobe-fit`, no `IMAGE_TAG`, simple email login |

New work goes to `dev`, is deployed to the test bed and checked there, then `dev` is merged into `main` and deployed to production. Both use Ollama and the try-on service on the Mac. `IMAGE_TAG` keeps their built images apart.

Check the branch before every deploy: `git pull` only updates the branch that is checked out, so a test bed left on `main` fetches `dev` and then builds `main` again without any error. After the pull, `sudo git -C src log --oneline -1` must show `(HEAD -> dev, origin/dev)` in the test bed and `(HEAD -> main, origin/main)` in production. To put the test bed back: `sudo git -C src checkout dev`, then pull again.

### Moving production to our build (23 December 2026)

Until then, `/mnt/ssd1/appdata/wardrobe` ran upstream images with data from 19 December. Production gets the test bed's data, and the old files are kept in `old-upstream/`.

1. Back up the test bed and stop the old app:
   ```
   cd /mnt/ssd1/appdata/Wardrobe_Fit
   sudo docker compose exec backup /scripts/backup.sh
   cd /mnt/ssd1/appdata/wardrobe
   sudo docker compose down
   ```
2. Keep the old files, and make room for the new ones. `ts-state/` stays, so the address stays `wardrobe` with no new auth key:
   ```
   sudo mkdir old-upstream
   sudo mv before-link.dump compose.yml postgres redis src uploads old-upstream/
   sudo git clone -b main https://github.com/pratikopenclaw-ship-it/Wardrobe_Fit.git src
   sudo mkdir postgres redis uploads private Backup
   sudo cp src/deploy/wardrobe.json ts-config/wardrobe.json
   ```
3. New secrets:
   ```
   sudo install -m 600 src/deploy/.env.example .env
   for k in DB_PASSWORD SECRET_KEY NEXTAUTH; do sudo sed -i "s/=CHANGE_ME_$k$/=$(openssl rand -hex 32)/" .env; done
   sudo sed -i -e 's/^TS_HOSTNAME=.*/TS_HOSTNAME=wardrobe/' -e 's/^# IMAGE_TAG=prod/IMAGE_TAG=prod/' .env
   sudo grep -E '^(TS_HOSTNAME|IMAGE_TAG)=' .env
   ```
4. Copy the test bed's data in. The test bed keeps running on its own copy:
   ```
   (cd ../Wardrobe_Fit && sudo docker compose exec -T postgres pg_dump -U wardrobe -Fc wardrobe) | sudo tee from-test-bed.dump > /dev/null
   sudo cp -a ../Wardrobe_Fit/uploads/. uploads/
   sudo cp -a ../Wardrobe_Fit/private/. private/
   sudo docker compose --project-directory . -f src/deploy/docker-compose.build.yml up -d --wait postgres
   sudo sh -c 'docker compose --project-directory . -f src/deploy/docker-compose.build.yml exec -T postgres pg_restore -U wardrobe -d wardrobe --no-owner --exit-on-error < from-test-bed.dump'
   ```
5. Build and start, with the deploy commands from `CLAUDE.md` (Commands) from `build` on.

**Going back:** `sudo docker compose down`, move `old-upstream/*` back over the new files, then `sudo docker compose up -d`.

## Deploying

Production: commit and push `main`, back up the database, then run the deploy commands from `CLAUDE.md` (Commands) in `/mnt/ssd1/appdata/wardrobe`. The test bed: push `dev`, then the same commands in `/mnt/ssd1/appdata/Wardrobe_Fit`.

Or run `./scripts/deploy.sh` on the Mac. It does the same over SSH and asks for the server's sudo password once.

The script checks that everything is committed and pushed, pulls on the server, builds, starts, migrates, restarts nginx and checks health. If the build fails, the running app is not touched. If a migration fails, the new containers are already running, so fix it or go back.

`deploy.sh` overwrites `compose.yml` on the server. Change `deploy/docker-compose.build.yml` in the repo instead.

## Everyday commands

| Task | Command |
|---|---|
| Status | `sudo docker compose ps` |
| Back up now | `sudo docker compose exec backup /scripts/backup.sh` |
| Check the newest backup | `sudo docker compose exec backup /scripts/restore.sh check` |
| List backups | `sudo docker compose exec backup /scripts/restore.sh list` |
| Logs | `sudo docker compose logs --tail 50 backend` |
| Migrations | `sudo docker compose exec backend alembic upgrade head` |
| Restart all | `sudo docker compose restart` |
| AI reachable? | `sudo docker compose exec backend curl -s http://192.168.2.111:11434/api/tags` |
| Try-on reachable? | `sudo docker compose exec tryon-worker curl -s http://192.168.2.111:8765/health` |

In a browser: `/api/v1/health` (app), `/api/v1/health/ai` (is the AI reachable), `/api/v1/capabilities` (is AI switched on, not whether it answers).

## Ollama on the Mac

- Vision `qwen3-vl:8b-instruct`, text `qwen2.5:14b`. Check with `ollama list`.
- Ollama must listen on the network: `launchctl setenv OLLAMA_HOST "0.0.0.0"`, then quit and reopen Ollama. A Mac restart forgets this.
- Keep the Mac's IP fixed in the router. If it changes, update `AI_BASE_URL`.
- With the Mac asleep or away, photos are saved but tagging fails after a few tries. Use "Re-analyze with AI" on the item later.
- Body data only goes to local AI: private and Tailscale addresses, `localhost`, `*.ts.net`, and any hostname listed in `AI_LOCAL_HOSTS` in the server's `.env`. With no such address, those features fail instead of using the cloud.
- Suggestions: rules build the outfits, the AI only ranks them. Without an answer in 25 seconds the rules' order is used. `OUTFIT_ENGINE_ENABLED=false` in `.env` goes back to upstream's AI-built outfits.
- Body photo analysis waits while the Mac is off and tries again after 5, 10, 20, 40, then every 60 minutes.
- `AI_API_KEY` only goes to `AI_BASE_URL` and local addresses. Any other address added under Settings → AI gets no key.

## Morning outfit

- Set up once under Notifications: add an ntfy channel with server `https://ntfy.sh` and a topic nobody can guess, such as `wardrobe-` and the output of `openssl rand -hex 12`. In the ntfy app on the iPhone, subscribe to the same topic. Anyone who knows the topic can read the pushes, so keep it private.
- Add one schedule per day at 07:00, not "the day before": Office on weekdays, Daily at weekends.
- At 22:00 your time the worker makes tomorrow's outfit with the forecast. If the Mac does not answer, it tries again every 15 minutes and at 23:45 uses the rules alone. At 07:00 the push sends that outfit, without AI. If none was made, the rules make one at 07:00.
- ntfy.sh sees the text of each push, such as "Navy shirt, beige chinos". The link in it only opens on your tailnet. Links from a push open in Safari, not in the home screen app.

## Backups

- They go to `Backup/` in the app folder, `/mnt/ssd1/appdata/Wardrobe_Fit/Backup`, on the NAS. `BACKUP_DIR` in `.env` can point elsewhere. The backups share the NAS with the live data, so they protect against mistakes and bad updates, not against losing the NAS. Before the move to India, copy one backup folder somewhere else as well.
- The backup container writes as root. On an NFS share with `root_squash`, make the folder writable by everyone, or export it with `no_root_squash`.
- Each night makes a folder named by its UTC time with `db.dump`, `uploads/`, `private/` and `manifest`. Unchanged photos are hard links to the night before, so 14 backups cost little more than one. The newest 14 are kept (`BACKUP_KEEP`).
- After each backup, `restore.sh check` restores it into a scratch database, compares the row counts and photos with the manifest, and drops the scratch database. The result is in `restore-check` inside the backup and in `sudo docker compose logs backup`.
- Restore here: `sudo docker compose stop backend worker image-worker tryon-worker`, then `sudo docker compose exec backup /scripts/restore.sh replace <backup> --yes`, then `sudo docker compose up -d`, migrations, and `sudo docker compose restart nginx`. The replaced database is kept as `wardrobe_before_<time>`, and no photo is deleted.
- Restore on a new server (the move to India): set up the folder as in "New folder", copy one backup folder to `BACKUP_DIR` there, fill `.env` from the password manager, `sudo docker compose up -d postgres backup`, run `restore.sh replace` as above, then start everything.

## Phone

- In Safari, open the app, Share → Add to Home Screen. It then opens full screen.
- The home screen app keeps its own login, separate from Safari: log in once inside it.

## Shop check

- Only the Mac reads the photos: a 3 second test whether it is awake, then up to 100 seconds. If it does not answer, you pick type and colour. Nothing goes to the cloud, not even to an address added under Settings → AI.
- "I'm in this photo" keeps a photo out of the wardrobe: buying then asks for one of the item alone.
- The photos are in `private/`, next to the body photos. They stay until you delete the check.
- The verdict counts points: a twin in the wardrobe −4, no new outfit −2, a colour to avoid near the face −2, a bad fit or shoes for occasions that have some −1, enough new outfits +2, a gap filled +2, a best colour or a good fit +1. From 2 it says Buy, from −1 down Skip.
- Limits are rows in `scoring_weights`: `duplicate_delta_e`, `check_min_outfits` and `wears_...` (expected wears a year, for the cost per wear).
- **Find it cheaper online** needs `SERPAPI_API_KEY` in the app folder's `.env` (key from serpapi.com → Your account → API key). After adding or changing it, recreate the backend: `sudo docker compose up -d backend` and then `sudo docker compose restart nginx`. Check: Settings → Essentials and stores shows "Searches used this month". Only the search words and the country are sent.
- The budget is `PRICE_SEARCH_MONTHLY_LIMIT` (default 230; the free plan has 250) in the table `price_search_usage`, one row per month. The same words in the same country within `PRICE_SEARCH_CACHE_HOURS` (24) come from `price_search_cache` and use no search. Production and the test bed each count on their own, so one key shared by both can spend up to 2 × 230: give the test bed its own key, or set a lower `PRICE_SEARCH_MONTHLY_LIMIT` in each `.env` (for example 115 each).

## Gaps and reuse

- The report under Gaps is worked out on each visit, with rules only, so it needs no AI and no job.
- Essentials and stores: Settings → Essentials and stores. Seeds are read once, by the migration. Changing a seed file later changes nothing on the server.
- Limits are rows in the table `scoring_weights`: `coverage_min`, `min_harmony`, `reuse_min_outfits`, `reuse_idle_days`, `reuse_snooze_days`.
- A shop link that stops working: open the shop, search for something, and copy the address into the store with `{query}` in place of the words.

## Try-on service on the Mac

"See it on me" puts outfits on your full-length photo with FLUX.2 Klein 4B (see `docs/TRYON_SPIKE.md`). It runs only on the Mac, on port 8765, like Ollama. Your photo never goes anywhere else: the backend refuses any `TRYON_BASE_URL` that is not a local address.

- **Install or update** (in the repo, in your own terminal, not through Claude): `./tryon-service/install.sh`. It copies the service to `~/tryon-service`, makes its venv, moves the weights over from `~/tryon-spike` (or downloads about 16 GB the first time), and starts it with launchd. It starts by itself at every login.
- **Check:** `curl http://127.0.0.1:8765/health`, which gives `ok` (weights there), `loaded` (model in memory) and `busy`. From the server: `sudo docker compose exec tryon-worker curl -s http://192.168.2.111:8765/health`.
- **Stop:** `launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/local.wardrobe.tryon.plist`. **Start again:** `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.wardrobe.tryon.plist`. **Remove for good:** stop it, then delete that plist and `~/tryon-service`.
- **Log:** `~/tryon-service/tryon.log`. It records the passes and their times, never anything about the photos.
- **Firewall:** the first time, macOS asks whether Python may accept incoming connections: allow it. If you said no, open System Settings → Network → Firewall → Options, and set the `python3.11` from `~/tryon-service/.venv` to "Allow incoming connections". Like Ollama, the service has no login, so anyone on your home network could use it. Don't run it on a network you don't trust.
- **Memory:** the model needs about 26 GB of the Mac's 32 GB. Before each render the service asks Ollama to unload its models (it loads them again on its next job, a few seconds later). It renders one look at a time, and unloads the model after 10 minutes with nothing to do.
- **Time:** about 3 minutes per garment, so a top and trousers take about 6 minutes. Shoes and accessories are left out and listed as "Not shown".
- **Mac asleep or away:** the render waits and is tried again after 5, 10, 20, 40, then every 60 minutes, by the `tryon-worker` container (its own queue, so tagging never waits behind a render).
- **Results** are stored next to the uploads, in `uploads/<user id>/tryon-....jpg`, and backed up with them. The same photo with the same garments is never rendered twice. A new body photo makes new pictures.
- **Saved looks:** every picture is a numbered look (Look #1, #2, …). A suggestion with the same garments, in any order and with any shoes, shows its picture by itself and gets a "Seen on you" badge. Nothing is rendered without a tap. **My looks** in the menu lists them all: wear one today (it uses the occasion it was first asked for, else casual) or delete it with its picture. Having a picture does not change which outfits are suggested.
- **Off:** set `TRYON_BASE_URL=` (empty) in the server's `.env` and recreate the containers. The button disappears.

## Problems

| Symptom | Fix |
|---|---|
| 502 on every API call | `sudo docker compose restart nginx`. nginx keeps the old backend address |
| Error 500 after an update | Migrations are missing, run them |
| NumPy or "illegal instruction" crash | The Proxmox CPU type must be `host` |
| Items stay untagged | Check that the AI is reachable, then run "Re-analyze with AI" |
| Site does not open | Check that Tailscale is on, then the `wardrobe-ts` logs |
| No morning push | `sudo docker compose logs worker \| grep -i schedule`. Check the ntfy topic in the app and on the phone |
| Backup "not writable" | The NAS refuses root on `Backup/` (see Backups) |
