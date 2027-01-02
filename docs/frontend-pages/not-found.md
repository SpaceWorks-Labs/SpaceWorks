# Page not found

## Route(s)

- `*`

**Audience** Anonymous. The catch-all runs when no route matches. A single unknown segment can first go through the handle route.

## What the page does

Shows that the page is missing and offers a route back to the site.

## What changed for 1.0.0 and why

- The not-found page gained a small animation with Patch as part of the 404 treatment. `598f66b2c`
- 2027-01-01: Woku replaces Patch. He stands as lost-page until the pointer first moves, then walks after it (decision DS-17).

## Backend it talks to

No page-specific API request.

## Source

- [frontend/src/features/NotFoundPage.tsx](../../frontend/src/features/NotFoundPage.tsx)
- [frontend/src/AppRoutes.tsx](../../frontend/src/AppRoutes.tsx)
