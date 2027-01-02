<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/banner-dark.svg" />
  <img src="docs/readme/banner.svg" width="100%" alt="Space Works. Run the space, not spreadsheets. Free, open-source makerspace software: inventory, machines, events, members. Self-hosted, open source, made in a makerspace." />
</picture>

<div align="center">

<p><b>Run the space, not spreadsheets.</b> Inventory, machines, events, bookings and members in one self-hosted place, with a trail behind every handover.</p>

<p>
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-1.0.0-006E63?style=flat-square&labelColor=142C2A" alt="Version 1.0.0" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-AGPL--3.0--or--later-006E63?style=flat-square&labelColor=142C2A" alt="Licence: AGPL-3.0-or-later" /></a>
  <a href="https://github.com/SpaceWorks-Labs/SpaceWorks/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/SpaceWorks-Labs/SpaceWorks/tests.yml?branch=dev&style=flat-square&labelColor=142C2A&color=006E63&label=tests" alt="Tests workflow status" /></a>
</p>

<p>
  <a href="docs/README.md"><b>Documentation</b></a> ·
  <a href="https://spaceworks-labs.github.io/SpaceWorks-Design-System/"><b>Design system</b></a> ·
  <a href="#quickstart"><b>Get started</b></a>
</p>

</div>

**Space Works is free, open-source software for running a makerspace.** It manages the space's inventory,
machines, events, bookings and members: what you own, where it is, how much is left, who is using it, and how every
request, machine job, event and booking moves from start to finish. Every physical handover leaves evidence (a QR
scan, a photo, a remark and an audit entry), so equipment stays traceable to people. It is **self-hosted**: one
deployment can run **many makerspaces**, each with its own inventory, public URL, staff, chat rooms, QR namespace and
audit scope, and your members' data stays in your own database. You install only the areas you use. Space Works
started in the **TinkerSpace Kochi** community; run it for yours, fork it, or adapt it to the way your workshop
works. The [features guide](docs/FEATURES.md) and [user guides](docs/USER-MANUALS.md) hold the full catalogue, also
available on your deployment's landing page, `/features` and `/docs`.

## A look around

Seeded demo data only. Every picture is a light and dark pair: the first gallery follows your browser's colour scheme, and the comparison below shows both themes side by side.

<!-- The area-by-area staff gallery and the public, member and TV screens are inserted here after scripts/readme/capture-staff-dashboards.mjs has run (decision 632). Never link an image that does not exist. -->

<table>
<tr><td width="50%" valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/screens/inventory-dark.webp"><img src="docs/readme/screens/inventory-light.webp" alt="The public inventory page of a makerspace: category chips, a search box, item cards with availability and a request panel." width="480"></picture><br><b>Browse a space's tools and borrow them online</b></td><td width="50%" valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/screens/dashboard-dark.webp"><img src="docs/readme/screens/dashboard-light.webp" alt="The staff dashboard: a short list of what is waiting on the manager, such as unpaid payments, borrow requests and overdue loans." width="480"></picture><br><b>See what needs you today on the staff dashboard</b></td></tr>
<tr><td width="50%" valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/screens/handover-dark.webp"><img src="docs/readme/screens/handover-light.webp" alt="A returned loan open in the staff console on its Evidence tab, showing the issue photo taken at handover." width="480"></picture><br><b>Every handover keeps its photo, scan and remark</b></td><td width="50%" valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/screens/machines-dark.webp"><img src="docs/readme/screens/machines-light.webp" alt="The machine jobs queue listing four jobs that are waiting for review, each with a pending badge." width="480"></picture><br><b>Work through the machine job queue</b></td></tr>
<tr><td width="50%" valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/screens/events-dark.webp"><img src="docs/readme/screens/events-light.webp" alt="The staff events list with dates, status badges and how many people are going to each event." width="480"></picture><br><b>Run events from first draft to check-in</b></td><td width="50%" valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/screens/bookings-dark.webp"><img src="docs/readme/screens/bookings-light.webp" alt="The staff bookings page with a booking request waiting for approval and a utilisation report below it." width="480"></picture><br><b>Approve room and bench bookings</b></td></tr>
<tr><td width="50%" valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/screens/member-dark.webp"><img src="docs/readme/screens/member-light.webp" alt="A member's home screen with loans, overdue items, bookings and membership status." width="480"></picture><br><b>Give members one place for loans, bookings and membership</b></td><td></td></tr>
</table>

### In both themes

Light on the left, dark on the right, whatever your browser's theme.

<table>
<tr><td width="50%" valign="top"><img src="docs/readme/screens/dashboard-light.webp" alt="Staff dashboard showing the manager's queue in light mode." width="480"><br><b>Staff dashboard (light)</b></td><td width="50%" valign="top"><img src="docs/readme/screens/dashboard-dark.webp" alt="Staff dashboard showing the manager's queue in dark mode." width="480"><br><b>Staff dashboard (dark)</b></td></tr>
<tr><td width="50%" valign="top"><img src="docs/readme/screens/machines-light.webp" alt="Staff machine job queue with pending jobs in light mode." width="480"><br><b>Machine jobs (light)</b></td><td width="50%" valign="top"><img src="docs/readme/screens/machines-dark.webp" alt="Staff machine job queue with pending jobs in dark mode." width="480"><br><b>Machine jobs (dark)</b></td></tr>
</table>

## Quickstart

About five minutes of your time from a fresh server to a working staff console, plus the first start:
it builds the database, which can take up to 45 minutes on a small server. The log of the `migrate`
service counts the steps.

