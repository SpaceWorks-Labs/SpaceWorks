# Architecture

See the [engineering decisions review](docs/ENGINEERING-DECISIONS.md) for the trade-offs,
evidence and conditions for revisiting these choices. This page names modules and functions, not line
numbers, because lines move. Each app and frontend feature has its own `README.md` with the details.

## 1. System overview

Space Works is a multi-tenant makerspace platform for public discovery and staff operation of
hardware lending, QR/box custody, self-checkout, 3D printing, bookable spaces, events,
machines, maintenance, procurement, and machine-service requests. Its central design
concern is a traceable physical handover: staff actions are backed by QR scans, evidence
photos, remarks, immutable records, and an append-only audit trail.

The browser clients are deliberately thin. React owns routes, forms, cached server state,
and presentation; Django/DRF owns tenancy resolution, authorization, invariants, workflow
transitions, quantity accounting, storage finalization, notifications, and audit entries.
For example, the public hardware view only checks eligibility and calls the request workflow;
`submit_request()` creates the request, writes the audit event, and emits notifications
(`RequestSubmitView` in `backend/apps/hardware_requests/public_request_views.py`,
`submit_request` in `backend/apps/hardware_requests/request_workflow.py`).

The operational posture is self-host first:

- The standard Compose stack uses PostgreSQL 16, Silo for S3-compatible storage, and Redis/Celery.
  Brokerless deployment profiles are available.
- Managed/SaaS behavior is env-gated and dormant by default: managed Postgres purge handling,
  PUT presigning for Supabase-compatible storage, connection-pool settings, hosted-domain
  verification, and fair-use limits. `MANAGED_POSTGRES` defaults to false and
  `STORAGE_PRESIGN_METHOD` to `post` (`backend/config/settings_runtime.py`).
- Optional per-makerspace PII encryption is off by default. Mandatory finance fields always need
  a wrapping key or broker (`backend/config/settings_credentials.py`).

## 2. Topology and tenancy

`Makerspace` is the tenant root. Nearly every domain record carries a makerspace directly or
through its parent (for example, a stocktake line through its session). A makerspace controls
module flags, branding, public API key, domain/origin setup, archive state, and resource policy
(`Makerspace` in `backend/apps/makerspaces/models_makerspace.py` and `models_makerspace_core.py`).

### Tenant addressing and boundaries

- The central frontend uses `/m/:slug/...`; a single-tenant frontend uses the same public
  routes at its domain root. `TenantProvider` bootstraps either from configured tenant token or
  from request Origin/Host (`frontend/src/lib/tenant.tsx`), and `frontend/src/AppRoutes.tsx`
  installs both route families.
- `frontend_domain` is normalized to a bare host and has a case-insensitive unique constraint,
  enforcing one frontend domain per makerspace (`backend/apps/makerspaces/models_makerspace_validation.py`). Verified domains feed host validation, CORS,
  origin scope, and public/staff frontend resolution.
- Origin scope is an additional staff-side tenancy fence: it derives the current domain's
  makerspace and rejects cross-tenant targets even where a user otherwise has access
  (`backend/apps/makerspaces/origin_scope.py`). Normal staff querysets must also use
  action-scoped RBAC, described below.
- A tenant can be hidden from the central directory; that is directory visibility only. The
  superadmin is always on: global superadmin authority reaches every servable tenant, and only
  archived or otherwise unservable tenants are excluded (`backend/apps/accounts/rbac.py`).
- Archive is a soft operational removal (`archived_at` is the source of truth); only archived
  tenants can be permanently purged. Purge clears the object graph and
  storage keys under an explicit immutable-delete escape hatch
  (`backend/apps/makerspaces/lifecycle_archive.py`, `backend/apps/makerspaces/lifecycle_purge.py`).

### Surfaces

| Surface | Audience and responsibility |
| --- | --- |
| Public React app | Discovery, catalog, member self-service, and public forms under `/` or `/m/:slug`. |
| React staff console | Action-authorized operational UI at `/admin` and `/guest-admin`; it never becomes the Django control plane. |
| Django `/control/` | Superadmin-only Django admin for platform control, archival, and guarded purge. It is deliberately not proxied through the public frontend nginx (`backend/config/urls.py`, `frontend/nginx.conf`). |
| DRF API | Versioned API under `/api/v1/`, OpenAPI at `/schema/`, and Swagger/ReDoc at `/docs/` and `/redoc/` (`backend/config/urls.py`). |

