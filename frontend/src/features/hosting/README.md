# hosting

Applying to host a space on a managed platform, following the application and answering an invitation.

## Screens

`HostingInvitePage`, `HostingRequestPage`, `HostingRequestStatusPage`, `HostingKindChooser`, `HostingRequestFields`,
`HostingResubmitFlow`.

## Routes

- `/hosting`: `HostingRequestPage`
- `/hosting/invite`: `HostingInvitePage`
- `/hosting/request`: `HostingRequestStatusPage`

## API and query keys

- API modules: `hostingApi.ts`.
- Shared helpers: `publicV1Request`, `staffRequest`.
- `queryKey` roots: `hosting-invitations`, `public-config`.
- Invalidates: `hosting-invitations`.

## Who can see it

Public on the central site of a managed platform only.
