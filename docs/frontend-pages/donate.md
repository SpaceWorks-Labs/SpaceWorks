# Donate, gift status and pledge

## Route(s)

- `/donate`
- `/donate/campaign/:campaign`
- `/donate/gift/:token`
- `/donate/pledge/:token`
- `/m/:slug/donate`
- `/m/:slug/donate/campaign/:campaign`
- `/m/:slug/donate/gift/:token`
- `/m/:slug/donate/pledge/:token`

**Audience** Anonymous / signed-in giver. New giving depends on the donation charge settings. Gift and pledge views require their corresponding link token.

## What the page does

View current campaigns, start a gift and open gift or pledge status from a link. A gift link can offer eligible checkout or an offline claim. The screens show loading, unavailable and submission states.

## What changed for 1.0.0 and why

- Public giving and gift and pledge pages were added for the donations workflow (L18). `ca8b6a778`
- New giving and online payment controls follow their switches so the page only offers available actions (#184, FE-1). `14992cc18`, `330597803`

## Backend it talks to

Public space giving endpoints in `donationsApi.ts` and `/public/donation-links/:token` with `checkout` or `claim`, plus `/public/pledge-links/:token`. Keys use `donationKeys.page`, `gift` and `pledge`.

## Source

- [frontend/src/features/donations/DonatePage.tsx](../../frontend/src/features/donations/DonatePage.tsx)
- [frontend/src/features/donations/GuestGiftPage.tsx](../../frontend/src/features/donations/GuestGiftPage.tsx)
- [frontend/src/features/donations/GuestPledgePage.tsx](../../frontend/src/features/donations/GuestPledgePage.tsx)
