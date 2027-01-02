# payments

Shared money pieces: price preview, price-changed notice, next payment step and documents.

## Screens

`IncludedHoursLine`, `PayNextStep`, `PaymentDocuments`, `PriceChangedNotice`, `PricePreview`.

## Routes

None of its own; other screens render its components.

## API and query keys

- Shared helpers: `memberRequest`, `memberRequestBlob`, `staffRequest`, `staffRequestBlob`, `tenantPublicRequest`.
- `queryKey` roots: `pricing-quote`, `payment-documents`.
- Invalidates: `pricing-quote`.

## Who can see it

No route of its own; booking, job, loan and member screens use it.
