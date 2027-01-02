# cards

The public card check, card preview and print jobs, and staff photo capture.

## Screens

`CardVerifyPage`, `VerifyStaffPanel`, `ApprovalLevelSelect`, `CardRoutes`, `DeskPrintDialog`, `SheetPreviewDialog`,
`StaffPhotoDialog`.

## Routes

- `/verify/c/:token`: `CardVerifyPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- Shared helpers: `staffRequest`, `publicV1Request`, `staffRequestBlob`, `getAccessToken`, `refreshAccessToken`.
- `queryKey` roots: `card-jobs`, `card-verify`, `card-verify-staff`.
- Invalidates: `card-jobs`.

## Who can see it

The card check is public. Print jobs and photos are staff tools.
