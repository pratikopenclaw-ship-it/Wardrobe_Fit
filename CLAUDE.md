# CLAUDE.md — Pratik's Wardrobe App

## What this is
A personal, single-user wardrobe and outfit assistant, built as a **fork of Wardrowbe** (upstream: github.com/Anyesh/wardrowbe, MIT).
The full product spec is in `docs/SPEC.md`. Read it before any feature work. If code and spec disagree, ask before changing either.

## Stack (inherited from upstream)
- Backend: FastAPI, SQLAlchemy (async), Pydantic, Alembic, Python 3.11+
- Worker: arq (Redis) for AI jobs
- DB: PostgreSQL 15. Cache/queue: Redis 7
- Frontend: Next.js 14, TypeScript, TanStack Query, Tailwind, shadcn/ui
- Deploy: Docker Compose (`docker-compose.prod.yml` with pinned tags)

## Environment
- **Dev machine:** Pratik's MacBook Pro (M4 Pro, 32 GB). Claude Code runs here, in `~/Documents/Projects/Wardrowbe_Fit` (the fork).
- **Docker host (home lab):** Proxmox VM `container-node-1` (CPU type must stay `host`: NumPy in the backend needs x86-64-v2), reached by `ssh media@container-node-1.tailffeb2f.ts.net` (`SERVER_USER=media`, `SERVER_HOST=container-node-1.tailffeb2f.ts.net`; sudo asks for a password). Two copies of the app run there (since 23 December 2026, see `docs/OPS.md` → Production and test bed):
  - **Production:** `/mnt/ssd1/appdata/wardrobe/`, runs branch `main`, `https://wardrobe.tailffeb2f.ts.net`. Its old upstream-image files are kept in `old-upstream/`: don't delete them.
  - **Test bed:** `/mnt/ssd1/appdata/Wardrobe_Fit/`, runs branch `dev`, `https://wardrobe-fit.tailffeb2f.ts.net`. New features are deployed and checked here first.
  - Both folders have the same layout:
    - `compose.yml` (the running stack, Tailscale sidecar pattern, copied from `deploy/docker-compose.build.yml`: change it there, not on the server)
    - `.env` (secrets, `IMAGE_TAG` and `TS_HOSTNAME`, template in `deploy/.env.example`)
    - `src/` is a git clone of this fork (nginx config is mounted from here)
    - `ts-config/wardrobe.json`, `ts-state/`, `postgres/`, `redis/`, `uploads/`, `private/` (body and face photos, backend and worker only), `rembg_models/`
    - `Backup/`: nightly backups by the `backup` service (`/mnt/ssd1` is the NAS)
- **Access:** Tailscale sidecar service `wardrobe-ts` (userspace mode). nginx shares its network and Tailscale Serve proxies 443 → nginx :80. URL: `https://<TS_HOSTNAME>.tailffeb2f.ts.net`. No ports are published on the host.
- **Login:** production signs in with Google (OIDC settings in its `.env`, `DEBUG=false`, `DEV_MODE=false`). The test bed keeps the simple email login (`DEBUG=true`, `DEV_MODE=true`), acceptable only because the tailnet is the boundary.
- **Always restart nginx after recreating the backend:** nginx caches the backend container's IP at startup, so after any `docker compose up -d` that recreates the backend, run `docker compose restart nginx` (otherwise every API call returns 502).
- **Database migrations do NOT run automatically:** after every image update, run `docker compose exec backend alembic upgrade head`.
- **AI:** Ollama on this Mac, reached from containers via the Mac's home LAN IP: `http://192.168.2.111:11434/v1`.
  - Vision model: `qwen3-vl:8b-instruct`. Text model: `qwen2.5:14b`.
  - No cloud AI (decided 19 December 2026): everything runs on the Mac.
  - When the Mac is away from home or asleep, the AI is offline. The design must handle this (see SPEC §2).
- **Images:** backend, worker, image-worker and frontend are built on the server from `src/backend` and `src/frontend`, so our fork's code runs.
- **Deploy:** push `dev` and run the commands under Commands in the test bed folder; once Pratik has checked it, merge `dev` into `main`, push, and run the same commands in the production folder. Pratik runs them **on the server**. `./scripts/deploy.sh` on the Mac deploys `main` to production over SSH, but the server is the preferred way.

## Fork rules (keep upstream merges painless)
- Keep `upstream` as a git remote. Prefer **new modules, new tables and new Alembic migrations** over editing upstream files.
- When an upstream file must change, keep the change small and mark it `# FORK:` (or `// FORK:`) with a one-line reason.
- Keep a running log in `docs/FORK_CHANGES.md` of every upstream file touched and why.
- Never reformat upstream files wholesale.

## Hard rules
1. **Privacy:** every AI call passes a `privacy_class`. `personal` (body photo, face photo, measurements) → **local Ollama only**, otherwise fail. `garment` → local first, cloud allowed. There must be a unit test proving `personal` never reaches the cloud client.
2. **Secrets** live only in `.env` (git-ignored). Never commit keys, never log them, never send them to the frontend.
3. **The rules engine must work with no AI available.** The LLM only re-ranks and explains.
4. **Never delete user items automatically.** Reuse candidates and retirement need an explicit user action.
5. Occasions, wash limits, stores, essentials and body-shape rules are **data (DB tables plus seed files)**, not hard-coded constants.
6. AI output is untrusted: validate it with Pydantic, parse JSON leniently, retry once, then fall back.

## Workflow
- Start each phase in plan mode: read the relevant spec section, inspect the existing code, propose a plan, then implement.
- Every phase ends with: migrations applied, tests green (`pytest` backend, `npm run lint && npm run build` frontend), a deploy to the VM, and a manual check list shown to Pratik.
- Commit at the end of each phase with a clear message, plus smaller commits along the way. Don't push to any remote other than Pratik's own fork.
- Ask before: dropping or renaming columns, changing upstream auth, or anything touching the NAS outside `/mnt/ssd1/appdata/Wardrobe_Fit/` and `/mnt/ssd1/appdata/wardrobe/`.

## Commands
- Local dev (on the Mac): `docker compose up -d` → frontend :3000, backend :8000, health `GET /api/v1/health`
- Migrations (on the server, `cd` into the app folder first): `sudo docker compose exec backend alembic upgrade head`
- AI: `GET /api/v1/health/ai` (reachable?), `GET /api/v1/capabilities` (switched on?)
- Deploy (on the server, in the app folder, after a database backup):
  ```
  sudo git -C src pull --ff-only
  sudo docker compose --project-directory . -f src/deploy/docker-compose.build.yml build
  sudo cp src/deploy/docker-compose.build.yml compose.yml
  sudo docker compose up -d
  sudo docker compose exec -T backend alembic upgrade head
  sudo docker compose restart nginx
  ```
- Backup (on the server, nightly by itself): `sudo docker compose exec backup /scripts/backup.sh`. Check: `... /scripts/restore.sh check`. Restore: see `docs/OPS.md` → Backups