## 3. Identity, authentication, and RBAC

### Global accounts and tokens

`accounts.User` is global, not tenant-local. It extends Django's user with display/contact
fields, a global role used principally for superadmin, and active/restricted status
(`User` in `backend/apps/accounts/models.py`). DRF defaults to JWT
authentication and deny-by-default permissions (`backend/config/settings_drf.py`). Login
returns a short-lived access JWT while refresh is held in an HTTP-only cookie; refresh/logout
implement rotation/blacklisting and CSRF/origin checks (`backend/apps/accounts/views_session.py`,
`backend/apps/accounts/auth_cookies.py`). The React client stores the access token only in
memory and refreshes it on eligible 401s (`frontend/src/lib/api/`, re-exported by `frontend/src/lib/api.ts`).

### Roles are action-based and tenant-scoped

`MakerspaceMembership` connects a person to a makerspace on a community or staff track.
Each space has ten fixed `MakerspaceRole` definitions. Authorized staff change assignments
through the membership role service. Member and Space Manager each stand alone, and the
other eight roles can be combined. Only the platform superadmin can grant, change or revoke
Space Manager. [Role catalogue](backend/apps/makerspaces/role_catalog.py) ·
[Assignment service](backend/apps/makerspaces/role_membership_writes.py)

RBAC resolves staff actions from the validated role set. `can()` authorizes an action and
`scope_by_action()` narrows the queryset. The staff UI uses the resulting capabilities to
choose available tabs. [Role resolution](backend/apps/accounts/rbac_roles.py) ·
[Query scoping](backend/apps/accounts/rbac.py) · [Staff UI](frontend/src/features/staff/staffAccess.ts)

### Member layer (M1–M3)

1. **Global registration and verification (M1).** `POST /auth/member-sign-up` creates the
   global account and issues an email OTP; resend and confirmation are separate throttled
   endpoints (`backend/apps/accounts/urls.py`,
   `backend/apps/accounts/services_registration.py`).
2. **Membership and waiver (M2).** An authenticated user requests a membership in a public
   tenant; staff can invite, approve, revoke, and assign roles. Membership requests and active
   waiver versions are tenant objects with uniqueness constraints. A membership records exactly
   one all-or-nothing accepted waiver/version/timestamp set
   (`backend/apps/makerspaces/membership_services.py`,
   `backend/apps/makerspaces/models_memberships.py`,
   `backend/apps/makerspaces/waiver_services.py`).
3. **Presence (M3).** A presence session is a time-boxed declaration associated with the member
   and active membership. It stops counting at its expiry time; a task that runs every minute then
   closes the row, audits it and sends the reminder. Starting a different duration supersedes active
   sessions, and membership revocation ends them (`backend/apps/presence/models.py`,
   `backend/apps/presence/services.py`, `backend/apps/presence/tasks.py`).

## 4. Facility eligibility gate

`backend/apps/presence/guard.py` holds the reusable eligibility checks. Each flow uses the narrowest one
that fits; `require_member_or_guest` in `guest_guard.py` adds a live guest pass where a space offers them.

| Check | What it needs | Used by |
| --- | --- | --- |
| `require_active_account` | A servable space and an active, unrestricted account | Bookings, open event registration, and borrow requests while the `membership` module is off |
| `require_active_member` | The above, an active membership and the current waiver | Members-only event registration, bookings by someone who has a membership, machine job requests |
| `require_active_member_presence` | The above and an open check-in session | Borrow requests with `membership` on, self-checkout, direct handout and machine sessions |

The check-in part is skipped when the `presence` module is off or the app is not installed; membership and
waiver are still enforced. A space without member accounts takes borrow requests through the emailed-code
contact form instead. The shared exception handler
(`backend/apps/hardware_requests/exceptions.py`) turns a refusal into a stable 403 code:

| Condition | Code | Meaning |
| --- | --- | --- |
| Inactive or restricted account, or no active membership | `membership_required` | A current member account is required. |
| The current waiver is not accepted | `waiver_acceptance_required` | The member must accept the current waiver. |
| No open check-in session | `presence_required` | The member must check in. |

