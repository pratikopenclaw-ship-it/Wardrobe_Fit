# Audit: upstream Wardrowbe vs. our spec

Phase 0, 2026-12-18. Code base: upstream v1.15.0 (`dd2712d`) plus our docs. Read from the code, not tested on the running server.

**Status:** *exists* = usable as is. *partial* = some of it is there, must be extended. *missing* = must be built.

Paths are shortened: `models/`, `api/`, `services/`, `workers/`, `data/` are under `backend/app/`. Pages are under `frontend/app/dashboard/`. Endpoints are under `/api/v1`.

## 1. Overview

| Spec | Status | In one line |
|---|---|---|
| §3 Item model | partial → built in Phase 1 | Upstream had no occasions, colour hex/share, care, 1–5 formality, ethnic types or wardrobe status |
| §4 Occasions | partial → built in Phase 1 | Now a table with a settings page. Suggestions use the colour and category rules from Phase 2 |
| §5 Suggestion engine | partial → built in Phase 2 | Rules build, filter and score the outfits, with AI off too. The LLM only re-ranks and explains |
| §6 Body profile | partial → built in Phase 2 | Own page with measurements, two private photos, shape, palette and fit rules. Counts after you confirm it |
| §7 Wash tracker | partial → built in Phase 1 | Laundry page, bulk wash, climate and care type added. The optional weekly reminder is still upstream's daily one |
| §8 Gap analysis | missing | Only a "more tops than bottoms" hint in Analytics |
| §9 Reuse candidates | missing | Archive with a reason is the closest |
| §10 Stores | missing | Nothing |
| §11 In-store check | missing → built in Phase 4 | Own page, read by the Mac only, otherwise by hand |

The details below describe upstream before our changes. What we changed is in `FORK_CHANGES.md`.

## 2. Detail per section

### §3 Item model: partial

Model `ClothingItem` (`models/item.py:55`). Endpoints `GET/POST /items`, `GET/PATCH/DELETE /items/{id}`, `POST /items/{id}/analyze`. UI: `wardrobe/page.tsx`, `components/item-detail-dialog.tsx`.

| Spec field | Upstream | Status |
|---|---|---|
| category | `type` (41 values), each with a role such as `base_top`. No ethnic or activewear types | partial |
| subcategory | `subtype`. No kurta, sherwani, nehru_jacket, bandhgala, churidar, dhoti, mojari | partial |
| colors {hex, name, family, share%} | `colors`: names only. One fixed hex per name in `data/garment_vocabulary.json` | partial |
| primary_color_family | `primary_color` (20 names) | partial |
| pattern | `pattern`. No embroidered or textured | partial |
| formality 1–5 | `formality`: six words, `very-casual` to `very-formal` | partial |
| occasions | none | missing |
| seasons, fabric | `season`, `material` | exists |
| fit | only inside the `tags` JSONB, no column | partial |
| wash_limit | `wash_interval` (per item) with a default per type | exists |
| wears_since_wash, last_worn_at | same names | exists |
| care | none. `tags` may hold free-text `care_instructions` | missing |
| status (clean, laundry, …) | none. `status` is the **AI processing state** (processing, ready, error, archived) | missing |
| price, purchased_at, brand | `purchase_price`, `purchase_date`, `brand`. Price has no currency | exists |

The wardrobe status needs its own new column, because worker, API and UI all depend on upstream's `status`.

### §4 Occasions: partial

`data/garment_vocabulary.json:52`, loaded in `utils/garment_vocabulary.py:34`. See 3.1.

### §5 Suggestion engine: partial

**Built in Phase 2** (`services/outfit_engine/`). The table shows upstream before that.

`services/recommendation_service.py`, `services/item_scorer.py`. Endpoints `POST /outfits/suggest`, `POST /outfits/suggest-options`. UI: `suggest/page.tsx`.

| Spec step | Upstream | Status |
|---|---|---|
| Candidates: clean, ready | dirty items dropped (`recommendation_service.py:227`) | exists |
| Candidates: occasion, weather | scored down, never excluded (`item_scorer.py:249`) | partial |
| Build combinations | by the LLM. Rules only remove duplicate body slots and fill gaps (`utils/clothing.py`) | missing |
| Colour harmony | none | missing |
| Personal palette | favourite and avoided colours, as a small bonus or penalty | partial |
| Body-shape rules | none. Measurements go into the prompt as text | missing |
| Freshness | recency and wear-count scores (`item_scorer.py:331`, `:386`) | exists |
| Office top not within 7 days | a lower score, not a block | partial |
| Same outfit not within 14 days | a 7-day request in the prompt, not enforced | partial |
| Rejected never again | today only, see 3.4 | missing |
| Works without AI | raises an error (`recommendation_service.py:779`) | missing |
| Top 3 with Wear / Reject / Swap | 3 options with accept and reject. No swap | partial |

