# Fundraising

## Route(s)

- `/admin/donations`
- `/m/:slug/admin/donations`
- `/admin/donations/:view`
- `/m/:slug/admin/donations/:view`

**Audience** Staff. `manage_donations`, `view_finance` or `manage_makerspace`. Requires `finance.donations` or `finance.sponsors`. Individual areas and writes have narrower checks. See the [console path rules](README.md#staff-console).

## What the page does

See eligible gifts, campaigns, pledges, sponsors and refund cases. Actions follow the user’s scope. Lists distinguish loading, no records and errors.

## What changed for 1.0.0 and why

- Staff giving and sponsor views were added alongside public donations (L18). `ca8b6a778`
- Fundraising is limited to donation money and the giving and sponsor switches default off so the role and modules expose only their own work (CX14). `cb0fc4e88`

## Backend it talks to

`/admin/makerspace/:id/donations`, sponsor endpoints and refund cases filtered to donations. Keys include `donationStaffKeys.campaigns` and the donation refund queue key.

## Source

- [frontend/src/features/staff/sponsors/DonationsArea.tsx](../../frontend/src/features/staff/sponsors/DonationsArea.tsx)