```mermaid
flowchart TD
  A[Signed-in person asks for hardware] --> B{Active, unrestricted account<br/>and active membership?}
  B -- no --> G{Live guest pass?}
  G -- no --> M[403 membership_required]
  G -- yes --> C
  B -- yes --> C{Current waiver accepted?}
  C -- no --> W[403 waiver_acceptance_required]
  C -- yes --> D{presence module on?}
  D -- no --> E[Flow-specific serializer and workflow]
  D -- yes --> F{Open check-in session?}
  F -- no --> P[403 presence_required]
  F -- yes --> E
```

The former Check-In integration is gone: there is no `apps.checkin`, no route and no stored identity. The
last field, `User.external_checkin_user_id`, was removed by accounts migration
`0046_remove_external_checkin_user_id`.

## 5. Core domain modules

### Runtime backend app map

`INSTALLED_APPS` (`backend/config/settings_django.py`) lists the project apps. Each has a `README.md` in its folder:

- **Platform and access:** `accounts` (users, auth, RBAC), `makerspaces` (tenant root, module and
  feature registries, memberships, roles, waivers, domains, lifecycle), `organizations`, `presence`
  (sessions/gate), `admin_api` (React-staff API composition), `apiclients` (signed external
  clients), `space_controls`, `tenant_rls`, `separability` and `encryption`.
- **People and forms:** `groupings` (member groups and who-can-use rules), `forms_quiz` (quizzes on the
  form engine) and `member_answers` (saved answers).
- **Physical inventory:** `inventory`, `boxes`, `hardware_requests`, `evidence`, `audit`, and
  `operations` (ledger, stocktake/transfer, reports, QR batches).
- **Fabrication and facilities:** `machines` (including machine service and 3D printing),
  `maintenance`, `procurement` (To-Buy), `warranty`, `devices`, `bookings`, `events` and
  `event_reimbursements`.
- **Money and commerce:** `payments` (core ledger), `payments_rail` (online checkout), and `shop`.
- **Cards and identity programmes:** `card_designs` and `id_programmes`.
- **Operations and hosting:** `backup`, `tenant_migration`, `data_export`, `hosting_requests`,
  `managed_hosting` and `analytics`.
- **Shared/product support:** `integrations`, `notifications` and `roadmap`. `printing` is a
  tombstoned legacy app kept only for its historical migrations; 3D printing now runs as a machine
  type through machine service. `core`, `forms_schema`, `maker_formats`,
  `openapi_contract` and `storage_capabilities` are imported libraries, not installed apps.

Each app's migrations are colocated in its `migrations/` directory.

### Inventory, custody, evidence, and audit

- **Inventory** models catalog products and optionally serialized individual assets. Only
  `apps.inventory.availability` moves quantity buckets: it locks rows, requires an atomic
  transaction for mutations, and rejects insufficient stock. It owns reservation, issue, return,
  stocktake, transfer, triage, repair, and scrap accounting
  (`backend/apps/inventory/availability.py`, a barrel over
  the `availability_*` modules).
- **Boxes and QR** bind physical containers/assets to QR codes and append scan evidence. BoxScan
  and QrScanEvent reject model update/delete and migrations add database immutability triggers
  (`backend/apps/boxes/models.py`).
- **Evidence** creates presigned staged objects, finalizes and validates them under workflow row
  locks, then retains immutable `EvidencePhoto` records once attached. Model guards and DB triggers
  defend immutability (`backend/apps/evidence/models.py`,
  `backend/apps/hardware_requests/handover_workflow.py`). The only row-deletion exception is the
  default-off abandoned-upload cleanup: it may delete a post-migration presign proven `unconsumed`
  (never an attached photo) under an exact-ID GUC, a permanent FK-free receipt and trigger-side
  checks of all six inbound relationships and every consumption audit.
- **Audit** is a cross-domain append-only event log. `audit.services.record()` is the common
  writer, and migrations enforce append-only and purge-aware delete triggers
  (`backend/apps/audit/services.py`, `backend/apps/audit/migrations/0002_auditlog_append_only_triggers.py`).

### Lifecycle authorities

Views validate input and permissions; they do not implement transitions. The following modules
are the transition/side-effect authorities, using transactions and audit records.

