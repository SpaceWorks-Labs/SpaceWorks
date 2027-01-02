# Inventory catalogue and item detail

## Route(s)

- `/inventory`
- `/m/:slug/inventory`
- `/items/:itemId`
- `/m/:slug/items/:itemId`

**Audience** Anonymous / eligible borrower. Public inventory is served through the tenant’s public configuration. Submitting a request uses the space’s account or verified-contact rules.

## What the page does

Browse searchable inventory, open an item and start a request. An item can offer a waitlist when enabled. Availability text follows the item’s public visibility settings. The catalogue separates loading, empty search results and request errors.

## What changed for 1.0.0 and why

- The request flow carries the selected item and quantity through sign-in so borrowers can resume their request. `3a2d57ca9`
- Waitlists and pickup windows were added to give borrowers an option when stock is unavailable and a time to collect it (L12b). `9e642a266`

## Backend it talks to

GET `/public/:slug/inventory/`, item detail at `/public/:slug/inventory/:id/` and `/public/:slug/inventory/categories/`. Request forms can call `/public/:slug/requests` and `/public/:slug/requests/email-code`. Keys include `publicInventoryKey` and `['public-inventory-detail', slug, id]`.

## Source

- [frontend/src/features/inventory/PublicInventoryRoute.tsx](../../frontend/src/features/inventory/PublicInventoryRoute.tsx)
- [frontend/src/features/inventory/PublicItemPage.tsx](../../frontend/src/features/inventory/PublicItemPage.tsx)
- [frontend/src/features/inventory/usePublicInventory.ts](../../frontend/src/features/inventory/usePublicInventory.ts)
