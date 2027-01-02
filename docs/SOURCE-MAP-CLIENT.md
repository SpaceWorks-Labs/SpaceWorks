# SpaceWorks frontend source map

The backend and shared device source map is in [SOURCE-MAP.md](SOURCE-MAP.md).

Platform monitoring lives in `features/staff/PlatformDashboardPanel.tsx`, with tenant
usage in `TenantUsagePanel.tsx` and hand-written calls/types in `platformMonitoringApi.ts`.
`StaffApp.tsx` admits the global dashboard without a selected tenant; `staffAccess.ts`
and `staffTabs.ts` own its superadmin navigation and the manager usage tab. Once the superadmin
chooses a space, `StaffApp` passes `/auth/me` `superadmin_actions` and `getStaffAccess` shows exactly
that space's Space-Manager tabs beside the platform ones (#115); `useSuperadminSpaceHint.ts` opens a
space from `?context=platform&space=<slug>` (the `/control/` links). `PlatformSpaceComparison.tsx`
pivots platform-usage into a per-space table with totals on the platform dashboard; `PlatformChannelUsage.tsx`
and `panels/ChannelUsagePanel.tsx` show the "Web and app use" channel split (also the space report `channel-usage`).

- `frontend/src/features/inventory/` — public catalog/detail/self-checkout + `ProductCard`/
  `AvailabilityBadge`. `frontend/src/features/staff/` — staff console panels; grouped nav via
  `staffAccess.ts` `TAB_GROUPS`, which does sidebar grouping AND permission derivation (**not**
  `StaffApp.tsx`; module gating and routing are the separate `staffTabs.ts`); capabilities from
  action-based `staffAccess.ts`; payment reconciliation and platform credential panels.
  `MakerspaceProfileSettings.tsx` loads/saves the location and hours profile;
  `MakerspaceHoursEditor.tsx` and `makerspaceProfileForm.ts` own the weekly/exception
  draft. Profile and payment editors refresh each other's shared currency query.
  `paymentAccess.ts` separates receipt recording from waivers and provider refunds;
  `MembersPanel.tsx` and `panels/OperationsReports.tsx` gate money on finance actions.
  `frontend/src/features/auth/` + `members/MemberAuthPanel.tsx` — provider-config-driven social/member auth.
  `frontend/src/features/printing|bookings|forms|...` — feature slices. `frontend/src/lib/`,
  `components/ui/`, `types/`, `generated/api.ts`.
- `frontend/src/features/events/OrganizationEventAdmission.tsx` — signed-in account identity,
  private per-account/event eligibility query, sign-in/error/loading states and current host consent.
  `features/staff/EventOrganizationAudience.tsx` explains live candidates and offers explicit
  target-import review; event/series pickers are feature gated and roster eligibility is advisory.
- `frontend/src/features/events/` — the standalone anonymous PIN-station route. Its
  `EventCheckInStationPage.tsx` exchanges the event-scoped PIN, then reuses the offline roster/sync API,
  IndexedDB state and operator UI owned by `features/staff/eventCheckInOfflineApi.ts`,
  `eventCheckInOfflineStore.ts` and `OfflineCheckInOperator.tsx`.
  `MemberEventTicketPage.tsx` owns private ticket details, PNG downloads and calendar links.
  Staff `EventRegistrationAnswers.tsx` and `eventToolsApi.ts` own answer drafts/mutations and
  cancellation undo; `EventFeedbackPanel.tsx` offers the server's feedback starter templates.
- `frontend/src/features/kiosk/` — Station shell, selected offline handover and queue status.
  `offlineQueueStore.ts`/`offlineQueueDb.ts` own atomic encrypted work/commands/evidence,
  cross-context locks, caps and expiry; `offlineEvidence.ts` owns pixel normalization.
  `replayPolicy.ts` owns scheduling/backoff and typed authority/domain distinctions.
  `frontend/src/lib/encryptedIndexedDb.ts` supplies storage/crypto mechanics shared
  with the legacy event adapter, whose database/wire format remains unchanged.
  `frontend/src/sw.ts` owns kiosk app-shell fetch policy and opportunistic encrypted
  Background Sync. `frontend/scripts/kiosk-pwa.ts` bundles it through Vite and injects
  final asset revisions; `verify-pwa-build.mjs` checks emitted artifacts. Static
  `public/sw.js` is removed. The offline rules live in `docs/KIOSK-OFFLINE.md`.
  Failed handover recovery lives in `hardware_requests/replay_recovery_*` and
  `features/kiosk/KioskReplay*`; its review, correction and retention contract is
  documented in `docs/KIOSK-RECOVERY.md`. `operations/e2e_kiosk_seed.py` supplies
  isolated real-workflow fixtures; `dev.sh e2e` runs Playwright against a production preview.
