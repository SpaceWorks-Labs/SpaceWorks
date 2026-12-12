# How the features connect, edge by edge

[Features](FEATURES.md#how-features-connect) and the [README](../README.md#how-modules-connect) draw one map of how
Space Works modules connect. This page explains every line on that map: what flows along it, which module owns the
code, what happens when the module upstream is off or removed from the build, and which switch controls it.

**How to read "off".** A module is *off* when a space has not installed it. It is *tombstoned* when the operator
removes it from the build (`TOMBSTONED_APPS`, see [MODULES-LIFECYCLE](MODULES-LIFECYCLE.md)). The module checks in
the code (`module_enabled`) treat a tombstoned module as off, so every edge below goes quiet in both cases. An
edge going quiet never breaks the module on the other end: it keeps working on its own and keeps the data it
already has.

**Source of truth.** The `requires` edges come from `backend/apps/makerspaces/module_registry_catalog.py`; the
capability parents from `backend/apps/makerspaces/capability_definitions*.py`; every other edge is a cross-module
import or gate that the file cited under it enforces. Paths are under `backend/apps/`. Line numbers are left out on
purpose, because they drift; search the named function.

```mermaid
flowchart LR
    accounts["member_accounts"]
    membership["membership"]
    mobile["mobile"]
    presence["presence"]
    tv["Public TV screens"]
    loans["Requests and loans"]
    avail["Inventory availability"]
    qr["QR and boxes"]
    evid["Evidence photos"]
    events["events"]
    reimb["event_reimbursements"]
    orgs["Organizations"]
    bookings["bookings"]
    machines["machines and machine_service"]
    shop["shop"]
    gifts["gifts and sponsors"]
    ledger[("Charges ledger")]
    rail["payments rail"]
    notif["notifications"]
    email["email"]
    chans["chat, SMS, webhooks"]
    audit[("Audit log")]
    membership ==>|1| accounts
    mobile ==>|1| accounts
    reimb ==>|1| events
    loans -->|2| avail
    qr -->|3| loans
    evid -->|4| loans
    orgs -.->|5| events
    events -.->|6| loans
    events -.->|7| machines
    events -.->|8| bookings
    machines -.->|9| bookings
    membership -.->|10| bookings
    shop -.->|11| events
    presence -.->|12| events
    loans & machines & bookings & events & membership & shop & gifts -->|13| ledger
    ledger -.->|14| rail
    loans & machines & events & membership & ledger -.->|15| notif
    notif -->|16| email
    notif -->|17| chans
    loans & machines & bookings & events & membership & ledger -->|18| audit
    tv -.->|19| presence
    tv -.->|20| machines
    tv -.->|21| events
```

Numbers on the lines match the sections below. Thick arrows are hard requirements, solid arrows are always-on
links, dashed arrows exist only while both ends are on.

## 1. Requirements: `membership` and `mobile` need `member_accounts`; `event_reimbursements` needs `events`

- **What flows.** Nothing at run time: this is an install rule. A member plan, a card or a device grant has to
  belong to an account, and a reimbursement has to belong to an event.
- **Owner.** `makerspaces/module_registry_catalog.py` (`requires_modules`), checked by
  `makerspaces/module_registry_validation.py`.
- **Upstream off.** Installing the dependent module installs its requirement with it
  (`module_install.py`, `with_dependencies`); the registry's `dependents_of` names what depends on a module before it
  is taken away.
- **Switch.** The module keys themselves. `member_accounts` is the only opt-out module that is on by default.

## 2. Requests and loans -> inventory availability

- **What flows.** Reserving, issuing, returning and marking lost go through one module, so available, reserved and
  issued counts are never computed anywhere else and never go below zero.
- **Owner.** `inventory/availability*.py` (for example `availability_requests.reserve_for_request` and
  `issue_items`), called from `hardware_requests/` (`admin_workflow.py`, `handover_workflow.py`).
- **Upstream off.** Not applicable: both ends are core modules and cannot be switched off.
- **Switch.** None. The per-item rules (`is_public`, `show_public_count`, `public_availability_mode`) only change
  what the public sees.

## 3. QR and boxes -> requests and loans

- **What flows.** A reviewed request cannot be issued without a scan of its box QR. The scan record is kept and
  immutable.
- **Owner.** `boxes/` (`Box`, `BoxScan`), used by `hardware_requests/handover_workflow.py`,
  `direct_loan_workflow.py` and `direct_loan_returns.py`.
- **Upstream off.** Not applicable: `scanner` and `qr_management` are core.
- **Switch.** None for issue. Printing batches of labels is the separate `qr_print_batches` module; core QR issuance
  stays in the scanner and item pages when it is off.

## 4. Evidence photos -> requests and loans

- **What flows.** An issue photo (and a return photo with a remark) is required before a handover completes. The
  workflow marks the photo consumed in the same transaction that attaches it, after which the row cannot change.
- **Owner.** `evidence/` (`consumption.mark_consumed`), called from `hardware_requests/handover_workflow.py`,
  `direct_loan_returns.py`, `direct_loan_workflow.py` and `problem_report_workflow.py`.
- **Upstream off.** Not applicable: `evidence_uploads` is core. Photo bytes may expire under the retention policy;
  the metadata, remarks and scans stay.
- **Switch.** The per-space evidence retention window. There is no switch to skip evidence.

## 5. Organizations -> events

- **What flows.** An organization can organise an event, and its public page lists the events it organises.
  Organization authority is separate from makerspace roles and never makes someone a member.
- **Owner.** `events/organizer_models.py` (`EventOrganizer`) and `organizations/public_catalog.py`.
- **Upstream off.** Organizations are a platform concept with no module key, so there is no per-space "off". The
  event side needs the `events` module.
- **Switch.** The `events` module. The authority rules are in `INVARIANTS.md` under "Organization accounts".

## 6. Events -> loans

- **What flows.** A loan can be tied to an event (`EventLoanContext`) and shows on the event's equipment desk.
- **Owner.** `events/models_loan_context.py`, read by `events/equipment_desk.py`.
- **Upstream off.** With `events` off the event side is gone; loans stay ordinary loans.
- **Switch.** The `events` module (the loan side, `public_inventory`, is core).

## 7. Events -> machines

- **What flows.** A machine job or session can be logged against an event (`MachineEventLink`).
- **Owner.** `events/models_machine_use.py` and `events/machine_use_eligibility.py`.
- **Upstream off.** With `events` off the "for which event" picker returns no events (the eligibility check reads
  `module_enabled(..., "events")`); the machine work itself is unchanged.
- **Switch.** The `events` module.

## 8. Events -> bookings

- **What flows.** An event can request a venue booking, and staff record a decision on it. A venue fee is checked
  against existing bookings for a clash.
- **Owner.** `events/models_booking_decision.py`, `events/booking_decision_access.py` (requires both `events` and
  `bookings`) and `events/venue_fees.py`.
- **Upstream off.** If either module is off the decision routes refuse; events and bookings each keep working.
- **Switch.** `events` and `bookings`; the venue fee is also under `events.venue_fees`.

## 9. Machines -> bookings

- **What flows.** Machine time can be booked as a bookable space of kind "machine". Starting a session checks the
  booking, and a machine under repair refuses new bookings that overlap the repair window.
- **Owner.** `machines/booking_gate.py` and `bookings/models_spaces.py` (kind `machine`).
- **Upstream off.** The gate is inert while `machines.time_booking` or `bookings` is off; bookings keep working for
  rooms and benches, which are written not to need the `machines` module.
- **Switch.** `machines.time_booking`.

## 10. Membership -> bookings (and machine hours)

- **What flows.** A membership plan can include booking hours and machine hours per term. A booking consumes them
  before it is priced, and a reversal gives them back.
- **Owner.** `bookings/included_hours_ledger.py` (`applies` needs both modules; the machine pool also needs
  `machines`).
- **Upstream off.** Inert: no included hours exist, and bookings are priced as usual.
- **Switch.** The `membership` and `bookings` modules (and `machines` for the machine pool).

## 11. Shop -> events

- **What flows.** A shop order can be collected at an upcoming public event. It is an ordinary shop order and shop
  charge, never an event charge.
- **Owner.** `shop/checkout.py` and `shop/event_offers.py`.
- **Upstream off.** With `events` off there are no events to pick up at; pickup at the space still works.
- **Switch.** `shop.event_pickup` (default off).

## 12. Presence -> events

- **What flows.** A person checked in as "attending an event" shows the event title, and the equipment window for an
  event checks presence.
- **Owner.** `presence/display.py` (status `attending_event`, needs `events`) and `events/equipment_window.py`
  (uses `presence/guard.py`).
- **Upstream off.** With `events` off the event title is not shown on the roster or screen; check-in itself is
  unchanged.
- **Switch.** `presence` and `events`.

## 13. Everything that takes money -> the charges ledger

- **What flows.** Every priced thing writes one `Payment` row through `create_payment`: loan deposits, late, rental,
  damage and lost fees; metered machine sessions and priced jobs; paid bookings; event tickets, registrations,
  venue fees, entry fees, teams and deposits; membership dues, terms, renewals, admission fees and guest passes;
  shop sales; donations and sponsor charges. `SUBJECT_DOMAINS` maps each subject to its domain.
- **Owner.** `payments/services.py` (`create_payment`, the only creation point), `payments/availability.py`
  (`charge_tracking_enabled`, `SUBJECT_DOMAINS`) and one seam per area (for example
  `hardware_requests/loan_charges_common.py`, `machines/job_charges.py`, `bookings/service_payments.py`,
  `events/orders_checkout.py`, `makerspaces/membership_payments.py`, `shop/gates.py`,
  `payments/donations/gates.py`). The ledger itself (`apps.payments`) is permanent core.
- **Upstream off.** The ledger has no module key, so it cannot go off. If the area module is off, nothing in it can
  raise a charge; charges already recorded stay readable and settleable.
- **Switch.** `charges.enabled` (master) and the domain's `charges.<domain>`. Recording a debt needs only those two:
  no module clause and no payment credentials. Turning a switch off stops new charges and never erases a debt,
  receipt or refund.

## 14. Charges ledger -> the online payments rail

- **What flows.** A hosted or native card checkout for a charge. Without a rail the charge is stamped
  `provider=unclaimed` and claimed once by the first checkout that reaches a provider.
- **Owner.** `payments_rail/` (checkout, native sheet, refunds, webhooks) behind `online_payments_enabled`
  (`payments/availability.py`), which needs the `payments` module, `payments.enabled`, `payments.<domain>` and saved
  credentials.
- **Upstream off.** No new checkout. Owed money is still recorded, and staff can settle it by hand with a
  `ManualSettlement` receipt (method, reference, received date), which is append-only.
- **Switch.** The `payments` module and its capabilities. `payments.machines` also needs `machine_service`.

## 15. Workflows -> notifications

- **What flows.** A staff inbox notice when something happens: requests and loans, machine jobs, events, membership
  and money. Notices are a side effect of a workflow that already ran; they are written after the transaction
  commits and never block it.
- **Owner.** `notifications/emit.py` (`emit_notification`, which does nothing unless the `notifications` module is on
  and the alert's own source module is on) and the producers under `integrations/` (`notification_catalog*.py`,
  `notification_resolution.py`). The inbox side is `notifications/inbox*.py`.
- **Upstream off.** If the source module is off its alerts are not written. If `notifications` is off the inbox and
  emitters stop, and event broadcasts refuse (`events/broadcasts.py` needs `notifications` and `email`).
- **Switch.** `notifications` plus the per-event preferences. Security mail ignores optional preferences; see
  [Notifications](architecture/notifications.md).

## 16. Notifications -> email

- **What flows.** The email leg of a notice or a transactional message.
- **Owner.** `integrations/dispatch.py` and `integrations/dispatch_policy.py` (`email_module_blocks`).
- **Upstream off.** With `email` off, space mail is recorded as skipped. Account recovery, new-device and security
  mail and the overdue `return_reminder` are on the exempt list and still send (`EMAIL_MODULE_EXEMPT`).
- **Switch.** The `email` module and `email.sender_identity`.

## 17. Notifications -> chat, SMS, WhatsApp and webhooks

- **What flows.** The same notice to a room or number the space configured. Telegram is outbound only.
- **Owner.** `integrations/dispatch_channels.py` (`channel_module_blocks`) and the per-channel senders under
  `integrations/`.
- **Upstream off.** Each channel is its own module; a channel that is off sends nothing and keeps its saved
  credentials.
- **Switch.** `telegram`, `slack`, `mattermost`, `discord`, `sms`, `whatsapp`, `webhook`.

## 18. State changes -> the audit log

- **What flows.** One append-only `AuditLog` row for every state-changing action, with actor, makerspace and target.
- **Owner.** `audit/services.py` (`record`), called from `events`, `makerspaces`, `payments`, `hardware_requests`,
  `machines`, `bookings`, `shop`, `organizations` and the rest. The table is append-only in the model and by
  Postgres triggers.
- **Upstream off.** Not applicable: the audit log is not a module. A module that is off writes nothing because it
  does nothing.
- **Switch.** None. See the [audit action reference](audit-action-reference.md).

## 19, 20, 21. Public TV -> presence, machines and events

- **What flows.** A paired screen shows "here now" (presence), "machines now" (machines) and the events calendar
  (events), plus an announcement and optional public stats, hours, inventory and sponsors. It shows only what the
  public page already shows a logged-out visitor.
- **Owner.** `presence/display_state.py` (here now), `presence/public_feed.py` (`machines_now` returns `None` while
  `machines` is off; `calendar_events` returns `None` while `events` is off) and `presence/models_display.py`.
- **Upstream off.** That panel is left out and the others still show. With `presence` off every screen route
  refuses; history is kept.
- **Switch.** `presence` and its `presence.public_display` capability (off by default); `display.anthias_push` for
  Anthias players.

## Not on the map on purpose

- **Reports and analytics** read the ledger and each module's rows but raise nothing. A module that is off hides its
  reports. See [monitoring and analytics](monitoring-and-analytics.md#reports-and-analytics-by-module).
- **Devices** (printers and label printers) report back through the normal workflows; they add no new module link.
- **Tenant isolation.** Every edge stays inside one makerspace. The only things that cross spaces are the
  organization authority in section 5 and the explicit space-to-space tools (transfers, API clients, moves), which
  have their own guides.
