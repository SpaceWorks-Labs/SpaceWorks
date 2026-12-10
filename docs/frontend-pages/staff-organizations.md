# Organizations, organized events and organization analytics

## Route(s)

- `/admin/organizations`
- `/admin/organized-events`
- `/admin/organization-analytics`

**Audience** Organization participant / superadmin for governance. Central console. The organization flag and deployment mode filter the navigation. Organized events and analytics exclude superadmin and hard-scoped single-tenant origins. Organized events also requires Events to be shipped. See the [console path rules](README.md#staff-console).

## What the page does

Manage eligible organization memberships and linked spaces, review events you organize across venues, and view reports available to the organization. Lists report empty results, loading, denial or failure separately.

## What changed for 1.0.0 and why

- Organization self-service and staff event reads were added so eligible people can manage cross-space work. `12a375b5d`
- Composed organization pages gained publishing controls so an owner can maintain the public page. `0d7b19b79`

## Backend it talks to

Organization and membership endpoints under `/admin/organizations/`, GET `/admin/organized-events/attendance/`, and organization report reads. Keys include `organizedEventKeys.list` and `organizationAnalyticsKeys.report`.

## Source

- [frontend/src/features/staff/panels/OrganizationsPanel.tsx](../../frontend/src/features/staff/panels/OrganizationsPanel.tsx)
- [frontend/src/features/staff/panels/OrganizedEventsPanel.tsx](../../frontend/src/features/staff/panels/OrganizedEventsPanel.tsx)
- [frontend/src/features/staff/panels/OrganizationAnalyticsPanel.tsx](../../frontend/src/features/staff/panels/OrganizationAnalyticsPanel.tsx)
