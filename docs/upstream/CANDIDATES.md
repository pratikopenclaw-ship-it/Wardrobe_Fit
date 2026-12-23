# Upstream candidates

Which of our features could go back to upstream (github.com/Anyesh/wardrowbe), and what each one needs first. Written on 23 December 2026 against `upstream/main` at `2748bb3` (1.15.0 plus 6 commits). Our fork is based on `dd2712d` (1.15.0).

Size counts our code, tests and the translations upstream would need: **S** under 150 lines, **M** 150 to 800, **L** over 800.

## Rules for every contribution

These come from `CONTRIBUTING.md` and the PR template:

- A fresh branch from `upstream/main`, pushed to the `contrib` remote only. Nothing from our history: each feature is written again on upstream's code, not cherry-picked.
- Conventional commits and a conventional PR title (`feat: ...`, `fix: ...`).
- Tests for the new behaviour; `pytest`, `ruff check .`, `ruff format .`, `npm test`, `npm run typecheck`, `npm run lint`.
- Every string in all 8 languages (`npm run i18n:check`). Our `laundry` namespace is English and German only, so anything built on it needs 6 more languages.
- After any change to `garment_vocabulary.json`: `npm run vocab:gen`, labels in every locale, commit the generated file (`npm run vocab:check`).
- No `# FORK:` markers, no references to `docs/SPEC.md`, phases or our hard rules.
- No personal settings: the Mac's address, `192.168.2.111`, Tailscale, `TS_HOSTNAME`, our NAS paths, the DE/IN regions and store lists, SerpApi as the only provider.
- Search the existing issues first and fill in the PR template.

## Ranking

| # | Feature | Size | General? | Upstream issue |
|---|---|---|---|---|
| 1 | Install as a home screen app (PWA manifest, full screen on iPhone) | S | Yes | none found |
| 2 | "Never suggest this combination again" | M | Yes | follows on from #149 |
| 3 | South Asian garment types | S to M | Yes, if the maintainer wants more types | #211, #174 |
| (private) | Server AI key is sent to every saved endpoint | S | Yes (security) | report privately |
| 4 | Privacy class for AI calls: personal data to local AI only | M | Yes, off by default | none found |
| 5 | Nightly backup service with a restore check | M | Yes, as an optional service | README has manual `pg_dump` |
| 6 | Laundry basket, bulk wash, care types, wash rules as data | M to L | Partly | none found |
| 7 | Personal colour palette and body-shape fit notes | L | Yes | #408 (open, another user) |
| 8 | Outfit engine that works without AI (LLM only re-ranks) | L | Yes, but a core design change | none found |
| 9 | Gap report, essentials, store search links | L | Partly | none found |
| 10 | Reuse candidates | M | Partly | #344 is close |
| 11 | Shop check, "should I buy this?" | L | Partly | none found |
| 12 | Shop check outcome and online prices | M | Partly | #178, #396 are close |
| 13 | 22:00 pre-generation, 07:00 send | M | Partly | none found |
| 14 | Virtual try-on | L | No, as built | #141 (open, 10 comments) |

Not candidates at all: the Tailscale sidecar compose file, the production and test bed layout (`IMAGE_TAG`, two app folders), `scripts/deploy.sh`, our Google sign-in settings, `CLAUDE.md`, `docs/SPEC.md`, `docs/OPS.md`.

## 1. Install as a home screen app

What it does: a web app manifest, so "Add to Home Screen" on iPhone and Android installs Wardrowbe and opens it full screen. The bottom bar keeps clear of the iPhone home indicator.

- Why upstream: upstream has every icon in `frontend/public/` (`icon-192.png`, `icon-512.png`, `apple-touch-icon.png`) but no manifest, so the PWA opens as a browser tab. Self-hosters who don't use the closed source app get the most out of it.
- Remove or change: `FORK` comments and the spec reference. The name is already `Wardrowbe`. The theme colours should come from upstream's Tailwind theme, not our `#ffffff` and `#0a0a0a`.
- Size: 56 lines in commit `c102772`, including a 23 line test.
- Upstream files: `frontend/app/layout.tsx` (`appleWebApp`, `viewportFit: 'cover'`, `themeColor`), `frontend/app/dashboard/layout.tsx` (bottom padding with `env(safe-area-inset-bottom)`), `frontend/components/mobile-nav.tsx` (same padding). New: `frontend/app/manifest.ts`, `frontend/tests/pwa.test.ts`.
- No new strings. No service worker: the app needs the server anyway.
- Check before the PR: `next.config` headers and nginx must serve `/manifest.webmanifest`; the official app must not be affected.

