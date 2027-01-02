# Spaces directory

## Route(s)

- `/spaces`

**Audience** Anonymous. Public directory entries only.

## What the page does

Search or browse public spaces and open a space’s site. The list distinguishes a search with no matches from loading or a failed request.

## What changed for 1.0.0 and why

- The directory became the central homepage destination on deployments with several public spaces so visitors can choose one. `3a2d57ca9`

## Backend it talks to

GET `/public/makerspaces/` via `usePublicMakerspaces` and `publicMakerspacesKey`.

## Source

- [frontend/src/features/discover/spaces/SpacesPage.tsx](../../frontend/src/features/discover/spaces/SpacesPage.tsx)
- [frontend/src/features/inventory/usePublicInventory.ts](../../frontend/src/features/inventory/usePublicInventory.ts)