1. **Run one command** on a 64-bit Linux server (Ubuntu 24.04 is the supported target; the 1.0.0 installer tests on it are part of the release gates):

   ```sh
   curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh
   ```

   Quick setup asks only for the full website or API only, the web address, your makerspace's name, the
   areas you run, your timezone and your email. Each question has a suggested answer you accept with
   Enter, and nothing changes until you confirm the summary.
2. **Open the address it prints**: your domain, or `http://localhost/admin` for a trial on this computer.
3. **Sign in with your admin account.** The installer creates it and saves a generated password in
   `/opt/spaceworks/.spaceworks-bootstrap-credential.json`. At first sign-in you choose your own
   password. Two-step sign-in is optional for this platform account and mandatory for every staff role you
   assign later.
4. **Follow the guided setup** on the dashboard: name, logo, opening hours, the areas you run and
   staff invitations. Every step can be skipped and resumed later, and a "Next steps" card tracks
   what is left.

The install log is `/opt/spaceworks/install.log`. Run the same command again to update or go back to the previous release; every choice is in [Quick install](docs/hosting/quick-install.md#running-it-again). For your own domain with HTTPS, an API-only server, external storage or a cloud provider, see [Install options](#install-options) and [Choose your hosting](docs/choose-your-hosting.md).

### What you need to run it

- A **64-bit Linux server**; the installer can install Docker for you. A Mac cannot be the server. It needs at least 2 GB of RAM with 2 GB of swap space (4 GB of RAM recommended), and 3 GB more if you run [Events on a public domain](docs/events/operations.md), because setup then adds a virus scanner. See [Quick install](docs/hosting/quick-install.md#before-you-start).
- A **domain for HTTPS** on a public site; a local trial can use localhost. See [hosting](docs/choose-your-hosting.md).
- An **email provider** for sign-in codes, invitations and mail, configured through SMTP or a supported provider. See [email setup](docs/install-and-update.md#hybrid-setup-outside-database-redis-storage-and-email).
- **Optional external object storage**: use your S3-compatible provider, or keep the bundled Silo storage for uploads and evidence. See [storage choices](docs/self-hosting.md#api-only-and-external-storage).
- An **optional payment provider** for online checkout; debt tracking and offline receipts work without one. See [money and payments](docs/USER-MANUALS.md#finance).

## Who it is for

- **Makerspaces, hackerspaces, fab labs and community workshops** that manage equipment and stock and
  run shared machines, and want to stop tracking them in spreadsheets and chat threads.
- **University labs and institutional workshops** that need named accountability for every item
  that leaves the shelf, and may already have their own identity provider.
- **Networks of spaces** (a city network, a university, a chain) that want one deployment, separate
  spaces, and organization-level staff who can act across them.
- **Operators** who want to self-host on their own server, with a guided installer, pinned releases,
  backups before every update and no third party in the loop.

## What you can do

Start with the areas you run; the linked guides cover setup and daily work.

- [Inventory and loans](docs/USER-MANUALS.md#inventory-manager): track tools, stock and borrowing, with QR scans, photos, remarks and an audit trail for handovers.
- [Machines and jobs](docs/USER-MANUALS.md#machine-manager): manage machines, job queues, usage, access and maintenance.
- [Bookings](docs/USER-MANUALS.md#booking-manager-and-booking-resource-staff): share rooms, benches and machine time, with approvals and recurring slots.
- [Events and ticketing](docs/USER-MANUALS.md#event-manager-and-event-resource-staff): publish events, register attendees, sell tickets when enabled and check people in.
- [Members and membership plans](frontend/src/help-content/en/space-manager/membership-plans-and-admissions.md): handle joining, plans, current terms and renewals.
- [Money owed and payments](docs/USER-MANUALS.md#finance): track dues, fees, gifts and receipts, with offline payments and optional online checkout.
- [The shop](docs/USER-MANUALS.md#shop-manager): manage products, stock, counter sales, pickup orders and cash-ups.
- [Staff roles and access](frontend/src/help-content/en/space-manager/staff-and-roles.md): invite staff, assign built-in roles and keep authority scoped to each space.
- [Notifications and channels](docs/notification-routing.md): choose recipients, email and chat channels, and message templates.
- [Public pages](frontend/src/help-content/en/space-manager/public-site-and-branding.md) and the [TV display](docs/how-to/display-screens.md): share your space, opening hours and privacy-controlled live information.
- [Connected devices](frontend/src/help-content/en/machine-manager/devices-and-integrations.md) and [kiosks](frontend/src/help-content/en/handover/kiosk-stations.md): connect supported printers and label devices, and run a shared handover desk.
- [Reports](frontend/src/help-content/en/space-manager/insights-and-audit.md): review activity, export records and follow the audit trail.
- **Languages**: the app speaks English and German. Each person picks their language, a space sets its default, and text that has no German yet shows in English. See [Languages and translations](docs/i18n.md).
- [Backups and moving between hosts](frontend/src/help-content/en/space-manager/backups-and-exports.md): keep restore points, export records and request a move to your own server.

## Integrations

Space Works talks to the tools your space already uses. Every integration is optional and set up per
makerspace; leave one out and nothing else changes.

| Area | Works with |
| --- | --- |
| **Phone apps** | The API and registrations for your own branded Android and iOS apps, for members and staff, with push notifications and staff access as a verified step-up ([mobile integration](docs/mobile-integration.md)). The official [Android](https://github.com/SpaceWorks-Labs/SpaceWorks-Android) and [iOS](https://github.com/SpaceWorks-Labs/SpaceWorks-iOS) apps are in development and have no release to download yet |
| **Connected machines** | Printers and label printers on your own network, enrolled with a signed device identity; jobs report back through the normal workflow ([device protocol](docs/device-protocol.md)) |
| **Messages** | Email, in-app inbox, Telegram, Slack, Mattermost, Discord, SMS and WhatsApp (Twilio or Meta), routed to the [rooms and people](docs/notification-routing.md) you choose |
| **Sign-in** | Password, passkeys, Google, Apple, GitHub, Clerk, Supabase, Firebase, your own OIDC provider and phone codes ([sign-in methods](docs/sign-in-and-borrowing.md)) |
| **Payments** | Stripe and Razorpay checkout, UPI QR codes, offline receipts, and India GST invoices ([payments and billing](docs/payment-billing.md)) |
| **Calendars** | One-click "Add to Google Calendar", `.ics` downloads on event and booking confirmations, and subscribable iCal feeds for events, bookings and maintenance that any calendar app can read |
| **Your own systems** | The [API guide](docs/api-guide.md): Swagger and ReDoc on every deployment, signed [webhooks](docs/webhooks-v2.md), scoped and signed [API clients](docs/api-client-protocol.md) (also space to space), personal access tokens, OAuth app connections, and CSV/XLSX import and export |
| **Storage** | Any S3-compatible bucket: the bundled Silo store, AWS S3, Cloudflare R2 or MinIO |

## Modules

A makerspace only carries the parts it uses. Space Works ships **36 modules**: **6 core** modules that are always on
(`public_inventory`, `request_workflow`, `staff_admin`, `evidence_uploads`, `qr_management` and `scanner`), because the
handover rules depend on them, **1 on by default** (`member_accounts`), and the rest opt-in. The console groups them
into areas; setup asks which areas you run, not which modules, and installs what those areas need.

| Area | Modules |
| --- | --- |
| **Inventory** *(always on)* | `public_inventory`, `request_workflow`, `staff_admin`, `evidence_uploads`, `qr_management`, `scanner`, `asset_units`, `containers`, `bulk_import`, `stock_transfers`, `qr_print_batches`, `guest_handover` |
| **Stocktake** | `stocktake` |
| **Machines** | `machines`, `machine_service` (every machine type, the 3D print queue included) |
| **Events** | `events`, `event_reimbursements` |
| **Bookings** | `bookings` |
| **Membership** | `membership`, `member_accounts`, `presence` |
| **Notifications** | `notifications`, `email`, `sms`, `whatsapp`, `telegram`, `slack`, `mattermost`, `discord`, `webhook` |
| **Reports** | `reports`, `analytics` |
| **Payments** | `payments` (online checkout only; the ledger is always present) |
| **Mobile apps** | `mobile` |
| **Connected devices** | `devices` |
| **Shop** | `shop` |

Maintenance, To-Buy and warranty were modules once; they are now feature switches under Machines and Inventory (see
[the per-parent switches](docs/MODULES.md#maintenance-to-buy-warranty-and-repairs-switches-under-each-parent)).
Uninstalling a module hides its surfaces and **keeps its data**; deleting a module's rows is a separate,
superadmin-only step. [Choosing modules](docs/choosing-modules.md) covers setup areas, features, defaults and the
commands; [MODULES.md](docs/MODULES.md) explains each module and what happens without it.

### Every module at a glance

One row per module key in the registry (`backend/apps/makerspaces/module_registry*.py`): what it adds, its gates (the
module key plus the capabilities under it), what it does with money and what happens when it is off. Money owed is
**recorded by the always-present ledger** (the `charges.*` switches); the optional **payments** module only adds the
online card checkout on top. Paths are under `backend/apps/`.

| Module | What it adds | Gates | Money | When it is off |
| --- | --- | --- | --- | --- |
| [`public_inventory`](docs/MODULES.md#public_inventory) | Public catalogue and item detail. | Core. Per-item `is_public`, `show_public_count`, `public_availability_mode`; `inventory.expected_back`, `inventory.notify_when_back`. | No charge of its own. | Cannot be switched off. |
| [`request_workflow`](docs/MODULES.md#request_workflow) | Member borrow requests and their status. | Core. `loans.enabled`, `loans.limits`, `loans.renewals`, `loans.reservations`, `loans.pickup_windows`, `loans.waitlist`, `loans.withdrawals`, `loans.fee_waivers`. | `charges.loans` records deposits, late fees, rental, damage and lost charges (`hardware_requests/loan_charges_common.py`). Online rail: `payments.loans`. | Cannot be switched off. |
| [`staff_admin`](docs/MODULES.md#staff_admin) | Staff console inventory and request administration. | Core. `packs.import`. | No charge of its own. | Cannot be switched off. |
| [`evidence_uploads`](docs/MODULES.md#evidence_uploads) | Issue and return photos, immutable once attached. | Core. | None. | Cannot be switched off. |
| [`qr_management`](docs/MODULES.md#qr_management) | QR generation, revocation and printing. | Core. | None. | Cannot be switched off. |
| [`scanner`](docs/MODULES.md#scanner) | QR scanning and container lookup. | Core. | None. | Cannot be switched off. |
| [`guest_handover`](docs/MODULES.md#guest_handover) | Front-desk issue and return of accepted requests. | Built-in Handover staff role with the handout actions. | Raises no charge itself; a deposit that blocks issue is read here (`hardware_requests/loan_charges_issue.py`, needs `charges.loans`). | Handover endpoints answer 404; staff can still issue from the console. |
| [`asset_units`](docs/MODULES.md#asset_units) | Individually QR-tracked units. | Opt-in. | None. | Per-unit QR surfaces vanish; stock counts stay. |
| [`containers`](docs/MODULES.md#containers) | Container hierarchy and moves. | Opt-in. `loans.kit_checklist`. | None. | Container tab and kit checklists vanish. |
| [`bulk_import`](docs/MODULES.md#bulk_import) | Spreadsheet import of inventory. | Opt-in. | None. | Import tab vanishes. |
| [`stock_transfers`](docs/MODULES.md#stock_transfers) | Stock moves inside and between spaces. | Opt-in. | None. | Transfer tab vanishes. |
| [`qr_print_batches`](docs/MODULES.md#qr_print_batches) | Batched QR label ZIPs. | Opt-in. | None. | QR tools tab vanishes; core QR issuance stays in scanner and items. |
| [`stocktake`](docs/MODULES.md#stocktake) | Scan-first stocktake and variance. | Opt-in. `stocktake.discipline`. | None. | Stocktake tab vanishes. |
| [`machines`](docs/MODULES.md#machines) | Machine registry, operators, usage, sessions, documents. | Opt-in. `machines.*` (machine access, supervised sessions, time booking, integrations). | `charges.machines` records a metered machine session when it stops (`machines/sessions_billing.py`). Online rail: `payments.machines`, which needs `machine_service` and `payments`. | Machine tab, public machines feed and sessions refuse. |
| [`machine_service`](docs/MODULES.md#machine_service) | Service requests for every machine type, with a pickup queue. | Opt-in. `machines.job_requests`, `machines.job_quotes`, `machines.batch_start`, `machines.pay_before_pickup`, `machines.structured_intake`. | `charges.machines` records a priced job when it completes (`machines/job_charges.py`, `machines/service_payments.py`). | Job requests and pickups refuse; machines and sessions stay. |
| [`devices`](docs/MODULES.md#devices) | Printers and label printers with a signed key. | Opt-in. | None. | Device enrolment and adapters refuse. |
| [`events`](docs/MODULES.md#events) | Events, tickets, registration, check-in and the programme. | Opt-in. Dozens of `events.*` switches, among them `events.deposits`, `events.venue_fees` and `events.orders`. | `charges.events` records ticket orders (`events/orders_checkout.py`), paid registrations (`events/service_payments.py`), venue fees (`events/venue_fees.py`), entry fees (`events/submissions/entry_fees.py`), paid teams (`events/hackathons/team_payments.py`), deposits (`events/judging/deposits.py`). Online rail: `payments.events`. | Event routes, public events and the machine-use picker answer 404; registrations are kept. |
| [`event_reimbursements`](docs/MODULES.md#event_reimbursements) | Event support requests, finite budgets, awards and expense claims. | Opt-in. Needs `events`. | Money goes out, not in: no `Payment` is raised and no `charges.*` switch applies. | Reimbursement routes refuse; events are unaffected. |
| [`bookings`](docs/MODULES.md#bookings) | Resource booking and public self-booking. | Opt-in. `bookings.recurring`, `bookings.passes`, `bookings.checkin`, `bookings.organization_bookings`, `bookings.website`, `bookings.analytics`. | `charges.bookings` records a paid booking (`bookings/service_payments.py`). Online rail: `payments.bookings`. | Booking routes and public booking pages answer 404. |
| [`membership`](docs/MODULES.md#membership) | Join requests, plans, renewals, waivers, profiles, directory, cards. | Opt-in. Needs `member_accounts`. `membership.auto_renew`, `membership.guest_passes`, `membership.minors`, `membership.vouching` and more. | `charges.membership` records dues (`makerspaces/membership_payments.py`), terms (`membership_term_charges.py`), renewals (`membership_renewal_charges.py`), admission fees (`membership_admission_payments.py`) and guest passes (`guest_pass_day.py`). Online rail: `payments.membership`. | Community queue, plans and cards refuse; the staff roster and role assignment stay. |
| [`member_accounts`](docs/MODULES.md#member_accounts) | Member self sign-up and built-in password, social and phone login. | On by default. Staff sign-in is never gated. | None. | The space takes account-less requests; staff sign-in is unaffected. |
| [`presence`](docs/MODULES.md#presence) | Check-in, who is here now, and the public TV display. | Opt-in. `presence.public_display` (paired TV screens), `display.anthias_push`, `presence.geofence`. | None. | Check-in, the roster and every TV route refuse; history is kept. |
| [`notifications`](docs/MODULES.md#notifications) | In-app inbox and the notification emitters. | Opt-in. `notifications.member_inbox`, `notifications.web_push`, `billing.reminders`. | `billing.reminders` mails payers about due charges, cash-only included. | Inbox and emitters stop (`notifications/emit.py`); event broadcasts refuse (`events/broadcasts.py`). |
| [`email`](docs/MODULES.md#email) | Outbound email for this space. | Opt-in. `email.sender_identity`. | None. | Space mail is recorded as skipped; account recovery mail is exempt (`integrations/dispatch_policy.py`). |
| [`sms`](docs/MODULES.md#sms) | Consented SMS notices. | Opt-in. | None. | No SMS sent; OTP is independent. |
| [`whatsapp`](docs/MODULES.md#whatsapp) | Consented template WhatsApp notices. | Opt-in. | None. | No WhatsApp sent. |
| [`telegram`](docs/MODULES.md#telegram) | Outbound Telegram group alerts. | Opt-in. | None. | No Telegram alerts; the stored token is kept. |
| [`slack`](docs/MODULES.md#slack) | Slack webhook alerts. | Opt-in. | None. | No Slack alerts; the webhook is kept. |
| [`mattermost`](docs/MODULES.md#mattermost) | Mattermost webhook alerts. | Opt-in. | None. | No Mattermost alerts. |
| [`discord`](docs/MODULES.md#discord) | Discord webhook alerts. | Opt-in. | None. | No Discord alerts. |
| [`webhook`](docs/MODULES.md#webhook) | Signed JSON webhooks to your own systems. | Opt-in. | None. | No webhooks sent. |
| [`reports`](docs/MODULES.md#reports) | Analytics, report registry, CSV/XLSX exports. | Opt-in. `reports.saved_views`, `reports.event_pdf`, `reports.event_exports`. | Reads the ledger; raises nothing. | Reports tab and exports refuse. |
| [`analytics`](docs/MODULES.md#analytics) | Read-only database login and embedded Metabase dashboards. | Opt-in. | None. | Tab and routes answer 404; the login is kept. |
| [`payments`](docs/MODULES.md#payments) | The online card rail (Stripe, Razorpay). | Opt-in. `payments.enabled`, `payments.<domain>`, and saved credentials. `online_payments_enabled` needs all four (`payments/availability.py`). | Rail only. Money owed is recorded without it (`charge_tracking_enabled`, `payments/availability.py`). A debt raised with no rail is `unclaimed` (`payments/services.py`). | No new checkout; owed money is still recorded, readable and settleable by hand. |
| [`mobile`](docs/MODULES.md#mobile) | Attested device sessions, native push, in-app payment sheet. | Opt-in. Needs `member_accounts`. `mobile.push`, `mobile.watch_actions`. | The payment sheet needs the rail. | Device grants and push refuse. |
| [`shop`](docs/MODULES.md#shop) | Per-space shop: catalogue, stock, till, online orders. | Opt-in. `shop.online`, `shop.guest_checkout`, `shop.holds`, `shop.tax`, `shop.event_pickup`. | `charges.shop` records every sale (`shop/gates.py`, used at `shop/checkout.py` and `shop/services_pos.py`; ledger entry at `shop/orders_core.py`). Online rail: `payments.shop`. | Shop routes refuse; orders and stock are kept. |
| (not a module) gifts and sponsors | Donations, pledges, sponsor charges. | `finance.donations`, `finance.sponsors`, `charges.donations` (parentless). | `charges.donations` records gifts (`payments/donations/services.py`) and sponsor charges (`payments/donations/sponsors.py`). Online rail: `payments.donations`. | Off means the space takes no donation or sponsor money. |

Every row, with its exact gates and the code that enforces them, is in
[MODULES.md](docs/MODULES.md#every-module-its-gates-and-its-money).

### How modules connect

<!-- Edges: requires from makerspaces/module_registry_catalog.py; every other edge is cited in docs/FEATURES-INTERCONNECTIONS.md. Same map as docs/FEATURES.md. -->

```mermaid
flowchart LR
    accounts["member_accounts"]
    membership["membership"]
    mobile["mobile"]
    presence["presence"]
    tv["Public TV screens<br/>presence.public_display"]
    loans["Requests and loans<br/>request_workflow, guest_handover"]
    avail["Inventory availability<br/>all quantity maths"]
    qr["QR and boxes<br/>scanner, qr_management"]
    evid["Evidence photos<br/>evidence_uploads"]
    events["events"]
    reimb["event_reimbursements"]
    orgs["Organizations<br/>platform feature, no module key"]
    bookings["bookings"]
    machines["machines and machine_service"]
    shop["shop"]
    gifts["gifts and sponsors"]
    ledger[("Charges ledger<br/>charges.*, always recorded")]
    rail["payments<br/>online card rail"]
    notif["notifications"]
    email["email"]
    chans["chat, SMS and webhook channels"]
    audit[("Audit log<br/>append-only")]

    membership ==>|requires| accounts
    mobile ==>|requires| accounts
    reimb ==>|requires| events

    loans --> avail
    qr --> loans
    evid --> loans
    orgs -.->|organizer of| events
    events -.->|loans for an event| loans
    events -.->|machine use for an event| machines
    events -.->|venue booking and decisions| bookings
    machines -.->|machine-time booking| bookings
    membership -.->|included booking hours| bookings
    shop -.->|event pickup| events
    presence -.->|attending an event, equipment window| events

    loans --> ledger
    machines --> ledger
    bookings --> ledger
    events --> ledger
    membership --> ledger
    shop --> ledger
    gifts --> ledger
    ledger -.->|optional card checkout| rail

    loans -.-> notif
    machines -.-> notif
    events -.-> notif
    membership -.-> notif
    ledger -.-> notif
    notif --> email
    notif --> chans

    loans --> audit
    machines --> audit
    bookings --> audit
    events --> audit
    membership --> audit
    ledger --> audit

    tv -.->|here now| presence
    tv -.->|machines now| machines
    tv -.->|calendar| events
```

**Legend.** Thick arrows are requirements: a space cannot install the first module without the second. Solid arrows
are always-on links between core modules, or into the always-present ledger and audit log. Dashed arrows are optional
links that exist only while both modules are on, for example a loan or a machine job logged against an event, a room
booked for an event, or a shop pickup at an event. Every money-taking area writes to the one **charges ledger**, and
the card checkout is added on top only when the payments module is installed and set up. Workflows feed
notifications, which fan out to email and the chat, SMS and webhook channels. The public TV reads presence, machines
and events and shows only what each already shows a visitor. If a module in a link is off, that link goes quiet and
nothing else changes. Each line is explained, with the file that enforces it, in
[How the features connect, edge by edge](docs/FEATURES-INTERCONNECTIONS.md); the same map is in
[Features](docs/FEATURES.md#how-features-connect).

## Free and paid

Every module can run free. Turn off `charges.enabled` for a fully free space, or enable it and
choose which areas may charge. Prices stay saved when their switch is off; no new charge is raised.
Donations and sponsor recognition can be managed for free; accepting actual money needs its switch.

| Area | What it can charge | Switch (also needs `charges.enabled`) | Works free? |
| --- | --- | --- | --- |
| Inventory and loans | Rental, deposits, late, damage and lost fees | `charges.loans` | Yes |
| Machines and printing | Jobs, materials and metered sessions | `charges.machines` | Yes |
| Bookings | Resources and booked time after included hours | `charges.bookings` | Yes |
| Events and hackathons | Tickets, add-ons, venue fees, team entry and refundable deposits | `charges.events` | Yes |
| Membership | Dues, admission, terms, renewals and guest passes | `charges.membership` | Yes |
| Shop | Sales of consumables, kits and merch | `charges.shop` | Catalogue and stock; selling requires charges on. Offline cash with a receipt works; online payments optional |
| Donations and sponsors | Gifts, recurring pledges and sponsorship money | `charges.donations` | Yes; campaigns and recognition need no payment |

Money owed is recorded in one ledger. **Online card payments are optional:** the opt-in `payments`
module adds Stripe or Razorpay, with its own master/area switches and configured credentials.
Without that rail a charge is recorded as `unclaimed`; staff can record offline payment with an
append-only receipt (method, reference and received date). Turning off a charge switch does not erase
an existing debt, receipt or refund case. Accounts, evidence, cards, reports, notifications, public
pages, presence, security, backups and integrations have no separate member fee. Hosting and external
providers may have their own operating costs. [Full feature list](docs/FEATURES.md).

## Install options

### The one-line installer

On a 64-bit Linux server (Ubuntu 24.04 is the supported target) as a user with `sudo`:

```sh
curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh
```

It installs the **latest published release**: it downloads the release bundle, verifies it against the
release's `SHA256SUMS` (and the cosign signature when `cosign` is installed) and only then runs it.
To read the script first, download it, inspect it and run it (see
[Inspect before running](docs/install-and-update.md#inspect-before-running)). It then offers
**quick setup** (about six questions, plus one for each area) or the full questionnaire. Answer
**n** to quick setup to choose each option yourself, each with a default you accept with Enter:

- hosting (one makerspace, several, hosting other makerspaces, or the free profile) and **Full or API-only**;
- HTTPS (plain HTTP on this computer for a trial, automatic HTTPS with your domain and a certificate
  email, your own reverse proxy, or a Cloudflare Tunnel) and file storage (bundled, or your S3 buckets);
- your organization, makerspace, sign-in options and which areas to turn on (inventory, machines,
  events, bookings, membership...), then the admin username, email and password.

It shows one summary and **changes nothing until you confirm**; then it installs Docker if needed, generates every secret, starts the services and finishes with one block: the address to open, how to sign in, and where the install log is.

- **API-only** runs just the backend, for the mobile apps and integrations, with no website
  container: answer **2** at the frontend question or add `--frontend api-only`
  (`curl ... | sh -s -- --frontend api-only`). It needs HTTPS.
- **Windows:** see where the installer runs in [Quick install](docs/hosting/quick-install.md). `setup.ps1` is
  only a developer helper, not an installer.
- `sh -s -- --dry-run` checks the host and shows the plan without installing anything;
  `--version X.Y.Z` (or `SPACEWORKS_VERSION=X.Y.Z`) installs a specific release; `--uninstall` removes
  the services and keeps your data; `--help` lists every option.

You need a 64-bit (x86_64 or arm64) machine with at least 2 GB of RAM with 2 GB of swap space (4 GB of RAM recommended, and 3 GB more for the Events virus scanner) and 10 GB of free disk, and internet access to `github.com`, `api.github.com` and `ghcr.io`. Run the same command again later to open the menu: **update** (it backs up the database first), **change areas**, **roll back** and more. An older version is never installed over a newer one. A GitHub Actions runner on your server can deploy each new release automatically.

| Read this | When you want to |
| --- | --- |
| [Quick install](docs/hosting/quick-install.md) | What the installer needs, asks and accepts, and the menu when you run it again |
| [Setting up Space Works](docs/setup-for-makerspaces.md) | A plain-language walkthrough, no technical background needed |
| [Install and update](docs/install-and-update.md) | Every installer question, forks, manual setup, automatic deploys, Windows |
| [Self-hosting guide](docs/self-hosting.md) | The production reference: HTTPS, the control plane, backups, environment |
| [Recovery after an update](docs/update-recovery.md) | Restore a database dump or inspect a failed deployment |

After install, open `/` to find or open your makerspace. Equipment has its own **Inventory** page. The staff console is at `/admin`, the API at `/api`, and the superadmin-only Django control plane at `/control/` (never exposed on the public port by default; installer option 6 turns web access to it on or off later, see [Setting up Space Works](docs/setup-for-makerspaces.md)).

**Running from source** for development: `./scripts/dev.sh up --build` starts the whole stack in Docker
with live reload, `./scripts/dev.sh test` runs the backend tests against disposable services and
`./scripts/dev.sh e2e` runs the browser tests. See [DEVELOPMENT.md](.github/DEVELOPMENT.md).

## Hosting

Space Works is built to be **self-hosted inside the makerspace, on your own server**. [Choose your hosting](docs/choose-your-hosting.md) compares every shape side by side. The supported shapes are:

- **One server with Docker Compose** (the installer's default): app, PostgreSQL, Redis, Silo object
  storage, Celery worker and beat, and optional automatic HTTPS with Caddy.
- **API on your server, website elsewhere** such as Netlify, with HTTPS on both sides and the required
  origin, cookie, tenant-domain and storage settings.
  See [split deployment](docs/README-HOSTING.md#split-deployment-backend-on-your-server-frontend-on-netlify).
- **Free, no open ports (Cloudflare Tunnel)**: an always-free VM or a home server, with R2 and Resend; the installer's HTTPS option 4.
  See [free hosting behind Cloudflare](docs/hosting/cloudflare-free.md).
- **Cloud providers and Kubernetes**: provider recipes and their operational contracts are in the
  [hosting overview](docs/deploy/cloud-overview.md) and the [Helm guide](docs/helm.md). Full host
  defaults remain unchanged; the cloud and free profiles are explicit opt-ins.
- **Hosting other makerspaces (optional)**: any install can run spaces for other groups, with plans,
  per-space limits and subdomains, switched on by the superadmin. See
  [Plans and hosting other makerspaces](docs/self-hosting.md#plans-and-hosting-other-makerspaces-optional).
- **A space on a neighbour's install**, then an approved, encrypted export onto your own server when
  you are ready. See [moving a makerspace](docs/README-HOSTING.md#moving-a-makerspace-onto-its-own-server)
  and the [account portability contract](docs/account-portability.md).

Keep a scheduler: production uses Celery beat, while the cloud profile uses cron. The retired all-in-one image is unsupported. [Recovery](docs/update-recovery.md) is separate from updates. The [hosting guide](docs/README-HOSTING.md#hosting) covers first-run generated credentials and the details.

User guides are in the in-app **Help** centre and the [role manual index](docs/USER-MANUALS.md). For deployment work, use the [operator manual](docs/operator-manual.md), [logging and audit guide](docs/logging-and-audit.md) and [audit action reference](docs/audit-action-reference.md). The [switch-off reference](docs/MODULES-OFF.md) explains every module and capability, retained data and re-enabling.

## Architecture

```mermaid
flowchart LR
  browser([Browser or app]) --> web["Website<br/>React 19 · Vite"]
  web --> api["API<br/>Django 6 · DRF"]
  api --> db[("PostgreSQL 16")]
  api --> redis[("Redis")]
  api --> s3[("Silo / S3<br/>private evidence")]
  worker["Celery worker + beat"] --> db
  worker --> out["Email · chat · push · webhooks"]
  redis --> worker

  classDef core fill:#006E63,stroke:#142C2A,color:#FFF4E8
  classDef service fill:#FFF4E8,stroke:#006E63,color:#142C2A
  class api,web core
  class db,redis,s3,worker,out service
```

The website is a thin client over an API built from deep modules. Two rules hold the system together: **one workflow module owns every request state transition**, and **one availability module owns all quantity math**, so stock can never go below zero and every handover is audited the same way. Every query for staff is scoped to a makerspace through the access-control module.

**Stack:** Django 6 + DRF · React 19 + Vite 8 + Tailwind CSS 4 + TypeScript (TanStack Query v5) · PostgreSQL 16 · Celery + Redis · Silo (S3-compatible MinIO fork) · django-unfold admin · drf-spectacular / OpenAPI. Delivered as two Docker images (`spaceworks-backend`, `spaceworks-frontend`); everything else is official upstream images. Read [ARCHITECTURE.md](ARCHITECTURE.md) for request flows, tenancy and the module map.

## API

Every endpoint is documented in OpenAPI. A running deployment serves the in-app API reference at `/docs/api/reference`, ReDoc at
`/redoc/` and the schema at `/schema/` (Swagger UI answers at `/docs/` on the API server itself); the versioned API lives under `/api/v1/`. To connect another
system, start with the [API guide](docs/api-guide.md), then the [API client protocol](docs/api-client-protocol.md) (scoped, signed clients) and
[signed webhooks v2](docs/webhooks-v2.md). Printers and label printers use the
[device protocol](docs/device-protocol.md); branded phone apps use the [mobile integration guide](docs/mobile-integration.md).

## Roles and access

Access is per makerspace and per action. The platform **Super Admin** is global; each makerspace has
ten fixed built-in roles:

| Role | Scope |
| --- | --- |
| **Space Manager** | Makerspace administration, settings, staff and domain workflows |
| **Inventory Manager** | The whole inventory: catalogue, stock, units, QR labels, loans, evidence and audit; no machines, staff or settings |
| **Machine Manager** | Machines, service, maintenance and usage within assigned machine types |
| **Event Manager** | Events and registration workflows |
| **Booking Manager** | Resources and reservation workflows |
| **Handover** | Issue accepted requests/direct handouts, return tools, upload evidence and collect completed jobs |
| **Technician** | Assigned repair jobs, scheduled maintenance and machine service state |
| **Shop Manager** | The shop: products, stock, orders, the front desk and cash-ups |
| **Fundraising** | Donations, campaigns, sponsors and donation receipts for non-profit spaces |
| **Member** | Community services without staff management actions |

Space Manager and Member each stand alone; the other eight combine. One person has one account; staff
roles are added to it, and staff always use two-step sign-in. Organizations can grant actions across
linked spaces without conferring membership. Staff roles, invitations and machine scope are covered in [Roles & access](docs/README-HOSTING.md#roles--access).

## Design system

Space Works follows the [Space Works design system](https://spaceworks-labs.github.io/SpaceWorks-Design-System/),
which this repository carries as the `design-system/` submodule (at 1.0.0 pinned to commit `27a91b2`, two commits after its v2.5.1 tag), and the
[Space Works brand v1](docs/brand/): neutral first, accent second, and one bold moment per layout.

| | Colour | Hex | Used for |
| --- | --- | --- | --- |
| <img src="docs/readme/swatch-deep-ink.svg" width="48" height="24" alt="" /> | Deep Ink | `#142C2A` | Text, structure and depth |
| <img src="docs/readme/swatch-warm-cream.svg" width="48" height="24" alt="" /> | Warm Cream | `#FFF4E8` | Canvas and breathing room |
| <img src="docs/readme/swatch-maker-teal.svg" width="48" height="24" alt="" /> | Maker Teal | `#006E63` | Primary actions, links and focus |
| <img src="docs/readme/swatch-workshop-orange.svg" width="48" height="24" alt="" /> | Workshop Orange | `#FF7447` | Emphasis, with an ink label; never text |
| <img src="docs/readme/swatch-citron.svg" width="48" height="24" alt="" /> | Citron | `#DFFF8F` | Fresh fields and short tags |
| <img src="docs/readme/swatch-sky-blue.svg" width="48" height="24" alt="" /> | Sky Blue | `#B5CDFF` | Supporting information |
| <img src="docs/readme/swatch-warm-yellow.svg" width="48" height="24" alt="" /> | Warm Yellow | `#FFD447` | Small highlights |

- **Type.** Gilroy ExtraBold for headings, Outfit for text; Unbounded for one short accent per layout. GitHub controls
  Markdown body fonts here; the app loads the approved fonts.
- **Logo.** Use the supplied logo masters in [docs/brand](docs/brand/) as they are; never rebuild them.
  Dark horizontal layouts use the supplied [reversed horizontal master](docs/brand/lockup-horizontal-reversed.svg), including its outlined wordmark.
- **Voice.** Clear, warm and specific.

## Documentation

| Read this | When you want to |
| --- | --- |
| [Documentation index](docs/README.md) | See every guide, grouped by task |
| [Features](docs/FEATURES.md) | See everything Space Works does today |
| [Module reference](docs/MODULES.md), [choosing modules](docs/choosing-modules.md) and [how features connect](docs/FEATURES-INTERCONNECTIONS.md) | Developer gates, module lifecycle, setup choices and every link between modules |
| [Self-hosting](docs/self-hosting.md) and [advanced configuration](.github/ADVANCED.md) | Run it in production |
| [Events programme guide](docs/events/README.md) | Run hackathons, mentoring and volunteering with optional programme features |
| [1.0.0 notes](docs/release-1.0.0.md), [upgrade](docs/upgrade-to-1.0.0.md) and [security verification](docs/security-summary-0.12.0.md) | Review changes, update steps and verification status (includes the unpublished [0.11.0 candidate](docs/release-0.11.0.md)) |
| [Environment reference](docs/environment-reference.md) | Look up an environment variable |
| [Development](.github/DEVELOPMENT.md) | Run from source and run the tests |

## Roadmap

Ongoing work is focused on reliable, backup-first self-hosting from published releases, stable workflows
across the full module set, and continued accessibility, mobile, reporting and resilience work. Broader
hardware integration (CNC controllers, door access) is further work. See the [roadmap](docs/future-work.md)
and [GitHub issues](https://github.com/SpaceWorks-Labs/SpaceWorks/issues).

## Contributing

Space Works is a collaborative project for the makerspace community, and **contributors are very
welcome**: code, docs, translations, or just running it at your space and reporting what is rough.

- [Report a bug or suggest a feature](https://github.com/SpaceWorks-Labs/SpaceWorks/issues/new/choose).
- Branch from `dev` (`feature/<short-slug>` or `fix/<short-slug>`) and open your pull request against
  `dev`. `main` is production; only [@Shaan-Shoukath](https://github.com/Shaan-Shoukath) merges to it.
- Found a security issue? Report it privately as described in the [security policy](.github/SECURITY.md),
  not in a public issue.

Read the [contributing guide](.github/CONTRIBUTING.md) and the [code of conduct](.github/CODE_OF_CONDUCT.md)
before your first pull request. **No CLA is required**: by opening a pull request you agree your
contribution is offered under the project's AGPL-3.0-or-later licence (inbound = outbound).

## Licence

Space Works is **free and open source software**, licensed under the
[GNU Affero General Public License v3.0 or later](LICENSE) (`AGPL-3.0-or-later`). In plain language:

- You can use, study, change and share it, for **any** purpose, commercial or noncommercial.
- If you share it, or a modified version, you share the source under the same licence.
- **If you run a modified version and let users interact with it over a network**, you must offer
  those users the corresponding source code of your modified version too.
- It comes with no warranty.

See [NOTICE](NOTICE) for attribution and third-party licences. The self-hosted fonts keep their own
licences (see `frontend/public/fonts/LICENSES/`) and are not covered by the AGPL.
