# Home

## Route(s)

- `/`
- `/m/:slug`

**Audience** Anonymous. Central / uses LandingGate. A single-tenant / opens the local space. The single-tenant /m/:slug alias checks the slug.

## What the page does

The central home waits for configuration and the public space list. If the product landing is enabled, it appears when the directory is empty or unavailable. A single listed space opens directly. Otherwise the home shows the spaces directory. A space home shows its published sections or an empty publication state. Old booking query links still open bookings when enabled.

## What changed for 1.0.0 and why

- Homepage now follows the number of public spaces so a one-space site opens directly into the space. `3a2d57ca9`
- Space homes gained composed, published sections so owners can manage their public page. `0d7b19b79`

## Backend it talks to

GET `/config`, `/public/makerspaces/` and tenant bootstrap. The landing and directory queries use `['public-config', 'landing']` and `publicMakerspacesKey`. Published sections use the public page query.

## Source

- [frontend/src/features/hub/LandingGate.tsx](../../frontend/src/features/hub/LandingGate.tsx)
- [frontend/src/features/public/FamilyHome.tsx](../../frontend/src/features/public/FamilyHome.tsx)
- [frontend/src/features/public/SingleTenantHome.tsx](../../frontend/src/features/public/SingleTenantHome.tsx)
- [frontend/src/features/public/MakerspacePage.tsx](../../frontend/src/features/public/MakerspacePage.tsx)
- [frontend/src/features/inventory/api.ts](../../frontend/src/features/inventory/api.ts)
