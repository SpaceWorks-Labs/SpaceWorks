# Members

## Route(s)

- `/admin/members`
- `/m/:slug/admin/members`

**Audience** Staff. `manage_members`, or `view_member_units` or `manage_member_units` for the unit tree. Membership gates the community sections. Presence and Machines gate their own panels. See the [console path rules](README.md#staff-console).

## What the page does

Find people in the roster, view or administer memberships and eligible plans, and manage permitted units or presence. Loading, no matches, unavailable sections and write errors are shown separately.

## What changed for 1.0.0 and why

- Staff-opened terms now follow the membership payment mode so a term records its frozen charge only when appropriate. `3b344d5f9`
- Guest-pass actions gained confirmation and clearer feedback to protect accidental changes. `b2da08ba1`

## Backend it talks to

GET `/admin/memberships?makerspace_id=:id`, plus membership plans, unit tree and presence endpoints. Keys include the roster key and `membershipPlanKeys.plans` and `presenceKeys.roster`.

## Source

- [frontend/src/features/staff/MembersPanel.tsx](../../frontend/src/features/staff/MembersPanel.tsx)
- [frontend/src/features/staff/panels/LimitedPeoplePages.tsx](../../frontend/src/features/staff/panels/LimitedPeoplePages.tsx)
