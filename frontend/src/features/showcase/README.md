# showcase

Member projects and the skills directory.

## Screens

`MyProjects`, `ProjectCard`, `ProjectEditorDialog`, `ProjectMedia`, `ProjectNotices`, `ProjectTeam`,
`ProjectsGallery`, `SafeMarkdown`, `ShowcaseTabs`, `SkillsDirectory`.

## Routes

None of its own; other screens render its components.

## API and query keys

- API modules: `api.ts`, `noticesApi.ts`.
- Shared helpers: `memberRequest`, `staffRequest`.
- `queryKey` roots: `member`, `staff`.
- Invalidates: `member`, `staff`.

## Who can see it

Signed-in members; owners edit their own projects.
