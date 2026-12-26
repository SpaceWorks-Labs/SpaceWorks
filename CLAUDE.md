# CLAUDE.md

Guidance for Claude Code (claude.ai/code) when working with code in this repository.

> **This file has two names, and they must stay byte-identical.** `CLAUDE.md` and `AGENTS.md` are the *same
> document* under the two filenames the tooling looks for — Claude Code reads the first, Codex and
> other-model agents (GPT, Gemini, Copilot, Cursor) read the second. **Any edit to one must be copied to the
> other in the same commit**; `diff CLAUDE.md AGENTS.md` must print nothing, and that emptiness is the drift
> guard. Do not let them diverge into a "full" and a "summary" version: `AGENTS.md` was once a hand-written
> short mirror and silently rotted for months, still routing state transitions through the tombstoned
> `apps/printing/workflow.py`. One document with two names cannot rot in only one of them.

> **This file is orientation; the reference material lives in five sibling docs.** Order here: what the
> system is, the two architectural rules, the state machine, tenancy, the Hard Rules, the engineering
> conventions, the standing rules for working in the repo, then routers into the reference docs.
>
> - **`docs/INVARIANTS.md`** — the long-form load-bearing "do not regress" rules, read **per area, on
>   demand**. The "Invariants" section below is the index of which section to open.
> - **`docs/SOURCE-MAP.md`** — what each backend app and frontend directory owns.
> - **`docs/DEV-WORKFLOW.md`** — program state, worktrees,
>   the test harness and the dev stack and isolated test runner. Read it **before starting a build**.
> - **`docs/PROJECT-STATUS.md`** — what exists today: control plane, security posture, installer, releases.
> - **`docs/PROJECT-HISTORY.md`** — the condensed changelog.
>
> All five were split out when this file crossed the harness's memory-file size limit; **nothing was
> dropped in the move**, and none of them has an `AGENTS.md`-style twin — both names of this document point
> at those same paths, so edit them in place. Rules an agent must obey without knowing to look them up stay
> *here*; the siblings hold what you consult on purpose. When changing a shipped feature, prefer
> `git log`/`git blame` for its history and `docs/INVARIANTS.md` for the rules you must not break.

## What This System Is

A multi-tenant system for managing community hardware loans across makerspaces. The central concern is
**traceability of physical handovers**: every issue and return must produce evidence (QR scans + photos +
remarks + audit log). Photo bytes may expire under the configured retention policy, while immutable photo
metadata, remarks, scans and audit history preserve the durable accountability trail. Public users
browse and request; when self-checkout is enabled they may also issue/return eligible QR tools after
authentication (or, without member accounts, a confirmed contact) and evidence upload. Staff physically issue reviewed requests and direct handouts according
to action scope.

## Architecture: Concepts That Span Multiple Modules

UIs are thin clients over an API server composed of deep modules; Telegram carries notifications and
verified private account-link proofs, never workflow decisions. Two architectural rules are load-bearing and easy to violate if you only read one module:

1. **The Request Workflow Module is the single source of truth for state transitions.** The web admin
   panel, the guest-admin app and the `/control/` review page must all route through the *same* workflow
   service — never mutate `HardwareRequest.status` directly. **Chat is not a decision surface**: the
   Telegram accept/reject buttons and their callback route were removed, so there is no bot path into the
   state machine to keep consistent any more. Re-introducing one means going through the workflow module,
   never the database.

2. **The Inventory Availability Module owns all quantity math.** Reserve / issue / return / mark-lost all
   flow through it. No other module computes available/reserved/issued counts. The invariant "availability
   never goes below zero" lives here.

### Module responsibilities

