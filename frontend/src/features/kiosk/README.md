# kiosk

The scanner, the station a space keeps at its desk, the public desk kiosk, and the offline handover queue with its
recovery.

## Screens

`KioskStationPage`, `ScannerPage`, `KioskReplayRecoveryPanel`, `PublicDeskKioskPage`, `KioskOfflineHandover`,
`KioskOnlineHandover`, `KioskOnlineScanner`, `KioskQueueStatus`, `KioskReplayCorrection`, `KioskReplayDetail`,
`KioskReplayResolution`, `KioskUnsavedHandovers`, `StationUnlockForm`.

## Routes

- `/kiosk/:kioskId`: `KioskStationPage` for a station's id, otherwise `PublicDeskKioskPage` for a space's slug
- `/kiosk/:stationToken`: `KioskStationPage`
- `/scanner`: `ScannerPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `kioskApi.ts`, `kioskReplayApi.ts`.
- Shared helpers: `staffRequest`, `logout`.
- `queryKey` roots: `kiosk-replay`, `kiosk-replays`, `direct-loans`.
- Invalidates: `direct-loans`, `kiosk-replay`, `kiosk-replays`.

## Who can see it

A station is unlocked by staff. The desk kiosk is public. Replay recovery is a staff tool.
