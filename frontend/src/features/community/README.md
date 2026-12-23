# community

Lost and found, space notices, volunteer hours, guardian consent and joining a makerspace.

## Screens

Main components: `GuardianConsentPanel`, `GuardianTermsPanel`, `LostFoundDesk`, `MemberPausePanel`, `MinorsDesk`,
`NoticeDesk`, `PauseDesk`, `CommunityPolicySettings`, `GuestWaiverSettings`, `JoinButton`, `MemberCommunityArea`,
`MemberLostFound`, `MinorConsentHistory`, `NoticeForm`. 12 smaller components sit beside them.

## Routes

None of its own; other screens render its components.

## API and query keys

- API modules: `api.ts`, `lostFound/api.ts`, `notices/api.ts`, `pause/api.ts`.
- Shared helpers: `memberRequest`, `staffRequest`, `memberRequestBlob`, `staffRequestBlob`, `tenantPublicRequest`,
`tenantPublicRequestBlob`.
- `queryKey` roots: `members`, `member`, `payments`.
- Invalidates: `members`, `member`, `payments`.

## Who can see it

Members in the member area; the desks appear to staff who manage members.
