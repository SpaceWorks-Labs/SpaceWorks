# Platform analytics

## Route(s)

- `/admin/platform-analytics`

**Audience** Platform superadmin. Multi-space console, using platform analytics scope. See the [console path rules](README.md#staff-console).

## What the page does

Open platform dashboards when configured. The page shows unavailable or missing connections independently of loading and failed reads.

## What changed for 1.0.0 and why

- Web and app usage panels were added to the staff screen batch so operators can inspect traffic across both clients. `f401ca031`

## Backend it talks to

GET `/admin/platform/metabase`, `/connection` and `/dashboards/:dashboardId/embed` under that path. Grafana uses its separate client. Keys `analyticsKeys.summary(scope)` and `analyticsKeys.connection(scope)`.

## Source

- [frontend/src/features/staff/analytics/AnalyticsPanel.tsx](../../frontend/src/features/staff/analytics/AnalyticsPanel.tsx)
- [frontend/src/features/staff/analytics/analyticsApi.ts](../../frontend/src/features/staff/analytics/analyticsApi.ts)
