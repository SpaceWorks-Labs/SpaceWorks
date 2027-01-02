# presence

Checking in and out, who is here now, privacy choices and the staff roster.

## Screens

`PresenceNowPage`, `PresencePanel`, `PresenceCheckInSheet`, `PresenceNowBoard`, `PresencePrivacySettings`,
`PresenceRelatedDialog`, `PresenceRenewPrompt`, `PresenceRoster`, `StaffCheckInDialog`.

## Routes

- `/now`: `PresenceNowPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `api.ts`.
- Shared helpers: `staffRequest`, `memberRequest`, `tenantPublicRequest`.
- `queryKey` roots: `presence`.
- Invalidates: `presence`.

## Who can see it

Follows the `presence` module. The "now" page is public when the space shares it; the roster is for staff.
