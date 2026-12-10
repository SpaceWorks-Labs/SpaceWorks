# Member home and join

## Route(s)

- `/member`
- `/m/:slug/member`
- `/member/overview`
- `/m/:slug/member/overview`
- `/member/:memberTab`
- `/m/:slug/member/:memberTab`

**Audience** Anonymous entry / signed-in member. Signed-out visitors see sign-in or join entry. Membership content uses the tenant bootstrap and membership state. Unknown or switched-off tabs fall back to overview.

## What the page does

See admission status, invitations and applicable membership, waiver and activity links. Active members can reach community sections and presence when enabled. The page offers sign-in on an expired session and shows pending or failed reads separately.

## What changed for 1.0.0 and why

- The member home and community screens were updated together for the 1.0.0 member experience. `9da3ac60d`
- Renewal continues for eligible account-only users so they can complete the renewal flow (FP2-B). `05fe8a131`
- The community directory offers retry so members can recover a failed read. `6e2b35ee4`

## Backend it talks to

GET `/memberships/me`, `/auth/me`, `/memberships/invitations`, tenant bootstrap and tenant admission reads. Keys include `['member', 'memberships']` and `['member', slug, 'bootstrap']`.

## Source

- [frontend/src/features/members/MemberArea.tsx](../../frontend/src/features/members/MemberArea.tsx)
- [frontend/src/features/members/MemberPortalTabs.tsx](../../frontend/src/features/members/MemberPortalTabs.tsx)
