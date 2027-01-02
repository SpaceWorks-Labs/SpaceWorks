# Self-checkout and return

## Route(s)

- `/checkout`
- `/m/:slug/checkout`

**Audience** Anonymous entry / eligible borrower. The page checks `inventory.self_checkout`. Borrowing in an account-less space also needs `inventory.contact_self_checkout` and a verified contact. Returns have their own admission path.

## What the page does

Scan an eligible tool, follow the issue or return steps and attach evidence. Return includes a remark. The page shows scanner and submission failures, pending work and completion. A refused operation displays its reason.

## What changed for 1.0.0 and why

- Scanner, evidence and checkout states now reflect the actual outcome so the borrower can distinguish a refusal from a failed upload or unfinished handover. `3312074ff`

## Backend it talks to

POST `/public/:slug/tools/evidence-url`, `/public/:slug/tools/checkout` and `/public/:slug/tools/return`. Without an account, the photo URL needs the emailed code (`email_code`); it is checked there and spent by the checkout or return. The file uploads to the presigned destination. Kit previews use `/public/:slug/tools/checklist` and `['kit-checklist-preview', path, token]`.

## Source

- [frontend/src/features/inventory/PublicSelfCheckoutPage.tsx](../../frontend/src/features/inventory/PublicSelfCheckoutPage.tsx)
- [frontend/src/features/inventory/selfCheckoutApi.ts](../../frontend/src/features/inventory/selfCheckoutApi.ts)
