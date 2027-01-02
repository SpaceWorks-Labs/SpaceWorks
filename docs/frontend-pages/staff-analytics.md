# Space analytics

## Route(s)

- `/admin/analytics`
- `/m/:slug/admin/analytics`

**Audience** Staff. Superadmin, `view_analytics` or `manage_makerspace`, with `analytics`. See the [console path rules](README.md#staff-console).

## What the page does

Open available dashboards for the space. Connection and embed state distinguish unavailable or unconfigured analytics from loading or a failed read.

## What changed for 1.0.0 and why

- Metric labels use words and omit a repeated space ID so the dashboard is easier to scan. `d91adad47`

## Backend it talks to

GET `/admin/makerspaces/:id/metabase`, `/connection` and `/dashboards/:dashboardId/embed` under that path. Grafana uses its separate client. Keys `analyticsKeys.summary(scope)`, `analyticsKeys.connection(scope)` and the embed query.

## Source

- [frontend/src/features/staff/analytics/AnalyticsPanel.tsx](../../frontend/src/features/staff/analytics/AnalyticsPanel.tsx)
- [frontend/src/features/staff/analytics/analyticsApi.ts](../../frontend/src/features/staff/analytics/analyticsApi.ts)