- **Auth & RBAC** — enforces the role/action matrix AND makerspace scoping on every query.
  **One account per person (#63, release 2 U-A1):** staff roles are a STAFF-TRACK membership on
  the person's account (`MakerspaceMembership.track` = `community` | `staff`); the superadmin is a
  separate platform account; `account_kind="staff"` survives only for inert retired/merged shells.
  Identity questions go through `accounts/staff_identity.py` (`is_person`, `has_staff_role`,
  `actor_ids_for`, `require_staff_mfa`), never `account_kind`/`staff_makerspace`. The default
  membership manager is community-only; staff authority reads `staff_tracks`. The account split is
  gone everywhere: one sign-in door (`POST auth/login`, username + password) issues person or
  platform tokens, staff routes are admitted per request, staff roles are granted to existing
  people or by emailed invitation, recovery is person or platform only, and a native staff grant
  is a step-up on the person fixed to one space (platform native grants stay forbidden).
  Accounts `0032_account_context` is a development-data role reset, never an authorized
  live-authority migration. Resource helpers and organization delegates are the person's.
  Super Admin is global; each makerspace has ten fixed built-in `MakerspaceRole` instances: Space Manager, Inventory
  Manager, Machine Manager, Event Manager, Booking Manager, Handover, Technician, Shop Manager, Fundraising and Member. No custom roles or role
  editing. A membership holds a primary role plus combinable additional roles; Space Manager and Member
  must each stand alone, and the other eight combine. Authority is the union of the valid role set's actions. Machine Manager reach is
  assigned per person by machine type; no type links means no machines, and a type covers machines added
  later. Space Manager is exempt. Inventory Manager covers the full hardware lifecycle but not printing,
  staff or makerspace settings. Also blocks restricted/suspended users. Interface:
  `can(actor, action, resource)`, `scope_by_makerspace(actor, query)`.
- **Request Workflow** — owns the state machine, emits audit logs, triggers Telegram alerts, coordinates
  inventory reservation/issue/return.
- **Inventory Availability** — quantity math + asset status for QR-tracked tools.
- **QR Code & Box** — generates/resolves/revokes QR codes, assigns boxes to requests, tracks scan history.
- **Evidence Photo** — issue/return photo metadata, immutable once attached, linked to actor + request + QR
  scans; private object bytes may expire under the evidence-retention policy and are never public. Attached
  rows are never deleted; only a post-marker presign proven `unconsumed` may be removed by the separate,
  default-off abandoned-upload cleanup (**Abandoned-upload cleanup** in `docs/INVARIANTS.md`).
- **Check-In API Client** — **RETIRED** (`73a480c`, Part M7). `apps/checkin/` no longer exists and there is
  no `CHECKIN_MODE` setting. Requester identity now comes from authenticated member accounts, so there is no
  external verify dependency left to fail safe on.
- **Notifications v2** — transactional personal envelopes/outbox, per-makerspace channel configuration
  with encrypted credentials, provider-proven endpoints and per-category channel selections with email
  fallback. Space Managers configure channels; personal choices cannot grant tenant authority. Mandatory
  mail and email-only authentication proofs keep their rules. Member JWTs reach exactly six personal
  route shapes; chat OAuth completes only through authenticated challenge verification. SMS uses
  Twilio; WhatsApp uses Twilio or Meta under independent default-off modules.
  Sender history, durable STOP/suppression, BSUID correlation, segments and analytics live in this
  pipeline; duplicate addressed workers are inert. Platform sending requires explicit operator and
  tenant opt-in. Per-device native push belongs to envelope deliveries, independently of the inbox
  module. Sending activation and destructive retirement remain held pending replay sign-off
  (`docs/notification-reconciliation-rollout.md`). Contract and remaining integration limits:
  `docs/notification-contract.md`; actual adapter coverage: `docs/notification-coverage.md`.
- **Telegram Integration** — sends per-makerspace room alerts and verified personal messages.
  **Outbound for decisions.** The secret-authenticated webhook accepts only private `/start` account-link
  proofs and accept-and-ignores every `callback_query`; no message carries an inline keyboard.
  `setWebhook.allowed_updates` must include `message`. Rooms use the contract bot token when configured.
- **Public profiles and presence** — opt-in `/<handle>` publication is separate from the member
  directory. The `presence` module owns member/guest check-in and the privacy-controlled `/m/<slug>/now`
  display. Self check-in requires an enabled, configured geofence and an in-range reading; staff can
  check people in without GPS. Migration `makerspaces/0096` installs presence on existing spaces;
  new spaces opt in. Shared presets are 60/120/180/240 minutes. Current-session reads expose name/
  opt-out policy even when empty; public profiles expose `viewer_is_owner`, member profiles `verified`.
  Long-form consent, display and lifecycle rules: `docs/INVARIANTS.md`.

## Request State Machine

```
draft → pending_approval → {rejected | accepted | cancelled}
accepted → issued → {partially_returned | returned | closed_with_issue}
accepted → {cancelled | expired}
```

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> pending_approval
  pending_approval --> rejected
  pending_approval --> accepted
  accepted --> issued
  issued --> partially_returned
  issued --> returned
  issued --> closed_with_issue
  partially_returned --> returned
  partially_returned --> closed_with_issue
```

The workflow module enforces *allowed* transitions only. `closed_with_issue` and the
accountability/access-restriction flow (PRD §6.5) are how lost/damaged hardware ties back to a requester's
`access_status`. `cancelled` (the requester with `loans.withdrawals`, or staff) and `expired` (an accepted
request not collected by its pickup deadline, `loans.pickup_windows`) are terminal and release the
reservation through `inventory/availability.py` (release 2, L12; #77). Machine jobs have their own
lifecycle in `machines/service_workflow*` -- see **Machines and loans depth** in `docs/INVARIANTS.md`.

## Multi-Tenancy (Makerspace Scoping)

Every domain entity is scoped to a `makerspace_id`. A makerspace owns its inventory, public URL, Space
Managers, Inventory Managers, its ten built-in role instances, Telegram group chat ID, QR
namespace, and audit-log scope. **Any list/query for makerspace-scoped staff actors must be scoped through
the Auth module** — forgetting this is a cross-tenant data leak, not just a bug. **Postgres RLS is the
backstop; Auth-module scoping stays mandatory**: generated policies (`apps/tenant_rls/`) refuse another space's
rows inside a request or job bound to a makerspace, but views must still scope every query through `rbac`
(**Row-level security backstop** in `docs/INVARIANTS.md`).

## Hard Rules Baked Into Workflows (don't regress these)

- **One account per person.** Staff roles are granted to a person's existing account as a
  staff-track row (never a separate account); nothing merges on email alone (#65); conversion
  needs the reviewed `plan_sha256` (`ACCOUNT_UNIFICATION_ACK`). Platform accounts have their own
  email recovery and host break-glass command. The superadmin is always on and is the only one
  who grants, changes or revokes the Space Manager role, in every space
  (`space_manager_superadmin_only`); never self and never the last active manager. See **One
  account per person** in `docs/INVARIANTS.md`.
- Reviewed-request hardware **cannot be issued** without both a box QR scan and an issue photo.
- Public self-checkout and staff direct handout **cannot be issued** without uploaded issue evidence and an
  eligible scanned/selected tool.
- Hardware **cannot be returned** without a return photo and a return remark/notes.
- Issued quantity cannot exceed accepted quantity without authorized workflow permission.
- **Handover is a fixed built-in staff role.** Grant `handover` on the person's staff-track membership
  through `POST /api/v1/admin/makerspaces/<id>/staff-roles/`. The role issues accepted requests, creates
  **direct handouts**, processes scoped returns, uploads evidence and collects completed machine jobs
  through the same evidence/QR/remark/audit workflow as staff. It cannot accept/reject requests, edit inventory or manage QR on its own;
  combining it with another built-in adds that role's actions. `rbac.HANDOUT_ACTIONS` defines handover-only
  console narrowing, not a grant ceiling. The `guest-admin/` **URL paths** in `hardware_requests/urls.py`
  remain the handover API surface (module key `guest_handover`); renaming them would break clients.
  Full detail: **Handover roles** in `docs/INVARIANTS.md`.
- **Who may request or self-check-out is decided by the `member_accounts` module (#80, #91).** A space WITH member
  accounts requires a signed-in account (`RequestSubmitView`; an anonymous POST is a 401): with
  **`membership` on** an active member must pass the presence, waiver and current-term checks; with it
  **off** any active signed-in account may submit. A space WITHOUT member accounts has accounts for
  **staff only**, so EVERYONE there — signed in or not, staff and organisation sign-ins included (a
  walk-in's claim session keeps its own person record) —
  requests and self-checks-out with **name, phone and email, all required**, and the email must carry a
  one-time code from `requests/email-code` (the sign-up OTP machinery, throttled and audited) before the
  request or handover exists; account-less self-checkout also needs its own switch,
  `inventory.contact_self_checkout` (#95, default off, returns always open); evidence rules are unchanged. `membership` requires
  `member_accounts` (`makerspaces/0108` repaired rows that had membership without it). That path is automatic — there is no opt-in switch (`makerspaces/0105`
  dropped the old one). Such requests are recorded against the space's inert
  `Makerspace.anonymous_requester` principal; phone and email live only in the request's scoped-PII
  encrypted contact snapshot and are staff-only, and the typed name is the borrower's public name.
  Derivation: `makerspaces/request_access.py`. Staff acceptance still reserves stock. Identity-based
  borrower history remains authenticated and owner-scoped — never match free-text email/phone. Existing
  public request-status links remain bearer-token reads.
- Sensitive browser changes (staff role-set assignments/grants, API-client management and organization
  governance/deletion) require recent, server-owned session reauthentication. Refresh never renews
  that proof; `/control/` keeps its separate MFA and reauthentication surface.
- **Staff screens always need a second factor (#62, #128 C-1/C-2).** Two-step sign-in (an authenticator
  or a passkey) is a platform rule for anyone with elevated authority, never a per-space switch; every
  staff route goes through `staff_identity.require_staff_mfa`. A person who gains a staff role without a
  factor gets ONE 3-day grace (`StaffMfaGrace`, once per person ever) with a banner at each sign-in;
  after it, staff screens refuse until they enrol, and `mfa_grace.STRICT_ROUTES` never accept the grace.
  Member features are never blocked. Per-space security settings (risk check, remembered-device days,
  staff session length and idle timeout, CAPTCHA, passkeys allowed, staff IP allow-list) are rows in
  `makerspaces/security_settings_registry.py`, written only through `makerspaces/security_settings.py`
  by that space's Space Manager or the superadmin, with recent re-auth and an audit row; a person gets
  the strictest value across their staff spaces, and a superadmin lock is a floor (tighten only, #111
  Q9). A remembered device never skips the second factor. See **Login security** and **Per-space
  security settings** in `docs/INVARIANTS.md`.
- Inventory Managers can run the full hardware lifecycle but **cannot** manage printing, staff, or
  makerspace settings.
- **Each role sees only what it manages**: list/detail/report/search/feed endpoints narrow to the
  actor's area through `rbac`, not only makerspace; `view_audit` alone never opens another area's
  report; payout money is session-only (decision 224).
- Evidence endpoints require per-makerspace `UPLOAD_EVIDENCE` plus active status; QR management also checks
  active status.
- **Every presigned upload lands on the staging key; the final object key is never client-writable.** A workflow promotes it exactly once, so an accepted evidence photo cannot be replaced through a still-valid presign. Before retention expiry, read paths — the evidence endpoint, the admin preview, and backup/tenant-migration object capture — therefore fall back to the staging key, or an uploaded-but-unconsumed photo reads as missing. A terminal expired state returns 410 and never consults storage.
- **Money owed is tracked independently of the `payments` module.** `charge_tracking_enabled`
  (`payments/availability.py`) decides whether a debt is RECORDED and has no module or credential
  clause; `online_payments_enabled` still governs the Stripe/Razorpay rail only and keeps all four of
  its clauses. The `charges.*` capability family carries tracking — `charges.enabled` is a standalone
  master switch (off = the space charges for nothing) and each domain key keeps its real DOMAIN parent,
  never a payments one (`charges.donations` is parentless by design — gifts and sponsors have no domain
  module). All seven charge seams record first and add a rail second; the sixth is the scheduled renewal
  (gate in `makerspaces/membership_renewal_charges.py`, driven by `membership_plan_services.py`), which gates independently, and the
  seventh a term staff open from the console (`makerspaces/membership_term_charges.py`, #184).
  **`payments` is now opt-in** and buys the online rail alone. A charge raised with no gateway is
  stamped `provider=unclaimed` and claimed exactly once by the first checkout that reaches a provider
  (DB-enforced). Marking one paid offline requires a `ManualSettlement` receipt — method, reference,
  received date — written in the same transaction and append-only, with corrections as `amends` rows.
- **Refund cases never move money; only a staff approval does.** A `RefundCase` is an entitlement
  (policy due or member request). `services_refund_decisions.approve_case` is the only path from a
  case to a `Refund`, under Payment -> RefundCase -> Refund locks, with subject authority (cash also
  needs `record_payment` and a receipt). Rules: **Refund cases** in `docs/INVARIANTS.md`.
- **The payment LEDGER is permanently core; only the RAIL is separable.** `apps.payments`
  (Payment, ManualSettlement, reconciliation, member history, receipts, reports) can never be
  tombstoned — a deployment that cannot read or settle money it is holding has lost data.
  `apps.payments_rail` owns the removable half: checkout, the native payment sheet, Connect,
  refunds, credential settings and every webhook. The `payments` MODULE key belongs to the rail,
  so tombstoning the rail drops the key. `TOMBSTONED_APPS=payments` still works and is
  translated to `payments_rail` (`separability.tombstones.RENAMED_LABELS`).
- **Tax, offline income and spending (release 2 L5).** `billing.tax` (off by default) freezes each
  charge's tax at `create_payment` (`Payment.tax_snapshot`, immutable) and numbers documents issued while
  it is on in a gapless per-financial-year series; with it off every document and number is exactly
  release 1. `billing.maker_checker` makes a second `record_payment` holder confirm every OFFLINE
  settlement (never refunds, expenses or payouts; no self-confirm). Every money-out movement goes through
  `payments.ledger_api.record_expense`, which is ALWAYS recorded -- `finance.ledger` hides only screens and
  reports -- and each area's manager sees only that area's money through `payments.finance_scope`.
  No code path moves money without a staff decision: claims, capture flags, disputes and the gateway
  poll record and flag, never refund.
- **Pending payments travel in a portable dump.** A single pending row used to refuse the whole
  dump; that is gone, because money owed is now recorded by default and the refusal made a dump
  impossible for any space keeping a ledger. Three things replace it: the preflight refuses a
  pending row with a **live rail** (hosted session OR native intent), the projection clears every
  provider handle on pending rows exactly as on terminal ones, and the capture records a
  `money_fingerprint_sha256` that **publication revalidates** — refusing with `money_drift` if the
  source settled or raised a debt after the freeze, since the artifact cannot be merged forward.
- **The member dashboard is gated on the `membership` module** (off by default): request
  history, returned-item history, membership fee plus outstanding-per-currency, and a notices
  feed, all served by the one `membership`-gated activity endpoint. Its notices are **derived
  from the member's own rows**, never from `notifications.Notification` — that table is
  makerspace-wide with no recipient and one shared `read_at`. **Payment visibility is NOT behind
  that gate**: `member_may_see_own_charges` admits a live account that owns a charge here —
  including a restricted or suspended one, since paying is how a restriction clears (decision 260
  G-1) — and holds no membership, so an account-only loan borrower can read and pay their own debt;
  a former member, also a REVOKED one, sees and pays their own old charges in the same way
  (decision 2382), but gets no member page, refund request or new purchase, and paying never
  revives the membership; an inactive account is still refused.
- **A paused (suspended) or read-only space is refused in ONE place** (#185): `space_controls.write_policy`,
  called from the source gate's single `_assert_gate_state`, which every tenant write already passes. Never
  add a per-view or per-task check. The live platform superadmin is admitted there and audited (#195,
  `superadmin_bypass`), and reads a paused space through the one admission in `makerspaces/servability.py`
  (`admit_superadmin`); everyone else is refused. Money a payer already sent still settles in every state, and a new
  fan-out sweep is skipped in read-only unless its operation is listed in `READ_ONLY_OPERATIONS`. The
  managed-hosting limiter (`MANAGED_PLANS_ENABLED`, #187A) is off by default and must change nothing while
  off: every hook checks the switch before any query. See **Superadmin space controls** in
  `docs/INVARIANTS.md`.
- Evidence photo **rows** and QR scan records are **immutable**; audit logs are **append-only**. Evidence retention may delete every final and staging object version only after the configured window, but it does not update or delete the retained `EvidencePhoto` row.
- **Attached evidence is never deleted.** The only photo UPDATE is the one-way `consumption_state → consumed` mark (`evidence/consumption.py`) every consuming workflow makes in its attachment transaction; legacy and imported rows are `legacy_unknown` and never eligible. Abandoned-upload cleanup (deployment switch **and** tenant opt-in, both default off) may delete only an old `unconsumed` presign with no inbound FK and no consumption audit, through an exact-ID GUC the trigger re-checks against a permanent, FK-free `EvidenceAbandonedUploadReceipt`. Receipts can never be deleted, reserve their object key against tenant-import reuse, and keep re-deleting both keys every 360 minutes (720 after a failure) across source `MIGRATED_OUT` and tenant purge. The staging/final-key rule above is unchanged.
- **The public card check (`/verify/c/<token>`) never shows the desk QR or any holder extra**, shows
  the holder's name and photo only with their opt-in, answers every hidden case with the same 404, and
  marks revoked or expired cards as not valid. A card scan only identifies; it never signs anyone in. No
  card route charges a fee. Detail: **Member cards, ID programmes and event cards** in `docs/INVARIANTS.md`.
- Public inventory must never expose: storage locations, box IDs, QR codes, scan history, evidence photos,
  requester history, or hidden counts. Public visibility is governed per-item by `is_public`,
  `show_public_count`, and `public_availability_mode` (`exact_count | status_only | hidden`).
- **Maintenance, To-Buy, warranty and repairs are capabilities under each parent, not modules**
  (#97, #128 C-9): `machines.*`, `bookings.*` and the parentless `inventory.*` family, each its own
  switch. The `maintenance` and `procurement` module keys are retired — never reintroduce them. A
  switched-off folded route answers 404 and its rows are kept; purging them is a separate
  superadmin `/control/` action, per parent. New features join their parent as capabilities.
- **Every module setting is written through `settings_authority.assert_setting_write`** (#101,
  #128 C-11), never a bare `manage_makerspace` check: the Space Manager always; a module manager
  only with a per-person grant and never past an SM lock; the Inventory Manager always for rental
  timing. Security and finance settings are never delegated. The Space Manager switches modules
  on and off (data kept); limit-gated installs on the managed platform and every purge stay
  superadmin-only. Full rules: **Settings authority** and **Folded modules** in
  `docs/INVARIANTS.md`.
- **Money owed is priced through the pricing kernel** (#84, #85, L15): every charge seam and every
  preview asks `payments.pricing.quote()` for the amount, never a stored constant, and the quote is
  frozen on the charge (`Payment.pricing_snapshot`). Preview = charge: a price that moved since the
  quote returns 409 `price_changed`, and nobody is charged more than they were shown. With nothing
  configured everything is free (the release-1 price columns still apply); a total of 0 raises no
  `Payment`. A fee waiver is append-only and never reverses a paid charge without a staff-approved
  `RefundCase`; a damage or lost charge needs the return photo; a booking awaiting approval keeps the
  price quoted at request. A price drop after people paid only offers staff-approved refund cases
  (`charges.price_drop_refunds`, L24); a price rise never charges anyone more. Full rules: **Pricing**
  and **Price-drop refunds** in `docs/INVARIANTS.md`.
- **The shop's stock moves only through the availability module** (`inventory/availability_shop.py`,
  re-exported by `inventory/availability.py`): never below zero or below live holds, every change an
  append-only `ShopStockMovement`. Every sale is one ledger `Payment`; shop refunds go only through a
  refund case. See **Shop** in `docs/INVARIANTS.md`.

> The machine-scoping program (`MANAGE_MACHINES` per person by machine type, the Machines console, procurement and dashboard
> narrowing) is documentation of an invariant, not a workflow rule, and lives under **Machine scoping** in
> `docs/INVARIANTS.md`.

## Engineering Conventions (apply to all code written here)

- **Every edit to this file must be made to BOTH `CLAUDE.md` and `AGENTS.md`, in the same commit.** They are
  one document under two filenames; `diff CLAUDE.md AGENTS.md` must print nothing. `docs/INVARIANTS.md` has
  no twin — both names point at that one path, so edit it in place.
- **Follow the global Claude config.** The gated workflow in `~/.claude/CLAUDE.md` (Stages 1–6, the
  mandatory review/QA gates) governs all work in this repo. Repo-specific rules below add to it; they do
  not override it, except that the stages which name Codex are done by Claude agents while Codex is off
  (see "Working in this repo").
- **Document every API endpoint in Swagger / OpenAPI.** Every route in the API surface (PRD §14) must have
  an OpenAPI spec entry — request/response schemas, auth requirements, and error responses. Keep the spec in
  sync with the code; an undocumented endpoint is incomplete.
- **Keep files modular — target ~200 lines per file, hard ceiling ~300.** One clear responsibility per file.
  When a module file grows past the target, split it (route handlers, validation, and service logic in
  separate files). The deep modules in §12 are logical boundaries, not single files. **Established split
  pattern:** when an app's `views.py`/`serializers.py`/`admin.py`/`services.py` outgrows the ceiling, split
  classes/functions into domain submodules (`views_*`, `serializers_*`, `admin_*`, `services_*`) and keep
  the original file as a **thin re-export barrel** (explicit `from .submodule import (...)`, never
  `import *`) so `from app.views import X` and `views.X` keep resolving; for `admin.py` the barrel must
  still import the admin submodules so the `@admin.register` side effects fire. **The ceiling is enforced on what you touch.**
  **CI enforces it too:** the `rules` job of the Checks workflow runs `scripts/ci/check_rules.py`
  (`python scripts/ci/check_rules.py` locally) over tracked, non-migration, non-test, non-generated files in
  `backend/apps`, `backend/config` and `frontend/src`. Django loads `config.settings`, which assembles
  the domain settings sections in order. The line-ceiling allowlist is empty.
  No backend or frontend source file may exceed 300 lines. `backend/tests/` is exempt from the ceiling.
  **Split an over-ceiling file in its own commit before adding to it**, and when splitting one that other
  modules import from, check for guards pinned to its path: `tests/makerspaces/test_tenant_servability_guard.py`
  pins two function *bodies* to `accounts/rbac.py` by `(path, function)`, and
  `tenant_migration/authority_guards.py` pins whole *files* via `AUTHORIZATION_SOURCES` (the list itself
  lives in `tenant_migration/authority_sources.py`) — the latter goes silently blind rather than failing
  if you move code out from under it, so list every new sibling there.
- **Production-level code, not prototype code.** Validate all inputs at the boundary, handle external-service
  failure explicitly (especially outbound integrations — Stripe, Telegram, SMTP, object storage — fail safe,
  never crash a request flow), use structured logging, return consistent typed error responses, and never
  leave `TODO`/stub auth or scoping in a merged path. Every state-changing endpoint must emit its audit log
  entry (PRD §11). Honor the immutability/append-only and makerspace-scoping invariants as enforced code,
  not convention.
- **Every user-facing literal is marked (phase 8 i18n).** Backend copy goes through `gettext` (runtime),
  `gettext_lazy` (Django field and serializer declarations) or `gettext_noop` (choice labels, display
  catalogues and email-template defaults, translated where shown with `locale_resolution.display`), with
  named `.format()` placeholders rather than f-strings. Frontend copy goes through the Lingui `t` macro, and
  dates/numbers go through `src/lib/format.ts`. Stable identifiers (audit actions, error codes, module,
  feature, report and event keys, enum values) and tenant-authored text are never translated. Both
  literal guards (`backend/scripts/check_i18n_literals.py`, `npm run i18n:check`) must report 0, and the
  two English catalogues (`backend/locale/en/LC_MESSAGES/django.po`, `frontend/src/locales/en/messages.po`)
  are regenerated in the same commit as the wording. A worker-bundled module never imports a Lingui macro.
  How-to: `docs/i18n.md`; rules: **Internationalisation** in `docs/INVARIANTS.md`.

## Learning And Explanation Contract

This repo is also being used to learn production Django, DRF, React, and TanStack Query. When making
changes:

- Explain the reason for each meaningful change in plain language, briefly but deep enough to show the
  production tradeoff.
- For small diffs, explicitly state what changed, why it changed, and what behavior it protects.
- Tie backend changes back to Django/DRF concepts (models, serializers, viewsets/APIViews, permissions,
  transactions, migrations, service modules) and frontend changes to React/TanStack Query concepts
  (component state, server state, query keys, mutations, invalidation, loading/error states, cache refresh).
- Avoid unexplained "magic" abstractions. If an abstraction is introduced, explain the repeated problem it
  removes.
- Prefer teaching through this project's real workflows: request creation, accept/reject, issue, return, QR
  scan, evidence upload, and audit log.

The goal is not just to ship code, but to understand why each production-quality decision exists.

## Working in this repo — the standing rules

**The full account — program state, worktrees, the dev stack, the isolated test runner
and every trap that has already cost a session — is in `docs/DEV-WORKFLOW.md`. Read it before starting
a build.** These are the rules you must not violate without having read it:

- **Codex is off; Claude agents do all the work (#119, 2026-10-27).** The owner reversed the Codex
  switch: every build, plan review, code review and fix is done by Claude agents, and no Codex run is
  started unless the owner asks for it again. Where `~/.claude/CLAUDE.md` sends Stage 1, 2 or 4 to
  `/run-codex`, a Claude agent does that stage instead. If the owner turns Codex back on, check
  `codex doctor` first.
- **Name Codex in a `Co-Authored-By` trailer only on work Codex actually wrote.** Attribution, not
  ceremony: this overrides the unconditional three-trailer rule in the global config, and the trailer set
  is decided per commit by who really wrote the code. With Codex off, commits carry the Claude trailer
  only.
- **If Codex is used again, never `git add`/stage before a Codex workspace-write run** — a non-empty
  index makes `apply_patch` silently fail with a misleading "read-only" error and no files written.
- **The test baseline is ZERO reds** — any failure is a NEW regression, not background noise. Run
  `./scripts/dev.sh test`; each invocation provisions its own disposable Postgres, Redis and MinIO.
  **Never run two `pytest` procs against one DB**, and never run two full suites at once (a background
  review that runs its own tests counts).
- **Never wrap `testlock.sh` in `timeout` or kill its client** (it releases the slot lock while pytest keeps running on
  that slot's DB), and never pass a bare `tests` directory; the two local lanes and memory limits are in
  `docs/DEV-WORKFLOW.md` (decisions 594, 609, 618).
- **`tests/backup` and `tests/tenant_migration` need a pg client whose MAJOR equals the server's (16),
  and the host may not have one.** `postgres_client.client_binary` resolves
  `/usr/lib/postgresql/{major}/bin` (Debian/PGDG) or `/usr/pgsql-{major}/bin` (RHEL) and otherwise
  fails closed — so on Arch, where neither path exists and `/usr/bin/pg_dump` is whatever `pacman`
  ships, every one of those tests refuses with `PostgresClientUnavailable`. That is the environment,
  **not a regression**. Use the isolated Docker test runner, which supplies the database owner and
  version-matched client rather than the dev backend's least-privilege `spaceworks_app` role.

  **CHECK WHICH TREE THE CONTAINER MOUNTS BEFORE BELIEVING ANY RESULT FROM IT.** Multiple clones
  exist; `dev.sh exec` can inspect someone else's checkout if the shared backend mounts the wrong tree.
  Confirm its mount before using it:

  ```bash
  docker inspect spaceworks-backend --format '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{"\n"}}{{end}}'
  ```

  ```bash
  ./scripts/dev.sh test tests/backup tests/tenant_migration
  ```

  This mounts the current repository into a one-off pytest container, generates both Fernet keys,
  and provisions and cleans up isolated Postgres 16, Redis and MinIO without using the shared stack.

  A historical isolated run on 2026-09-07 at `6629e60a` had **1559 passed, 0 failed** in ~59 minutes,
  proving that the host's `PostgresClientUnavailable` failures above are purely environmental.
- **All tests live in the repo, are committed and are never deleted** (decision 244): backend in
  `backend/tests/<app>/`, frontend `*.test.ts(x)` beside the code, Playwright in `frontend/e2e/`. A test for
  a feature that is not in the release is skip-marked with a reason (backend module-level `pytest.skip`
  before the imports; frontend `it.skip` or the `legacy-worktree-imports` folder that `vite.config.ts`
  excludes), never removed. Commands and detail: **Where tests live** in `docs/DEV-WORKFLOW.md`.
- **Chain every new migration off the ACTUAL leaf** — `ls backend/apps/<app>/migrations/`, never the number
  a spec quotes.
- **Every merge or push to main must bump VERSION (strictly higher semver), with matching version strings and `docs/release-<version>.md`; CI refuses otherwise.** Use `sh scripts/bump-version.sh <new-version>`; see `docs/project/release-process.md`.
- **Commits sit local and unpushed on `dev`; pushing is the owner's call alone.** Ask
  `git rev-list --count origin/dev..dev` rather than trusting a count written anywhere.
- **MERGING IS THE OWNER'S ACT ALONE — never merge a branch yourself.** This covers every merge,
  including `dev` -> `main`, a feature branch into `dev`, and a fast-forward that looks trivial.
  Prepare the merge, verify it is clean, report exactly what would land, then STOP and hand it over:
  the owner runs the `git merge` and the `git push`. This is stricter than the push rule above and
  overrides the global config's Stage-5 "merge it into `dev`" step, which no longer applies here.
- **Decisions live in `docs/decisions.md`** (with reasons; record each new one in the same commit as its code); the git-ignored `handover/` folder holds CONTINUE-HERE and TODO for the next session.
- **Use one dev stack** on :8000/:5000; `dev.sh test` creates separate disposable infrastructure
  without publishing host ports.

```bash
./scripts/dev.sh up --build       # all in Docker, live reload
./scripts/dev.sh test             # isolated pytest; default args: -q
./scripts/dev.sh e2e              # Playwright against the running dev stack
```

Public Inventory page: `http://localhost:5000/m/makerspace/inventory` (makerspace overview: `http://localhost:5000/m/makerspace`). API: `http://localhost:8000/api` — Swagger UI
at `/docs/`, ReDoc at `/redoc/`, schema at `/schema/`.

## Project Status — in `docs/PROJECT-STATUS.md`

**What exists today lives in `docs/PROJECT-STATUS.md`** — the superadmin-only `/control/` control plane and
its two gates, the U-SEC security posture (axes, throttles, CSP), the non-technical installer, the
`SpaceWorks <version>` release-title convention, per-makerspace encrypted integrations, and overall
implementation status. Read it to find out whether something already exists and how it is wired; the rules
those areas impose are in `docs/INVARIANTS.md`.

Three facts from it that bite outside their own area: the Django admin is at **`/control/`**, not `/admin/`
(that is the React staff console SPA route); superadmin operations are admin **actions routed through
the existing services** — never direct status mutation; and since release 2 **two-step sign-in is
mandatory for every staff role** (an authenticator or a passkey, a platform rule with a 3-day grace, never a
per-space switch) — staff routes go through `staff_identity.require_staff_mfa`, see **Login security** in
`docs/INVARIANTS.md`.

`/control/` is **server-only by default** (#189/#191): `config/control_plane_access.py` answers 404 to all but
loopback and the SSH tunnel unless `CONTROL_PLANE_PROXY=true`. **A new admin model needs a line in
`config/control_catalog_entries*.py`** (its sidebar section, plain title and help), and **a new `/control/`
write, action or admin page needs a row in `config/control_parity_entries*.py`** naming its web console path
or why it is host-only (#190). Both are pinned by local tests that derive the required set from the live admin.

The project lives under the **SpaceWorks-Labs** GitHub organization (renamed from SpaceWorks-HQ, #107):
the repository is `SpaceWorks-Labs/SpaceWorks` and the images are `ghcr.io/spaceworks-labs/*`; the
installer and updater switch a saved old name automatically. The native-app contract is
`docs/mobile/MOBILE-APP-PRD.md`. Release 2 is a **clean break** for the apps (one account per person):
release-1 builds must update, and an app older than `MIN_NATIVE_APP_VERSION_IOS` / `_ANDROID` is
refused with 426 `native_app_update_required`. The device protocol for machine integrations is in
`docs/machine-integrations/INTEGRATION.md`.

Stack (in use):

- **Backend:** Django 6 + Django REST Framework (`backend/`). Requires Python 3.12+.
- **Frontend:** React 19 + Vite 8 + TypeScript (`frontend/`). Requires Node 20.19+ / 22.12+.
- **Server state:** TanStack Query v5. **Database:** PostgreSQL 16 (via `docker-compose.yml`). **Admin
  theme:** django-unfold; site name via `ADMIN_SITE_NAME` (default "Space Works").
- **Styling:** Tailwind CSS 4 (CSS-first; `src/index.css` uses `@import "tailwindcss"` + `@config
  "../tailwind.config.ts"`; PostCSS via `@tailwindcss/postcss`) with CSS-variable light/dark theme tokens.
  The theme follows the OS theme until the user chooses (`frontend/src/lib/theme.ts`); the choice is
  persisted locally and an OS change is followed only while there is no choice (#77).
- **Design system:** Space Works brand guidelines v1 (`docs/brand/`) for all colour, type, logo and icons;
  UX patterns from the owner's design reference boards. Fonts (owner decision 2026-11-09, AGPL: only free/OFL faces ship): Gilroy ExtraBold 800 for headings
  and display, Outfit 400–700 for body/UI text, Unbounded for one accent per layout — never commit commercial Gilroy 400–700 files. Icons: `lucide-react`. Every screen composes one layout from
  `frontend/src/components/layouts/` inside the sidebar `AppShell` (`components/shell/`); shared UI
  primitives are exported from `frontend/src/components/ui/index.ts`.
- **API documentation:** drf-spectacular / OpenAPI (snapshot `frontend/openapi-schema.json` + generated
  `frontend/src/generated/api.ts`; regenerate both when routes/models change — spectacular needs
  `--format openapi-json`).
- **Notifications:** personal outboxes plus scoped staff rooms; Telegram, Slack, Mattermost, Discord
  and WhatsApp provider adapters. See the delivery contract for integration limits. Telegram accepts
  verified private `/start` account-link proofs only; decision callbacks are ignored and decisions
  remain in the staff console or `/control/`.

## Current source map — in `docs/SOURCE-MAP.md`

**The per-app/per-directory source map lives in `docs/SOURCE-MAP.md`** — what each `backend/apps/*` and
`frontend/src/*` directory owns, which file is the single source of truth for what, and which apps are
tombstoned. Read it when you need to find where something lives; it is a lookup table, not a rule set. Like
the other sibling docs it has no `AGENTS.md` twin — edit it in place, in the same commit as the code
that moved.

The four entry points worth knowing without opening it: `apps/hardware_requests/workflow.py` is the **only**
place request state transitions happen, `apps/inventory/availability.py` is the **only** place quantity
counts change, `apps/makerspaces/module_registry.py` is the single source of truth for module keys, and
`apps/accounts/rbac.py` is the Auth & RBAC module every scoped query must go through.

Four more facts from the 1.0.0 programme: the registry holds **36 module keys**, and the retired key `printing`
is an alias of `machine_service` (printing folded into machines, decision 340b). Every outbound HTTP call goes
through the one shared transport `apps/outbound_http.py` under the allow/deny rules in
`apps/outbound_policy.py` - never call `requests`/`urllib` directly. Frontend motion comes from the motion
tokens and `frontend/src/lib/motion` (route transitions, scroll restoration), not ad hoc CSS durations.

**Adding or changing a module key means editing `docs/MODULES.md` in the same commit** — it remains
the developer reference for each module, its gates, retained data and purge behavior. The README lists
every module with its gates, money behaviour and off-behaviour, and draws the module connection map
(decisions 630-631, which refine 601); the landing page, `/features` and the same-domain `/docs` carry
the full user-facing catalogue. A new or changed module also means a row in the README's "Every module
at a glance" table and an edge, or its removal, in `docs/FEATURES-INTERCONNECTIONS.md` and the Mermaid
map in the README and `docs/FEATURES.md`. All of these are hand-written prose over the registry facts,
so nothing regenerates them for you.

## Public availability rule (resolves PRD §5's two overlapping fields)

`public_availability_mode` is the master display switch; `show_public_count` is a safety gate for exact
counts:

- `is_public = false` → product excluded from the public list entirely.
- mode `hidden` → product listed, `availability: null`.
- mode `status_only` → `{ mode: "status_only", label }`.
- mode `exact_count` → exact `count` **only if** `show_public_count = true`; otherwise falls back to
  `status_only`.
- Status label: `available ≤ 0` or `total ≤ 0` → `Unavailable`; `available ≤ ceil(total × 0.2)` → `Limited`;
  else `Available`.

The API response is DRF-paginated (`PageNumberPagination`, page size 24): `{ count, next, previous, results }`.
This is the standing convention for all list endpoints.

## Audit + evidence conventions

- Audit writes go through `apps.audit.services.record(actor, action, ...)`. `AuditLog` is append-only in
  model methods and by Postgres triggers; state-changing services must emit entries.
- Evidence photos live in a private S3-compatible bucket (`EvidencePhoto` rows: `makerspace`,
  `evidence_type`, `object_key`, `uploaded_by`, `created_at`). Workflow records link to these rows.
- Evidence upload uses presigned upload with exact MIME binding + content-length range
  (`EVIDENCE_ALLOWED_MIME`). Upload/detail URLs are scoped by per-makerspace `UPLOAD_EVIDENCE` + active
  status (not global roles — membership-only Inventory Managers can upload/view in their makerspace).
- `AWS_S3_ENDPOINT_URL` = backend-facing; `AWS_S3_PUBLIC_ENDPOINT_URL` = browser-facing presigned URLs
  (dockerized backend needs `http://minio:9000` vs `http://localhost:9000`).
- Object keys are identifiers, not secrets — privacy is the private bucket + short-lived signed URLs.

## Invariants (do not regress) — in `docs/INVARIANTS.md`

**The long-form load-bearing rules live in `docs/INVARIANTS.md`, not in this file.** They were split out
when this file crossed the harness's memory-file size limit; **nothing was dropped in the move**, and that
document has no `AGENTS.md`-style twin — both names of this one point at that path.

They are reference material, read **per area, on demand**: before you touch code in one of the areas below,
open that section and read it. Do not read the whole document, and do not assume an area has no rules
because none are quoted here — this index is a router, not a summary.

| Section of `docs/INVARIANTS.md` | Before you touch |
| --- | --- |
| **One account per person** (and its "split-account surfaces awaiting their lanes") | account creation, kinds, shells and `merged_into`, membership tracks and managers, `staff_identity`, the merge registry, the unification migration and report, staff lifecycle, auth surfaces and delegated routes, session contexts, reset/MFA, chat identity, staff export/import, retirement and backup shells |
| **Cross-cutting invariants** | self-host vs managed SaaS and fair-use limits; `frontend_domain` and origin scoping; superadmin always on; archive/purge; archival vs member money; the two-key archive request; public borrower names; public image fields and storage accounting; rate-limit cache; object storage; the report registry; scoped PII encryption; fixed role sets; `module_registry` and opt-in modules; module install/uninstall/purge; the `email` module gate; A6 master switches; two-level capabilities; the `membership` module; payments, credentials and reconciliation; native device grants; OIDC, social, phone and login-method switches; walk-in/account-less identity; maker profiles and public handles; staff event registration; notifications v2; presence check-in and TV privacy; the colour vocabulary; the accessibility floor; console parity; managed hosting requests; per-space security settings, platform locks and superadmin PII access (expiry sweep, platform-route masking) |
| **Login security** | `accounts/login_security_contract.py` and `login_security_settings.py`, `login_codes.py`, passkeys, login risk, alerts, IP access, the staff MFA grace, `MakerspaceSecurityPolicy` storage and per-person strictest resolution |
| **Settings authority** | `makerspaces/settings_authority*.py`, `domain_settings.py`, any module-setting write, grants, locks, the rental-timing exception |
| **Folded modules** | `machines.maintenance`/`*.tobuy`/`*.warranty` and the reserved repairs keys, `folded_capabilities.py`, capability purge, module switches, report sources |
| **Pricing** | `payments/pricing/`, rate cards, item prices, member discounts, loan fee waivers, every charge seam, quotes and `price_changed`, bookings' requested price |
| **Handover roles and the retired Guest Admin** | built-in Handover and combined role sets, `rbac.HANDOUT_ACTIONS`, `is_handout_only`, the retired `guest_admin`/`print_manager` enum members and their migrations |
| **Separability and tombstoning** | `apps/separability/`, `TOMBSTONED_APPS`, `SEPARABLE_APPS`, retention vs runtime registries, adding a PII-holding model |
| **Machine scoping** | `MANAGE_MACHINES`, `machines/role_scope.py`, the Machines console, machine-service surfaces, procurement narrowing, dashboard scoping, delegated recipient rules |
| **Machines and loans depth** | the uniform machine job flow (`machines/job_*`, `service_workflow_review|board|batch|failure`), quotes and job charges, `booking_gate`, `lockout`, the downtime ledger, work orders, `makerspaces/opening_hours.py`, consumables and auto To-Buy, mark bought and vendors, loan cancel/expiry, pickup windows, the waitlist, expected-back dates |
| **Events program invariants** | `apps/events/`, registration vs presence, member history and provenance, collaborative events, host waivers, QR check-in |
| **Release 2 owner decisions on record** | where each #128 answer, the #77 answers (platform Q8 billing and Q9 org self-creation, fixed-role E1/E2, the D2/D5 keep-as-built answers) and the #161–#176 rules are written down |
| **Account deletion** | `accounts/account_deletion*.py`, self-deletion, the archive window and comeback, the 90-day purge, merged-shell scrubs, what is kept |
| **Price-drop refunds and prepaid-job difference cases** | `payments/price_drop/`, `charges.price_drop_refunds`, `machines/job_refunds.py`, the preview on every price save |
| **Repairs and technicians** | `apps/maintenance/repairs/`, issue reports and the one work order per subject, who may report, the Technician role (`work_repairs`/`run_maintenance`/`set_service_state`) and its coverage, quotes |
| **Machine sessions** | `machines.sessions`, metered start/stop (member QR, staff, device), auto-stop, session charges |
| **Public stats page** | `/m/<slug>/stats`, its sections, period and the small-number suppression |
| **Shop** | `apps/shop/`, `inventory/availability_shop.py`, the Shop Manager, desk sales, cash-ups, guest checkout, shop refunds |
| **Paid ticketing v2 and venue fees**, **Donations, sponsors and calendar sync**, **Applications, review stages, attendance, crew and check-in lists**, **Judging extras, hackathon money, staff lists and the gallery** (subsections of the Events program) | event orders, seats, add-ons, series passes, venue fees; `payments/donations/`, sponsors, 80G receipts, iCal feeds; `events.applications`, review stages, crew; finalists, rounds, prizes, entry and team fees, native event-role grants |
| **Row-level security backstop** and **Per-space key rotation** | `apps/tenant_rls/`, the RLS GUCs and capabilities, the runtime-role contract, `encryption/rotation.py`, search keys, publishable-key rotation |
| **Per-space analytics** | `apps/analytics/`, the `analytics` module, `view_analytics`, the per-space read-only Postgres login, the curated views (`docs/analytics-views.md`), Metabase embedding |
| **Backup, restore and tenant migration** | `apps/backup/` (platform-key-only deployment archives, the single-component deployment manifest, no recipients/custody/`backup` module; per-space backup and restore: nightly one-space raw slices, preview/confirm/apply with identity ids, the safety backup, the `/control/` console), `apps/data_export/`, `apps/tenant_migration/` (one-shot `--recipient` tenant exit), the deployment recovery gate, the source gate lock protocol, archive projection |
| **Organization accounts and organization-derived authority** | `apps/organizations/`, `OrganizationMembership`, the rbac org branch, `resolve_scope` vs `scope_by_action`, the auth payload `source` field, `EventOrganizer`, org purge scoping |
| **API client scopes and the protected-route registry** | `apps/apiclients/scope_registry*.py`, `legacy:v1`, unknown-route denial, target resolution, the system check, the HMAC signed message and nonce namespace. The client-facing protocol is written up in `docs/api-client-protocol.md` |
| **Member cards, ID programmes and event cards** (and its **Google Sheets import source** subsection) | `apps/card_designs/`, `apps/id_programmes/`, `events/id_cards*.py`, member cards, card designs and approval, the public card check, door scans, wallet passes, card fonts and photos; member and ID-programme imports from a public Google Sheet |
| **Internationalisation** | the locale registry, `config/locale_*.py`, the locale middleware order, `preferred_locale`/`default_locale`, who renders in which language, email-template defaults vs edited rows, the two literal guards and catalogues, the Lingui runtime, `src/lib/format.ts` |
| **Container / deployment invariants** | `Dockerfile`, the compose files, Celery beat, MinIO/CORS, browser-facing storage URLs, production compose defaults, the opt-in `/control/` proxy route and SSH-tunnel listener (`CONTROL_PLANE_*`, `scripts/apply-settings.sh`) |
| **Refusals, admission fences, notifications and control-plane coverage** | the events runtime admission fence (`events_admission_required`), refusal status codes (403/404/409 `invalid_transition`/503 `storage_unavailable`), the Retry rule, any notification producer or default (mandatory security mail, quiet hours, failure alerts), `/control/` ModelAdmin coverage, README/landing/`/docs` split (decisions 571-623) |
| **Card engine: one document, one renderer, certificates included** | `apps/card_designs/` layout, rendering, templates and fonts, the certificate layers and the v2 compat renderer (`certificate_compile.py`, `rendering_certificate.py`, `events/certificates/shared_render.py`), `CERTIFICATE_SHARED_RENDERER`, the golden fixtures and the TS twin |
| **Unit scope reaches money and reports**, **Member groupings and grouping-scoped staff**, **Who can use** | `apps/groupings/`, staff limited to some groups or units, narrowing in money and reports, the who-can-use policy |
| **Guest passes**, **Guest-pass integration**, **Minors, volunteer credit, the join funnel and organization bookings** | guest and day passes, borrowing on a pass, guardian consent, volunteer hours, joining a space |
| **Durable member answers**, **Tests / quizzes on the form engine**, **Member skills and projects** | `apps/member_answers/`, `apps/forms_quiz/`, the skills directory and showcase |
| **Account profile photo and member card photo review**, **Account-owned activity history** | profile and card photos and their review, what an account keeps of its own history |
| **Membership pause, space notice board and lost and found**, **Community workflow additions** | membership freezes, notices, lost and found |
| **Machine access** | who may use a machine: grants, quizzes and open-to-all |
| **Addressed messaging channels**, **Public pages, shared handles and owner builders** | SMS, WhatsApp and device push to a person; public pages, handles and the page builder |
| **Explicit managed and free deployment boundaries**, **Quotas never block settling or recording money** | managed and free profiles, limits and quotas |

Every section is listed in the table of contents at the top of `docs/INVARIANTS.md`; look there when no row here fits.

Two rules are repeated here because they bite outside their own area: **a new model must be classified in
`apps/data_export` and have its `accounts.User` FKs decided, or the drift guards refuse the build**, and
**`select_for_update()` cannot be combined with `select_related()` across a nullable FK** — Postgres rejects
it outright.

## Condensed changelog — in `docs/PROJECT-HISTORY.md`

**The condensed changelog lives in `docs/PROJECT-HISTORY.md`** — one line per shipped batch, newest first,
from the release-2 lanes (2026-11) back to the first production deploy (2026-06-19). It was split out with the
invariants when this file crossed the harness's memory-file size limit; nothing was dropped. Like
`docs/INVARIANTS.md` it has no `AGENTS.md` twin — both names of this document point at that one path.

Read it when you need to know **when and why a feature landed**, or which decisions were considered and
dropped (per-destination Telegram bot tokens; SAML and per-makerspace auth credentials). The rules those
batches introduced are in `docs/INVARIANTS.md`, not there. For implementing commits and per-file history,
use `git log --oneline` / `git blame`.

## Key References in the PRD

- Roles & permission matrix: §4
- Core workflows (request → accept → issue → return → restrict): §6
- Data model (entities + fields): §13
- API surface (public / auth / admin / guest-admin / telegram routes): §14
- App/dashboard navigation tree: §15
- MVP vs. later scope: §16
- Behaviors that must be tested: §17 (test external behavior, not implementation)
- Unresolved decisions: §18 — **resolve relevant open questions before implementing the affected area** rather than guessing.
- **PRD notes — owner decisions that override the PRD text:** §4.4 "an admin cannot accept their own
  personal request unless also superadmin" is **DROPPED** (#75e, no code check exists or is wanted);
  §4.4/§9 Telegram accept/reject is reversed (outbound-only, 2026-08-31); public requests need an
  account only where the space has member accounts (#80, revising #75f). Detail in `docs/INVARIANTS.md`.
