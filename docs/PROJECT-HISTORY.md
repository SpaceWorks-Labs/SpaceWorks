# SpaceWorks — condensed project history

> **This is the history half of `CLAUDE.md` / `AGENTS.md`.** It was split out to keep that file
> short; nothing was dropped in the move. It has no `AGENTS.md`-style twin —
> both names of that document point at this one path, so edit it in place.

## Condensed changelog (newest first — full detail in `git log`)

- **2026-12-24 to 2026-12-31 — Final fix rounds for 1.0.0 (not released; release gates not run).** Fixes from further
  review and persona rounds in events, payments, members, accounts, machines, backup and moving a space, and the
  installer. What people notice: a 1 MiB request limit (10 MiB on upload routes), one shared check before a handover,
  what is still open shown before an area is switched off, late delivery of mail that stays true, and security
  improvements. Details in the [1.0.0 notes](release-1.0.0.md).

- **2026-12-23 — Audit fixes, second round, and the documentation set for 1.0.0.** Fixes from line-by-line and
  screen audits across accounts, events, payments, lending, machines, members, messaging, hosting and the web app,
  with German translations beside English (commits `4d9cae5b9` to `a7a51ef56`; later fixes are one commit each).
  Every backend app and frontend feature folder gained a README, operators gained [runbooks](runbooks/README.md),
  and tests now check that the engineer documents match the code.

- **2026-12-18 — Audit fixes, first round.** Fixes grouped by area: core accounts and API clients, money, events,
  operations, data export and hosting, remaining apps, tests and the web app with a new API schema (commits
  `8ab4d9f5c` to `15129345d`).

- **2026-12-14 — EP-14 fx/lim lanes.** Restored box quota enforcement under the tenant lock, defaulted locked tenant writes to concealment, added audited renewal credit recovery and event sponsor management, queued private report exports, added module uninstall previews and purge controls, and wired in pre-1.0 repair, explicit release rollback and dev mail capture.

