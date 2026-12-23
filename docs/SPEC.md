# Wardrobe App — Product Spec (v1)

Personal, single-user wardrobe and outfit assistant for Pratik.
Base: fork of **Wardrowbe** (github.com/Anyesh/wardrowbe, MIT): FastAPI + SQLAlchemy async + PostgreSQL 15 + Redis + arq worker, Next.js 14 frontend.
Rule: **extend, don't rewrite.** Reuse Wardrowbe's items, outfits, wear history, weather, notifications and AI pipeline wherever they already do the job.

---

## 1. Users, devices, hosting

| Topic | Decision |
|---|---|
| Users | One (Pratik). No sharing, no public access. |
| Server | Docker Compose in a Debian VM on Proxmox (home lab). |
| Network | Reachable **only over Tailscale**. HTTPS via `tailscale serve` (`*.ts.net` certificate), which the iPhone needs for camera access and "Add to Home Screen". |
| Storage | App DB in Postgres (VM disk). Photos on the NAS (NFS mount into the VM, bind-mounted into containers). |
| Backups | Nightly `pg_dump` and a photo rsync to the NAS, keeping 14 days. One documented restore test. The server moves to India in March 2027, so backups must be easy to restore on a new host. |
| Phone | iPhone 17 Pro Max: PWA added to the home screen (check first whether Wardrowbe's App Store app can point at a self-hosted server; if not, use the PWA). |
| Push | ntfy (self-hosted on Proxmox, or ntfy.sh with a private topic). Self-hosted ntfy needs `upstream-base-url: "https://ntfy.sh"` for instant iOS delivery; verify against the ntfy docs. |
| Login | Phase 0: Tailscale is the boundary, and Wardrowbe dev login is acceptable. Later (optional): OIDC via PocketID/Authentik. |

## 2. AI engine

| Role | Model | Where |
|---|---|---|
| Vision (tag clothes, read body/face photo, in-store photo) | `qwen3-vl:8b-instruct` (default). Upgrade option: `qwen3-vl:30b` (MoE, about 14–16 GB) | Ollama on MacBook Pro M4 Pro, 32 GB |
| Text (ranking, explanations, gap report wording) | `qwen2.5:14b` (already installed) | Same Mac |
| Cloud fallback | None. Decided on 19 December 2026: AI runs on the Mac only | – |
| Last-resort fallback | Rules engine only (no LLM): colour and formality matching | Server |

Connection: `AI_BASE_URL=http://<mac-tailscale-name>:11434/v1`. The Mac's Ollama must listen on the Tailscale interface (`OLLAMA_HOST=0.0.0.0`) and be firewalled to the tailnet.

**Privacy rule (hard requirement, with a test):** body photos, face photos and body measurements are **never** sent to any cloud provider. No cloud provider is set up. Photos from the in-store check are treated as personal too. Enforce this in code with a `privacy_class` on every AI call (`personal` → local only, `garment` → local preferred, cloud allowed).

Parse JSON leniently, validate it with Pydantic, and retry once with a "return only JSON" prompt.

**Mac-asleep strategy:**
- Tagging jobs stay queued in arq and retry with backoff until `GET <mac>/api/tags` answers.
- Tomorrow's outfit is **pre-generated at 22:00** using the weather forecast, while the Mac is likely awake. The 07:00 push only reads the stored result, with no AI needed. If nothing was pre-generated, the rules engine produces the 07:00 suggestion.
- The in-store check asks the Mac. If it does not answer, the user picks type and colour and the rules engine does the rest. The UI shows which engine answered.

## 3. Item model (extend Wardrowbe's item)

Fields to add if missing:
- `category`: top, bottom, outerwear, ethnic_top, ethnic_bottom, ethnic_set, footwear, accessory, innerwear, activewear
- `subcategory`: shirt, t-shirt, polo, sweater, blazer, suit, jeans, chinos, trousers, shorts, kurta, sherwani, nehru_jacket, bandhgala, churidar, dhoti, pyjama, sneakers, formal_shoes, loafers, mojari, belt, watch, ...
- `colors`: list of {hex, name, family, share%}, plus `primary_color_family`
- `pattern`: solid, stripe, check, print, embroidered, textured
- `formality`: 1 (lounge) … 5 (black tie / wedding)
- `occasions`: tags (see §4). AI suggests, user can edit.
- `seasons`, `fabric`, `fit` (slim/regular/relaxed)
- Wash: `wash_limit` (from rules, can override per item), `wears_since_wash`, `care` (machine/hand/dry_clean)
- `status`: clean | worn | laundry | dry_clean | retired | reuse_candidate | reused
- `last_worn_at`, optional `price`, `purchased_at`, `brand`

## 4. Occasions

Top level: **Daily**, **Office**, **Party**, **Date**, **Gym**, **Special function**.
Special function sub-types: **Wedding**, **Sangeet**, **Haldi**, **Mehendi**, **Engagement**, **Puja / Festival** (Ganesh Utsav, Diwali, etc.).

Each occasion is a data row (editable in Settings, not hard-coded):
- `formality_min/max`
- `allowed_categories` (e.g. Haldi/Mehendi prefer ethnic; Office excludes activewear and shorts)
- `preferred_color_families`, `avoid_color_families`
  - Haldi: prefer yellow / mustard / white / cream
  - Mehendi: prefer green / pastel
  - Wedding (as guest): avoid all-black and all-white; prefer jewel tones
  - Puja / Festival: prefer bright or traditional colours, ethnic preferred
- `notes` shown to the user

## 5. Outfit suggestion engine

Pipeline (the rules engine must work with no AI):
1. **Candidates:** items with `status = clean`, matching the occasion's categories and formality, suitable for the weather (Open-Meteo, already in Wardrowbe).
2. **Build combinations:** top + bottom (+ outerwear by temperature) + footwear (+ optional accessory), or an ethnic set + footwear.
3. **Score:**
   - Colour harmony: neutral base + 1 accent, analogous, complementary; penalise clashing pattern + pattern.
   - **Personal palette fit:** bonus for colours in the body profile's `best_colors`, penalty for `avoid_colors`, applied most strongly to items worn near the face (tops).
   - **Body-shape rules** from §6.
   - Occasion colour preferences from §4.
   - Freshness: prefer items not worn recently and items with low wear counts (surface forgotten clothes).
4. **Repeat rules (hard filters):**
   - Office: the same top is not suggested again within **7 days**.
   - The exact same full outfit is not suggested within **14 days**.
   - A **rejected** combination is never suggested again. A rejected item gets a down-weight for that occasion only.
5. **LLM step (optional):** send the top 5 to the text model to re-rank and write one sentence of "why" per outfit.
6. Show the **top 3** with Wear / Reject / Swap item buttons.

Daily: pre-generate the Office (weekday) or Daily (weekend) suggestion at 22:00; push at **07:00 every day** via ntfy, with a link that opens the app.

## 6. Body profile

Inputs (all stored locally, privacy class `personal`):
- Measurements in cm: height, weight (optional), neck, shoulder width, chest, waist, hip, sleeve, inseam. Shoe size (EU and UK/IN).
- One **full-length photo** (front, fitted clothes) and one **face photo in daylight, no filter**.

Derived (vision model plus deterministic maths, editable by the user):
- **Body shape** for men from ratios: shoulder/waist and chest/waist → `inverted_triangle` | `trapezoid` | `rectangle` | `triangle` | `oval`. Show the ratios used.
- **Skin tone** (depth), **undertone** (warm / cool / neutral), **contrast level** (skin vs hair/eyes), and a resulting **seasonal colour palette**.
- `best_colors` (about 12 named colours with hex) and `avoid_colors` (about 6), editable.
- Fit guidance per body shape (e.g. rectangle: structured shoulders, layering; oval: vertical lines, darker bottoms, avoid tight fits at the waist). Stored as a rule table so it feeds the scoring in §5.

The profile can be re-run later (weight changes, new photo).

## 7. Wash tracker

Default wash limits (wears before washing), as an editable table:

| Type | Limit |
|---|---|
| Innerwear, socks, activewear / gym T-shirt | 1 |
| T-shirt, shirt, polo | 3 |
| Kurta | 2 |
| Chinos, trousers | 4 |
| Jeans | 5 |
| Sweater (worn over a layer) | 5 |
| Blazer, suit jacket | 10, then dry clean |
| Sherwani, heavy ethnic set | 1 event, then dry clean |
| Jacket, coat | 0 = seasonal (manual) |

- **Climate profile:** `temperate` (Berlin, ×1.0) and `hot_humid` (Mumbai, ×0.6, rounded, minimum 1). Switching region in Settings switches climate. The Mumbai values are a placeholder to tune later.
- "I wore this outfit" increments `wears_since_wash` on every item. When an item reaches its limit, status becomes `laundry` (or `dry_clean` by care type) and it drops out of suggestions.
- **Laundry view:** basket list, with "Washed" (single or bulk) resetting the counter to 0 and the status to clean. Show "wears left" on every item card.
- Optional: a weekly ntfy reminder when the basket has 8 or more items.

## 8. Wardrobe gap analysis (shopping suggestions)

A report page, refreshed on demand:
1. **Outfit coverage per occasion:** how many valid outfits exist for each occasion. Flag any occasion with fewer than 5.
2. **Palette gaps:** colours from `best_colors` missing in the core categories (shirts, trousers, knitwear, kurtas).
3. **Essentials checklist** (editable): white shirt, light-blue shirt, navy blazer, grey trousers, dark indigo jeans, beige chinos, plain white and navy T-shirts, white sneakers, brown leather shoes, black formal shoes, brown and black belts, a neutral kurta set, a Nehru jacket, an ethnic set suitable for a wedding, a winter coat.
4. For each gap, show a **reason**, the **number of new outfits it would unlock** (simulate adding a virtual item), and **shop links** (§10).

## 9. Reuse candidates ("doesn't match anything")

For each item compute `compatibility_count` = the number of valid outfits (any occasion) it can be part of with the current wardrobe.
Flag as `reuse_candidate` when **all** of these hold:
- `compatibility_count` < 2, **and**
- not worn in the last 120 days (or never worn), **and**
- (optional boost) its primary colour is in `avoid_colors`.

Show these with the reason and "what you would need to buy to make it work" (a cheaper alternative to discarding). The user chooses **Keep** (snooze 90 days) or **Send for reuse** (status `reused`, kept in history). Never delete automatically.

## 10. Stores and shop links

Only official brand stores and major legitimate retailers. Links are **store search URLs** built from the gap (e.g. "navy chinos slim"), not individual product pages, which go stale. The store list is a data table: name, country (DE/IN), search URL template, categories (western/ethnic/footwear), active flag.

Seed list (verify every template returns a results page before shipping):
- **Germany (DE):** Zalando, About You, H&M DE, Uniqlo DE, Zara DE, C&A, Peek & Cloppenburg, Amazon.de
- **India (IN):** Myntra, Ajio, Tata CLiQ, Nykaa Fashion, Amazon.in, Manyavar (ethnic), Fabindia (ethnic), Louis Philippe, Van Heusen, Allen Solly, Raymond, Uniqlo IN, H&M IN

Settings: `active_region` = DE now. Allow viewing both, with DE first until the move and IN after.

## 11. In-store check ("should I buy this?")

Flow on the phone: camera → photo of the item (plus optional price and size) → result in under 30 s when the Mac is online.
1. Vision-tag the photo (same schema as §3). Privacy class `personal` for every photo: local AI only. With the "I'm in this photo" switch on (mirror photos), buying needs a photo of the item alone. If no AI answers, the user picks type and colour and the rules do the rest.
2. Compute:
   - **Duplicate check:** existing items with the same subcategory and a similar colour (ΔE < 10 in Lab). Show thumbnails.
   - **New outfits unlocked:** simulate adding the item and count new valid outfits per occasion.
   - **Palette fit:** in `best_colors`, neutral, or in `avoid_colors`.
   - **Body-shape fit** notes.
   - **Fills a gap?** Does it match an open item in §8?
   - **Cost per wear** estimate if a price is given (price ÷ expected wears in a year).
3. Verdict: **Buy** / **Maybe** / **Skip** with 2–4 bullet reasons and which engine answered (local / rules).
4. If bought: "Add to wardrobe" converts the check into an item without re-upload.
5. Outcome (Phase 4b): **Bought**, **Didn't buy** (optional reason: too expensive, didn't fit, don't need it, found it cheaper, other with free text) or **Open**. **Cancel** deletes the check and its photo after a confirm. History filters by outcome. The price can be added or changed after the verdict, in the region's currency.
6. **Find it cheaper online** (Phase 4b): a search phrase made from the tags (colour, fit, material, garment, men), shown in an editable box. SerpApi Google Shopping, country and language from the active region (German words for DE, English for IN). Only the phrase and the country leave home, never a photo; this is a text search, not AI, so it is allowed under the no-cloud-AI rule. A check with "I'm in this photo" on is only searched with words the user changed. Offers from the stores table come first, marked trusted; the rest are in "other shops". Offers in another currency are left out. These are live results, kept for 24 hours (and the last search on the check, with its date), so §10's rule against stored product links still holds. Budget: 230 searches a month (the free plan has 250); a repeat within 24 hours uses no search. Without `SERPAPI_API_KEY` the button is hidden.

## 12. Non-goals for v1

Multiple users, social features, price tracking or scraping, and native iOS app development.

Virtual try-on is no longer a non-goal (Phase 6). It shows colour and style, not real size or fit.

## 13. Phases

0. Fork, run and audit on Proxmox via Tailscale; connect to the Mac's Ollama
1. Item schema extensions, occasions, wash tracker
2. Body profile, palette and body-shape rules, scoring engine and repeat rules
3. Gap analysis, store links, reuse candidates
4. In-store check, local AI only
   - 4b: outcome buttons (bought / not bought / cancel), price after the verdict, "find it cheaper online"
5. 22:00 pre-generation, 07:00 ntfy push, backups and restore test, PWA polish
6. Virtual try-on
   - 6a: virtual try-on quick test on the Mac, no deploy
   - 6b: "See it on me" feature, only if 6a looks good, body photos local only