| Domain | Authority and lifecycle |
| --- | --- |
| Hardware requests | `hardware_requests.workflow` is a thin export barrel for submission/review, box handover, and return authorities (`backend/apps/hardware_requests/workflow.py`). Main path: `pending_approval → accepted → issued → partially_returned → returned`. Other end states are `rejected`, `cancelled`, `expired` (an accepted request nobody picked up) and `closed_with_issue` (lost or damaged hardware). `draft` exists in the enum (`HardwareRequest.Status`) but no workflow creates it. Hardware issue requires an assigned box and finalized issue evidence; returns require evidence and remarks. |
| Self checkout | `self_checkout_workflow` creates/returns a QR-bound `PublicToolLoan`, changes the underlying request, asset state, and audit trail atomically (`backend/apps/hardware_requests/self_checkout_workflow.py`). |
| 3D printing | Print jobs are machine-service requests on a printer machine type, so `machines.service_workflow` (below) owns their transitions. The `printing` module adds the public print intake and printer-facing handling (`backend/apps/machines/public_printer_service.py`); the legacy `printing` app holds only historical migrations. |
| Space bookings | `services_bookings` owns pending/confirmed/rejected and the confirmed terminal transitions (cancelled/completed/no-show), including locked overlap checks and lifecycle notifications (`backend/apps/bookings/services_bookings.py`). |
| Events | `events.services` owns draft/published/cancelled/completed event transitions, capacity/waitlist promotion, registration cancellation, and attendance (`backend/apps/events/services.py`). |
| Machine service | `machines.service_workflow` is explicitly the sole transition authority. It gates the module and machine availability, tracks pending/accepted/in-progress/completed-or-failed/collected, debits consumptions, writes audit events, and sends notifications after commit (`backend/apps/machines/service_workflow.py`, a barrel over the `service_workflow_*` modules). |
| Machines, maintenance, procurement, roadmap | Machines hold types, operators, usage, documents, errors, and consumables; maintenance holds schedules/logs/documents; procurement covers to-buy items and receipts; roadmap provides public roadmap items. Their staff APIs are concentrated in `admin_api`, with makerspace/action scoping. |

```mermaid
stateDiagram-v2
  [*] --> pending_approval: member submits hardware request
  pending_approval --> accepted: staff accepts + availability.reserve
  pending_approval --> rejected: staff rejects
  accepted --> issued: box QR + issue photo + handover
  issued --> partially_returned: some assets resolved
  issued --> returned: return photo + remark + resolutions
  partially_returned --> returned: remaining assets resolved
  pending_approval --> cancelled: requester or staff cancels
  accepted --> cancelled: cancelled, stock released
  accepted --> expired: pickup window passed, stock released
  issued --> closed_with_issue: last item lost or damaged
  partially_returned --> closed_with_issue: last item lost or damaged
  returned --> closed_with_issue: problem confirmed later
  rejected --> [*]
  cancelled --> [*]
  expired --> [*]
  returned --> [*]
  closed_with_issue --> [*]
```

## 6. Module dependencies

```mermaid
flowchart LR
  UI[React public/member/staff clients] --> API[DRF views and serializers]
  API --> TENANT[Makerspaces: host/origin/module scope]
  API --> RBAC[Accounts RBAC]
  API --> GATE[Presence eligibility gate]
  API --> HW[Hardware workflows]
  API --> BOOK[Booking services]
  API --> EVENT[Event services]
  API --> SERVICE[Machine-service workflow, 3D printing included]
  HW --> INV[Inventory availability]
  SERVICE --> INV
  HW --> BOX[Boxes / QR]
  HW --> EVID[Evidence storage]
  SERVICE --> STORE[Private job files]
  API --> OPS[Operations / report registry]
  HW --> AUDIT[Append-only audit]
  BOOK --> AUDIT
  EVENT --> AUDIT
  SERVICE --> AUDIT
  HW --> NOTIFY[Integrations dispatch]
  BOOK --> NOTIFY
  EVENT --> NOTIFY
  SERVICE --> NOTIFY
  API --> PII[Scoped PII encryption]
  PII --> PG[(PostgreSQL)]
  EVID --> S3[(Silo / S3-compatible storage)]
  STORE --> S3
```