- **2026-12-02 -- 1.0.0 coverage programme (decisions 1139-1240).** The edit-flow guard (`tests/flows/test_edit_flow_coverage.py`, backend and frontend) now
  reports every route's states, roles and tenancy cells covered or reasoned N/A, and the citation-relevance gate (`test_citation_relevance.py`, ratchet at 0 per module)
  rejects a cited test that never touches its route. The sweeps found and fixed real product breaks: body-text existence oracles (`accounts/bare_lookup.get_or_bare_404`,
  plus a central DRF handler rewrite of Django's default miss text), the source-cutover HTTP self-deadlock (`SELF_LOCKING_HTTP_ROUTES`), events GETs that 500ed without a
  read admission, retired-machine writes that answered 2xx (now 409 `machine_retired`), and the event notice delivery fix: attendance rounds, invite updates, broadcasts and
  order reminders had no admission in their Celery workers and never sent, now run under `notice_admission.run_admitted` (1237). Sweep discovery flags can no longer run
  under `FLOW_GUARD_RELEASE`. The rules are in INVARIANTS (**Coverage-programme contracts**, **Self-locking HTTP routes**); OpenAPI gained the new 409s.

- **2026-11-20 -- Feature lanes (decisions 949, 959-962, 966) catalogued.** Card Studio canvas editor (canvas tools, elements, text, pictures, colour tools,
  brand kit and logo maker, front and back, duplex print), member groupings, smart groups and grouping-scoped staff with a per-space activity page, plan payment
  modes and renewal conditions with answer-change audit, one-message reminders with new kinds and per-space wording, public page builder sections and safe video
  embeds, the free Cloudflare Tunnel hosting option, Supabase and Firebase member sign-in, and the unified Requests hub are now listed on the features page and
  the landing page, in the 1.0.0 notes, in project status and in the help articles. No new module key: groupings are the `membership.groupings` and
  `membership.grouping_scoped_staff` switches. The README is deliberately unchanged (decision 601).
- **2026-11-18 -- 1.0.0 defect-wave docs (decisions 664-708).** INVARIANTS (**Refusals, admission fences ...**) gains the
  order of refusals (a module/feature `SurfaceOff` 404 before the 593 local-standing 403, `gate_local_action(before=)`),
  the owner-first switch registry, `runtime_admission.standing_read`, and a new subsection on tenant days
  (`CalendarDateRange`/`range_days`, UTC evidence accounting day), serializer input bounds
  (`MaxItemsValidator`) and the three concurrency fixes. Release notes, changelog and the upgrade guide list the
  switched-off-first answers, timezone-correct reports, input caps, the backup-quarantine acknowledgement fix, the
  printer-binding 500 fix and the volunteer-import description fix.

- **2026-11-18 -- 1.0.0 release notes (wave 653).** `docs/release-1.0.0.md`, `docs/upgrade-to-1.0.0.md` and
  `CHANGELOG.md` gain the late additions: notifications everywhere (mandatory security mail, quiet hours, failure and
  quota alerts, operator wording), the refusal and Retry rules, the events runtime admission fence, charge tracking
  independent of the payments rail, space-local-day guest-pass and machine-service counters, optional superadmin
  two-step sign-in, install-time sign-in choices, GitHub member sign-in, installer option 6 for control-plane access,
  area-based setup and the 136-article help centre. The upgrade guide's migration table is brought to the current
  leaves (accounts 0065, integrations 0060, makerspaces 0158, notifications 0014, operations 0018, shop 0008).

- **2026-11-15 to 2026-11-17 -- 1.0.0 census/defect wave docs (decisions 571-623).** Rules made permanent in
  INVARIANTS (**Refusals, admission fences, notifications and control-plane coverage**): the events runtime admission
  fence (`500 events_admission_required`, strict scope, event-id staff routes 403 vs makerspace-id 404), refusal codes
  (local staff without the action 403, refused state change 409 `invalid_transition`, strict-empty 400 `invalid`,
  superadmin 404 parity, `503 storage_unavailable`), the Retry rule (5xx/429/no response only), the notification rules
  (mandatory security mail, quiet hours, failure cooldown/escalation, quota warnings, no self-notification of a
  maker-checker action, refund approved only after provider acceptance, `card_issued`), one generated contract per
  `/control/` ModelAdmin, and the README/landing/`/docs` split. `docs/architecture/notifications.md` gains the defaults
  table; DEV-WORKFLOW gains the two local test lanes and memory limits (609/610/618/619).

- **2026-11-05 -- release 2 docs pass (ACC-final folded in).** CLAUDE.md/AGENTS.md, INVARIANTS and the
  sibling docs brought to the combined release-2 tree: one account per person, nine built-in roles, staff
  two-step sign-in and the per-space security rows, the pricing and shop Hard Rules, the OS-following theme,
  the SpaceWorks-Labs names (#107) and the mobile clean break. INVARIANTS gains
  **Release 2 owner decisions on record**: every #128 answer, the #77 answers (platform Q8 billing out of
  scope; Q9 org self-creation kept as built; D2 and D5 kept as built with the Helm chart unpublished; E1/E2
  confirmed) and the #161-#176 product rules. `docs/machine-integrations/INTEGRATION.md` is new; the
  report-builder notes folded into `docs/SOURCE-MAP-REPORTS.md`.

- **2026-11-05 -- release 2 r2-submit-content, submission stages (#177-#180).** The organiser sets what a
  hackathon submission takes (files and links, files only, links only, presentation; required link kinds,
  min/max files, max links, file families, size, video hosts, custom fields) per STAGE, from presets (Single
  submission, Idea -> Final, Idea -> Prototype -> Final, Hardware build, Design sprint, Full pipeline,
  Ideathon, Case competition). Each stage has its own window, late policy, resubmission mode, extensions and
  triage, and may end in a shortlist gate on the finalists engine. Rounds judge a chosen stage, the gallery
  shows the final stage, the entry fee is due from a chosen stage and travel grants can require a stage, a
  shortlist or the finals. Phase 2 adds released judge feedback, promoting the next team after a
  withdrawal, judge reminders, a push-after-deadline signal, early public stages and a stage funnel.
  Every existing event became one "Submission" stage with today's rules.

- **2026-11-05 -- release 2 ID-card gaps (M7-M9, P19-P28).** In-browser photo crop everywhere a card photo
  is taken; staff photo capture with the holder's consent; optional server photo clean-up UI; card email as
  PDF or PNG (holder's choice); the organisation approval level written from the space's approval-levels
  panel, plus programme/event levels that can be cleared; Saved-details prefill on programme joins; the
  door scanner accepts cards; the badge designer gains redo, a long-name preview, a versioned design file,
  A6 landscape and custom stock; the printed-card view draws the design in the browser and the public
  check page follows the verify screens.

- **2026-11-05 -- release 2 GAP2, machines, maintenance and accounts gaps (#65, #100, #102, #141,
  #142 OQ-6/OQ-12).** Maintenance cost (machine logs, schedules, work orders, item and room runs) posts a
  `maintenance` expense to the L5 ledger per area, so Booking and Machine Managers see their maintenance
  spend; maintenance `0006` adds `SubjectMaintenanceLog.cost`. Due-soon and overdue reminders for item and
  room maintenance (`inventory.maintenance_reminders`, `bookings.room_maintenance_reminders`, default on).
  Machine jobs carry an at-risk flag from "needed by" (never reordering), the staff queue board drags to
  reorder (move buttons kept), and job files preview in the browser (STL/OBJ/3MF mesh, G-code toolpath,
  DXF drawing, SVG) through the private signed URL. The other account's passkey proves an account merge
  (`account-merge/<id>/passkey-options`), and the staff enrolment screen adds a passkey in place.

- **2026-11-05 -- release 2 GAP crew lane (#128 C-36, E2-f, AN-c1, L6 member UI).** Mentor Desk works on
  any event (drop-in help and office hours without teams; `events.mentoring` no longer needs hackathons),
  the crew chip on event ID cards, tickets and badges, opt-in Saved-details catering prefill on crew
  sign-up, a Crew section for event pages, L21a application stages in the event funnel, and member
  screens to buy a series pass, transfer a ticket and change its type.

- **2026-11-05 -- RP-3 donations reports (gap lane, after L18).** Finance-only reports for campaign
  progress, pledges (active, missed, paused, cancelled) and sponsor perks due or fulfilled, plus the
  `finance-donations` ledger area; per space, organization-excluded, never a donor name, contact or PAN.
- **2026-11-05 -- release 2 gap RP-5, repairs reports.** A repairs/technician report family (open and
  overdue work orders, technician workload, repair time per area, parts used), each narrowed to the
  viewer through the L16 repairs authority; `ReportDefinition.alternate_actions` admits the area managers
  beside the Technician. Tenant-local, unschedulable, organization-excluded.
- **2026-11-05 -- release 2 L25, per-space Metabase analytics (#163B).** New module `analytics` (off by
  default) and action `view_analytics`. Each space gets a read-only database login over 26 curated,
  versioned views (catalogue version 1), pinned to its space by L8's fixed-role RLS seam; the superadmin
  gets one platform-wide login. Metabase dashboards embed in the console through ten-minute signed URLs.
  Secrets encrypted, password shown once, every credential act audited. See [analytics views](analytics-views.md).
- **2026-11-05 -- release 2 L22, the per-space shop (#128 C-7, #129, #135-#137).** A new top-level
  module `shop` (owner exception to #97) with fourteen optional switches: a catalogue of consumables,
  kits and merch with variants, stock kept only by the inventory availability module (holds, sales,
  returns, write-offs, an inventory consumable link, bundle kits), online orders for pickup at the space
  or an event (signed-in or guest with an emailed code; the rail with `payments.shop`, else pay at the
  desk), the front-desk POS (cash, UPI, card on an external terminal; one transaction with its receipt),
  cash-up with the two-person check, returns and uncollected orders through refund cases, per-product
  tax classes with HSN, low-stock To-Buy drafts, receipts at 80 mm and A4, shop reports, and the new
  built-in Shop Manager role. Every sale is a `shop_order` Payment in the ledger.
- **2026-11-05 -- release 2 L20, the in-app help centre (#128 C-31).** A help centre for everyone at
  `/help` with role-gated guide articles (members, each staff role, operators) and Help links on staff
  screens; makerspaces `0127` turns it on for existing spaces. Known gap: the member sign-in screen has no
  "Forgot password?" link (the reset page is `/reset-password`).

- **2026-11-05 -- release 2 L21b, judging extras and hackathon money (#128 C-37..C-39, #173).** Finalists
  and per-round judging settings, score-next/progress/outliers, per-event hackathon email switches (off for
  new events), prize payouts recorded through the ledger, an entry fee and leader-pays team registration,
  saved staff views with filtered CSV, gallery search and awards, and native event-role grants
  (`POST auth/device/event-grant`, `session_authority=native_event`) so judges, mentors and crew can use
  their desks in the apps.

- **2026-11-05 -- release 2 L21a, applications, review stages and crew (#128 C-32..C-36).** Applications for
  any event (`events.applications`) with review stages, attendance confirmation and re-accept; paid places
  are charged after confirming; "free the place on No" is a per-event switch; event crew and custom
  check-in lists.

- **2026-11-04 -- release 2 L24, price-drop refunds and prepaid-job difference cases (#163A, #171).**
  A price lowered after payment previews and opens one staff-approved `price_drop` refund case per
  paid, not-yet-used booking, ticket, prepaid job or membership term (`charges.price_drop_refunds`,
  off by default); the Space Manager or a finance admin approves. A member cancelling a prepaid job
  before it starts opens a `job_cancelled` case, and a prepaid job cheaper than its quote a
  `quote_difference` case (always on with machine charging). Nothing refunds automatically; a rise
  never charges more (payments/0036).
- **2026-11-04 -- release 2 L18, donations, sponsors and calendar sync (#94, #96, #128 C-14).** A donation
  page per space with campaigns and funds; anyone gives (signed in, or a guest confirmed by an emailed
  code) as one `donation` Payment (never taxed, may have no account) in the ledger's `donations` area,
  online when `payments.donations` is on, else settled offline; desk gifts; monthly/quarterly/yearly
  pledges that raise one charge per period (no card stored, never back-charged); optional 80G receipts
  with the donor PAN always encrypted; sponsors with tiers, perk checklists, sponsorship charges and an
  opt-in sponsor wall on Pages and the event page. Gifts go back only through staff-approved refund
  cases. Calendar sync adds switches on the booking and event feeds, a shift feed, one combined personal
  feed and a public listed-events feed.
- **2026-11-04 -- release 2 L6, paid ticketing v2 and venue fees (#69, #71, #94, #128 C-20, #169).**
  Multi-ticket orders (one `event_order` Payment, one registration per attendee claimed by signing in),
  checkout seat holds, tiers, pay-what-you-want, group and hidden tickets, promo limits and a booking fee,
  add-ons with event-local stock, series passes, transfers and type changes, desk collection, a per-event
  refund override that only gets more generous after the first sale, venue fees charged on publish,
  `orders:read`, and calendar invites plus the ticket PDF in confirmation emails. Every refund is a
  staff-approved refund case.
- **2026-11-04 -- release 2 S-B, login doors, unusual sign-ins and security alerts (#62, #66, #128 C-2,
  #157, #162(3)).** Staff signing in with Google, Apple, GitHub or OIDC still pass their factor (web and
  device); provider proof is members-only. `mfa/verify` takes `factor` (totp, recovery, passkey with
  `webauthn`, email_code) and challenges report `purpose` and `factors[]`; re-authentication intents never
  complete a sign-in. The unusual-sign-in check (new device, new /24 or /64 network, three failures in an
  hour) steps password sign-ins up with the person's factor or an emailed code (never VERIFIED; fail-open
  without mail); remembered devices (`sw_device` cookie, native `device_trust`), `auth/devices`. Security
  alerts (new device, password change, factor change, lockout) with a single-use fragment-token "this
  wasn't me" that signs out everywhere and disables the password, keeping factors. `app_version` on the
  social and phone native completions; retention, deletion and the subject export for the new rows.
  accounts `0054` lets a staff device grant follow any primary method (the 0041 check still said password).

- **2026-11-04 -- release 2 L8, the row-level-security backstop and per-space key rotation (#120, #128
  C-25/C-26).** New `tenant_rls` app: Postgres RLS policies generated from the data-export classification
  refuse another space's rows inside a request or job bound to a makerspace (report-only with a warning on
  owner-role installs; the app always starts). Per-space key rotation, emergency re-key and search-key
  rotation from `/control/`, and publishable-key rotation with a grace window
  (`PUBLISHABLE_KEY_ROTATION_GRACE_HOURS`, default 72).

- **2026-11-04 -- release 2 L13, Google Sheets as an import source.** Member and ID-programme imports read a
  public Google Sheet (CSV export) through an SSRF-pinned fetch with the upload caps, and apply only the
  sheet that was previewed (sha256 check). Switches `membership.import_sheets` and
  `membership.id_programmes_import_sheets`, off by default.

- **2026-11-04 -- release 2 L3, ID cards (#128 C-12/C-20/C-21/C-28..C-30, #132).** A card engine and
  free-canvas designer, digital member cards with a public validity check (`/verify/c/<token>`), ID
  programmes under membership, event badges and tickets that every organizer of the event edits with no
  approval, wallet passes, door scans, a card font library (cards only) and six templates. Cards carry no
  fee.

- **2026-11-04 -- release 2 U-B and S-D, staff roles on people and the security screens (#63, #65, #66).**
  Staff roles are granted to existing people (staff-track memberships) or by an emailed invitation accepted
  while signed in with a code; sessions are person or platform only; one console sign-in; `/control/`
  disable and re-enable account; the "Link your staff account" merge flow. S-D adds the staff two-step
  enrolment, known devices, login-code and "this wasn't me" screens.

- **2026-11-03 -- release 2 S-C, IP blocking, Turnstile and breached passwords (#62, #66, #110c,
  #128 C-2, #157).** `LoginIPGuardMiddleware` on every sign-in view: superadmin allow/deny rules (allow
  wins, cached 60 s, deny-self guard) and automatic blocks of one source failing against many accounts
  (/32 or /64, one fixed hour, private/proxy/short-chain sources never counted, remembered devices bypass
  auto-blocks only); `/control/` *IP rules* and *Automatic blocks*; `manage.py login_security`. HIBP
  `BreachedPasswordValidator` in `AUTH_PASSWORD_VALIDATORS` (`code: password_breached`, fail-open);
  optional Cloudflare Turnstile after failures or instead of an auto-block (`captcha_required`,
  `captcha_failed`, `turnstile_site_key` in `/api/v1/config`, CSP only when configured); per-space
  `security.captcha_on_sign_in` and `security.staff_ip_allowlist` (staff routes only,
  `staff_network_refused`); daily telemetry retention.
- **2026-11-03 -- release 2 L26, the public stats page (#170).** Settings › Public stats picks the
  sections (events, machines and printing, lending, community), their order, a fixed period and headline
  numbers; a TV mode refreshes on its own; community counts under 3 are suppressed.

- **2026-11-03 -- release 2 L23, metered machine sessions (#158).** `machines.sessions` (off by default):
  a member starts a session by scanning the machine's QR (certified and checked in), staff start, stop and
  correct sessions, and a device hook is ready for integrated machines. Billing uses the frozen hourly rate,
  per minute with an optional minimum; charges are pending until staff confirm; sessions auto-stop at the
  type's maximum, at check-out and at closing time.

- **2026-11-03 -- release 2 L19, watch-friendly push (#116, #128 C-27).** Native push payload v3 reads well
  when mirrored to a watch; `push_categories` offers only Open, Mark seen and Snooze actions;
  `mobile.watch_actions` defaults on.

- **2026-11-02 -- release 2 L16, Technician role, issue reporting and repairs (#93, #98, #102, #103,
  #128 C-3/C-4/C-5/C-6b/C-9).** The Technician is the 8th built-in role (assigned repair jobs,
  maintenance runs and service state within their coverage; no inventory, money or settings). Members
  and account-less borrowers report problems from their own loan, booking or machine job; staff triage
  them onto L12's work order, send them to in-house or outside technicians (email always, chat after a
  one-time opt-in, every send recorded), log visits, parts (stock out through availability, To-Buy for
  parts needed), quotes approved by the area manager and payouts through the ledger only. Machines,
  items, units and rooms go in and out of service (room outages block or warn bookings), and items
  and rooms get maintenance schedules. Eight per-parent switches; `maintenance/0005`, `makerspaces/0119-0120`.

- **2026-11-02 -- release 2 L12, machines and loans depth (#76, #77, #94, #140-#142).** One "Request a
  job" flow for every machine type (maker_formats-checked files, checked-in members only) with a visible
  lifecycle: needs changes, quotes priced by L15 and approved by digest (charged actual, capped at the
  quote; or prepaid), one queue order with staff reorder and urgent pin, batch runs, failure codes and
  faults (space faults re-run free at the front, member faults follow the type's failure charge), pickup
  codes, reminders and Not collected. Machine time booking and the reusable `requires_booking` gate,
  opening-hours ETAs, maintenance lockout, the downtime ledger and work orders (the one repair model).
  Consumables with automatic To-Buy, "mark bought" into the finance ledger, vendors; loan withdraw and
  pickup-deadline expiry, pickup windows, a holding waitlist and public expected-back dates.
- **2026-11-02 -- release 2 S-A, mandatory staff MFA and passkeys (#62, #66, #74, #128 C-1/C-2,
  #135 Q-A1-Q-A3, #157).** Two-step sign-in is required for every staff role, independent of the platform
  switch (now member opt-in only); `security.staff_mfa_required` retired (makerspaces 0119). A 3-day grace
  per person, ever, with strict routes that still need a factor; staff session length and idle timeout per
  space; the MFA-reset rule (superadmin always, a Space Manager only inside the rule; `/control/` action,
  `reset_mfa` host command, API); `staff_mfa_readiness`. Passkeys backend on py_webauthn 3.0.1:
  registration, passwordless sign-in, second factor, re-authentication, RP ID only from a verified origin,
  `security.passkeys_allowed`.

- **2026-11-02 -- release 2 U-C, merges and deletion on one account per person (#65, #66, #162(2)).**
  Interactive account merge (a person proves a former staff account with its password and factor, or two
  emailed codes), deletion and purge across both membership tracks, and the session-authority limit in
  rbac: native member grants and claim sessions see no staff authority.

- **2026-11-02 -- release 2 L10/L11, machine-integration foundations and backup operations (#76, #77,
  #128 C-22..C-24).** L10: `MachineTypeIntegration`, `PrinterStatusSnapshot` and the off-by-default
  `machines.integrations` routes a future device agent would use (no agent ships; see
  `docs/machine-integrations/INTEGRATION.md`). L11: backup key rotation, restore drills on a throwaway
  database, station-credential revocation after a restore and the self-host move.

- **2026-11-01 -- release 2 U-A2, one sign-in door (#63, #66).** `POST auth/login` takes username and
  password only; tokens are `person` or `platform`; the frozen auth payload carries `staff_roles`,
  `makerspaces[].tracks` and `session_authority`; two refresh cookies; native staff grants are step-ups on
  the person; every device grant was revoked at the cutover; apps older than
  `MIN_NATIVE_APP_VERSION_IOS`/`_ANDROID` get 426 `native_app_update_required`.

- **2026-11-01 -- release 2 U-D, unified-accounts portability (#128 C-18, #160).** Backup capture reads
  both membership tracks, space archives use `tenant_slice_v2`, the portable format is version 2 and carries
  staff credentials (C-18), and import decisions grant staff roles explicitly; an imported email that
  already exists refuses until the superadmin decides.

- **2026-11-01 -- release 2 S0, the login-security contract (#62, #128 C-2, #157).** The schema and
  names for passkeys, login risk, IP access and the per-space security policy, frozen before the doors were
  built; `MakerspaceSecurityPolicy` stores the per-space rows.

- **2026-10-31 -- release 2 L15, paid and free everywhere (#84, #85).** One pricing kernel
  (`payments/pricing`, `quote()`) behind every charge and every preview: per-area rate cards (free or
  paid, caps, grace, billing increments), per-item prices, loan rental at checkout or at return, staff-set
  damage and lost charges gated on the return photo, machine time AND material, hourly rooms, the one best
  member discount then an event promo, staff loan fee waivers (paid fees open a refund case), a frozen
  `Payment.pricing_snapshot`, and a public price preview with a `price_changed` digest. Switches
  `charges.pricing`, `charges.discounts`, `loans.fee_waivers` (payments/0033-0034). Kiosk, direct and
  self-checkout handouts are charged like reviewed loans.

- **2026-10-31 -- release 2 U-A1, one account per person (#63, #65, #66).** Membership tracks (`community`
  | `staff`), the identity seam `accounts/staff_identity.py`, the merge registry with system check
  `accounts.E003`, and the in-place conversion of staff accounts (accounts `0049`/`0050`, gated by
  `ACCOUNT_UNIFICATION_ACK`).

- **2026-10-31 -- release 2 L4 and L5, membership lifecycle and money (#59, #94, #100, #128 C-5/C-13/C-15/
  C-16).** L4: plan types and rules, a renewal desk, term history, fixed member numbers, records, titles,
  consent, erasure, imports as pending invitations, insights and the financial year. L5: GST/tax, offline
  claims with an optional two-person check, pay links, disputes, capture flags, the finance ledger with
  receipts and bookkeeping reports; spending is always recorded.

- **2026-10-31 -- README rewrite and plan clean-up (#148).** The README became a short overview with a
  `docs/README.md` index; plans, prompts and hand-off notes were removed from the repository.

- **2026-10-30 -- release 2 L2 and P1b B2, communications and per-space restore (#110a, #111, #113,
  #114, #144, #145).** L2: broadcasts with undo, inbox snooze and browser alerts, the organization email
  sender and invite digests. B2: one backup and restore flow for the whole platform or one space, nightly
  per-space archives, preview and confirm with re-auth, a mandatory safety backup, and restoring one space
  from a whole-platform backup; `superadmin_access_enabled` dropped.

- **2026-10-29 -- release 2 L1, the public event surface (#21 gaps 10/12, #69, #71, #73, #77).**
  Short `/e/<code>` links with a PII-free visit counter (`events.short_links`); "who can find"
  (listed/unlisted, noindex) and offline pages without a lifecycle state; online/hybrid events with a
  confirmed-only encrypted join link (`events.online_delivery`); a styled embed card behind a per-space
  allow-list; per-event share images; the ticket venue map link (X1); event report switches under the
  Event Manager's grant (DY-61); the host-space picker (DY-63); the closed-for-now banner
  (`public_site.closed_notice`, #77). Guest RSVP stays out and organisations host through an owned space.
- **2026-10-29 -- pairwise judging (release 2, lane L7; D6, #73).** A third judging mode, `pairwise`,
  behind `events.pairwise_judging`: judges answer "the one before or this one", ranked by a CrowdBT
  replay written from the paper, with conflicts, recusal, scope and >=3 coverage reused and results
  published only through the existing finalize/publish step. Pairwise comparisons count as judging
  work for judge certificates; the Tinkerspace showcase seeds a pairwise hackathon. D19's KiCad viewer
  was dropped by the owner: KiCad files stay download-only and X3 is not applicable.
- **2026-10-29 -- release 2 L17, folded modules and the settings authority (#97, #101, #128 C-8..C-11).**
  Maintenance, To-Buy and warranty became capabilities under each parent (machines, bookings, inventory);
  the `maintenance` and `procurement` module keys are retired; every module setting is written through
  `settings_authority.assert_setting_write`.

- **2026-10-28 -- P1b A/C/D and P2, superadmin always on (#110, #111, #114, #115, #123).** The superadmin
  is always on in every servable space and works in the React console as any space's Space Manager, with PII
  masked outside a 30-minute window; per-space security locks with a platform floor; dependency alerts
  closed (server-side `.xlsx` reader, `cryptography>=50`); three over-ceiling files split.

- **2026-10-27 -- P1b B1: backup teardown for "superadmin always on" (#110/#111).** Archive
  recipients, challenges, custody states, custody alarms and B1 activation are gone; every archive is
  encrypted to the platform key (backup/0030-0031). Lane E sovereign slices, delayed merge, B1 restore
  reservations and the compound restore coordinator are deleted; the deployment manifest is protocol v2
  with one readable component (backup/0032), which also makes a whole-server backup buildable on a
  deployment with no hidden space. The `backup` module key is retired (backup/0033): Space Managers see
  a read-only "Last backup" line. Tenant exit takes one-shot `--recipient` keys plus the platform key
  (tenant_migration/0013). The superadmin-access toggle has no write path; the field drop is B2.
- **2026-10-22 -- release-1 fixes.** Exactly two published images (#75a): one `spaceworks-backend`
  (Dockerfile target `release`) runs every profile, selected at start-up; the common entrypoint hands
  managed mode to `cloud_entrypoint`, host mode is unchanged (#42). **Release note (#75b): Machine
  Manager scope is per machine type** -- staff who had per-machine limits now cover all machines of
  their types. `/control/` module matrix completes missing module dependencies with a notice (MP-28);
  staff-entered machine-service jobs take an audited certification override reason (MP-96); nightly
  backups rotate 7 daily + 4 weekly (BK-09) and Space Managers get an archive-status tile (BK-17);
  lane notes untracked again (IN-26); three docs corrected to match the code.

- **2026-10-22 -- release-1 security (lane/r1-security).** The six authorization races deferred in
  `a4fa9084` now re-check authority under row lock in the service (`makerspaces/authority_lock`):
  domain verification, machine-service collect, asset/machine warranty PUT and warranty-document
  presign/finalize/delete. BK-66: the CLI tenant-archive export refuses the platform key while superadmin
  access is off. #80 (revising #75f): a space with member accounts requires a signed-in account; one without
  them takes account-less requests (name, phone, email confirmed by a one-time code), automatically —
  `makerspaces/0105` drops the old opt-in switch — and `accounts/0043` drops the last Check-In leftover,
  `external_checkin_user_id`. #75c applies notification object scope to every recipient kind. #75e
  records PRD §4.4's self-accept rule as dropped.
- **2026-10-19 -- managed hosting requests (#46-#49).** Public `/hosting` form plus invitations from
  makerspaces and organizations ("Join" only when the inviter governs the organization); email
  confirmation before review; `/control/` accept/reject and a pre-filled, re-auth-safe "Create makerspace";
  daily 48-hour delete / 90-day redaction. Platform-level, no module key, inert on self-host.
- **2026-10-18 -- mobile/integration reconciliation (its account kinds were reversed in release 2).** Member/staff/platform account kinds retained;
  native staff require password/MFA/attestation and fixed tenant; deletion/restore stay member-only.
  Personal envelopes incorporate SMS, Twilio/Meta WhatsApp and mobile sender/consent/STOP/BSUID
  protections. Push uses envelope-owned device children; reports read canonical/mapped history and
  the frontend uses consolidated channels. The former Meta missing-module blocker is resolved.
  Destructive integrations 0043 and sending activation remain held pending replay sign-off.

- **2026-10-17 — account split (reversed in release 2 by one account per person).** Separate member/tenant-staff/platform identity, kind-bound auth and browser contexts, audited admin-issued staff lifecycle, shared chat binding and credential-free tenant staff transport; purge/backup shells preserve signed audit actors.

- **2026-10-17 — personal notification delivery.** Transactional envelopes/outbox, encrypted
  per-space channel configuration, provider-proven connections, multi-select category choices and
  email fallback; Telegram private /start linking and contract-token room sender, Slack/Mattermost/
  Discord OAuth adapters and Twilio WhatsApp. Phase 3 wires member JWT personal routes, authenticated
  actor/challenge-bound OAuth completion and environment-backed provider settings; Meta is registered/
  mounted; its then-missing module readiness gate was resolved in the 2026-10-18 reconciliation.
  Equipment/watch/certification and membership/ledger/API/device/operations sources reserve personal
  intents; maintenance/procurement barrels and member broadcasts now call those adapters. Catalog
  strings and stocktake/first-failure inbox dedup landed; same-booking-owner contact mail and narrowly
  whitelisted unverified operational staff email remain supported.
  Mandatory mail and email-only security proofs keep their existing policy.
- **2026-10-17 — public maker pages.** Global handles with 30-day rename/retirement rules,
  independent publication and family consent, counts-only local-day activity, cache-only GitHub
  calendar and SPOKE/HOSTED/ATTENDED history. Member publication/timeline editor, live-gated share
  cards, sitemap and reserved-segment crawler routing; viewer_is_owner on the optional-JWT public read,
  membership-local verified on member profiles; no directory-consent backfill into public pages.
- **2026-10-17 — presence programme.** Hard-geofenced self check-in with staff alternative,
  account-only guests, project/visitor/live-event statuses, expiry and revision-bound renewals,
  privacy settings and anonymous TV endpoint plus /m/<slug>/now. Independent opt-in presence key;
  makerspaces/0096 installs it for existing spaces, while new spaces opt in. Service/bootstrap defaults
  are 60/120/180/240 minutes; current-session exposes display policy even when empty. The privacy
  settings section is mounted for Space Managers; notification-feature editor wiring remains incomplete.
- **2026-10-17 — event operations.** Account-linked speakers, single-use claim links and scoped
  speaking history; ticket/category edit with refused referenced deletes; account-only attendee
  history. Simpler create/drawer, separate staff/owner/delegate envelopes, reminders, certificates
  and campaign channel delivery; invitation mail/share paths retained.
- **2026-10-17 — booking operations and place galleries.** Resource-scoped requests queue,
  decision reasons, append-only encrypted departure remarks and issue resolution; public galleries,
  shared keyboard Gallery and Hosted at venue block. Personal lifecycle/reminder/campaign adapters;
  requester alerts default on with audit-aware preservation of explicit tenant choices. Dashboard
  open_booking_issues counts unresolved issues under current booking authority and links to that queue.
- **2026-10-17 — Space Manager navigation and settings.** Task groups, Staff & roles under People,
  settings hub/search/checklist, domain-console settings and communication-channel controls. Loan
  policy admits EDIT_INVENTORY or MANAGE_MAKERSPACE; fixed Event/Booking Manager actions retained.
- **2026-10-17 — composed public makerspace page.** Header, Featured activities rail, inventory,
  machines, spaces, membership and contact reuse public module/projection rules. Automatic
  multi-family tenants now get the combined page even without a catalogue; explicit non-inventory
  landing and single-family pages retain their routing.

- **2026-10-16 — events/bookings programme integration (parity programme).** Typed resource staff grants,
  registration/reservation tools and cancellation undo, draft cloning, private tickets and booking
  confirmations/arrival, public resource websites, shared email campaigns, signed integration
  reads, printable credentials and scoped reporting; shared core mechanisms preserve domain isolation.
- **2026-10-16 — installer, MFA and provider choices.** The questionnaire now asks control-plane
  access after storage, organization before makerspace, and platform MFA plus Google/Apple/GitHub
  selection before areas. Inventory, Machines and Reports default on; provider credentials come
  later. GitHub browser OAuth is member-only; login-method writes use audited lockout validation
  and a host recovery command. MFA can be paused without deleting enrollment; superadmins enroll optionally.
- **2026-10-16 — seven fixed roles:** combinable membership role sets, exclusive Space Manager/Member,
  per-person machine-type scope, read-only role reference, refreshed console navigation and irreversible
  preview-first migration from editable roles (`makerspaces/0091` schema, `0092` data, `0093` constraint).
- **2026-10-16 — event organizers, partners and audiences (`lane/int-events`).** Event creation gains an
  "Organizers & partners" section: organizer organizations (the actor's own, defaulted), partner makerspaces
  picked from a search over the central directory, and, for the "Selected organizations" audience, audience
  organizations from a new opt-in organization directory (`Organization.is_discoverable`, default off) --
  all applied in the create transaction. `EventAudienceOrganization` separates who may register from who
  manages: an audience organization gets no authority, and external organizations are audience, never
  organizers (so no organizer-consent flow). Audience options are renamed "Anyone with an account / Our
  members / Selected organizations / Invite only", with approval as "Organizer approves each registration".
  The Check-in tab shows who has checked in (`GET admin/events/<pk>/check-ins/`, `check_in` permission only),
  and event staff grants gain a display-only `role_label` with a "Speaker" (check-in only) preset.
  Rules under **Organizers, partners and audience organizations** and **Check-in list and staff role labels**
  in `docs/INVARIANTS.md`.
- **2026-10-16 — owner organizations at makerspace creation.** Installer setup asks for the organization name as its own question, before the makerspace name; installer, API, staff console and `/control/` share atomic owner assignment. The console searches and paginates active organizations or accepts a new name. Existing ownerless spaces remain usable without a migration; tenant import and `seed_e2e` are exceptions.
- **2026-10-16 — opt-in route to the control plane.** `/control/` had no working path on a bundled
  install: no proxy forwarded it, the backend publishes no port, and with HTTPS on Django redirects a
  plain-HTTP tunnel to `https://localhost:8000`. `CONTROL_PLANE_PROXY` (default off) now routes `/control/`
  and `/mfa/control/` through Caddy or the website nginx, with a socket-peer
  `CONTROL_PLANE_ALLOW_CIDRS` allowlist; `CONTROL_PLANE_TUNNEL_PORT` publishes a `127.0.0.1`-only Caddy HTTPS
  listener for `ssh -L` (TLS layer, Docker Engine 28+). Setup asks; `scripts/apply-settings.sh` applies a
  change without changing the release. Rules under **Container / deployment invariants**.
- **2026-10-16 — brokerless tenant-import runs.** Persisted requester/identity requests run from the scheduler; dedicated lifetime advisory locks, attempt fencing and race-safe journal adoption protect interrupted or overlapping executions; the same sweep recovers broker-backed runs that lost their lock.
- **2026-10-16 — resumable tenant-archive uploads.** The console sends audited 8 MiB chunks to an
  `uploading` job, resumes from the server's offset after interruption, and completes idempotently
  into asynchronous staging. Idle expiry slides by 24 hours; cleanup rechecks expiry under lock.
  Requires the nginx `/api/` 10m limit from `c422fb1a`. Rules: "Import staging is asynchronous".
- **2026-10-16 — asynchronous tenant-import staging.** The import upload now only writes the archive to
  the ops work dir and returns 202 with a `pending` job. A Celery task (or, without a broker, the
  scheduled sweep) checks the digest, decrypts, validates, and seals a rows-only sidecar for the
  identity-decision endpoints. Sync Gunicorn workers no longer time out decrypting large archives in a
  request. Rules: "Import staging is asynchronous" in `docs/INVARIANTS.md`.
- **2026-10-15 — approved brand kit + functionality restore (`feature/design-revamp`).** The app adopts the
  SpaceWorks-Design brand kit: Gilroy 400–700 for all text and headings (Outfit and the free 300/800
  weights retired), Unbounded accent, and the kit's Figma logo masters, favicon, app icons and OG image
  (horizontal lockup now has its own reversed and one-colour drawings). Five parallel restore lanes
  brought back functionality the revamp had buried or dropped across inventory, machines/events/bookings,
  front desk, public/member and admin/settings, and the member dashboard gained "Find a makerspace".
- **2026-10-15 — design revamp (`feature/design-revamp`).** Whole frontend rebuilt on Space Works brand
  guidelines v1 (seven-colour palette with solver-derived inks and soft fills, Gilroy ExtraBold + Outfit +
  Unbounded, open-box logo extracted verbatim from the guideline PDF, favicons/PWA/OG/Unfold assets) and
  a reference-board UX: a sidebar `AppShell` with workspace switcher replaces the header + floating dock, and every
  screen composes one of eleven reusable layouts (`components/layouts/`) from shared primitives. No feature
  added or removed; gating, routing, evidence hard rules and tenant colours unchanged (tenant palettes are
  never newly rejected). The plan and its working notes were removed from the repository in release 2.

- **2026-10-15 — standard containers and local tests.** The all-in-one image is no longer built or published; the single-box shape is removed with refusal and switch steps for existing installs. Own-nginx HTTPS setup generates proxy configuration and prints certificate/install steps; API-only setup offers HTTPS only and points to the external website. CI runs no tests: use `./scripts/dev.sh test` and `./scripts/dev.sh e2e` locally; Actions builds/releases backend/frontend images, promotes rolling tags and optionally deploys, with `pip-audit` retained on PRs.

- **2026-10-09 — forward plan phase 11: abandoned evidence-upload cleanup.** A durable, Postgres-guarded
  `EvidencePhoto.consumption_state` (legacy rows and imports are permanently ineligible) proves which
  presign rows no workflow ever consumed; a default-off deployment switch plus tenant opt-in lets a
  fenced, bounded sweep delete only those, after strict two-key object deletion, under an exact-ID GUC
  the trigger re-checks against all six now-`PROTECT` relationships, every consumption audit and a
  permanent FK-free receipt. Receipts reserve their key against tenant import and are reconciled forever
  (360/720-minute cadence) across cutover and purge. The policy moved to `MANAGE_MAKERSPACE` and
  Makerspace settings. The historical phase-9 statement below that every `EvidencePhoto` row is retained
  stays true of what shipped then; attached evidence rows are still never deleted.
- **2026-10-09 — lane `cloud`: online services, every condition.** This batch audited hosting,
  updates, the scheduler, live SSE, platform integrations, outbound channels, API clients and
  object storage, then closed the gaps it found.
  - **Fixed:**
    - `ENABLE_HTTPS` now exempts the internal probes from the HTTPS redirect.
    - `dispatch_email` and the chat-quota checks fail open as intended.
    - Header secrets no longer 500 on non-ASCII values.
    - The JWKS fetch now answers 503, not 500, on malformed and truncated bodies.
    - The live stream survives a bad or lost Redis.
    - A crashed update no longer locks the console.
    - `update.sh` keeps the version marker honest on rollback.
    - OIDC identities can be unlinked.
    - The social-settings API applies the `/control/` lockout guard.
    - `/control/` edits to platform integrations now write audit rows.
  - **Added:**
    - Per-room and space-wide delivery health in the console.
    - A read-only `PeriodicTaskRun` page in `/control/`.
    - Documented error responses on every cloud-surface route.
    - A complete `docs/environment-reference.md`.
    - Provider-failure test matrices for every chat channel, Twilio, FCM, JWKS, DNS and HMAC.
- **2026-10-09 — membership completeness lane (`lane/membership`).** An audit of every membership case
  and their combinations (policy × pricing × vouching × verification × waiver × accounts × lapsed ×
  actor) found and fixed: the lapsed-members rule ran only at request submission and its switch was
  unreachable; a staff invitation issued with the module off could never be approved, while a
  referral stayed claimable after the module went off; the protected Member role could be granted
  actions or re-slugged by a rename (breaking every join); revoking a membership left its card live
  and its terms and renewal charges open; a revoked card could never be replaced; the console posted
  `role_id: null` on approve/invite; members could not see their own term. Paid + invite-only and
  free + vouch are pinned end to end. Pay-before-activation, vouch-before-activation, referral limits
  and a `closed` policy are owner decisions, not built.
- **2026-10-09 — backup completeness (lane `backup`).** Offsite/online destinations: platform-held
  S3-compatible targets with encrypted credentials, a verified upload journal (read-back against the
  artifact ledger), bounded-backoff retry that never fails a backup, per-destination retention keeping
  the newest copy, create-only rehydration into the primary and `fetch_offsite_archive` for a fresh host.
  The makerspace-facing surfaces moved behind a default-on `backup` module (compromise and deployment
  surfaces never gated). Fixed retention-purge starvation, a crashing rollback-copy sweep, and
  create-only promotion, which could not run against a real S3 store (it streamed a non-seekable body
  into `put_object`; every test had mocked it).

- **2026-09-04 — forward plan phase 6: money and membership depth.** Refunds as immutable ledger lines
  over `paid_online` charges, settled through the provider seam and its webhooks; `payments.loans` raises a
  deposit on issue and a capped late fee once at close, from the workflow module, never blocking unless the
  opt-in gate is on; membership plans and terms with a beat-less renewal charge and an optional
  lapsed-members-cannot-borrow rule; public invitation requests (throttled, honeypot, PII-encrypted) that
  become staff invitations; provenance on every CSV/XLSX export and scheduled deliveries as signed links.
  Owner decisions 6 and 7 were taken by their plan defaults (vendor contact not PII; charging allowed, off
  by default). Work paused after this phase by owner instruction; phases 7–11 remain plans.
- **2026-09-04 — forward plan phase 5: member ID cards and certification gating.** Member cards
  (`makerspaces.MemberCard`) are membership-module behaviour over a core QR target type: issued, reissued
  (rotating the QR; the old payload scans as revoked forever), revoked (redacting name and photo at once)
  and printed as one CR80 card or an A4/Letter sheet by staff holding `manage_member_cards`, and resolved
  only through a dedicated `scan_member_cards` path — the inventory scanner refuses to turn a QR into a
  person. Members set their printed name, upload a private photo behind an explicit consent, and preview
  a watermarked card. Certification types per machine type and grants per membership gate machine-service
  requests and bookings of linked spaces behind the `machines.certifications` feature switch; an override
  needs machine-type authority and a recorded reason. Held certifications print as an optional card field,
  reach the maker profile only after a separate opt-in, and roll up in the `certification-coverage` report.
- **2026-09-03 — forward plan phase 4: editions and the single-box install.** A deployment-level
  `SPACEWORKS_EDITION` hides the loan and machine surfaces on an events-only or bookings-only box (or
  events on a bookings box) by removing their keys from every module list clients receive and answering
  404 on their public routes, while every capability, staff endpoint, migration and backup stays
  identical — Option B from the vertical-deployments plan, built where Option A would need it. `events`
  and `bookings` install profiles, an edition-aware public home, and an `organization` labelling edition
  that keeps `Event.makerspace` as the anchor. The single-box image runs nginx, the frontend, gunicorn,
  the live stream, a worker, the scheduler loop and Redis in one unprivileged container beside Postgres
  and MinIO; the installer asks for the shape and persists it in `.spaceworks-layer`.
- **2026-09-03 — forward plan phase 3: outbound signed webhooks.** A `webhook` notification channel
  module: a destination carries an encrypted endpoint URL and signing secret, the feature × channel matrix
  routes to it like any room, and each notification arrives as JSON with an HMAC-SHA256 signature over the
  exact body plus event and delivery headers — through the existing delivery log, retries, SSRF validation
  and pinned HTTPS. Superadmins can re-queue failed deliveries. The verification recipe is in
  `docs/api-client-protocol.md`. The generated Python client was deferred.
- **2026-09-03 — forward plan phase 2: the Hard Rules pinned in a real browser.** A Playwright suite
  (`frontend/e2e/`, `scripts/e2e-local.sh`, CI job `e2e`) seeds a disposable makerspace and walks a
  request from accept to issue (container code + real presigned photo upload) to return (container code,
  photo, remark), asserts the console's refusal copy and the API's 400s when any of those is missing,
  proves the public catalogue never leaks the storage location or box code, and runs axe (WCAG 2.1 AA,
  contrast included) on the catalogue, login and requests console. Writing it found and fixed two
  defects — the SSE endpoint answered 406 to `Accept: text/event-stream`, and the frontend's API base
  URL bypassed the Vite proxy — plus a real contrast failure in the request queue.
- **2026-09-03 — forward plan phase 1: live updates, one search contract, frontend delivery.** Every
  committed audit row now publishes a PII-free hint over Redis pub/sub, and the staff console holds one
  Server-Sent Events stream (`/api/v1/live/`, its own `live` gunicorn service so worker recycling never
  severs it) that invalidates the matching TanStack queries — queues update without polling, and a box
  without Redis simply keeps polling. `?q=` became one contract: trigger-maintained Postgres search
  vectors on products, machines and events with websearch syntax plus trigram typo tolerance, declared
  as derived columns in all three export/migration registries; the member directory searches identity
  fields only and requester PII stays out of every index. Public routes are lazy chunks with stable
  react/tanstack vendor chunks, and the eleven frontend files over the 300-line ceiling were split with
  no behaviour change (`lib/api.ts` is now a barrel over `lib/api/`).
- **2026-09-03 — forward plan phase 0: CI that runs the suite, observability, performance close-out.**
  `.github/workflows/tests.yml` runs the host-topology backend suite, the pg-client-16 backup and
  tenant-migration suites, the frontend typecheck/tests/build and the CLAUDE.md/AGENTS.md drift check on
  every pull request; the release workflow now depends on it, so an image is never published from a red
  tree. Requests carry an `X-Request-ID` bound in a contextvar, stamped on every log line (JSON in
  production), propagated into Celery, and correlated with audit rows through an `audit_recorded` log line
  rather than by writing into attested `meta`. `GET /api/v1/metrics/` serves Prometheus text behind
  `METRICS_TOKEN`; `SENTRY_DSN` opts into error tracking with PII off. `CONN_MAX_AGE` defaults to 60 with
  health checks (pooler deployments keep 0). The June performance audit was re-measured item by item and
  closed in its report; `tests/perf/` puts a query ceiling on the hot list endpoints. The superadmin
  series-organizer admin, which wrote occurrence organizers straight to the ORM, now routes through a
  series-level service with the module lock and authority check. The stale file-ceiling sentence in
  `CLAUDE.md` was corrected (five `apps/` files over 300 lines, not 37).
- **2026-09-03 — 0.8.2: GitHub Release history became permanent.** The release workflow had kept only
  the current and immediately previous release, deleting every older release **and its Git tag** on each
  run, which is why the Releases page never showed history. Neither is deleted any more. Container
  versions are still pruned, deliberately kept as a separate concern: images consume real registry
  storage while a release row does not, and the digest-based retention rules that exist because of a
  real `manifest unknown` outage are unchanged. The loop still computes `previous_version`, because
  `ghcr-retention.py` needs it to keep the previous version's images for the installer's
  rollback-to-previous-release path -- so deleting releases would eventually have stranded that
  rollback, not merely lost history.
- **2026-09-03 — 0.8.1: split-frontend deployment, and a verification round that finally ran.**
  `netlify.toml` makes backend-on-your-server plus frontend-on-Netlify a configured topology rather
  than a guess: Netlify builds only the React app (the generated API client is committed, so the
  build never reaches the server), Node is pinned for Vite 8, and a catch-all rewrite stops every
  deep link 404ing on refresh. README documents the cross-site cookie, CORS/CSRF, `frontend_domain`
  and public-object-URL settings the split needs, plus the scheduler caveat that the cloud profile
  relies on its `cron` service where prod runs Celery beat. The same batch executed phase 10's
  backup/tenant-migration round-trips for the first time (1517 passed, 0 failed), which closed the
  check-in `operation_id` collision question without a schema change; added a catalog-driven guard
  asserting every projected model's primary key is importable and every deployment-global unique
  column has a collision rule; and removed a duplicated `LandingPage` that left the extracted
  module dead code.
- **2026-09-02 — Events-programme round-trip hardening after integration.** The phase-10 graph exposed
  defects that declaration-only guards could not: `EventSeriesCollaborator.series` and `.makerspace` were
  unclassified cross-tenant edges, so tenant projection refused them until the rules explicitly matched
  occurrence collaboration and dropped a half-owned grant; the encryption plaintext-leak sweep had no
  builders for the new PII in `EventFeedbackResponse.answers_snapshot` or
  `EventAttendanceCertificate.recipient_name`, so both immutable models gained real sentinel builders.
  Evidence retention then proved a more general migration trap: a `OneToOneField(primary_key=True)` leaves
  no `id` column and is outside the importer’s supported auto-integer/UUID primary-key shapes. Both retention
  models now have normal `BigAutoField` primary keys plus unique one-to-ones, and materialization reads the
  model’s actual PK attname through `source_pk()` rather than assuming `row["id"]`; the multi-tenant fixture
  also stopped reusing a globally unique calendar-feed digest. The final round-trip fixes made an empty
  sovereign-row projection produce a correctly typed empty marker instead of raising Django’s
  `EmptyResultSet`, skipped nullable object keys instead of capturing an object literally named `"None"`,
  withdrew the organization-events URL when the separable events app is tombstoned, limited organization
  analytics choices to reports with a server aggregation strategy, and made the migration harness release
  source-only immutable operation UUIDs/certificate serials before modelling a clean target
  (`abccb738`, `622aac8c`, `a674197f`).
- **2026-09-02 — Twelve-phase events, modules, organizations, reporting and evidence programme.** **Phase
  0** repaired six module-cascade defects: core staff request issue/return now gate by their own URL surface
  instead of the optional `guest_handover` module, events/bookings declare their membership dependency, and
  `backend/tests/modules/` now exercises module-OFF behaviour through the complete box→issue→return loan
  spine. **Phase 0a** corrected five report gates/builders so disabled printing, machine-service, membership
  and asset-unit data cannot leak through the wrong module key. **Phase 1** split the events schema into
  focused `models_*` modules behind the stable `models.py` re-export barrel. **Phase 2** added an exclusive
  absolute-or-lead-time registration cutoff, optional approval/rejection, approval-aware uniqueness and
  FIFO waitlist promotion; paid applicants are charged only when they become registered. **Phase 3** added
  immutable, source-aware check-in history, immutable feedback answer snapshots, and PDF attendance
  certificates that require `attended` status and revoke on attendance correction. **Phase 4** materialised
  recurring `Event` rows from an `EventSeries` so registrations, payments and audit targets stay concrete;
  recurrence anchors to local wall-clock date/time plus an IANA zone across DST and can be extended by both
  staff and the no-beat cloud scheduler. **Phase 5** shipped public/member ICS, rotatable digest-only bearer
  feeds, RRULE/VTIMEZONE series export and printable badges whose QR reuses the registration check-in token.
  **Phase 6** added minimal expiring offline rosters and idempotent late sync, plus an event/window-scoped,
  rotated, hashed-and-peppered PIN station with uniform public failures. Its merge kept
  `DeploymentRecoveryGateMiddleware` at `MIDDLEWARE[0]`, ahead of calendar-token log redaction; classified
  `EVENT_STATION_PIN_PEPPER` under the **EXACT fingerprint** restore policy; and put the anonymous station
  write points through `assert_write_allowed` so they cannot create tenant state after a tenant-migration
  source gate closes. **Phase 7** kept makerspace as the tenancy anchor while adding organization public
  profiles/catalogues, separate governance actions, single-use invitations and managed event organizers.
  **Phase 8** added module-complete composite reports, charts, and append-only cursor/fence rollups, with an
  explicit aggregation strategy or exclusion reason for every report key. **Phase 9** implemented evidence
  retention mechanism A: delete final and staging object bytes after the effective window, retain immutable
  `EvidencePhoto` metadata, record a truthful terminal expired state, return 410 on reads, and preserve the
  tombstone through backup/migration. **Phase 10** built the real recurring-series→occurrence→registration→
  attendance→feedback→certificate object graph and proved field-by-field deployment-backup and tenant-
  migration round trips across module-on/off, retained-disabled and archived tenants, expired evidence and
  report rollups; it also made the retention sweep bounded, dry-runnable and observable through a structured
  completion summary (`007e508a`, `2bb7a3d3`, `ef44d212`, `212eaeba`, `141f852f`, `cc02ad4b`).
- **2026-09-01 — SpaceWorks 0.8.0 release (PRs #15 and #16).** PR #15 first published the cumulative 0.7.5
  tree, then PR #16 advanced `VERSION` to `0.8.0`; `origin/main` landed at `b15c4e11`. The release completed
  the post-Part-A backup/migration work: compound deployment archives gained tenant-recipient-only opaque
  slices, a verified sovereign-row-free readable main, typed n-way object ownership, bounded DEK rewrap,
  signed outer manifests, durable component/custody ledgers, create-only staged promotion, serialized
  activation, pre-mutation import validation and an H1-supervised restore/cutover/rollback path. Tenant exit
  gained a deny-by-default field/authority projection, constrained scratch-database materialization, frozen
  capture and recipient revalidation, readable outer envelopes, target identity/readiness checks and broad
  acceptance coverage; critically, the source gate moved its shared advisory lock to a dedicated connection
  and verifies backend continuity so it remains effective behind a transaction pooler. Operations gained
  coverage-proved scheduled backup runs and restore preflight, while the producer capability marker binds
  installed privileged-script and entrypoint hashes. The same release added the curl-first pinned-image
  installer, upgrade-time per-makerspace module selection and the native-Windows/WSL2 support boundary;
  renamed the opt-in `accounts` module to `member_accounts`; added machine-type-scoped/public coloured
  filament pools; and split over-ceiling modules behind compatibility barrels. The 0.8 increment then made
  core public borrow proposals work when membership is off and added opt-in account-less requests using one
  inert, credential-disabled makerspace principal, unverified contact snapshots, `actor=None` audits, required
  idempotency and IP/email/outstanding limits. Telegram became outbound-only, the staff sidebar became a
  tested dock, and release hardening preserved OCI child manifests, recorded executable bits in Git so
  tarballs can restore, and fixed the compose-wrapper validator import (`5bf555b0`, `728fcbf6`, `32f4f306`,
  `b15c4e11`).
- **2026-08-22 — Archive-recipient custody, Part A (K1 landed + the two-recipient floor).** A tenant archive
  is encrypted to the makerspace's own verified `age` recipients, and the platform is added **only** when
  `superadmin_access_enabled` is true — so with the switch off the operator can *run* a tenant backup but
  cannot *open* it. Scope is deliberately narrow: **deployment backups still contain every makerspace's rows**
  (Lane E unbuilt), so this is not yet "excluded from my platform backup". Fixed a latent K1 bug where
  `superadmin_access_at_decision` was written by nothing, so a switch flipped between an archive's request
  (web) and its build (Celery) silently changed who could decrypt it; selection now fails closed on a missing
  snapshot instead of reading the live flag. Added `MakerspaceArchiveCustodyState` as the authoritative alarm
  record, a **two-recipient admission floor** (ordinary revocation refuses below two; **compromise always
  proceeds**; one recipient keeps backing up degraded; zero fails closed on build), and a single
  makerspace-first lock through which every count-changing transition now passes — correcting
  `verify_recipient`, which locked the recipient row first, and `reactivate_recipient`, which locked nothing.
  Creating a makerspace with the switch already off is refused. Recovery is never blocked by a tenant's
  custody posture: **fail closed on build, not on restore.** Two migration bugs were caught before shipping —
  a constraint violation, and `AddConstraint` after `RunPython` in one migration, which aborts on any real
  upgrade but passes on a fresh database. Rules in `docs/INVARIANTS.md`; supersedes Lane K1's "recipient
  mutation takes no lock" and its one-recipient switch-off. Still open: no outbound alarm channel (readiness +
  admin only), and the two-release rollout is operator discipline, not enforced by code.

One line per shipped batch. The rules these introduced live in `docs/INVARIANTS.md`; use
`git log --oneline`/`git blame` for the implementing commits and per-file history.

- **Audit attestation, API-client scopes, organizations** (2026-08-19, `dev`, local): three tracks off
  the plans in `docs/superpowers/specs/2026-08-19-audit-api-org/`. **AUD-1/AUD-2** — a keyed per-row MAC
  over every audit row with a bound, signed cutover, then signed Merkle batches over sets of rows
  (`AuditBatchLeaf`, anti-join for unbatched rows) because the `pg_snapshot_xmin` watermark was
  provably wrong: xids and sequence values are independent. **ORG-1/2/2b/3** — `Organization` as a
  platform entity spanning makerspaces, `OrganizationMembership` conferring ACTIONS (never identity)
  through an rbac branch, then the staff-login gate, auth payload and action-gated prefilters that make
  that authority reachable, and `EventOrganizer` attribution. **APIB-1/2/3** — native app registration
  and revocation across every device-token path, then a frozen registry of all 31 protected routes keyed
  on the versioned `view_name`, made authoritative behind a frozen `legacy:v1` cutover grant.
  Alongside them: **F4** made every presigned upload land in staging so an accepted evidence photo can
  no longer be replaced through a still-valid presign, and a **proven** HMAC replay was closed — the
  optional nonce slot let a captured signature be replayed with the nonce moved into the request body.
  The full-suite gate then caught 42 failures from three root causes (an undeclared audit-meta id path,
  a self-checkout gate ordering, and an audit key cache consulted before the configured check), all
  fixed. Rules in `docs/INVARIANTS.md` under **Organization accounts** and **API client scopes**.
- **Phase 5B — per-makerspace tenant migration, managed → self-host** (2026-08-17/18, `dev`, local):
  `apps/tenant_migration/`. `ExternalTenantReference` + export transform, PORTABLE raw-column PII reads,
  reference dispositions, DEK carry with the archive streamed into `age`, import job + per-person identity
  decisions, one-shot insertion, target-owned projection, the `IMPORTING`/`ACTIVE`/`ABORTED` lifecycle,
  signed single-use cutover receipts, row-level closure for movable assets/QRs/inbound transfers, the
  lock-protocol source gate, objects carried inside the archive with a promotion journal and pre-activation
  verification, and the closure-admission rule + superadmin API/console. Suite **3879 passed**.
- **Account recovery, account-less members, data export, deployment backup** (2026-08-16, `dev`, local):
  **Phase 8** emailed-OTP recovery (`PasswordResetEnvelope`, at-most-once drain with generation fencing),
  which also closed two **pre-existing** TOCTOU races in the legacy reset link and `change-password`;
  **Phase 7** account-less member surfaces (`is_walk_in` trigger, claim route matrix, claim codes, bounded
  claim session, imported-membership adoption, OIDC browser flow); **Phase 4** Space-Manager data export
  (`apps/data_export`); **Phase 5A** deployment backup + restore (`apps/backup`). Suite **3647 passed**.
  Three defects surfaced only at integration, which is the argument for merging early: Phase 4's export
  purge was registered in `CELERY_BEAT_SCHEDULE` but **not** `SCHEDULED_TASKS`, so a beat-less cloud
  deployment would have retained expired archives and their download tokens forever; phases 7 and 8 added
  models with no export disposition and the registry guard refused them; and a `.venv` **symlink got
  committed** from a build worktree — checking it out later destroyed the real virtualenv, because
  `.gitignore` never untracks an already-tracked path.
- **Public imagery, machine grouping, accessibility** (2026-08-10, `dev`): `Event.image_key` with
  presign/attach/clear, and `image_url` on the staff and public serializers; machines grouped under their `MachineType` in the console plus a display-only public
  `/machines` page; accessibility floor (contrast guard, focus indicators, skip links, 44px targets,
  labelled landmarks). **The pastel theme was kept** — only `--color-muted` failed AA. Blueprint grid and
  Instrument Sans confirmed intentional and waived in `.impeccable/config.json`.
- **Notifications v2** (2026-08-09, `dev`): per-event recipient selection (`9d8d5a7`); per-room chat
  destinations with typed credentials and a per-channel length table (`f7fd8b2`); editable email wording for
  four FabLab streams + one shared chat body per event (`69b8e45`); recipient rules narrowed by
  machine/type/category (`6eca688`); staff API + console with write-only credentials (`99dcb00`).
  **Per-destination Telegram bot tokens considered and dropped** — one webhook secret means a second bot's
  accept/reject buttons would be dead.
- **Auth + notification-channel modularity** (2026-08-08, `dev`): SMS provider seam + phone as a verified
  member login identity (`f04fbb5`); guided-but-skippable Google sign-in in the installers +
  `configure_social_auth` (`1210208`); Discord channel and one module key per notification channel, with the
  `0056` slack/mattermost backfill. **SAML and per-makerspace auth credentials considered and dropped** —
  OIDC covers every IdP a makerspace runs, and identity is platform-scoped by construction.
- **Phase C final tracks** (2026-07-23, `dev`): encrypted per-space Stripe credentials + managed Stripe
  Connect (`3b43f47`); scoped reconciliation dashboard/reports (`1ad63f5`); unified booking,
  event-registration and membership-dues Payment subjects (`159a88f`, hardened by `396cb27`); attested
  device grants, rotating native refresh, native push, Stripe PaymentSheet (`1aa2029`); server-verified
  Google/Apple member + staff social sign-in with surface/origin enforcement (`ad2fe42`).
- **Phase C — capabilities + payments + geofence** (2026-07-21/22, `dev`): two-level module/feature toggles
  (`41e6a2a`); C.2 Stripe foundation, verify-only webhook (`92eda37`); C.3 machine-service payments —
  `Payment` as single authority, non-blocking charge at `complete()`, idempotent settlement, legacy
  `payment_*` → read-only historic with backfill (`9c1d928`); C.7 **advisory** geofenced check-in
  (`007ef55`); C.3-hardening — DELETE-immutability trigger, purge-graph wiring, async checkout settlement
  (`c8225c0`); C.6 + P1-A custom machine-type config, generic `MachineServiceConsole`, and per-space
  `MakerspaceMachineTypePricing` (pricing out of `capability_config`; `0018` fail-safe backfill) (`8d39cb0`).
- **FabLab Parts C–N + L + H + Settings + K** (2026-07-16→18, `dev`): Events, Bookings (+ public
  self-booking, shared `forms_schema` custom forms, structured event location), Maintenance, Analytics
  reports, public Roadmap (later tombstoned), Machine Manager role + SM-delegated role assignment,
  per-feature×per-channel notification matrix, scoped PII encryption H1–H4, custom roles L, machine service
  requests N. New apps: `events`, `bookings`, `maintenance`, `roadmap`, `forms_schema`, `encryption`.
- **Machines module M1 + M1.5** (2026-07-14/15): generic `apps/machines/`, 3-tier authz (`MANAGE_MACHINES`
  + type-managers via `MachineType.managing_action` + per-machine operators), services as single source of
  truth, printer auto-link, custom types, photo, warranty (3rd host), consumables (count via inventory +
  grams ledger), public exposure.
- **Self-host-first + SaaS hosting Parts A/B + space-works.tech** (2026-07-15/16): self-host custom-domain
  auto-trust, managed fair-use limits + subdomain request→approve, one-shared-instance multi-tenant hosting
  (all dormant on blank `PLATFORM_DOMAIN_SUFFIX`). AGPL relicense + repo professionalization.
- **Audit fixes + dependency upgrade P1–P17** (2026-07-08): integration health center, scan-first stocktake,
  ops dashboard, notifications app + inbox + fail-safe emit hooks; force-latest upgrade to Django 6 /
  React 19 / Vite 8 / Tailwind 4 / TS 6.
- **Manager fixes P5–P10** (2026-06-30): direct-loan return resolutions + accountability + public
  report-a-problem, unified asset editor, optional partial approval, accountability dashboard, actionable
  warranty/reports UI.
- **Email/async stack** (2026-06-21): `EmailLog` outbox + single `dispatch_email` choke point + Celery/Redis
  async delivery + retry. Per-makerspace staff-notification recipient matrix.
- **Print filament grams / payment / manual logs** (2026-06-16/28): requester grams estimate, failed-% →
  printer hours, manual-log outcomes, staff-private cash payment on prints (never exposed to the requester —
  enforced by serializer split), top-requesters leaderboard by email.
- **Warranty tracking** (2026-06-27): `apps/warranty/` (asset XOR printer XOR machine host, private
  bill/doc uploads, display-only status; per-host RBAC; public-leak invariant tested).
- **UI reskins** (frontend-only): pastel "notebook" theme (2026-06-22, fill/`-ink` token split), Blueprint
  redesign + item/makerspace imagery (2026-06-20).
- **Collaborative self-governance** (2026-06-16): superadmin-access toggle (later hard block), API-client
  self-serve, admin + self-service password resets, Platform Email settings.
- **Console-parity + workflow surfacing** (2026-06-16): broken-at-handover + to-be-fixed shelf, ledger
  specific-unit + staff-return evidence, direct-handout UX, lending history, QR rebind, surfacing ~10
  orphaned backend lifecycles into the React console.
- **Deploy / production** (2026-06-19): single-tenant branded frontend, Supabase free-tier dual-mode
  (env-toggled; localhost default unchanged), lean-paid production deploy artifacts + perf hardening.


Pending lane integration: 2026-10-10 phase 7d monitoring/notification/identity UI and module-health
coverage drafted against 7a; local frontend checks complete, database verification and 7b/7c adapter
UI integration outstanding. This entry is not a shipped-release claim.

2026-10-18: cloud shared integration adds additive coordination/provider migrations, explicit settings/routes, encrypted provider API/admin wiring, durable-dispatch gates, private image staging, managed refusal/guard seams, image variants and scoped presentation. Acceptance, incoming programmes and remaining adapters are incomplete; no launch/recovery pass claimed.

2026-10-18 integration closure source: private object-backed import/capture staging with immutable lineage,
physical writer/presign drain and supervised pause recovery; qualified application-only portable capture
with isolated scratch leases; bounded catalog/domain/work/mail drains; storage reservation/inventory and
provider mail reconciliation; C5 active-target privileged wiring and C17 real scheduler/worker diagnostics.
Generated schemas/catalog hash remain owner-deferred. Docker/provider/VM/browser acceptance is unexecuted;
this entry records source work, not a shipped release or completed recovery drill.
