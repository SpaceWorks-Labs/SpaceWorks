# Help centre

## Route(s)

- `/help`
- `/help/:sectionId`
- `/help/:sectionId/:articleSlug`
- `/m/:slug/help`
- `/m/:slug/help/:sectionId`
- `/m/:slug/help/:sectionId/:articleSlug`

**Audience** Anonymous / signed-in reader. Reader context affects which help material is shown. Tenant-prefixed routes are in the central router.

## What the page does

Browse help by section, open individual articles and follow contextual Help links from the app. An unknown topic has a missing-article view.

## What changed for 1.0.0 and why

- Help links now name their topic so the destination is clear. `b5fddca57`
- Help was included in the production gap pass (FP2-C). `0cc94055a`

## Backend it talks to

The help article catalogue is bundled. The reader query supplies context under `['help', 'reader', sessionContext]`.

## Source

- [frontend/src/features/help/HelpPage.tsx](../../frontend/src/features/help/HelpPage.tsx)
