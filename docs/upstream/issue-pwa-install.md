# Draft issue: install the web app on the home screen

Paste each section into the matching field of the "Feature Request" form on github.com/Anyesh/wardrowbe/issues/new/choose. Not posted yet.

**Title:** `[Feature]: Web app manifest so "Add to Home Screen" opens Wardrowbe full screen`

**Feature Area:** Mobile/PWA

**How important is this feature to you?** Nice to have

**Contribution:** [x] I would be willing to help implement this feature

---

### Problem Statement

I self-host Wardrowbe and use the web app on my iPhone. When I add it to the home screen, it opens as a normal Safari page with the address bar and toolbar, and the bottom navigation sits under the home indicator. On Android, Chrome doesn't offer to install it.

The icons are all there already (`icon-192.png`, `icon-512.png`, `apple-touch-icon.png` in `frontend/public/`), but there's no web app manifest and no `appleWebApp` metadata, so the browser treats it as a bookmark.

### Proposed Solution

A small change in the frontend, no backend and no new strings:

1. `frontend/app/manifest.ts` (Next.js metadata route) with name and short name `Wardrowbe`, `start_url` and `id` `/dashboard`, `display: standalone`, the existing 192 and 512 icons, and theme and background colours from the current theme.
2. In `frontend/app/layout.tsx`: `appleWebApp: { capable: true, title: 'Wardrowbe' }` in `metadata`, plus `viewportFit: 'cover'` and a light/dark `themeColor` in `viewport`.
3. Bottom padding with `env(safe-area-inset-bottom)` on the mobile nav and on the dashboard's `<main>`, so the bar stays clear of the home indicator when it runs full screen.
4. A test that the manifest points at icons that exist in `public/` and that the layout exports the Apple metadata.

No service worker or offline mode. The app needs the server anyway, and caching API answers would bring its own problems.

I've run this on my own instance since 21 December (iPhone, installed from Safari's home screen option): it opens full screen, the login is kept, and the bottom bar clears the home indicator. It's about 55 lines including the test.

### Alternatives Considered

- The iOS and Android apps. They're good, but some self-hosters can't or don't want to use them, for example with the simple email login, forward auth, or a server only reachable over a VPN.
- Telling people to use Safari's "Add to Home Screen" as it is today. That gives the icon but not full screen, and the bottom bar overlaps the home indicator.
- A full PWA with a service worker. More work and more risk than the problem needs.

### Additional Context

The installed app keeps its own cookies on iOS, separate from Safari, so people have to log in once inside it. That's worth one line in the docs.
