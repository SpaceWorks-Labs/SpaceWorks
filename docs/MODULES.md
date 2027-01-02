# SpaceWorks modules — what each one is, and what happens without it

Space Works ships **36 modules**: 6 **core** ones that cannot be switched off, 1 that is **on by
default** (`member_accounts`), and the rest opt-in. The `backup` key was retired:
backup and restore are platform duties. The `printing` key was retired in 1.0.0: the 3D print queue
is part of `machine_service`, which handles service requests for every machine type. This page is the per-module reference the README links into — one entry
per key, saying what it is, what it puts on screen, what disappears if you do not install it, and what
happens to its data.

**Reports and analytics.** Every module reports: the Reports hub groups reports by these same module groups, and a module that is off hides its reports. Which reports, Metabase views and Grafana panels each module has is in [monitoring-and-analytics.md](monitoring-and-analytics.md#reports-and-analytics-by-module).

> **Derived from `backend/apps/makerspaces/module_registry.py`**, which is the single source of truth for
> module keys, defaults and dependencies. If you add or change a module there, update the matching entry
> here in the same commit. The rules modules must obey (install/uninstall/purge semantics, the `email`
> gate, two-level capabilities) are in `docs/INVARIANTS.md`, not here.

## Areas used by setup

Setup first asks whether to enable every area (default no). Yes selects all eight areas and still
asks their normal follow-ups in order; no asks yes/no about each area. Inventory, Machines
and Reports default to yes; the other five default to no. An existing events/bookings edition defaults to its corresponding
area plus Membership, Online payments and Reports, preserving plans, checkout and reporting;
Inventory and Machines are off. Areas enable every child feature supported by the selected
modules and its feature prerequisites. Follow-up answers may turn off self-checkout or kiosk.
Setup does not ask who may use a machine: staff decide that later with
[machine access](how-to/machine-access.md). Staff MFA is not a question: since 1.0.0 it is required for every staff role
(platform rule; the old `security.staff_mfa_required` switch is retired).
The per-person accounts module (self sign-up, password/Google/Apple/GitHub/phone sign-in and the member
area) is always installed by setup; platform login-method switches and the provider selection still
govern sign-in availability. Membership adds plans, vouching, renewals and the mobile app.

| Area | Modules | Features |
| --- | --- | --- |
| Inventory | `public_inventory`, `request_workflow`, `staff_admin`, `scanner`, `evidence_uploads`, `qr_management` (core); `guest_handover`, `asset_units`, `containers`, `bulk_import`, `stock_transfers`, `qr_print_batches`, `stocktake`, `devices` | `loans.enabled`, `loans.limits`, `loans.renewals`, `loans.kit_checklist`, `loans.reservations`, `loans.pickup_windows`, `loans.waitlist`, `loans.withdrawals`, `inventory.notify_when_back`, `inventory.expected_back`, `inventory.consumables`, `inventory.vendors`, `inventory.tobuy`, `inventory.warranty`, `inventory.self_checkout`, `inventory.contact_self_checkout`, `inventory.kiosk`, `stocktake.discipline`, `packs.import`, `charges.loans`; `payments.loans` with Online payments |
| Machines | `machines`, `machine_service` | `machines.job_requests`, `machines.job_quotes`, `machines.batch_start`, `machines.pay_before_pickup`, `machines.time_booking`, `machines.sessions`, `machines.supervised_sessions`, `safety.tagout`, `machines.maintenance`, `machines.tobuy`, `machines.warranty`, `machines.public_detail`, `machines.material_catalogue`, `machines.structured_intake`, `maintenance.reminders`, `maintenance.meters`, `maintenance.calendar_feed`, `charges.machines`, `notifications.delegated_recipients`; `payments.machines` with Online payments |
| Events | `events` | `events.api_read`, `events.certificate_designer`, `events.website`, `events.embed`, `events.short_links`, `events.online_delivery`, `events.anonymous_feedback`; `events.broadcasts` with Notifications and Email; `events.organization_audience`, `events.offline_checkin`, `events.invites`, `events.account_registration`, `events.ticket_types`, `events.promo_codes`, `charges.events`; `payments.events` with Online payments; `events.id_cards`, `events.ticket_designs`, `events.wallet_passes`, `events.guest_passes`, `events.orders`, `events.seat_holds`, `events.addons`, `events.series_passes`, `events.transfers`, `events.desk_collect`, `events.refund_override`, `events.venue_fees`, `events.applications`, `events.application_stages`, `events.attendance_confirmation`, `events.crew`, `events.crew_claims`, `events.checkin_lists`, `events.calendar_feed`, `events.shifts_feed`, `events.public_feed` |
| Bookings | `bookings` | `bookings.recurring`, `bookings.staff_grants`, `bookings.clone`, `bookings.staff_tools`, `bookings.confirmations`, `bookings.checkin`, `bookings.passes`, `bookings.organization_bookings`, `bookings.api_read`, `bookings.website`, `bookings.embed`, `bookings.calendar_feed`, `charges.bookings`; `bookings.broadcasts` with Notifications and Email; `bookings.analytics`, `bookings.utilization_pdf`, `bookings.exports` with Reports; `payments.bookings` with Online payments |
| Membership | `membership`, `mobile` | `membership.auto_renew`, `membership.lifecycle_mail`, `membership.self_service`, `membership.self_export`, `membership.vouching`, `membership.application_form`, `membership.broadcasts`, the 14 1.0.0 lifecycle switches (`membership.plan_rules` … `membership.monthly_summary`), `mobile.push`, `mobile.watch_actions`, `charges.membership`; `payments.membership` with Online payments; `membership.id_programmes`, `membership.wallet_passes`; `membership.guest_passes`, `membership.day_passes`, `membership.minors`, `membership.volunteer_credit`, `membership.join_funnel`; `membership.import_sheets`, `membership.id_programmes_import_sheets` |
| Online payments | `payments` | `payments.enabled` plus the online-payment feature of each selected domain |
| Reports | `reports` | `reports.saved_views`; `reports.event_pdf`, `reports.event_exports` with Events |
| Chat alerts | `telegram`, `slack`, `mattermost`, `discord`, `webhook` | Idle until URLs/tokens are configured |
| Always on | Six core modules, `notifications`, `email`, `member_accounts` | Every satisfiable child of `notifications`, `email` and `member_accounts`, `billing.reminders`, `charges.enabled`, `charges.donations`, `billing.documents`, `staff.invitations`, `presence.geofence`, `ui.delight`, `ui.easter_eggs` |

The source is `makerspaces/setup_areas.py`; registry module keys/defaults are unchanged. Inventory
off clears `loans.enabled` while keeping core. Optional-module uninstall retains all data. Since 1.0.0 this area is called **Inventory** everywhere you read it (it was "Lending"); the keys (`loans.*`), routes, environment names and the `lending` CLI profile keep their old spelling so nothing already installed breaks. The Inventory switch is on by default for new and existing spaces, and turning it off hides every inventory screen and API route while keeping the data; the loan safety models (requests, handovers, evidence, QR, accountability) are never uninstalled. See `loans.enabled` in [the feature table](#features-the-level-below-a-module). Area managers and the Space Manager read their money, To-Buy, consumables, repairs and warranties as grouped views, by area and, for machines, by type then machine; rule in `docs/INVARIANTS.md` (Grouped area views). Charges,
receipts and offline settlement work without Online payments. See the
[follow-up questions and defaults](setup-for-makerspaces.md#area-follow-up-questions).

The change menu shows on/partial/off: numbers toggle, `a` selects all and `n` selects none. It asks
follow-ups only for newly enabled areas. `--all-modules` enables all eight areas and every supported
feature, keeping existing settings and security settings unchanged. Newly enabled areas get defaults;
`--without` exclusions still apply, and unavailable modules are reported rather than installed. Automation
can use `--areas=inventory,machines` (empty selects core and always-on services only), `--all-modules`,
`--without=key1,key2`, `--makerspace`, `--all-makerspaces`, and `--confirm-removals`.
Module-key CLI commands and legacy `setup_instance --profile` remain available; the questionnaire
offers neither profiles nor individual modules. Application reads JSON from stdin, validates through
the existing services and audited model paths, and never calls purge.

## Console page names

The staff console uses one name per page in the sidebar, the page title, the command palette and the
Settings hub, so this page and the UI can be cross-referenced. Route paths keep their older slugs.

| Console name | Route slug | Module / area |
| --- | --- | --- |
| Pickups | `handover` | `guest_handover`, `machine_service` (issue ready requests, receive returns, collect jobs) |
| Repair shelf | `to-be-fixed` | Inventory (units returned broken) |
| To buy | `to-buy` | To-Buy (`inventory.tobuy`, `machines.tobuy`) |
| Assigned resources | `assigned-events` | `events`, `bookings` grants |
| Delivery log | `email-log` | `email`, `notifications` |
| Inbox | `notifications` | `notifications` (read); rules live under **Notification settings** |
| Chat alerts | settings section `channels` | `telegram`, `slack`, `mattermost`, `discord`, `webhook` and the other channels |
| My notification channels | account menu | a person's own delivery channels |
| Organization analytics | `organization-analytics` | Organizations |

## The three levels

| Level | Who changes it | What it means |
|---|---|---|
| **Core module** | nobody | Always on. The Hard Rules make the loan spine *the system*: issuing hardware needs a box QR scan **and** an issue photo, so catalogue + requests + staff console + evidence + QR + scanner ship with every install. |
| **Module** | Space Manager or superadmin (console or CLI) | A whole capability. Installing adds its surfaces; uninstalling hides them and **keeps every row**. On the managed platform a module with a fair-use limit is installed by the superadmin only, and every purge (re-auth, preview, audited) is the superadmin's alone. |
| **Feature** | Space Manager, or the module's manager with a settings grant | A switch *inside* a module, for something narrower than a whole capability. Inert while its parent module is off. |

## What "without it" actually means

See the [complete switch-off reference](MODULES-OFF.md) for every module and feature, including retained data, historical workflows and re-enabling.

Uninstalling a module (or switching a capability off) removes it everywhere and keeps its data:

- **The API answers 404.** Every gated view calls `require_module(makerspace, "<key>")` or
  `require_feature(...)`, which raise `makerspaces.guards.SurfaceOff`:
  `404 {"detail": "<key> is turned off for this makerspace.", "code": "module_disabled", "module": "<key>"}`
  (or `"code": "feature_disabled", "feature": "<key>"` for a capability). A folded capability that is off
  (maintenance, To-Buy, warranty) answers `404 {"code": "capability_disabled"}`. Clients tell "turned
  off" from "no such row" by the `code`, never by the status (`isSurfaceOff` in `frontend/src/lib/api/errors.ts`).
- **The frontend never renders the surface.** Bootstrap only publishes the workflows of installed
  modules, so the nav entry, staff tab, member tab, settings section and buttons are simply not there
  (`staffTabs.filterTabsByEnabledModules`, `memberTabs`, `MakerspaceSettingsPanel`).
- **Its reports are hidden, not listed as disabled.** The report catalogue, the dashboards that read it
  and the schedule list leave out every report whose source module or capability is off
  (`operations.report_sources.definition_live`); saved schedules are kept and skipped by the runner.
- **Its notifications stop.** No inbox row, room post, email or push is produced for an event whose
  source is off: the family's module (`recipients_selection.FEATURE_MODULES`) and the event's own
  capability (`integrations/notification_catalog_sources.EVENT_SOURCES`, staff alerts by
  `EMIT_SOURCES`) are checked at every delivery chokepoint.
- **Its scheduled work stops.** Every beat/cloud/free-tick task is mapped in
  `operations/cloud_jobs/task_sources.py` to its module/capability or to a stated platform-level
  exemption (security, recovery, the core ledger, retention that must outlive the module, money already
  in flight). Gated tasks select spaces through `makerspaces.scheduled_scope.live_space_ids`; the work
  resumes on the first run after the switch comes back on.

**Your data is retained.** Uninstalling never deletes rows; reinstalling brings the surface back with its
history intact. Deleting rows is a separate, deliberate second command — see [Deleting a module's
data](#deleting-a-modules-data).

```bash
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py list_modules
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py install_module bookings
bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py uninstall_module bookings
```

A module another installed module depends on cannot be uninstalled until the dependant goes first, and
core modules cannot be uninstalled at all.

The registry contains 36 keys:
six core, member accounts enabled by default, and 29 opt-in. `maintenance` and `procurement`
were retired in 1.0.0 and are capabilities now (see below); `backup` was retired as a module;
`printing` was folded into `machine_service` in 1.0.0 (see [printing](#printing-retired)).
SMS/WhatsApp are separate opt-in modules.
Migration 0097 preserves only previously enabled canonical WhatsApp installations;
new SMS/WhatsApp installations remain off. Existing operational channel conversion
preserves enablement/opt-outs and never enables platform sending. Module-list validation
uses the registry rather than scalar JSONField choices. Follow the independent
[conversion/replay/activation checkpoints](notification-reconciliation-rollout.md).

## Every module, its gates and its money

One row per module key in the registry (`apps/makerspaces/module_registry_catalog.py`). **Gates** are the
module key plus the capabilities that sit under it. **Money** names the `charges.*` switch that decides
whether a debt is recorded, the code path that raises it, and the online-rail switch. Recording a debt
(`charge_tracking_enabled`) needs only `charges.enabled` and the domain's `charges.<domain>`; the online
rail (`online_payments_enabled`) additionally needs the `payments` module, `payments.enabled`,
`payments.<domain>` and saved credentials. A debt raised without a rail is stamped `unclaimed` and claimed
once by the first checkout that reaches a provider. How the modules connect is drawn in
[Features](FEATURES.md#how-features-connect) and explained edge by edge in
[Features interconnections](FEATURES-INTERCONNECTIONS.md). File paths in the table are under `backend/apps/`;
line numbers are left out because they drift.

| Module | What it adds | Gates | Money | When it is off |
| --- | --- | --- | --- | --- |
| `public_inventory` | Public catalogue and item detail. | Core. Per-item `is_public`, `show_public_count`, `public_availability_mode`; `inventory.expected_back`, `inventory.notify_when_back`. | No charge of its own. | Cannot be switched off. |
| `request_workflow` | Member borrow requests and their status. | Core. `loans.enabled`, `loans.limits`, `loans.renewals`, `loans.reservations`, `loans.pickup_windows`, `loans.waitlist`, `loans.withdrawals`, `loans.fee_waivers`. | `charges.loans` records deposits, late fees, rental, damage and lost charges (`hardware_requests/loan_charges_common.py`). Online rail: `payments.loans`. | Cannot be switched off. |
| `staff_admin` | Staff console inventory and request administration. | Core. `packs.import`. | No charge of its own. | Cannot be switched off. |
| `evidence_uploads` | Issue and return photos, immutable once attached. | Core. | None. | Cannot be switched off. |
| `qr_management` | QR generation, revocation and printing. | Core. | None. | Cannot be switched off. |
| `scanner` | QR scanning and container lookup. | Core. | None. | Cannot be switched off. |
| `guest_handover` | Front-desk issue and return of accepted requests. | Built-in Handover staff role with the handout actions. | Raises no charge itself; a deposit that blocks issue is read here (`hardware_requests/loan_charges_issue.py`, needs `charges.loans`). | Handover endpoints answer 404; staff can still issue from the console. |
| `asset_units` | Individually QR-tracked units. | Opt-in. | None. | Per-unit QR surfaces vanish; stock counts stay. |
| `containers` | Container hierarchy and moves. | Opt-in. `loans.kit_checklist`. | None. | Container tab and kit checklists vanish. |
| `bulk_import` | Spreadsheet import of inventory. | Opt-in. | None. | Import tab vanishes. |
| `stock_transfers` | Stock moves inside and between spaces. | Opt-in. | None. | Transfer tab vanishes. |
| `qr_print_batches` | Batched QR label ZIPs. | Opt-in. | None. | QR tools tab vanishes; core QR issuance stays in scanner and items. |
| `stocktake` | Scan-first stocktake and variance. | Opt-in. `stocktake.discipline`. | None. | Stocktake tab vanishes. |
| `machines` | Machine registry, operators, usage, sessions, documents. | Opt-in. `machines.*` (machine access, supervised sessions, time booking, integrations). | `charges.machines` records a metered machine session when it stops (`machines/sessions_billing.py`). Online rail: `payments.machines`, which needs `machine_service` and `payments`. | Machine tab, public machines feed and sessions refuse. |
| `machine_service` | Service requests for every machine type, with a pickup queue. | Opt-in. `machines.job_requests`, `machines.job_quotes`, `machines.batch_start`, `machines.pay_before_pickup`, `machines.structured_intake`. | `charges.machines` records a priced job when it completes (`machines/job_charges.py`, `machines/service_payments.py`). | Job requests and pickups refuse; machines and sessions stay. |
| `devices` | Printers and label printers with a signed key. | Opt-in. | None. | Device enrolment and adapters refuse. |
| `events` | Events, tickets, registration, check-in and the programme. | Opt-in. Dozens of `events.*` switches, among them `events.deposits`, `events.venue_fees` and `events.orders`. | `charges.events` records ticket orders (`events/orders_checkout.py`), paid registrations (`events/service_payments.py`), venue fees (`events/venue_fees.py`), entry fees (`events/submissions/entry_fees.py`), paid teams (`events/hackathons/team_payments.py`), deposits (`events/judging/deposits.py`). Online rail: `payments.events`. | Event routes, public events and the machine-use picker answer 404; registrations are kept. |
| `event_reimbursements` | Event support requests, finite budgets, awards and expense claims. | Opt-in. Needs `events`. | Money goes out, not in: no `Payment` is raised and no `charges.*` switch applies. | Reimbursement routes refuse; events are unaffected. |
| `bookings` | Resource booking and public self-booking. | Opt-in. `bookings.recurring`, `bookings.passes`, `bookings.checkin`, `bookings.organization_bookings`, `bookings.website`, `bookings.analytics`. | `charges.bookings` records a paid booking (`bookings/service_payments.py`). Online rail: `payments.bookings`. | Booking routes and public booking pages answer 404. |
| `membership` | Join requests, plans, renewals, waivers, profiles, directory, cards. | Opt-in. Needs `member_accounts`. `membership.auto_renew`, `membership.guest_passes`, `membership.minors`, `membership.vouching` and more. | `charges.membership` records dues (`makerspaces/membership_payments.py`), terms (`membership_term_charges.py`), renewals (`membership_renewal_charges.py`), admission fees (`membership_admission_payments.py`) and guest passes (`guest_pass_day.py`). Online rail: `payments.membership`. | Community queue, plans and cards refuse; the staff roster and role assignment stay. |
| `member_accounts` | Member self sign-up and built-in password, social and phone login. | On by default. Staff sign-in is never gated. | None. | The space takes account-less requests; staff sign-in is unaffected. |
| `presence` | Check-in, who is here now, and the public TV display. | Opt-in. `presence.public_display` (paired TV screens), `display.anthias_push`, `presence.geofence`. | None. | Check-in, the roster and every TV route refuse; history is kept. |
| `notifications` | In-app inbox and the notification emitters. | Opt-in. `notifications.member_inbox`, `notifications.web_push`, `billing.reminders`. | `billing.reminders` mails payers about due charges, cash-only included. | Inbox and emitters stop (`notifications/emit.py`); event broadcasts refuse (`events/broadcasts.py`). |
| `email` | Outbound email for this space. | Opt-in. `email.sender_identity`. | None. | Space mail is recorded as skipped; account recovery mail is exempt (`integrations/dispatch_policy.py`). |
| `sms` | Consented SMS notices. | Opt-in. | None. | No SMS sent; OTP is independent. |
| `whatsapp` | Consented template WhatsApp notices. | Opt-in. | None. | No WhatsApp sent. |
| `telegram` | Outbound Telegram group alerts. | Opt-in. | None. | No Telegram alerts; the stored token is kept. |
| `slack` | Slack webhook alerts. | Opt-in. | None. | No Slack alerts; the webhook is kept. |
| `mattermost` | Mattermost webhook alerts. | Opt-in. | None. | No Mattermost alerts. |
| `discord` | Discord webhook alerts. | Opt-in. | None. | No Discord alerts. |
| `webhook` | Signed JSON webhooks to your own systems. | Opt-in. | None. | No webhooks sent. |
| `reports` | Analytics, report registry, CSV/XLSX exports. | Opt-in. `reports.saved_views`, `reports.event_pdf`, `reports.event_exports`. | Reads the ledger; raises nothing. | Reports tab and exports refuse. |
| `analytics` | Read-only database login and embedded Metabase dashboards. | Opt-in. | None. | Tab and routes answer 404; the login is kept. |
| `payments` | The online card rail (Stripe, Razorpay). | Opt-in. `payments.enabled`, `payments.<domain>`, and saved credentials. `online_payments_enabled` needs all four (`payments/availability.py`). | Rail only. Money owed is recorded without it (`charge_tracking_enabled`, `payments/availability.py`). A debt raised with no rail is `unclaimed` (`payments/services.py`). | No new checkout; owed money is still recorded, readable and settleable by hand. |
| `mobile` | Attested device sessions, native push, in-app payment sheet. | Opt-in. Needs `member_accounts`. `mobile.push`, `mobile.watch_actions`. | The payment sheet needs the rail. | Device grants and push refuse. |
| `shop` | Per-space shop: catalogue, stock, till, online orders. | Opt-in. `shop.online`, `shop.guest_checkout`, `shop.holds`, `shop.tax`, `shop.event_pickup`. | `charges.shop` records every sale (`shop/gates.py`, used at `shop/checkout.py` and `shop/services_pos.py`; ledger entry at `shop/orders_core.py`). Online rail: `payments.shop`. | Shop routes refuse; orders and stock are kept. |
| (not a module) gifts and sponsors | Donations, pledges, sponsor charges. | `finance.donations`, `finance.sponsors`, `charges.donations` (parentless). | `charges.donations` records gifts (`payments/donations/services.py`) and sponsor charges (`payments/donations/sponsors.py`). Online rail: `payments.donations`. | Off means the space takes no donation or sponsor money. |

## Index

**Inventory** (always on): [public_inventory](#public_inventory) · [request_workflow](#request_workflow) ·
[staff_admin](#staff_admin) · [evidence_uploads](#evidence_uploads) · [qr_management](#qr_management) ·
[scanner](#scanner) · [asset_units](#asset_units) · [containers](#containers) ·
[bulk_import](#bulk_import) · [stock_transfers](#stock_transfers) ·
[qr_print_batches](#qr_print_batches) · [guest_handover](#guest_handover)
**Stocktake**: [stocktake](#stocktake) — **Machines**: [machines](#machines) ·
[machine_service](#machine_service) —
**Per parent**: [maintenance, To-Buy, warranty and repairs](#maintenance-to-buy-warranty-and-repairs-switches-under-each-parent) —
**Events**: [events](#events) · [event_reimbursements](#event_reimbursements) — **Bookings**: [bookings](#bookings) —
**Membership**: [membership](#membership) · [presence](#presence)
**Notifications**: [notifications](#notifications) · [email](#email) · [sms](#sms) · [whatsapp](#whatsapp) · [telegram](#telegram) ·
[slack](#slack) · [mattermost](#mattermost) · [discord](#discord) · [webhook](#webhook) — **Reports**: [reports](#reports) · [analytics](#analytics) —
**Payments**: [payments](#payments) — **Accounts**: [member_accounts](#member_accounts) —
**Mobile apps**: [mobile](#mobile) · **Connected devices**: [devices](#devices) — **Shop**: [shop](#shop)
**Platform (not modules)**: [superadmin space controls](#superadmin-space-controls-platform-always-on) ·
[managed hosting (off by default)](#managed-hosting-off-by-default)

---

## Inventory

### public_inventory

[Read the public_inventory module reference](MODULES-INVENTORY.md#public_inventory).

### request_workflow

[Read the request_workflow module reference](MODULES-INVENTORY.md#request_workflow).

### staff_admin

[Read the staff_admin module reference](MODULES-INVENTORY.md#staff_admin).

One account per person: staff roles are granted to a person's existing account as
a staff-track membership, separate from any community membership in the same space; only the
superadmin grants the Space Manager role. No module turns on staff authority by itself: a role
grant does. Password sign-in remains available without Member accounts, Membership, Email,
staff invitations or MFA. (The staff sign-in and recovery screens move onto the one personal
sign-in in a later update; until then they work as before.)

### evidence_uploads

[Read the evidence_uploads module reference](MODULES-INVENTORY.md#evidence_uploads).

### qr_management

[Read the qr_management module reference](MODULES-INVENTORY.md#qr_management).

### scanner

[Read the scanner module reference](MODULES-INVENTORY.md#scanner).

### asset_units

[Read the asset_units module reference](MODULES-INVENTORY.md#asset_units).

### containers

[Read the containers module reference](MODULES-INVENTORY.md#containers).

### bulk_import

[Read the bulk_import module reference](MODULES-INVENTORY.md#bulk_import).

### stock_transfers

[Read the stock_transfers module reference](MODULES-INVENTORY.md#stock_transfers).

### qr_print_batches

[Read the qr_print_batches module reference](MODULES-INVENTORY.md#qr_print_batches).

### guest_handover

[Read the guest_handover module reference](MODULES-INVENTORY.md#guest_handover).

### To-Buy (was `procurement`)

A capability now: `inventory.tobuy` and `machines.tobuy`, see
[the per-parent switches](#maintenance-to-buy-warranty-and-repairs-switches-under-each-parent) and
[the To-Buy reference](MODULES-INVENTORY.md#procurement).

## Stocktake

### stocktake

[Read the stocktake module reference](MODULES-INVENTORY.md#stocktake).

## Machines

### machines

[Read the machines module reference](MODULES-WORKSHOPS.md#machines).

### machine_service

[Read the machine_service module reference](MODULES-WORKSHOPS.md#machine_service).

Finalized consumable costs accompany their service sources and are removed with them
during module purge; independent manual pool usage and its recorded costs remain.

**One "Request a job" flow for every machine type.** Members of the
space who are checked in pick a machine type that takes jobs, upload files in the formats that
type accepts, add material and notes and confirm the pickup, failure and ownership terms. Every
type shares the same queue (live "#N in queue", "You're next", an ETA that respects opening
hours for attended machines), quotes the member approves (`machines.job_quotes`, per type),
payment at completion or before queueing, failure outcomes (a space fault re-runs free at the
front; a member fault follows the type's failure charge), pickup codes, reminders and a staff
"Not collected" from day 14. Staff work a per-type queue board (reorder, urgent pin, assign,
start, batch start with `machines.batch_start`, finish, collect). The 3D-printer form is an alias
of the same flow. Off (`machines.job_requests`): no member submits a job; staff keep every job.

**Metered machine sessions.** With `machines.sessions` on, every machine has
a session QR (Machines › a machine › Sessions). A member who is checked in, has machine access
and is not blocked by a booking, lockout or downtime scans it, sees the hourly rate, minimum and
longest session, taps Start and later Stop; staff start, stop and check sessions for members from
Machines › Sessions, and an integrated machine's own job reports open and close one. A forgotten
session stops itself at the type's longest session (type Settings, default 4 hours), at check-out
or at closing time and waits for a staff check, where the time can be corrected with a reason
before it is confirmed. The charge follows the machine type's hourly rate on the rate card, frozen
when the session started, as a pending charge staff settle. Reports: sessions by member and
machine, utilisation, busiest days and hours, idle machines and flagged sessions. Off: no session
screen, route or sweep; everything recorded is kept. A purge deletes sessions and their
corrections only.

<a id="printing"></a>
### printing (retired)

<a id="printing-retired"></a>
Not a module since 1.0.0 (decision 340b): the 3D print queue is one machine type inside
[`machine_service`](#machine_service), which handles service requests for every machine type. Its
workflow (`printing_requests`), the printer service report, the `print` limit, print notifications and
the public print form all moved there. A space that had printing on keeps machine service on
(migration `makerspaces/0154_retire_printing_module`); anything that still sends or stores `printing`
is read as `machine_service`. `/features/printing` redirects to `/features/machine-service`.
[Upgrade details](MODULES-WORKSHOPS.md#printing-retired-in-100).

### Maintenance (was `maintenance`)

A capability now: `machines.maintenance`, see
[the per-parent switches](#maintenance-to-buy-warranty-and-repairs-switches-under-each-parent) and
[the maintenance reference](MODULES-WORKSHOPS.md#maintenance).

## Maintenance, To-Buy, warranty and repairs: switches under each parent

The `maintenance` and `procurement` module keys and
put what they switched — plus warranty, which never had a key — **under each parent** as
two-level capabilities, each its own switch. Machine ones sit under `machines`, room ones
under `bookings`, and item ones in the parentless inventory family (labelled "Inventory",
like `inventory.kiosk`). Rooms get no To-Buy or warranty switch yet.
The Django apps stay internal and separable (`TOMBSTONED_APPS` still removes them).

| Capability | Parent | Default | What it switches |
|---|---|:--:|---|
| `machines.maintenance` | `machines` | | Machine maintenance schedules, logs, documents, overdue list, calendar feed, reminders and the dashboard/report sections; machine work orders, the downtime ledger and maintenance lockout |
| `machines.tobuy` | `machines` | | To-Buy rows for machine consumables (the `printing` stream) and automatic filament low-stock drafts |
| `machines.warranty` | `machines` | | Warranty records and documents on machines |
| `inventory.tobuy` | — (Inventory) | | To-Buy rows for inventory items (the `hardware` stream), reorder drafts and, later, the shop |
| `inventory.warranty` | — (Inventory) | | Warranty records and documents on inventory assets |
| `machines.repairs` | `machines` | | Repair jobs on machines: the Repairs queue, triage onto the machine work order, the technician directory, sends by email/chat, visits, parts, quotes and ledger payouts. Requires `machines.maintenance` |
| `machines.issue_reporting` | `machines` | | Members report a problem from their own machine job or, where the space publishes machine details, from the public machine list (without member accounts: people who booked the machine, by their verified email); the type-scoped Machine Manager and the Space Manager are notified (works without repairs: notify only) |
| `inventory.maintenance` | — (Inventory) | | Maintenance schedules and logs on inventory items and units, and their work orders |
| `inventory.repairs` | — (Inventory) | | Repair jobs on items and units, as for machines. Requires `inventory.maintenance` |
| `inventory.issue_reporting` | — (Inventory) | | Borrowers report a problem from their own loan or the item's public page (account-less borrowers by their verified email); the Inventory Manager and the Space Manager are notified |
| `bookings.room_maintenance` | `bookings` | | Maintenance schedules and logs on bookable rooms, and their work orders |
| `bookings.room_repairs` | `bookings` | | Repair jobs on rooms, and taking a room out of service (block new bookings, the default, or warn). Requires `bookings.room_maintenance` |
| `bookings.issue_reporting` | `bookings` | | Bookers report a problem from their own booking; the Booking Manager and the Space Manager are notified |
| `inventory.maintenance_reminders` | — (Inventory) | ● | Tell the Inventory Manager (the `hardware_requests` family) the day before item or unit maintenance is due and the day after it goes overdue. Requires `inventory.maintenance` and Notifications; off sends nothing and keeps every schedule |
| `bookings.room_maintenance_reminders` | `bookings` | ● | The same for room maintenance, to the Booking Manager (the `bookings` family). Requires `bookings.room_maintenance` and Notifications |

`maintenance.meters`, `maintenance.calendar_feed`, `maintenance.reminders` and
`notifications.delegated_recipients` keep their keys and now sit under `machines`, each
requiring `machines.maintenance`.

- **One To-Buy list, two switches.** A row's stream is its domain: `printing` rows belong
  to `machines.tobuy`, `hardware` rows to `inventory.tobuy`. A parent whose switch is off
  hides its rows (its routes answer 404, its rows stay) and takes no new ones; the other
  parent's rows are untouched. The list is gone only when both are off.
- **One warranty app, two switches.** A warranty on a machine follows `machines.warranty`,
  one on an asset `inventory.warranty`.
- **Off means off.** Every folded route answers **404** while its switch is off; no
  reminder, alert or low-stock draft is produced; nothing shows in the console. Turning the
  switch back on restores everything.
- **Upgrade.** Migration `makerspaces/0111` keeps every space exactly as it was:
  `maintenance` installed → `machines.maintenance`; `procurement` installed →
  `inventory.tobuy`, plus `machines.tobuy` where `machines` is installed; warranty rows on
  assets/machines → the matching `*.warranty`. The old keys are stripped from stored rows and
  audited as `makerspace.module_retired`. No row of any table is changed.
- **Purge.** Switching off keeps the data. Deleting it is the separate superadmin action
  **Purge for good**, in the web console (Platform → Spaces → Manage → Feature data)
  or `/control/` (a preview of the rows, the key typed back, recent re-authentication, audited
  `makerspace.capability_purged`), split per parent:
  purging `machines.tobuy` never deletes an inventory row.
- **Who switches them.** The Space Manager; a module's manager with that module's settings
  grant (see [Settings authority](INVARIANTS.md#settings-authority-release-2-lane-l17-101-128-c-11)).
- **Repairs and issue reporting.** A report needs its area's `*.issue_reporting`
  switch; everything after it needs `*.repairs`, which needs the area's maintenance switch
  because the repair job is the maintenance work order. With repairs off a report is notify-only and
  the manager fixes, closes or rejects it. Off answers 404 and keeps every report. Purging
  `*.repairs` deletes that area's issues with their history, photos, technician sends and
  parts; `*.issue_reporting` owns no rows of its own; the shared technician directory goes
  only with a tenant purge. Purging `inventory.maintenance` / `bookings.room_maintenance`
  deletes that kind's schedules, logs and work orders (rooms also their outages). See
  [Repairs and technicians](INVARIANTS.md#repairs-and-technicians).
- **Repairs reports (RP-5).** While any `*.repairs` switch is on (the work-order list also with any
  maintenance switch), Reports offers open and overdue work orders, technician workload, repair time
  per area and parts used, with CSV export. A Technician sees their own jobs; each manager sees their
  own area (a Machine Manager only their machine types).


## Events

Public makerspace pages and global organization pages do not introduce module keys. A public,
servable makerspace may publish an informational `/<handle>` page with no content family installed.
Its inventory, event, booking and membership sections still obey their existing module gates.
Only a local Space Manager edits a makerspace page; organization profile governors edit their own
global page. Platform accounts do not edit these pages.

The existing Events module owns `/e/<public_token>` and enhanced event websites. `events.website`
controls the website builder; a basic public event may use its short URL without website release.
Saving content changes a draft, and release selects a complete immutable snapshot. Uninstalling
Events hides these surfaces while retaining snapshots, session identities and private bytes. An
explicit Events data purge removes that venue's history and queues retryable private-byte deletion;
unrelated makerspace and global organization pages remain. Past organization cards expose only the
approved archive fields and do not reopen expired event websites.

### events

[Read the events module reference](MODULES-WORKSHOPS.md#events).

**Paid ticketing v2.** Eight capabilities, all off by default, keep their data when
turned off: `events.orders` (with `events.seat_holds`, `events.addons`, `events.series_passes` and
`events.transfers` under it), `events.desk_collect`, `events.refund_override` and `events.venue_fees`.
A buyer must be signed in; each seat becomes one registration for one attendee account, claimed by
signing in with the address it names. Money owed is one `event_order` (or `event_venue_fee`)
`Payment`, events income, recorded by `charges.events`; every refund is a staff-approved refund
case. Registration and booking confirmation emails carry an `.ics` invite (and, with
`events.ticket_designs`, the ticket PDF) and "add to calendar" links; the private join link never
rides the invite. A purge of Events deletes orders, seats, dues and holds with their events;
the payment ledger rows stay (they are permanently core).

**Applications, review stages, attendance, crew and check-in lists.** Six
capabilities, all off by default, keep their data when turned off. `events.applications` opens the
hackathon admission engine (form, review, offers, RSVP, waitlist) on any one-off event, without
teams or submissions; `events.application_stages` adds review stages, each with its own reviewer
panel, criteria, blind switch and 1 to 20 reviews per application, a seeded reviewer assignment and
an "advance" decision. Paid places are still charged after the place is confirmed.
`events.attendance_confirmation` lets staff ask "Are you still coming?" (never automatically, 12
hours apart); with the per-event switch "free the place on No" a free place goes to the waitlist and
a paid one is cancelled under the refund policy, any refund waiting for staff approval.
`events.crew` adds the organising crew: a reviewed sign-up link, free crew places outside capacity,
a catering count and an opt-in public crew section; `events.crew_claims` (with Event reimbursements)
lets crew claim expenses. `events.checkin_lists` adds swag, meal and workshop lists beside entry
check-in. Turning any of them off hides its screens and its routes answer 404; a purge of Events
deletes this data with its events.

**Hackathons and related features.** Hackathons
are features inside Events, not a separate module. Five declared switches are ordinary per-space switches, off for a new space, that a Space Manager may turn on:
`events.hackathons`, `events.mentoring` (since 1.0.0 it no longer requires hackathons: Mentor Desk
works on any event), `events.mentor_rounds` (requires mentoring and hackathons), `events.volunteering`, and `events.project_gallery` (requires
hackathons). 1.0.0 adds one more, off and requiring hackathons: `events.pairwise_judging` (a third
judging mode). KiCad files stay download-only. Each hackathon also needs its disabled-by-default event config enabled.
Volunteering can serve ordinary events. Schema, routes and generated API exist; live
provider installation and acceptance remain incomplete. See the [runbooks](events/README.md)
and [exact integration closure ledger](events/integration-status.md).

Choosing the Events area in setup does **not** switch these five on: `setup_areas.py` lists
them (with every reserved key) in `EXPLICIT_OPT_IN_FEATURES`, so `features_for()` leaves them
off and a space opts in to each programme switch on its own.

Authored workflows cover applications/review/private decision release/RSVP/waitlists,
three team modes plus opt-in finder, contributor shifts/hours, Mentor Desk, immutable
upload/link submissions, weighted or top-three judging, results/gallery, v2 badge
credentials, certificate verification/library/bulk/print, forms v2 and operations tools.
Account-owned Saved details is independent of Events and host membership; its vault is
not organizer-readable.

Staged forms are part of Events (no module key). Organisers publish forms tied to a
stage: application, shortlisted, accepted/RSVP, pre-event or post-event. Application-stage
forms are answered with the signup itself and are saved in the same transaction, so a
required form left out refuses the whole registration or application. A required form
set to "block" stops RSVP, check-in (including offline-synced check-ins) or a travel
claim until it is complete; "warn" lets the member continue and sends a reminder. Stage
uploads count against per-member and per-event quotas and expire a set number of days
after the event (`EVENT_STAGE_*` settings). An Events purge deletes stage rows after
keeping their file-cleanup locators; a travel-support-only purge keeps them.

Feature disablement removes its gated live actions/reads and retains definitions, history
and private objects. Events uninstall retains those rows; deployment tombstoning removes
runtime surfaces while retention/PII/purge/backup declarations survive. Events purge uses
the child-before-parent graph and removes owned programme rows and keys, preserving the
core money ledger, global account vault and foreign profile bytes. Every cleanup that
removes an asset key (retention and purge custody alike) first proves the key is gone --
all versions, delete markers and multipart uploads -- and then writes a durable, FK-free
`SubmissionStorageCleanupReceipt` (key hash and counts, never a locator). A daily
reconciliation (`event-storage-reconcile`) corrects event usage drift from the live asset
rows, audited as `event.asset_usage_reconciled`. Imported public/consent/grant/credential state
is inert until fresh target-side authorization; imported assets are charged to the target's
event pool exactly once, when that reconciliation first sees them (the obligation row is the
idempotency key).

Managed hackathon storage is a separate decimal **25 GB per event** pool (25,000,000,000
bytes); self-host can configure a byte budget or unlimited event pool. File/group/submission
bounds and used+reserved accounting still apply. Files expire 365 days from the recorded
results/cancellation/fallback anchor without deleting records/hashes; corrections do not
extend expiry. Live expiry does not erase older backup archives. [Media limits](events/media.md)
and [operator notes](events/operations.md) explain pending storage/scheduler adapters.

Events can run with membership and the online payments rail off. Members-only remains the
default audience; opt-in account registration, invitations, ticket types and promo codes
support public workshops. Paid tickets still create core ledger charges for offline settlement.

Opt-in `events.organization_audience` adds “Participating organizations”: active members of
this event's organizer organizations and venue owner, directly or through their owned makerspaces,
can register without joining the venue. Manager/affiliate links do not qualify. Public event
labels name the usable organizations; membership loss leaves existing tickets readable.
Portable imports block this audience until an authorized editor explicitly confirms the target
organizations and ownership; ordinary edits and cloning cannot clear the block. Deployment
backups preserve the original graph. Uninstall/purge retain the core money ledger.

Event managers and organization organizers can invite staff to one event or series with
selected permissions for details, registrations, invitations, check-in and scheduling.
These helpers use member accounts and can sign in to see only their granted events; grants confer no makerspace
role or actions. Invitations expire after seven days and revocation applies immediately.
Grants and invitation credentials are excluded from portable exports and imports;
the destination must issue fresh access. Uninstall retains the rows, while events purge
deletes them, including when the events app is tombstoned.

The ordinary event tools also include draft duplication, validated registration-answer edits,
five-minute cancellation undo, feedback starter templates, owned ticket PNG downloads and
Google Calendar links. They use the Events module and the relevant staff permission; there
is no additional feature switch. Duplication copies owned cover images to fresh keys and
never copies participation or grants. Undo refuses historical charges, consumed invitations
or discounts, closed admission and unavailable confirmed seats. Public registration counts
can be hidden per event. Purge removes these event fields and copied images with their
existing event records; uninstall retains them.

Opt-in `events.certificate_designer` adds private artwork uploads, positioned name boxes
and server PDF previews in the Events drawer. Every save creates an immutable revision;
issued certificates freeze the selected design, so later changes never alter pending or
retried certificates. Turning the feature off removes editing and preview access while
existing certificate snapshots remain readable through their ordinary authorized path.
Artwork, revisions and certificates are removed by an Events purge in dependency order.
With it on, an event may also keep a separate design per certificate kind (attendance,
participant, finalist, winner, volunteer, mentor, judge, organiser), falling back to the
default design; A4 and US Letter in either orientation or a custom size; lockable and
hideable layers with snapping, on-canvas resize and rotate, alignment, zoom, free text
colours with a contrast check, and `{{kind}}`, `{{award}}`, `{{role}}`, `{{place}}` merge
tags. Up to three signatories can print a signature, name and title; an event may require
each signatory to approve a design before its certificates are issued or emailed (off by
default). Holders get a PNG, a share image and a LinkedIn "Add to profile" link, and choose
whether the public verification page shows their name (off by default). Staff plan bulk
issues by group (attendance, participants, winners and finalists, thank-yous, including
organisers) with a recipient list, skip reasons and a sample render before confirming.
Designs, kinds and signatories sit behind this feature; turning it off hides them (issuance
falls back to the default layout) and keeps signatories and approvals. Issuing, the issued
list, holder downloads, sharing and verification belong to Events itself and work without it.
Legacy display badges use the shared positioned layout engine and remain free of contacts
and bearer QR codes. The separate v2 desk-badge workflow permits only its typed opaque,
event-bound check-in credential QR; it requires authenticated online resolution and
generation-bound confirmation. It never permits contact fields, arbitrary bearer URLs or
offline v2 admission. Custom answers require registration
management plus the tenant audit permission. These badge changes use the existing Events
module rather than a new feature switch.

Opt-in `events.broadcasts` requires Notifications and Email. Staff with event registration
authority compose email campaigns filtered by registration status and attendance, review
drafts, send and cancel from the Events drawer. Only verified eligible accounts receive
mail; preferences, suppression and quiet hours apply. With a saved personal category selection,
envelopes own channels including email/fallback; otherwise the campaign worker owns email
and extra-channel envelopes pre-skip it to avoid duplicate mail. Staff rooms
never receive campaign bodies. Delivery history survives uninstall;
events purge removes campaigns and their event-source outboxes. Imported unfinished
campaigns are cancelled and cannot resume. Bulk email-bound invitations reuse Events
invites and email only an event link; the signed-in participant verifies their email to
use an invitation without entering a code.

`events.api_read` is off by default. Only a platform superadmin can grant
`events:read`, `participants:read` and `participants:attendance:read` to a server
client bound to one makerspace. Read routes always require a valid HMAC signature,
even when public-API enforcement is optional. Participants require event and
participant scopes; attendance needs the extra scope. Contacts, custom answers,
payment data and bearer credentials are excluded. Without the feature reads are
refused. Uninstall retains history; purge uses the existing Events retention graph.
Bookings reuses the core target/signature/keyset mechanisms through typed adapters.

Opt-in `events.website` adds curated event and series pages: introductions and page logos,
speakers, tracks, rooms, sessions, sponsors, FAQs and links. Detail editors manage sections
and private images; schedule publishers manage programme times, live delays and website
release. Existing events start without a released website. Publishing an event releases its
saved page only when “Publish website with event” is selected; pages can then be released
or unreleased independently. An occurrence inherits its series page until an editor saves
an independent, initially unreleased copy. Event duplication copies content and images to
fresh private keys, with no copied release or live delays.

Opt-in `events.embed` requires `events.website`. A released, public, unexpired event can
appear as a backend HTML card only on the makerspace's exact HTTPS framing origins,
configured in Public site settings by a makerspace manager. The empty list disables
embedding. Ordinary SPA pages deny framing. Public website images are private stored
objects read through the live visibility gate, not public bucket URLs. Existing event
covers retain their public behavior. Deployment-local discovery, canonical sitemaps and
crawler share cards respect public visibility and directory consent; discovery does not
require an enhanced page to be released. Uninstall hides the enhanced surfaces and retains
the rows and objects; Events purge removes both. Portable imports retain editorial content
and private objects but reset page release and framing origins for target-side review.

#### Public event surface

Four answers decide who reaches an event, and none of them is a new lifecycle state:

* **Who can see it** is `is_public` (only your team, or anyone with the link).
* **Who can find it** is `Event.listing`: *listed* events appear on the events page, Discover,
  organisation and Pages collections, member profiles, series listings and the sitemap;
  *unlisted* events appear on none of them and their pages, share cards and API answers carry
  `noindex, nofollow`, but anyone holding the link (`/events/<token>`, `/e/<token>`, a short
  link) can open them and sign up. A private event is never listed. A series' `listing` is
  copied to occurrences when they are generated; each occurrence then owns its own.
* **Who can sign up** is the unchanged `registration_audience`.
* **Page state** (`page_state`: live or offline) takes a published page down everywhere
  public, as a uniform 404, without cancelling or unpublishing the event.

Opt-in **`events.short_links`** (off) gives an event one live `/e/<7-char base62>` code beside
the long address, made on request by staff holding the event's publishing authority. The
code follows the event (slug and host changes keep it working); regenerating retires the old
code at once, and a retired code is never issued again. Resolution is rate-limited and has
exactly the public event gate. Visits are one number per event per local day, counted for
people (not link previews), never who visited. Off: staff routes and codes 404; codes are kept.

Opt-in **`events.online_delivery`** (off) marks an event in person, online or hybrid. The join
link is stored encrypted and is released only to a confirmed registrant: their ticket, their
confirmation email and their own calendar. It is never on a public page, share card, embed or
audit row. Off: no mode chip, no link anywhere, editor fields hidden; the link is kept.

**`events.embed`** also serves a styled card at `/embed/<space>/<event token>/`, framable only
by the origins in the space's own event allow-list (`EventEmbedPolicy`, off by default; set in
the events settings by the Space Manager, or the Event Manager with the events grant).
Sign-up opens the event in a new tab.

Every public event has a share image (`share.png`) used when it has no cover. The member ticket
shows a venue map link for in-person and hybrid events. The Event Manager switches the event
PDF and event exports (`reports.event_pdf`, `reports.event_exports`) while holding the events
settings grant. A staff member who runs events in several spaces picks the host space when
creating an event.

**Communications and analytics.** The broadcast composer saves drafts as
you type (versioned, so a second tab cannot overwrite silently), shows delivery tallies by
best outcome (delivered, waiting, failed, skipped; never who), and "Send now" holds the
message five seconds with a visible Undo; after that the accepted-mail rule applies.
Opt-in **`events.broadcast_templates`** (off) adds 13 starter templates (subject, message,
audience and design) and three more brand designs: accent band, photo header and letter.
Opt-in **`events.approval_digest`** (off) emails each organiser one summary every 30 minutes
while sign-ups wait for approval (titles and counts only; nothing when nothing waits).
A staff removal is announced to the member only after its five-minute undo window has
passed (an undone removal sends nothing), a member who verifies a new email gets their
upcoming tickets again, a day-ahead reminder skips sign-ups from the last 12 hours, and a
confirmation for an online or hybrid event carries the join link. Event analytics add
arrivals by 15-minute window, the check-in method split, feedback choice charts (written
answers are never charted), waitlist conversion, series turnout and short-link visits; the
platform view adds organisation cross-event totals with counts under 10 withheld.
**`events.anonymous_feedback`** (on) lets a feedback form promise anonymity while
certificates are off: answers keep no registration, account or IP. With it off (or unticked
on the form) feedback is identified and needs sign-in. A form already promised anonymous
accepts nothing while the switch is off.
Opt-in **`events.mentor_chat_alerts`** (off) posts new Mentor Desk help requests to the
team chat rooms an organiser picks, only while a mentor is on shift: outbound text with the
topic, team name and a Mentor Desk link, no buttons, quiet hours respected.
Opt-in **`events.submission_integrity`** (off) checks each project snapshot's GitHub
repository for commits from before kickoff and shows an information chip to judges and
organisers. It never disqualifies, hides or scores; GitHub failures leave no flag.
Opt-in **`events.organization_sender`** (off) shows a co-hosting organisation's name ("Club
via Space") and Reply-To on event email; the space's address, provider and email gate stay.

Not built, by decision: **guest RSVP** (registration always needs an account), and
**organisations host only through a space they own**: an organisation never hosts an
event without a makerspace.

## Bookings

Opt-in `bookings.website` adds resource detail pages with curated rules, amenities, FAQs,
links, sponsors and private gallery images. Existing active/public resources retain their
core catalogue and booking behavior when the feature is off or the page is unreleased.
Only explicitly published sections and their images appear after a separate website
release. Resource `edit_details` staff edit content/images; `publish_page` staff release
or unrelease a saved revision. Neither permission can make a private resource public or
activate it. Private previews are separate authorized, no-store reads.

`bookings.embed` also defaults off and requires `bookings.website`. Released resource
cards can be embedded only from the makerspace's exact HTTPS framing-origin allow-list;
ordinary site pages continue to deny framing. Share cards use the existing public cover,
never a private gallery image. `/discover/bookings` and sitemaps honor directory consent
and verified custom domains separately from direct resource access. New discovery is
paginated; the existing tenant resource list remains an array.

Disabling either feature retains editorial data. Bookings module purge removes pages,
sections and private gallery objects with their resource; whole-tenant purge also collects
them. Resource clones copy assets into independent keys and start private/unreleased.
Portable imports retain editorial content but reset release and framing trust for target
review; deployment backups preserve the original graph.

Opt-in `bookings.broadcasts` requires Notifications and Email and defaults off. Resource
reservation managers can compose, preview, queue and cancel email campaigns for pending
and/or confirmed bookings starting in a bounded future window (maximum 366 days). Each
account receives a personal envelope when a bookings-category selection exists; otherwise the
batch worker retains verified-address email, never both. Requester
settings, membership consent where present, personal preferences, suppression, quotas and
quiet hours apply. Campaign bodies never enter staff rooms; the legacy email path remains outside
digests. Import preserves history
but cancels unfinished campaigns and removes source outbox authority.

Booking reminders also reach eligible account-only bookers, with no Membership, Events,
Presence or online-payment dependency. Old queued reminders are invalidated by cancellation
or a changed booking window/revision, including entries in already-built daily digests.
Unverified email and existing membership opt-out still suppress delivery. Bookings purge
removes campaign/delivery history and booking-source outboxes; the core ledger remains.


### bookings

The Requests queue spans only resources the actor manages. Reject requires a reason; cancel accepts
one. Place galleries hold up to 12 public photos; Hosted at uses public venue matches/host-cover
fallback. Staff or the exact account owner can record one check-out with typed outcome and an
append-only encrypted remark; non-all_good outcomes require a remark and open an issue for triage.
Requester notifications now default on; the upgrade preserves audit-recorded tenant choices and
resource overrides. Bookings purge includes departure/issue rows and gallery objects.

**Plan-included hours (release 1.0.0).** A membership plan can include booking and machine hours per term.
Each booking draws them down through an insert-only ledger (`IncludedHoursUsage`) that is reversed on a
rejection or an in-policy cancellation. Without the `membership` module there are no plans, so nothing is
included and every booking is charged as before. A bookings purge deletes the ledger with the bookings.

Bookings accepts authenticated active accounts without installing `membership`. Existing
memberships retain their waiver requirement; booking in advance never requires presence.

[Read the bookings module reference](MODULES-WORKSHOPS.md#bookings).

`bookings.confirmations` (off by default) adds owner-only confirmation details, a private QR
PNG, Google Calendar link and single-booking ICS download. `bookings.checkin` (also off,
requires confirmations) lets authorized staff resolve that resource's QR and separately
confirm or reverse arrival. It requires no events, membership, presence or online-payment
module. Arrival is recorded from 30 minutes before start through end and remains independent
of completion and charges. Active arrival must be reversed before cancellation, rescheduling
or no-show; completion retains it and a later correction never reopens the booking.
Switching these features off hides their routes without deleting history. Bookings purge
removes arrival history before reservations; portable archives retain historical facts and
regenerate QR credentials. These are arrival counts, never measured-use duration.

`bookings.passes` (off by default, requires confirmations) adds printable PDF passes,
a resource pass-designer tab and sample previews. Only display name, resource, booking
window and an optional booking reference can print. Answers, notes, contacts and QR
credentials are always refused, including in older stored layouts. Owners download their
own confirmed/completed pass; staff need check-in permission and a current recorded
arrival. Template editing alone grants no scanner printing or roster access. Layouts stay
on uninstall and travel as bounded resource configuration; Bookings/tenant purge removes
them with resources. No artwork or PDF objects are stored. Without this feature,
confirmations and arrival continue independently and pass routes refuse.

`bookings.staff_grants` (off by default) delegates selected operations for one resource to
member accounts, without creating tenant staff identity.
Its four permissions cover descriptive editing, reservation management, check-in and page
release. Pricing, rules, machine links, activation, visibility policy, finance and further
delegation retain tenant permissions. Invites expire after seven days and recheck the
sender's current authority when accepted. Without the feature, existing tenant booking
management continues and resource grants confer no access. Uninstall retains history;
Bookings purge deletes resource staff grants/invites along with resources and reservations,
while preserving the core payment ledger. Portable imports require staff to reissue grants.


`bookings.clone` (off by default) lets tenant booking managers create an active,
private copy of resource configuration with independent cover images. Protected
booking rules start at defaults; copying them requires makerspace-management
permission. No bookings or staff access are copied. `bookings.staff_tools` (off by
default) adds reservation note/answer edits, validated time moves and exact undo of
cancellation within five minutes. Moves obey the existing and proposed cutoffs and
current rules; undo refuses any historical charge or changed admission state. Neither
feature grants payment, machine-access or identity-reassignment authority.
Without these features the ordinary existing workflows continue. Cancellation
provenance and restored lifecycle notifications remain part of booking history;
uninstall retains them, and ordinary Bookings purge removes resource/reservation
history and their owned cover images while preserving the core payment ledger.


## Membership

### membership

[Read the membership module reference](MODULES-WORKSHOPS.md#membership).

**Member cards.** Member cards ride this module: a free card designer (space default,
per-plan and per-title designs, approval by a Space Manager when switched on), cards issued when a
membership starts, PNG/PDF downloads, bulk PDF/ZIP/email jobs (files kept 7 days), a desk scan that
only identifies, and an optional public check page. The designer has six templates in light and dark,
live template previews with a real holder's details, version history with restore, alignment guides,
grouping, Code128 barcodes, photo filters, preflight checks, a sheet preview before any print job and a
printer calibration sheet. There is no fee on any card. Turning the module
off hides them; a purge deletes cards, designs, card settings and their stored files.

### presence

Time-limited member and guest check-in and the public current-presence TV display. Independent,
opt-in and dependency-free; self check-in needs an enabled/configured geofence and an in-range
browser reading. GPS remains spoofable; authorized staff can check in members/walk-ins without it.
The presence service and bootstrap share 1/2/3/4 h defaults (configured presets win).
Status is working, visiting, attending_event or guest. Names and personal
opt-out are controlled separately; public project/event titles need their own live visibility.
Expiry produces a personal renewal notice, default in-app/push. `/m/<slug>/now` displays current
rows only; it publishes no account IDs, contacts, coordinates or history.

Without it: session, roster, privacy and TV routes refuse and the module-gated UI disappears.
Uninstall retains history; purge deletes `PresenceSession`, `PresenceSettings` and
`PresencePreference`; portable import drops them. `makerspaces/0096` installs presence on all
existing makerspaces, including archived ones, preserving other choices; reverse is a no-op.
New makerspaces still opt in. Current-session exposes personal opt-out/name policy even when empty.
Space Managers configure privacy in the module-gated settings section. The expiry category still
lacks feature-enum/editor integration; see the presence rule in [INVARIANTS.md](INVARIANTS.md).

**Space display screens (TV).** With `presence.public_display` on (off by default), Settings, Display
screens pairs a TV by a 6-character code (valid 30 minutes) or issues an address that carries the screen's
secret in its `#k=` fragment and is shown only when created or replaced. A screen's sections need their own
modules: here now needs `presence`, the calendar needs `events`, machines now needs `machines`. With
`display.anthias_push` on, SpaceWorks also keeps the matching web asset on registered Anthias players in
step. Setup steps are in [display-screens](how-to/display-screens.md) and [anthias](how-to/anthias.md).

### member_accounts

[Read the member_accounts module reference](MODULES-WORKSHOPS.md#member_accounts).

This controls the community account ecosystem. A person who holds staff roles uses the same
account (one account per person since 1.0.0); the platform account's password door and recovery
stay independent, and member self-service recovery never resets a platform account.

## Notifications

### notifications

[Read the notifications module reference](MODULES-PLATFORM.md#notifications).

Personal delivery uses explicit-recipient envelopes and verified provider endpoints, with
multi-select category preferences and email fallback. Space Managers configure encrypted channel
credentials under **Chat alerts**; staff manage their own connections under My channels,
and a member Channels tab exists. Manager defaults prefer verified Telegram, otherwise email;
other accounts default email/in-app. Tenant matrix/module/suppression rules still apply. WhatsApp
is personal-only with `twilio|meta` providers and an independent default-off `whatsapp` module;
both providers are registered/mounted and the former missing-module blocker is resolved.
SMS uses Twilio under its own default-off module. Physical sender/STOP history, BSUID correlation
and device push live beneath canonical envelope delivery. The inbox module is optional.
Member JWTs reach exactly the six personal routes and OAuth uses authenticated challenge verification.
1.0.0 adds: **`notifications.inbox_snooze`** (off) to snooze an inbox message for
up to 30 days or archive it (off: every row shows again, nothing lost);
**`notifications.web_push`** (off) for opt-in browser notifications of new inbox messages
(W3C Web Push with the deployment's `WEB_PUSH_VAPID_*` keys; only public push services are
accepted as endpoints); **`notifications.escalation`** (off) re-pings the space's general chat
rooms and opted-in browsers once when an urgent staff notice is unseen for 30 minutes; and,
for every space, a chat room whose last five deliveries all failed is switched off with a
staff notice. Staff-grant invitations for events and bookable spaces, and organisation
invitations given an optional invitee email, are also offered on the invitee's own chat
channels when the address belongs to a verified account (never a room).
Remaining delivery limits are recorded in the
[delivery contract](notification-contract.md#integration-limits-in-this-tree). Security mail and
mandatory-mail exemptions keep their own delivery rules.

### email

[Read the email module reference](MODULES-PLATFORM.md#email).

### sms

Default off independently of the optional inbox and OTP SMS. Verified account-only owners
with a current tenant tie may consent; revoked/restricted accounts remain excluded.

[Read the SMS module reference](MODULES-PLATFORM.md#sms).
Provisioning, verified callbacks, quotas and recovery: [messaging operator guide](messaging-channels.md).
With reports enabled, communications health includes scoped SMS delivery cohorts,
segment estimates/bills and a labelled current consent snapshot. Platform metering
separates notification usage from OTP counts; [measurement notes](SOURCE-MAP-REPORTS.md#communications-and-messaging).

### whatsapp

Default off and personal-only, with canonical Twilio/Meta providers. The combined registry
contains this key, removing the former Meta missing-module readiness blocker. Existing operational
installations need explicit conversion preserving enablement and opt-outs; platform senders stay off
until the operator enables them.

[Read the WhatsApp module reference](MODULES-PLATFORM.md#whatsapp).
Provisioning and the shared sender correlation barrier: [messaging operator guide](messaging-channels.md).
With reports enabled, communications health includes scoped WhatsApp progress and
delivery/read rates plus a labelled current consent snapshot. Platform usage exposes
counts only; [measurement notes](SOURCE-MAP-REPORTS.md#communications-and-messaging).

### telegram

Room alerts plus provider-proven private account messages. The webhook accepts only secret-checked
private `/start` linking; every decision callback is acknowledged and ignored, no keyboard is sent.
Rooms prefer the contract bot token; personal delivery requires it and current endpoint consent.

[Read the telegram module reference](MODULES-PLATFORM.md#telegram).

### slack

[Read the slack module reference](MODULES-PLATFORM.md#slack).

### mattermost

[Read the mattermost module reference](MODULES-PLATFORM.md#mattermost).

### discord

[Read the discord module reference](MODULES-PLATFORM.md#discord).

### webhook

[Read the webhook module reference](MODULES-PLATFORM.md#webhook).

## Reports

### reports

[Read the reports module reference](MODULES-PLATFORM.md#reports).

| Feature | Default | What it adds |
| --- | --- | --- |
| `reports.saved_views` | ● | Personal server-side report filters and columns, with optional manager-published makerspace sharing. Opening a view rechecks both reader and owner authority. |
| `reports.event_pdf` | OFF | Audited post-event analytics PDF using the event-attendance builder; requires Events, full event management and tenant audit permission. |
| `reports.event_exports` | OFF | Registration and feedback CSV/XLSX plus previews; requires Events, event registration management and tenant audit permission. |

Event analytics in the drawer uses one tenant-local event subject through the existing
report registry. New exports cannot be scheduled or aggregated across tenants or an
organization. Subject-filtered saved views recheck both owner and reader. Feature off
refuses its export; it retains event history. Manual PDF files are generated on demand
and add no stored objects; events purge removes the underlying history, not the core ledger.

A co-organizer who holds registration management on one event gets that event's analytics (and, with
`reports.event_exports` on, its registration export) in the drawer; the PDF stays with the event manager.
Release 1.0.0 also adds eleven per-space table reports for area managers: inventory valuation, inventory
utilisation by category, overdue inventory by borrower, the incidents register, the machine jobs register,
certification holders, and the member, guest-pass, volunteer-hours, minors-consent and staff roster exports.
Each needs its own area action (never audit access), is never scheduled or combined across spaces, and the
people exports are identity-bearing. Without `reports` none of them is listed.

Release 1.0.0 also adds **Web and app use** (`channel-usage`): per space, active sessions by channel (web,
iOS, Android) and authenticated calls by channel and app area (web, iOS, Android, API client), for managers
holding `view_analytics`. The phone channels need the `mobile` module. The superadmin gets the same view across
every space (`platform-channel-usage`). Counts only, recorded from this release on; it is never scheduled or
combined across an organization.

Membership reports add counts-only join-month cohorts and retention at 3/6/12 months (or a chosen
anniversary), plus per-currency MRR/ARR from recurring terms. Reports require `membership`;
MRR also requires `VIEW_FINANCE`. Months follow the makerspace timezone. MRR is a plan projection,
uses current prices and waiver state, and excludes custom-day plans. It is separate from collected revenue.
Scheduled reports may require non-empty rows or a numeric metric threshold before generating a file.
Role slugs and action selectors resolve eligible staff at send time, including report authority and
notification opt-out. Currency thresholds must choose a currency when the report contains several.
Delivery remains a private, expiring download link. Purging reports deletes report saved views,
schedules and delivery files; other saved staff-list views remain. Portable imports reset saved-view
state/sharing and drop schedules, so neither restores source disclosure rules.

### analytics

Per-space Metabase and Grafana analytics. **Off by default**; no
module requires it and it requires none. It adds:

- **A read-only database login per space.** The Space Manager (or the superadmin) creates, rotates
  and revokes it under Analytics in the staff console; the password is shown once and kept only as
  ciphertext. The login reads the curated views in the `spaceworks_analytics` schema and nothing
  else. It is a member of L8's `spaceworks_rls_fixed` group and pinned to its space by a
  `tenant_rls.FixedRoleScope` row, so row-level security limits it to that space whatever settings
  it sends. It owns nothing and holds no `BYPASSRLS`.
- **Curated, versioned views** over inventory and loans, machines and jobs, bookings, events,
  tickets and orders, membership, the payments ledger (amounts only) and To-Buy. They carry no
  secrets, tokens, evidence keys, contact fields or free text; member names and emails appear only
  in `members`, and only when the space turns **Show member details** on. The list, columns and
  version are in [Analytics views](analytics-views.md). A view of an optional area follows that
  area's switch: machines, bookings, events and tickets, shop, donations, sponsors,
  membership plans and terms, guest passes, induction certifications, incidents, event or booking
  loan context and included hours return no rows while their module or feature is off.
- **Embedded dashboards.** The Space Manager pastes the Metabase site URL and its embedding secret
  (encrypted at rest) and lists the dashboards to show. Staff holding `view_analytics` (the Space
  Manager always does) open them inside the console through a signed embed URL that expires after
  ten minutes; the secret never reaches the browser.
- **One platform-wide Metabase** (superadmin only, not per space): its own login over the
  `spaceworks_analytics_platform` schema, which sees every space and never member details.
- **Grafana, beside or instead of Metabase** (choose Metabase, Grafana or both). The
  same login and views feed a Grafana data source. The Space Manager (or the superadmin, for the
  platform) saves the Grafana URL, organization and a service-account token (encrypted at rest,
  never shown again), tests the connection, downloads a provisioning bundle (data source plus one
  starter dashboard per area that is on; the password is always a placeholder) and lists the
  dashboards to show: Grafana public dashboards are framed, others are rendered to an image on the
  server with the token. Every view, change, token save/rotate/remove, test, bundle download and
  dashboard opened is audited. Setup: [Grafana setup](grafana-setup.md).
- **Optional web telemetry.** A space manager can select one page-analytics provider and separate
  replay and diagnostics settings. Each remains off until configured and the visitor consents.
  Session replay is limited to the anonymous public `/about` page.
  Platform settings are separate, and turning off the space module disables its telemetry. Provider
  setup, privacy limits and browser-notification distinctions are in [Monitoring and private web
  analytics](monitoring-and-analytics.md#web-telemetry-in-reports--analytics).

Every create, rotate, revoke and view of the credentials, every connection change and every
dashboard opened is audited (`analytics.*`).

**Without it:** the Analytics tab and every per-space analytics route answer 404, and the space's
views return no rows. The connection, its dashboards list and the login are kept, so switching it on
again restores them. Revoke the login to remove it from the database.

**Hosting:** creating logins needs a database owner that can create roles (the bundled Postgres
can). Where it cannot (some managed or free-tier databases), the console says analytics is not
available on this hosting; nothing else is affected. Purging the module, or the space, drops its
login.

## Payments

### payments

[Read the payments module reference](MODULES-PLATFORM.md#payments).
Native Stripe/Razorpay flows and both providers' settings/webhook provisioning:
[mobile integration operator guide](mobile-integration.md#payments-stripe-and-razorpay).
The module gates the online rail; core charge history, receipts and desk settlement remain available.
Refund cases and per-area (and per-membership-plan) refund policies are core ledger too (no module or feature key): staff decide
every refund in the **Refunds** queue, and without the rail an online-paid case can only be declined.
See [refund cases in payment billing](payment-billing.md#refund-cases-and-policies).

### Donations and sponsors (`finance.*`)

Owner decision 550 uses the existing standalone `finance.donations` capability as the
**Donations and sponsors** master switch. It is OFF by default and the Space Manager
turns it on in Areas & add-ons. Turning it off hides the whole Fundraising area,
public donation and sponsor surfaces and scheduled work, and refuses new writes;
all campaigns, gifts, pledges, sponsors and saved sponsor choices are retained.
`finance.sponsors` is an additional sponsor choice and reads off while the master is off.

**Fundraising** is a protected built-in default alongside Space Manager, Inventory Manager,
Machine Manager and Member. These five named defaults belong to the existing fixed catalogue,
which also retains Event Manager, Booking Manager, Handover, Technician and Shop Manager.
It has exactly `manage_donations`: its standalone console opens only Fundraising, with
campaigns, gifts, pledges, sponsors, donor receipt details and receipts. Settings and the
non-profit profile remain Space-Manager-only. RBAC scopes its ledger rows and offline
settlement to donation and sponsorship subjects in its own makerspace. New spaces receive
the role from the catalogue; migration `0156_fundraising_role_550` repairs missing rows in
existing spaces once. Its audited reverse preserves pre-existing roles and refuses to
remove any seeded role in use.

The master adds no dependency on the online rail: with charge tracking enabled and the
rail absent, each gift or sponsorship raises one pending `Payment` with `provider=unclaimed`,
settled offline with an append-only receipt. `charges.enabled` and `charges.donations`
still decide whether real money can be recorded; campaigns and recognition remain free
with charges off (479/509/519). Existing debts keep their ordinary settlement paths.

No module key: four parentless capabilities on the core ledger, each off by default.
`finance.donations` adds a public donation page per space (optional campaigns and funds with a goal
and window), one-off gifts from anyone (signed in, or a guest confirmed by an emailed code), gifts
staff record at the desk, and receipts; `finance.recurring_donations` adds pledges that raise one
charge each month, quarter or year (no card is stored); `finance.tax_exempt_receipts` adds India 80G
receipts (the donor PAN is always encrypted); `finance.sponsors` adds sponsors, tiers, perk
checklists, sponsorship charges and an opt-in sponsor wall on Pages and the event page.
`payments.donations` puts the online rail behind gifts and sponsor money. Every gift is income in
the finance ledger's `donations` area; returning one is a staff-approved refund case. Turning a
switch off hides its screens and routes and stops its jobs; gifts, pledges and sponsors are kept, and
their charges stay in the ledger (they are never purged). Finance staff get reports for each switch:
campaign progress, pledges (active, missed, paused, cancelled) and sponsor perks due or fulfilled, plus
the `finance-donations` money area; none of them shows a donor's name, contact or PAN. See
[donations and sponsors](payment-billing.md#donations-and-sponsors).

## Mobile apps

### mobile

[Read the mobile module reference](MODULES-PLATFORM.md#mobile).
Configure branded app registrations, identity, associations and readiness with the
[mobile integration operator guide](mobile-integration.md). A native staff grant is a step-up on
a person holding a staff role in its fixed tenant, with MFA and attestation. Phone/social/OIDC
native login is member-only; platform grants are forbidden. Push uses envelope-owned device
children independently of inbox creation. Delivery policy admits source-tied account-only
owners, while native selection/new registration still require local membership. Logout-all
is account-wide; self-deletion/restore are member-only. Core messaging consent is independent
of this module; SMS/WhatsApp each have their own opt-in key.

## Backup

### backup

**Retired** in P1b: not a module any more; per-space backup and restore are a platform duty with no
switch. [What changed](MODULES-PLATFORM.md#backup-retired).

## Connected devices

### devices

[Read the devices module reference](MODULES-PLATFORM.md#devices).


## Shop

### shop

New in 1.0.0. **Off by default.** Each makerspace may run its own shop:
its own catalogue, stock, prices, receipts and finance records; nothing is shared between spaces and the
superadmin sees every space's shop. It sells consumables and kits (stock goes down on sale), merch with
sizes and variants, online from a public shop page for pickup, and at the front desk. The shop is its own
top-level module, an exception to the rule that new areas are capabilities under an existing module.

- **What it adds:** the staff **Shop** tab (catalogue, stock, orders, the front-desk POS, cash-up, shop
  reports and settings), the public page `/m/<slug>/shop` with `shop.online`, "My shop orders" in the
  member area, a `shop` section for Pages, and the built-in **Shop Manager** role (`manage_shop`,
  `sell_shop`, `view_shop`). Every sale is one `Payment` (subject `shop_order`, finance domain
  `shop`), so it is in the ledger, the income-versus-spending report and the shop reports.
- **Without it:** no shop route answers (404 `shop_closed`), no shop job runs and nothing is shown. Rows
  are kept; turning it back on restores everything.
- **Its switches** (every shop feature is optional): `shop.online` (public page and online
  orders), `shop.guest_checkout` (name, email and an emailed code), `shop.holds` (15 minutes online,
  48 hours for pay-at-desk; default on), `shop.member_prices` (the space's member discounts, members-only
  items), `shop.tax` (a tax rate and HSN code per product, prices tax-inclusive; needs `billing.tax`),
  `shop.returns` (returns window, restock or write-off, a refund case), `shop.cash_up` (cash sessions with
  float, counted cash and variance; the two-person check applies to the cash-up), `shop.event_pickup`
  (collect at one of the space's events; needs `events`), `shop.order_limits` (a per-order limit),
  `shop.public_stock` (In stock / Low / Sold out, exact counts per product opt-in; default on),
  `shop.receipts` (receipt screen at 80 mm and A4 and by email; default on), `shop.reorder` (a To-Buy draft
  with `inventory.tobuy`, else a staff notice), `shop.bundles` (kits take their parts' stock),
  `shop.consumable_link` (a product draws on an inventory consumable). Money: `charges.shop`
  (parented to `shop` like every `charges.<domain>` key, default on, and turned back on whenever the
  shop is installed: every sale is recorded; off, the shop shows no prices and sells nothing) and `payments.shop` (the online card/UPI rail; needs the
  `payments` module; without it online orders are paid at the desk).
- **Purge:** a superadmin purge of the module removes the shop's catalogue, stock history and cash
  sessions; orders that carry a charge keep their `Payment` and documents, which are core ledger.

## Features: the level below a module

A feature is narrower than a whole module. The **Space Manager** switches it in the console, as does
the module's manager while holding that module's settings grant. A feature is inert while
its parent module is off.

| Feature | Inside | Default | What it does | Without it |
|---|---|:--:|---|---|
| `billing.documents` | standalone core ledger (mail needs `email`) | ● | Issue numbered [receipt and credit-note PDFs](payment-documents.md), with issuer settings and accounting account mappings | New collections have no document; existing documents stay readable and documented charges still receive refund/correction documents |
| `ui.delight` | standalone (deployment flag `UI_DELIGHT_ENABLED`) | ● | Artwork, gentle motion and celebration moments across the app; reduced-motion preferences always apply | Plain screens with no decorative motion or artwork |
| `ui.easter_eggs` | standalone (deployment flag `UI_EASTER_EGGS_ENABLED`) | ● | Hidden playful moments; never on scanner, kiosk, check-in or payment screens | No easter eggs |
| `billing.reminders` | `notifications` (needs `email`) | | Email the payer about due and overdue charges using [core billing policy](payment-billing.md), including cash-only charges | No automatic payment reminders; debt and receipts stay visible |
| `charges.enabled` | — | ● | Master switch for recording money owed. With each `charges.<domain>` key it decides that area's money mode ([money modes](payment-billing.md#money-modes-free-offline-online)): free, paid offline, or paid online with the `payments` rail; each area is decided on its own, so a space can lend for free while charging for machines | The space charges for nothing: no debt is recorded in any area, no price shows anywhere, and every flow completes with no payment step |
| `billing.tax` | standalone core ledger | | Single named tax or India GST (CGST/SGST/IGST, GSTIN check, place of supply, composition, exempt, LUT exports) frozen onto each new charge; tax invoices and credit notes numbered per financial year; GSTR-1 (JSON), GSTR-3B, tax summary and documents register reports ([payment billing](payment-billing.md#tax-and-gst)) | Every charge and document is exactly as it was before tax support: no tax, the single receipt series; settings and issued tax documents are kept |
| `billing.maker_checker` | standalone core ledger | | A second person with `record_payment` confirms every offline settlement (offline income only) | One person records a cash/UPI/bank receipt and the charge is paid at once; an awaiting queue still drains |
| `billing.offline_claims` | standalone core ledger | | UPI QR for the exact amount and the payer's "I've paid" claim (UTR, once per reference) that staff confirm or reject | No QR and no claim form; existing claims stay readable |
| `billing.pay_links` | standalone core ledger | | Signed, expiring link that pays one account-less charge staff raised | No links; old links answer 404, the charges stay |
| `billing.disputes` | standalone core ledger | ● | Disputes list and staff notice for Stripe/Razorpay chargebacks (record only) | Disputes are still recorded, never shown |
| `billing.capture_flags` | standalone core ledger | ● | Late, duplicate and mismatched online captures are flagged and their receipt held for a staff decision | Original behaviour: receipt on capture, audit-only late notices |
| `finance.ledger` | standalone core ledger | ● | Finance ledger screens and reports: income vs spending by month, area and machine type, expenses with receipts, opening balances, receipts-and-payments and subscription income per FY, per-event money, and the accounting journal CSV export for a date range (view_finance only, audited, account codes from the billing settings) ([finance ledger](payment-billing.md#finance-ledger)) | Screens and reports hidden; spending and receipts are still recorded |
| `charges.pricing` | standalone core ledger | ● | Price lists ([pricing](payment-billing.md#pricing-paid-and-free-everywhere)): free or paid per area with rates, caps, grace and billing increments; per-item prices (Inherit / Free / Custom); loan rental (per loan and per day, charged at checkout or at return), staff-set damage and lost charges; machine time AND material; hourly rooms; the member price preview. With nothing configured every new component is free | Only the original price fields apply (deposit, late fee, room/event/plan prices, the machine-type price); the pricing screens and APIs are gone; rate cards and item prices are kept |
| `charges.discounts` | standalone core ledger (needs `charges.pricing`) | | Automatic member discounts for all members, a plan's members or one member; the single best one applies, then an event promo code | Everyone pays the list price; rules are kept |
| `charges.price_drop_refunds` | standalone core ledger | | When staff LOWER a price after people paid, the save previews the affected paid, not-yet-used items (upcoming bookings, tickets for events not yet held, prepaid machine jobs not yet started, membership terms not yet started) with the difference, and opens one refund case per item for the Space Manager or a finance admin (view_finance + record_payment) to approve ([price-drop refunds](payment-billing.md#price-drop-refunds)). Nothing refunds automatically; a price rise never charges more | No preview and no cases; a sold ticket's price stays frozen; cases already opened stay in the refund queue. The prepaid-job cases (cancelled before it starts, cheaper than its quote) do not depend on this switch |
| `inventory.consumables` | — (Inventory) | | Take-and-go items (screws, glue) logged as used, never lent; one staff list of item, machine and pool consumables; an automatic To-Buy draft at the reorder point | No consumable flag or list; flagged items stay unlendable |
| `inventory.vendors` | — (Inventory) | | Saved suppliers for To-Buy purchases and warranties | Supplier stays free text; vendors kept |
| `inventory.expected_back` | `public_inventory` | | Opted-in items show the earliest date a borrowed-out unit is due back (date only) | No date shown |
| `loans.reservations` | `request_workflow` | | Members choose when they will collect, up to N days ahead | No pickup time on requests |
| `loans.pickup_windows` | `request_workflow` | | An accepted request not collected in time expires and its items are free again | Accepted requests wait until handed over or cancelled |
| `loans.waitlist` | `request_workflow` (needs `notifications`) | | Queue for an item that is out; the next unit is held for the first in line for a set time | No waitlist; places kept |
| `loans.withdrawals` | `request_workflow` | | Members withdraw their own pending or accepted request | Only staff cancel requests |
| `machines.job_requests` | `machine_service` | ● | One "Request a job" form for every machine type that takes jobs, with files, the queue, ETA, quotes and pickup codes | No member submits a job; staff keep every job |
| `machines.job_quotes` | `machine_service` (needs `machines.job_requests`) | ● | Staff send a quote the member approves before the job queues, per machine type | No type asks for a quote |
| `machines.batch_start` | `machine_service` (needs `machines.job_requests`) | | Start several queued jobs on one machine run; time and material split across them | One job per machine run |
| `machines.pay_before_pickup` | `machine_service` (needs `machines.job_requests`) | | A finished job is handed over only once its charge is settled | Pickup never waits on payment |
| `machines.time_booking` | `machines` (needs `bookings`) | | Book a machine's time through bookings; types that require a booking can then only be used by the booker, and nobody starts a job while someone else holds it | Nothing is enforced; machine resources are kept |
| `machines.sessions` | `machines` | | Metered machine sessions: a checked-in member with machine access scans the machine's QR, sees the rate, starts and stops; staff start, stop, correct and confirm; integrated machines report their own. Forgotten sessions stop at the type's maximum length, check-out or closing (flagged for a staff check). Bills the type's hourly rate, frozen at start, only while `charges.machines` is on. A purge deletes sessions and their corrections; charges and usage entries stay | Every session route answers 404 and no sweep runs; the manual-hours usage log is unchanged; sessions are kept |
| `machines.induction_events` | `machines` (needs `events`) | | **Retired in 1.0.0: always off, and hidden from settings.** [Machine access](how-to/machine-access.md) replaced it. It used to mark an event as an induction for one or more machine certifications. After the event, staff who may grant that certification see who checked in and grant it to the people they pick in one action: one audited grant each, naming the event as its source, never automatic. Guest-pass holders (no membership) get a separate guest certification the guest machine mode reads through `holds_certification`. A purge deletes the induction links and guest certifications; member certifications stay | No induction marking or attendee grant route; certifications are granted one member at a time as before; links and guest certifications are kept |
| `machines.supervised_sessions` | `machines` | | An instructor (a staff operator of the machine, or a member with access to it) opens a supervised session on one machine, optionally for an event, and adds supervisees. A supervisee may use the machine only while the session is open (`may_use_supervised`), each use is recorded under the instructor, and the machine is exclusive: no member session starts while it is open, and the maintenance lockout still applies. A purge deletes supervised sessions, supervisees and uses | Every supervised-session route answers 404 and no one can use a machine under supervision; sessions already recorded are kept |
| `safety.tagout` | `machines` | | Lockout/tag-out: an operator tags a machine out with a reason, members see a locked-out banner on it, and it takes no new booking, session, job or supervised session until a machine manager signs it off with a written note. The history is the machine's downtime ledger (kind `tagout`) and the audit log. A purge deletes the space's tag-out periods | Every tag-out route answers 404 and an open tag-out no longer blocks use; the rows are kept |
| `safety.incidents` | none (served by the maintenance app) | | A space-level register of safety incidents and near misses: who, what, where (machine, room, event), severity, status and follow-up actions, with optional links to a loan, booking, event, guest pass or repair. Members report and see their own reports; staff triage. The Space Manager reads all; an area manager reads only the incidents of their own area (the audit-area rule). Other modules record into it through `record_incident` (for example a guest's incident on the sponsor's record). A purge deletes incidents and their actions | The register has no surface: reporting and triage answer 404 and `record_incident` writes nothing; incidents already recorded are kept |
| `loans.fee_waivers` | `request_workflow` | ● | Staff waive a loan's rental, late, damage or lost fees with a recorded reason; a fee already paid opens a refund case for approval; the deposit is never waived | No waive tool; waivers already written keep their loans free |
| `charges.machines` | `machines` | ● | Record a charge when a priced machine job completes or a metered session stops; quotes and prepay apply only while it is on | Machine use is free: no quote is sent, no job waits on a payment, sessions do not bill, and no machine price shows |
| `machines.integrations` | `machines` (needs `devices`, `machine_service`) | | **The server side and the staff screens are here; the program on the device, vendor adapters and firmware are not.** An enrolled printer device bound to a machine whose type has an enabled printer-agent binding may pull its approved jobs, report start/completion/failure through the machine-service workflow (failures held for staff) and send a bounded status snapshot. Staff console Device adapters screen (1.0.0) and `/control/`; each capability below has its own switch, all off by default | Every integration route answers 404; bindings and snapshots are kept |
| `machines.integrations.access` | `machines` (needs `devices`, `machine_service`, `machines.integrations`) |  | A device adapter decides who may use a machine or open a door: card, NFC or PIN in, allow or deny out, through the existing session and machine-access rules | The adapter access call answers 404; doors and machines fall back to staff control |
| `machines.integrations.usage_billing` | `machines` (needs `devices`, `machine_service`, `machines.integrations`) |  | A device adapter records what a machine measured (active and idle minutes, outcome) as immutable usage records | No new adapter usage records; existing records stay |
| `machines.integrations.video` | `machines` (needs `devices`, `machine_service`, `machines.integrations`) |  | Staff open a short, audited camera watch on a machine through its adapter; nothing is recorded unless recording is on | No camera watch; watch history stays |
| `machines.integrations.kiosk` | `machines` (needs `devices`, `machine_service`, `machines.integrations`) |  | A kiosk device signs a member in (card, NFC or PIN) and runs self-checkout and return under the normal self-checkout rules (photo evidence, eligible tools, audit) | The adapter kiosk refuses; the web kiosk and staff handover are unaffected |
| `machines.integrations.recording` | `machines` (needs `devices`, `machine_service`, `machines.integrations.video`) |  | A camera watch can be recorded when staff ask; recordings are deleted after a week and each one is audited | Watches cannot be recorded; existing recordings keep their retention |
| `machines.integrations.audio` | `machines` (needs `devices`, `machine_service`, `machines.integrations`) |  | Staff listen (receive-only) to a device audio track while a camera watch is open | Watches carry no audio |
| `machines.integrations.talk` | `machines` (needs `devices`, `machine_service`, `machines.integrations`) |  | Staff speak to a device (for example a door intercom) with push-to-talk; every press is audited | No push-to-talk |
| `machines.integrations.audio_recording` | `machines` (needs `devices`, `machine_service`, `machines.integrations.audio`) |  | A watch's audio is recorded once staff acknowledge the audio notice; audio is deleted after three days | Audio is never recorded; existing audio keeps its retention |
| `machines.integrations.artifacts` | `machines` (needs `devices`, `machine_service`, `machines.integrations`) |  | A device uploads timelapses, job thumbnails and failure snapshots, kept privately with a retention window | Uploads are refused; stored artifacts keep their retention |
| `machines.integrations.detections` | `machines` (needs `devices`, `machine_service`, `machines.integrations`) |  | A device reports detections (failure, smoke, fire, person) that notify staff and the job owner | Detection reports are refused and nobody is notified |
| `machines.integrations.telemetry_history` | `machines` (needs `devices`, `machine_service`, `machines.integrations`) |  | Temperatures, power and sensor readings are kept as charts, thinned out over time | Only the latest status is kept; stored history stays readable to staff until its retention ends |
| `machines.integrations.diagnostics` | `machines` (needs `devices`, `machine_service`, `machines.integrations`) |  | Adapter health and firmware, and a staff request for a log bundle | No diagnostics screen or log-bundle requests |
| `machines.integrations.offline_cache` | `machines` (needs `devices`, `machine_service`, `machines.integrations`) |  | A door or machine decides access while offline from a short-lived signed list of card digests | No offline list is issued; an offline device refuses access |
| `charges.bookings` | `bookings` | ● | Record a charge when a paid booking is confirmed | Bookings are free and show no price |
| `charges.events` | `events` | ● | Record a charge when a registration, ticket or add-on order, venue fee, entry fee, paid team or deposit is raised | Events are free: orders settle at a total of 0, venue fees resolve Free, no price shows |
| `charges.membership` | `membership` | ● | Record joining fees, dues and renewal charges | Joining activates free whatever the payment timing, dues are not recorded, no plan price shows |
| `membership.auto_renew` | `membership` | | Open the next term after renewal settlement, with plan timing/retries/grace | Manual renewal terms remain available |
| `membership.lifecycle_mail` | `membership` | | Send renewal lifecycle mail to the member | No automated lifecycle mail |
| `membership.self_service` | `membership` | | Edit own contact fields, revoke sessions and cancel/leave | Staff manage membership changes |
| `membership.self_export` | `membership` | | Request a private personal ZIP/JSON export | No member export surface |
| `membership.plan_rules` | `membership` | | Financial-year, fixed-end and lifetime plans; separate renewal price; per-plan joining fee, rejoin rule, payment timing, join mode and form; late-renewal rule | Plans are rolling; plans already using these rules keep them, and changing them is refused |
| `membership.public_plans` | `membership` | | Plan cards and per-plan pages on the public site and page builder; applicants choose a listed plan | Join uses the default plan; listing fields kept |
| `membership.renewal_desk` | `membership` | | Renewal worklist, manual reminders (once per member per day) and extending a membership with a reason | Renewals run as configured; no desk |
| `membership.import` | `membership` | | CSV/Excel member import into pending memberships with emailed invitations, or record-only rows | No import; pending rows and invitations kept |
| `membership.import_sheets` | `membership` (needs `membership.import`) | | Member import from a Google Sheet shared as “anyone with the link can view”: the server fetches its CSV export once per preview/apply (read-only, no Google account, nothing kept) and runs the same preview, de-dup and invitations as a file | Upload only; a sheet request answers 404 |
| `membership.admission_tools` | `membership` | | Multi-use invite links (limit, expiry, revoke) and bulk approve/reject | One request at a time; links stop working and are kept |
| `membership.member_numbers` | `membership` | | Show the fixed member number and set its printed pattern | Numbers are still assigned, never shown |
| `membership.records` | `membership` | | State code, GSTIN and staff-only notes on the member record | Record fields hidden; kept |
| `membership.titles` | `membership` | | Display-only member titles; one primary title prints on the card | No titles shown; kept |
| `membership.consent` | `membership` | | Consent ledger: purposes, notice version, give and withdraw | No consent screens; the ledger is kept |
| `membership.erasure` | `membership` | | A member asks this space to anonymise their membership data; staff approve or reject | No erasure requests; existing ones kept |
| `membership.history` | `membership` | | The membership history timeline in words for staff and the member | No timeline; the term history is still written |
| `membership.register_tools` | `membership` | | Register filters by standing and the member-register CSV export (needs `reports`) | Plain roster only |
| `membership.insights` | `membership` | | Renewal, collection, bridge, breakdown, expiry-calendar, win-back and funnel reports (needs `reports`) | Those reports refuse |
| `membership.monthly_summary` | `membership` | | Monthly staff summary email as a scheduled-report preset, opt-out per person (needs `reports`) | The schedule is skipped while off; kept |
| `charges.loans` | `request_workflow` | ● | Record loan deposits, rental, late, damage and lost charges (amounts are set in Settings › Pricing › Inventory, or the payment settings) | Lateness is recorded but never charged |
| `charges.shop` | `shop` | ● | Record every shop sale as a charge in the finance ledger, whether or not online payment is configured | New online orders and till sales refuse with 409 charges_off; public prices and the basket are hidden |
| `loans.enabled` | `staff_admin` | ● | The Inventory area switch (label "Inventory"): public catalogue, borrowing, self-checkout, kiosk, staff inventory, requests, ledger, stocktake, transfers, containers and QR-tool screens, inventory reports, tiles and notifications; disabling preserves core data | Every inventory surface is hidden and its API routes answer the typed module-off 404; machine consumables, events and bookings keep working without their equipment pickers |
| `shop.holds` | `shop` | ● | Stock is kept aside for 15 minutes while a buyer pays online and for 48 hours for a pay-at-desk order | Stock is not held; two buyers can race for the last item |
| `shop.public_stock` | `shop` (needs `shop.online`) | ● | The public shop page shows In stock, Low and Sold out labels, with exact counts only for products that opt in | The public page shows no stock labels |
| `shop.receipts` | `shop` | ● | The receipt or tax invoice on screen, by email and printable at 80 mm and A4 | No receipt is produced; the sale and its charge are still recorded |
| `staff.invitations` | standalone | ● | Invite staff with a single-use email link | Staff cannot be invited by link; existing staff are unaffected |
| `payments.enabled` | `payments` | ● | Master switch for all online payments | Every `payments.<area>` switch below is inert |
| `payments.machines` | `machines` | | Card rail for machine-job charges | Charges are still recorded and settled offline |
| `payments.bookings` | `bookings` | | Card rail for booking charges | Charges are still recorded and settled offline |
| `payments.events` | `events` | | Card rail for event charges | Charges are still recorded and settled offline |
| `payments.membership` | `membership` | | Card rail for dues | Dues are still recorded and settled offline |
| `payments.loans` | `payments` | | Card rail for loan deposits and late fees | Loan charges are still recorded and settled offline |
| `payments.shop` | `shop` | | Card and UPI payment online for shop orders (needs the `payments` module) | Online orders are paid at the desk; ledger recording and historical orders continue |
| `mobile.push` | `mobile` | ● | Native push notifications | Apps rely on in-app/inbox notifications |
| `mobile.watch_actions` | `mobile` | ● | Open, Mark seen (and Snooze with inbox snooze) buttons on phone and watch notifications; never money, evidence, approval or handover actions | Pushes still arrive, without buttons |
| `events.short_links` | `events` | | Short `/e/<code>` links with a daily visit count | Only the long event address; existing codes are kept and 404 |
| `events.online_delivery` | `events` | | Online/hybrid events and the confirmed-only join link | Every event reads as in person; join links are kept, never shown |
| `events.broadcast_templates` | `events` | `events.broadcasts` feature | 13 starter templates and the accent-band, photo-header and letter designs | Blank composer with the classic, bold and minimal designs; saved campaigns keep rendering |
| `events.approval_digest` | `events` | `notifications` | One 30-minute summary per organiser while approvals wait | No digest; approvals still show in the console |
| `events.anonymous_feedback` | `events` | ● | A feedback form may keep answers unlinked to people (certificates off) | Feedback is identified; a form already promised anonymous accepts nothing |
| `events.submission_integrity` | `events` | `events.hackathons` feature | Information chip when a repository has commits from before kickoff | No GitHub checks; existing flags kept |
| `events.mentor_chat_alerts` | `events` | `events.mentoring` feature | New help requests posted to chosen team chat rooms while mentors are on shift | Personal mentor notices only; room choices kept |
| `events.organization_sender` | `events` | `email` | Co-host organisation display name and Reply-To on event email | The space's own sender name; organisation settings kept |
| `notifications.inbox_snooze` | `notifications` | | Snooze and archive inbox messages | Every message shows; snooze and archive states kept |
| `notifications.web_push` | `notifications` | | Opt-in browser notifications (needs deployment VAPID keys) | No browser notifications; subscriptions kept |
| `notifications.escalation` | `notifications` | | One re-ping when an urgent staff notice is unseen for 30 minutes | No re-ping |
| `notifications.member_inbox` | `notifications` | | Personal lifecycle messages and read state for members (**Notices**, and **Announcements** with `membership.broadcasts`) | Inbox sections hidden and inbox routes answer 404 `feature_disabled`; personal in-app delivery stops; rows and read state kept |
| `notifications.member_preferences` | `notifications` | | Members mute optional families per personal channel and use one-click unsubscribe; safety mail stays on | **Preferences** hidden and its routes answer 404; stored opt-outs still apply |
| `notifications.notice_board` | `notifications` |  | Staff post dated notices for members or everyone (title, text, optional link, pin, start and end dates); members see them in their member area and dismiss them for themselves, notices for everyone also show on the public page, and a newly pinned notice is announced to members through the member broadcast channel | The board, its public read and the member list disappear; notices and dismissals are kept |
| `notifications.quiet_hours` | `notifications` | | Defer non-urgent deliveries to the end of the space's quiet hours, in its time zone | No new deferrals; already scheduled deliveries still wait; the policy is kept |
| `notifications.digests` | `notifications` | | A daily digest option that batches a member's optional emails into one summary | Digest option hidden and new batching stops; opt-ins kept |
| `public_site.closed_notice` | standalone | | A Space Manager "closed for now" banner with an optional reopening date on the public page | No banner; the text is kept |
| `bookings.api_read` | `bookings` | | Minimal resource/reservation reads for operator-granted, tenant-bound HMAC server clients; arrivals need a separate scope | Integration reads refuse; booking and audit history stays |
| `bookings.passes` | `bookings` (needs `bookings.confirmations`) | | Answer-free pass designer, owner downloads and staff printing after active arrival | Pass routes refuse; stored layouts retained |
| `bookings.analytics` | `bookings` (needs `reports`) | | Resource calendar reservation occupancy with resource management AND tenant audit authority | Resource analytics refuses; existing tenant-wide utilisation is unchanged |
| `bookings.utilization_pdf` | `bookings` (needs `reports`, `bookings.analytics`) | | Audited resource PDF for a complete tenant-local period, requiring full tenant booking management AND audit | Resource PDF refuses; stored booking history stays |
| `bookings.exports` | `bookings` (needs `reports`) | | Tenant-local reservation contacts and custom-answer previews/CSV/XLSX, requiring resource management AND audit | New detail exports refuse; booking history stays |
| `events.organization_audience` | `events` | | Live organizer/venue-owner membership audience; no membership or account-registration prerequisite | Configuration and new admission refuse; existing owned tickets remain |
| `events.hackathons` | `events` | | Off-default programme applications, RSVP, teams and submissions; event config also required | Programme actions refuse; history retained |
| `events.mentoring` | `events` | | Off-default Mentor Desk: mentor assignments, the help queue and office hours. A hackathon's teams ask as teams; on any other event a confirmed attendee drops in on their own | Mentor surfaces refuse; retained work/history remain |
| `events.mentor_rounds` | `events` | `events.mentoring` and `events.hackathons` features | Off-default leased mentor check-in rounds (they visit teams) | Round actions refuse; history retained |
| `events.volunteering` | `events` | | Off-default ordinary-event/hackathon postings/shifts/verified hours | Volunteer actions refuse; retained hours/history remain |
| `events.project_gallery` | `events` | `events.hackathons` feature | Off-default frozen public project selections with live consent | Public gallery/bytes refuse; private snapshots retained |
| `events.pairwise_judging` | `events` | `events.hackathons` feature | Off-default third judging mode: judges say which of two projects was better (CrowdBT ranking, at least three comparisons per project) | Pairwise routes 404, new pairwise rounds and their open/close/finalize refuse with 403; rounds, comparisons and cursors are kept and resume when switched back on |
| `events.certificate_designer` | `events` | | Immutable private certificate designs and server previews | Editing/previews refuse; existing issuance snapshots retained |
| `bookings.broadcasts` | `bookings` | `notifications`, `email` | Email upcoming resource bookers with live consent and booking checks | Compose, queue and delivery refuse; history retained |
| `events.website` | `events` | | Curated released pages with private assets and programmes | Enhanced routes and images disappear; core event details remain |
| `events.embed` | `events` | `events.website` feature | Exact-origin backend HTML cards | Embed route refuses |
| `events.broadcasts` | `events` | `notifications`, `email` | Email campaigns plus selected personal-channel notices, with live sender/recipient checks | Compose, queue and delivery refuse; history retained |
| `reports.event_pdf` | `reports` | `events` | Post-event PDF from the report registry | PDF refuses; event analytics/history retained |
| `reports.event_exports` | `reports` | `events` | Tenant-local registration/feedback previews and CSV/XLSX | Detail exports refuse; event history retained |
| `events.account_registration` | `events` | | Authenticated accounts can register for account-audience events | Events keep their members-only default |
| `events.invites` | `events` | | Invite-only registration with expiring, limited-use codes | Invite audience and invite administration are refused |
| `events.ticket_types` | `events` | | Public/member prices, sales windows and capacity per type | Flat event price applies |
| `events.promo_codes` | `events` + `events.ticket_types` | | Limited-use, expiring percentage or fixed-amount discounts | Promo redemption is refused |
| `events.offline_checkin` | `events` | | Expiring on-device roster plus event-scoped PIN check-in stations | Check-in needs a live connection and an authenticated staff actor |
| `machines.certification_reminders` | `machines` | | **Retired in 1.0.0: always off, and hidden from settings.** It used to remind members and staff before a certification expired. Notices about [machine access](how-to/machine-access.md) replaced it. | Nothing changes: these reminders no longer exist |
| `machines.certifications` | `machines` | | **Retired in 1.0.0: always off, and hidden from settings.** [Machine access](how-to/machine-access.md) replaced it. It used to mean: members need an unexpired certification per machine type to book a linked space or request work; overrides need machine-type authority and are audited | Training is tracked out of band; nothing gates a request or booking |
| `notifications.delegated_recipients` | `machines` (needs `notifications`, `machines.maintenance`) | | Machine-scoped maintainers manage maintenance alert recipients for their own machines | Only makerspace-level staff manage recipients |
| `maintenance.reminders` | `machines` (needs `notifications`, `machines.maintenance`) | | Notify scoped maintainers before and after maintenance is due | No maintenance reminders |
| `maintenance.meters` | `machines` (needs `machines.maintenance`) | | Usage-based schedules (hours, job counts) | Calendar schedules only |
| `maintenance.calendar_feed` | `machines` (needs `machines.maintenance`) | | Personal iCal feed of scoped maintenance | No feed |
| `inventory.maintenance_reminders` | — (needs `notifications`, `inventory.maintenance`) | ● | Due-soon and overdue notices for item and unit maintenance to the Inventory Manager | No item maintenance reminders; schedules stay |
| `bookings.room_maintenance_reminders` | `bookings` (needs `notifications`, `bookings.room_maintenance`) | ● | Due-soon and overdue notices for room maintenance to the Booking Manager | No room maintenance reminders; schedules stay |
| `inventory.self_checkout` | — | ● | Member self-checkout and staff direct handouts | Every handover goes through a staff-issued request |
| `inventory.contact_self_checkout` | — + `inventory.self_checkout` | | Without Member accounts, borrowers check tools out with name, phone and an emailed code; evidence rules unchanged | Account-less checkout is refused; account-less returns always stay open |
| `presence.geofence` | — | ● | Required location check for self check-in | Self check-in refuses when disabled/unconfigured; authorized staff check-in remains available. Coordinates are not stored |
| `inventory.kiosk` | — | | Scanner and handover Stations at `/m/<slug>/kiosk/<station>`: a Station PIN opens the channel, and a signed-in staff operator lease attributes every online handover to a real person | No Station sessions, operator leases, work packages or kiosk commands; the public desk at `/kiosk/<slug>` is unaffected |
| `membership.id_programmes` | `membership` | | Organisation ID programmes hosted by this space: a join page, CSV import, approvals, numbered cards (`PREFIX-YYYY-0001`), a card design and the public check page | Programme pages and routes answer 404; programmes, cards and designs are kept |
| `membership.id_programmes_import_sheets` | `membership` (needs `membership.id_programmes`) | | ID-programme import from a public Google Sheet link, fetched once per preview/commit and parsed exactly like a CSV; covers event and programme member IDs | CSV only; a sheet request answers 404 |
| `membership.wallet_passes` | `membership` | | Apple and Google Wallet passes (setup and offline verification: [wallet-passes.md](wallet-passes.md)) for member and programme cards, updated when the card changes, and (with `membership.guest_passes`) static expiring passes for guest passes; the Space Manager can save the space's own signing credentials, otherwise the platform's are used, and with neither the buttons stay hidden. Credentials are encrypted, write-only and never exported or moved with a space. Changing the Apple Pass Type ID makes passes already in wallets unverifiable: the save response carries `reissue_needed: true` and holders re-add them from My passes | No wallet buttons; issued passes stop updating; saved credentials are kept |
| `membership.guest_passes` | `membership` | | Guest passes: a dated permit held by an existing account, issued by a member sponsor (present on site, with tenure, within a guest limit), by staff, or for an event. A pass is never a membership: not on the roster, not counted as a member, no member card. What a pass unlocks (on-site check-in, borrowing, machine use) is a per-space setting; a waiver is required before a non-member is on site by default | No new passes; live passes stop unlocking anything; recorded passes, loans and charges keep their normal return and settlement paths |
| `membership.day_passes` | `membership` (needs `membership.guest_passes`) | | A one-day pass a guest buys or staff sell at the desk; the price is recorded as money owed under `charges.membership` (never depends on the payments rail) and is payable online only when online payments are on; staff may waive it; a paid day pass gives no joining credit | No day-pass sale or purchase; sold passes stay |
| `events.guest_passes` | `events` (needs `membership.guest_passes`) | | Non-member registrants receive an event pass (event start minus one hour to event end plus the return buffer) when they check in | No event passes are issued; issued passes keep their own validity |
| `membership.minors` | `membership` | | Record people under the age of majority (a birth date or an 'under age' declaration; the date and the guardian's contact are encrypted when scoped PII encryption is on) and require a guardian's e-signed consent, versioned like a waiver, before membership, event registration, a guest pass, on-site check-in, borrowing or machine use as the space's minors settings decide (admitted or not, minimum age, guardian present at check-in, may borrow, may use machines). Refusals carry a code such as `guardian_consent_required`. Door access is not involved. A purge deletes minor records, consents and consent texts; accounts stay | No minors surface and no minor check anywhere; records already kept stay |
| `membership.volunteer_credit` | `membership` | | Members log volunteer hours, staff approve them (event shift hours can be offered with `events.volunteering`), and approved hours convert into a credit: a discount amount or free days applied to the next membership term charge as a recorded, audited reduction of that charge, never a silent price change. Works with `charges.membership` and without the payments rail. A purge deletes hours and credits; the charges stay | No volunteer routes; no credit is applied to any charge; hours and credits already recorded stay |
| `membership.join_funnel` | `membership` | | The 'Join' call to action pre-filled from an event ticket or a guest pass, an opt-in follow-up notice after an event to attendees who are not members, and the `join-funnel` report (attendees, guests, joined) | No pre-fill route, no follow-up notice and no funnel report |
| `bookings.organization_bookings` | `bookings` | | Staff book a space for an organization's partner event: made for the organization's contact member (no organization ledger exists), recorded against the organization, and drawing none of the contact's plan hours. Staff may give the organization an hours bank per space (an allowance that optionally resets monthly or yearly, plus grants and adjustments); its bookings use those hours first and only the remainder is charged, cancelling returns them, and organization admins can read the balance and ledger. The organization shows on the booking, the reservation export and the calendar. A purge deletes the organization links and hours banks; the bookings stay | No organization booking route; links already recorded stay |
| `events.id_cards` | `events` | | An ID card for every confirmed registrant, designed and published by the event's organisers (no approval by default), valid until the day after the event; the door scan identifies the card | No event cards; issued cards and designs are kept |
| `events.ticket_designs` | `events` | | Design tickets per event and ticket type; one check-in QR; the PDF can go with the confirmation email | Tickets use no custom design |
| `events.wallet_passes` | `events` (needs `events.id_cards`) | | Wallet passes for event ID cards | No wallet buttons on event cards |
| `events.orders` | `events` (needs `events.ticket_types`) | | One order buys several tickets (tiers that open on sell-out or end, pay-what-you-want with a minimum, group tickets, hidden tickets behind access codes, per-order limits, a booking fee); one `Payment` per order; every seat becomes its attendee's own registration once they sign in and claim it | The order shop and order routes answer 404; single registration is unchanged; orders, seats and their money are kept |
| `events.seat_holds` | `events` (needs `events.orders`) | | A checkout holds its seats for 30 minutes and releases them on expiry or failure | Seats are taken only when payment lands; a paid order with no room left opens a staff-approved refund |
| `events.addons` | `events` (needs `events.orders`) | | Kit, lunch, T-shirts with sizes and session seats sold with tickets, with event-local stock (never hardware inventory) | Add-ons are hidden and refused; sold lines are kept |
| `events.series_passes` | `events` (needs `events.orders`) | | One pass for every future occurrence of a series; a cancelled occurrence opens the organiser's partial amount as a refund case | Pass routes answer 404; issued passes keep their registrations |
| `events.transfers` | `events` (needs `events.orders`) | | Attendees hand a ticket to another account (credential rotated, card re-issued) or change ticket type (pay the difference, or a refund case for it), when the organiser allows | Transfers and type changes are refused |
| `events.desk_collect` | `events` | | Check-in staff record a pending ticket payment at the desk (receipt) or open a pay-now checkout | Settlement stays in the payments console |
| `events.refund_override` | `events` | | An event's own refund policy, shown before payment; after the first sale it may only become more generous | The space's events refund policy applies |
| `finance.donations` | standalone core ledger | | Donations and sponsors master (550), OFF by default; the donation page, campaigns, gifts and receipts | Fundraising, giving, sponsor surfaces and jobs are off; rows and sponsor choices are kept |
| `finance.recurring_donations` | standalone core ledger (needs `finance.donations`) | | Pledges that raise one charge per month, quarter or year; the giver pays each like any charge, no card stored; missed periods are never back-charged | No new pledges and no period charges; pledges are kept |
| `finance.tax_exempt_receipts` | standalone core ledger (needs `finance.donations`) | | India 80G receipts with the space's registration number and validity; the donor's PAN is asked only for an 80G receipt and is always stored encrypted | No 80G option; frozen receipts are kept |
| `finance.sponsors` | standalone core ledger (effective only with `finance.donations`) | | Sponsors with tiers, perk checklists (who ticked, when), sponsorship charges and the opt-in sponsor wall (Pages section and event page) | Sponsor screens, wall and perk reminders are gone; rows are kept |
| `charges.donations` | standalone core ledger | ● | Record every gift, pledge period and sponsor payment as a charge (with `charges.enabled`) | The space takes no donation or sponsor money: gifts, pledges and sponsor charges are refused, pledge periods are skipped (never back-charged), the donate page says so; past gifts are kept |
| `payments.donations` | `payments` (needs `finance.donations`) | | Gifts and sponsor money can be paid online | Gifts are settled offline with a receipt |
| `bookings.calendar_feed` | `bookings` | ● | A member's private calendar link for their own bookings | The link answers 404; links are kept and work again when turned back on |
| `events.calendar_feed` | `events` | ● | A member's private calendar link for their own event registrations | The link answers 404; links are kept |
| `events.shifts_feed` | `events` | | A person's private calendar link for their approved volunteer and mentor shifts | No shift link |
| `calendar.combined_feed` | standalone | | One private link per person with their bookings, registrations and shifts in this space | No combined link |
| `events.public_feed` | `events` | | A public calendar of the space's listed, published events | No public calendar |
| `events.venue_fees` | `events` | | The space charges an outside organiser for hosting: flat and/or per hour from the space default, a room override or the event's own amount, charged once on publish | No venue fee is configured or charged; raised charges are kept |
| `events.applications` | `events` | | Applications for any one-off event: a form, review, offer, RSVP and waitlist, like hackathon admission without teams; paid places are charged after confirming | Application routes answer 404 on events without hackathons; applications are kept |
| `events.application_stages` | `events` (needs `events.applications`) | | Review stages: a panel per stage, at most ten criteria scored 1 to 5, blind review, 1 to 20 reviews per application, a seeded BALANCED or RANDOM assignment and an "advance" decision; an optional stage-advanced email per event | One review round per application; stages, panels and reviews are kept |
| `events.attendance_confirmation` | `events` | | Staff ask registered people "Are you still coming?" (nobody twice within 12 hours, staff of one unit ask their unit only, never automatic); replies show in the guest list, at the desk and in the export; per event, a No can free the place | No attendance emails or reply page; replies are kept |
| `events.crew` | `events` | | The event crew: a reviewed sign-up link (dietary needs can be filled from Saved details when the member asks), free crew places outside capacity, a catering count, an opt-in public crew section (per event, and as a Crew section on the event's page), and a crew chip (Mentor or the crew role) on event ID cards, tickets and badges; crew gain no staff access | No crew screens or sign-up; no chip; the page section renders nothing; crew rows and places are kept |
| `events.team_moderation` | `events` (needs `events.hackathons`) | ● | Team leaders hand the team to another member, remove a member, or leave and cancel their place; organisers rename a team, move a member to another open team (honouring the maximum size and any sealed cohort) and delete a team with a five-minute undo | Those routes answer 404; teams and rosters are kept |
| `events.crew_kinds` | `events` (needs `events.crew`) | ● | A crew kind (organiser, volunteer, mentor, judge) beside the free role; staff can also edit, reorder and hide crew; the kind shows on the roster, the public crew section and the crew chip | A kind cannot be set or filtered; the chip uses the role label; stored kinds are kept |
| `events.refund_cancels_tickets` | `events` (needs `events.orders`) | | Staff who approve a refund on an event ticket charge can also cancel the tickets it paid for: seats are freed, the waitlist moves and each attendee is told. The refund amount is exactly what staff approved | The approve call refuses `cancel_tickets` with `refund_cancel_tickets_unavailable`; refunds work as before |
| `events.staff_claims` | `events` (needs `event_reimbursements`) | | Staff file a travel expense claim for themselves or for a speaker or volunteer who has a live registration; it is funded from the event's pool like a crew claim and cannot exceed what the pool has left | Filing answers 404; filed claims and their awards are kept |
| `events.crew_claims` | `events` (needs `events.crew` and `event_reimbursements`) | | Crew members claim expenses through event reimbursements; money out goes through the expense ledger | Crew expense requests are refused |
| `events.checkin_lists` | `events` | | Swag, meal and workshop lists beside entry check-in, optionally only after entry or only for buyers of an add-on (counted by quantity); online only | No lists; scans are kept |
| `events.finalists` | `events` (needs `events.hackathons`) | | Advance the top N (ties kept) or hand-picked projects of a finalized round into a draft round, then publish them separately: a finalists block on the public results page, an optional finalists email and finalist certificates; results and prizes come from the final round | Finalist routes answer 404; advances and announcements are kept |
| `events.prize_payouts` | `events` (needs `events.hackathons`) | | A prize amount per winner and payouts recorded by hand by RECORD_PAYMENT holders or the Event Manager, each one an expense in the finance ledger; corrections are reversal rows. Never paid automatically | Payout routes answer 404; payouts and ledger rows are kept |
| `events.entry_fees` | `events` (needs `events.hackathons`) | | An entry fee per project; the project stays a draft until it is paid or waived; a disqualification can open a refund case (per event) | Nothing is charged or held; raised charges are kept |
| `events.paid_teams` | `events` (needs `events.hackathons`) | | One fixed price per team, charged once on the leader after the team is confirmed; the team is held until paid; a rejected team opens a refund case for the leader's payment | Nothing is charged or held; raised charges are kept |
| `events.prize_claims` | `events` (needs `events.prize_payouts`) | | Winning teams split a cash prize between members (the leader proposes, each member confirms, or staff record it); each winner gives where to be paid from the space's accepted payee templates and, when the space records prize tax, a PAN. Details are encrypted and only ever shown masked; finance reveals them to pay (audited). An optional claim window, after which staff may forfeit an unpaid prize. "My prizes" for members. Staff still record every payout by hand | Split, claim and My prizes routes answer 404; shares and claims are kept |
| `events.deposits` | `events` (needs `events.hackathons`) | | An optional refundable commitment deposit per hackathon, charged when a place is confirmed. After the event staff approve one settlement batch: people who came (and submitted, if the event requires it) get a refund case staff still approve; no-shows keep the charge | Nothing is charged; raised deposits and their cases are kept |
| `events.accepted_addons` | `events` | | On events that review registrations, people already confirmed can buy add-ons (a T-shirt, meals, a hardware kit) without buying another seat | Add-on-only orders are refused on approval events; placed orders are kept |
| `events.saved_views` | `events` | | Filtered staff lists of guests, teams, submissions, results and judging progress, with saved views and a CSV export of exactly the filtered rows | List and export routes answer 404; saved views are kept |
| `events.gallery_search` | `events` (needs `events.project_gallery`) | ● | Search, sort (newest, A to Z, award winners first) and an award-winners filter on the public gallery, with award badges once results are published | The plain gallery list; search parameters answer 404 |
| `events.peoples_choice` | `events` (needs `events.project_gallery`) | | An optional People's choice award per event, beside judging (never instead of it): signed-in members (or, per event, only checked-in attendees) vote once for a public gallery project and may change it until voting closes; never for their own team; staff see the count and who voted (never whose vote went where), void abusive ballots with a reason, and publish the result once; the award shows on the gallery, the results page and the event page, and a prize it carries is paid like any prize | People's choice routes answer 404 and the gallery shows no vote buttons; settings, ballots and published results are kept |
| `platform.help_centre` | — | ● | The [in-app help centre](#the-help-centre-platformhelp_centre): role-gated guide articles and a "Help" link beside each staff console screen | No Help links in the console; the space's `/help` routes answer "page not found". Nothing is stored, so nothing is lost |
| `presence.public_display` | `presence` |  | Pair TV or kiosk screens that rotate who is here now, the events calendar, machines now and an announcement; shows only what the public page shows a logged-out visitor | Paired screens get the same 404 as an unknown screen and show their pairing code; pairings are kept |
| `display.anthias_push` | `presence` | | Register Anthias players and keep each display screen's web asset in step on them (needs `presence.public_display` screens to send) | Players are not updated and the Anthias screen answers 404; player registrations are kept |
| `billing.fy_receipts` | standalone core ledger (needs `billing.documents`) |  | Number receipts per financial year (for example R26-27/0001) even when no tax is charged | Receipts use the single running series; numbers already issued never change |
| `billing.plan_sac` | standalone core ledger (needs `billing.tax`) |  | A membership plan carries its own SAC code for GST invoices instead of the space-wide one | Every plan uses the space-wide SAC code; plan codes are kept |
| `billing.collection_sheet` | standalone core ledger |  | Record up to 200 cash, UPI, bank or cheque payments in one sheet, each settled and confirmed like a single payment | No collection sheet; payments are recorded one at a time |
| `membership.ask_changes` | `membership` |  | Send a join request back with a note; the applicant edits their answers and resubmits once | Join requests are approved or declined only |
| `membership.join_order` | `membership` |  | Choose when the join form is asked: request first (a short profile-only request, then the form after staff accept it, with a due date and a reminder) or direct (the form and payment are done up front and the member activates automatically); a plan can override the space | Every join is form-first, as before; stored choices stay |
| `membership.auto_approval` | `membership` |  | Approve applications automatically when a list of conditions you choose all hold (verified email or phone, age range, smart group, payment, invite link, unit); anything unmet waits for staff, and each check is audited | Every application waits for staff; the stored conditions are kept |
| `membership.hold_requests` | `membership` |  | Staff park a pending application on hold with a note and an optional expiry; a held application does not expire | No new holds; an application already on hold can still be resumed, declined or cancelled |
| `membership.join_photo` | `membership` |  | Plans can ask applicants for a member-card photo (off, optional or required) | The join form asks for no photo; stored photos stay |
| `membership.join_contact_fields` | `membership` |  | Plans can show a phone number and a state (used for GST place of supply) on the join form | The join form asks for neither; stored answers stay |
| `membership.freeze` | `membership` |  | Pause a member's current term until a resume date: no charge is raised while paused, borrowing is suspended, and on resume the term (and later terms) move later by the time paused | No new pauses and the pause screens disappear; nothing is enforced for pauses already open and the rows are kept |
| `membership.freeze_self_service` | `membership` (needs `membership.freeze`) |  | Let a member pause their own membership from their member area | Members can no longer start a pause; they can still resume their own |
| `membership.lost_found` | `membership` |  | Log items left at the space, let members browse them and ask for what is theirs, then hand each over or dispose of it | The lost-and-found screens disappear; items are kept |
| `membership.register_bulk` | `membership` |  | Assign a title, move to a unit, send a renewal reminder or issue and email cards for up to 200 members at once | Register changes are made one member at a time |
| `membership.units` | `membership` |  | Group members into districts, chapters or branches, up to four named levels; plans can be limited to units and each unit can carry its own payment instructions | Units are hidden and plans are offered to everyone; unit rows are kept |
| `membership.unit_scoped_staff` | `membership` (needs `membership.units`) |  | Limit a staff member to the members of one unit and the units beneath it | Staff unit scopes can no longer be set or changed; existing scopes are kept |
| `membership.groupings` | `membership` |  | Slice members by dimensions you define (region, skill level, programme): members pick a value on the join form, staff can change it, and saved smart groups (AND/OR/NOT over plan, status, unit, grouping, application answers, dates and age) filter the member list, reports and exports | Dimensions and smart groups are hidden and the join form stops asking; values are kept |
| `membership.grouping_scoped_staff` | `membership` (needs `membership.groupings`) |  | Limit a staff member to the members holding chosen grouping values, on top of any unit scope | Grouping scopes can no longer be set or changed and every narrowing is lifted; scope rows are kept |
| `membership.showcase` | `membership` | ● | Members find each other by the skills they declared (learning, proficient, can teach) and browse the projects of this space's members; staff can hide an abusive skill or project from this space's lists (audited) | The skills directory and projects gallery answer 404 and their screens are hidden; members' own profiles keep their skills and projects, and staff hides are kept |
| `membership.quizzes` | `membership` |  | Build graded tests with the form builder: correct answers, points, a pass mark, per-question feedback, an attempts limit and staff grading of open answers; members take them and see the result you allow. A pass grants nothing | Tests are hidden and cannot be taken or edited; tests, attempts and versions are kept. A purge deletes them with their encrypted answers |
| `membership.member_answers` | `membership` |  | Keep each member's join answers on their membership by question key (encrypted); when the join or renewal form gains a required question, existing members are marked incomplete: a "complete your details" banner and task page, reminders, an "incomplete" filter and smart-group condition for staff, and a renewal that waits until the details are complete | No banner, reminders or filter and renewals are not held for details; stored answers are kept |
| `membership.details_gate_access` | `membership` (needs `membership.member_answers`) |  | An incomplete member is held at the details page instead of using member features (off: a new question never blocks current access) | Incomplete members keep their access; the banner and reminders still apply |
| `membership.card_numbering` | `membership` |  | Print numbers like TNK-2026-0042 on member cards from a pattern per space or per title, published with the card design | New cards get no scheme number; numbers already printed stay |
| `membership.title_card_reissue` | `membership` |  | A new primary title gives the member a fresh QR on the same card number | A title change leaves the card as it is |
| `membership.card_desk_print` | `membership` |  | Print a member card face from the desk at A6, 4x6, 3x4 or CR80, portrait or landscape | No desk printing; members still download their own card |
| `membership.staff_cards` | `membership` |  | Every staff member gets an ID card showing their roles and machine scope, with a public check page showing name, Staff and roles only; it ends with their staff access | No staff cards are issued or shown and their check pages answer 404; cards are kept |
| `membership.staff_cards_auto_issue` | `membership` (needs `membership.staff_cards`) |  | Issue a staff card as soon as a staff role is granted | Staff cards are issued by hand |
| `events.series_invites` | `events` (needs `events.invites`) |  | Chosen emails may register for every occurrence of an invite-only series, including ones added later | Invites are per event; series lists are kept |
| `events.pay_window` | `events` |  | A paid place that staff approve, promote from the waitlist or re-accept, or that is registered directly, is held for 24 hours, then released to the next person on the waitlist | Approved paid places wait until paid or cancelled |
| `events.event_saved_views` | `events` (needs `events.saved_views`) |  | Save and share filters on one event's guest list, with ready-made presets that show counts | No saved views on a guest list; saved views are kept |
| `events.scores_export` | `events` (needs `events.hackathons`) |  | Download an event's judging scores as CSV (raw and adjusted scores, per-criterion averages, judge names; no comments or emails) | No scores export |
| `events.badge_designer` | `events` (needs `events.id_cards`) | ● | Design event badges with the structured designer: Classic, Bold or Minimal, badge stock presets, registration answers, sponsor logos and the check-in QR | Badges use the default layout; saved designs are kept |
| `events.badge_desk_print` | `events` (needs `events.id_cards`) | ● | Print each attendee's badge the moment they check in, at the desk or the check-in station, including while the network is down | Badges are printed from the event's card tools only |
| `events.role_badges` | `events` (needs `events.id_cards`) | ● | A badge design for crew, volunteers, speakers, mentors, judges and organisers, picked automatically from each person's role | Everyone gets the attendee badge |
| `events.discovery_filters` | `events` | ● | Visitors narrow public event discovery by tag or organiser; search also finds tags and organiser names | Discovery offers date filters only |
| `events.space_insights` | `events` | ● | Top events over six months and the share of returning attendees for a space or an organisation's hosted events; small groups are suppressed | No event insights panel |
| `email.sender_identity` | `email` | ● | Email from this space carries its own display name and a Reply-To address | Email uses the platform sender name with no Reply-To; the settings are kept |
| `legal.space_pages` | standalone | ● | Replace the platform's privacy and terms text with this space's own on its public pages | The platform's privacy and terms pages are shown; the space's text is kept |
| `cards.photo_cutout` | `membership` |  | Cut the holder out of a card photo with your eraser service; the original is kept and members agree before their photo is sent | No background removal; finished cutouts stay on their cards |
| `cards.profile_photo` | `membership` | ● | Members copy their account profile photo onto their member card (the card keeps its own copy and this space's own consent) | The "Use my profile photo" button is hidden and the route answers 404; photos already on cards stay |
| `cards.photo_approval` | `membership` |  | A card photo a member supplies waits in the Requests hub and is not printed until staff approve it; staff-added photos need no review | Member photos go straight onto the card; photos already waiting stay withheld until decided |

The `payments.<area>` switches are **off by default and stay inert until credentials resolve** —
turning one on cannot start charging anyone by itself. They only put a card rail behind a debt the
matching `charges.<area>` switch records: with `charges.<area>` off, turning `payments.<area>` on records
nothing and offers nothing (the two are deliberately independent switches). `inventory.self_checkout` and `presence.geofence`
belong to no module: they are standalone capabilities that apply whenever you enable them.

## Superadmin space controls (platform, always on)

Not a module: there is no switch, because these are the platform operator's controls over a hosted
space. They live in the web superadmin console's **Spaces** tab, with `/control/` as the
fallback, and every action is superadmin-only, needs a fresh identity check and is audited.

- **Pause (suspend)**: staff and members see "This space is paused", the public pages go offline,
  scheduled jobs and outbound messages for the space stop. Its records are kept; only a few kinds of short-lived
  data still expire (see [What is deleted by age while a space is paused](privacy-account-deletion.md#what-is-deleted-by-age-while-a-space-is-paused)). Money a payer already
  sent still settles. **Unblock** restores everything; queued messages then go out. The Space Managers
  are emailed both times.
- **Read-only**: everyone can view and export, but nothing new can be created (no loans, bookings, jobs,
  sign-ups or payments) — a banner says why. Reminders, deliveries and settlement keep running.
- **Transfer ownership**: name a new Space Manager by email; the previous one is kept as staff with the
  roles you choose, revoked, or kept as a co-manager. Someone without a row in the space gets an
  invitation, and the previous manager is untouched until they accept.
- **Scheduled archive and purge**: archive on a chosen date, then purge after a grace period (90 days
  by default), with reminder emails 30, 7 and 1 days before deletion. Cancellable until it runs.
  Archive now, unarchive and purge (type the slug) are there too.
- **Onboarding** (managed deployments only): review "host my space" requests; **Approve** creates the
  space, its owner organization and emails the applicant a Space Manager invitation. No trial.
- **Announcements**: a banner (and optionally an email to Space Managers) for every space or chosen
  spaces, with a start and an end; optionally shown to members too.
- **Health cards**: lifecycle state, usage against the fair-use limits, last activity, backups and
  restore drills, blocked accounts and locked security settings, open problems, modules on. No billing.

**What purge deletes:** the space-control row and the announcement targets go with the space; the
audit history of every control stays.

## Managed hosting (off by default)

The managed-hosting limiter. **Off unless the deployment sets `MANAGED_PLANS_ENABLED=True` on a
managed platform** (`PLATFORM_DOMAIN_SUFFIX` set). **When it is off, nothing of it is visible or
enforced anywhere** and a self-hosted install behaves exactly as without it.

When on, the superadmin defines plan tiers that bundle limits (members, staff, storage, products,
assets, machines, bookings, API clients, published events, plus monthly emails, SMS, WhatsApp messages
and new events) and the modules a plan allows, and gives each space a plan with an optional trial.
The Space Manager sees usage against the plan: a warning from 80 %, a hard stop at 100 % with a clear
message. A trial that ends puts the space in read-only mode until a plan is chosen. Hosting billing
records invoices (fee, due date, paid, offline receipt); with the second switch
`MANAGED_BILLING_ONLINE_ENABLED` and the platform's own Stripe or Razorpay keys, the Space Manager can
also pay online. Money never moves unless the payer opens the checkout. An overdue invoice turns the
space read-only after a grace period **only** when the superadmin enables auto-enforcement (off by default).

**Without it:** the fair-use limits in `MANAGED_RESOURCE_LIMITS` and each space's overrides apply as
before. **What purge deletes:** a space's plan assignment; its invoices and receipts are kept as the
platform's records (with the space's name), and its rows are never part of a tenant export.

## The help centre (`platform.help_centre`)

A standalone feature, on by default. The guide lives at `/help` (and `/m/<slug>/help` on the central
origin); every staff console screen carries a "Help" link that opens the matching article in a new tab.

- **Who sees what.** Everyone reads the member and organisation sections. Staff sections follow the
  reader's actions in any space (Inventory Manager, Machine Manager, Booking Manager, Event Manager,
  finance, Technician, Shop Manager, handover); a Space Manager sees every staff section; the platform
  superadmin also sees the superadmin and host-operator sections. Search only covers the articles the
  reader can see. The gating chooses what is relevant; it is not a security boundary, so articles never
  hold secrets or anything a member must not read.
- **Content.** Articles are content files under `frontend/src/help-content/<locale>/<section>/`, one
  Markdown file each, so translations add a locale folder rather than code. Screenshots are
  placeholders until the release phase takes them from the `seed_showcase` space.
- **Without it.** The console shows no Help links and the space's help routes answer "page not found".
  The platform-wide `/help` on the central origin belongs to no space and stays available.

## The public stats page (not a module)

`/m/<slug>/stats` and `/m/<slug>/stats/tv` are configured in **Settings › Public stats**,
not installed as a module. The Space Manager/superadmin owns publishing, section order,
period, headline selection, community/person controls and TV refresh. Inventory, Event,
Machine and Booking Managers edit their own statistics only with that person's existing
area settings grant. Combining roles does not bypass a missing grant. Machine-wide figures
still need type scope covering every machine; partial type coverage cannot change aggregates.

The **29 controls** cover every existing metric, number, list, table and detail. All start
visible, preserving the existing display. These stable IDs also identify the controls in
the API; the lock key is `public_stats.visibility.<id>`.

| ID | Label | Settings owner |
|---|---|---|
| `events.upcoming` | Upcoming events | `events` |
| `events.held` | Events held | `events` |
| `events.attendees` | Event attendees | `events` |
| `machines.hours` | Machine hours | `machines` |
| `printing.hours` | Print hours | `machines` |
| `printing.jobs` | Prints completed | `machines` |
| `lending.loans` | Loans | `inventory` |
| `lending.library` | Tools in the library | `inventory` |
| `community.active_members` | Active members | `public_site` |
| `community.new_members` | New members | `public_site` |
| `community.bookings` | Bookings | `bookings` |
| `community.checkins` | Check-ins | `public_site` |
| `events.upcoming_list` | Upcoming event cards | `events` |
| `machines.hours_all_time` | Machine hours all time | `machines` |
| `printing.hours_all_time` | Print hours all time | `machines` |
| `printing.hours_this_month` | Print hours this month | `machines` |
| `printing.grams_all_time` | Filament used | `machines` |
| `printing.completed_jobs` | Completed print jobs all time | `machines` |
| `printing.busiest_printer` | Busiest printer | `machines` |
| `printing.queue` | Print queue and status summary | `machines` |
| `printing.by_brand` | Filament by brand | `machines` |
| `printing.filament_trend` | Filament trend | `machines` |
| `printing.per_printer` | Per-printer activity | `machines` |
| `lending.available` | Available tools now | `inventory` |
| `lending.currently_out` | Tools currently out | `inventory` |
| `lending.most_popular` | Most popular tools | `inventory` |
| `lending.tools_out` | Tools out | `inventory` |
| `lending.recently_added` | Recently added tools | `inventory` |
| `lending.current_loans` | Current public loans | `inventory` |

`public_site` means Space Manager/superadmin only. The other owners use the existing
per-person grants and locks: a Space Manager can lock a delegated widget, while their own
edits and superadmin edits still override that lock. Grant revocation restores read-only
access on the server. Page-wide and other SM-only controls are not delegable lock targets.
Each changed key is audited as `settings.changed` with its actual area and grant.

A hidden widget is removed from the **server's public response**, metrics and headline,
not merely hidden in the browser. Module, edition, public-item and capability gates still
apply; a visibility switch never enables another source. The Inventory section follows the canonical
public catalogue gate, including `loans.enabled`. Current loans, popularity and loan period
figures additionally require `request_workflow`; product counts/lists remain available when
only that workflow is off and the public catalogue is still readable. Events remain listed
public events only; community counts each follow membership, bookings or presence.

Disabling a widget/source keeps records and stored choices for re-enabling. Empty sections
are omitted; a page with no visible section returns 404. Existing below-three suppression,
public availability/count settings and the independent borrower-name opt-in stay intact.
Event/community/period counts below three still say “fewer than 3”, zero included; legacy
figures keep their established projection. Current-loan names still require the separate
Space Manager opt-in. New spaces keep the page off, machines/printing/inventory selected,
and events/community unselected. The public page builder's stats section remains separate.

## The platform overview (superadmin, not a module)

**Platform dashboard › Platform overview** in the web superadmin console combines every
live space's numbers: a total for each figure, always shown beside the per-space table it adds up.
It is not a module and has no switch; it is platform-only (`GET /admin/platform/overview`, CSV at
`/overview/export`). Periods are UTC: this month, this year, all time or a custom range. Archived,
not-serving (importing/aborted) and directory-hidden spaces are left out unless the superadmin ticks
**Include archived, not-serving and directory-hidden spaces**; a directory-hidden space shown that
way is still live, so its name still links into the console.

Each block follows its own switch, space by space: a space with the switch off shows "Off" in the
table and adds nothing to the total. A block whose switch is off in every space is hidden, and the
Modules section names it. Each block says "Off in N spaces".

| Block | Needs | Shows |
|---|---|---|
| People | always | active members, new sign-ups, active staff by role; platform-wide person accounts (not split by space, since one person can belong to several) |
| Inventory | `loans.enabled` | catalogue items, loans issued, out now, overdue now, returned, requests awaiting review |
| Machines | `machines` | active machines, jobs by status, sessions, session hours, utilisation (session hours over machines x period hours; none for all time) |
| Events | `events` | events held, upcoming, registrations, people checked in, hackathon submissions |
| Bookings | `bookings` | bookings, booked hours, no-shows, cancellations, awaiting approval |
| Membership | `membership` | active memberships, new, renewals, lapsed (expired and not renewed) |
| Money | `charges.enabled`, `payments`, `shop` or `finance.donations` | per currency: charges raised, charged, collected, still owed, refunded, waived, expenses, donations and sponsorship, shop sales |
| Operations | always | storage used, emails waiting/failed, failed notifications, space backups and restore drills; platform-wide emails, whole-platform backups, network blocks and unusual sign-in alerts |

Counts and money only: no member name, email or contact ever leaves the overview. Money is never
added across currencies. Each space's name links to that space in the console (`?space=<id>`).
Exporting the CSV writes a `platform.overview_exported` audit row.

## Editions

[Read about editions](MODULES-LIFECYCLE.md#editions).

## Install profiles

[Read about install profiles](MODULES-LIFECYCLE.md#install-profiles).

## Deleting a module's data

The Modules screen runs the uninstall pre-check for the selected key and shows any refusal before
sending the uninstall request. The pre-check API checks uninstall guards, including installed dependents,
and returns the feature switches the uninstall would clear. The uninstall repeats the checks under the
makerspace lock before disabling the module and preserving its data.

The platform superadmin's **Module data** drawer previews a purge for an already uninstalled module
with a registered purge plan. The preview counts affected rows and private and public storage keys
without deleting them. The purge requires recent reauthentication and typing the exact module key.
The existing audited purge service rechecks eligibility under the makerspace lock before deleting data.

[Read about deleting a module's data](MODULES-LIFECYCLE.md#deleting-a-modules-data).

## Removing a module from the build entirely

[Read about removing a module from the build entirely](MODULES-LIFECYCLE.md#removing-a-module-from-the-build-entirely).

Event website content includes speaker profiles and private photos, tiered sponsors and logos,
venue and room information, highlights, a tagline, accent colour and ordered section switches.
Turning a website section off also hides its direct public detail and image access unless
another enabled section uses the image. Content editing requires event `edit_details`;
programme edits and live track delays require `publish_schedule`. These additions use the
existing `events.website` feature; embedding still additionally requires `events.embed`.

### event_reimbursements

Opt-in, off by default, and dependent only on `events`. Adds support requests,
finite budget pools, awards and post-event expense claims to ordinary events and
hackathons. Staged forms belong to Events and work without this module.

Payouts record payments already made by a human; this module never transfers money.
Core Payments retains obligations, encrypted payee revisions, decision evidence and
append-only payout corrections independently of Events, this module and the online
payment rail. Recording/amending requires both `view_finance` and the separate
`record_reimbursement_payout` action plus recent session reauthentication. Only the
Space Manager built-in gains that action; `record_payment` grants no payout access.
Archive pauses finance access until unarchive. Uninstall preserves all rows.
Destructive module purge must refuse unfinished awards/claims or missing core
evidence/attachment closure, then preserve the core ledger. Whole-tenant purge
keeps its existing explicit full-graph behavior. Payee and decision-summary fields
require the tenant key broker even with optional PII encryption disabled.

A support request can be sent with the registration or hackathon application (it is
saved in the same transaction), or later from the member's event page. Sending one
while this module is off is refused rather than silently dropped. Award-acceptance and
claim-deadline reminders, and the core payee-details reminder, run through the shared
reminder sweeper. Check-in and attendance corrections feed claim eligibility. Receipt
retention, payee purge timing and attachment budgets are deployment settings
(`EVENT_REIMBURSEMENT_*`). Archiving shows the count of unpaid event payouts and warns
that settlement stops until the makerspace is restored. `purge_module_data --preflight`
prints the blockers and preserved ledger counts without deleting anything; the same
preflight always runs before a real purge, and `--yes` skips only the prompt.
Moving a space to another deployment carries every request, award, claim, decision,
payout, payee record and receipt (payee bank details stay encrypted throughout); the
imported programme arrives paused until finance reconciles it on the new deployment.
