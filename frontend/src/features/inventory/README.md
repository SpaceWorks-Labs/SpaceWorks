# inventory

The public catalogue, item pages, borrow requests and self-checkout, and the public event and machine lists.

## Screens

Main components: `PublicEventDetailPage`, `PublicEventFeedbackPage`, `PublicEventsPage`, `PublicItemPage`,
`PublicMachinesPage`, `PublicSelfCheckoutPage`, `PublicInventoryRoute`, `PublicInventoryPage`, `PublicRequestPanel`,
`PublicToolScanPanel`, `AvailabilityBadge`, `BorrowRequestCard`, `ConsumableKitPlan`, `ContactFields`. 16 smaller
components sit beside them.

## Routes

- `/checkout`: `PublicSelfCheckoutPage`
- `/events`: `PublicEventsPage`
- `/events/:publicToken`: `PublicEventDetailPage`
- `/events/:publicToken/feedback`: `PublicEventFeedbackPage`
- `/inventory`: `PublicInventoryRoute`
- `/items/:itemId`: `PublicItemPage`
- `/machines`: `PublicMachinesPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `api.ts`, `equipmentKitsApi.ts`, `selfCheckoutApi.ts`, `waitlistApi.ts`.
- Shared helpers: `tenantPublicRequest`, `memberRequest`, `staffRequest`, `getAccessToken`, `refreshAccessToken`,
`apiGet`.
- `queryKey` roots: `member`, `contextual-intake`, `event-organization-eligibility`, `public-event`, `public-events`,
`equipment-kits`, `kit-checklist-preview`, `machine-intake`, `public-categories`, `public-event-feedback`,
`public-inventory`, `public-inventory-detail`, `public-machines`, `public-makerspaces` and 1 more.
- Invalidates: `member`, `event-organization-eligibility`, `public-event`, `public-events`.

## Who can see it

Public. Sending a request needs a signed-in member; self-checkout only when the space allows it.
