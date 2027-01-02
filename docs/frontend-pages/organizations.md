# Organization directory and public page

## Route(s)

- `/organizations`
- `/o/:organizationSlug`

**Audience** Anonymous. The directory route is central. The detail page requires a published organization or an authorized preview.

## What the page does

Find organizations in the paginated directory and open their public pages. Published pages can show sections and linked makerspaces. Empty directory results and unavailable organization pages have separate states.

## What changed for 1.0.0 and why

- Organizations gained composed public pages and collections so owners can publish information and associated spaces together. `0d7b19b79`

## Backend it talks to

GET `/public/organizations/` and `/public/organizations/:slug/makerspaces/`. Queries include `directoryKey` and `['public-organization', …]`.

## Source

- [frontend/src/features/organizations/PublicOrganizationDirectory.tsx](../../frontend/src/features/organizations/PublicOrganizationDirectory.tsx)
- [frontend/src/features/organizations/PublicOrganizationPage.tsx](../../frontend/src/features/organizations/PublicOrganizationPage.tsx)
