# About and features

## Route(s)

- `/about`
- `/features`
- `/features/:module`

**Audience** Anonymous. About checks the landing-page switch and returns to home when the landing is disabled. Module lookup uses the bundled catalogue.

## What the page does

About introduces the project. Features lists modules and links to the corresponding detail pages, with related documentation.

## What changed for 1.0.0 and why

- The landing and feature pages gained the module catalogue so readers can find each area and its details. `c447a11e6`
- The landing and features sections use a continuous layout so they read as a single page. `fb55ec506`

## Backend it talks to

The module catalogue is assembled in the frontend. Shared public chrome can read `GET /config`.

## Source

- [frontend/src/features/hub/LandingGate.tsx](../../frontend/src/features/hub/LandingGate.tsx)
- [frontend/src/features/hub/HubLandingPage.tsx](../../frontend/src/features/hub/HubLandingPage.tsx)
- [frontend/src/features/hub/FeaturesPage.tsx](../../frontend/src/features/hub/FeaturesPage.tsx)
- [frontend/src/features/hub/featuresPage/FeatureModulePage.tsx](../../frontend/src/features/hub/featuresPage/FeatureModulePage.tsx)
