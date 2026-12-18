# Loan kiosk station

## Route(s)

- `/kiosk/:stationToken`
- `/m/:slug/kiosk/:stationToken`

**Audience** Paired station operator. A UUID-shaped value on the short path opens the station shell. The station uses its token and device admission. Records shown offline depend on the local station state.

## What the page does

Open the paired kiosk, scan a tool and work through the handover or return. The station can open its cached shell without a connection. Offline operations and replay outcomes have their own states. It also shows connection and operation failures.

## What changed for 1.0.0 and why

- Kiosk routing now shares the same station and desk definitions across deployment modes. `7a0edf573`
- Scanner and replay feedback reflects the recorded outcome so a failed scan or handover does not look complete. `3312074ff`

## Backend it talks to

Station session, operator lease, work package, evidence and online commands under `/kiosk-stations/:token/`. Replay uses `/kiosk-stations/:token/replay/`.

## Source

- [frontend/src/features/kiosk/KioskStationPage.tsx](../../frontend/src/features/kiosk/KioskStationPage.tsx)
- [frontend/src/App.tsx](../../frontend/src/App.tsx)
- [frontend/src/kioskRoutes.tsx](../../frontend/src/kioskRoutes.tsx)
- [frontend/src/features/kiosk/kioskApi.ts](../../frontend/src/features/kiosk/kioskApi.ts)
- [frontend/src/features/kiosk/kioskReplayApi.ts](../../frontend/src/features/kiosk/kioskReplayApi.ts)
