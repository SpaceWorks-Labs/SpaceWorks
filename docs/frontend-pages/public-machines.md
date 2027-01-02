# Public machines list

## Route(s)

- `/machines`
- `/m/:slug/machines`

**Audience** Anonymous. The page reads the tenant’s machine visibility and detail settings. Starting a service job depends on its separate capability.

## What the page does

Browse the space’s public machines and available actions. The page can link to the common job form. It shows loading, empty and unavailable states. Where the space publishes it, a machine says whether access has to be given first or it is open to all members (`training_required` on the wire, from `machines/access_grants.py`); it never says who has access.

## What changed for 1.0.0 and why

- The common job form became the entry point for requesting machine work (L12a). `cea95624e`
- The machines page gained an explicit title so it is easier to identify (#170, #205). `aca724c1d`

## Backend it talks to

GET `/public/:slug/machines` and, where job requests are available, `/public/:slug/machine-jobs/types`. Keys `['public-machines', slug, detailEnabled, page]` and `jobKeys.types(slug)`.

## Source

- [frontend/src/features/inventory/PublicMachinesPage.tsx](../../frontend/src/features/inventory/PublicMachinesPage.tsx)
- [frontend/src/features/machine-jobs/api.ts](../../frontend/src/features/machine-jobs/api.ts)
