# staff

The staff console: the shell, navigation, permissions and every staff panel that does not live in another feature.

## Screens

Main components: `BookingStaffInvitePage`, `EventStaffInvitePage`, `ResetPasswordPage`, `StaffApp`,
`AccountLimitedPage`, `AccountabilityPanel`, `ActivityPage`, `AdaptersScreen`, `AdmissionPanel`, `AdmissionWorkspace`,
`AllJobsScreen`, `AnalyticsPanel`, `ApiClientsPanel`, `AreaOverviewPage`. 997 smaller components sit beside them.

## Routes

- `/admin/*`: `StaffApp`
- `/guest-admin/*`: `StaffApp`
- `/reset-password`: `ResetPasswordPage`
- `/staff/booking-invite`: `BookingStaffInvitePage`
- `/staff/event-invite`: `EventStaffInvitePage`
- `/superadmin`: `SuperadminPage`

Inside the console each tab has its own path under `/admin`. The tab keys are: `platform-dashboard`,
`platform-spaces`, `platform-inbox`, `platform-access`, `platform-security`, `platform-data`, `platform-limits`,
`usage`, `dashboard`, `decisions`, `notifications`, `channels`, `requests`, `direct`, `handover`, `inventory`,
`needsfix`, `categories`, `machines`, `events`, `organized`, `granted`, `bookings`, `members`, `cards`, `tobuy`,
`transfers`, `stocktake`, `containers`, `ledger`, `reports`, `accountability`, `warranty`, `bulk`, `qr`, `scanner`,
`api`, `settings`, `security`, `emailtemplates`, `users`, `platform`, `audit`, `devices`, `email-logs`, `payments`,
`refunds`, `finance`, `organizations`, `organization-analytics`, `modules`, `exports`, `backups`, `migration`,
`consumables`, `repairs`, `incidents`, `schedule`, `shop`, `donations`, `analytics`, `platform-analytics`.

## API and query keys

- API modules: `allowances/allowancesApi.ts`, `analytics/analyticsApi.ts`, `analytics/grafanaApi.ts`,
`analytics/telemetryApi.ts`, `apiClientsApi.ts`, `areaOverview/areaOverviewApi.ts`, `areaPayments/areaPaymentsApi.ts`,
`backupApi.ts`, `bookingBroadcastsApi.ts`, `bookingPassApi.ts`, `bookingQueueApi.ts`, `bookingReportsApi.ts` and 133
more.
- Shared helpers: `staffRequest`, `staffRequestBlob`, `isSurfaceOff`, `downloadStaffFile`, `fetchMe`,
`refreshAccessToken`.
- `queryKey` roots: `staff`, `makerspace-settings`, `events`, `makerspaces`, `event`, `members`, `operations-report`,
`booking-space`, `member`, `bookings`, `dashboard`, `audit`, `booking-queue`, `procurement` and 259 more.
- Invalidates: `staff`, `makerspace-settings`, `makerspaces`, `events`, `member`, `operations-report`, `members`,
`bookings`, `dashboard`, `event` and 129 more.

## Who can see it

Staff. `staffAccess.ts` decides tabs by action and `staffTabs.ts` removes tabs whose module or switch is off.
