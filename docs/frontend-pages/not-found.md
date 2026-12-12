# Page not found

## Route(s)

- `*`

**Audience** Anonymous. The catch-all runs when no route matches. A single unknown segment can first go through the handle route.

## What the page does

Shows that the page is missing and offers a route back to the site.

## What changed for 1.0.0 and why

- The not-found page gained a small animation with Patch as part of the 404 treatment. `598f66b2c`

## Backend it talks to

No page-specific API request.

## Source

- [frontend/src/features/NotFoundPage.tsx](../../frontend/src/features/NotFoundPage.tsx)
- [frontend/src/AppRoutes.tsx](../../frontend/src/AppRoutes.tsx)
