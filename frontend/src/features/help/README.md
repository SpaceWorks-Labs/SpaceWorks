# help

The help centre: guide articles for each role, search, and the Help links on staff screens.

## Screens

`HelpPage`, `HelpArticleBody`, `HelpArticleView`, `HelpIndex`, `HelpLink`, `PageHelp`.

## Routes

- `/help`: `HelpPage`
- `/help/:sectionId`: `HelpPage`
- `/help/:sectionId/:articleSlug`: `HelpPage`

## API and query keys

- Shared helpers: `fetchMe`, `refreshAccessToken`.
- `queryKey` roots: `help`.

## Who can see it

Public at `/help`; articles are filtered by role and by what the space has switched on.
