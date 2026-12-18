# START HERE — get the wardrobe app running

Do these in order. Each step says **where** to do it. Copy, paste, press Enter.
Time: about 30–45 minutes, mostly waiting for downloads.

---

## PART A — On your Mac (Terminal app)

**A1. Download the vision model** (about 6 GB, wait until it finishes):
```
ollama pull qwen3-vl:8b
```

**A2. Let other machines in your home reach Ollama:**
```
launchctl setenv OLLAMA_HOST "0.0.0.0"
```
Then click the Ollama icon in the top menu bar → **Quit Ollama**. Open Ollama again from Applications.
If macOS asks "Allow incoming network connections?", click **Allow**.

> `launchctl setenv` is forgotten after a Mac restart. After each restart, run A2 again (or ask Claude Code later to make it permanent).

**A3. Find your Mac's home IP address** and write it down:
```
ipconfig getifaddr en0
```
You get something like `192.168.1.50`. That's your **MAC_IP**.
Better: in your router, give the Mac a fixed (reserved) IP so this never changes.

**A4. Check it works** (still on the Mac):
```
curl http://MAC_IP:11434/api/tags
```
(Replace MAC_IP with the number.) You should see text listing `qwen3-vl:8b`. If you see "connection refused", repeat A2.

---

## PART B — On GitHub (browser)

**B1.** Open https://github.com/Anyesh/wardrowbe → click **Fork** (top right) → **Create fork**.
Your copy is now `https://github.com/YOUR_GITHUB_NAME/wardrowbe`.

---

## PART C — In the Tailscale admin console (browser)

**C1.** Open https://login.tailscale.com/admin/settings/keys → **Generate auth key** → leave the defaults → **Generate**. Copy the key (`tskey-auth-...`). This is your **TS_AUTHKEY**.

**C2.** Look at your Firefly URL, e.g. `https://firefly.tail1234ab.ts.net`. The middle part (`tail1234ab`) is your **TAILNET**.

---

## PART D — On your home server (the machine where Firefly runs; SSH in)

**D1. Make the folders:**
```
sudo mkdir -p /mnt/ssd1/appdata/wardrobe/{ts-config,ts-state,postgres,redis,uploads,rembg_models}
cd /mnt/ssd1/appdata/wardrobe
```

**D2. Download your fork** (needed for the nginx config files):
```
sudo git clone https://github.com/YOUR_GITHUB_NAME/wardrowbe.git src
```

**D3. Make 3 random passwords.** Run this 3 times and copy each result somewhere:
```
openssl rand -hex 32
```
- 1st result = **DB_PASSWORD**
- 2nd result = **SECRET_KEY**
- 3rd result = **NEXTAUTH**

**D4. Create the Tailscale serve file:**
```
sudo nano /mnt/ssd1/appdata/wardrobe/ts-config/wardrobe.json
```
Paste the whole content of `deploy/wardrobe.json` from your Mac project folder. Save: `Ctrl+O`, Enter, `Ctrl+X`.

**D5. Create the compose file:**
```
sudo nano /mnt/ssd1/appdata/wardrobe/docker-compose.yml
```
Paste the whole content of `deploy/docker-compose.yml`. Then replace every `CHANGE_ME_...`:

| Replace | With |
|---|---|
| `CHANGE_ME_TS_AUTHKEY` | your TS_AUTHKEY from C1 |
| `CHANGE_ME_TAILNET` (2 places) | your TAILNET from C2 |
| `CHANGE_ME_DB_PASSWORD` (2 places) | DB_PASSWORD |
| `a62a64bfdbcf1ea1220e99d1e4cf1030e3ee0335fc258555c6413706a8a5ea9f` | SECRET_KEY |
| `CHANGE_ME_NEXTAUTH` | NEXTAUTH |
| `CHANGE_ME_MAC_IP` | MAC_IP from A3 |

Tip: in nano, `Ctrl+\` does search and replace. Save: `Ctrl+O`, Enter, `Ctrl+X`.

Check that none are left (this should print nothing):
```
grep CHANGE_ME docker-compose.yml
```

**D6. Start everything** (the first start downloads a few GB):
```
sudo docker compose up -d
```

**D7. Wait 1 minute, then set up the database** (only needed once, and after updates):
```
sudo docker compose exec backend alembic upgrade head
```

**D8. Check everything is running:**
```
sudo docker compose ps
```
All lines should say `running` or `healthy`. If one says `restarting`, show me the output of:
```
sudo docker compose logs --tail 50 NAME_OF_THAT_SERVICE
```

**D9. Check the Mac's AI is reachable from inside the app:**
```
sudo docker compose exec backend curl -s http://MAC_IP:11434/api/tags
```
It should list your models.

---

## PART E — On your iPhone

**E1.** Make sure Tailscale is **ON** in the Tailscale app.
**E2.** In Safari, open `https://wardrobe.TAILNET.ts.net` (your tailnet name). The first load can take 30 seconds while the certificate is created.
**E3.** Log in with any email and name (simple login mode).
**E4.** Tap **Share** → **Add to Home Screen** → **Add**. You now have an app icon.
**E5.** Add one shirt: take a photo and wait. With the Mac awake, its tags (colour, type, …) should appear within about a minute.

If E5 works: **Part 1 is done.** 🎉

---

## PART F — Back on the Mac: start Claude Code

```
cd ~/Documents/Projects/Wardrowbe_Fit
git init
git remote add origin https://github.com/YOUR_GITHUB_NAME/wardrowbe.git
git remote add upstream https://github.com/Anyesh/wardrowbe.git
git fetch origin
git checkout -t origin/main
mkdir -p docs
mv _setup/SPEC.md docs/SPEC.md
mv _setup/CLAUDE.md ./CLAUDE.md
echo "_setup/" >> .gitignore
claude
```
Then open `_setup/PROMPTS.md` and paste the **Phase 0** prompt into Claude Code.

**Important:** don't commit `deploy/docker-compose.yml` once it holds your real passwords. The copy in the repo should keep the `CHANGE_ME` placeholders. Your real one lives only on the server.
