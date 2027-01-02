# Event programme workspace

## Route(s)

- `/events/:publicToken/programme/*`
- `/m/:slug/events/:publicToken/programme/*`

**Audience** Signed-in event participant. `ProgrammeAccess` checks the person session. Event context supplies entry rights and determines which sections are available. The routed suffixes are `application`, `team`, `finder`, `project`, `contribute`, `help`, `office-hours`, `sharing` and `presentation`.

## What the page does

Use Application and RSVP, Your team, Team finder, Project and files, Contribute, Mentor help, Office hours, Sharing and résumé, and Badge and public cards when offered. The page shows loading or a reason a section is unavailable. The event context controls the available actions.

## What changed for 1.0.0 and why

- Programme tools gained direct routes with loading, empty and error feedback so participants can resume each task. `8da13de1a`
- Events without teams gained drop-in mentor help and office hours (#128 C-36). `64d26e300`
- Certificate sharing and export options were added so participants can use their issued documents. `9e09d1588`

## Backend it talks to

GET `/public/event-programmes/:publicToken/context/`. Workspaces use member endpoints under `/member/makerspaces/:id/events/:eventId/`. Keys include `programmeKey(scope, surface)` and `['programme-account', host]`.

## Source

- [frontend/src/features/events/programme/EventProgrammePage.tsx](../../frontend/src/features/events/programme/EventProgrammePage.tsx)
- [frontend/src/features/events/programme/ProgrammeRoutes.tsx](../../frontend/src/features/events/programme/ProgrammeRoutes.tsx)
- [frontend/src/features/events/programme/ProgrammeAccess.tsx](../../frontend/src/features/events/programme/ProgrammeAccess.tsx)
- [frontend/src/features/events/programme/routeNames.ts](../../frontend/src/features/events/programme/routeNames.ts)