- `frontend/src/features/organizations/` — public organization presentation and invitation redemption:
  `PublicOrganizationPage.tsx` renders the public profile and paginated cross-makerspace event catalogue,
  `OrganizationInvitationRedeemPage.tsx` binds a single-use invitation after member sign-in, and
  `publicOrganizationsApi.ts` owns their TanStack Query keys and public API calls. Staff profile,
  membership, invitation and event-organizer controls remain under `frontend/src/features/staff/`.

Tenant branding lives in `frontend/src/lib/brandColours.ts` (WCAG maths, both-mode
foreground/interaction/ink/tint derivation) and `useTenantBranding.ts` (page-scoped
variables). `features/staff/MakerspaceThemeSettings.tsx` is the per-space colour screen
(audience-grouped surfaces from `lib/colourSurfaces.ts`, presets, picker/hex/eyedropper, light + solid-black
previews in `features/staff/colours/`, `lib/colourFix.ts` fix suggestions) and the audited settings PATCH.
`lib/fixtures/themeContrastCases.json` is the TS/Python contrast parity fixture. `src/styles/components.css` owns the shared component
layer and opaque secondary tint utilities; `src/index.css` owns product tokens, fonts
and base styles. `lib/theme.ts` owns browser theme preference;
`components/SupportContact.tsx` renders safe tenant support links.

`components/PwaRegistration.tsx` and `lib/pwaScopes.ts` register separate kiosk
and member scopes. `scripts/member-pwa.ts` creates install icons and revisions the
minimal `public/member-sw.js` shell; `MemberInstall.tsx` supplies the per-space
manifest name. `members/memberCard/OfflineCardSave.tsx` saves an opt-in card-only
projection; `public/member-pwa/` renders it offline with a mandatory stale label.
Account changes and logout clear these snapshots and any offline card currently
displayed in another tab. `MemberCardPanel.tsx` refuses retained Query data after
a failed card refresh; access denial also clears the saved snapshot.
Neither worker caches API data.

Lane F browser infrastructure: `lib/webAnalytics.ts` and `lib/telemetry/`
project public route templates and enforce credential navigation boundaries. Runtime
nginx configuration comes from `docker-entrypoint.d/40-web-analytics.sh`.
`features/auth/ReauthenticationDialog.tsx`, `ReauthenticationReturn.tsx`,
`PasswordlessMfaProof.tsx`, `reauthenticationApi.ts`, `reauthenticationSocial.ts` and
`lib/api/reauthentication.ts` own browser step-up and same-session mutation retry.
`features/auth/GithubAppCallbackPage.tsx` is the browser fallback for the native GitHub app link
(`/app/auth/github/callback`, decision 361): it keeps the link in memory, scrubs the address bar and is
excluded from analytics and replay (`lib/analyticsRoutes0120.ts`, `lib/telemetry/replayRoutes.ts`).
Organization self-creation lives in `features/organizations/OrganizationSelfCreation.tsx`
and `organizationSelfServiceApi.ts`: session-keyed creation-policy reads, creation/deletion
and membership-governance mutations, with organization/auth cache invalidation. Staff
membership/deletion controls reuse the governance endpoints.

## Feature folders not described above

Every folder under `frontend/src/features/` has a `README.md` with its screens, routes, query keys and audience.

| Folder | What it holds |
| --- | --- |
| `features/accountActivity/` | Recent security activity on a person's own account |
| `features/bookingDelight/`, `features/loanDelight/` | The finished-booking and finished-loan result and pass |
| `features/cardEraser/` | Background removal for card photos and its provider settings |
| `features/guestPasses/` | Guest and day passes: bringing a guest, buying a day pass, and the desk |
| `features/incidents/` | The safety incident register and a member's own reports |
| `features/landing/` | Pieces of the front page: hero, demo and space card |
| `features/legal/` | Privacy and terms pages and their editor |
| `features/machine-access/` | Machine-use grants, required quizzes and a member's own access |
| `features/machine-consumables/` | Shared fields for material used on a machine |
| `features/machine-guide/` | The short guide shown for a machine type |
| `features/organizationLeave/` | Seeing and leaving one's organizations |
| `features/platformInsights/` | Platform-wide event programme insights |
| `features/requestsHub/` | One queue of everything waiting for a staff decision |
| `features/safety/` | Machine tag-out and the locked-out banner |
| `features/showcase/` | Member projects and the skills directory |
| `features/spaceDisplay/` | The paired TV screen and its staff settings |
| `features/supervised-sessions/` | One member supervising others on a machine |
| `features/walletCredentials/` | Apple and Google wallet credentials |