### §6 Body profile: partial

**Built in Phase 2** (`services/body_profile.py`, `/dashboard/profile`). The list shows upstream before that.

`users.body_measurements` JSONB (`models/user.py:59`), `PATCH /users/me`, form in `settings/page.tsx:59`.

- Exists: height, weight, chest, waist, hips, inseam, plus shirt, pants, dress and shoe size.
- Missing: neck, shoulder, sleeve, both photos, body shape, skin tone, undertone, contrast, palette, fit rules.
- `user_preferences` has favourite and avoided colours, by name only.

### §7 Wash tracker: partial

See 3.2.

### §8 Gap analysis: missing

`GET /analytics` gives counts and simple balance hints (`api/analytics.py:120`). No outfit coverage, palette gaps, essentials or simulation.

### §9 Reuse candidates: missing

- `POST /items/{id}/archive` stores a reason, and `/restore` undoes it.
- `item_pair_scores` (`models/learning.py:161`) scores pairs from feedback. It is not a count of valid outfits.
- Upstream has hard delete for items, single and bulk. Our reuse flow must not use it.

### §10 Stores: missing

No model, endpoint or page.

### §11 In-store check: missing

Reusable: `AIService.analyze_image` for tagging, `ImageService` for storage. Upstream's duplicate check compares photo hashes, so it finds the same *photo*, not a similar *garment*. ΔE comparison must be built.

## 3. Specific reports

### 3.1 Occasions

The 22 types: casual, office, work, formal, smart-casual, business-casual, date, party, sporty, sport, outdoor, travel, lounge, beach, interview, wedding, dinner, brunch, gym, running, hiking, weekend.

- Pickers feature only six: casual, office, formal, date, sporty, outdoor (`frontend/lib/types.ts:192`).
- Each has only a list of accepted formality words.
- The API rejects any other name (`backend/app/schemas/outfit.py:13`), so our occasions need a change there.
- Present from our list: office, party, date, gym, wedding. "Daily" is closest to casual. Missing: sangeet, haldi, mehendi, engagement, puja/festival.

### 3.2 Wash tracking

- **"Needs washing" is a filter, not a page.** It is a button on the Wardrobe page (`wardrobe/page.tsx:854`, URL `?needsWash=true`) backed by `GET /items?needs_wash=true`.
- Cards show a droplet when dirty. The item dialog shows a wear progress bar and the wash history.
- Each wear adds 1. At the limit, `needs_wash` becomes true and the item leaves suggestions.
- `POST /items/{id}/wash` resets one item. There is no bulk wash, and an item with 0 wears cannot be washed.
- A reminder goes out at most once a day when anything is dirty (`workers/notifications.py:338`). The spec wants weekly, from 8 items.

Default limits differ from §7:

| Type | Upstream | Spec |
|---|---|---|
| T-shirt | 1 | 3 |
| Shirt, polo | 2 | 3 |
| Pants | 4 | 4 |
| Jeans | 6 | 5 |
| Sweater | 5 | 5 |
| Blazer, suit | 5 | 10, dry clean |
| Jacket / coat | 8 / 10 | 0 = seasonal |

**Conflict:** in upstream a limit of 0 means "dirty after every wear" (`wears >= 0`). The spec uses 0 for "never automatic". Phase 1 must handle this explicitly.

### 3.3 Wear history

- `item_history` (`models/item.py:172`) has one row per item per wear, with date, occasion and outfit.
- Every wear goes through `ItemService.record_wears` (`services/item_service.py:678`), and `undo_outfit_wears` reverses it. This is the one place to hook in Phase 1 status changes.
- Logged by `POST /items/{id}/wear`, `POST /outfits/{id}/wear-today` and `POST /outfits/{id}/feedback` with `worn`.
- **Accepting an outfit does not count as wearing it.** Our "Wear" button must log the wear.
- UI: `history/page.tsx` and the item dialog.

### 3.4 Outfit feedback and rejection

- `POST /outfits/{id}/accept`, `/reject`, `/skip` set the outfit status. `/feedback` adds ratings, comments and "wore something else".
- Rejecting blocks **every item** of that outfit, **for that occasion, for that day only** (`recommendation_service.py:251`).
- Rejections also lower learned colour, style and pair scores.
- "Never suggest this combination again" does not exist. `user_preferences.excluded_combinations` exists, but nothing reads it.
- "Never suggest this item" does exist (`excluded_item_ids`).

