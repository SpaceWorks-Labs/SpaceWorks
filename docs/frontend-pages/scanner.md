# Standalone QR scanner

## Route(s)

- `/scanner`
- `/m/:slug/scanner`

**Audience** Anonymous shell / authorized staff lookup. The shell opens directly. `ScannerPage.tsx` sends the lookup with the current session and the server checks which labels the staff role can resolve.

## What the page does

Scan or paste a label. A successful lookup shows the target and lists actions the account can take in the staff console. A failed lookup offers another scan, or retry when the request can recover.

## What changed for 1.0.0 and why

- QR resolution and scanner feedback report the real state so invalid or refused scans do not appear successful. `3312074ff`

## Backend it talks to

POST `/admin/qr/resolve`.

## Source

- [frontend/src/features/kiosk/ScannerPage.tsx](../../frontend/src/features/kiosk/ScannerPage.tsx)
