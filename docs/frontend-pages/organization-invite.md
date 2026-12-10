# Accept an organization invitation

## Route(s)

- `/organization-invitations/redeem/:token`

**Audience** Invited person. A person must sign in and the invitation token must redeem on the server.

## What the page does

Accept the organization invitation and continue to the granted workspace. Shows missing or invalid invitation, pending and failed or successful redemption.

## What changed for 1.0.0 and why

No user-visible changes since 0.9.3.

## Backend it talks to

POST `/auth/organization-invitations/redeem/`.

## Source

- [frontend/src/features/organizations/OrganizationInvitationRedeemPage.tsx](../../frontend/src/features/organizations/OrganizationInvitationRedeemPage.tsx)
