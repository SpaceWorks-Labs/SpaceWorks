# platformNotices

Platform announcements, and the screens shown for a paused or removed space.

## Screens

`PausedSpacePage`, `SpaceGoneScreen`, `PausedTenantGate`, `PlatformNoticeBanners`, `SuperadminSpaceGuard`.

## Routes

None of its own; other screens render its components.

## API and query keys

- API modules: `platformNoticesApi.ts`.
- Shared helpers: `publicV1Request`.
- `queryKey` roots: `platform-notices`, `public-space-availability`.

## Who can see it

Everyone visiting the space; the superadmin guard applies only in the staff console.