### 3.5 Scheduled notifications

- `schedules`: one row per weekday with time, occasion and "notify the day before". Times are in the user's timezone, so Berlin to India is a profile change.
- Channels: ntfy, Mattermost, email, and Expo push for the mobile app. UI: `notifications/page.tsx`.
- One job **generates and sends** (`workers/notifications.py:157`). Our 22:00 generate and 07:00 send needs two jobs: Phase 5 added `workers/pregenerate.py`.
- If the AI is down it retries after 5 and 10 minutes, then gives up. There is no rules fallback.
- **The push can be missed completely.** The check runs on the same worker as AI tagging, which runs one job at a time (`workers/worker.py:168`). It only fires within one minute of the set time (`check_scheduled_notifications`). A long tagging job at 07:00 can push it past that window. Phase 5 should use its own queue and a "not sent yet today" check.

### 3.6 Image storage

- Files are in `STORAGE_PATH/<user_id>/`, on our server `/mnt/ssd1/appdata/wardrobe/uploads/`.
- Each photo becomes three JPEGs: up to 2400 px, 800 px and 400 px. The uploaded original is not kept, except a backup when the background is removed.
- The database stores relative paths, so moving the folder is safe.
- Served by `GET /images/{user_id}/{file}`, either logged in or with a signed link valid for one hour. The signature uses `SECRET_KEY`.
- Body and face photos must not go into this folder or use these links. Anyone holding a signed link can open it.

## 4. iOS app

**Decision: the PWA is our phone client for now.**

| Question | Answer | Source |
|---|---|---|
| Is there an official app? | Yes, iOS and Android, closed source | [App Store](https://apps.apple.com/us/app/wardrowbe/id6759947671) |
| Does it work with a self-hosted server? | Yes: "They work with the cloud service and with your own server" | [wardrowbe.com/open-source](https://wardrowbe.com/open-source/) |
| Which login? | OIDC with PKCE. Forward-auth does not work | `docs/forward-auth.md:109`, README (`OIDC_MOBILE_CLIENT_ID`) |
| Does our email login (`DEBUG=true`) work in the app? | Not documented. The server does tell the app it is in dev mode (`api/auth.py:77`) | not confirmed |

We have no OIDC provider. Using the app later means adding PocketID or Authentik, which also turns off the simple email login. The app would not show our new pages (laundry, body profile, in-store check) in any case.

PWA state: icons exist, but there is no web manifest, service worker or offline page. "Add to Home Screen" still gives an icon. Phase 5 added the manifest and full screen mode; no service worker, since the app needs the server anyway.

## 5. AI and privacy

- The client tries the endpoints saved in Settings, then the one from the environment (`services/ai_service.py:271`). One API key is sent to **all** of them.
- **Solved in Phase 2:** upstream had no privacy class and put body measurements into the suggestion prompt. Every AI call now names a class (`services/ai_privacy.py`). `personal` goes to local hosts only or fails. `garment` tries local first.
- Tagging retries twice, after 10 and 20 seconds, then marks the item as failed. The spec wants it to wait until the Mac is back.

## 6. Where spec and reality differ

| Topic | Spec | Now |
|---|---|---|
| Photo storage (§1) | NAS over NFS | VM SSD, `/mnt/ssd1/appdata/wardrobe/uploads/` |
| Mac address (§2) | Tailscale name | Home LAN IP `192.168.2.111`, so AI works only when the Mac is at home |
| Vision model | `qwen3-vl:8b-instruct` | START_HERE.md step A1 pulls `qwen3-vl:8b`, a different tag |
| Compose file name | `compose.yml` (CLAUDE.md) | `docker-compose.yml` (START_HERE.md) |
| Backups (§1) | Nightly | Phase 5: nightly at 02:00 UTC with a restore check, 14 kept |

## 7. Biggest risks for Phases 1–5

1. **Body data can leave the house.** See section 5. Solved in Phase 2 by the privacy guard.
2. **The suggestion engine is a new build, not an extension.** Upstream cannot suggest without the LLM. Gap analysis, reuse, in-store check and the morning push all count outfits with this engine, so Phase 2 carries Phases 3 to 5.
3. **Phase 1 changes shared words on real data without a backup.** Type, colour and formality names are used by the AI prompt, scoring, learning, analytics and a generated frontend file. Prefer adding columns and values over renaming. Take a `pg_dump` before the first migration.
