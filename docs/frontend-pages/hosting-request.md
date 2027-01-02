# Managed hosting application, invitation and status

## Route(s)

- `/hosting`
- `/hosting/invite`
- `/hosting/request`

**Audience** Anonymous / applicant with link. These routes are central. Public request availability comes from deployment configuration. Invitation and status flows require their respective tokens.

## What the page does

Apply for hosting, open an invitation or check a request and resubmit when asked. Forms show submission progress, errors and acknowledgement. A missing or refused link shows an unavailable state.

## What changed for 1.0.0 and why

- Hosting request flows were completed alongside deployment warnings so applicants and operators can handle unavailable or incomplete setup (FP2 A/E). `c0ba4c3f5`

## Backend it talks to

GET `/config`. POST `/public/hosting/requests`, `/public/hosting/requests/open`, `/public/hosting/requests/resubmit`, `/public/hosting/invitations/resolve` and `/public/hosting/invitations/submit`. The configuration key starts `['public-config', 'hosting']`.

## Source

- [frontend/src/features/hosting/HostingRequestPage.tsx](../../frontend/src/features/hosting/HostingRequestPage.tsx)
- [frontend/src/features/hosting/HostingInvitePage.tsx](../../frontend/src/features/hosting/HostingInvitePage.tsx)
- [frontend/src/features/hosting/HostingRequestStatusPage.tsx](../../frontend/src/features/hosting/HostingRequestStatusPage.tsx)