Issue draft: `docs/upstream/issue-pwa-install.md`.

## 2. "Never suggest this combination again"

What it does: an explicit, separate action on a suggested outfit that blocks that exact set of items from future suggestions, with a list in settings to undo it.

- Why upstream: on #149 the maintainer said dismiss "doesn't mean remove or blacklist", and it only discourages the AI. Today a dismissed outfit can come back the next day: rejecting blocks the items for that occasion for one day (`recommendation_service.py`). `user_preferences.excluded_combinations` exists in the model and the preference service, but nothing reads it.
- Our version: a `rejected_combinations` table (`backend/app/models/wardrobe.py`), filled when you reject and cleared when you accept, read by our rules engine (`services/outfit_engine/`). That code can't be moved over, because upstream builds outfits with the LLM.
- Upstream version, written from scratch:
  - a "Never suggest this again" choice next to dismiss, which keeps dismiss's current meaning;
  - store the sorted item ids in the existing `excluded_combinations`;
  - drop matching outfits after the LLM answers, and ask again or fall back as upstream does today;
  - a list under Settings → Preferences to remove an entry.
- Remove: our accept-clears-the-block rule (accepting is a different signal upstream), the engine, and our repeat windows (7 days for an office top, 14 days for the same outfit).
- Size: about 300 to 450 lines with tests and 8 languages.
- Upstream files: `backend/app/services/recommendation_service.py`, `backend/app/api/outfits.py`, `backend/app/services/preference_service.py`, `backend/app/schemas/preference.py`, the suggestion UI (`frontend/app/dashboard/suggest/page.tsx` and the outfit card), the preferences page, `frontend/messages/*/` (8 languages), backend and frontend tests. Probably no migration: the column exists.

Issue draft: `docs/upstream/issue-never-suggest-combination.md`.

## 3. South Asian garment types

What it does: kurta, kurta set, sherwani, bandhgala, nehru jacket, churidar, dhoti, pyjama and mojari as types with roles and wash intervals, plus the patterns `embroidered` and `textured`.

- Why upstream: the tagger can't name these today and falls back to the nearest Western type. #211 asks for missing types, #174 for configurable types.
- Remove: `innerwear` and its "tracked, never styled" rule (ours), our 6 occasions (sangeet, haldi, mehendi, engagement, puja/festival, daily), our search terms per region.
- Size: about 100 vocabulary lines plus labels in 8 languages (`constants.types`, `constants.patterns`) and the generated file.
- Upstream files: `backend/app/data/garment_vocabulary.json`, `frontend/lib/generated/garment-vocabulary.ts` (from `vocab:gen`), `frontend/messages/*/constants.json`, `backend/tests/test_garment_vocabulary.py`.
- Ask first on #211: the maintainer may prefer #174 (user-defined types) to adding fixed types.

## Server AI key sent to every saved endpoint (security, report privately)

On `upstream/main`, `AIService.__init__` reads the server's `AI_API_KEY` and `_get_headers()` sends it as `Authorization: Bearer` to every endpoint, including those a user saved under Settings → AI. In a family instance, any member can add an endpoint they control and receive the admin's key.

- `SECURITY.md` says not to open a public issue. Use GitHub's private vulnerability reporting on the repo.
- Our fix: `api_key_for` in `backend/app/services/ai_privacy.py` sends the server key only to the server's own `AI_BASE_URL` and to local addresses. Any other saved endpoint gets no key. For upstream, "local addresses" is open to debate (a LAN host may still belong to another family member), so offer the stricter version: the server's `AI_BASE_URL` only.
- Size: S (about 40 lines plus tests). Upstream files: `backend/app/services/ai_service.py`, `backend/tests/test_ai_service.py`.
- No issue draft here on purpose. Report it before posting the other issues.

## 4. Privacy class for AI calls

What it does: every AI call names a class. `personal` (body measurements, body and face photos) goes only to local hosts and fails otherwise; `garment` may use any endpoint.

- Why upstream: upstream puts body measurements into the suggestion prompt as text and sends them to whatever endpoint answers, which may be a cloud model.
- Make configurable: off by default, so cloud-only installs keep working. `AI_LOCAL_HOSTS` stays, and private LAN ranges count as local. Remove the Mac's address and our "no cloud AI at all" decision.
- Size: M. `ai_privacy.py` is 135 lines, its test 183, plus edits in about 10 callers and their tests.
- Upstream files: `backend/app/services/ai_service.py`, `backend/app/config.py`, `backend/app/workers/tagging.py`, `backend/app/services/pairing_service.py`, `backend/app/services/recommendation_service.py`, `backend/app/api/split.py`, `backend/app/services/export_service.py`, about 10 test files.

