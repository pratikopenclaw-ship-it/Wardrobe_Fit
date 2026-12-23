# Upstream feature requests: what we could build

Read on 23 December 2026 from github.com/Anyesh/wardrowbe: 29 open feature requests, 28 open PRs.
Our own two are #420 (PWA manifest) and #421 (never suggest this combination), both waiting for the
maintainer. Same rules as `CANDIDATES.md`: one feature per branch from `upstream/main`, only after the
maintainer agrees on the issue.

## 1. We already built it, nobody else is on it

| Rank | Issue | What they ask | What we have | Size | Notes |
|---|---|---|---|---|---|
| 1 | #179 | Upgrade instructions that keep the data | OPS.md deploy steps: backup, pull, build, `alembic upgrade head`, restart nginx | S (docs only) | Quick win. Upstream images don't run migrations themselves, which is exactly what trips people up. |
| 2 | #344 | Record condition, keep damaged items out of suggestions | Lifecycle statuses (retired, reuse candidate, reused) that the engine already skips | S–M | Add a "needs repair" status on upstream's path. Never delete anything (our hard rule 4 fits their ask). |
| 3 | #211 | Missing garment types (tights, leggings, watches) | South Asian types, vocabulary tests | S | Combine with our candidate 3. The maintainer moved the vocabulary to one data file (#174), so it's a data change plus 8 languages. |
| 4 | #408 | Personal colour palette that scores each item | Palette from the body profile, palette part of the score | M–L | Upstream version: palette entered by hand, no face photo or AI analysis. |
| 5 | #296 | Standing outfit rules ("no shorts at the office") | Occasions as data: excluded types, colours, formality | M | Their path is the LLM prompt. Rules would have to reach `recommendation.txt`, or be a filter before it. |
| 6 | #56 (part) | Backups | `backup` service with nightly dumps and a restore check | M | Already in CANDIDATES.md. #56 is a grab-bag; open a focused issue first. |

## 2. Free and small, not built yet

| Issue | What they ask | Size | Notes |
|---|---|---|---|
| #357 | Give `BG_REMOVAL_*` settings to the backend too; remove background per image on the item page | S | Compose and settings change plus one button. |
| #318 | Description field for outfits | S | `Outfit.notes` already exists in the model; check whether only the UI is missing. |
| #171 | Hide AI menus and buttons when `AI_INTERNAL_ENABLED=false` | M | Fits our rules-first view. Upstream has `/capabilities` to drive it. |
| #305 | AI outfit headline and tips in the user's language | S–M | Prompt gets the locale; same as the item descriptions done in #206. |
| #165 | Telegram and Pushover notifications | M | Low odds: PR #84 (Discord) has been open for months. |

## 3. Someone already has an open PR (don't duplicate)

| Issue | PR | Note |
|---|---|---|
| #141 try-on | #336 (thisloke) | We have our own try-on; could review theirs and share what we learned. |
| #178, #396 price and cost per wear | #377 (milkoilari) | Our shop check would build on it later. |
| #372 own outfit photo | #410 (milkoilari) | |
| #99 MCP server | #254 | |
| #297 personal API tokens | #202 | |
| #269 en-GB locale | #303 | |
| #345 quantity | none yet | giammo offered to build it; leave it. |

## 4. Not for us

- #138 basic auth: the maintainer prefers OIDC/forward auth and said they'd look into it themselves.
- #91 barcode (outside lookup service), #200 sharing items between family members (large, their
  design), #285 hairstyles, #252 image tags (maintainer's release process), #220 (maintainer's own
  note), #395 shop links (a browser extension already exists), #212 and #329 custom roles (wait for
  the maintainer's design after #174).

## Suggested order

1. #179 upgrade docs: small, no code, builds trust while #420 and #421 wait.
2. #211 garment types, together with our South Asian types.
3. #344 condition / needs repair.
4. #357 background removal settings.

Comment on the issue first and ask whether a PR is welcome, as with #420 and #421.