## 7. Cross-cutting infrastructure and invariants

### Integrations and operations

`integrations.notify` is the feature-event fan-out choke point. It applies notification rules,
mutes, quotas, and delivery logs before dispatching email or non-email channels; async work goes
through Celery when configured (`backend/apps/integrations/notify.py`,
`backend/apps/integrations/dispatch.py`, `backend/apps/integrations/dispatch_channels.py`). The channels
(`NotificationChannel`) are the inbox, email, Telegram, Slack, Mattermost, Discord, signed webhooks,
native push, SMS and WhatsApp. Makerspace integration secrets are encrypted at rest
and serializers expose only write-only values with `*_set` indicators.

`operations` is the reporting and physical-operations layer: containers, QR batches, stock
transfers, stocktakes, ledger/accountability, dashboard, and report export. Its explicit report
registry maps report key to builder, fields, required modules, and exportability
(`backend/apps/operations/report_registry.py`). Aggregate endpoints are superadmin-only;
tenant reports retain makerspace scope rather than flattening data across tenants
(`backend/apps/operations/views_reports.py`).

### Scoped PII

The PII subsystem maps only declared fields in domain models, encrypts values with a per-
makerspace DEK, binds ciphertext to makerspace/table/row/field as AAD, and supports local or AWS
KMS brokers (`backend/apps/encryption/registry.py`,
`backend/apps/encryption/crypto.py`, `backend/apps/encryption/services.py`).
Scoped model/queryset mappers prevent bypass writes; blind indexes enable scoped lookup; global
and per-makerspace write fences fail protected writes closed during sensitive operations
(`backend/apps/encryption/mappers.py`, `backend/apps/encryption/write_fence.py`).

### Invariants to preserve

- **Quantity:** only inventory availability changes quantity buckets; no bucket goes below zero.
- **Transition:** state changes go through each domain's authority, not direct `.status` writes.
- **Tenant:** staff reads are RBAC/action scoped and origin scoped; archived makerspaces are
  excluded even from global superadmin scope.
- **Traceability:** issues need box scan + issue photo; returns need return photo + remark;
  audit/scan/attached-evidence records are immutable outside the narrowly scoped purge path; only a
  never-consumed presign may be removed by the exact-row abandoned-upload cleanup.
- **Storage:** keys are generated under makerspace-owned prefixes (for example evidence uses
  `evidence_object_key(makerspace_id, type)`), validated/finalized from staging, and owner-checked
  before use (`backend/apps/evidence/storage.py`). Public images use the distinct public
  bucket; sensitive evidence remains signed/private.
- **Deployment:** managed fair-use quotas cover products, assets, machines, members, storage,
  print, email/notification channels and API clients; `None` means unlimited in
  self-host mode (`backend/config/settings_runtime.py`, `backend/apps/makerspaces/limits.py`).
- **Parity:** staff actions are exposed through both the React operational console and the
  superadmin `/control/` control plane where appropriate, but neither is allowed to bypass the
  same RBAC/workflow/services layer.

## 8. Frontend architecture

`frontend/src` contains reusable `components`, `lib`, generated API metadata, and feature slices:

- `discovery`, `public`, `publicPages`, `inventory`, `printing`, `bookings`, `events`, `shop`,
  `donations` and `stats` are public-facing slices (a makerspace home is an overview of its enabled
  areas; borrowing lives on its own Inventory page);
- `help` renders the in-app guide from the Markdown files in `src/help-content/<locale>/`, filtered by
  role and by the space's enabled modules and features;
- `kiosk` holds the scanner Station and public desk pages;
- `members` is the member self-service portal; it restores the refresh session, requests/join
  status, waiver acceptance, presence start/end, and My Activity
  (`frontend/src/features/members/MemberArea.tsx`);
- `staff` is the large staff console, split into tabs/panels and domain API helpers (inventory,
  requests, printing, machines, events, bookings, members, reports, integrations, roles, and
  platform settings); and
- `forms` contains reusable custom form schema/editor/display components.

Every feature folder has a `README.md` with its screens, routes, query keys and audience.