## 5. Nightly backup service with a restore check

What it does: a `backup` compose service that runs `pg_dump` nightly, keeps `BACKUP_KEEP` of them, and `restore.sh check` loads the latest into a scratch database and checks the photo files it refers to, writing passed or failed next to the backup.

- Remove: our NAS path, the `Backup/` folder default, our compose layout. Ship it as an optional compose profile.
- Size: M (`scripts/backup.sh` and `scripts/restore.sh`, 192 lines; `test_backup_scripts.py`; compose service; docs).
- Upstream files: `docker-compose.yml` or `docker-compose.prod.yml`, `README.md` (its backup section has a manual `pg_dump`), `.env.example`. New: the two scripts and the test.

## 6. Laundry basket, bulk wash, care types, wash rules as data

- General part: a laundry page, washing several items at once, a care type (machine, hand, dry clean), wash limits per type from a table.
- Remove: the climate multiplier and DE/IN climates, our default limits (SPEC §7), our meaning of limit 0. Upstream's 0 means "dirty after every wear" and must stay (AUDIT 3.2).
- Size: M to L (408 backend, 599 frontend lines, plus 6 missing languages for the `laundry` texts).
- Upstream files: `backend/app/models/item.py` (new columns), `backend/app/schemas/item.py`, `backend/app/services/item_service.py`, `backend/app/api/items.py`, `frontend/components/item-detail-dialog.tsx`, the wardrobe page, sidebar and mobile nav, `frontend/lib/hooks/{query-keys,cache-invalidation}.ts`, a migration.

## 7. Personal colour palette and body-shape fit notes

- #408 (open, by another user) asks for a palette as hex colours, season presets, and an in / near / outside mark per item. Our body profile does this with ΔE in Lab and season palettes, so add to that issue as a comment, not a new issue.
- Remove: the private photo storage (`PRIVATE_STORAGE_PATH`) unless upstream wants body photos, our body-shape and fit rule seeds (written for one person), the link to our engine's scoring.
- Size: L (657 backend lines plus the profile page). Depends on 4 if photos or measurements reach the AI.
- Upstream files: `backend/app/api/router.py`, `backend/app/models/__init__.py`, `backend/app/utils/garment_vocabulary.py` (`COLOR_HEX`), `frontend/app/dashboard/settings/page.tsx` (we replaced the measurements form), messages.

## 8. Outfit engine that works without AI

- What it does: rules build, filter and score outfits (colour harmony, palette, body shape, freshness, repeat rules); the LLM only re-ranks and explains. Suggestions keep working when the AI is down.
- It replaces the core of upstream's recommendation path, so it needs a discussion with the maintainer before any code. Our switch `OUTFIT_ENGINE_ENABLED` shows how both could live side by side.
- Size: L (1,447 lines of engine, the phase 2 commit touched 43 files).
- Upstream files: `backend/app/services/recommendation_service.py`, `backend/app/api/outfits.py`, `backend/app/config.py`, `backend/tests/conftest.py`, the suggestion page, `frontend/lib/types.ts`.

## 9 to 13. Built on the engine

All of these count outfits with the engine (8) and only make sense after it.

- **9. Gap report, essentials, store links (L, about 1,550 lines).** Ship the stores table empty, so users add their own shops; drop `search_terms.json` and the DE/IN seeds and region.
- **10. Reuse candidates (M).** Close to #344 (condition, exclude from suggestions). Keep the "never delete automatically" rule.
- **11. Shop check (L, about 2,400 lines).** Also needs 4 (photos may show the user) and 7.
- **12. Shop check outcome and online prices (M).** Price search must be an optional provider behind `PriceSearchProvider`, off by default; the budget and cache settings stay; markets come from a country setting instead of DE/IN. #178 and #396 ask for price tracking per item, which is a different feature.
- **13. 22:00 pre-generation, 07:00 send (M).** Separate from this: upstream's scheduled check still fires only within one minute of the set time on the worker that also runs tagging (AUDIT 3.5), so a long tagging job can make the morning push miss. We haven't fixed that either. It could be a bug report of its own.

## 14. Virtual try-on

- Ours runs FLUX.2 Klein 4B on a Mac with about 26 GB of GPU memory, as a separate service (`tryon-service/`). That's too heavy and too specific for a general PR.
- Better: share what we learned in `docs/TRYON_SPIKE.md` (models tried, memory, time per garment, one garment per pass) as a comment on #141, without any photos.
