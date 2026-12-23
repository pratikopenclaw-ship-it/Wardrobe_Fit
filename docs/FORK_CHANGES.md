# Fork changes

Every upstream file we change, and why. Read this before merging `upstream/main`.
New files of our own do not need a row. Mark changes in code with `# FORK:` or `// FORK:`.

| Date | Phase | Upstream file | Change | Reason |
|---|---|---|---|---|
| 2026-12-18 | 1 | `backend/app/data/garment_vocabulary.json` | 10 ethnic/innerwear types, 2 patterns, 6 occasions | SPEC §3 and §4 |
| 2026-12-18 | 1 | `backend/app/models/__init__.py`, `backend/app/models/item.py` | Register our models; `WardrobeStatus` and 9 new item columns | SPEC §3 and §7 |
| 2026-12-18 | 1 | `backend/app/schemas/item.py` | New item fields, `wears_left`, `formality_level`; limit comes from the wash rules; own limit 0 to 365 | SPEC §3 and §7 |
| 2026-12-18 | 1 | `backend/app/services/item_service.py` | Status, limit and `needs_wash` come from `wash_rules.py` in create, update, wear, undo and wash; `needs_review` filter | One place decides the wash state |
| 2026-12-18 | 1 | `backend/app/services/recommendation_service.py` | Innerwear and retired/reused items are never suggested | They are tracked, not styled |
| 2026-12-18 | 1 | `backend/app/services/ai_service.py` | Lenient reading of our tags, one retry for incomplete tags, active occasions in the prompt | CLAUDE.md rule 6 |
| 2026-12-18 | 1 | `backend/app/workers/tagging.py` | Saves our tags, then applies the wash rules; time budget allows a third AI call | SPEC §3 |
| 2026-12-18 | 1 | `backend/app/prompts/clothing_analysis.txt`, `backend/app/utils/garment_vocabulary.py` | Category, colour shares, occasions and care in the prompt | SPEC §3 |
| 2026-12-18 | 1 | `backend/app/api/items.py`, `backend/app/api/router.py` | `needs_review` filter, washing an item sent by hand, our router | SPEC §7 |
| 2026-12-18 | 1 | `backend/tests/test_garment_vocabulary.py`, `test_ai_service.py`, `test_capabilities.py` | Our occasions; scripted reply for the AI retry | Follow the changes above |
| 2026-12-18 | 1 | `frontend/app/dashboard/{settings,suggest,wardrobe}/page.tsx` | Link to our settings, "I wore this" after accepting, wash and review badges | SPEC §7 |
| 2026-12-18 | 1 | `frontend/components/item-detail-dialog.tsx` | Our fields, send to laundry, limit 0 and clearing the limit | SPEC §3 and §7 |
| 2026-12-18 | 1 | `frontend/components/{sidebar,mobile-sidebar,mobile-nav}.tsx` | Laundry entry; narrower entries in the bottom bar | Six entries must fit a phone |
| 2026-12-18 | 1 | `frontend/components/shared/occasion-chips.tsx`, `frontend/lib/types.ts`, `frontend/lib/hooks/use-translated-constants.ts` | Pickers offer our active occasions; new item fields | SPEC §4 |
| 2026-12-18 | 1 | `frontend/lib/hooks/{query-keys,cache-invalidation}.ts` | Cache keys for laundry and rules | The basket refreshes after every wear or wash |
| 2026-12-18 | 1 | `frontend/lib/i18n/locales.ts`, `frontend/scripts/{i18n-check,gen-shared-data}.mjs` | `laundry` texts in English and German only; generate our vocabulary | Other languages fall back to English |
| 2026-12-18 | 1 | `frontend/messages/*/{constants,errors,nav}.json`, `frontend/lib/generated/garment-vocabulary.ts` | Labels for the new values, all 8 languages | Upstream checks need every label |
| 2026-12-18 | 1 | `frontend/tests/` (6 files) | Laundry cache key, query mock, featured occasions, English fallback | Follow the changes above |
| 2026-12-19 | 1 | `backend/tests/test_migration_color_aliases.py` | Old items are written before the downgrade, not after | The model now has columns the older schema lacks |
| 2026-12-19 | 2 | `backend/app/services/ai_service.py` | Every call needs a `privacy_class`, which picks the endpoints; personal errors are logged by type only | Hard rule 1 |
| 2026-12-19 | 2 | `backend/app/config.py` | `AI_LOCAL_HOSTS` | Hostnames that may see personal data |
| 2026-12-19 | 2 | `backend/app/workers/tagging.py`, `services/pairing_service.py`, `services/recommendation_service.py`, `api/split.py` | Name their privacy class; split and the upstream suggestion prompt are local-only; that answer is no longer logged | Hard rule 1 |
| 2026-12-19 | 2 | `backend/app/services/export_service.py` | No measurements in the export | The file is made for outside assistants |
| 2026-12-19 | 2 | `frontend/messages/*/errors.json` | `AI_LOCAL_ONLY` | Upstream checks need every error code |
| 2026-12-19 | 2 | `backend/tests/` (10 files) | Pass a privacy class; the export has no measurements | Follow the changes above |
| 2026-12-19 | 2 | `backend/app/services/recommendation_service.py` | `generate_recommendations` hands over to `services/outfit_engine/` once the weather is known; `OUTFIT_ENGINE_ENABLED=false` brings upstream's path back | SPEC §5: rules build, the LLM only re-ranks |
| 2026-12-19 | 2 | `backend/app/api/outfits.py`, `backend/app/api/router.py` | Rejecting stores the combination, accepting removes it; `engine` and `limits` in the response; our router | SPEC §5 repeat rules |
| 2026-12-19 | 2 | `backend/app/config.py`, `backend/app/models/__init__.py` | `OUTFIT_ENGINE_ENABLED`; register our models | Switch for the line above |
| 2026-12-19 | 2 | `backend/tests/conftest.py` | The engine is off unless a test asks for `outfit_engine` | Upstream's tests describe its LLM-built outfits |
| 2026-12-19 | 2 | `frontend/app/dashboard/suggest/page.tsx`, `frontend/lib/types.ts` | Wear in one tap, reject with undo, swap button, engine note | SPEC §5 step 6 |
| 2026-12-19 | 2 | `frontend/messages/*/errors.json` | `NO_OUTFIT_LEFT`, `NO_SWAP_LEFT` | Upstream checks need every error code |
| 2026-12-19 | 2 | `backend/app/config.py`, `backend/Dockerfile`, `backend/docker-entrypoint.sh`, `docker-compose.yml` | `PRIVATE_STORAGE_PATH` and its folder, for backend and worker only | SPEC §6: body photos stay out of `/images` |
| 2026-12-19 | 2 | `backend/app/workers/worker.py`, `backend/tests/test_notification_workers.py` | Photo analysis job and its retry cron | Waits for the Mac |
| 2026-12-19 | 2 | `backend/app/api/router.py`, `backend/app/models/__init__.py`, `backend/app/utils/garment_vocabulary.py` | Body profile router and models; `COLOR_HEX` | SPEC §6 |
| 2026-12-19 | 2 | `frontend/app/dashboard/settings/page.tsx` | Measurement form removed, `RulesCard` links to `/dashboard/profile` | Saving the old form would wipe the new fields. On an upstream merge, keep our side |
| 2026-12-19 | 2 | `frontend/app/dashboard/suggest/page.tsx` | Action buttons wrap | Reject was off-screen on a phone |
| 2026-12-19 | 2 | `frontend/lib/api.ts`, `frontend/lib/hooks/query-keys.ts`, `frontend/messages/*/errors.json` | `api.put`, one query key, `NOTHING_TO_ANALYSE` | Body profile page |
| 2026-12-19 | 3 | `backend/app/api/router.py`, `backend/app/models/__init__.py` | Our router for gaps, reuse, essentials and stores; register the models | SPEC §8 to §10 |
| 2026-12-19 | 3 | `backend/app/services/item_service.py` | Restoring an item that was sent for reuse makes it clean again and applies the wash rules | It would stay out of every suggestion |
| 2026-12-19 | 3 | `frontend/components/{sidebar,mobile-sidebar}.tsx`, `frontend/messages/*/nav.json` | Gaps entry | SPEC §8. The phone's bottom bar is full |
| 2026-12-19 | 3 | `frontend/lib/hooks/{query-keys,cache-invalidation}.ts` | Cache keys for the gap report | It refreshes after every item change and wear |
| 2026-12-19 | 3 | `frontend/messages/*/errors.json` | `SHOPPING_ENTRY_NOT_FOUND` | Upstream checks need every error code |
| 2026-12-19 | 3 | `frontend/tests/cache-invalidation.test.ts`, `frontend/tests/item-remove-background.test.tsx` | The new cache key | Follow the changes above |
| 2026-12-19 | 4 | `backend/app/services/ai_service.py` | The key depends on the address (`api_key_for`); `analyze_image(describe=False)` skips the description | One key went to every endpoint; an answer in the shop has to be quick |
| 2026-12-19 | 4 | `backend/app/api/router.py`, `backend/app/models/__init__.py` | Our router and model | SPEC §11 |
| 2026-12-19 | 4 | `frontend/app/dashboard/page.tsx`, `frontend/components/{sidebar,mobile-sidebar}.tsx`, `frontend/messages/*/nav.json` | Shop check button and entry | SPEC §11. The phone's bottom bar is full |
| 2026-12-19 | 4 | `frontend/lib/hooks/query-keys.ts`, `frontend/messages/*/errors.json` | One query key, four `STORE_CHECK_` codes | Upstream checks need every error code |
| 2026-12-21 | 5 | `backend/app/workers/notifications.py` | The 07:00 job sends the outfit made at 22:00 (`pregenerated_outfit`) | SPEC §2: the morning push needs no AI |
| 2026-12-21 | 5 | `backend/app/workers/worker.py` | Cron entry for `pregenerate_outfits` | SPEC §2, §5 |
| 2026-12-21 | 5 | `deploy/docker-compose.build.yml`, `deploy/.env.example` | `backup` service, `BACKUP_DIR`, `BACKUP_KEEP` | SPEC §1 backups |
| 2026-12-21 | 5 | `frontend/app/layout.tsx`, `frontend/app/dashboard/layout.tsx`, `frontend/components/mobile-nav.tsx` | Full screen on iPhone, room for the home indicator | SPEC §1 PWA |
| 2026-12-23 | 6 | `backend/app/config.py` | `TRYON_BASE_URL`, `TRYON_SECONDS_PER_GARMENT` | "See it on me": the Mac's try-on service, local only |
| 2026-12-23 | 6 | `backend/app/api/router.py`, `backend/app/models/__init__.py`, `backend/app/workers/queues.py` | Try-on router and model; `arq:tryon` queue | A render takes minutes and must not hold up tagging |
| 2026-12-23 | 6 | `backend/app/api/health.py` | `tryon` in `/health/features` | The button only shows when the service is set up |
| 2026-12-23 | 6 | `deploy/docker-compose.build.yml`, `deploy/.env.example` | `tryon-worker` service, `TRYON_BASE_URL` | Its own worker, one render at a time |
| 2026-12-23 | 6 | `frontend/app/dashboard/suggest/page.tsx`, `frontend/components/check/check-card.tsx` | "See it on me" under the outfit and on a shop check verdict | Spec §13 phase 6 |
| 2026-12-23 | 6 | `frontend/lib/hooks/{query-keys,use-features}.ts`, `frontend/messages/*/errors.json` | One query key, the `tryon` flag, seven error codes | Upstream checks need every error code |
| 2026-12-23 | 6 | `frontend/app/dashboard/suggest/page.tsx` | "Seen on you" badge in the outfit card header; the occasion goes with a try-on | Saved looks show by themselves |
| 2026-12-23 | 6 | `frontend/components/{sidebar,mobile-sidebar}.tsx`, `frontend/messages/*/nav.json`, `frontend/lib/hooks/query-keys.ts` | My looks entry; query keys for looks | Spec §13 phase 6 |
| 2026-12-23 | 4b | `backend/app/config.py` | `SERPAPI_API_KEY` (a `SecretStr`), `PRICE_SEARCH_MONTHLY_LIMIT`, `PRICE_SEARCH_CACHE_HOURS` | "Find it cheaper online": the key stays on the server |
| 2026-12-23 | 4b | `backend/app/models/__init__.py` | Price search budget and cache models | Alembic has to see them |
| 2026-12-23 | 4b | `deploy/docker-compose.build.yml`, `deploy/.env.example` | `SERPAPI_API_KEY` in the backend env, empty by default | Empty hides the button |
| 2026-12-23 | 4b | `frontend/lib/hooks/query-keys.ts`, `frontend/messages/*/errors.json` | Four query keys, five `PRICE_SEARCH_` codes | Upstream checks need every error code |
| 2026-12-23 | ops | `.gitignore` | Ignore `_setup/`, `deploy/docker-compose.yml`, `deploy/*.bak`, `.DS_Store`, `graphify-out/` | Local notes, live secrets and the generated graph stay out of git |
