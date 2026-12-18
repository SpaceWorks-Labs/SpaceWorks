# Privacy and terms

## Route(s)

- `/privacy`
- `/terms`
- `/m/:slug/privacy`
- `/m/:slug/terms`

**Audience** Anonymous. Tenant-prefixed legal routes are in the central router. The API resolves the applicable document.

## What the page does

Read the applicable privacy or terms text. The page distinguishes loading, missing text and request failure.

## What changed for 1.0.0 and why

- Legal pages gained explicit condition states as part of the public page pass (G6). `9582c8f0b`

## Backend it talks to

GET `/discover/legal/:slug/` with an optional `space` query. Key `['legal-page', slug, space]`.

## Source

- [frontend/src/features/legal/LegalPage.tsx](../../frontend/src/features/legal/LegalPage.tsx)
