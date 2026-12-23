# profile

A person's profile, its editor, and the public profile page.

## Screens

Main components: `MemberProfilePage`, `ProfileByAccountPage`, `ProfilePhotoPanel`, `PublicProfilePage`,
`VisibilityPanel`, `AchievementsEditor`, `ActivityFields`, `ActivitySection`, `ChooseUsernameGate`,
`ContributionGrid`, `GitHubIdentity`, `GlobalProfileEditor`, `GlobalProfileView`, `HandleField`. 11 smaller components
sit beside them.

## Routes

- `/member/profile`: `MemberProfilePage`
- `/profiles/by-account/:accountId`: `ProfileByAccountPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `accountPhoto/profilePhotoApi.ts`, `edit/achievementsApi.ts`, `edit/profileEditApi.ts`,
`publicProfileApi.ts`, `username/usernameApi.ts`.
- Shared helpers: `memberRequest`, `refreshAccessToken`, `publicV1Request`, `memberRequestBlob`, `logout`.
- `queryKey` roots: `public-profile`, `member`, `status`.
- Invalidates: `public-profile`, `member`.

## Who can see it

Signed-in people edit their own. Others see what the owner chose to share.
