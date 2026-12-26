# platformNotices

Platform announcements, and the screens shown for a paused or removed space.

## Screens

`PausedSpacePage`, `SpaceGoneScreen`, `PausedTenantGate`, `PlatformNoticeBanners`, `SuperadminSpaceGuard`, and `OperatorContact.tsx`
(`PausedCopyHint`: a person can still have a copy of their data, and whom to ask; decision 2365).

## Routes

None of its own; other screens render its components.

## API and query keys

- API modules: `platformNoticesApi.ts`.
- Shared helpers: `publicV1Request`, `useLegalPage` (the operator's imprint).
- `queryKey` roots: `platform-notices`, `public-space-availability`.

## Who can see it

Everyone visiting the space; the superadmin guard applies only in the staff console.
