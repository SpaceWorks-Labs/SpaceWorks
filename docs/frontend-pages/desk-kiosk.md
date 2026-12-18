# Public desk kiosk

## Route(s)

- `/kiosk/:kioskId`

**Audience** Anonymous / eligible borrower. A non-UUID `kioskId` is a makerspace slug. The desk uses that space’s bootstrap and feature checks.

## What the page does

Browse inventory on a shared screen and put together a request in the adjacent panel. The idle warning lets the visitor keep working. If the screen resets, it ends the person session and clears session storage for the next visitor. The catalogue provides empty, loading and request-error feedback.

## What changed for 1.0.0 and why

- The desk and station paths now share the router in both deployment modes, so a kiosk link resolves consistently. `7a0edf573`
- The kiosk scanner gained explicit condition feedback (G1). `9d4a264aa`

## Backend it talks to

Public makerspace bootstrap, catalogue, categories and request endpoints through `PublicInventoryPage`. Keys include `['tenant-bootstrap', slug]` and `publicInventoryKey`.

## Source

- [frontend/src/features/kiosk/PublicDeskKioskPage.tsx](../../frontend/src/features/kiosk/PublicDeskKioskPage.tsx)
- [frontend/src/kioskRoutes.tsx](../../frontend/src/kioskRoutes.tsx)
