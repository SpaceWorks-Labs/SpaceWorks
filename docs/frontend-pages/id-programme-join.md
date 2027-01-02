# Join an ID programme

## Route(s)

- `/o/:organizationSlug/ids/:programmeSlug`

**Audience** Anonymous entry / eligible applicant. The public programme must resolve. The page restores the person session and the server checks application requirements.

## What the page does

Read information about the programme and join when eligible. Loading, unavailable programme and application errors have page feedback.

## What changed for 1.0.0 and why

- The programme join page was added so applicants can use a public entry point for ID programmes. `2f5dee520`

## Backend it talks to

GET the public programme at `/public/organizations/:organizationSlug/id-programmes/:programmeSlug` and use its application action. Key `['id-programme-join', organizationSlug, programmeSlug]`.

## Source

- [frontend/src/features/organizations/idProgrammes/JoinPage.tsx](../../frontend/src/features/organizations/idProgrammes/JoinPage.tsx)
- [frontend/src/features/cards/CardRoutes.tsx](../../frontend/src/features/cards/CardRoutes.tsx)