TanStack Query is the server-state mechanism: it wraps tenant bootstrap, lists, details, and
mutations; mutations invalidate keyed queries rather than maintain duplicate domain state. The
root installs `QueryClientProvider` and `BrowserRouter` (`frontend/src/main.tsx`). The theme
defaults to light. A person can choose light, dark or the device setting, and a space can set the default
look of its own pages (`frontend/src/lib/theme.ts`).

The handwritten `lib/api.ts` covers auth refresh, tenant bootstrap, public publishable-key
requests, and staff requests; OpenAPI remains the contract snapshot in
`frontend/openapi-schema.json`. `npm run generate:api` reads that snapshot (or an explicit
schema URL) and writes the lightweight typed path/tag client at `src/generated/api.ts`
(`frontend/scripts/generate-api-client.mjs`).

## 9. End-to-end data flows

### Member borrow and return

1. A person registers globally, verifies the email OTP, and signs in.
2. They request membership in a makerspace; staff approves them with the protected Member role
   or another permitted role. They accept the current versioned waiver and start a preset
   presence session.
3. A borrow submission passes the eligibility gate (section 4) and `submit_request()` creates a pending
   request. Staff accepts it, causing `availability.reserve_for_request()` to lock/reserve stock.
4. Staff assigns/scans the box and finalizes issue evidence; the handover workflow issues stock
   and audits both scan and issue. On return, staff submits required photo, remark, box scan, and
   resolutions; availability returns/triages assets and the immutable return event/audit record
   closes the handover.

### Public print submission

1. The public print page bootstraps the tenant and reads public printer/spool metadata.
2. The signed-in member passes the membership and current-waiver checks before presigning
   and submitting the file/request; no check-in is needed to ask for a job.
3. The machine-service workflow owns later staff transitions, printer assignment, material
   consumption, payment state, notifications, and audit records. Tokenized public status is
   limited to the request's public token rather than requester history.

### Superadmin archive and purge

1. A superadmin archives a makerspace through the guarded lifecycle; scopes stop serving
   it operationally.
2. Purge requires archived state and the explicit `/control/`
   confirmation path. The lifecycle collects object keys, enables the transaction-local immutable
   deletion exception suited to self-host or managed Postgres, deletes the graph, emits
   `makerspace.purge_started`/`makerspace.purged`, and attempts storage cleanup.

## 10. Build, test, and deployment

### Current stack

The repo currently specifies Django 6.0.x, DRF 3.17+, PostgreSQL 16, Django Unfold, SimpleJWT,
Celery/Redis, S3-compatible storage with Silo bundled, and React 19.2 + Vite 8.1 + TypeScript 6
(`backend/requirements.txt`, `docker-compose.yml`, `frontend/package.json`).

### Local workflow

Start everything with `./scripts/dev.sh up --build` (Docker and Bash). Setup, keys and running the parts
directly are in [.github/DEVELOPMENT.md](.github/DEVELOPMENT.md); worktrees, the test runner and known
traps are in [docs/DEV-WORKFLOW.md](docs/DEV-WORKFLOW.md).

Tests are committed: backend tests in `backend/tests/`, one package per app, and frontend tests beside the
code they cover. `./scripts/dev.sh test <pytest args>` starts a disposable Postgres, Redis and object store
for each run. After a schema change, regenerate the OpenAPI snapshot and API client
(`python manage.py spectacular --format openapi-json --file ../frontend/openapi-schema.json`, then
`npm run generate:api`).

Every schema change is a Django migration in the owning app. Migrations carry database-enforced
constraints/triggers where model methods are insufficient (notably audit/evidence/QR
immutability). Do not hand-edit a migration that has been deployed; add a forward migration.

### CI and releases

The checked-in GitHub Actions release workflow treats every commit on `main` as a releasable
build. It validates that `VERSION` is a semantic version, builds and pushes backend and frontend GHCR
images tagged `<VERSION>-main.<run>.<sha>`, creates a matching GitHub Release, and then promotes the
newest build to the rolling series, `main` and `latest` tags (`.github/workflows/release.yml`). The
Checks workflow runs type-checks, lint, builds, Django checks, the OpenAPI contract and the repository
rules. The Tests workflow (`.github/workflows/tests.yml`) runs the backend and frontend suites on pull requests
into `main` or `dev` and on pushes to `dev`; Playwright runs locally. Security audit automation is separate in
`.github/workflows/security-audit.yml`.
