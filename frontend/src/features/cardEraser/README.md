# cardEraser

Background removal for card photos, one at a time or in bulk, and its provider settings.

## Screens

`CutoutPanel`, `BulkPhotoUploadButton`, `EraserProviderCard`, `PhotoBatchDialog`, `PhotoBatchReview`.

## Routes

None of its own; other screens render its components.

## API and query keys

- API modules: `api.ts`.
- Shared helpers: `memberRequest`, `staffRequest`.
- `queryKey` roots: `audit`.
- Invalidates: `audit`.

## Who can see it

Staff who manage cards, and a member editing their own card photo.
