# Draft issue: never suggest this combination again

Paste each section into the matching field of the "Feature Request" form on github.com/Anyesh/wardrowbe/issues/new/choose. Not posted yet.

**Title:** `[Feature]: "Never suggest this combination again", separate from dismiss`

**Feature Area:** AI/Outfit Recommendations

**How important is this feature to you?** Important

**Contribution:** [x] I would be willing to help implement this feature

---

### Problem Statement

Some combinations just don't work for me: a shirt and trousers that clash, or two items I'd never wear together. Dismissing the outfit doesn't stop it from coming back. As far as I can read the code, dismissing blocks those items for that occasion for the rest of the day and nudges the learned scores down, so the same pairing can be suggested again tomorrow.

On #149 you explained that dismiss means "dismiss and discourage", not "remove or blacklist", and I think that's the right default. What's missing is a way to say "never this exact set of items again" when I mean it.

I also noticed `user_preferences.excluded_combinations` already exists in the model and in the preference service, but nothing reads it yet.

### Proposed Solution

- Next to dismiss on a suggested outfit, a second choice: "Never suggest this combination again". Dismiss keeps working exactly as it does now.
- That choice stores the outfit's item ids (sorted, so order doesn't matter) in the existing `excluded_combinations`.
- After the AI answers, the recommendation service drops any outfit whose item set matches a stored entry, then handles the gap the same way it handles an unusable outfit today (ask again, or return fewer options).
- Only the exact set is blocked. A different shirt with the same trousers can still be suggested.
- Settings → Preferences gets a short list of blocked combinations with thumbnails and a remove button, so a mistake can be undone.
- Tests: blocked sets are never returned; the order of item ids doesn't matter; removing an entry allows the set again; dismiss on its own changes nothing it doesn't change today. Strings in all 8 languages.

No migration should be needed, since the column is already there.

I built something like this in my fork (on top of a different, rules-based suggestion path) and have used it daily since 19 December. Blocking the exact set and nothing more has been the right level: it removes the few pairings I keep getting without making suggestions feel thin.

### Alternatives Considered

- Making dismiss permanent. That changes what dismiss means for everyone, and you already decided against it on #149.
- "Never suggest this item" (`excluded_item_ids`) already exists, but it's too strong: usually both items are fine, just not together.
- A note to the AI saying "don't pair X with Y". The model doesn't always follow it, and it has no undo.

### Additional Context

Should a blocked combination expire (for example after a season), or stay until removed? I'd keep it until removed, but I'm happy to follow your preference.
