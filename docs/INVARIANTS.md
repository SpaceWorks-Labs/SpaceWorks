# SpaceWorks Invariants (do not regress)

> **This is the reference half of `CLAUDE.md` / `AGENTS.md`.** Those two files carry orientation,
> the Hard Rules and the engineering conventions and are loaded into every agent session; this file
> carries the long-form load-bearing rules and is read **per area, on demand** — open the subsection
> covering what you are touching, not the whole document. It was split out when `CLAUDE.md` crossed
> the harness's memory-file size warning; nothing was dropped in the move.
>
> **`CLAUDE.md` and `AGENTS.md` must stay byte-identical to each other.** This file has no twin —
> both of them point at it by path, so edit it in place.

The load-bearing rules, grouped by area. These were established across many shipped batches and matter
beyond any single module. Read the subsection covering what you are touching.

Accounts are one per person (release 2; see the next section): the old member/staff/platform split of
the mobile reconciliation is gone, and `account_kind="staff"` survives only on inert shells. Accounts
`0032_account_context` resets development roles only; it is not authorized for live authority data.
Canonical envelopes/configurations and Twilio/Meta providers own personal delivery, including SMS,
WhatsApp and per-device push. Addressed sender, consent, STOP, callback, template and analytics
protections run through that pipeline. Duplicate addressed enqueue/worker entry points are inert
compatibility shims; legacy schema and compatibility ingress remain pending separately verified
retirement. Destructive integrations `0043` is not supplied. Workers/schedulers stay stopped and
sending remains paused until durable ingress, conversion, replay, verification and activation
checkpoints in [the rollout guide](notification-reconciliation-rollout.md) pass.
Documentation is not rollout sign-off.

## Contents

- [Release 2 owner decisions on record](#release-2-owner-decisions-on-record)
- [One account per person (release 2, lane U-A1; #63, #65, #66)](#one-account-per-person-release-2-lane-u-a1-63-65-66)
- [Cross-cutting invariants (from shipped batches)](#cross-cutting-invariants-from-shipped-batches)
- [Per-space security settings, platform locks and superadmin PII access](#per-space-security-settings-platform-locks-and-superadmin-pii-access)
- [Login security (release 2; lane S0 froze the contract, S-A/S-B/S-C build on it)](#login-security-release-2-lane-s0-froze-the-contract-s-as-bs-c-build-on-it)
- [Row-level security backstop (release 2, lane L8; #75d, #120, #128 C-25, #163B)](#row-level-security-backstop-release-2-lane-l8-75d-120-128-c-25-163b)
- [Per-space key rotation (release 2, lane L8; #120, #128 C-26, #77)](#per-space-key-rotation-release-2-lane-l8-120-128-c-26-77)
- [Per-space analytics (release 2, lane L25; #163B)](#per-space-analytics-release-2-lane-l25-163b)
- [Settings authority (release 2, lane L17; #101, #128 C-11)](#settings-authority-release-2-lane-l17-101-128-c-11)
- [Public stats page (release 2, lane L26; #170)](#public-stats-page-release-2-lane-l26-170)
- [Pricing: paid and free everywhere (release 2, lane L15; #84, #85)](#pricing-paid-and-free-everywhere-release-2-lane-l15-84-85)
- [Price-drop refunds and prepaid-job difference cases (release 2, lane L24; #163A, #171)](#price-drop-refunds-and-prepaid-job-difference-cases-release-2-lane-l24-163a-171)
- [Folded modules: maintenance, To-Buy, warranty and repairs per parent (#97, #128 C-9/C-8/C-10)](#folded-modules-maintenance-to-buy-warranty-and-repairs-per-parent-97-128-c-9c-8c-10)
- [Repairs and technicians](#repairs-and-technicians)
- [Machines and loans depth (release 2, lane L12; #76, #77, #94, #140–#142)](#machines-and-loans-depth-release-2-lane-l12-76-77-94-140142)
- [Machine sessions (release 2, lane L23; #158)](#machine-sessions-release-2-lane-l23-158)
- [Account deletion](#account-deletion)
- [Handover roles and the retired Guest Admin](#handover-roles-and-the-retired-guest-admin)
- [Guest passes (decision 223, release 1.0.0)](#guest-passes-decision-223-release-100)
- [Guest-pass integration (decision 223)](#guest-pass-integration-decision-223)
- [Separability and tombstoning](#separability-and-tombstoning)
- [Machine access (decision 319) -- the Space Manager grants machine use; certifications gate nothing](#machine-access-decision-319----the-space-manager-grants-machine-use-certifications-gate-nothing)
- [Machine scoping — `MANAGE_MACHINES` is per person by type, and fails CLOSED](#machine-scoping--manage_machines-is-per-person-by-type-and-fails-closed)
- [Account-owned activity history (owner #209, 2026-11-07)](#account-owned-activity-history-owner-209-2026-11-07)
- [Community workflow additions (2026-10-17)](#community-workflow-additions-2026-10-17)
- [Events program invariants (four phases, `f16896f`..`dab0354`)](#events-program-invariants-four-phases-f16896fdab0354)
- [Backup, restore and tenant migration (Phase 5A/5B and Lane D D1-D4/D6 built)](#backup-restore-and-tenant-migration-phase-5a5b-and-lane-d-d1-d4d6-built)
- [Organization accounts and organization-derived authority](#organization-accounts-and-organization-derived-authority)
- [API client scopes and the protected-route registry](#api-client-scopes-and-the-protected-route-registry)
- [Container / deployment invariants](#container--deployment-invariants)
- [Addressed messaging channels](#addressed-messaging-channels)
- [Public pages, shared handles and owner builders](#public-pages-shared-handles-and-owner-builders)
- [Explicit managed and free deployment boundaries (cloud integration)](#explicit-managed-and-free-deployment-boundaries-cloud-integration)
- [Member cards, ID programmes and event cards (release 2 L3)](#member-cards-id-programmes-and-event-cards-release-2-l3)
- [Shop (release 2 L22; #128 C-7, #129, #135-#137)](#shop-release-2-l22-128-c-7-129-135-137)
- [Internationalisation (release 2, lane L9; phase 8, #75g, #76)](#internationalisation-release-2-lane-l9-phase-8-75g-76)
- [Minors, volunteer credit, the join funnel and organization bookings (decision 223 (k), lane L3b)](#minors-volunteer-credit-the-join-funnel-and-organization-bookings-decision-223-k-lane-l3b)
- [Open-items batch 1 (release 1.0.0, decisions 261 and 264)](#open-items-batch-1-release-100-decisions-261-and-264)
- [Quotas never block settling or recording money](#quotas-never-block-settling-or-recording-money)
- [Unit scope reaches money and reports (parity O-B3 over O-B1)](#unit-scope-reaches-money-and-reports-parity-o-b3-over-o-b1)
- [Card engine: one document, one renderer, certificates included (decisions 314, 315, 317)](#card-engine-one-document-one-renderer-certificates-included-decisions-314-315-317)
- [Refusals, admission fences, notifications and control-plane coverage (1.0.0 census/defect wave, decisions 571-623)](#refusals-admission-fences-notifications-and-control-plane-coverage-100-censusdefect-wave-decisions-571-623)
- [Member groupings and grouping-scoped staff (decision 960)](#member-groupings-and-grouping-scoped-staff-decision-960)
- [Who can use (eligibility policy, decision 977)](#who-can-use-eligibility-policy-decision-977)
- [Account profile photo and member card photo review (JOIN-D, decisions 11-13)](#account-profile-photo-and-member-card-photo-review-join-d-decisions-11-13)
- [Durable member answers and "complete your details" (join package, decisions 7 and 10)](#durable-member-answers-and-complete-your-details-join-package-decisions-7-and-10)
- [Membership pause, space notice board and lost and found (COMP-4, decisions 976-980)](#membership-pause-space-notice-board-and-lost-and-found-comp-4-decisions-976-980)
- [Tests / quizzes on the form engine (`apps/forms_quiz`, decisions 975 and 978)](#tests--quizzes-on-the-form-engine-appsforms_quiz-decisions-975-and-978)
- [Member skills and projects (decisions 978-982)](#member-skills-and-projects-decisions-978-982)

## Release 2 owner decisions on record

Where each release-2 owner answer is written down. This list only routes: the rule itself lives in the
section named. `#n` is the owner's decision log; `C-n` is the release-2 question sheet answered one by
one in #128. Process decisions (pushes, agent caps, test phases, the memory watchdog) are not product
rules and are not recorded here.

**#128, the release-2 questions.**

| Answer | Where |
| --- | --- |
| C-1 a person who gains a staff role without a factor gets one 3-day grace with a banner; then staff screens block until they enrol; member features never block | **Login security** › Mandatory staff MFA |
| C-2 per-space security rows (risk check, remembered-device days 1-90, staff session 1-720 h, idle timeout 0-1440 min, CAPTCHA, passkeys allowed, staff IP allow-list), strictest across a person's staff spaces, all lockable; platform deny rules stay global | **Login security**, **Per-space security settings** |
| C-3 the Technician built-in role; C-4 email always, Telegram/WhatsApp only after a one-time opt-in, SMS with the `sms` module; C-5 the area manager or SM approves quotes, no threshold | **Repairs and technicians** |
| C-5 (second half) an optional per-space two-person check for OFFLINE income only | Cross-cutting invariants › Money, tax and the finance ledger (`billing.maker_checker`) |
| C-6 a minimum app version x.y.z per platform; a room outage blocks new bookings by default (or warns) and lists the bookings inside it | `docs/mobile/MOBILE-APP-PRD.md`; **Repairs and technicians** (out of service) |
| C-7 the shop, one per space | **Shop** |
| C-8 switching a module off keeps the data and purge is a separate superadmin action; C-9 maintenance, To-Buy, warranty and repairs live under each parent; C-10 Space Managers switch modules, limit-gated installs and purges stay superadmin-only | **Folded modules**, **Settings authority** |
| C-11 per-person setting grants, existing holders auto-granted at upgrade, the Inventory Manager always edits rental timing | **Settings authority** |
| C-12 ID programmes live under membership; C-20 cards are fully digital with no fee; C-21 a card font library (cards only); C-28 a per-space approval switch for member-card designs by non-SMs; C-30 six Space Works templates; every organizer of an event edits and publishes its card with no approval | **Member cards, ID programmes and event cards** |
| C-13 imports become pending memberships with emailed invites; record-only rows | Cross-cutting invariants (imports never link accounts) |
| C-14 donations and sponsors under `finance.*`, guest donors via the email code, pledges, optional 80G receipts, personal and public calendar feeds | Events › **Donations, sponsors and calendar sync** |
| C-15 spending is always recorded and `finance.ledger` only hides screens; C-16 the Event Manager sees events money | Cross-cutting invariants › Money, tax and the finance ledger |
| C-17 rows a per-space restore brings back follow `merged_into` to the survivor | **One account per person** › Account merge (Merge x per-space restore) |
| C-18 staff logins travel with a space moved to another server | **Backup, restore and tenant migration** › One account per person in backup |
| C-19 no inductions before a loan; machine-service quotes and QR sessions kept | **Machines and loans depth** › Loans depth |
| C-20 (second half) venue fees for hosting; no booking no-show fee and no day or guest passes | Events › **Paid ticketing v2 and venue fees** |
| C-22 restore drills read the live key in memory only, on a throwaway database; C-23 the SM requests a self-host move and the superadmin runs it; C-24 no backup emails to spaces, an optional "archive ready" notice to the platform email | **Backup, restore and tenant migration** › Key rotation, self-host moves, restore drills |
| C-25 RLS is report-only with a warning on owner-role installs and the app always starts; C-26 re-key = a new DEK now plus a background re-encrypt | **Row-level security backstop**, **Per-space key rotation** |
| C-27 watch and push actions are Open and Mark seen only | Cross-cutting invariants (push actions are never decisions) |
| C-29 a fixed member number with a custom printed pattern | Cross-cutting invariants (member numbers) |
| C-31 a help centre for everyone plus operator guides | the in-app help centre (`frontend/src/features/help/`); no invariant section |
| C-32 applications for any event; C-33 judging needs 3 or more judges, application stages 1-20; C-34 paid places are charged after confirming; C-35 "free the place on No" is a per-event switch, off by default; C-36 full crew | Events › **Applications, review stages, attendance, crew and check-in lists** |
| C-37 hackathon emails are per-event switches, off for new events; C-38 prizes recorded by `record_payment` holders and the Event Manager, append-only; C-39 a paid team's leader pays once | Events › **Judging extras, hackathon money, staff lists and the gallery** |

**#77, the old-decisions audit (every open question took its recommended answer).**

- **Platform Q8, platform billing:** out of scope. There is no platform ledger and no platform plans.
- **Platform Q9, self-serve organization creation:** kept as built. It is a global platform switch,
  `ORGANIZATION_SELF_CREATION_ENABLED`, default off, for verified accounts and capped
  (`ORGANIZATION_SELF_CREATION_MAX_OWNED`, `ORGANIZATION_SELF_CREATION_MAX_PER_DAY`). An organization
  never gives its members access across the spaces it is linked to. See **Organization self-service and
  governance**.
- **D2, organization self-creation, and D5, the Helm chart:** both kept as built. The chart
  (`charts/spaceworks`, `docs/helm.md`) stays unpublished; the two published images are unchanged.
- **E1/E2, the fixed-role exceptions:** confirmed as built; see the fixed-role upgrade under
  Cross-cutting invariants.
- **Theme:** the app follows the OS theme until the user chooses (`frontend/src/lib/theme.ts`).
- The other #77 answers live with their areas: §11 #1 (publishable-key rotation with a grace window)
  under **Per-space key rotation**; 9c/9e (no offline direct handout; a failed handout is redone online)
  and D7 (accepted requests expire and release stock) under **Machines and loans depth**; C#6 (a restore
  revokes live station credentials) under **Backup, restore and tenant migration**.

**#161-#176, rules that reach the product.**

- #162(1): with member password sign-in off, people who hold a staff role still sign in with their
  password; staff are never locked out. Every failed password then gets the same 403, so the answer never
  tells who is staff (`login_context.closed_refusal`). #162(2): native member grants and claim sessions see no staff
  authority (**One account per person** › RBAC, session authority).
- #163A price-drop refunds and #171 prepaid-job cases: **Price-drop refunds**. #163B per-space Metabase:
  **Per-space analytics**.
- #169 confirmation emails attach a calendar invite: Events › **Paid ticketing v2 and venue fees**.
- #170 the public stats page: **Public stats page**.
- #173 native event-role grants: Events › **Judging extras** and `docs/mobile/MOBILE-APP-PRD.md`.
- #174 walk-in claim sessions are refused on the machine-job upload and submit routes; walk-ins get
  machine work through staff: **Machines and loans depth**.
- #176(2) proprietary maker file formats with no owner samples are waived from the real-tool export test
  for this release.

## One account per person (release 2, lane U-A1; #63, #65, #66)

Owner decisions #63/#65/#66 reverse the account split (D1–D12): **one account per person**;
staff roles are granted to that person; the superadmin stays a separate platform account.
U-A1 ships the model, the database guards, the conversion and the identity/RBAC seams below.
The login/session surface (U-A2, below), interactive merges and deletion (U-C, "Account merge" below
and "Account deletion") and portability (U-D) have landed, and so have the staff-roles API, staff
invitations and the one-session console (U-B, "Staff roles on people" below).

**Kinds.** `User.account_kind` stays non-null. `member` IS the person (shown as `person` in the
API); `platform` is the superadmin (`is_superuser` + `role=superadmin`); `staff` survives only
for **inert shells**: legacy retired staff accounts and accounts merged into a person
(`merged_into`, PROTECT self-FK, + `merged_at`). Constraint `user_account_context`: shells are
inactive, tenantless and retired or merged; people and platform accounts have no
`staff_makerspace`, `retired_at` or `merged_into`. `accounts_guard_context` allows a kind change
only inside a unification run (`app.account_unification_run_id`: staff->person by the
conversion, person->merged shell by U-C's merge engine), inserts a shell or remaps
`merged_into` only for the exact running tenant import (`app.account_shell_import_job_id`), and
never deletes a shell. New accounts are people or platform (`UserManager` refuses `staff`).

**Identity seam.** Code never reads `account_kind`/`staff_makerspace`; it asks
`accounts/staff_identity.py`: `is_person`/`person_q`, `is_platform`/`platform_q`,
`is_shell`/`shell_q`, `has_staff_role(user, makerspace_id=None)` and `staff_makerspace_ids`
(active, valid staff-track rows in servable spaces), `staff_holder_q`, `has_elevated_authority`
(staff role, organization authority or a resource grant; the superadmin is exempt),
`actor_ids_for` (the person plus every shell merged into them, transitively: read history
with it) and `require_staff_mfa(user, claims, route=None)` (the staff gate: VERIFIED factor proof,
the 3-day grace, the staff session clock; see **Mandatory staff MFA** under Login security). The
remaining raw readers are model/constraint/guard code, creation writes, `DeviceGrant` columns,
the `/control/` session-binding key and the files of U-A2/U-B/U-C/U-D.

**Email and identities.** `uniq_person_email` (case-insensitive, non-empty, kind `member`)
replaces `uniq_member_email` and `uniq_staff_space_email`; platform email stays separately
unique; phone and Telegram uniqueness stay person-scoped. Nothing merges on email alone (#65).

**Membership tracks.** `MakerspaceMembership.track` is `community` or `staff`, unique per
`(makerspace, user, track)`, immutable once written (trigger), with per-track status. A
community row holds Member alone; a staff row holds built-in staff roles: Space Manager alone,
every other built-in staff role combines (keyed on role properties, so Technician and Shop
Manager need no trigger change). Platform accounts hold no rows; a merged shell keeps only
revoked rows. Staff-track rows are revoked, never deleted, outside the exact tenant purge
(`app.tenant_purge_makerspace_id`, or the legacy retirement GUC B2's restore sets). Membership
FKs are pinned to their track by deferred triggers: machine-type scopes and additional roles
reference staff rows; claims, OIDC intents, calendar feeds, event presentations,
certifications, import adoption, terms, cards, profiles and presence reference community rows.

**Managers fail closed.** The default `objects` manager, and so every reverse relation
(`user.makerspace_memberships`, `makerspace.memberships`), returns COMMUNITY rows only.
Staff authority reads `MakerspaceMembership.staff_tracks`; `track_manager(track)` picks one
known track; `both_tracks()` is the explicit "whole relation to a space" read (notification
recipients, PII scope) and never authority. `all_tracks`/`_base_manager` on memberships are for
backup, tenant migration, export and purge only (guard test `test_membership_tracks.py`). Join
lookups (`makerspace_memberships__...`) are NOT filtered by a manager; add `__track` where it
matters. A community revocation refuses a staff row (the staff-roles service revokes those).

**RBAC.** `resolve_scope`/`scope_by_makerspace` union both tracks (a person sees the spaces they
belong to and the ones they staff); `_membership_for`, `membership_role`,
`makerspaces_for_action`, `is_space_manager_identity` and machine scopes read staff rows only;
community rows never confer actions. Organization authority belongs to the person. **Session
authority (#162(2)):** a native MEMBER grant and a claim session see NO staff-track row in RBAC, and a
native STAFF grant sees only its fixed tenant's (`accounts/session_authority.py`, set by authentication,
applied by `rbac_memberships._staff_rows`, cleared per request), so a member route calling `rbac.can`
never finds staff actions there; browser sessions and background work are unlimited. Staff quota
counts staff-track rows. Only the superadmin grants, changes, revokes or restores the Space
Manager role (`role_membership_writes.assert_space_manager_change_allowed`, code
`space_manager_superadmin_only`; #110, #111 Q14). `makerspaces/staff_role_grants.grant_staff_role`
grants roles to an existing person (audited `staff_role.granted`); it never creates an account.
The community restrict/restore switch refuses a person who holds staff roles.

**Conversion (accounts 0049/0050, makerspaces 0114).** 0114 adds the track and backfills
`staff` for staff accounts' rows. 0049 refuses before any schema change while live staff exist
unless `ACCOUNT_UNIFICATION_ACK` equals the `plan_sha256` that `manage.py
account_unification_report` prints (dry run, text|json, reads only pre-unification columns;
lists roles, holds, MFA, last-manager checks, candidate pairs and, informationally, open PII
windows and security locks). 0050 converts each staff account in place under the unification
GUC (lock order Makerspace -> User -> envelopes): kind `member`, `staff_makerspace` NULL, the
staff row and roles kept, email re-stamped unverified (#65), a colliding email/phone/Telegram id
moved to an encrypted hold (a person's existing address always wins; two staff sharing one
address both hold), credentials revoked and `credential_generation` bumped; one append-only
`AccountMergeRecord(decision=converted)` with a deployment-key snapshot and one audit
`account.converted` each. Then every native device grant and family ends (members' too, #66),
staff recovery envelopes and open staff invitations are revoked, the deployment
`auth_generation` advances, the context check is validated and `uniq_person_email` is created.
No community membership is created for converted staff (#66). `User.role` is left as it was.
Irreversible: restore the pre-upgrade backup to roll back. `AccountMergeRecord` is immutable
once completed except the account purge's PII scrub (`app.account_purge_user_id`);
`AccountMergeIntent` is U-C's proof state.

**Merge registry.** `accounts/merge_registry.py` classifies every relation to `accounts.User`
and every integer `*user_id`/`*actor_id` column as REPOINT, KEEP_ON_SHELL or UNIQUE_RESOLVE
(rows in `merge_registry_rows_*.py`, a hot file: append rows only). System check
`accounts.E003` refuses an unclassified or stale entry. U-C's engine walks it (read-only) and refuses
to merge while any reference is unclassified.

**Native devices and recovery.** A device grant's principal is a person; a staff grant needs an
active staff-track row in its fixed `staff_makerspace_id`, an enabled factor and attestation,
and native selection of that space reads the staff row (member grants read community rows).
Recovery envelopes are `member` or `platform` context only; legacy staff envelopes may only be
retired.

### Sign-in, sessions and native grants (release 2, lane U-A2)

**One door, two kinds.** `POST auth/login` takes `username` + `password` only (`context`,
`makerspace` and `surface` are gone; unknown keys are ignored). A person signs in by username or
email (a converted staff account whose email was held signs in by username). The superadmin is
reachable only from `PLATFORM_STAFF_ORIGINS`, by username or by an email no person holds, so a
person's address never selects the platform account. The member password switch never locks
out a person who holds a staff role. Every person method (password, social, OIDC, phone, claim,
device) issues a **person** token: `kind=person`, `surface=member` (or `verification_only`);
the superadmin's is `kind=platform`, `surface=platform`. No token carries `makerspace`,
`staff_scope` or a `staff`/`staff_api`/`delegated` surface. `surface_policy.token_kind` is the
only reader of the kind for tokens and challenge contexts.

**Staff authority per request.** `surface_policy.enforce_request` admits a person to a
`membership-only` or `delegable` route when `staff_identity.has_staff_role` covers EVERY target
(any servable space for a target-less route), then calls `require_staff_mfa` (S-A's grace and
final body live there). An invalid or multi-target route refuses. A verified custom origin pins
the targets to its space; an ambiguous origin refuses. Delegable routes are still open through
`_delegated` (organization grants, governance, resource grants). The platform superadmin keeps
Lane D's `platform_tenant_surface.admits` hook and the `platform_tenant_pii` net. Claim sessions
are refused on every staff route class in `_authenticate_claim`, and native member grants never
carry staff authority (route gate here; the payload lists no staff roles for them).

**Payload contract (frozen, `schemas_auth.AuthUserPayload`).** `kind` (person|platform),
`is_platform`, `has_staff_role`, `has_elevated_authority`, `staff_roles[{makerspace{id,slug,name},
roles[{id,slug,name}], actions}]` = the staff authority THIS session may exercise (browser: all;
native staff grant: its tenant; native member grant and claim: none), `makerspaces` = one entry
per space merging the community row, the staff row (role identity and actions) and organization
grants, with `tracks`; `superadmin_actions`; `mfa_grace_ends_at` and `mfa_enrolment_due` (S-A, #128 C-1);
`session_authority` = member | native_staff | platform | verification_only. `account_kind` stays
one release as a deprecated alias (`member` = person); `staff_makerspace` is gone.

**Cookies.** Exactly two refresh cookies: the person's (`AUTH_REFRESH_COOKIE`) and
`refresh_token_platform`. Refresh/logout `context` is `person` (default; the release-1 names
`member` and `staff:<slug>` are accepted for one release and mean person) or `platform`. A person's refresh passes the member origin policy (which includes
every staff console origin); the platform's passes the staff origin policy. For one release,
logout and logout-all also expire every `refresh_token_staff_<slug>` cookie the browser sends;
nothing reads them. All cookies still share `AUTH_COOKIE_PATH`.

**Native grants.** A grant's principal is a person. Member grants come from any primary method.
A **staff grant is a step-up** (Q12): device login with `authority=staff` + the makerspace slug,
or `POST auth/device/staff-grant` from any active device session of the person, always behind a
real second factor (`source_for == verified` and `require_staff_mfa`), re-attested, fixed to one
makerspace where the person holds a staff role; its `login_method` is the primary method.
Staff routes on a staff grant require a matching `X-Makerspace-Id`. Losing the staff role
revokes that makerspace's staff grants (`services_staff_grants`: the seam U-B calls, a
membership signal, and a re-check on every request and refresh; an only-unservable space refuses
without revoking). Audits: `auth.staff_grant_issued` / `auth.staff_grant_revoked`.
`rotate_device_refresh` refuses and revokes a family minted under an older deployment
`auth_generation` (401 `session_revoked`), so the A+2 cutover cannot be ridden by an old refresh.
`MIN_NATIVE_APP_VERSION_IOS`/`_ANDROID` (semver `x.y.z`, numeric, per platform; empty = none)
refuse an older or unversioned app with 426 `native_app_update_required` at device login, the
staff step-up and refresh, before anything rotates.

**Event-role grants (#173, L21b).** A person holding an active event role (a live event staff grant for
the event, directly or through its series) steps an active device session up with
`POST auth/device/event-grant`: same attestation, app-version and verified-second-factor rules as the
staff step-up, finished through `auth/mfa/verify`. The grant (`authority=event`, `event_id` snapshot)
carries NO staff authority (`limit_staff_authority` gives it none) and the route gate
(`native_event_grants.admits_event_route`) admits only the DELEGABLE, event-targeted programme routes
of ITS event (`pk` match, `mfa_source=verified`, no `X-Makerspace-Id`, decision not `web_only`);
everything else is decided as for a member grant, so staff, tenant and other-event routes refuse.
It is revoked when the role ends: signals on `EventStaffGrant`/`EventGrantEntitlement`, plus a re-check
on every request and refresh (`services_event_grants`). The device-context trigger requires the event,
a factor and attestation. Native payloads list `event_grants` (an event grant: its own event only) and
`session_authority=native_event`; listing grants nothing. Audits: `auth.event_grant_issued` /
`auth.event_grant_revoked`. A native member grant may redeem an event staff invite.

**Recovery** is person (`member` envelope context) or platform only; the staff context and its
makerspace slug are gone. `control_mfa` is unchanged.

### Account merge (release 2, lane U-C; #65, #66, Q3/Q15–Q17, #128 C-1/C-17)

**Nothing merges on email alone.** A merge links a SOURCE into the SURVIVOR, the person signed in (a
browser or native member session; never a claim session). The source is an account whose unification
decision was `converted` (a former staff account), still a live person, never merged; converted ->
converted is allowed, member -> member is not (Q15). Refused on either side: platform accounts, shells,
tenant-dump stubs, walk-ins, a space's anonymous requester, deletion-requested, inactive or restricted
accounts, source == survivor; a gated tenant of either account refuses the confirm (`tenant_gated`).
There is no deadline (#66); `merge_suggested` in the auth payload marks a converted account that has
not linked another account yet (Q17), and U-B renders the nudge.

**Proof (`account_merge_proofs`).** `credentials`: the source's password AND its authenticator (a TOTP
or recovery code), or the source's password AND one of ITS passkeys (GAP2 M6:
`account_merge_passkey.py` over S-A's `begin_proof`/`verify_proof`; `passkey-options` checks the
password first, a wrong one counting as a failed try, and only then offers the source's passkeys on
this RP ID; `prove` takes `passkey` instead of `otp`), unavailable when the source has no factor
(`factor_enrolment_required`, said only after the password matched). `email_codes`: two fresh 6-digit
codes, one to the survivor's email and one to the source's current or held email, both required, two
separate codes even when both go to one mailbox (Q16). Codes are stored only as
`login_codes.digest(code, purpose, intent)`; an intent lives 10 minutes, allows five failed proofs in
total, its codes work once and a resend replaces both (at most three). `start` answers identically for
an identifier that names no eligible account (the intent then has no source and the survivor's own code
is still sent), throttled per person (`account_merge_start`/`account_merge_prove`) and behind the login
IP guard flag. Audits: `account.merge_started`, `account.merge_proved`, `account.merge_proof_failed`,
`account.merge_cancelled`, `account.merged`, and `membership.account_merged` in every space whose rows moved; never a code, an identifier or an address. Abandoned intents are deleted by the
challenge purge task after 30 days.

**Emailed codes never move staff authority past a second factor (aud-security P2-F2,
`account_merge_authority`).** When the source has an authenticator or a passkey and the proof was `email_codes`,
member data still merges, but its staff rows, resource and event grants, governing organization rows and API
clients or requests stay on the shell, revoked where the row can say so. The preview says so
(`privilege_diff.authority_withheld`, `roles_withheld`); proving that factor with `credentials` moves them. A new
table that grants authority to a person belongs in `account_merge_authority.AUTHORITY`.

**Preview and confirm.** The preview lists the staff roles gained per makerspace, the duplicate staff
rows (both are staff there: the survivor's roles win, the source's row stays on the shell, revoked),
rows that move or stay per disposition, the UNIQUE_RESOLVE conflicts and whether the staff-MFA grace
opens; confirm carries its `preview_sha256` and refuses `preview_stale` when anything changed. Confirm
needs recent re-authentication (`recent_reauth_required`) and `require_staff_mfa` when the survivor
already holds elevated authority. The source's factor never moves (Q3). When the survivor becomes staff
with no factor and has never had a grace, the merge completes and opens their one 3-day
`StaffMfaGrace` (`source=merge`, #128 C-1); a grace the source held moves instead (one per person, ever).

**Engine (`account_merge.py`, one atomic transaction per pair).** Lock order: Makerspaces ascending
(tenant gates held) -> the source's staff invitations -> both accounts by ascending id (`credential_locks.lock_credentials`) -> reset envelopes; every source credential is revoked first.
It walks `merge_registry` through each model's base manager (both tracks): REPOINT rows move,
KEEP_ON_SHELL rows stay (`actor_ids_for` reads them as the person's), UNIQUE_RESOLVE rows move unless
the survivor already holds the unique slot (a unique field set containing the user column, with its
condition); the loser stays on the shell, revoked where the model has `status=revoked`, `revoked_at` or
an active flag. A merged shell holds only revoked memberships (DB-enforced). The source becomes an inert
shell under `app.account_unification_run_id`: `staff_retirement.shell_values` with a `merged-<uuid>`
username, `merged_into` the survivor, unusable password. One immutable
`AccountMergeRecord(decision=merged, state=completed)` keeps the source's original identity as
ciphertext under the survivor's per-account key (the deployment key when account keys are not
configured), the roles gained and the counts; `uniq_merge_record_completed_merge` and the shell state
make a repeat impossible (`already_merged`). Old audit rows are untouched (the row MAC covers
`actor_id`, which never changes). Both addresses get a platform "accounts linked" email. The engine
refuses while any `accounts.User` reference is unclassified.

**Merge x per-space restore (#128 C-17).** Rows a per-space restore brings back for a person who merged
after the restore point follow `merged_into` to the survivor (no un-merge, no role loss) and are listed in
the restore preview (`merged_since`/`merged_followed`); a UNIQUE_RESOLVE slot the survivor already holds
keeps the archived row on the shell (a membership there comes back revoked). A shell is never
re-activated by a restore. Implemented in `backup/space_restore_merges.py` (U-D).

### Staff roles on people, invitations, and what is left of the account split

The account split (owner decisions D1-D12 and amendments V1-V12: separate member, per-space staff and
platform accounts) was reversed by #63/#65/#66. Its identity, uniqueness and membership rules, its
`<handle>.<slug>` staff usernames, its six-role staff ceiling and its three recovery contexts are gone;
the sections above replace them. What follows is the part of that design that is still current, plus
the staff-role surface that replaced staff accounts (U-B).

**Surface policy and simultaneous sessions (D5/D8/D9, V8/V10/V12)** -- SUPERSEDED by
"Sign-in, sessions and native grants" above (U-A2): one door, person/platform tokens, staff
routes admitted per request, two refresh cookies. Route classification (`delegated_routes.py`,
`accounts.E001`, unknown routes deny, a registry entry grants nothing) is unchanged.

**Staff roles on people (U-B; replaces the D2/D4/D6/D7 staff-account lifecycle).**

There are no staff accounts to create. A staff role is a STAFF-TRACK `MakerspaceMembership` row on
a person, managed through `admin/makerspaces/<id>/staff-roles/` (routes `admin-staff-roles*`, all
membership-only, recent re-authentication on reads too, and in `mfa_grace.STRICT_ROUTES`):
`GET` rows plus the viewer's policy, `POST {user_id}` grants to an ACTIVE COMMUNITY MEMBER of the
space (`not_community_member` otherwise), `POST {email}` always sends an invitation, `PATCH` roles
and machine scopes, `POST .../revoke` and `.../restore`. One policy (`accounts/staff_account_policy.py`)
decides for the API, invitations and `/control/`:

- the platform superadmin acts in every space (Lane D's surface admits it to the same routes); a
  Space Manager of the space acts on every staff row EXCEPT a Space Manager's: only the superadmin
  grants, changes or revokes the Space Manager role or a Space Manager row
  (`space_manager_superadmin_only`; #110, #111 Q14);
- nobody changes their own staff row (`self_change`); the last active Space Manager cannot be revoked
  or demoted (`last_manager`, under the tenant lock and the space's manager-row locks);
- every writer runs inside the tenant gate (`tenant_gated`, 423) and the staff quota
  (`quota_exceeded`); refusals are `{code, detail}` (`StaffRoleRefused`);
- revoking or demoting a row revokes that space's staff device grants
  (`services_staff_grants.revoke_staff_grants`); the person's member features keep working;
- audited `staff_role.granted|changed|revoked|restored`; a grant, restore or accepted invitation sends
  the person a private "you were granted a staff role" notice (stream `account`).

Space Managers no longer set staff passwords, reactivate accounts or reset factors (Q9, #66): an MFA
reset follows S-A's rule (`mfa_reset.rule_for`, `admin-staff-roles-mfa-reset`), and
`admin_api.services_user_access.reset_user_password` refuses a person with elevated authority unless
the caller is the superadmin. **A manager never holds another person's password (decision 2255).** They
cannot choose one. A temporary password is shown only when `admin_api/temporary_password.py` allows it on
the LOCKED account row: a manager of this space created the account (`staff.created`), nobody signed in, no
contact is confirmed, and no row referring to it names anything but this space. The scan walks every relation
the merge registry discovers and fails closed, so a new model needs no entry. Everyone else gets the normal
reset e-mail (`user.password_reset_link_sent`), and the answer says nothing about other spaces.

**An existing account joins a space only when its owner accepts (decision 2255).** `POST .../memberships`
with an email invites; without one it creates a NEW account whose username always gets its own ending. It
never looks an account up. An unclaimed invitation cannot be approved (only the platform admin may admit an
account whose address was never confirmed), its row shows no account to staff, and the request search does not
match one. **An address typed on a walk-in is a contact, never an identity:** it is stored as typed whether or not
an account has it, several walk-ins may share it, staff see "E-mail not confirmed", and `uniq_person_email` leaves
walk-ins out. Look an account up by email with `staff_identity.account_q()`, never `person_q()`: otherwise a desk
record blocks the real owner from signing up. Turning a whole ACCOUNT off is the superadmin's `/control/` "Disable
account" action (`staff_account_lifecycle.disable_account`, control step-up and a reason): every
session and device grant and every staff row is revoked, audited `account.disabled`; it outranks
the last-manager rule. "Re-enable account" undoes it; staff rows stay revoked until restored.

**Staff invitations by email.** An invitation binds an address (encrypted), a role snapshot and a
machine-scope snapshot, and never creates or binds an account (`StaffInvitation.account` stays null).
The link goes to the invitee only: email, plus their own chat channels when the address belongs to a
verified account (X37, `integrations.invite_chat`); staff rooms hear only that an invitation was sent.
No response ever returns `accept_url` (staff-roles, invitation resend, makerspace creation setup).
Redemption is `POST auth/staff-invitations/accept` twice, signed in to the person's own account (a
member route): the account email must equal the invitation address (`invite_email_mismatch`), then a
fresh 6-digit code emailed to it (10 minutes, 5 failures per invitation, HMAC digest bound to the
invitation and the person, stored as an `EmailVerificationChallenge` keyed `staff-invite:<id>` so it
never touches the account's own email verification) grants the role under the inviter's
re-checked authority and opens the person's staff MFA grace (`open_grace(user, "invite")`). It does
not stamp `email_verified_at`. Resend revokes the old link; revoke ends it.

**Recovery** is person or platform only; see **Sign-in, sessions and native grants** above. The
ordering rules below still hold for it.

Recovery, invitation redemption, admin password issue and deactivation share the lock order:
Makerspace, account invitations, User, then envelopes. OTP expiry, attempt budget, single use and
credential generation fence concurrent operations. Email confirmation validates the password,
clears `must_change_password` and calls `revoke_sessions_only` once: sessions/device grants and open
invitations end, generation advances once. Established MFA remains enrolled and required on next
sign-in; pre-reset MFA/reauth proofs cannot complete. Staff envelopes of retired staff or of
unservable tenants remain invisible even on the otherwise global operational envelope admin,
including direct object reads.
The operator's host command remains a platform break-glass option.

JWT issuance/rotation and session/device logout lock User before outstanding/blacklist tokens,
session markers or device grants/families; MFA/phone confirmation locks User before its proof.
These token paths take no later tenant/invitation locks.
Issuance rechecks the proved account's credential generation under that lock; rotation rechecks
revocation after waiting. Cookie logout validates CSRF and clears only the selected namespace even
when its refresh credential has expired or already been revoked.

Deactivation revokes the account's Django sessions, outstanding JWTs/browser markers, native
device grants/refresh families and push destinations, station operator leases, pending MFA,
email/phone verification, bound OIDC/GitHub attempts/social nonces, reauth proofs/intents, reset
envelopes, open invitations and personal chat challenges/endpoints. Offline replay refuses inactive
actors and revoked leases. Reactivation restores none of these and leaves an unusable password
until admin issue. Independent HMAC API clients (creator is provenance), hardware devices and
Station credentials remain separate principals.

**Shared chat binding (D10, V3).** Live uniqueness is
`(configuration, identity_digest, user)`: each account proves the shared destination independently.
Signed STOP/opt-out, START/consent renewal and inbound-window facts lock and update all live
bindings of that configuration/digest atomically. Account unlink affects only that account;
delivery callbacks remain delivery-ID-bound. Preferences and recipient envelopes remain account-keyed.

**Transport, retirement and rollout (D11/D12, V4/V5/V9/V11).** SUPERSEDED for transport by U-D:
staff roles travel as staff-track rows with their person, credentials travel to created people,
and linked people get staff roles only by explicit grant -- see **One account per person in
backup, restore, tenant migration and export** under "Backup, restore and tenant migration" and
[account-portability.md](account-portability.md).

SUPERSEDED by U-C: a tenant purge retires NOBODY. It sets `app.tenant_purge_makerspace_id` for
that exact tenant and deletes the tenant's rows on BOTH membership tracks with the graph; people keep
their accounts, credentials and global authentication history (actor ids, MACs and batch leaves
unchanged). Legacy `retired-<uuid>` shells from before unification stay as they are.

Deployment backups still project PII-free, inactive same-PK staff shells (`backup/staff_shells.py`;
the `INERT_SHELL_BOUNDARIES` entry on `accounts.User.staff_makerspace`), so `AuditLog.actor` is never
nulled. There are no sealed tenant slices any more (P1b: every archive byte is platform-readable, see
**Deployment archives**). The shell producer can only be retired after `User.staff_makerspace` is
dropped and that boundary changes; until then it is live code, not dead code. The projection and its verifier
(`backup/main_projection.py`, `main_projection_verification.py`) still treat that boundary as
`INERT_SHELL_TO_SLICE`; ordinary occupied-ID upserts and partial reversals stay refused.

The release-2 upgrade converts existing staff accounts in place (accounts 0049/0050, see **Conversion**
above); it is irreversible, so back up first. Installer/setup, target restore and host recovery use
only platform operators and never promote an existing person.

## Cross-cutting invariants (from shipped batches)

**Lock hierarchy (rounds 44–66, decision 1959, `core/lock_order.py`).**

- Discover scope before locking and revalidate it under lock. Enter source-gate admission before any
  row locks and retain it through commit. Acquire only the required levels.
- Level 0 holds the PII fence (global → tenants by PK → accounts by PK) and the audit-scope advisory
  lock. Audit sealing, key rotation and verification take the audit-scope lock first when needed.
  Then take the WhatsApp sender advisory lock → makerspaces by ascending PK → domain parents via
  `lock_domain_parent` (series before occurrences) → User rows → children → dependent rows.
- Take the strongest required makerspace lock up front. Use `FOR UPDATE` for purge,
  `FOR NO KEY UPDATE` to serialize writers and `FOR KEY SHARE` before child FK writes, including
  audit inserts. Never upgrade a held row lock, even before acquiring any child. On locking queries
  with `select_related`, name the intended lock targets with `of=` (usually `of=("self",)`).

**Tenant roles and write admission (rounds 44–66, decision 1959, `core/makerspace_admission.py`).**

- Declare a role for every locked tenant. Use `write` for every affected data owner, including
  owners of cross-tenant side effects. Use `pii_write` for a PII dependency that needs a fence only.
  Use `lock_only` for references or serialization. Only `write` obtains ordinary write admission.
- Check the canonical source gate and space controls for each write owner before locking and again
  under its makerspace lock. Recheck servability under that lock. Keep these checks in the shared
  admission helpers.
- `purge` and `archived_cleanup` authority bind to the exact locked archived tenant, database
  connection and transaction. Cascades and storage accounting inherit that authority only within
  its scope. `purge` requires the matching `app.tenant_purge_makerspace_id` guard.
  `archived_cleanup` requires source admission before byte deletion and retains admission through
  quota release and receipt removal.

**Analytics measurement ledgers (mobile 1f-1).** Consumable quantities have one finalized
source per operation: pooled service requests at completion/failure (including actual =
reserved, which writes no reconciliation adjustment), manual consume adjustments, and
every non-pool `ServiceRequestConsumption`, including productless grams. Reservations,
corrections, reconciliation deltas and retirements are separate measures; manual usage
grams and printer telemetry must never be added again. Units remain separate.
`ConsumableCostRecord` freezes the contemporaneous pool/product price in the consumption's
own measurement unit and currency minor units, with half-up rounding of the total. Current
prices use major currency units per `cost_unit`; kg/liter/meter prices normalize to
grams/milliliters/millimeters. There is no procurement fallback or historical backfill.
Unpriced consumption stays cost-unknown. Pool and inventory-product price triples are
nullable together. Productless non-pool grams currently have no priced source.

Every runtime machine status writer uses `machines/status_tracking.change_status` under
the existing machine lock: manual change, service start/release, retirement, maintenance.
It appends `MachineStatusEvent` and audit in the same transaction only for real changes.
Before the first observed edge the historical status is unknown. Manual usage may set an
active local `member` and `started_at` at INSERT only; older rows remain unattributed and
the existing UPDATE/DELETE trigger is unchanged. The optional member picker is scoped to
the resolved machine and requires permission to operate it.

Authenticated native activity is unique on `(grant, makerspace-or-NULL, local_day)`, with
NULLs treated as equal. Only the validated selected membership supplies the tenant and
its timezone; unselected requests use NULL and the deployment timezone. The short cache
uses the same triple and is populated after commit. This measures active app sessions
(grants); platform counts deduplicate grants across tenant and NULL observations.

Retained staff matrix push uses `integrations.PushDeliveryAttempt`; canonical personal push
uses envelope-parented `MemberPushDelivery` children and fenced claims. Both stamp
platform/provider source at creation; retries
update attempts on that row and successful destinations are not resent. Staff attempts
snapshot the recipient so device reassignment cannot transfer ownership of history.
Email provider source comes from the actual connection, including platform SMTP fallback;
older unknown values remain blank. Provider message IDs are retained only when returned.
Signed bounce ingress deduplicates `(makerspace, event_id)` and correlates timestamps only
on exact same-tenant message IDs; bounce and complaint timestamps remain independent.
Uncorrelated events still suppress the address. SMS outcomes contain no phone/body;
attestation outcomes contain no identifiers, proof or verifier response. Provider errors
never enter these ledgers as free text.

`InventoryStockSnapshot` is an append-only observation per `(product, local_day)` in the
tenant timezone. It reads quantity buckets through inventory availability, never rebuilds
past days, and measures **days observed out of stock**. Beat, the beat-less scheduler and
the fan-out source-gate registry must all include its daily writer.

Status, cost and stock facts travel in tenant exports; cost source IDs remap to their
domain sources. Service-module purge deletes costs for the sources it removes, while
independent manual pool usage and costs survive. Activity, push attempts, SMS/attestation
outcomes and provider replay events are runtime-only and never travel in tenant dumps.
Personal archives include a separate `runtime_activity/` section with explicit field
allowlists for own activity and push outcomes, with no device destinations, tokens,
leases or message content. Own unselected activity is included; another tenant's selected
activity is not. Account purge must delete user-linked runtime rows. The 1d contract retains immutable
usage rows and their member link to the anonymized User stub; it does not update the
usage row or its started_at. SET_NULL is the declared policy for a future physical User
delete, not permission to bypass the usage trigger. Anonymous facts survive.

**Recent reauthentication (Lane F).** `accounts.ReauthenticationSession` holds
server-only proof bound to the stable browser session ID or native DeviceRefreshFamily ID, user, surface,
deployment generation, password/email/linked-identity fingerprint and MFA version.
Refresh never changes auth_time; proofs expire after ten minutes. Device grants
skip browser Origin validation only after authentication. Password verification also requires TOTP when MFA is enrolled;
passwordless MFA holders may use replay-protected TOTP alone. Social intents are
single-use, session/origin/version bound and five-minute limited: verified linked
subject is required, never a new link. Provider auth_time must be within five minutes.
Apple requires it; OIDC requests prompt=login and max_age=0; Google requests it through
claims. GitHub, Google without fresh auth_time and OIDC without auth_time additionally need
TOTP, else verified-phone OTP, else an intent-bound verified-email code. Email codes
are single-use, ten-minute limited and attempt-capped. Passwordless MFA
enrollment instead accepts fresh social proof or a single-use, verified-email,
session-bound fifteen-minute confirmation; emailed proof never authorizes sensitive
actions by itself. Existing password checks for other MFA management remain.

Role/grant changes, API-client management and organization governance/deletion use
the shared boundary. Control has its own CSRF-protected reauthentication form and
preserves the existing control MFA gate; its proof never authorizes the SPA. Global
proof/intent mutation is source-gate exempt, while protected tenant operations still
use their ordinary fences. Proofs are global, omitted from tenant artifacts, have an
explicit excluded User edge/unique-key disposition, no scoped PII or object ownership,
CASCADE on account deletion and existing thirty-day auth-state cleanup. The complete
model graph is pinned; deployment restore generation invalidates old proof.

**Monitoring and analytics (Lane F).** `/control/storage/` is read-only and inherits
superadmin/active-account/control-MFA boundaries and lists every tenant; deployment
database/table totals remain global. Optional route metrics use
bounded compiled route/method/status labels and Prometheus multi-process files,
never raw paths/queries/credentials. Per-master directories are cleared at master
start, with a separate directory for each standard container or pod. Prometheus owns
retention. The existing metrics token gate is unchanged. Optional web telemetry is
off until configured and independently consented for its purpose. Select at most one
page-view provider; replay and diagnostics are separate. The existing trusted
Plausible manual-script/collector configuration remains compatible. Application page
events use approved route templates and empty referrers; a vendor replay SDK can still
observe permitted public DOM/URL and pseudonymous transport metadata, so prove its
payload controls rather than claiming it sees nothing. No secrets, private content,
raw query/hash, credential links, customer PII or network bodies/headers may enter
telemetry. Unknown, loading, authenticated, private and bearer routes fail closed;
positive anonymous state and safe public route are required before collection.
Credential-boundary transitions fence collection before target rendering and use a
full document navigation where isolation requires it. Session replay currently admits
only anonymous `/about`; expanding public coverage requires route/component projection
and actual emitted-payload proof. Strict-origin applies site-wide and only explicitly
approved provider origins extend CSP. A disabled provider must not collect; do not
assume disabling collection removes every boundary guard. Provider endpoints
(`makerspaces/telemetry_schema.approved_url`) refuse any whitespace, backslash, `?` or `#`
(`urlsplit` would silently drop or tolerate them) and store the canonical origin that was
checked, never the raw input. PostHog analytics and replay share one SDK instance only for the
same project and origin: the serializer refuses a mismatch and `lib/telemetry/providers.ts`
drops replay for a stale mismatched row rather than sending it into the analytics project.
See `docs/monitoring-and-analytics.md` and `docs/helm.md`; Helm retains H1
admission and requires externally prepared state, never inventing recovery authority.

**Firebase browser notifications.** Browser Firebase identities are separate from native
device grants and W3C browser-alert subscriptions; Analytics and Notifications have
independent gates. Public web project identifiers and VAPID public key are not the
encrypted platform service-account credential, and the browser project must match the
authorized server project. Before any registration can become active, a short-lived
nonce is delivered to the claimed FID; confirmation must bind the same authenticated
person, space, project and FID, with HMAC-only short-lived proof state and no nonce or
FID in logs or audit. Scoped encrypted registrations remain tenant-RLS scoped; a
platform-owned HMAC installation-owner fence and random epoch change only after proven
possession, preventing an old account's other-space registrations from delivering after
an account switch. The same person may own subscriptions in multiple spaces.

The isolated browser worker handles native `PushEvent` data directly; do not import an
SDK handler that broadcasts to uncontrolled clients. An incoming wake-up carries only
a generic kind and the owner epoch, never private notification content or recipient
identity; a stale epoch is ignored before any display or content access, and the fixed
inbox route enforces authentication and tenant scope. Freeze/suspend and resume use a
bounded, client/revision-bound protocol and current server owner check. Optional worker
failure must not brick sign-in, sign-out or ordinary workflows: bounded fallback fences
notification display, and no code may claim a JavaScript timeout guarantees immediate
worker termination. Existing native push and W3C workers stay independent. Worker
coexistence, stale/in-flight account-switch handling and actual delivery require browser
and provider verification; a configured project is not delivery proof.

**Makerspace local days** go through `makerspaces.local_time`; never derive a tenant's day from deployment UTC or the browser zone. Opening hours are advisory (empty = always open; dated exceptions replace a day), and public bootstrap exposes timezone/hours only. Country remains staff-only. The profile currency is `MakerspacePaymentSettings.default_currency`; existing charge currencies never change with it.

**Self-host vs managed SaaS (all managed features dormant by default).** `PLATFORM_DOMAIN_SUFFIX`
blank/whitespace ⇒ `domain_verification.is_self_host()` is True ⇒ **every managed feature is inert**
and single-domain behavior is byte-for-byte unchanged (self-hosters unaffected). Self-host trusts a
SUPERADMIN-set custom `frontend_domain` immediately (no DNS TXT challenge: the operator's word is
proof). Since #192 a Space Manager may set the domain on self-host too, but theirs is PENDING and
gets no trust until the same DNS TXT challenge managed mode uses passes (`domain_verification`:
`apply_domain_change(operator_trusted=...)`, `verify_domain` runs the TXT check for a non-superadmin
and never downgrades an already VERIFIED self-host domain). The staff-origin/CORS allowlist is
process-global, so a tenant-set origin trusted without proof would be a cross-tenant token-theft
vector: nothing may trust a self-host domain on save any more (the old `post_save` auto-verify is
gone); only the superadmin's writers, `verify_domain` and the operator's explicit
`reconcile_selfhost_domains` command set VERIFIED. Managed mode adds `<slug>.space-works.tech` provisioning + tenant self-serve custom domains on one
shared instance (no per-tenant DB). **VERIFIED is the trust gate** — a `frontend_domain` grants CORS/
staff-origin/bootstrap/Host/TLS trust only when `frontend_domain_status=VERIFIED` and non-archived.
**Hide from the platform (#192)** is `hidden_from_central_directory`, independent of any domain (the
old `ck_makerspace_hidden_requires_domain` constraint is gone). It is a Space-Manager setting written
through `settings_authority.assert_setting_write(..., "public_site", "hidden_from_central_directory")`
and audited as `settings.changed`. Every central listing reads it: `website_directory.directory_spaces`
(Discover, cross-space search, sitemap, organization catalogue), `PublicMakerspaceListView` and
`events.directories.partner_makerspaces`. It is a discovery hide, never authorization: slug and
verified-domain routes keep serving the space, and the superadmin keeps seeing it (#110); the platform
overview counts it only with the excluded toggle (#183A).

**Managed hosting requests (platform-level, dormant on self-host).** `apps/hosting_requests/` lets anyone
ask to host a makerspace (`/hosting`) and lets an existing makerspace or organization send an invitation
that pre-fills the request. `admin_available()` permits managed hosting or self-host with
`PUBLIC_SPACE_REQUESTS_ENABLED` (decision 295). `public_available()`
additionally needs `email_enabled()` and `PUBLIC_APP_BASE_URL`. Every public and staff view calls
`require_public_available()` first (404 otherwise); `/config` carries `hosting_requests` only when public
availability holds; the `/control/` admin and its `_managed_item` sidebar entry are hidden on self-host; the
add form's hidden `hosting_request` field is rendered and honoured only when `admin_available()`.
- **One writer.** `hosting_requests/workflow.py` is the only code that assigns `HostingRequest.status`
  (literal `ALLOWED` pairs; anything else is `HostingRequestConflict`, 409 `invalid_transition`; field
  problems are 400; unknown/expired tokens 404). The `/control/` accept action only **marks** a request
  accepted and emails the applicant. The web console's **Approve** and `/control/`'s **Approve and
  create** share `space_controls/onboarding.py`. It assigns the owner before locking the request and routes
  acceptance and linking through the workflow. When sending a Space Manager invitation, it turns on the
  space's `email` module first. A Join invitation into the selected inviting organization grants plain
  membership with no governance or delegated actions (decision 2039). The writes commit together and
  invitation mail goes after commit. No trial (#185). Rejection needs a 10–2000 character reason that is emailed and kept
  after redaction (the reject form warns not to include personal details).
- **Changes requested and resubmit (R2 L2, X31).** Only the superadmin, from `/control/`
  ("Request changes"), moves `submitted -> changes_requested` with a 10–2000 character note; the
  access token is rotated and the new status link is emailed with the note. The applicant edits
  the space fields and resubmits with that link (`public/hosting/requests/resubmit`, 404 while
  `HOSTING_REQUEST_RESUBMIT_ENABLED` is false), which returns the row to `submitted`. Every step
  appends a `HostingRequestRevision` (kind, note, changed field names) -- the review history the
  applicant sees. An unanswered request for changes is dead after 90 days: personal details,
  the open note and every history note are wiped (#49); the history rows stay.
- **Authority, no new action.** A makerspace invitation needs `MANAGE_MAKERSPACE` in that (servable)
  makerspace; an organization invitation needs a member account holding `MANAGE_ORGANIZATION_MEMBERS`
  (`lock_governance_membership`). **"Join <organization>" is offered only when the inviter governs that
  organization**: always for an organization invitation; for a makerspace invitation only when the inviter
  is a member account governing the space's active owner organization. A staff Space Manager's invitation
  therefore never offers Join (`join_offered=false`, the organization is not even locked). Governance is
  checked at creation only; cancel re-runs the authority for the route's scope.
- **Owner by default, superadmin override (#49).** For Join, the pre-filled add form names the inviting
  organization as owner; for Own, a new organization name. A Join whose organization is gone or inactive
  fills **neither** owner field and the request shows a warning, so the add form's exactly-one rule forces a
  choice — never a silent switch to Own. `link_created_makerspace` runs inside the add view's atomic block
  after owner assignment, requires an accepted, unlinked request, and never compares the chosen owner with
  the applicant's choice; a refusal rolls the whole creation back and the redirect keeps the query string.
  "Create makerspace" is a custom admin URL (registered before the defaults) that re-authenticates first,
  so the superadmin starts the add form inside a fresh 10-minute window.
- **Bearer tokens.** Invitation and status tokens are 32-byte random values sent only in a URL fragment
  (`/hosting/invite#token=`, `/hosting/request#token=`) and stored as SHA-256 digests. The only HTTP
  response that ever carries one is the inviter's one-time `invite_url`. The status link also verifies the
  address on first open; the request reaches review only after that.
- **Enumeration-safe intake.** Submit always answers the same 202 — honeypot, per-address overflow
  (`HostingRequestEmailThrottle`, called manually, never in `throttle_classes`) and a real submission are
  indistinguishable — and the verification mail is generic (no applicant-supplied text to an unconfirmed
  address). No route takes an email as a lookup key; the inviter's list never shows applicant details.
- **Lock order:** makerspace → organization → organization membership → hosting row.
- **Data classification.** `hosting_requests.HostingRequest` is OMITTED from tenant export and dumps; its
  `invited_by`/`decided_by` edges are declared and never expand a portable closure; makerspace, organization
  and user links are `SET_NULL`, so a tenant purge leaves the platform row with null links.
- **Retention.** A daily beat task (`hosting-request-retention`, also in `run_scheduled_tasks`) deletes
  unconfirmed public submissions after the 48-hour confirmation window and subsequent seven-day recovery
  window (decision 1673), once the current link has expired. It wipes applicant details (name, email, phone,
  description, website, invite note, new organization name, both token digests) 90 days after a request
  died — rejected from `decided_at`, withdrawn from `withdrawn_at`, never-completed invitations from
  `invite_expires_at`, and unanswered requests for changes from `changes_requested_at`. Status, space name,
  location, slug, owner choice, inviter links, decision fields and
  the rejection reason are kept as the decision record. Accepted requests are retained. **Hosting-request
  email logs follow the request's retention:** applicant mail carries `source_kind="hosting_request"` and
  `source_id`, and those `EmailLog` rows are deleted with the unconfirmed request or the 90-day redaction. The
  sweep runs on self-host too, so a deployment that left managed mode still honours the wipe.
- **Reserved `/hosting`.** `hosting` is a reserved top-level segment. On the central origin `/hosting`
  shadows any pre-existing public handle named `hosting` (accepted; such a profile stays reachable only
  through `/m/…` or a redirect).
- **Named exceptions.** *Console parity:* owner decision #190 supersedes #47: review (list, history,
  approve-and-create, request changes, reject) is in the web superadmin console's Spaces tab, with
  `/control/` as the fallback. `expected_members` (the size the applicant expects) is optional and
  informs the review only. *Audit:* unverified public submissions and the retention sweep's
  deletions/redactions are deliberately unaudited (the sweep logs counts only); verification, every later
  transition, invitation creation/cancellation and the makerspace link are audited with literal actions
  and no free text.


**Installer-managed subdomain TLS is explicit opt-in.** `PLATFORM_SUBDOMAIN_AUTO_TLS` defaults off,
retaining the origin-certificate SaaS edge's refusal to issue platform-subdomain certificates on demand.
Guided hosted platforms enable it for public ACME: admission still requires an exact registered
`frontend_domain` in VERIFIED state on a non-archived tenant. Arbitrary suffix-matching hosts are never
admitted. The first API hostname and apex are operator-configured infrastructure names.

**Managed fair-use limits (dormant on self-host).** `apps/makerspaces/limits.py` `resource_limit(ms, key)`
(self-host → None = unlimited; per-space `resource_limit_overrides` JSON, else `MANAGED_RESOURCE_LIMITS`)
+ `check_quota(ms, key, *, adding)` called **inside each creation service's `transaction.atomic()`**
(self-locks the makerspace row; raises DRF 400 `{"limit": …}` / typed `limit_reached` at cap). Storage
counter (`add_storage`/`free_storage`) charged at finalize; `recompute_storage` management command is the
authoritative reconciler. Email daily cap via `integrations.DailyEmailCounter`.

**Limits by module and platform defaults (decision 328a, 1.0.0).** Resolution is one order in all three resolvers
(`limits_core.resource_limit`, `space_quotas.quota_limit`, `platform_limits.platform_limit`): space override, hosted
plan, `PlatformLimitDefault` (`managed_hosting/limit_defaults.py`, superadmin-set, audited), then unlimited; nothing
is stored by default. `makerspaces/limit_modules.py` gives every key one home module and every module either keys or
a reasoned exemption (guard: `tests/limits_0120/test_module_coverage.py`), so a new module or key cannot ship
unlimited by accident. A new key needs: `limits_core` set, `extra_quotas.SPECS`, a counter in
`extra_quota_counters*`, `limit_registry` ENFORCEMENT + AREA_OF, `limit_modules.KEY_MODULE`, `limits_role.AREAS`,
and the frontend `limitCopy`. A limit refuses only the START of something new (typed 409) and never touches
existing data, reading, exporting, settlement, refunds or returns. `SpaceLimitThreshold` is derived marker state:
`limit_thresholds.sweep_space` notifies once per 80/100 crossing (inbox event keys are per month) and resets under 80.

**One domain per makerspace.** `Makerspace.frontend_domain` (case-insensitively unique) is the single
frontend-registry field (the old per-type `TenantFrontend` model is deleted). Two origin helpers in
`platform.py`: `makerspace_staff_origins` (ONLY the exact `https://<frontend_domain>`, feeds refresh/
logout CSRF + the origin→tenant guard) vs `makerspace_public_origins` (that ∪ `cors_allowed_origins`,
feeds general CORS + publishable-key validation) — so an API-client/public origin can make
publishable-key calls but **can never mint a staff session**. `origin_scope.py` hard-scopes a browser
staff request to its domain's makerspace; origin-less (server) requests fall back to `MakerspaceMembership`.

**Superadmin is always on (owner decision #110).** The platform superadmin holds global authority in
every servable makerspace: `rbac.can`, `effective_actions`, `scope_by_action`, `makerspaces_for_action(s)`,
`resolve_scope` and `is_space_manager_identity` exclude only archived and otherwise unservable spaces
(`archived_makerspace_ids` / `_exclude_archived_ids`), never a per-space switch. There is no hidden-space
403/404/empty-200 contract, no slim `/control/` row, no Platform-Email precondition and no
space-manager-only re-enable. Platform dashboards, reports, ledgers, `/control/` lists and FK widgets,
API-client reads and organization grants all cover every servable space, and scheduled work
(`rbac.scope_for_scheduled_work`) runs for every servable space. Platform accounts have no memberships; a
local manager is a person holding the Space Manager role on that space's staff track. Only the
superadmin manages Space Managers (D7).
`accounts/rbac_superadmin.py` now holds only the identity helpers; keep its path, which
`tenant_migration.authority_guards.AUTHORIZATION_SOURCES` pins.

**Superadmin console parity (owner decision #115).** The superadmin sees and uses everything a
space's Space Manager does, in every servable space:
- *Surface.* `accounts/platform_tenant_surface.admits` lets the platform superadmin (platform kind,
  superuser, superadmin role, never native) into every `membership-only`/`delegable` route outside
  `/api/v1/auth/`. It opens the surface only: each route's RBAC (global for the superadmin), module
  gates, servability, recent re-authentication and audit still apply, and every change is audited in
  that space with the superadmin as actor. Do not add per-route platform mirrors; the
  `platform-tenant-*` report routes predate this and remain for the platform dashboard.
- *Console.* `/auth/me` carries `superadmin_actions` (the grantable set; `[]` for everyone else). The
  console passes them only once a space is chosen, so `getStaffAccess` shows exactly that space's
  Space-Manager tabs beside the platform tabs, and only the platform tabs before a choice. Tabs that
  belong to a person -- My channels, Organized events, Organization analytics, Assigned resources --
  stay off, because their endpoints are per account, not per space.
- *Email (#115a).* Provider and sender (`api-settings`, re-auth), templates, the delivery test (mailed
  to the superadmin's own address) and the space's delivery log are all Space-Manager routes, so the
  superadmin reaches them through the surface rule; each write is audited in that space.
- *PII.* `accounts/platform_tenant_pii.PlatformTenantPiiMiddleware` masks person data in every
  response to an admitted superadmin request unless `pii_seam.pii_visible` allows it (#111 Q12, #114):
  DIRECT keys (email, phone, names, requester/contact fields, `to_email`, answer snapshots) always,
  GENERIC keys (`name`, `note`, `subject`, bodies) only inside a dict that carries a DIRECT key. The
  response gains `X-PII-Masked: 1`. A JSON write containing the mask is refused 400
  `pii_access_required`, so a masked value can never be saved back. Masking is presentation only.
- *Reports (#115b).* Inside a space the superadmin reads every report, analytics page and export the
  Space Manager does; an `identity_bearing` report or export additionally needs a PII window on that
  space (`report_subjects.require_report_action`, 403 `pii_access_required`); the deployment aggregates (`analytics-aggregate`, `report-*-aggregate`,
  `ledger-aggregate`) and the platform dashboard's "Compare spaces" table total and compare across
  spaces; each space's `/control/` page links into its reports (`admin_console_links.py`,
  `?context=platform&space=<slug>`).
- *Pages.* `public_page_authority.reject_platform(actor, tenant=True)` admits the superadmin to a
  makerspace's own page and its events' websites; organization pages stay owner-only.
- *Guard.* The local parity test walks every tenant staff route as a Space Manager and as the
  superadmin and fails on any route the Space Manager opens and the superadmin cannot. Gaps are fixed,
  never allow-listed. `Makerspace.superadmin_access_enabled` is gone: `makerspaces/0110` dropped it
(after `backup/0030`, whose historical RunPython read it). Server-side operator recovery remains outside
application authority.

**Makerspace archive → purge (superadmin, `/control/` only).** `Makerspace.archived_at` is the
single soft-delete flag; archive scoping is threaded through central rbac + all aggregates + public +
token-status surfaces (archived is invisible everywhere but `/control/`). `lifecycle.py` is the single
lifecycle source. Its public decision services independently require an active platform superadmin.
Unarchive still refuses an active migrated-out handoff. **Purge** is break-glass. One
`transaction.atomic()` records permanent, FK-free `TenantPurgeObjectReceipt` rows for exact
object locators, deletes the full `PROTECT` graph in dependency order and writes both
platform-scoped purge audits. A failed audit rolls back the graph and its receipts.
After commit and on the scheduled storage sweep, receipts delete all exact-key versions and
verify absence. Failures become due again after one hour. Successful receipts recheck every
six hours to catch late presigned writes. The importer reserves those keys against reuse.
An endpoint change or deployment recovery pauses deletion until the original storage is
reachable under normal recovery state.
- **Affected owners must admit the purge (decision 1959).** Discover and admit cross-tenant owners
  before locking the graph and recheck under their locks. A frozen owner refuses the whole purge
  with its typed HTTP 423 (for example, `tenant_migration_quiesced` or `space_read_only`), preserving
  the archived tenant and the related rows. Use `require_open_space` for those other owners.
- Self-host: `SET LOCAL session_replication_role='replica'` (all triggers off; FK off — ORM does
  CASCADE/SET_NULL in Python).
- Managed Postgres (`MANAGED_POSTGRES=True`, e.g. Supabase forbids `session_replication_role`):
  `SET LOCAL app.allow_immutable_delete='on'` (only OUR immutability triggers bypass; FK stays on).
- **Tenant-owned append-only/immutability triggers are purge-aware**: DELETE allowed only under GUC
  `current_setting('app.allow_immutable_delete', true)='on'`; UPDATE always blocked (audit/0003 style).
  A new PROTECT-FK + immutable model must add itself to the purge graph **and** the drift-guard.
- **A colleague's photo may prove a handover** (decisions 2261, 2276): a reviewed issue, a return, a direct issue, a
  direct return and a problem report accept a photo that another staff member of the same space took; a direct return
  asks that person's upload right again. The audit row holds both people: its actor recorded the handover,
  `uploaded_by_id` took the photo. A borrower's photo or one from another space answers a direct return like an
  unknown one.
- **A drain outlasts every upload address** (decision 2262): `LONGEST_UPLOAD_URL_SECONDS` is the longest of the four
  upload lifetimes, both `*_PRESIGN_DRAIN_SECONDS` are raised to it, and `require_drained_ttl` refuses to sign a longer
  one. A new writer takes its lifetime from those settings, never from a number of its own.
- **The evidence-photo guard has exactly one other DELETE path** (phase 11): abandoned-upload
  cleanup's transaction-local `app.evidence_abandoned_delete_id = '<exact photo id>'`. It is a
  transaction flag, not a role. The trigger honours it only for that `OLD.id`, only for an
  `unconsumed` row with its exact `EvidenceAbandonedUploadReceipt`, and only when all six inbound FK
  tables and every workflow-consumption audit are absent. Purge deletes the two now-`PROTECT` photo
  sidecars (`EvidenceUploadFinalization`, `EvidenceObjectRetentionState`) explicitly before the
  photos and never deletes receipts: they are FK-free, have **no** purge hatch, and keep reconciling.

**Superadmin space controls (#185, #190; `apps/space_controls/`).** Suspend, read-only, transfer
ownership, scheduled archive/purge, announcements and health cards; superadmin-only, recent re-auth on
every write, audited (`space_control.*`), the web console primary and `/control/` the fallback.
- **Suspended is a lifecycle state.** `Makerspace.LifecycleState.SUSPENDED` makes the space unservable
  (except for the admitted superadmin, below), so rbac, origin scoping, public lookups and
  `servable_queryset` sweeps refuse it with no new code.
  `is_servable(..., allow_archived=True)` (the capability/settlement path) admits a suspended space like
  an archived one, and `lookup.get_makerspace_by_public_code(allow_archived=True)` finds it: **money a
  payer already sent must settle** in a paused space exactly as in an archived one.
- **One write guard.** `space_controls.write_policy.assert_space_writable` runs inside the source gate's
  single `_assert_gate_state`, which every tenant write already passes (gate middleware, late DRF guard,
  `tenant_write`, Celery `TenantGateTask`, `fanout_tenant_write`, notification and email delivery). Its
  refusals subclass `SourceMigrationGateClosed` (`space_suspended`, `space_read_only`, HTTP 423), so every
  existing frozen-tenant handler applies. Never patch a view to check these states.
  - SUSPENDED refuses every write in every context except permits: `CONTROL_ROUTES` (the superadmin's own
    controls), `SETTLEMENT_ROUTES` (payment and hosting-invoice webhooks), `SETTLEMENT_OPERATIONS`
    sweeps and the named privacy cleanup operations below. Queued messages are held, never dropped,
    and go after unblocking.
  - **Paused cleanup is narrowly named (decisions 1621, 1959).** `paused_cleanup_permitted()` uses
    `PAUSED_RETENTION_OPERATIONS` for `evidence_object_expiry`, `evidence_abandoned_upload_cleanup`
    and `expired_data_export_purge` on paused, unarchived tenants. These operations still pass source
    admission. `require_open_space()` disables the permit.
  - READ-ONLY is enforced only where `enforcing_read_only()` is active: unsafe HTTP requests (exports,
    PII windows, opt-outs and the controls excepted) and fan-out sweeps not in `READ_ONLY_OPERATIONS`
    (renewals, bulk imports). Delivery, expiry, retention and settlement continue. New sweeps default
    to "skip in read-only"; add an operation to the allowlist only if it creates nothing.
  - **The superadmin is never switched off (#195, applying #110/#190).** `superadmin_bypass` admits a
    live platform superadmin's writes in either state, and audits each one once per space and request
    or job as `space_control.superadmin_bypass` with `bypass_space_control` = `read_only` | `suspended`.
    The gate middleware recognises a valid platform-superadmin bearer token before authentication
    (`pending`: it admits only the middleware's own boundary check); the authenticated late DRF guard
    (`assert_request_write_allowed(request, user=...)`) confirms it or revokes it; `/control/` is
    confirmed by `AdminSourceGateMixin`. A Celery job queued by a confirmed superadmin action carries
    the actor in a publish header and re-verifies it on the worker. Locked HTTP refusals follow the
    admission rules below. The web console shows a warning banner and confirms before the first write
    (once per space every ten minutes).
  - **Reads: a paused space is servable for the superadmin only.** `servability.admit_superadmin(user)`
    runs in the authenticated late gate (`accounts.authentication._assert_source_gate`) and for a Celery
    job inheriting a confirmed bypass; `ServabilityScopeMiddleware` / `request_scope()` bound it to one
    request or job. While admitted, `is_servable`, `servable_q`/`servable_queryset` and
    `unservable_makerspace_ids` treat SUSPENDED like ACTIVE, so rbac (through the pinned
    `archived_makerspace_ids`), lookups and every servable query open the paused space to the superadmin
    and to nobody else. Archived spaces stay unservable. A control that must know the real state (pause,
    archive) checks `lifecycle_state` explicitly; archiving a paused space ends the pause first.
- **Notices name only the viewer's own spaces.** `platform-notices` lists, per announcement, the viewer's
  spaces it reaches (`makerspace_ids`) and those where it reaches them as a member
  (`member_makerspace_ids`); member pages show only the latter. Never another target space's id.
- **Reasons never enter the audit log** (append-only). A paused space's private reason is shown only to
  the superadmin; everyone else gets the generic sentence. Mail to Space Managers is platform mail
  (`makerspace=None`), sent after commit, so a paused space's gate or `email` module can never mute it.
- **Schedules** (`SpaceControlState.archive_on` / `purge_due_at`) run hourly as the superadmin who set
  them, re-validated at run time (held and audited once otherwise), through `direct_archive` and
  `lifecycle.purge`, so the archival-money and two-key rules are unchanged. Reminders: 7/1 days before
  an archive, 30/7/1 before a purge; one mail when several thresholds are already past. Unarchiving or
  pausing clears a purge that no longer applies. Lock order: makerspace -> control state.
- **Transfer ownership** composes the staff-role services only (grant/change/restore/revoke, invitations),
  so the last-manager, Space-Manager-is-superadmin-only, quota and tenant-gate rules still hold.
- **Data.** Every new model is OMITTED from tenant export and dumps; user FKs are `SET_NULL` and in the
  merge registry; RLS polices the per-space rows through their direct makerspace FK.

**Locked tenant HTTP writes default to concealment (decision 1672).** The HTTP tenant registry
(`tenant_migration/http_tenant_registry.py`) declares how to resolve ownership before dispatch or why
an API route has no tenant. When the gate refuses a write with a resolvable tenant and no route/method
write-authority declaration, the default admission path limits the 423 lock notice to a live platform
superadmin or an active person with `manage_makerspace` in every target space who passes route admission.
A declared operation can show the notice to a narrower role after checking its action and relevant object
scope. Other callers receive the same response bytes as for a nonexistent target. `locked_request` runs
admission and the refusal before the handler, without writing the target or recording session or
credential activity.

The Django URL checks and coverage command use the active URLconf. `tenant_migration.E010` catches a
missing API tenant declaration, `E011` catches `parity_pending`, `E012` catches a declared action check
that cannot run before dispatch, and `E013` catches a tenant write whose ownership cannot be resolved
before dispatch. `manage.py tenant_route_coverage` prints `DECLARED`, `DEFAULT_CONCEALED`, `UNRESOLVABLE`
and `UNCOVERED`. The last two count unresolvable operations. The generated parity test uses a sentinel
handler for each enumerated write to verify that concealment answers like a missing target before dispatch.

**Managed hosting (off by default; #187A, `apps/managed_hosting/`).** `MANAGED_PLANS_ENABLED` (default
false) AND a managed deployment are both required; `MANAGED_BILLING_ONLINE_ENABLED` (also false) adds
online checkout. **With the switch off nothing is visible or enforced** (#187B): every route 404s,
`/config` has no `managed_plans` key, health cards have no `plan` key, `/control/` hides the lists, and
every hook returns its old answer first. Keep it that way: a new hook must check `plans_enabled()` before
any query.
- **Built on the fair-use limits.** `limits_core.resource_limit`: per-space override > plan > the
  deployment default. Plan-only monthly keys (`email_monthly`, `sms_monthly`, `whatsapp_monthly`,
  `events_monthly`) are enforced at the seams the daily caps use; `allowed_modules` at
  `module_install.install_module`. At 100 % the refusal is `plan_limit_reached` (DRF 400 with `limit`);
  from 80 % the Space Manager's usage shows `warning`.
- **The `boxes` quota counts active boxes (decision 1657).** Creation and reactivation take the
  makerspace row lock before counting and hold it through the write, so concurrent callers cannot both
  claim the last slot. The QR API returns HTTP 409 `boxes_quota_reached` at capacity. `/control/` uses
  `CapacityAdminMixin` to surface the same code as a form error before saving. Deactivation and edits
  that consume no new slot remain possible at capacity.
- **Trials and non-payment reuse #185's read-only mode** with `source=trial_expired` /
  `payment_overdue`; an automatic lift undoes only its own source, never a manual read-only.
  Non-payment enforcement runs only while the superadmin's `auto_enforce_enabled` is on (default off).
- **A space read-only for non-payment can always pay (decision 2212).** `write_policy.HOSTING_PAYMENT` opens only
  the routes in `PAYMENT_ROUTES` (the hosting checkout), and only when the read-only source is `payment_overdue`.
  Suspended, manual and trial read-only spaces gain nothing, and every other write stays refused.
- **Money never moves without the payer acting.** No stored card, no automatic charge: the Space Manager
  opens a checkout; the provider's signed callback settles the invoice once (unique online receipt).
  Provider keys are Fernet ciphertext, write-only in the API. Receipts are append-only; invoices outlive
  a purge with a name/id snapshot (the platform's own finance records).

**Archiving a makerspace must never strand its members' money (phase 1 of the five open items).**
`Payment.makerspace` outlives archival and `member_payment_queryset` deliberately never filtered
`archived_at`, but four separate gates defeated that intent. Fixing only the obvious one would have
been **worse than doing nothing**, which is the lesson worth keeping here.
- **THE PER-MAKERSPACE WEBHOOKS MUST SETTLE AFTER ARCHIVAL, and this was a live money-loss bug.**
  `StripeWebhookView`/`RazorpayWebhookView` looked the tenant up with `archived_at__isnull=True` and
  404'd. Since `MemberPaymentCheckoutView` has **no membership gate at all**, a member could already
  reach checkout for an archived space, have Stripe take the money, and have the callback refused —
  the charge stayed PENDING forever and the member was out of pocket. The 404 never prevented the
  charge, only the **recording** of it, so it directly contradicted the documented "webhook always
  settles / a real charge is never stranded" invariant. Archived is no longer refused: the public
  code is **addressing**, the unchanged per-space signature secret is **authorization**, and a purged
  row still 404s naturally because it is gone. Its origin is worth knowing before anyone
  "restores" it: both the filter and the test asserting it landed in `92eda37`, whose webhook was
  **verify-only** — it settled nothing, so refusing cost nothing. Settlement arrived in C.3 and
  nobody revisited the filter.
- **`member_activity_service.active_member_memberships(user)` is the ONE identity predicate**, and it
  deliberately does not filter archival — each caller applies its own rule (`active_membership` adds
  the archived filter, `payments.member_access` does not). It lives in `makerspaces`, not `payments`,
  because `apps.payments` is separable and a tombstoned deployment must still resolve member identity.
  An `include_archived=` flag was rejected: it would put a security-relevant relaxation in reach of
  every caller. So was restating the predicate in `payments` — that shipped briefly and produced two
  copies of the same five-part check in two apps, which is drift nobody notices until an audit.
- **`member_payment_actor` is payments-only and must NEVER grow a waiver gate.** `active_membership`
  never checked the waiver (that is `presence.guard.require_active_member`); adding one would let a
  newly revised waiver block someone from **discharging an existing debt**, recreating the stranding.
- **An API fix alone does not reach anybody.** `platform.resolve_frontend` and
  `views_memberships.MyMembershipsView` both exclude archived, and `MemberArea`'s payments query is
  gated on both, so the fixed endpoint had no route to it. The answer is the narrow
  `GET /member/archived-payments` discovery endpoint plus a `/member/archived` page that depends on
  **authentication only** — never on `bootstrapTenant` or `/memberships/me`. **Do NOT widen those two
  instead**: they would resurrect the archived space across every unrelated feature.
- **The discovery LINK must survive a failed bootstrap, and that is pinned by a test rather than by
  reading.** `MemberArea` does not early-return when `bootstrapTenant` rejects — it renders an error
  panel *inside* the shell — and the archived banner sits above every bootstrap-dependent section, so
  central `/member` still offers the link to a member holding nothing but an archived space.
  `MemberAreaArchivedLink.test.tsx` asserts exactly that (bootstrap rejects, `/memberships/me` returns
  empty, link present), because the people this route exists for are precisely the people who would
  otherwise have to guess its URL. **Residual limit, deliberate:** on the space's own archived custom
  domain the API calls fail (an archived domain loses origin trust), so the banner does not render
  there and the member must reach the central app. Closing that would mean re-granting origin trust to
  archived domains, which is the isolation archival exists to create.
- **A checkout must return the payer to the space that ROUTED the charge, not the one that owns it.**
  `create_checkout` reads `payment.via_makerspace or payment.makerspace`: for a collaborative-event
  charge, host A owns the row but member space B is the only member area the visitor can sign into,
  so deriving the URL from A lands them where they hold no membership. `platform.member_payment_
  return_url` then sends an ARCHIVED space to the central `/member/archived` instead of
  `member_area_url`'s dead `/member` or `/m/<slug>/member`. Both the Stripe branch and the provider
  seam read that one value, so every rail is fixed at once, and the two arms compose: host archived +
  home live correctly returns to the live home rather than the recovery page, which deliberately
  lists only archived spaces. The seam is monkeypatched **by name** in `test_connect.py` and
  `test_machine_payments.py`. **Known limit:** a session created *before* archival keeps its original
  return URL — the provider stores it and `MemberPaymentCheckoutView` hands back the saved
  `stripe_checkout_url` when present.
- **The bootstrap bypass must read the ROUTER's location, never `window.location`.** `App` short
  circuits to `/member/archived` before the tenant "Loading site" / "Site unavailable" screens,
  which is what an archived member has to get past. Reading `window.location.pathname` made that
  branch non-reactive: a client-side `Link` updates router context without touching
  `window.location`, so every **click** on the recovery CTA fell through to the central table and
  rendered not-found, while a direct page load worked perfectly — which is exactly what made it easy
  to miss. `useLocation()` fixes it. Pinning this needs a REAL `Link` under `MemoryRouter`; a stub
  using `history.pushState` does change `window.location` and would pass against the broken code.
- **`/member` must exist in BOTH route tables, and a component test cannot tell you it does.**
  The central table defined only `/m/:slug/member`, so `/member` fell through to not-found — and the
  member this recovery route exists for cannot supply a slug they can no longer discover. Rendering
  `MemberArea` directly proves the link renders, never that anyone can reach it;
  `App.centralMemberRoute.test.tsx` drives the real router instead. Same shape as the tombstone-suite
  lesson: the test that passes is not always the test that matters.
- **A 404 from the discovery endpoint means TOMBSTONED, and must be told apart from every other
  error.** `payments` is separable, so on such a deployment the endpoint is spliced out; treating
  that like a network failure renders a call-to-action whose destination immediately 404s. The
  recovery page reads the same signal and renders as not-found. It cannot ask tenant bootstrap which
  modules exist — not depending on bootstrap is the whole reason the route exists.
- **`lifecycle.archive_impact()` reports, never blocks.** It counts pending charges the space
  **owns** and pending collaborative-event charges merely **routed** through it (`via_makerspace`,
  de-duplicated) — the second arm is easy to miss and is exactly the visiting-member money at risk.
  `archive()` recomputes it under the row lock into the audit meta and still returns the makerspace
  (seven call sites depend on that return). The count is **advisory**: payment creation does not
  universally take that lock, so it cannot be frozen against concurrent inserts. "Never blocks" means
  a non-zero count is not an error — not that database failures are swallowed. The admin action grew
  a per-makerspace confirmation screen because it previously archived **immediately**, so there was
  nowhere to show a count.

**Archiving is TWO-KEY: a Space Manager requests, a superadmin confirms (phase 3).**
`makerspaces.MakerspaceArchiveRequest` + `archive_requests.py` (the one workflow service; never
mutate status outside it). Direct SM archive was rejected as a **self-lockout** — archiving
removes the space from RBAC scope and `unarchive` is `/control/`-only, so the person who pressed
the button loses the space and any way to undo it.
- **The `/control/` makerspace list is one ordinary list** (P1b: superadmin is always on, so the
  slim hidden-row variant is gone). Platform superadmins can archive/unarchive/purge directly
  without a request, and can approve/decline the pending request through dedicated list actions,
  whose confirmation pages always show the unsettled-charge counts. Review discloses request id,
  time, requester username and reason (no contact details). Recent control-session reauthentication
  protects both action and confirmation POSTs, including the ordinary makerspace delete route.
- **Authority is the `MANAGE_MAKERSPACE` ACTION, never `rbac.is_space_manager_identity`.** That
  helper deliberately does not infer identity from actions. Organization-derived authority can
  carry the action without local Space Manager identity. Both view and service must check the
  action and agree; changing the role catalogue must not replace either action gate.
- **The requester must be emailed the outcome**, including auto-approval from a direct archive.
  Once archived they lose RBAC scope, the console, the request history and their tenant domain,
  so no in-app surface can ever tell them. Sends go through `transaction.on_commit`, catch and
  log, and do **no SMTP work under the makerspace lock** — an SMTP failure must never roll back
  an archive. Platform mail (`makerspace=None`), so no module toggle can mute it.
- **A direct `/control/` archive AUTO-APPROVES any pending request atomically.** Leaving it
  pending is false state that is invisible once archived and blocks a fresh request after an
  unarchive.
- **A COLLEAGUE's withdrawal notifies the requester; your own does not.** Because authority is
  the action rather than "the person who filed it", any `MANAGE_MAKERSPACE` holder can withdraw
  someone else's request — and without the mail that request simply vanishes with no trace the
  requester can see. Withdrawing your own needs no mail: you just did it. This is the one
  transition the design review got wrong ("withdrawal needs no email"), because it assumed the
  actor and the requester are the same person.
- **Approving from the request queue must show the same impact screen as the direct route.**
  Approving *is* archiving; without it a superadmin could archive without ever seeing the
  owned/routed pending charges — two ways to do one thing, one of them uninformed.
- **Never copy `reason`/`resolution_note` into audit metadata** (append-only ⇒ undeletable), do
  not put `reason` in the broad superadmin mail, and send `resolution_note` with
  `persist_body=False`. The text is makerspace-scoped operational text like
  `ApiKeyRequest.reason` — length-bounded, **not** `ScopedPiiModelMixin`.
- Lock order is **`Makerspace` → `MakerspaceArchiveRequest`** on every transition. The partial
  unique index (one PENDING per space) is the backstop, and its `IntegrityError` becomes a typed
  409, not a 500. A **per-space one-hour cooldown** stops `request → withdraw → request` fanning
  mail at every superadmin; it deliberately does **not** consume the OTP/SMS quotas, because a
  governance-mail flood must never be able to suppress password-reset mail.
- `makerspace` is **CASCADE** (the `SubdomainRequest` precedent); both user FKs are **SET_NULL**,
  because durable attribution lives in the append-only audit log and PROTECT here would only
  widen the user-deletion graph. No module key, purge plan, tombstone entry or PII registration:
  `makerspaces` is core and archival is governance, not an optional feature.
- **DRF field errors are not the `detail`/`code` shape.** A blank/overlong `reason` returns
  `{"reason": [...]}`, so the 400 is documented with its own serializer (the
  `ProvisionSubdomainValidationErrorSerializer` precedent) rather than the typed error schema a
  generated client would destructure and find empty.

**Publishing a borrower's NAME is opt-in, and the guard must short-circuit (phase 2).**
`inventory.public_stats_hardware.current_loans` served `holder_name` on the **unauthenticated**
stats endpoint, resolving the free-text `requester_name`, then `requester_username`, then
`get_full_name()` — a real person's name bound to a specific tool and a due date, readable by
anyone. `Makerspace.public_stats_show_holder_names` now gates it, **default off**, and migration
`makerspaces/0060` backfills **True unconditionally** for existing rows (the `0050`/`0056`
precedent: an opt-in default silently removes behaviour a space relies on). Accepted consequence,
written in the migration: a currently stats-disabled space will publish names if it enables stats
later, unless its manager turns this off first.
- **The OFF branch must not CALL `public_display_name` at all** — not call it and discard the
  result. `HardwareRequest` is a `ScopedPiiModelMixin` and `requester_name` is encrypted **and
  Bloom-indexed**, so reading it transparently decrypts; a names-disabled public request must not
  depend on PII decryption or key availability for a value it throws away. A test spies on the
  helper and asserts **zero calls**, because every output-only assertion passes against a
  compute-then-replace implementation — verified by writing that regression and watching the four
  output tests stay green while only the spy failed.
- **`'Member'` is not anonymisation.** The row still carries exact `due` and `since` timestamps
  with the item, so an observer who was in the space can still correlate. The toggle removes the
  directly searchable identifier; coarsening dates or suppressing `current_loans` outright is a
  broader policy decision that was **not** taken.
- The view is mounted at **two** URL aliases (`/api/public/<slug>/stats/` and
  `/api/v1/public/<slug>/stats/`) fed by one builder, so guarding the builder covers both. Neither
  the machines nor printing stats builders carry requester identity — `current_loans` is the only
  identity-bearing section. `/control/` gained `public_stats_enabled` too, which it had never
  exposed: a privacy switch the superadmin cannot see is not a control plane.

**A new public image field must register in FOUR places, and three of them fail silently.**
`Event.image_key` (phase 22) is the worked example. Adding the column and an upload view is the
visible half; the half nothing will remind you about is that
`inventory/public_image_storage.build_object_key` validates the **kind** against an allowlist (a
missing kind is the only one that fails loudly — `ValueError: Invalid public image kind`), while
`makerspaces/lifecycle._collect_public_image_keys` (makerspace purge),
`module_purge_collectors` + `module_purge_plans.public_image_keys` (per-module purge) and
`recompute_storage._public_image_keys` (the authoritative storage reconciler) each fail **open**:
skip one and the objects simply outlive every row that could name them, or the reconciler silently
writes a total that omits them. `public_image_key_in_use` also has to learn the new model, or two
entities can claim one key and clearing either blanks the other. The `BookableSpace` gap this
paragraph used to name is **FIXED** — `recompute_storage._public_image_keys` now includes it, with
a comment recording why. `MaintenanceLogDocument` had the same hole (charged on upload, collected
by both purges, absent from the reconciler) and is fixed too; the 2026-10-09 makerspace audit then
found three more charged kinds the reconciler omitted — member-card photos, event-series images and
event attendance certificates — now counted and pinned by `tests/test_storage_reconciler_gaps.py`.
**Any new `limits.add_storage` call site needs its kind in `recompute_storage`**, or the
authoritative reconciler silently lowers a space's recorded usage. This list exists because that
failure mode keeps recurring in the one mechanism that fails silently. Storage accounting itself is a **no-op on self-host** (`limits.add_storage`/`free_storage`
return early), so a test asserting `storage_bytes_used` must force managed mode with
`monkeypatch.setattr(limits, 'is_self_host', lambda: False)` and wrap `on_commit` object deletes in
`django_capture_on_commit_callbacks(execute=True)`.
- **A purge that deletes image-holding rows must free the quota, and the accounting belongs
  POST-COMMIT with the object deletion — never inside the purge transaction.**
  `module_purge._delete_public_images_and_free_storage` is generic over the plan's `public_keys` and
  handles each key in one loop: HEAD the size, delete the object, then free the quota **only when
  deletion reports success**. `public_image_storage.delete_object` returns `True`/`False`; swallowing
  its own `BotoCoreError`/`ClientError` without reporting failure once let the counter fall while the
  object survived, permanently granting free storage. The HEAD still has to precede deletion or the
  size is lost, but accounting must follow confirmed deletion. The whole loop runs after commit and
  best-effort: inside `purge_module`'s `atomic()` those network calls would hold the makerspace
  `select_for_update` lock and could roll back rows that were correctly deleted. An absent size or a
  failed deletion frees nothing.
- **External I/O must never run inside a transaction that holds a row lock.** HTTP and object-storage
  calls have network-bounded latency and failure modes; putting them under `select_for_update()` turns
  a slow dependency into lock contention and lets an unrelated transport failure roll back valid
  database work. Scheduled work follows `run_scheduled_tasks`' **claim-then-work** shape: a short
  transaction locks the `PeriodicTaskRun`, checks due-ness and stamps `last_run_at`, then the runner
  executes after commit. The same rule was violated twice in one review session, so it is recorded
  here as a general transaction boundary rather than left as two per-site fixes.
- **A TEST THAT ASSERTS ON SOURCE TEXT PROVES NOTHING ABOUT BEHAVIOUR.** Prefer an observable: the
  scheduler lock-boundary test records `transaction.get_connection().in_atomic_block` while the task
  runs. When a test exists to prevent a specific regression, reintroduce that regression and verify
  the test fails before trusting it.
- **Every browser-writable URL passes one admission.** `storage_capabilities/presigning.presign_upload` signs
  the common case; a writer that signs its own policy or parts wraps the signing in
  `storage_capabilities/direct_uploads.direct_upload` (r2.dev and capability refusals, the managed lease, the
  free-profile byte reservation). `tests/test_direct_upload_admission_aud_security.py` finds a new one that does not.
- **A presigned upload is a hole in all three row-walking mechanisms, and it is a PLATFORM property,
  not a bug in any one endpoint.** `presigned_upload` hands out write access to a key before any row
  claims it. Public-image POST and PUT now both target **staging**; promotion validates a bounded
  snapshot's size, MIME and image bytes, then conditionally creates the final key exactly once.
  Replays cannot replace that final object; attachment charges its winning size. An unattached upload
  remains invisible to `limits.add_storage` (charged at attach), to `recompute_storage` (sums
  rows) and to every purge collector (enumerates rows) simultaneously. `MemberImagePresignThrottle`
  caps the one presign an ordinary member can reach — per **account**, POST-only, so a member who
  spends their uploads does not lose the ability to *clear* an image, the one action that frees
  storage. That bounds the damage; it does not eliminate orphans. Staging also needs a bucket
  lifecycle rule or a sweeper for unclaimed keys; staging alone does not delete abandoned bytes.
  Do not add a new member-reachable presign without a per-account cap.

**Rate limits are global only when their cache is global.** `CACHES` must stay configured to use
Django's `RedisCache` when `CACHE_URL` or an explicitly set `CELERY_BROKER_URL` supplies Redis; a
per-process cache silently multiplies every DRF throttle by the Gunicorn worker count and loses its
counters when a worker recycles. The fallback must be Django's shared `DatabaseCache`, never
`LocMemCache`: the brokerless cloud profile sets `CELERY_BROKER_URL` empty but runs three Gunicorn
workers by default with `--max-requests 1000`, so a per-process cache multiplies every rate limit and
then resets its counters as workers recycle. The operations migration creates the cache table; no
separate operator step is required.

**A Redis outage degrades the cache; it never fails the request and never makes a limit unlimited
(decision 339).** The Redis cache backend is `config.redis_cache.ResilientRedisCache`: a call that fails
with a Redis error is answered from a bounded per-process fallback and Redis is skipped for 5 seconds, so
throttles keep counting per process (at most rate x workers) and sign-in keeps working. Never configure
Django's plain `RedisCache`: every DRF route reads the cache, so a Redis outage would answer 500 to every
request, login included. A **single-use** claim (signed-request nonce, one-time link, possession proof) must
use `config.redis_cache.claim_once`, which raises `SharedCacheUnavailable` instead of claiming in one process,
and the caller refuses with a retryable 503/429. Every cache key expires, except the four single
last-known-good/heartbeat keys `tests/test_redis_cron_mode_0120.py` allows; no secret, email, phone or raw
username goes into a key. Inventory and per-use rules: `docs/architecture/redis.md`.

**Every DRF route has a rate ceiling (decision 336c).** `DEFAULT_THROTTLE_CLASSES` names the three
`config/throttles.py` baselines (`THROTTLE_DEPLOYMENT_ANON`/`_USER`/`_DEVICE`), counted per signed
device, per account, or per API client / client IP — exactly one per request, fixed-window counters
in the same shared cache, never a DB read on the hot path. A view that declares `throttle_classes`
(or `get_throttles`) replaces the baseline, so a new public route must still carry its own tighter
scope; only signature-verified provider webhooks and the free-tier tick opt out with
`throttle_classes = []`. Never key a baseline on `user.pk` alone: a `DevicePrincipal` has no `pk`.

**Object storage.** Two buckets per env: a private evidence/docs bucket and a separate **public-read**
image bucket (`PUBLIC_IMAGE_BUCKET`, served via `PUBLIC_IMAGE_BASE_URL`, kept distinct from the signing
host). New file types use the **prefix model** (single shared bucket, isolated by
`<module>/<makerspace_id>/<machine_or_resource_id>/<category>/<uuid>` — NOT bucket-per-makerspace, which
would hit S3's ~100-bucket limit) — applied to NEW files only, no re-keying. Presign follows
`STORAGE_PRESIGN_METHOD` (POST for MinIO, PUT for Supabase; PUT-mode re-validates size server-side at
attach). Object keys are identifiers, not secrets — privacy is the private bucket + short-lived signed
URLs. Upload validation: strict magic-sniff for PDF/image; the private maker/CAD allowlist
(`apps/maker_file_formats.py`) accepts STL/OBJ/3MF/STEP/etc. on ext+MIME (+signature for 3MF/STEP);
public-image + evidence buckets stay strictly image-only.

**Evidence object retention bounds live bytes without weakening evidence-row immutability.** Evidence,
like public images, uses both POST and PUT presigns targeting
`staging/<final-key>`, and an attaching workflow promotes to the never-client-writable final key. The
deployment default is 365 days; a makerspace override must be between 30 and 3650 days. The global
`EVIDENCE_OBJECT_EXPIRY_ENABLED` switch ships false, and policy GET/PATCH plus preview remain available
while it is false. The six-hour sweep is bounded per tenant, enters one source-gate fan-out boundary per
makerspace, and refuses to run outside deployment recovery state `NORMAL`.

Expiry locks only long enough to claim in the order `EvidencePhoto`, `EvidenceUploadFinalization`, then
`EvidenceObjectRetentionState`; all object-store HEAD/delete work happens outside that transaction. A
claim makes the photo unavailable to finalization and every issue/return attachment path. Success means
that **all versions and delete markers** of both the final key and its staging key are confirmed deleted;
an unsupported version-listing API or any transport/auth failure is retryable failure, not best-effort
success. Only a confirmed two-key deletion may write terminal `expired`, release managed quota once and
append `evidence.object_expired`. `recompute_storage` excludes only terminal expired rows. The immutable
`EvidencePhoto` row, its inbound request/return/accountability relationships and the PostgreSQL
immutability triggers remain unchanged; object expiry does not authorize row pruning.

An expiry that started but did not finish is settled by `evidence/receipt_recovery.py` before every sweep,
also while the switch is off and in archived spaces (decision 2284). It **never deletes a file version**: a
file that is there makes the row live again, an older version is copied back, and only when neither key has
any version left does the row end as `expired`. With the switch on, a photo the sweep is still due to expire
is left to the sweep. A ledger receipt never expires (decision 2209).
The size recorded at acceptance counts, not today's limit, so a limit lowered later never spoils an
accepted file (decision 2309); a file of another size is refused.
A version of the final key without a recorded size counts with its own size.
An older version of the final key wins over a staging file, because uploads can write only the staging key.
A staging file becomes the photo only if it has the size recorded at acceptance and was stored before it
(`EvidenceUploadFinalization`); any other one is refused. Readers ask for the same proof while the row is still `expiring`.

The only file left can fail these checks. After three refusals (storage errors do not count) the row
ends as `unusable` with the reason in `last_error`, audited `evidence.file_unusable`: readers answer 409
`evidence_unusable`, the file stays in storage, backups leave it out and a move carries the row with a
no-file record. Spaces take turns (`cloud_jobs/rotation.py`), so failing files never hold up another space.

An expired evidence read returns 410 from the terminal state without contacting object storage. Backup,
restore and tenant migration treat `expiring` as a refusal and `expired` as a signed, state-backed
intentional-absence tombstone: both final and staging keys must be absent, while the row and retention
state remain in the database image. Live missing evidence is still an error. An archive captured before
expiry can contain and later resurrect the old photo bytes, so this mechanism bounds the live store; it
is not legal erasure from historical archives.

**Abandoned-upload cleanup deletes only proven never-consumed presigns; attached evidence is never
deleted (phase 11).** `EvidencePhoto` rows are created at presign time, so a cancelled form leaves an
unattached row. Absence of relationships is not proof: the positive proof is
`EvidencePhoto.consumption_state='unconsumed'`, which only the two production presign views write.
Every pre-migration, imported or directly-inserted row is `legacy_unknown` (Django `default` and
Postgres `db_default`) and is permanently ineligible; tenant import (portable and Lane D) resets the
field to `legacy_unknown` and resets the two tenant cleanup policy fields to off/null, so a source
archive never carries cleanup authority. `apps/evidence/consumption.py::mark_consumed` is the only
permitted photo UPDATE — one-way `legacy_unknown|unconsumed → consumed` with every other column
unchanged, enforced by the trigger — and all seven consuming transactions call it after
`lock_evidence_for_attachment` (reviewed issue/return, direct-loan issue/return, self-checkout
issue/return, problem-report triage including `no_issue`). A new consuming workflow, inbound FK or
consumption audit must be added to `abandoned_upload_candidates.py`, the 0007-style trigger and the
tests in the same change.
- **All six inbound relationships are `PROTECT`.** `EvidenceUploadFinalization.evidence` and
  `EvidenceObjectRetentionState.evidence` moved from `CASCADE`, `PublicToolLoan.return_evidence` from
  `SET_NULL`, because Django's collector clears/deletes those before a parent-delete trigger runs.
  Cleanup deletes the two sidecars explicitly; any domain link makes the collector raise.
- **Both switches are independent and default off:** `EVIDENCE_ABANDONED_UPLOAD_CLEANUP_ENABLED` and the
  per-tenant `abandoned_upload_cleanup_enabled`; age `EVIDENCE_ABANDONED_UPLOAD_RETENTION_DAYS=7`
  (tenant 1–3650), checked strictly longer than `EVIDENCE_URL_TTL_SECONDS` at system check and PATCH,
  and recomputed at sweep time as `max(days, TTL + 1 s)`. Policy is `MANAGE_MAKERSPACE`, not
  `MANAGE_EVENTS`; PATCH is partial and the policy row exists only while non-default.
- **Order is mandatory:** fan-out source-gate boundary → `satisfy_retention_fence` (first durable
  per-tenant operation) → candidates strictly below `min(age cutoff, rolled_through −
  REFINALIZE_LOOKBACK)` (the rollup re-derives seven days below its watermark, so deleting inside
  that window would append a lower revision to a historical bucket) → locked `CLEANING` claim (blocks
  attachment; never steals `EXPIRING`; `EXPIRED` keeps its expiry metadata so quota is not credited
  twice) → strict two-key deletion outside the DB → one final transaction: quota once (Mechanism A's
  charged rule), exact receipt, sidecar deletes, exact-ID GUC parent delete, one
  `evidence.abandoned_upload_deleted` audit targeting the **makerspace**. Mechanism A never claims
  `CLEANING`; backup, object capture and tenant export refuse it like `EXPIRING`; the detail API answers
  409 `evidence_cleanup_in_progress` without storage; `recompute_storage` leaves the tenant unchanged.
- **The receipt is permanent deletion authority and a key reservation.** `EvidenceAbandonedUploadReceipt`
  is FK-free (raw source makerspace/evidence ID snapshots), unique on both the pair and `object_key`,
  rejects every DELETE (no purge hatch) and every UPDATE except `next_reconcile_at`,
  `last_reconciled_at`, `last_error`, `updated_at` — at the ORM (`reconcile_update`) and in Postgres.
  Receipt and photo INSERTs share an advisory lock on the exact key: a receipt may only name its exact
  live `unconsumed` candidate, and a photo INSERT on a receipt key is rejected. `choose_target_key`
  treats receipt keys as occupied even when storage reports them absent. The receipt is omitted
  coordination in data export (retained global in the Lane E readable main), `DROP` in Lane D, and its
  key is `COORDINATION_ONLY` — never archive content.
- **Late-write reconciliation is deployment coordination, not tenant mutation.** An upload admitted
  before URL expiry can finish after cleanup; every scheduled run first strict-deletes both keys of a
  bounded due batch ordered `(next_reconcile_at, pk)`: success +360 min, failure +720 min (two sweeps,
  so failures cannot starve the batch). It ignores both switches, servability, source-gate state
  (`MIGRATED_OUT`) and whether the makerspace still exists; non-`NORMAL` recovery is its only fence. It
  never changes quota or audits. Purge collects both receipt keys into its immediate deletion closure.
- **Portable history:** a missing EvidencePhoto audit target is exported as blank target plus
  source-local provenance only when a same-tenant cleanup audit proves that exact ID was cleaned
  (`data_export/deleted_audit_targets.py`); an unproved missing target fails the export. The static
  EvidencePhoto target disposition stays `REMAP` for surviving photos. Cleanup is live-store
  minimisation only; older archives may restore a cleaned row and bytes.

**Reports/analytics extend one registry** (never a parallel system). `apps/operations/report_registry.py`
holds canonical `ReportDefinition`s (module-gated, `report_scope.eligible_makerspaces` excludes archived
+ reports-disabled). FabLab domain builders (`reports_events`/`_bookings`/
`_maintenance`/`_machine_usage`/`_inventory` + fail-safe `reports_health`) mirror printing's date-range
contract; **aggregate output groups by `makerspace_id` and never flattens cross-tenant data**. Per-makerspace
report rows are gated by query-level scope (no per-row Python check → no N+1).

**A report admits one primary action and, rarely, alternates.** `ReportDefinition.required_action` is
the primary tenant action; `alternate_actions` (empty for almost every report) lists further actions
that admit a viewer, read through `report_types.definition_actions` by the run gate
(`report_subjects.report_action_allowed`), the catalog, the report-space resolution and saved views.
A report with alternates serves several areas' people at once, so its builder MUST narrow rows to the
viewer (it receives `actor`), and it stays tenant-local: unschedulable, never a deployment aggregate,
and excluded from organization dashboards. Only the repairs family uses it today.

**Every previewable report declares a valid F1 `chart_spec`.** Chart dimensions and values
reference only its registered output fields. Money charts partition by currency and preserve
negative corrections; reports without a currency field chart non-money measures. Detail
loan lists expose `count=1` per row, never sum identifiers. These counts describe the returned
(possibly limited) rows. Event, booking and audit detail lists retain their export allowlists;
their table specs use an empty `values` list and no aggregation settings. The audit trail remains
export-only even though its definition also carries a table spec. The platform analytics
view returns the definition's typed `chart_spec` beside the existing rows and metadata.

**Role dashboards (analytics 1f-4) reuse those reports.** `dashboard_widgets.WIDGETS`
declares actions, source modules, report keys, kind and a default 30-local-day period.
The existing dashboard counters remain compatible; `widgets` adds authorized descriptors
and the canonical typed `chart_spec`. `data.meta.deferred` supplies tenant-local `start`/`end`
labels; clients fetch each widget independently through the existing tenant analytics
endpoint, which rechecks current authority. Dashboard counter requests never invoke report
builders. Consumption predicates precede source materialization, cost reads match bounded
batches of selected source identities, and return-history reads stay within selected requests.
Every widget requires both its declared action
and its report's action, source modules plus `reports`, and a servable tenant.
Identity-bearing widgets additionally require `VIEW_AUDIT` and their domain action.
Machine widgets forward the actor
to the builders' `role_scope.manage_scope_for()` boundary, including consumable pools
and cost: Inventory Manager alone does not gain machine-report authority.
Handover-only actors get `scope_mode=handover`, empty `widgets` and `queue_tiles`
(`ready_to_issue`, `due_returns`, `pickups`) without invoking analytics. Direct loans'
linked requests are counted once in these queues. Native staff use the same widgets
under local membership authority; `is_native_session` cuts organization grants in RBAC.
The dashboard's tenant discovery remains local-membership-based. Organization charts
use only the existing strategy-backed endpoint, retain the breakdown beside the total,
and project `chart_spec` onto the strategy's combined fields (no fake tenant dimension).

**The platform tenant picker uses explicit platform reads.** `/admin/platform/analytics/makerspaces/<id>/`
provides `reports/catalog`, `analytics/<key>`, `dashboard` and `reports/<key>/export` through the
canonical tenant handlers. Each read retains report RBAC, module checks and servability;
it grants no staff session, device grant or tenant credential access.
Deferred dashboard widgets and exports use those same platform routes. People with staff roles use their
own person session; staff routes are admitted per request.

**Platform analytics group by `makerspace_id` across every servable space.** `platform-services`
(with a server-owned active-superadmin `PlatformContext`) and every other platform analytic
(activity, adoption, growth) read `platform_dashboard.platform_spaces()`; there is no anonymous
hidden-tenant bucket any more (#110). Tenant-local reports apply the report's own action through
RBAC.

**One narrow, deliberate exception to the no-flattening rule, added 2026-08-20 by owner decision** after a
Stage-4 review correctly flagged the organization dashboard as a regression of it: **a single
organization's server-resolved OWNER set may carry a combined total, and that total may only ACCOMPANY —
never replace — the per-makerspace breakdown.** The rule exists to stop unrelated tenants being mixed and
provenance being lost; a total over one organization's own OWNER-linked makerspaces, resolved server-side
and always shown beside the per-space rows, does neither. The exception is bounded by four conditions, all
of which must hold: (1) the id set comes from `operations/org_report_scope.py`'s resolver, never from
client-supplied ids; (2) `relationship = OWNER` only — MANAGER and AFFILIATE links are excluded; (3) the
per-makerspace breakdown is always present in the same response; (4) `ReportScopeMode.COMBINED` is the only
mode permitted to flatten, and only for that resolved set. Anything wider is still a regression. Deployment
-wide aggregates are unchanged: they stay grouped by `makerspace_id`.

**The superadmin platform overview is the second, owner-decided exception (#183A, 2026-11-05).** It
shows combined platform totals, under four conditions that must all hold: (1) every total
ACCOMPANIES its per-space rows in the same payload and CSV, never replaces them, and is computed as
the sum of those rows (`platform_overview_blocks.count_by_space` and friends), so a total can never
disagree with its breakdown; percent figures are recomputed from the summed parts, never summed;
(2) money is grouped per currency and never added across currencies; (3) counts and money only: no
collector selects a name, email, username, contact or free-text field, so no PII window applies, and
deployment telemetry with no tenant (IP blocks, unusual sign-in alerts, platform email, whole-platform
backups) is shown as platform-only figures, never attributed to a space; (4) only an active platform
superadmin in a browser session reads it (`IsActiveSuperAdmin` + `_platform_context_for_view`, both
routes `PLATFORM_ONLY_ROUTES`), and every CSV export is audited as `platform.overview_exported`.
The space set is every space except archived, importing/aborted and directory-hidden ones
(`platform_overview.exclusion_reason`), which one toggle adds back; nothing is hidden from the
superadmin (#110), since the toggle and `excluded_count` always disclose the left-out spaces. A
block follows its switch per space: a space with it off shows "off" and adds nothing; a block off in
every space is omitted and listed in `hidden_blocks`. The builder holds no actor (authority is the
view's), so the Celery task computes it; results are cached per (period, toggle) for 10 minutes and
a read answers 202 `computing` until ready. A cache or broker outage computes inline, never fails.

**Addressed messaging analytics** reads canonical `NotificationDelivery` and immutable
`NotificationLegacyMapping` observations, never the retired `MessagingDelivery` send table.
`operations.reports_communications.build_communications_health` is the registered version-4 builder.
Email physical outcomes come from `EmailLog`; push outcomes come from device ledgers, without
also counting the parent. Mappings supplement original observations without creating another send.
Failure observations cannot erase delivery/read evidence. Held, canceled, pending and sending
history remain distinct; held ingress and original abandoned-receipt history are separate measures.
Only exclusive current outcomes may be stacked; cumulative progress and ratios remain lines.
Current member-consent snapshots are date-independent, account-kind safe and excluded from
organization totals. SMS requires the current phone verification instance, sender and generation;
WhatsApp requires a current signed endpoint proof and no opt-out. Account-only recipients still
enter delivery cohorts. Segment totals prefer billed values including zero, otherwise labelled
estimates. Platform services/module health are version 3, mobile devices/auth version 2.
Platform metering separates OTP from notifications for visible tenants; hidden buckets retain
only service/day/count. Sender keys, phones, bodies and credentials never enter report rows.
Measurement notes: [SOURCE-MAP-REPORTS.md › communications-and-messaging](SOURCE-MAP-REPORTS.md#communications-and-messaging).


**Report provenance and scheduled delivery (forward plan phase 6, 2026-09-04).** Every CSV/XLSX export
leaves through `apps/operations/report_exports.py` with an `ExportProvenance`: CSV line 1 is a raw
`# generated_at=… generated_by=… makerspace_id=<id|all> report_key=… report_version=… filters=<json>` row
and XLSX carries a second `Provenance` sheet; the data columns stay exactly the registry fields, CSV is
streamed and XLSX is written write-only, and `ReportDefinition.version` is bumped whenever a report's shape
changes. A `ReportSchedule` runs only through `run_report_schedules` → the same `report_rows` builder as the
manual export (`generated_by="schedule:<id>"`), inside a per-tenant `fanout_tenant_write`, after a
`skip_locked` claim that advances `next_run_at` before any work (idempotent under a coarse cron); it is
skipped and audited (`report_schedule.skipped`) when the makerspace is not report-eligible or the creator no
longer holds the definition's `required_action`. Deliveries never carry bytes into chat: the file lives in
the private bucket under `reports/<makerspace_id>/…`, recipients get a signed URL bounded by
`REPORT_DELIVERY_URL_TTL_SECONDS` (default 6h — the one presign that deliberately outlives a quiesce drain,
read-only), the object is swept after expiry, email delivery is link-only, and `ReportSchedule` is a Lane D
DROP like every other live disclosure rule. `recipient_emails` is staff-entered contact data and is NOT in
the encryption registry (no existing JSON-list email column to mirror) — an owner call if that should change.

**Queued report exports are private, owner-scoped and temporary.** `ReportExportJob` prepares tenant
and deployment exports in the report's registered formats, including PDF where supported. The worker
renders with the requesting actor's live report authority and stores a private object. The download
uses the job's original filters and rechecks the requesting owner, live session, role and report scope,
including machine scope and applicable PII windows. A changed disclosure scope returns HTTP 409
`report_export_scope_changed` and requires a fresh export. Jobs expire and the retention sweep removes
the files. Browsers without a native file writer can POST a path-bound, 45-second one-use ticket to the
attachment endpoint. Redemption revalidates the browser session and export access and clears the ticket
under the job row lock. Ticket issuance and download are audited.

**Scoped PII encryption (Part H, `apps/encryption/`; dormant unless enabled).** Per-makerspace DEK via a
key broker (local/AWS-KMS), AAD-authenticated envelope crypto, `ScopedPiiModelMixin` on the 6 PII-holding
models with a save-boundary that single-INSERTs envelopes + dual-read cache.
Strict reads reject persisted legacy plaintext, while fresh in-memory assignments remain readable for
model normalization before encryption; refreshing a row replaces stale caches with freshly verified values.
Blind-index search (domain-separated HMAC bloom + exact + event-email hashes) for enabled deployments; disabled deployments
search plaintext via ORM. Write-fence (`PiiGlobalWriteFence`/`PiiMakerspaceWriteFence` + PG
`pii_assert_mapped_write_allowed()` triggers with global-then-tenant advisory locks) blocks mapped writes
during maintenance; mapped services acquire the fence **before** their domain row lock. Enabling is a
staged dual-read rollout; `decrypt_scoped_pii` is the fenced rollback. **Encryption is never enabled
before H3 (search) ships.**

**`warranty.Warranty.vendor_contact` is NOT registered as PII — by decision, not omission (forward plan
phase 6, owner decision 6, 2026-09-04).** It is a free-text vendor/business contact (a support desk, a
reseller's sales line), and no vendor or business contact anywhere in `warranty` or `procurement` is
classified as scoped PII; the registries are self-consistent on that reading. The alternative — a
`procurement.Vendor` record with `ScopedPiiModelMixin` contact fields, a data migration moving each
distinct `vendor_contact` value into an encrypted vendor row, and a sweep test over contact-like columns
— should be built only if the owner decides vendors can be named individuals. Until then, do not
re-raise the question from a grep for "contact" columns; this entry is the answer.

**Fixed per-makerspace roles (replaces Part L; seven at first, nine since release 2 added Technician and Shop Manager, ten since 1.0.0 added Fundraising).** `makerspaces/role_catalog.py` defines
Space Manager, Inventory Manager, Machine Manager, Event Manager, Booking Manager, Handover, Technician,
Shop Manager, Fundraising and Member. Names, slugs and grants are immutable; role CRUD and the capabilities editor/API
are removed. Each membership has a primary `assigned_role` plus `MembershipAdditionalRole` rows. Space
Manager and Member stand alone; the other eight combine freely. `accounts/rbac_roles.py` shares the validity predicate
between object and SQL readers: additional rows contribute only when the primary and additional role
belong to the membership's tenant and both have combinable canonical slugs. Account-kind/context
validation also applies; null primary or foreign/obsolete roles fail closed. Authority is
the union of valid roles' actions, with existing implication and active/tenant/origin fences unchanged.
`/auth/me` and login expose `role_ids`, `role_slugs`, `role_names` and effective `actions`; navigation
continues to use server authority, never role-name inference. Organizations have empty role arrays.

`replace_membership_roles` is the complete-set writer. Both assignment routes accept `role_ids` (or
compatibility `role_id`, never both), reject empty or incompatible sets, and enforce the actor's grant
ceiling and the account-kind/D7 lifecycle policy above; with platform access off, another local
Space Manager may manage Space Managers, never self or the last active one. Create/reattach,
activation/reactivation/approval and invitation acceptance clear ALL additional roles and membership
machine links before assigning afresh. In-life edits preserve type links only while Machine Manager
is retained. Staff initial-setup invitations snapshot the complete role set and machine scopes;
community invitations remain Member-only. Existing writers keep their lock order: Makerspace
`FOR NO KEY UPDATE` before membership `FOR UPDATE OF self`; helpers add no role-row locks. Existing
User/invitation/role locks in callers retain their established order and strength.

**Fundraising (owner decision 550).** The five named default roles are Space Manager,
Inventory Manager, Machine Manager, Fundraising and Member; the other fixed built-ins
above remain protected and available. Fundraising holds only `manage_donations`, scoped
by RBAC to one makerspace's gifts, campaigns, pledges, sponsors, receipt details and
`donations` ledger rows/offline settlement. Its standalone console opens only Fundraising;
it cannot read or change the non-profit settings. The existing `finance.donations`
capability is the default-off Donations and sponsors master; `finance.sponsors` reads off
while that master is off, without clearing the stored sponsor choice. Locked write gates
re-read the switch before mutations and replay. Charge tracking remains independent of
the optional rail, and already-recorded money retains its settlement paths. Migration
`0156` repairs only missing Fundraising rows, once; audit provenance lets reversal retain
pre-existing roles, with PROTECT refusing any in-use seeded role.

**Fixed-role upgrade (`makerspaces/0091` schema, `0092` data, `0093` constraint) is irreversible
and never widens except E1/E2.** Back up,
stop all writers, run the new image's `python manage.py preview_fixed_roles` against the old schema,
resolve every “must fix before upgrading” diagnostic, then migrate (see `update-recovery.md`). Mapping
uses RAW grants, not implied actions: a combinable role qualifies only when all its grants were held;
redundant subsets are removed, no match becomes Member, and Space Manager is never inferred. **E1**
restores a narrowed canonical Space Manager rather than demoting the administrator. **E2** maps the
legacy six handout actions to Handover, adding direct `collect_service_request`. Every gained/dropped
action is reported. Foreign references become Member; null-primary legacy memberships stay untouched. Its reverse (`migration_support/fixed_roles_reverse.py`) is schema-only and runs only while nothing relies on the catalogue -- no additional role, no per-person machine link, and no membership, request, invitation, recipient rule or report schedule naming Event Manager, Booking Manager or Handover; it then deletes just those three unused rows. Anything else refuses, and the backup is the rollback.

Migration refuses `NotificationRecipient(kind=role)` references to obsolete roles (including roles that were custom before the fixed-role upgrade): operators
must repoint them to a built-in or named users, or remove them in the old console, then rerun preview.
There is no automatic conversion to user rules. ReportSchedule pruning only narrows; empty schedules
are deactivated and audited. Rejected pending staff invitations are revoked AND repointed to Member;
accepted mappings preserve invitation history/expiry/attempt state. Colliding obsolete names/slugs
are renamed first, all surviving defaults temporarily renamed second, new built-ins seeded third,
and canonical defaults restored last. References are repointed before obsolete rows are deleted;
`staff.roles_migrated` retains signed before/after role and machine-scope evidence.

Mutes silence a membership only when EVERY stream-applicable role it holds is muted; an unrelated
role does not count. Space packs no longer export roles: legacy empty `roles: []` is accepted and
removed, while nonempty role sections are refused. Membership and per-person authority never travel
in a pack. Tenant imports reduce member memberships to Member; staff retain built-in roles and
remapped additional roles/type links under D11 (see the account-kinds section above).

**`apps/makerspaces/module_registry.py` is the single source of truth for module keys.** All 36
`ModuleDefinition`s live there (`key`, `label`, `description`, `app_label`, `enforcement`, `group`,
`requires_modules`, `default_enabled`, `is_core`, `frontend_exposed`, `frontend_workflows`), and the
lists that used to be hand-kept in parallel now **derive** from it: `models.DEFAULT_ENABLED_MODULES`,
`platform.MODULE_WORKFLOWS`, `capabilities.FEATURE_MODULES`, and the former hardcoded
`printing → machine_service` branch (now `requires_modules` data). Add a module **only** in the registry.
**A retired key is read, never registered** (decision 340b): `makerspaces/module_aliases.RETIRED_MODULE_ALIASES`
maps `printing → machine_service`, and every reader canonicalizes through it — `_canonical_modules`,
`prune_features`, `module_enabled`, `available_modules`, `require_module_for_servable`, `module_off`,
`module_available`, `public_surface_available`, `module_install` (install maps; **uninstall of a retired key
is refused**, because mapping it would switch off the whole live module), the `/control/` matrix, setup
`area_status`/`without`, hosting plans and the creation-setup serializer. So a stored row, an older backup or
tenant dump, a plan or an API client that still says `printing` keeps its meaning, while no screen, setup
area, profile, edition, purge plan, report coverage row, limit or `/features` page offers it.
`makerspaces/0154` strips the stored key once (machine service on where printing was; reversible from its
audit row). The frontend mirror is `frontend/src/lib/retiredModules.ts` (`ModuleKey` = generated enum minus
retired keys); `/features/printing` redirects to `/features/machine-service`.
Two rules the registry must not break: it **never imports `makerspaces.models`** (models imports it, so
the reverse edge is a cycle), and `default_enabled_module_keys()` returns a **fresh list** because it
backs a JSONField default. `frontend_exposed=False` marks an internal master switch and drops the key
from both the bootstrap `modules` array and `MODULE_WORKFLOWS`, preserving the byte-for-byte payload
invariant; unknown legacy keys stay exposed (`_canonical_modules` deliberately preserves them).
`is_core` marks the six un-toggleable modules — `public_inventory`, `request_workflow`, `staff_admin`,
`evidence_uploads`, `qr_management`, `scanner` — because the Hard Rules require a box QR scan **and** an
issue photo to issue hardware. `tests/makerspaces/test_module_registry.py` is the drift guard: it
AST-parses `apps/` and fails if a registered module has no real guard call site, if a guarded key is
unregistered, if the derived lists change, or if a migration-referenced callable stops resolving.

**Modules are OPT-IN.** `DEFAULT_ENABLED_MODULES` resolves to **7 keys** - the 6 core ones plus
`member_accounts` (owner decision #91; the `backup` key was retired in P1b, #111 Q2). Release
deployment is host tooling, not a module.
`member_accounts`, `mobile` and `payments` once carried it too and are now opt-in for new
makerspaces (existing rows kept them through `0057`). Everything else is off in the registry default. Guided setup explicitly installs the chosen
areas and always-on services. Legacy CLI profiles remain available (`minimal` 6 / `workshop` 11 / `lending` 16 /
`recommended` 19 / `cloud` 23 / `events` 12 / `bookings` 12 / `everything` = `full` 36 — pinned by
`tests/modules/test_combo_profiles.py`).
`ModuleDefinition.default_enabled` defaults to **False** and core must not set it (core is on by
definition; two sources for one fact is the drift the registry exists to remove). `member_accounts`
is the only registry entry that sets it, and `default_enabled_module_keys()` is the one place to ask
rather than counting by hand. (This paragraph read "core only (6 keys)", then "10 keys"; it is the
kind of count that goes stale silently, which is why the README table is generated from the registry
rather than written out.) **Existing makerspaces
are untouched** — a default change never rewrites stored JSON rows, and `_canonical_modules` preserves
unknown keys. Because almost every backend test exercises a module's behaviour rather than the install
default, `tests/conftest.py` has an autouse fixture that patches **only the `enabled_modules` field
default** to the `everything` profile; anything reading `default_enabled_modules()` /
`DEFAULT_ENABLED_MODULES` directly still sees the real opt-in value, which is how
`tests/makerspaces/test_module_registry.py` and `test_module_install.py` still assert production
defaults. A test asserting a module's *disabled* path must now disable it explicitly.

**Module install path (opt-in modularity).** `/control/` is deliberately not proxied on the public
frontend port, so it can never be the only way to enable a module — a non-technical operator cannot
reach it. `apps/makerspaces/module_install.py` is the single service behind
`python manage.py list_modules | install_module <key> | uninstall_module <key>` (`--makerspace <slug>`,
defaulting to the only makerspace). Installing resolves `requires_modules` transitively; uninstalling
**refuses core modules and modules another installed module requires**, and only clears the capability
key — **data is always retained** and reinstalling restores the surfaces. Every mutation locks the
makerspace row, validates through `validate_capabilities`, and audits `makerspace.capabilities_changed`.
`apps/makerspaces/module_profiles.py` defines **minimal / lending / workshop / recommended / everything**
(`lending` = a tool library with no machines; `workshop` = machines + service queue + maintenance, no
lending extras). **No profile can go below core**, so `workshop` still ships the request/evidence/QR
spine — the Hard Rules make the loan flow the system rather than a feature of it. Going leaner than
that is the *other* axis: `python manage.py suggest_tombstones` reads what every makerspace actually
has installed and prints the `TOMBSTONED_APPS=` line to paste into `.env`. It is conservative by
construction — an app is suggested only when **no** makerspace uses any of its modules, because a
tombstone is process-global and would break the one tenant still using it. Apps owning no module key
(`warranty`, `presence`) are listed separately for a by-hand decision. `setup_instance --profile` remains available to legacy CLI automation and applies only on creation.
The guided installer instead selects areas in its up-front questionnaire, deriving all satisfiable
features from the registries and applying validated answers through `apply_setup_areas` on stdin.
It offers neither profiles nor individual module questions. The change menu uses the same areas,
asking follow-ups only for newly enabled areas; uninstall always retains data. Inventory off clears
`loans.enabled` while keeping core. Registry defaults are unchanged; areas are an explicit operator
choice, never a rewrite of existing tenants.
Core modules are **added back by `_canonical_modules`, not rejected** — no caller has to carry the core
set and no otherwise-valid save fails on a row that lost one. Because `public_inventory` is core, the
module can no longer express "private makerspace"; the existing `Makerspace.public_inventory_enabled`
catalogue switch does. `public_site_enabled` independently controls directory publication,
embed-key validation and public machine listings; its migration copies the previous catalogue flag.
The **minimal profile turns both off** until the operator opts in.

**Per-space module families.** `loans.enabled` is a default-on feature under `staff_admin`.
Turning it off hides loan tabs, bootstrap loan modules/workflows and loan dashboard counters,
and refuses the public catalogue and new borrowing with 400. It never uninstalls core or changes
loan rows. Retained-loan policies, charge tracking and payment rails remain independent.
`public_landing_page` retains the preferred available homepage shortcut. Every published tenant
root is a makerspace overview; Inventory is separate at `/inventory` (single tenant) or
`/m/<slug>/inventory` (central). A saved unavailable family is never offered. Bookings has no membership dependency:
active accounts may book, while existing memberships retain waiver and active-status obligations.
Advance booking does not require presence. Events also has no membership dependency: members
remain the default audience, with account/invite admission behind the opt-in event features.

**Disabling a module is race-safe under the row lock, never at the form.** `require_module` at a view
boundary reads an **unlocked** row, so a concurrent uninstall can commit in the window between that check
and the create. `guards.require_module_locked(makerspace, key)` re-checks under `select_for_update` and
must be called **inside the creation service's `transaction.atomic()`, next to `check_quota`** — every
`module_install` mutation takes the same makerspace lock, so one lock and one ordering serializes creators
against disablers exactly the way `check_quota` serializes creators against each other. Validating on the
disable side instead does not help: it loses the same race from the other end. Guarded creation paths:
event create + publish, booking create, machine create + unretire, machine-service submit
(`service_workflow._require_module(..., locked=True)`, whose error shape stays identical to the unlocked
call). Calling it outside `atomic()` raises `TransactionManagementError` rather than silently not locking.

**Per-module purge is NEW semantics, and is the irreversible second step after uninstall.**
`lifecycle.purge()` deletes an entire archived makerspace; `makerspaces/module_purge.py` deletes **one
module's rows while the makerspace stays live**. Contract: the module must **already be uninstalled**
(uninstall retains everything and is reversible — no single command may both hide and destroy),
**superadmin-only**, re-checked under the makerspace lock inside one `transaction.atomic()` that suspends
immutability triggers transaction-scoped the same two ways the makerspace purge does
(`session_replication_role='replica'` self-host, `app.allow_immutable_delete` GUC on
`MANAGED_POSTGRES`), with object-storage keys collected **before** the delete and removed **after** the
commit, best-effort. `module_purge_plans.py` is the per-module declaration; a module absent from it either
owns no data or is listed in `NOT_SEPARABLE` with the reason (core modules, and `machines`, whose rows
host warranty, consumables and service history). **NO MODULE PURGE DELETES A `Payment` — reversed
deliberately on 2026-08-11, and `payment_subjects` is gone from `ModulePurgePlan` entirely.** Switching a
module off and purging its rows is not grounds to destroy the record of money that really changed hands: a
receipt must stay visible. Shop purge voids and audits pending shop charges before removing their orders.
Other pending charges stay payable, which is the same reasoning that always retained
membership dues. A `Payment` is **payments**-module data; its subject vanishing is not its business. Three
things this required, and the first two are what made it safe rather than reckless:
- **`Payment.clean()` had to learn to tolerate a missing subject**, because `save()` calls `full_clean()`
  unconditionally. Without it, every WRITE path broke once the subject went: hosted checkout created the
  provider session then failed persisting its URL, mobile intent 503'd, offline reconcile/waive raised an
  untranslated `ValidationError`, and **webhook settlement 500'd and rolled back its idempotency row**, so
  a charge that really settled at Stripe could never be recorded. `_subject_identity_unchanged()` gates it
  and is deliberately narrow — a **saved** row still naming the same makerspace, subject and member.
  Skipping merely because `pk` exists would let an existing payment be repointed at a foreign subject, and
  a **new** payment still requires a real same-tenant subject.
- **`Payment.subject_label` is snapshotted at creation** and read **FIRST**, before any live lookup
  (`payments/subjects.py`). Snapshot-first is not an optimisation: event titles and space names stay
  editable after a charge exists, so live-first silently rewrites what a paid receipt appears to have been
  for. The live fallback exists only for legacy blanks and now carries the owning makerspace/member ids,
  because it was keyed on **global subject pk with no ownership check at all**. It must never return an
  empty string — Stripe rejects a blank `product_data.name`, and this value feeds the checkout line item.
  The column is financial metadata and **must never carry PII**: titles and space names, never a person's
  name, contact details or custom-form answers.
- **KEEPING A CHARGE PAYABLE MEANS KEEPING IT SETTLEABLE, and machine scoping broke the second
  half.** `reconciliation._require_machine_scope` compared the *scoped* service-request ids against
  every machine-service `subject_id`, so once the request was purged the sets could never be equal
  and **both mark-offline and waive 403'd for every actor** — the pending charge was stranded
  forever: unwaivable, and unrecordable if the member paid cash at the desk. Preserving a payment to
  keep it payable while making it impossible to settle is the same failure wearing the opposite mask.
  The comparison is now against the ids that still **exist**, and the orphans are gated separately.
  Failing **open** to every `MANAGE_MACHINES` holder was rejected: machine scoping is documented as
  failing closed and that would silently widen a role narrowed to one team. An orphan names no
  machine, type or team, so there is nothing left for scoping to answer — it is actionable only by
  the actors that mechanism **already exempts** (space manager, superadmin, null-`assigned_role`
  legacy fallback), all of whom are unscoped everywhere else. **Only machine-service was affected**:
  the booking/event/membership arm scopes `Payment` rows by makerspace and never dereferences the
  subject, which is why the bug hid — three of the four subject types were fine.
- **`lifecycle.purge` (whole makerspace) still deletes every payment** and is untouched, because
  `Payment.makerspace` is `PROTECT` — the rows cannot outlive their makerspace. Preservation is a
  module-purge property only. (The archive gap noted here is **fixed** — see the archive section below.)
Still declared per plan: **`PiiBlindIndex` rows** (keyed HMACs of PII with
**no FK** to the source row, so nothing cascades them — leaving them is a real leak). Encrypted envelopes
live on the source row itself, so they go with it. **A per-module purge must respect the modules that are
still installed**, which is why `_machine_service_delete` is not `service_lifecycle.delete_for_makerspace`:
consumable **pools stay** (they are gated by `require_module(..., "machines")` and are PROTECT-referenced
by surviving manual usage entries), while usage entries **derived from a purged service request go** —
they carry the requester's name/email/phone copied off the request, and their blind-index rows are cleared
**per object id, not per label**, or the surviving manual entries lose their search rows. Consumable ledger
rows are deleted, not reversed: the material really was consumed, so a pool keeps its `remaining_grams` and
loses only the trail. `MakerspaceMembership` survives a `membership` purge
(core RBAC state, plan A7); its waiver acceptance is under an all-or-none check constraint, so the three
acceptance fields are cleared **together** before the waivers go. Membership-dues Payments are deliberately
retained — their subject still exists. CLI: `python manage.py purge_module_data <key> [--makerspace slug]
[--actor username] [--yes|--list]`, slug-typed confirmation, and a platform-scoped
`makerspace.module_purge_started`/`module_purged` audit pair naming a real superuser actor.

**The `email` module gates tenant mail only.** `integrations.dispatch.email_module_blocks(makerspace,
stream, event)` is the single gate, and it is checked in **three** places, not one: `dispatch_email()`
(new mail), `_deliver()` (a row can sit in Celery across an uninstall, and retry re-enters here), and
transitively `retry_email_log()`, whose existing FAILED/SENDING whitelist already refuses the new status.
A blocked message becomes a **terminal `EmailLog.Status.SKIPPED`** row — recorded, not dropped, so the
operator can see what the toggle suppressed — and `SKIPPED` is neither a delivery nor a failure:
`notify._dispatch_email_delivery` counts it as neither, because `notify_return_due` returns
`bool(delivered_counts)` and a skip must not read as a reminder that went out. Three messages are
**exempt, matched on stream AND event** (an event name alone is not unique across streams):
`("account","password_reset")`, `("account","email_verification")` — missing the second leaves a new
account unable to verify and therefore unable to join — and `("hardware","return_reminder")`, a
duty-of-care message in the accountability flow (`integrations/dispatch_policy.EMAIL_MODULE_EXEMPT`; the
two backup custody alarms left this list with custody itself in P1b). **Platform mail (`makerspace=None`) is never gated**:
no tenant owns it, and the platform-level `integrations.email.email_enabled()` behind `/api/v1/config`
is *deliverability*, not tenant enablement — conflating them hides forgot-password from the login screen.
Because modules are opt-in, a newly registered key is off by default, which is right for a new makerspace
and catastrophic for an existing one; migration `makerspaces/0050` is the one-time backfill (with a working
reverse) that keeps every pre-existing space sending mail across the upgrade. Any future default-on module
key needs the same treatment.

**The member dashboard is membership-module-gated; money is not (2026-09-06, D8).**
`member_activity_views` already calls `require_module(makerspace, "membership")`, so the
dashboard simply does not exist for a space that runs no memberships — and every frontend query
feeding it must include `membershipModuleOn` in its `enabled`, or it calls a gated endpoint and
errors. `member_dashboard_service` adds loan history, request history (previously only ACTIVE
self-checkout loans were visible, so a member could not see a request they submitted), dues, the
member's own plan term (`membership_term`, 2026-10-09 — current-else-latest, `current` computed with
`require_current_term`'s own predicate, `blocks_borrowing` when none is current and the space refuses
lapsed members) and notices (`term_lapsed`, `term_ending_soon` within 7 days). Notices are DERIVED from
member-owned rows: `notifications.Notification` is
makerspace-wide, has no recipient column and shares one `read_at`, so serving it would leak staff
alerts and let one member's read mark speak for everyone. Payment/receipt visibility sits OUTSIDE
the gate — `member_may_see_own_charges` admits an account with no membership that owns a charge
here, because a loan deposit is raised against a BORROWER who needs an active account rather than
a membership. A restricted or suspended (but `is_active`) account can SEE and PAY its own
charges (decision 260, G-1: paying is how a restriction is cleared; `active_member_memberships(
allow_restricted=True)` is used by the payments surfaces only). It still refuses a revoked member,
which is a deliberate pre-existing contract. **The session boundary admits it only there (decision
358 C, `accounts/restricted_admission.py`).** `surface_policy._active`, `validated_device_grant` and the
native heartbeat refuse every non-active account with the typed 401 `account_restricted` /
`account_suspended`, EXCEPT a restricted/suspended person's browser session or native MEMBER grant on:
the eight `OWN_CHARGE_ROUTES`, the signed receipt download (`payment-document-download`), the
outstanding summary (`member-my-usage`, which answers such an account with `payments` only) and sign-out
(`auth-logout`, `auth-logout-all`, `device-logout`). The authenticator decides `restricted_ok` from the
route name before anything else runs; a staff or event grant of such an account, and a deactivated,
retired or merged account, are never admitted. **Such a person may sign in and refresh (decision 361)**:
every issuance check asks `restricted_admission.state_may_sign_in` (active, or restricted/suspended for a
PERSON; a platform account must be active) -- `auth_backends`, `services_device_login`, `services_mfa.active`,
`assert_social_user_active`, phone login, `lock_session_user`, `surface_policy._active`, cookie and device
refresh -- while every factor/MFA rule is unchanged. The request-state gate moved into `enforce_request`
(and `validated_device_grant`), so the resulting session still reaches only the admission set above. A
restricted person gets MEMBER grants only: device login with `authority=staff` refuses, `issue_device_token_pair`
refuses a non-member grant, device refresh revokes a restricted person's staff/event grant, and the
device-context trigger (`_0063_restricted_member_device_guard`) admits restricted/suspended principals for
`authority='member'` only (without it the heartbeat's `last_used_at` UPDATE raised). The payload carries
`account_status` (`active|restricted|suspended`) so clients show the pay-what-you-owe screen.
Never add a route to that set that does not re-check ownership itself.

**Personal usage (analytics 1f-4)** is `GET /member/makerspaces/<id>/my-usage`, next to
activity. It accepts no target member: every source is filtered by `request.user` and
the server-resolved tenant, without invoking staff reports. An active membership plus
the `membership` module enables non-payment usage; otherwise an eligible caller receives
only `payments` with `usage_available=false`. Payments use `member_may_see_own_charges`
and `member_payment_queryset`, preserving own-charge and collaborative-event routing
without requiring membership or the online rail module. Revoked/inactive memberships
are refused here, including the separate rejoining-admission exception. Recovery and
archived payment surfaces remain in payments; my-usage requires a servable tenant.
Loan counts represent handovers, deduplicating a direct loan's workflow request; monthly
returns count ReturnEvents by event time, including partial returns; only legacy direct
returns without events fall back to `returned_at`, and quantities are never inferred. Machine hours use
only attributed `MachineUsageEntry.member` rows, never staff/contact identity inference.
Monthly charts use the tenant timezone; cancelled bookings are excluded; events count
attended registrations. Paid and outstanding amounts remain partitioned by currency.
Responses are private/no-store and carry typed chart specs. Web and native member grants
share this contract; a claim session stays tenant-local through the existing claim policy.

**A pending payment no longer refuses a tenant dump (2026-09-06, owner decision D5).** Both
refusals are gone — `tenant_dump_cross_tenant` and `_source_row_allowed`. What makes carrying an
unsettled debt safe: (1) `preflight._check_live_checkouts` refuses any pending row with a live
rail, and it now counts `stripe_payment_intent_id` as live, not just hosted sessions; (2) pending
rows are held to the same `PAYMENT_CLEARED_VALUES` projection as terminal ones, so no order id,
session, intent, checkout URL, connected account or routing survives to be resumed on the target;
(3) `money_digest.money_fingerprint` is taken INSIDE the capture gate over pending payments plus
the settlement chain, and `publish_tenant_dump` revalidates it under the makerspace row lock, refusing
with `money_drift` when the source has moved on. Terminal rows are deliberately excluded from the
digest: they are immutable, so they cannot drift, and including them would make every ordinary
settlement read as drift. A blank digest (captures predating the field) is not revalidated —
blank means "not recorded", not "nothing owed". `provider` stays PRESERVE on pending rows: every
actual handle is cleared, so it is inert, and a target whose vendor differs simply resolves no
source and settles the charge offline.

**The payment ledger cannot be tombstoned; the rail can (2026-09-06).** `apps.payments` holds
the models and every ledger surface and is NOT in `SEPARABLE_APPS`; `apps.payments_rail` holds
checkout, the native intent, Connect, refunds, credential settings and the webhooks, and is what
a tombstone removes. Before the split, `TOMBSTONED_APPS=payments` withdrew the reconciliation
console and the member's own payment history — which, once debts could be recorded with no
gateway, meant such a deployment accrued money owed that nobody could read or settle. Existing
deployments keep writing `payments` in their env: `RENAMED_LABELS` translates it, so upgrading
does not fail `separability.E007`. The machine-service mark-offline/waive routes became
unconditional for the same reason; only the credential routes moved to the rail gate.

**Charge tracking is separate from the online rail (2026-09-06).** `charge_tracking_enabled` decides
whether a debt is RECORDED; `online_payments_enabled` decides only whether a Stripe/Razorpay rail may be
raised for it, and keeps all four of its clauses. The `charges.*` family carries tracking and is
deliberately free of any `payments` dependency, so uninstalling the module cannot prune it; `payments`
became **opt-in** at the same time. A charge raised with no gateway carries `provider=unclaimed` and is
claimed exactly once by the first checkout that reaches a provider, enforced by the payment
terminal-guard trigger. Settling one offline requires an append-only `ManualSettlement` receipt written
in the same transaction as the status flip. NOTE: the line below calling `payments.enabled` standalone is
stale — it is parented to the `payments` module, and the per-domain `payments.*` keys are parented to
their own domain modules with `payments` in `requires_modules`.

**Money, tax and the finance ledger (release 2, lane L5; #59, #71, #94, #100, #128 C-5/C-15/C-16).**
- *Tax is core, never the rail.* The engine (`payments/tax/`) lives in the permanent ledger; `billing.tax`
  is parentless and off by default. With it off every charge, document and number is byte-identical to
  release 1. A charge's `tax_snapshot` is frozen at `create_payment` and immutable (model and trigger
  `payments_payment_l5_guard`); documents copy their `tax_breakdown` from it, never from live settings.
  Splits are exact at two decimals by largest remainder; credit notes apportion what the invoice still
  has uncredited. A document carries a breakdown only inside an FY series (`document_tax_on_fy_series`).
- *FY numbering never renumbers.* Only documents issued while tax is on take the per-FY gapless series
  (`DocumentNumberCounter`, locked in the issue transaction, ≤4-char prefix, ≤16-char number, separate
  credit-note series); the release-1 series continues for everything else.
- *Two-person check is offline income only.* `billing.maker_checker` turns an offline settlement into an
  append-only `SettlementConfirmation`; the charge stays pending until a different `record_payment`
  holder confirms (no self-confirm: 409 and a CHECK constraint). It never touches refunds, expenses or
  payouts. Its queue is not switch-gated, so rows proposed while on still drain.
- *Claims move nothing.* A payer's "I've paid" claim is a message; only a staff confirmation writes the
  `ManualSettlement`, in the same transaction as the status flip. One claim per reference per space ever.
- *Unexpected captures are accepted, flagged and held -- never refused or refunded* (`billing.capture_flags`).
  A capture for a cancelled charge moves it to `paid_online` only under the transaction-local GUC
  `app.allow_late_capture_settlement`; a receipt for a different amount is admitted by the document
  guard only after a staff `issue_received` decision. Refund cases opened from a flag still need staff.
- *Disputes are record-only.* Always recorded (append-only history) whatever `billing.disputes` says;
  never cancel a subject, never refund, never change the Payment. Ingestion stays in `payments_rail`.
- *Polling never refunds.* The 5-minute gateway poll only reads providers: it settles a capture exactly
  as its webhook would, closes week-old unpaid attempts (the debt stays) and flags day-old pending refunds.
- *Pay links are bearer capabilities for one account-less, staff-raised charge.* Digest only, expiring,
  one live link per charge, public view shows no person; dropped from tenant dumps; no API-client scope.
- *Spending is always recorded (C-15).* `ledger_api.record_expense`/`record_receipt`/`void` never consult
  `finance.ledger`; that switch hides screens and reports only. `LedgerEntry` rows void once and are
  otherwise immutable (trigger `payments_l5_append_only`, which also covers opening balances, event
  budgets, claims, confirmations, flags, disputes and pay links; the purge GUC still deletes). A live
  entry is unique per (kind, source_kind, source_id), so retried callers never double-record.
- *PDF receipts are receipt-only (#155).* `evidence.image_validation` admits `application/pdf` (a `%PDF-`
  header and an `%%EOF` trailer) only for keys of the `receipt` evidence type; issue and return evidence
  and the staff/kiosk evidence presign stay images-only. Promotion still happens once from the staging key,
  the presign binds the declared type and the size range, and `ledger_api` refuses a file whose detected
  type differs from the declared one (`receipt_type_mismatch`) before marking it consumed.
- *Finance visibility goes through rbac per area (#100).* `finance_scope.finance_view` is the only
  answer: `view_finance` sees everything; `edit_inventory` inventory+loans; `manage_bookings` bookings;
  `manage_machines` machines narrowed to `machines.role_scope` types; `manage_events` events (C-16).
  Recording needs the area action or `view_finance`+`record_payment`; `record_payment` alone records
  no spending. Area reports in the registry are not schedulable (a scheduled copy has no viewer).
- *Nothing is counted twice.* Income vs spending reads Payments, Refunds, `EventPayoutEntry` tips and
  `LedgerEntry` rows; refunds and payouts are never re-entered as ledger expenses.
- *The money fingerprint covers L5 rows* (claims, confirmations, flags, disputes, ledger entries,
  opening balances, event budgets, FY counters), each key omitted when empty so older captures match.

**Booking ledger writes are required (BK-0, 2026-10-15).** With charge tracking enabled,
instant creation and approval commit their required debt in the booking transaction.
Debt lookup, insert or audit failure rolls back confirmation, calendar revision, audits
and post-commit notification callbacks. Recurrence retains its outer atomic transaction:
a required ledger failure rolls back earlier occurrences too. Cancellation likewise
requires the pending-charge update and audit to succeed with the booking transition;
failure rolls both back. Missing or nonpending charges remain a valid no-op, settled
money stays unchanged, and tracking disabled after confirmation does not prevent
cancelling an existing pending debt. Optional rail readiness, checkout scheduling and
post-commit checkout remain best-effort. Provider expiry/native-intent cancellation
retain the existing best-effort boundary in `payments/reconciliation_rail.py`.
No feature flag may bypass these ledger guarantees; cancellation provenance added by
BK-B must join the same transaction.

**A6 master switches are additive `AND`s, never replacements.** `payments.enabled` belongs to the `payments`
module, `mobile.push` belongs to the `mobile` module, and `presence.geofence` is standalone
(`parent_module=None`). All three sit **in front of** the readiness check each capability already had —
`online_payments_enabled` still requires the per-domain
`payments.<domain>` feature *and* resolved credentials; `deliver_native_push` still requires platform
FCM/APNs; `evaluate_geofence` still requires `geofence_effective`. Turning a master switch **on** can
therefore never make an unconfigured capability start working. `evaluate_geofence` returns `None`
when disabled; `require_inside` treats that as unavailable and refuses self check-in with staff
guidance. Authorized staff check-in remains available without location. They must
stay **independently switchable**: do *not* express the coupling as `requires_features` on the domain
features, because that would make the kill switch un-flippable until every domain was unticked first.
All three **default enabled** so their introduction changed nothing, and migration `makerspaces/0051`
backfills them onto pre-existing rows (`enabled_features` is stored per row, so a `default_enabled` flip
alone would read as OFF for every existing space). Bootstrap omits `geofence_enabled` entirely when the
feature is off, preserving the byte-for-byte dormant-payload invariant. A test that enables
`payments.<domain>` by assigning `enabled_features` wholesale must now include `payments.enabled` too.

**Social sign-in is platform-scoped and must never become a tenant feature** — it resolves before a
makerspace is selected, so a `social.*` feature key would be unreachable at token-verification time and
read as disabled for everyone (`test_a6_toggle_scoping.py` pins this). Disabling a provider is the
dangerous direction: `accounts/social_lockout.py` refuses, at the `/control/` form, to clear the last
credential of accounts that have that provider, no other provider, and no usable password — those users
cannot be recovered by forgot-password because there is no password to reset. Inactive users don't block
the change. This is the platform-wide twin of the per-user `last_credential` guard in
`unlink_social_identity`.

**The staff console's feature list is a hand-kept mirror and is drift-guarded.**
`frontend/src/lib/features.ts` `FEATURE_DEFINITIONS` backs the Space-Manager feature checkboxes;
`tests/test_capabilities.py::test_frontend_feature_definitions_match_the_backend` parses that file and
fails if it diverges from `capabilities.FEATURE_DEFINITIONS` (keep the one-object-literal-per-line shape
the guard reads). A feature missing there is invisible to the Space Manager who owns it, and a stale
`parent_module` renders a wrongly-disabled checkbox — which is omitted from the PATCH and silently clears
the capability. **Regenerating the OpenAPI snapshot requires the pinned toolchain**: `requirements.txt`
pins `drf-spectacular>=0.30`, and regenerating with an older installed version rewrites ~240 unrelated
lines (`allow_blank` `oneOf` wrappers, `nullable` on file fields) — check `pip show drf-spectacular`
before `manage.py spectacular`, and expect the diff to contain only what you changed.

**Two-level capabilities (modules + features).** `Makerspace.enabled_modules` (whole modules) is
**superadmin-only** — edited only in the `/control/` capability matrix; a staff-API PATCH containing
`enabled_modules` is a hard **403**. `Makerspace.enabled_features` (namespaced sub-features via the
`apps/makerspaces/capabilities.py` registry — `payments.machines|bookings|events|membership`,
`inventory.self_checkout`) is **Space-Manager-writable** (`MANAGE_MAKERSPACE`), validated so a feature can
be enabled only when its parent module (and any `requires_*`) is on, and audited (`makerspace.features_changed`).
A `FeatureDefinition.parent_module` of **None** = a standalone feature with no module prerequisite (effective
purely when enabled) — `inventory.self_checkout` is standalone (self-checkout + staff direct handouts are
per-makerspace loan capabilities independent of the public catalogue; they must NOT be reparented under
`public_inventory`). `feature_enabled`/`require_feature` (typed key `feature`) mirror the module guards;
bootstrap exposes effective `features: string[]` + feature-workflows. `payments.*` keys are **dormant
substrate** in the capabilities layer — enforcement lands in the payment tracks (C.2/C.3), not here. The
`/control/` matrix widget must derive its disable rule from each feature's real `parent_module` (never
disable a parentless feature — a disabled checkbox is omitted from POST and would silently clear the
capability). Widget templates live in the **app** templates dir (`apps/<app>/templates/...`), not project
`templates/`, so the form renderer (app-dirs only) finds them. The matrix's **module** choices come from
`module_registry.MODULES`, never from "defaults + keys already on the row" — that older rule made any
non-default module unreachable for a makerspace that didn't already have it (`notifications` was enforced
but un-enableable), and under opt-in defaults it would have hidden nearly the whole registry. Core is
**labelled, not disabled**, and unrecognised stored keys stay selectable so an untouched save can't drop
them.

**Every switch says who, at which level, and from what to what (module audit 1.0.0).** Module changes
audit `makerspace.capabilities_changed`, feature changes `makerspace.features_changed` (always through
`makerspaces/capability_audit.record_features_changed`, including the switches the membership editors flip
themselves), and both carry `scope` (always `space`), `authority` (`platform` superadmin, `space` staff or
`system`) and `via`; features also carry `turned_on`/`turned_off`. The deployment level (`TOMBSTONED_APPS`,
`SPACEWORKS_EDITION`, `HUB_LANDING_ENABLED`) is environment read at start-up, shown read-only, and has no
runtime writer to audit. The staff settings PATCH refuses (400) to turn ON a retired switch or one whose app
or module the deployment does not ship (`capability_eligibility.unavailable_features`); keys already stored
are never rewritten, and the restore/setup/pack paths (`restore_feature_configuration`) are exempt. Native
push registration is the `mobile.push` switch's surface (typed 404 when off); unregistering stays open.
`tests/modules/test_module_audit_0120_*.py` pin all of this over the live registries.

**The `membership` module gates the community feature, not RBAC (A7).** `MakerspaceMembership` is core
RBAC state, so gating it wholesale would lock a makerspace out of its own staff administration.
**Never gated:** membership list/create, role assignment, revoke, capabilities, staff roster,
`memberships/me`, and waivers (member read + accept, staff publish + witness — liability evidence, made
core by `cd2936d1`). **Gated by `membership`:** public join request, community requests in the queue and
the approve/decline on them, verify/unverify, member activity, referrals, profiles/directory, member cards,
plans and terms. Community invitations through `membership_services.invite_membership` are
Member-only and membership-gated at issue, queue, approval/decline and claim; referrals remain gated
with their additional `referrals_enabled`/`can_refer` checks. Built-in staff onboarding now uses
`accounts.staff_account_services` and account-bound initial-password invitations, outside this
community queue. Membership off never blocks staff creation or administrator password issue.
Email onboarding additionally needs Email + `staff.invitations`; with either off, use admin-set
passwords. The old shared invitation path must never grant staff roles to member accounts.

Staff invitation and activation/welcome owner mail uses the core `account` stream without the
community `members` category. Its source still rechecks the live role, owner, sender and revision;
the envelope or compatibility outbox owns the email leg exactly once. Community mail and existing
membership staff summaries retain their membership category and gates.

**Membership lifecycle (release 2 lane L4, 2026-10-31).** Fourteen `membership.*` switches, all off by
default, 404 their routes when off and keep their rows (#95, #128 C-8). These hold regardless of them:
- **Staff revocation requires staff approval for rejoin.** Open joins and peer claims wait for a
  staff decision after a revocation by someone else, including old rows with no revoking actor.
  A voluntary departure keeps the space's usual admission policy.
- **Financial year.** `makerspaces/financial_year.py` is the only place that decides which financial year
  a date is in; `fy_bounds(makerspace, on_date) -> (start, end)` (inclusive dates) and
  `fy_label(makerspace, on_date)` have fixed signatures other lanes (L5) call. The start month is a
  FINANCE setting: written only through `settings_authority.assert_setting_write("finance", ...)`, so the
  Space Manager (or superadmin) alone, never delegable; audited as `settings.changed` and
  `makerspace.financial_year_updated`. Changing it never moves an already-sold term.
- **Terms are a sale record.** `MembershipTerm` freezes price, joining fee, currency and plan type at
  opening; a plan edit never rewrites them (an imported or pre-R2 term has `price = NULL`, meaning unknown).
  `kind` is new / renewal / reinstatement. Plan types: rolling, financial year (ends at the FY end), fixed
  end (local midnight after the date), lifetime (`LIFETIME_ENDS_AT`; never renews, never pro-rated).
- **Term history is append-only.** `MembershipTermStatusEvent` rows are never updated or deleted outside a
  purge; each carries `effective_at` (the membership's own timeline) and `recorded_at`, so reports rebuild
  backdated standing. Every writer that changes a term's standing writes one in the same transaction.
- **Member numbers are fixed and gapless per space**, assigned under the makerspace lock at a community
  admission or the first term; they survive revocation, rejoin and card reissue. The printed pattern is
  display only.
- **Imports never link accounts (#128 C-13).** An imported row is an `ImportedMember` bound to an INVITE
  `MembershipRequest` with no user; only `claim_invitation` by a signed-in person whose VERIFIED email
  equals the invitation's activates it. Record-only rows get no invitation.
- **A Google Sheet is a SOURCE, never a second importer (L13).** See **Google Sheets import source** below.
- **Titles grant nothing.** No rbac reader may read `MembershipTitle`; authority stays in roles.
- **Erasure keeps money and audit.** Approving a per-space erasure ends the membership as a voluntary
  departure and blanks this space's record, titles, profile, application answers and imported details;
  `Payment`/refund/settlement rows and the audit log stay and the account is never deleted (account
  deletion is U-C's).
- **Refunds.** Membership refunds still move money only through a staff-approved `RefundCase`. An approved
  membership case ends the term the payment bought after the approval commits (X21) unless staff tick
  `keep_membership`; ending it opens no second case. FY/fixed terms are pro-rated to their own end; a
  lifetime term is full within `full_within_days`, then nothing; a paid-but-unopened next term is owed in
  full (#72).
- **Switches gate changes, not stored rules.** With `membership.plan_rules` off a plan keeps the rules it
  already has (no member's term changes underneath them); only CHANGING them is refused (`feature_disabled`).

**Membership plans, terms and invitation requests (forward plan phase 6, 2026-09-04).** Plans are optional
and never an access state: a `MembershipTerm` expiring changes neither `MakerspaceMembership.status` nor
`User.access_status`; the only effect is the per-makerspace opt-in `lapsed_members_cannot_borrow`, enforced
solely by `request_access.require_current_term` AFTER the who-may-submit rule has admitted the member
("current" = `status=active AND starts_at <= now` with expiry or promised grace still ahead,
so it does not depend on the hourly sweep), and a member who
has never held a term is untouched. **It is called on every path that HANDS a member a tool** — request
submission, self-checkout and its issue-evidence presign, and staff direct handout — and on no path that
takes one back: a lapsed member can always return. (It had one call site, request submission, until
2026-10-09: a lapsed member could still self-check-out or be handed a tool at the desk, and the switch was
missing from the settings serializer, so the console toggle never rendered.) It is inert while the
`membership` module is off, since plans are that module's. Bookings, events and machine service are not
borrowing and are not covered. One renewal charge per term, raised only by
`membership_plan_services.run_membership_renewals` as `Payment(subject_type=membership_term,
subject_id=term.pk)` inside the manual plan's 7-day window or the opted-in plan's local-day
renewal window, only when `charge_tracking_enabled(ms, "membership")`. Debt commits before
checkout creation; checkout retries reuse that debt. Optional `membership.auto_renew` plus
the plan's `auto_renew` opens exactly one successor after settlement/waiver, or without
charge tracking for a free renewal. `renewed_from` is one-to-one and remapped on import.
Promised `grace_until` survives policy changes and import; expiry never auto-revokes.
Cancellation stops renewal in the current lifecycle; a fresh audited admission resets it.

**Credit-only renewal cancellation (F-07).** `membership_renewal_credit` restores the exact applied
volunteer credit once under the term and credit locks. For historical renewals, migrations `0168`–`0169`
and the cancellation service use the same tenant- and member-scoped evidence from retained credit rows
and immutable audit records. Automatic restoration uses the historical applied amount and currency.
Ambiguous cases open an audited review, surface a pending notice to the member and hold automatic
renewal. Staff resolution requires member-management scope plus `manage_makerspace` and `record_payment`.
It rechecks candidate credits under lock, requires a single application batch and verifies the submitted
currency against available evidence. It audits restoration and resolution. Ledger-backed renewals and terms with a successor are
outside this credit-only recovery path.

**Plan payment mode and renewal conditions (FEAT-RENEWAL, decision 960).** `MembershipPlan.payment_mode` is
`free` / `online_or_hand` / `hand_only`, read ONLY through `membership_plan_payment_mode` and enforced server-side at every
seam that raises a plan charge or checkout (`charge_admission`, `raise_term_start`, `raise_renewal`, `attempt_checkout`,
`create_term` price, and `create_checkout_url` itself): `free` records no debt and freezes price 0; `hand_only` records the
debt but NEVER schedules an online page (`PaymentsUnavailable` from the central checkout), so it works with no payments rail,
settled by the member's "I've paid" claim and staff confirmation through `ManualSettlement`. It is independent of
`charge_tracking_enabled`. Renewal conditions (`renewal_requires_approval`, `renewal_reask_answers/photo`,
`renewal_extra_grace_days`, `renew_into`) gate the AUTOMATIC next-term opening (`_open_next` holds, stamps
`renewal_held_at` once); a staff-opened term is itself the approval. `renew_into` is resolved at renewal time
(`membership_renewal_conditions.target_plan`) and prices the charge. The smart-group eligibility seam is
`renewal_group_eligible`: a plan's optional `renewal_smart_group` (FK, SET_NULL; set only with `membership.groupings` on) limits
who renews automatically - no group or the switch off = everyone, an archived group = nobody (fails closed). Renewal-family
reminders target the same set (`integrations.reminder_routing.eligible_memberships`, applied in
`membership_renewal_reminders._terms`), so a member their plan will not renew is not told to renew. **Every write of a member's application answers calls
`membership_answer_audit.record_change`**: audit `membership.answers_changed` carries the member id and CHANGED FIELD KEYS
only, never a value.
Owner-only lifecycle mail and subject exports require their separate opt-in features.
Personal export row ownership intersects tenant RBAC and uses the reviewed export field
classification; staff tenant-export routes and runners refuse personal jobs.
An `InvitationRequest` is a lead, not authority:
name/email/phone are scoped source PII (encrypted at rest, purged with `membership`, `(PRESERVE, DROP)` in
tenant dumps), the public endpoint answers the same 202 to real and honeypotted submissions, and "Invite"
only ever calls `membership_services.invite_membership`, inheriting the role non-escalation and the
community/staff discrimination of a hand-typed invitation.

**Payments (Stripe, C.2/C.3; dormant until configured).** `apps/payments.Payment` is the **single payment
authority** (one row per subject via unique `(makerspace, subject_type, subject_id)`; positive amount;
statuses pending/paid_online/paid_offline/waived/canceled; terminal rows immutable — **enforced by a Postgres
BEFORE UPDATE/DELETE trigger that blocks terminal-row mutation AND blocks DELETE unless the purge GUC
`app.allow_immutable_delete='on'` is set; `Payment`+`ProcessedStripeEvent` are in the lifecycle purge graph**).
Effective online payment = `feature_enabled(ms,"payments.<domain>")` AND `MakerspacePaymentSettings.is_configured`
— blank creds fail closed; no platform-wide Stripe fallback (a **Stripe-Connect creds track** for managed hosting
is planned, self-host stays per-makerspace raw keys). The webhook settles both synchronous
(`checkout.session.completed` payment_status=paid) and **asynchronous** (`checkout.session.async_payment_succeeded`,
matched by session id) charges. **Machine-service pricing lives in `apps/machines.MakerspaceMachineTypePricing`
(per makerspace × machine_type; built-in AND custom types; `rate_per_unit`/`flat_fee`/`payment_enabled`),
NOT in `MachineType.capability_config` (which is structural-only — no pricing/payment keys); currency = the
makerspace default currency snapshotted into `Payment`; the charge quantity is `service_payments.effective_quantity`
(minutes→`actual_minutes`, else `actual_consumed_quantity`, else grams). Configuring machine types AND their
pricing is gated by `rbac.is_space_manager_identity` (space-manager membership only — NOT `MANAGE_MACHINES`
breadth — honoring archived scoping; surfaced to the console via the per-membership
`can_configure_machine_types` flag).** **Never-block:** machine `complete()`/`collect()` succeed even if
Payment creation or Stripe checkout fails; checkout is created post-commit best-effort (and can be regenerated
on demand via the member endpoint). **Webhook always settles:** `apply_webhook_event` verifies the
per-makerspace signature on `request.body`, is idempotent via `ProcessedStripeEvent`, and settles a matching
pending Payment to paid_online **regardless of the live feature toggle** (a real charge is never stranded); a
paid event for an already-terminal payment is audited (`payment.paid_after_terminal`), not dropped. Reconciling
(mark_offline/waive) best-effort **expires** any live Checkout session. Checkout return URLs come from
`platform.member_area_url` (VERIFIED custom domain → `/member`, else shared `/m/<slug>/member`). Legacy
`MachineServiceRequest.payment_*` are **read-only historic** (a backfill migration maps them into Payment);
refunds are out of scope. Amounts are staff-private (serializer split); requesters/members see status + own
checkout link only.

**Payment credentials, subjects, and reconciliation (Phase C final tracks).** Self-hosted makerspaces
may manage their own encrypted Stripe credentials; managed hosting resolves through platform Stripe
Connect without exposing secret values. Credential mutation validates live Stripe ownership and protects
in-flight checkout/webhook sessions. Booking, event-registration, membership-dues, and machine-service
charges all create the same immutable `Payment` subject rows. Reconciliation is makerspace-scoped through
RBAC, reports/dashboard aggregates never flatten tenants, and offline/waive actions audit the actor and
best-effort expire live online sessions.

**Per-makerspace provider setup.** Space Managers select Stripe or Razorpay and provision
their own credentials through the staff payment-settings API/panel (`MANAGE_MAKERSPACE`,
scoped through RBAC). Provider/credential writes require
recent server-owned session reauthentication. All credential inputs are write-only, including
public keys; responses contain set booleans and exact per-space webhook URLs. Omission preserves
a credential, `""` clears it, and secret setters encrypt it. Audits contain field names only.
Provider selection is checked again under the checkout coordination settings-row lock and
returns 409 `payment_provider_conflict` if the other vendor has a pending collection with a
live hosted/native handle (the same handle/expiry rule as tenant-migration preflight).
Razorpay rotation/clearing likewise refuses pending Razorpay collections. Bare debts do not
block selection. This does not change charge tracking or the online-payment availability gates.

**Refunds and loan charges (forward plan phase 6, 2026-09-04; owner decision 7 defaulted to "charging
allowed, off by default").** A `Payment` row never changes for a refund: refunds are `payments.Refund`
ledger lines on a `paid_online` Payment, the sum of PENDING+SUCCEEDED refunds never exceeds
`payment.amount` (enforced under the Payment row lock and in `Refund.clean()`), a settled refund is
immutable, provider I/O happens outside every row lock, and webhooks (`charge.refunded`/`refund.*`,
`refund.processed`) only ever settle a locally raised PENDING row through `_record_once` — a dashboard
refund this deployment never raised is logged, never invented. Loan charges (`LOAN_DEPOSIT`,
`LOAN_LATE_FEE`, one each per request by the subject uniqueness) are raised only by the workflow module,
post-commit, through `apps/hardware_requests/loan_payments.py`, and never block a handover or return —
except the one opt-in gate: with `loan_deposit_blocks_issue` on, `issue_request` refuses with
`deposit_required` (409) **before** the QR/evidence Hard Rules, fails OPEN on payment-system errors, and
the deposit it raised is the row the later issue accepts. A late fee is computed exactly once at close
(`ceil(days past due + grace) × per_day`, capped when the cap is > 0) and never recomputed; an uncollected
deposit is cancelled at close, a collected one is released only by a staff refund. `payments.loans` is an
additive AND behind `payments.enabled`, the `payments` module and resolvable credentials; off means nothing
is raised and lateness is only recorded.

**Refund cases are entitlements, never money (decision #59/#60, 2026-10-21).** `payments.RefundCase`
records what a member may be owed; it never counts against the refundable balance, is never settled by a
webhook and never blocks deletion as a pending refund does. The ONLY path from a case to money is
`services_refund_decisions.approve_case`, a staff action, which creates the `Refund` under the lock order
domain row -> Payment -> RefundCase -> Refund (the same Payment-first order as `settle_refund`). Rules:
- **One active case per payment** (`open`/`approval_failed`, DB-conditional unique) and at most one
  ordinary policy assessment (`kind=due`) per payment. Each separate capture after cancellation can open its own
  review case. Every writer locks the Payment first and decides both rules
  under that lock, so a booking cancellation never raises an IntegrityError: a cancel UPGRADES an active
  member request in place, and a member asking on an open due case adds their reason to it.
- **A case opens only when something is owed** (R5): a cancellation whose due is zero opens nothing; a
  member request opens with due zero and staff decide the amount. Loan deposits are never requested (their
  release path is `release-deposit`).
- **Due arithmetic** (`refund_policy.assess`): balance cap first; a space-cancelled event and a booking
  staff cancelled on a member's behalf (`staff_cancelled`, decision 72) owe the full balance; otherwise the area policy band (full / percent / nothing) minus the fee (space currency only)
  minus refunds already made, floored at zero, rounded DOWN to min(ISO exponent, 2). Policy areas are
  `events`, `bookings` and `membership` (owner decision 68, superseding the membership half of #60). No
  per-event override in v1.
- **Membership terms** (`refund_policy_membership`): a renewal charge raised against term T pays for the
  term opened with `renewed_from = T`, so that successor is the covered term. One default rule per space
  plus optional per-plan rules (`RefundPolicy.plan`; a plan rule wins). Full refund before the term starts
  or within `full_within_days` of its start; then `partial_mode` `pro_rata` (amount x unused / total, multiplied
  before dividing) or `percent` until the term ends; then nothing; minus the fee. A paid renewal whose term
  never opened is owed in full. `cancel_term` (and so membership revocation) opens the due in its own
  savepoint for both the term's own renewal and the charge that bought it; "do not renew" only voids a
  pending renewal and opens nothing. Dues and admission charges have no term: request-only.
- **Approval re-clamps** to the live balance, refuses more with 409 `refund_exceeds_balance`, and voids the
  case (then 409) when nothing is left. A refund raised outside a case voids every active case once the
  balance reaches zero (`void_exhausted_cases`, called inside the Payment lock by `open_refund_locked` and
  `record_offline_refund`); approval marks its own case approved BEFORE creating the refund for that reason.
- **Authority**: deciding is `_require_subject_authority` per case (+ machine scope); VIEW_FINANCE reads the
  whole queue but cannot decide; an offline approval also needs RECORD_PAYMENT and a receipt. Online approval
  calls the provider after commit; a refusal moves the case to `approval_failed`. With `payments_rail`
  tombstoned an online case answers 409 `refund_rail_unavailable` -- decline is its only exit.
- **Events and membership-term cancellation swallow payment errors**, so `refund_case_sweeper` rebuilds
  missed due cases hourly in both schedulers (bounded 7-day lookback, and NEVER before the deploy
  watermark -- the apply time of `payments.0023_refund_cases` in `django_migrations`, so the first deploy
  back-fills nothing; no record means the sweep does nothing (decision 72); terms are timed by their
  `membership.term_cancelled` audit entry; the events half is skipped when `events` is tombstoned). Bookings open their case
  in the cancellation transaction and roll back with it.
- Open, approved and approval-failed cases join `money_fingerprint`; purges delete cases before refunds
  (both PROTECT); an undecided case is the `refund_under_review` deletion blocker.
- Stripe Connect refunds send `refund_application_fee` when the charge carried a platform fee and never
  `reverse_transfer` (direct charges have no transfer).

**Payments completeness pass (2026-10-09, lane `payments`).** Five rules the audit found broken or
unpinned; each now has a test under `tests/payments/`:
- **A closed hosted checkout is forgotten in BOTH column pairs.** A checkout is recorded in the
  Stripe-shaped columns and the generic `external_order_id`/`checkout_url`; the expiry webhook and
  credential rotation cleared only the first pair, so `create_checkout_url` handed back the dead
  link forever. `payments/checkout_expiry.forget_closed_checkout` is the one place that clears a
  closed page, and `live_checkout_url` is the one reader (member list, checkout endpoint, service):
  a link counts only while `stripe_checkout_session_expired_at` is null. `stripe_payment_intent_id`
  is never cleared there — it is the refund anchor.
- **Native payments dispatch on the Payment's resolved vendor BEFORE any provider call.** Stripe
  PaymentSheet keeps its PaymentIntent rail; Razorpay native Checkout uses an Order. A Razorpay
  source carries its key secret in `secret_key` and must never be passed to Stripe. Both response
  branches carry `vendor` and `payment_id`; hosted checkout and native rails remain mutually exclusive.
  Razorpay recovery is lookup-first: fetch a stored order, otherwise search by deterministic
  `sw-pay-<payment.pk>` receipt (at most 40 characters) before creating. Reuse requires an exact
  receipt, matching payment/makerspace notes, integer minor-unit amount, currency, and
  `created`/`attempted` state. A duplicate-receipt 400 repeats that lookup; incompatible provider
  state fails closed with a logged 503. Provider error descriptions stay out of logs and responses.
  Offline settlement/waiver marks native Orders closed locally; Orders never reach the Payment
  Link cancellation API, and their IDs remain available for late-capture matching.
- **Razorpay captures retain the refund anchor and deduplicate excess by provider payment ID.**
  Pending or waived charges settling online store the capture's `external_payment_id`. Other
  terminal rows are untouched. A different capture is audited once per provider payment ID as
  `payment.double_paid_refund_required`, with `provider_payment_id`, `amount_minor` and `currency`.
  `order.paid` and `payment.captured` for the same capture never flag excess. Staff refund excess
  collections in the provider dashboard using that audit ID; no in-app refund action or change to
  `Refund.counted_total` is involved, preserving the original charge's refundable balance.
- **Provider amounts use the currency's ISO 4217 exponent** (`payments/money.to_minor_units`): zero
  for JPY/KRW and the rest of Stripe's zero-decimal list, three for BHD/JOD/KWD/OMR/TND. Checkout,
  the provider seam, native intents, refunds, the Connect fee and refund-webhook matching all use it;
  `int(amount * 100)` anywhere in a money path is a bug.
- **Money columns store thousandths (0.001); a charge moves at the provider's capturable precision**
  (open items F4, decision 261). Every money `DecimalField` is `max_digits=13, decimal_places=3`
  (`payments.money.MONEY`; percentages, rates and quantities keep their own places), so KWD/BHD/OMR/
  JOD/TND keep their fils and a USD/JPY value is the same number with trailing zeros (migration is
  value-preserving). Stripe and Razorpay both require the last digit of a three-decimal currency to be
  0, so `money.rail_exponent`/`quantum`/`quantize_money` give 0 places for JPY, 2 for USD and **2 for
  KWD** -- quote (tax engine `q`), charge, refund, receipt and report round ONCE at that grid, and
  `to_provider_minor_units` refuses (`AmountNotCapturable`, surfaced as `PaymentsUnavailable`) an amount
  with a stray fils instead of rounding it silently. Rates and ledger entries (offline, expenses) keep
  the full three places. API money uses `money_fields.MoneyField`, which renders `"12.35"` when the third
  decimal is 0 and `"1.255"` when it is not; exports use `money.money_text`. Never write
  `quantize(Decimal("0.01"))` on a money amount that has a currency in scope.
- **Settling a charge closes what no longer applies** (payments audit R-9/R-12): every terminal
  settlement (online capture, offline receipt, waiver) rejects the charge's open "I paid" claims and
  awaiting maker-checker proposals through `settlement_supersede.supersede_open_settlements`, writing
  `payment.paid_claim_superseded`/`payment.settlement_superseded`; the claim or proposal being confirmed
  is named with `keeping(...)` and finished by its own step. `payment.paid_after_terminal` and
  `payment.double_paid_refund_required` are written once per provider payment id (R-7/R-8).
- **Loan rental is priced at issue** (A-5, decided as intended): the quote frozen when the loan is issued
  is what the borrower owes; returning early does not re-price it (late fees are the only return-time
  charge). **Booking money** (A-6): included plan hours are applied at quote time, frozen at the decision
  and restored by an append-only ledger row on cancel or move, never recomputed from a fresh allowance.
  **Event money** (B-8/B-11): an event's ticket charges are raised at order time and its venue fee at
  publish, with `events/venue_fee_retry.py` re-raising a fee that stayed `configured` for ten minutes;
  a pending gift is never a debt and the 10-minute donation dedupe is the only double-submit guard.
- **Shop orders take an `Idempotency-Key`** (B-10): `ShopOrder.idempotency_key` is unique per space when
  set, so a double submit returns the first order and its charge; another buyer's key is a 409.
- **Purges delete `Refund` rows before `Payment`.** `Refund.payment` is PROTECT, so both the
  makerspace purge and `machines.service_lifecycle.delete_for_makerspace` raised ProtectedError for
  any space that had ever refunded. Manual settlements still cascade.
- **Receipts reach both sides.** The staff reconciliation row carries the standing manual receipt
  (`settlement`, with `corrected` when amended) and the console corrects it through
  amend-settlement; the member row carries `refunded_amount` and `refunds` (never `created_by`).
  `StaffPaymentSerializer` deliberately drops the refund fields so the machine-service queue does
  not grow a query per row. The machine-service waive route now answers 409 on a terminal charge,
  like every other reconciliation route, instead of a silent 200.
- **Retained Stripe keys keep old Stripe charges alive after a switch to Razorpay** (PAY-REVIEW
  1.0.0). `raw_credentials_configured` follows the SELECTED provider and governs new checkouts
  only; the per-space Stripe webhook and `source_for_payment` read `resolution.stripe_keys_retained`
  instead, exactly as `razorpay_source` already ignores the selection for Razorpay rows. Before,
  every Stripe event after a switch answered 400, so a pending refund never settled. **Decision
  360:** after a provider switch the OLD provider's keys stay usable for settling, refunding AND
  paying old debts online (a new hosted page on an old-vendor row) until the operator clears
  them, in both directions. Only new charges follow the selection.
- **Decision 360 money follow-ups (PAY-REVIEW 1.0.0).** The Connect fee on a NEW charge in a
  three-decimal currency is rounded half-up to a multiple of 10 minor units (stored fees never
  change). Razorpay native Orders send `payment_capture: 1`, and auto-capture is a documented
  setup requirement. A refund whose provider answer is unreadable (an exception carrying a 2xx,
  or `RazorpayUnreadableResponse`) is `outcome_unknown`: it stays PENDING and reserved, never
  FAILED. `checkout.session.completed` settles only on `payment_status == "paid"`; a Payment is
  always positive, so `no_payment_required` never settles one. Razorpay deliveries are claimed
  by event id AND `sha256:<signed body>` (`claim_razorpay_event`), because the delivery-id header
  is outside the HMAC.
- **The gateway poll forgets a hosted page only when nothing can still pay it unmatched**
  (PAY-REVIEW 1.0.0). `_abandon` clears a page's ids when `_expire_checkout_best_effort` returns
  True (provider confirmed closed; Razorpay `expire_checkout` reads the link back after a refused
  cancel). A Stripe debit still processing keeps both its hosted page and PaymentIntent:
  checkout must not create a second debit that could overwrite the first settlement anchor.
  An unconfirmed attempt is retried next sweep.

**Native clients use attested device grants, never browser-token shortcuts.** Device login starts with a
short-lived attestation challenge and creates a revocable `DeviceGrant`; access tokens carry
`device_grant_id`, refresh tokens rotate in a grant family, and replay revokes that family. Native
staff makerspace selection requires `X-Makerspace-Id`, an attested staff-kind grant, its fixed
tenant and active local staff membership;
core own-charge surfaces retain their account-only ownership exception. Push
tokens are encrypted with an HMAC dedup fingerprint, owned by a device grant, and disabled when a provider
reports them invalid. Native Stripe PaymentSheet and Razorpay Orders delegate to the same
Payment/provider resolution as web checkout, with rail-specific idempotency/recovery.
Native staff issuance requires staff kind, password, MFA and attestation. Phone/social/OIDC
issuance is member-only; platform accounts cannot receive native grants.
`session_authority=native_staff` still requires current local actions and a selected makerspace
matching URL/body targets. Refresh cannot promote a member grant, organization grants never
supply native authority, and both forms of superadmin are refused at device grant issuance.

- **Sign-out follows the credential's scope.** Device logout revokes that grant, its refresh
  families and its push devices; per-session revoke invalidates the selected browser or device
  session. Password change/reset revoke every device grant; account deletion signs out everywhere,
  and restore requires fresh sign-in.
- **`POST /api/v1/auth/logout-all` is global and always available to authenticated browser and
  device sessions**, including account-only members, without a makerspace or feature gate. One
  transaction revokes active browser sessions, legacy refresh sessions, device grants (and their
  push devices), and blacklists outstanding refresh tokens. It audits `auth.logout_all` with counts
  per kind and clears the refresh cookie and selected account context. The response counts browser sessions (including legacy)
  and devices; audit metadata separates modern and legacy browser sessions.
- **Settings-time authenticator enrollment on a device keeps that grant, never mints one.**
  `POST /auth/mfa` from a member device session records the grant in the challenge. Starting
  invalidates the caller's tokens (new MFA version), so `/auth/mfa/enroll` and `/confirm` use the
  challenge as the credential, as on the web; another authenticated grant and browser headers are
  refused, and the result is issued only on the recorded, still-active grant. Enabling revokes
  every other grant, browser session and outstanding token, rotates only the kept grant's families,
  and re-issues a pair on it. No grant is created without attestation. Staff device sessions are
  refused (`native_staff_mfa_managed`); recovery regeneration and disable still sign the device out,
  because re-issuing there would mint an MFA-verified session from a password-only proof.
- **Membership revocation and self-leave invalidate push only in that makerspace.** The shared
  `_revoke_locked` cleanup deactivates the user's active `PushDevice` rows there and stamps
  `invalidated_at`; their grants and push subscriptions in other makerspaces remain usable.

**Native app configuration lives on the registration (phase 1e).** Only one approved global
identity per platform/environment is allowed (database constraint). The
deployment-owned `PlatformAttestationSettings.app_display_name` is edited in `/control/` and
published as `native.app_display_name` alongside `native.app_identity.{android,ios}` (production
app ID and public signer list, or null). Editing the name preserves blank write-only credential
inputs. Signer rotation updates the existing registration; replacing its app ID requires revoking
the old registration before approving the new one.
All native eligibility checks
require an approved deployment-global registration (makerspace IS NULL); association files and
minimum versions additionally require production. Registrations hold 1–5 Android distribution signer
digests or exactly one Apple App ID Prefix. Challenges snapshot the complete list and retain the
first scalar for the external verifier; every grant issuer records the matched signer from verified
metadata, including MFA. Only an empty registration list may consult DEVICE_ATTESTATION_APPS, with
a warning check; new operator configuration needs no env JSON. External verification supports only
the first signer. The legacy tenant_restore_target_state.reconcile_native_app_registrations helper
still rebuilds rows from env declarations, has no caller in this tree, and is a compatibility gap;
it must not be introduced into a live restore without adapting it to stored identities. These
platform security models remain omitted from tenant exports. The highest dotted-numeric production
minimum per platform comes from registrations. Readiness uses one read-only builder for the
superadmin API and /control/ page, with login separate from optional push/revocation/associations,
no secret values, persisted readiness state or provider probes. Registration edits use the existing
control settings audit mixin.

**Mobile associations grant no browser trust.** Exact well-known JSON paths are served only on
configured primary frontend hosts and verified, servable non-archived custom frontend domains.
Managed host middleware keeps its 400 refusal; other untrusted hosts receive view-level 404. The
existing integrations/mobile_link_contract.py supplies all supported components and exclusions.
Only public application proxy blocks route these paths; control-plane and tunnel snippets, their
404 fallback and socket-peer allowlists stay unchanged. See docs/mobile-integration.md.

**Generic OIDC providers are configuration, not a second verification path (phase 17).**
`accounts/models_oidc.OidcProvider` (superadmin-only, platform-scoped) holds `issuer`, `jwks_url`,
`client_id` and two switches; `social_oidc.verify_oidc_token` reuses the same
`social_jwt.decode_rs256_token` the built-ins use, because two RS256 implementations means two
places to get RS256 wrong. This covers Keycloak, Authentik, Azure AD, Okta and Google Workspace —
they differ only in configuration. Load-bearing details:
- **No client secret is stored.** This is the ID-token flow: verifying a signature needs only the
  JWKS, so there is no secret to leak and none is modelled.
- The stored provider key is **`oidc:<slug>`**, namespaced so a provider slugged `google` cannot
  shadow the built-in. `SocialIdentity.provider`/`SocialLoginNonce.provider` widened to 64 and lost
  their `choices` — validity is answered by configuration (`provider_for_slug`), which an enum never
  could. `_available_username` now strips the colon, which Django's username validator rejects.
- **`allow_auto_link` exists for an IdP that does not verify email ownership.** With it off, an email
  match demands an explicit link instead of silently handing over the account. Auto-link still
  additionally requires provider-asserted `email_verified` **and** a locally verified address — the
  switch only allows it to be considered. `email_verified` is parsed strictly: a missing claim must
  never read as verified.
- **`issuer` is compared verbatim, never normalized.** The built-ins accept two spellings only
  because Google genuinely issues both; tolerating a trailing slash generally is how an issuer check
  stops being a check. A provider row **cannot be deleted** in `/control/`, only disabled — deleting
  it orphans every `SocialIdentity` naming it and locks out anyone who never set a password, the same
  lockout `social_lockout` refuses for the built-ins.
- **SAML is deliberately NOT included.** It is not a configuration variant of the same flow: it needs
  XML signature verification (a new security-sensitive dependency), a POST binding, and its own
  assertion/replay handling. It is its own phase, not a footnote to this one.

**Clerk is a REDIRECT-flow provider kind, not an account store (decision 1031).** `OidcProvider.kind=clerk`
is a normal OIDC server for the generic flows (authorize/callback, link, reauthentication, account
restore) and is NOT `is_hosted` (that means the exchange-only Supabase/Firebase kinds). Load-bearing:
- **One input derives issuer and JWKS** (`clerk_config`): the Clerk frontend API origin (HTTPS, public
  DNS name, port 443, no path/credentials) is the issuer verbatim and `<origin>/.well-known/jwks.json`
  the key set; `client_id` is operator input. A bad URL derives blanks, which `is_configured` reads as
  "not offered". Slug and issuer freeze once linked, like every OIDC row.
- **The secret leaves only to the Clerk host.** `OidcProvider.client_secret` is Fernet-encrypted
  (`set_client_secret`), write-only in `/control/` and the console API (`client_secret_set` reports
  presence), never audited or logged. `discover()` for a Clerk row refuses a private issuer address
  (SSRF), a discovery `jwks_uri` that is not the derived URL, and an authorization or token endpoint
  on another host, so a hostile discovery document can neither move the keys nor receive the secret.
  An unreadable stored secret is `OidcProviderUnavailable` (503), never a 500.
- **Hardening (decision 1054).** Every Clerk HTTP call (discovery, token POST, JWKS) goes through
  `oidc_pinned_http.pinned_request`: it resolves once, refuses unless EVERY address is public, connects to
  that address with TLS verified against the hostname, and never follows redirects (closes DNS
  rebinding). Endpoints must match the issuer's full netloc on port 443. `OidcProvider.save` blanks the
  stored secret when the Clerk issuer changes or the kind leaves Clerk without a new secret in the same
  save. The token-endpoint auth method comes from discovery (`client_secret_basic`, else `_post`, else
  `none` with PKCE; a blank secret against an endpoint that requires one is refused). Clerk rows are
  created with `allow_auto_link=False` (console API and /control/); the Clerk instance must keep email
  verification mandatory before the superadmin turns it on. `set_client_secret` always encrypts: a raw
  secret starting `fernet:` is not taken as ciphertext.
- **Default-OFF switch that fails CLOSED.** `PlatformLoginMethods.clerk_enabled` (default False, chosen
  at install via `SETUP_SOCIAL_PROVIDERS` or `set_login_methods`) is part of `OidcProvider.is_configured`,
  so the public config, start, callback, link and reauthentication all see it; an unreadable switch
  means off. `available_providers` judges the PROPOSED switch, so turning Clerk off is refused when it
  strands someone.
- **Web only.** Native apps never see Clerk (`config_native`) and the client-supplied-ID-token route
  refuses it (`views_social_helpers._verify`): the only door is the server-side code exchange.
- No Clerk SDK or script is loaded and the CSP is unchanged: sign-in is a top-level redirect.

**Supabase Auth and Firebase Auth are provider KINDS, not an account store (decision 949).**
`OidcProvider.kind` is `oidc` (default) | `supabase` | `firebase`. They are sign-in providers like
Google: SpaceWorks keeps its own `User`, roles, MFA, recovery and audit; every OIDC rule above still
holds (member-only, platform-scoped, behind the `social` master switch, `social_lockout` and the
`last_credential` guards, rows never deleted, `oidc:<slug>` keys). Load-bearing details:
- **One input derives issuer, JWKS URL and audience** (`hosted_idp_config.derive_hosted_fields`, run
  by `OidcProvider.save()` on every write path): the Supabase project URL (`<url>/auth/v1`,
  `aud=authenticated`) or the Firebase project ID (`securetoken.google.com/<id>`, `aud=<id>`).
  A hand-typed issuer on a hosted row is overwritten; changing the input of a LINKED row is a new
  issuer and is refused like any issuer change. No secret is stored -- legacy HS256 Supabase
  projects cannot be verified and are refused until they rotate to asymmetric keys.
- **Still one JWT verification path.** `social_jwt.decode_rs256_token` takes an explicit per-kind
  `algorithms` allow-list (`KIND_ALGORITHMS`: Supabase RS256+ES256, everything else RS256); the
  header `alg` is only checked against it, the JWK must match its key type/curve, and HS*/`none`
  can never be allowed. The built-ins keep the RS256-only default.
- **Replay binding without a token nonce** (neither service carries ours): the exchange
  (`POST auth/social/hosted/<slug>/exchange`) burns the origin-bound one-time browser nonce first,
  requires `iat` (and Firebase `auth_time`) within 5 minutes, and records the SHA-256 of the token's
  DECODED segments (a re-spelled base64url copy is the same token) in
  `HostedIdpConsumedToken` (unique) **inside the sign-in transaction**, so a replay is refused and a
  refused sign-in rolls the record back. Rows hold no person reference and are swept once the token
  expires (`purge_spent_challenges`).
- **Email trust is strict and Supabase `user_metadata` is never trusted**: a signed-in Supabase user
  can rewrite their own user metadata, so only a top-level literal `email_verified: true` counts
  (Firebase sets it; a Supabase project can add it with a server-side access-token hook). Missing
  means unverified: no auto-link, `account_link_required`, and `social/hosted/<slug>/link` from a
  signed-in browser session (never signs anyone in; audited `auth.hosted_idp_linked`).
- **Hosted rows never reach the generic OIDC flows**: discovery/redirect sign-in, OIDC linking,
  reauthentication, account restore, the ID-token route and the native config all use
  `redirect_provider_for_slug`, which excludes them. Anonymous Supabase sessions and non-
  `authenticated` roles are refused.
- **Configuration**: `/control/` and the web console take a Kind; the installer's hybrid "Sign-in"
  row and cloud env (`IDENTITY_PROVIDER`, `SUPABASE_URL` / `FIREBASE_*`) seed a row through the
  idempotent `manage.py add_identity_provider`, always created switched OFF.

**Social identity is global; authorization remains per makerspace.** `SocialIdentity(provider, sub)` links
Google/Apple to the global `User`; it never grants a role. Provider JWTs are server-verified against bounded,
cached static JWKS endpoints and one-time origin/device-bound nonces. Auto-linking is allowed only when both
provider and local email are verified. All social/OIDC sign-in and linking is member-only;
native linking uses a nonce bound to the current device grant and the `social_link` throttle; browser linking
keeps the origin nonce. **Adding or removing any way in (provider, hosted IdP, phone) needs recent
reauthentication on every session**, checked before a nonce, attempt or code is spent (`require_recent_reauth`,
`require_phone_step_up`; 403 `recent_reauth_required`; a walk-in record has nothing to prove and is exempt);
staff/platform accounts use password plus local MFA. Social
tokens carry `surface=member|staff`: member tokens are rejected by staff APIs, while staff tokens require
the exact trusted staff origin and matching tenant scope on access and refresh. Provider secrets remain
write-only/encrypted, and unconfigured social auth is omitted from public config.

**Phone is a login identity on a SEPARATE column, and only when VERIFIED (phase 18).**
`User.phone` stays free-text contact info (non-unique — two members may share a landline, and it is
copied onto requests as text). The identity is `User.phone_e164` + `phone_verified_at`, with a
partial unique constraint on non-empty `phone_e164` (the `uniq_telegram_user_id` shape). Reusing
`phone` was rejected: it would have meant rewriting existing free-text values in a migration and
putting a unique index on a column that already holds duplicates in real deployments; `phone_e164`
starts empty everywhere, so its constraint always applies cleanly.
- **`save()` clears `phone_verified_at` whenever `phone_e164` changes — unconditionally.** That is
  the guard stopping an edited number from inheriting a verified stamp, and `/control/` can edit the
  field, so it cannot live only in the service. Consequence: the linking service must write the
  stamp **after** `save()` via `User.objects.filter(...).update(...)`, exactly as
  `confirm_challenge` does for `email_verified_at`. Setting both in one `save()` silently loses it.
- **Deferred raise, or the attempt cap is inert.** `confirm_link`/`confirm_login` collect a failure
  and raise **after** `transaction.atomic()` exits. Raising inside rolls back the
  `failed_attempts` increment with everything else, so the counter never rises and a code stays
  guessable — the bug that shipped in the first draft and that `test_attempts_are_capped_per_challenge`
  caught. `services_registration.confirm_challenge` defers for the same reason.
- **MEMBER SURFACE ONLY.** `refresh["surface"]` is hardcoded `"member"`, never derived from the
  request. An SMS code is the weakest factor here (SIM swap, number recycling) and staff hold
  destructive powers, so staff must use their tenant password door plus local MFA where required.
- **The login start endpoint is a uniform 200 in every case** — unknown, malformed, suspended, or on
  cooldown. `ChallengeCooldown` is swallowed there on purpose: a 429 only for real numbers leaks
  exactly what the generic ack protects. The text itself is sent after the response is written
  (`_issue(later=...)`), so a known number does not answer slower. `LINK` and `LOGIN` challenges are discriminated by
  `purpose`, so an abandoned link code cannot sign anyone in, and the code digest is
  **domain-separated by number** because a login challenge is resolved by number, not by user.
- **Requesting a code and guessing a code have SEPARATE per-number budgets**
  (`phone_otp_number` vs `phone_confirm_number`). One shared bucket meant three typos locked a
  member out for an hour holding a valid code.
- **E.164 is required, never guessed.** `phone_numbers.normalize_e164` strips only separators humans
  type and accepts a leading `00`; a bare local number is rejected rather than assigned a default
  region, because an ambiguous identity is a login that hands one person's account to another. No
  `phonenumbers` dependency.
- **SMS is platform-scoped and dormant by default.** `PlatformSmsSettings` (singleton, encrypted
  token, `/control/`-only) rather than env vars, matching `PlatformEmailSettings` — no new variable
  through four compose services and both installers. `apps/integrations/sms/` is the provider seam
  (`base.py` protocol, `twilio.py` the one impl, stdlib `urllib`), shaped like the encryption key
  broker so a self-hoster outside Twilio's footprint can add one without touching call sites.
  `get_sms_provider()` returns **None** when unconfigured and `/api/v1/config` **omits
  `phone_login` entirely**, preserving the dormant-payload invariant. `reserve_platform_otp_sms_quota`
  is the one quota that **also applies on self-host** — every text is billed to the operator, so it
  is a cost ceiling, not fair use — and it fails **open**, because the security controls are the
  cooldown and the attempt cap.
- **`accounts.User` is deliberately absent from the PII encryption registry**, which is what makes a
  plaintext unique index and a direct login lookup possible: scoped encryption is per-makerspace and
  `User` is platform-global, so it could never be scoped-encrypted.

**`Makerspace.clean()` NORMALIZES capabilities; the explicit call sites VALIDATE.** `clean()` prunes
features whose module is absent (and already adds core modules back rather than rejecting), because a
row must never be unsaveable: `enabled_features` takes its field default independently of
`enabled_modules`, so a makerspace created with a narrow module list is born holding the default-on
`payments.enabled`/`mobile.push` without their modules — and a strict `clean()` then rejected **every
later save, including ones touching neither field**. The operator-facing strictness lives at the two
direct `validate_capabilities` call sites (`/control/`'s capability matrix, `module_install`), so a
conflict somebody actually expressed is still reported instead of silently cleared, and
`MakerspaceSerializer.validate` prunes **only when the request does not carry `enabled_features`** —
if the caller sent features they expressed the combination; if they did not, it is not their conflict.
This reverses a phase-3 rule; `tests/makerspaces/test_module_install.py` carries the reversal and the
reasoning.

A selected default-on feature such as gallery search can be dormant while a required feature is off.
Module and settings changes retain that selection so enabling the prerequisite activates the default.
The `/control/` matrix completes dependencies for new selections and leaves prerequisites of unchanged
dormant defaults alone. An explicitly unchecked default stays unchecked.

**Account-less identity: `accounts` removes the ECOSYSTEM, never identity (module program phase 9).**
`apps/accounts/member_identity.py` is the one seam every member-facing login surface asks, and it has
two exemptions that are load-bearing:
- **Staff authentication is never gated.** Core RBAC — a deployment that could switch off its own staff
  logins could not be administered (the A7 reasoning). The gate is therefore keyed on the login
  *surface*, not merely on the provider.
- **A configured `oidc:*` provider is never gated.** Those rows are the space's own directory and are
  precisely the identity source an accounts-off install authenticates against; gating them would remove
  the alternative at the moment it removes the default. `is_external_provider` reuses
  `slug_from_provider_key`, so the namespace has one parser.
Reads fail **OPEN** (a broken capability lookup must never lock people out), which is deliberately the
opposite of the access rules — do not "fix" one to match the other. Gated on the member surface only:
phone sign-in (checked on start **and** confirm, so a code issued before the switch cannot still mint a
session), the built-in Google/Apple providers, and self sign-up. `/api/v1/config` emits
`member_accounts` **only when off**, preserving the byte-for-byte payload; that key is discovery, and
`SocialLoginView` enforces member-only provider methods. `social_auth` advertises member
methods; staff/platform use their independent password doors and cannot obtain those provider sessions.
- **`makerspaces/walk_in_services.py` is the substitute, and is gated by NO module.** `membership`
  requires `accounts`, so gating walk-ins by either would remove the substitute and the thing being
  substituted together. It creates a real `User` with an **unusable password** — naming a person, not
  provisioning a login — so every downstream PROTECT FK keeps working. Two rules: a typed number goes
  to free-text `User.phone` and **never `phone_e164`** (a login identity under a partial unique
  constraint, and a counter-typed number proves nothing), and a **known email is refused, never bound**
  — attaching an existing account to a roster is a `MANAGE_MAKERSPACE` decision, and binding would
  silently reactivate a deliberately revoked membership through the one form meant for strangers. The
  endpoint is gated on `ISSUE_DIRECT_LOAN`, because naming the stranger at the counter is the same
  front-desk act as handing them a tool.
- **The unusable password is NOT the boundary — `User.is_walk_in` is** (`accounts/0014`).
  `set_password` replaces an unusable password perfectly happily, so `ForgotPasswordView` finding the
  record by the email staff typed at the counter, and `ResetPasswordConfirmView` setting a password on
  it, is a complete path from person record to real login — past disabled self-registration, into a
  membership somebody else created. The flag is checked on **both** paths (request *and* confirm, so a
  link minted before the record was marked still fails), and both keep their generic response, because
  refusing visibly would disclose which addresses belong to walk-ins. Generalise it: an unusable
  password is a statement about the present, and every path that can *set* a password must know the
  record is not supposed to have one. **That means EVERY path**: `admin_api.services_user_access.
  reset_user_password` hands back a usable temporary password and is refused for a walk-in in the
  **shared service**, because the REST endpoint and the Django admin action both call it and a check
  in one leaves the other open. Migration `accounts/0015` backfills the marker from the **union** of
  the append-only `member.walk_in_created` audit trail and usernames beginning `walkin_`, and revokes
  any password/refresh token already acquired through the hole for both sets. The second signal is
  load-bearing: audit rows are makerspace-scoped and die with a tenant purge, while the username lives
  on the global `User` row and survives untouched. `walk_in_services._available_username()` assigns
  every walk-in the `walkin_<name>_<random>` namespace; self-registration uses `member_<uuid>`, so the
  two cannot collide. A marker that leaves the credential working changes nothing for exactly the
  accounts it exists for. Enforcement lives at credential *creation*, never at login: after these
  guards no application path can give a walk-in a password, so a login check would guard an
  impossible state while blocking a superadmin who deliberately set one in `/control/`. **The
  backfill must also clear what a working session was used to LINK** — `SocialIdentity` (whose
  login path returns on an existing identity match *before* the auto-link guard), `phone_e164` +
  `phone_verified_at` (a login identity resolved by number, which never reads the marker) and
  `DeviceGrant` (its own rotating refresh family, so blacklisting today's tokens is not enough).
  Revoking the password alone leaves three doors open. **And `_explicit_link` refuses a walk-in
  outright** — the migration cannot reach a live *access* token for ~15 minutes, and that window is
  long enough to link a fresh provider and undo the revocation. The guard sits inside
  `_explicit_link` (after its `select_for_update`), because that function is where every explicit
  link in the system is created.
- **AN ACCEPTED RISK IS A CLAIM ABOUT THE CODE AND MUST BE VERIFIED LIKE ONE.** A6 was accepted on
  the assertion that no durable signal identified a walk-in after tenant purge, even though the
  function generating exactly that global-row signal had already been read in the same session.
  Writing the dismissal into a report did not settle it; the next review correctly re-raised it.
- **Phone linking is guarded too** — `services_phone.confirm_link` writes a verified `phone_e164`,
  and a verified number IS a login identity resolved by number. The check sits inside its
  `transaction.atomic()` on a `select_for_update` re-read (the caller's `user` came off a JWT and
  may be stale) and uses the file's **deferred-raise** pattern, because raising inside the block
  rolls back the `failed_attempts` increment and silently disables the attempt cap. `start_link` is
  refused as well: it writes a challenge row and spends real SMS credit.
- **A guard that runs after a challenge or token has been consumed is itself a state-changing path
  and must emit an audit entry.** Phone `_confirm` persists `consumed_at` before the walk-in refusal,
  so that branch records `member.phone_link_refused_walk_in`; returning an error does not make the
  already-committed consumption read-only.
- **THE COMPLETE LIST of guarded credential-writers for a walk-in** — forgot-password,
  reset-password confirm, change-password, member sign-up, `admin_api` staff reset, social auto-link,
  social explicit link, phone `start_link` + `confirm_link`, plus username-collision assertions in
  `seed_demo` / `setup_instance`. The CLI checks protect data integrity rather than access control —
  shell access already overrides the application. **Adding any new way to set or verify a credential
  means adding it here.**
- **Audited and deliberately NOT guarded: phone unlink only.** `views_phone.py` only clears a login
  identity. A guard on that revocation path would make a walk-in's phone identity impossible to
  remove, which is the opposite of the marker's purpose. Change-password now refuses explicitly even
  though `check_password` already failed against an unusable password; member sign-up never finds a
  walk-in row (`account_q`), so its owner gets an account of their own; and the two CLI commands now assert against collisions. The
  social new-user branch creates a fresh account and therefore has no existing walk-in target.
- **The meta-rule, learned across FIVE review rounds on this one seam:** when a marker means "this
  record must never hold a credential", **enumerate every writer of a credential once, as a list,
  and guard them together** — never close paths one at a time as a reviewer points at them. Each of
  the seven above was found in a separate round, all the same mistake. Note that this rule was
  already written here after round 5 and the *next* commit still guarded a single path: writing the
  lesson down did not apply it, so the list above exists instead of the advice alone.
- **A walk-in may carry neither an email nor a phone, and downstream models often require both.**
  `EventRegistration` has two non-blank contact columns, so the members this seam made registrable
  were exactly the ones that could not be registered. Each such surface needs a **caller-supplied
  fallback** (`member.email or email`, `member.phone or phone` — account first, so the fallback can
  never redirect a real member's mail) **and the matching console field**: a fallback the staffer
  cannot type is the same as no fallback. **A conditional console field must key off
  `StructuredApiError.body`, never `.message`** — the message is built from `Object.values(body)`
  alone, so a DRF field error arrives as the bare `"This field cannot be blank."` with the field
  name stripped. Matching the message for `/phone/i` looked right and never once fired, so the
  prompt it gates had been dead since the day it shipped.
- **OIDC has a browser flow** (`accounts/views_oidc_browser.py`): `social/oidc/<slug>/authorize` starts
  an attempt (discovery, `state`, `nonce`, PKCE `S256`) and `social/oidc/callback` exchanges the code;
  the sign-in page renders every enabled `oidc:*` provider. The ID-token endpoint
  `social/oidc/<slug>` remains for native clients. Accounts-off still hides only the built-in consumer
  providers, never a configured OIDC provider.

**Login methods are four independent platform switches (module program phase 10).**
`accounts.PlatformLoginMethods` (`pk=1`, superadmin-only) governs member password / social / phone /
self-registration; staff/platform password doors are independent (V12). Platform-scoped and never a tenant feature, for the reason that keeps social sign-in
off the capability registry: each resolves before a makerspace is selected. All four default **on** and
are additive `AND`s in front of the readiness each method already had, so switching one on can never
make an unconfigured method work. `load()` deliberately does **not** `get_or_create` — this is read on
every unauthenticated login attempt, and a read path that writes is a write per login attempt.
- **The `social` master covers built-ins AND OIDC**. The built-ins additionally require
  `google_enabled`, `apple_enabled` or `github_enabled` AND configured keys; OIDC retains each
  row's `is_enabled`. New provider flags default on so existing deployments are unchanged.
- **MFA and built-in provider choices belong to installation**. `/control/` displays all four
  read-only, with `manage.py set_login_methods` as the recovery/change path. The guided installer
  asks platform MFA before areas, defaults providers to Google on Enter, and transports explicit
  `none` unchanged. With MFA off, it skips the staff-MFA prompt and writes no such feature.
  Provider keys are collected later in the console, never by the installer.
- **`login_methods_validation.validate_login_methods(proposed)` checks the complete state**,
  including credential readiness, all simultaneous provider removals and enabled OIDC providers.
  The admin form, operator command and setup service share it. Social-only users must retain
  a usable enabled credential. Staff/platform are password-only, regardless of the member password
  switch; social identities never count as their alternative credentials. Reads fail open with
  last-known-good switch values; writes fail closed when validation cannot prove member survival.
- **One "way in" answer for every lockout guard (decision 339b).** `credential_inventory.ways_in`
  counts a usable password (switch on, or the person holds a staff role), a linked provider still
  available, a verified phone while phone sign-in is on AND SMS is configured, and a passkey while
  passkeys are on. The switch validator (candidates: people holding a provider, a verified phone or a
  passkey; password-only members stay governed by the password switch alone), provider unlink, phone
  unlink (409 `last_credential`; walk-ins exempt, staff reissue claim codes) and passkey removal
  (403 `last_credential`) all use it. Emailed password reset is not counted.
- **An OIDC provider's slug and issuer are fixed once anyone has linked it**
  (`oidc_provider_guards`, shared by the `/control/` form and the console PATCH): a `sub` is unique
  only per issuer, so re-pointing would sign a stranger at the new server into an existing account.
  Disabling or blanking a linked provider runs the switch validator with that provider removed.
- **Setup applies `SETUP_MFA_ENABLED` and `SETUP_SOCIAL_PROVIDERS` only on first row creation**,
  independently of whether the makerspace already exists. Reruns preserve later operator choices.
  `set_login_methods --mfa on|off --providers google,apple,github,clerk` (empty/`none` = none)
  saves the singleton and its audit event in one transaction. Both setup env names are one-shot
  excluded backup settings, registered in the backend env surface because setup reads them.

`PlatformLoginMethods.mfa_enabled` (default on) is the authenticator switch for **member opt-in only**.
Staff MFA is mandatory (#62; `security.staff_mfa_required` is retired, migration 0119): `mfa_policy.required()`
holds for every non-superadmin with elevated authority whatever the switch says, so while off the switch pauses
member (and enrolled-superadmin) MFA but never staff MFA (`test_off_never_pauses_staff_mfa`,
`test_off_still_pauses_member_mfa`). Superadmins are exempt from the requirement: their MFA is opt-in, an
enrolled one is challenged while the switch is on, and a lost authenticator is recovered on the host. No
credentials are cleared when the switch goes off. Shared policy governs JWTs and
Django control sessions: `bypass` proof is refused after re-enabling; `verified` proof records local
TOTP/recovery verification, `provider` proof skips local TOTP by owner decision for Google, Apple
and configured OIDC, and `none` records an ordinary password session without a factor requirement.
Refresh rotation preserves proof rather than upgrading bypass to verified; credential-version
changes still revoke verified/provider tokens and control sessions. Enrollment, verification and
recovery regeneration refuse while off; disable and password-only invitation acceptance remain available.

**GitHub sign-in delivers member sessions only.** Its browser OAuth flow reuses the
single-use attempt ledger, binds state to origin and a browser-held nonce, uses PKCE
S256, and requires a primary verified email. The platform client secret is encrypted
and write-only; provider access tokens never persist or enter audit metadata. Google,
Apple, GitHub and OIDC all authenticate member accounts only. Provider removal/unlink
checks protect member credentials; none can replace a staff/platform password.
Both settings surfaces refuse clearing a GitHub credential when it would strand a GitHub-only member. Provider-issued GitHub sessions
use the same version-bound MFA provider proof as other social sign-ins.
**Native GitHub is a PKCE code exchange on the device ledger, never a custom URL scheme (decision 358 A).**
`social/github/device/authorize` then `social/github/device` (`accounts/github_native.py`). The app makes the
PKCE pair and sends only the S256 `code_challenge`; the redirect URI is fixed server-side to
`PUBLIC_APP_BASE_URL` + `/app/auth/github/callback` (`mobile_link_contract.NATIVE_GITHUB_CALLBACK_PATH`, claimed
by the primary host's apple-app-site-association; never a custom domain's) and is refused unless https (or a
local http host). If the browser opens it instead of the app, the SPA's `GithubAppCallbackPage` (rendered
before tenant bootstrap) keeps the link in memory only, scrubs the address bar, sets `no-referrer`, offers
"Open the app" (re-opens the same URL) and web sign-in, and is excluded from analytics and replay
(`analyticsExcludedScreens`, `isBearerUrl`, `replayRoutes`). The `state` is a `SocialLoginNonce` (provider `github`, delivery `device`) anchored exactly like
the other native providers (`social_nonces.device_anchor`: the caller's grant, or an unspent attestation challenge
for a first grant), and its digest binds the code challenge, so a wrong `code_verifier` misses the row without
spending it while a replay or another device's state is refused (`consume_social_nonce`, which skips only the
ID-token audience check for GitHub). Switches, the verified-primary-email rule, account linking, the staff MFA
challenge, audits and the grant are the web flow's own (`github_settings`, `github_claims`,
`resolve_social_identity`, `staff_challenge`, `issue_social_session`); the grant's `login_method` is `social`.
**Linking GitHub/OIDC from a signed-in session never signs anyone in.** `social/github/link/authorize`,
`social/oidc/<slug>/link/authorize` and `social/link/callback` (`accounts/social_link_browser.py`)
reuse the attempt ledger, origin-bound redirect, PKCE and code exchange, but the attempt's nonce
digest is bound to `user.pk` + the token's `sid` (`nonce_digest(..., link_binding)`), so the sign-in
callbacks cannot consume a link attempt, the link callback cannot consume a sign-in attempt, and no
other session can finish it. The link is `resolve_social_identity(explicit_user=...)`: identity owned
elsewhere → 409 `identity_conflict`, second subject → 409 `provider_already_linked`. Staff/platform
accounts, device grants and sessionless tokens are refused before any attempt exists.

**Public profile (decision 549, supersedes the historical publication rules below).** Every live personal account
with a handle has an always-on `/@<handle>` card and `GET /api/v1/public/profiles/<handle>/`; no owner publication
switch or consent toggle exists in the API or UI. The allow-listed payload is display name, avatar, bio, chosen
public projects and active public-space memberships (space name/slug, role title and local membership start date).
Private, hidden, archived, paused and revoked spaces/memberships are omitted, even for the owner. Minors and
restricted/suspended accounts return **only display name and avatar**, with no bio, projects or memberships.
No contact details, internal row ids, loans, payments, evidence or audit data is projected. Unknown handles return
404 `not_found`; public rate limits, Host/Origin fences and `no-store` apply. Legacy visibility/consent columns and
profile content are retained without a migration. Other authenticated profile surfaces and embedded identity
references keep their existing narrower permissions; this public card grants no tenant authority.

**The member profile is ONE global account-level `AccountProfile` (decisions 302-305), deliberately NOT PII-encrypted.**
It is a `OneToOne` to `accounts.User` (`apps/makerspaces/models_account_profile.py`), addressed by the account's public
handle like a username. The old per-membership `MemberProfile` / `MemberProject` / `ProfileTimelineEntry` rows stay in
place and READ-ONLY for one more release (nothing is deleted in this release); migration `0153` merged them.
- **Why it is still not encrypted.** Scoped PII encryption is per makerspace and `User` is platform-global, which is
  why `accounts.User` is outside the PII registry: a field on the user can be scoped to nothing. Every column is content
  the member typed in order to have it shown, and email/phone stay on `User`. `ScopedPiiModelMixin` is omitted on
  purpose (`separability.E001` only fires for models that take it).
- **Open by default, in two separate layers.** `is_visible` and every section toggle (`SECTION_TOGGLES`) default True:
  any signed-in user, in any space, reads the profile with no consent. The open web (logged out, search, share cards)
  is the separate `public_visible` + `public_consented_at`, default OFF, and false-to-true needs a fresh
  `publication_consent=true`. Never shown whatever the toggles say: attendance at private / invite-only / unlisted
  events, unpublished or withdrawn results, anything from a space where the person is not an ACTIVE member, spaces
  the superadmin hid or archived, and **any** part of a restricted/suspended/inactive account (its whole profile is
  hidden). Hidden, missing and unreadable are ONE 404.
- **Minors are never platform-wide (336a, SECURITY-REVIEW H4).** Anyone an uncleared `MinorProfile` in any space
  still marks as under age (`account_profile_minors`, which deliberately ignores the space's minors switch) is
  readable only by themselves and by people who share an ACTIVE space with them; the open web additionally needs a
  CURRENT guardian consent in every space that recorded them (`_apply_open_web` refuses the switch without it, and
  `can_read` re-checks it on every logged-out read). Minors are never on the sitemap, never get a share card and are
  never named as a voucher.
- **What a reader sees depends on who they are (336b, M13).** The owner sees everything. A signed-in reader who
  shares an active space with the person also sees role titles and vouches; everyone else (other members of the
  platform and the open web) sees spaces only when the space is public (public site on and the `membership` module
  on) or shared, never role titles, never vouches, and organisations only with `public_profile_enabled`. The
  member-directory detail (`profile_directory.visible_profile`) is built from that member-audience payload and only
  re-shaped into the legacy response: no owner state, every section switch and the per-project flag apply (H1).
- **Existing profiles (303d).** The merge treats a profile as explicitly hidden only when a `member.profile_updated`
  audit row with `visibility_changed` true shows a hidden latest value; everyone else becomes open and gets one
  translated notice (`profile_opened`, sent by `notifications_profile_open` from the hourly membership sweep).
  `sections_changed` is now recorded on every write, so the rule stays decidable. Every profile row created later
  (sign-up, backfill, lazy read) is queued for the same notice (H5). The merge never widens a publication (H2,
  335c): when any legacy row was visible, content comes ONLY from the visible rows; every legacy consent (attended
  events, activity graph, projects, certifications, the activity families) carries over only as a "yes" from a
  contributing row; and the open web stays on only when EVERY contributing row had consented, otherwise it is off
  and `public_reconfirm_pending` asks the member once (the notice and a profile-settings banner) to confirm again.
  An account merge likewise keeps the STRICTER value of every switch.
- **Handle (decisions 305c, 308).** One `PublicHandle` per account resolving through `user` (its legacy `profile`
  pointer is optional and `SET_NULL`, so a legacy purge never deletes the account's handle). **Everyone needs one.**
  Email sign-up only grammar-checks the chosen handle and stores it on the verification challenge; it is CLAIMED when
  the email is confirmed (`claim_requested_handle`, the best suggestion if it was taken meanwhile), because claiming
  at sign-up made "taken" mean "this address is new" (M14). Social and walk-in upgrade claim at creation. Login and
  public handle stay separable (336d, M15): a username that signs in with a password (`username_is_login`) is never
  suggested or claimed automatically -- such accounts choose at the gate -- while passwordless accounts keep the
  username-first default; anyone may still CHOOSE their username. Every account without a handle hits the typed
  `handle_required` gate (`handle_gate.assert_handle_chosen`, 403, in `SpaceWorksJWTAuthentication` only, so HMAC
  clients and kiosk/station tokens are structurally unaffected). The gate never blocks verification, sign-out,
  password/MFA/passkey/re-auth or account deletion (`ALLOWED_URL_NAMES`), and never applies during the person's own
  30-day release wait, during which they may take their own released name back (M16). Suggestion order: username
  (unless it is a login, never a `member_<hex>` placeholder), display-name slug, slug plus digits; never a reserved or
  taken name. `GET /handles/check` answers only available / taken / invalid -- a reserved word answers "taken" (336d).
  Reserved names include brand and operational words besides routes (L-P1). An abandoned sign-up frees its handle,
  and a purged account's handle is retired into the ordinary 30-day reservation, never freed at once (L-P2).
  Rename/redirect rules are unchanged; an automatic claim leaves one free change.
- **Stored references keep a legacy identity token (decision 305).** Page team members, event website revisions,
  event photo selections and certificate print sources name a `MemberProfile` row, and published revisions are
  immutable, so they are NOT re-pointed. The row is only a token for "this person in this space"
  (`account_profile.ensure_legacy_pointers`, created with the profile and on demand): visibility is ALWAYS the
  account profile's (`public_profile_access.profile_is_public` / `account_is_open_web`: visible + open-web consent +
  listable + a handle, plus an active servable membership), and the photo is the account avatar mirrored onto the
  token (`mirror_avatar`, which also moves `updated_at`, the photo-source revision). Handles, crew listings and
  API-client targets resolve through the USER, never through `PublicHandle.profile`.
- **Aggregation (304c).** Spaces/organizations, attended events and verified achievements are computed live across
  the person's spaces (`account_profile_spaces`, `account_profile_activity`, `profile_achievements`); published
  results from any space follow the latest publication pointer; attendance, roles and speaking only from
  `listed_space_ids(user)` and only for public, listed, live events. Derived organization membership (293) is
  display-only here.
- **Account-level data, never tenant data.** The four models are in `data_export.OMITTED_MODELS` and are NOT in
  `PROJECTED_MODEL_LABELS`: no space export or tenant dump carries them (a space only ever sees the directory
  projection: name, headline, avatar, from `profile_directory`). `AccountProfile.user` is an excluded user edge and
  a `UNIQUE_RESOLVE` merge row; `account_profile_account_merge` combines two profiles before the registry walk;
  `account_profile_purge` deletes the rows and images with the account. The person's OWN subject-access export
  still carries them, as an `account_profile/` section built from the requester alone
  (`data_export.subject_account_profile`, M17, 336f).
- **Images (`member` and `account` public-image kinds).** Keys are minted `member/<space_id>/...` (home space or legacy
  path space, which is charged); an account with NO active membership mints `account/<user_id>/...` instead, which is
  charged to no space, never collected by a space purge or `recompute_storage`, only attachable by that user, skipped
  by the per-space purge journal (`account_purge_scrub._profiles`) and deleted by `account_profile_purge` [auto, 243]; `public_image_key_in_use` knows the account holders (`account_profile_id` /
  `account_project_id`); migrated keys are SHARED with the legacy rows, so the membership purge collectors
  (`module_purge_collectors_membership`, `storage_key_collectors`) drop any key an account row still holds
  (`account_profile_purge.without_account_held`). The two image fields are `COORDINATION_ONLY` object rules.
- **The old per-space routes are deprecated aliases** (`profile_legacy_aliases`): same implementation, old guard
  (active membership + `membership` module), old response shape from `profile_services.read_profile`. The
  activity graph and GitHub calendar are account-level now (`profile_activity_public`, `profile_github`): sources run
  once per listed space through `SpaceScope`; the speaking/machine/booking/loan families stay opt-in (default off).
- **Link URLs are https only** (a stored `javascript:` URL is stored XSS); every member-writable list is capped
  (timeline 100, achievements 30, projects 20, links 10, skills 30).
- **GitHub is never fetched on a read path.** `refresh_github_contributions` (command + Celery) does it; a failure
  keeps the last known count and still stamps `github_synced_at`; the write-back is filtered on the handle that was
  FETCHED. Unset `GITHUB_API_TOKEN` = dormant. (Still on the legacy row this release.)
- **Profile writes are audited WITHOUT their content** (see the audit paragraph below): fields touched, visibility
  transition, `sections_changed`, project counts, never the bio, entries or an object key.

**Staff event registration is the SAME service, with exactly one relaxation (phase 13).**
`services_registration.register(..., staff_registration=True)` relaxes only the `is_public` check —
that flag means "listed in the public catalogue", and a staffer at the door is not the public, so
without it a members-only event could not be registered for by anyone. Published, not-ended, capacity,
waitlisting, duplicates, the custom form, the write fence and the charge are all unchanged, because the
state machine has one home. The endpoint takes a `member_id` (an account ID): members-only events require a host membership;
account/invite audiences also admit an account without one, but only a person this event can already see
(`events/person_admission.py`, aud-security P2-F1): current members and staff of the host space, and people who
joined the event themselves. An organization audience also admits its eligible accounts, whose own email and phone
are never copied for staff (`account_contact=False`: staff type the contact that person gave). The same helper
decides who may be crew-added (`crew_account`) or proposed for a contributor role (`proposable_account`, which adds
accepted co-hosts, since that person must accept). Every other account id answers the same 404 as a missing one. A
person with no account is given a walk-in record first, so there is one identity path instead of the events surface minting
half-identified attendees. `phone` is a **fallback used only when the account has none** (`member.phone
or phone`) — `EventRegistration.phone` is non-blank, so an account without a number was previously a
dead end; the public path passes none and is unchanged. The picker hangs off the EVENT
(`EventEligibleMemberListView`), inheriting `_manageable_event` rather than inventing a second answer to
"who may see this makerspace's members", and excludes the already-registered.

**A login-method switch is enforced on `/control/` too — but only while another way in exists.**
`password_enabled` lives in `LoginView` (the JWT API) *and* in `AdminSuperuserOnlyMiddleware`, which
refuses a POST to `admin:login` **before the form authenticates**, so no session is minted. Enforcing
only the API left a password door on the one surface that can turn the switch back on. Existing
sessions are deliberately not revoked: a login-method switch is a policy change, not a revocation.
- **The middleware check ALSO requires `settings.PLATFORM_ADMIN_SSO`, and that is load-bearing.**
  Social sign-in mints **JWTs for the React console and never a Django session**, so there is no
  password-free route into `/control/` today — enforcing unconditionally sealed the only page that
  can undo the switch, the moment the last admin session expired, with no application-level recovery.
  The flag is declared in settings (default False) rather than read with a `getattr` default so it is
  findable and an operator building such a route has somewhere to flip. **Do not "tighten" this back
  to unconditional without first shipping the alternative route** — the accepted consequence (a
  superadmin can still sign into `/control/` with a password) is written up as A5 in
  `docs/module-program-security-report.md`, and the enforcement path is already tested.
- **The rule this came from: a fix to an auth path needs its own "what is now unreachable?" check**,
  not just "is the hole closed?". The original fix was correct about the hole and created a permanent
  lockout that only the next review pass caught.

**Member profile writes are audited WITHOUT their content.** `member.profile_updated` /
`member.profile_image_updated` / `member.profile_image_cleared` record the fields touched, the
visibility transition and the project counts — never the bio, the education entries or the object
key. The audit log is append-only, so anything written there is permanently undeletable member PII,
and an object key logged there outlives the image and every row that could name it.

**Public handles are separate publication consent (2026-10-17).** One `PublicHandle` per account
names the account (and, on legacy rows, one membership profile). Normalize lowercase; use 3–30 ASCII letters/digits/dots/underscores/
hyphens, beginning and ending alphanumeric. Reserved top-level segments include `now`; keep
`public_profile_reserved` and crawler exclusions aligned with the route inventory. Namespace writes
lock the account and names; DB constraints enforce case-insensitive uniqueness and grammar.

- Rename/repoint only after 30 days. Retired names remain reserved for 30 days; release also prevents
  another claim during that window and clears publication consent. A retired URL redirects only to
  a currently eligible public claim; otherwise every public surface gives the same 404.
- (Superseded by decisions 303-305: `is_visible` now defaults ON and is the signed-in visibility switch of the global
  `AccountProfile`; the activity-graph/events/speaking/projects/machine/booking/loan consents below describe the
  legacy per-space graph only.) `public_visible` plus `public_consented_at` is the
  independent public opt-in; false→true requires fresh `publication_consent=true`. Public visibility,
  graph, events, speaking, projects, machine activity, bookings and loans all default off. Existing
  directory consent grants none of them. Account/membership standing, Membership module, tenant
  servability and both request Host and Origin/Referer constrain every public read and share card.
- Activity is counts-only, at most 120 inclusive days in the selected makerspace's timezone. The
  graph master, family consent and domain module must all pass before a source runs. Deduplicate
  each source's record/day milestones; loan/booking identities are model-qualified. Exclude a direct
  loan's backing request to avoid counting
  it twice. No titles, links, source IDs, remarks or exact timestamps enter graph responses.
- Event history has one row per event and badge priority **SPOKE > HOSTED > ATTENDED**. Hosting
  needs creator/organizer authority or a live edit/publish grant, not a speaker-only grant; remote
  hosting needs durable registration provenance through the selected space. Public speaking uses
  `speaker_history.contributions_for` plus public/published/past-session predicates. Attendance and
  hosting use `show_events`; speaking uses independent `show_speaking`. Current state is re-read.
- `GET /api/v1/public/profiles/<handle>/github` returns `{source:"github",days:[{date,count}]}`,
  separately from SpaceWorks families. Reads only cache after live public/graph consent checks.
  The existing daily GitHub task refreshes with `GITHUB_API_TOKEN`; no token, cache miss/expiry or
  failure yields empty days. Keys include handle/profile timestamps, username and generation so
  raced workers cannot republish an old calendar. TTL 25 h, refresh due 23 h, failure backoff 1 h.
  The older scalar contribution total retains its separate last-known-value behaviour.
- `/<handle>` is the last named React route before `*` in both route tables. `/share/profiles/<handle>/`
  serves live-gated OG/Twitter cards and public sitemap entries use the same predicate. Bundled nginx
  and Caddy rewrite recognized crawlers on grammar-matching, nonreserved single segments to that share
  route; ordinary navigation goes to the SPA. No crawler exception may bypass consent/tenant gates.
  The main public read optionally authenticates JWTs and returns `viewer_is_owner` from the live
  account/handle owner match (false for anonymous/other viewers), with no-store. Member profile
  reads/writes expose `verified` from this selected membership's `verified_at`, never another space's
  proof. Mutations still resolve the authenticated membership. Portable import resets public/family consent.

**Notification channels are modules, one key each (phase 20).** `email`, `telegram`, `slack`,
`mattermost` and `discord` each own a module key, so a space living in Discord ships no Slack
surface. Each is an additive **AND** in front of the credential check that already existed:
enabling a key cannot make an unconfigured channel send, and disabling it stops delivery while the
**stored webhook survives**, so re-enabling needs no re-entry.
- **`dispatch_channels.channel_module_blocks` is checked in TWO places**, mirroring the email gate:
  `dispatch_channel` (new alerts) and `_deliver_notification` (a PENDING row can sit in Celery
  across an uninstall, and a retry re-enters there). A blocked message becomes a terminal
  `NotificationDeliveryStatus.SKIPPED` — recorded, not dropped — and `notify._run_guarded` counts
  SKIPPED as **neither** delivered nor failed, because `bool(delivered_counts)` must not read a
  suppressed channel as a reminder that went out. It fails **open** on a lookup error: a broken
  capability check must not silently mute a space's alerts.
- **The direct one-room send fails CLOSED** (`dispatch_destination.deliver_text_to_destination`, the
  scheduled-report leg). It calls `channel_module_blocks(..., strict=True)`, which raises
  `ChannelModuleUnavailable` on a lookup error instead of answering False; that leg has no outbox row
  to retry from, so an unknown module state returns `channel_module_unavailable` before the quota is
  reserved and nothing is sent. Every other caller keeps the default fail-open behaviour.
- **`makerspaces/0056` backfills `slack`+`mattermost` UNCONDITIONALLY onto existing rows** — the
  `0050` email precedent. Both were previously governed by webhook presence alone, so the opt-in
  default would have muted every upgrading space silently. Unconditional (not "only spaces that
  already hold a webhook") because granting the key restores the old rule *including* for a space
  that configures Slack for the first time next month. `discord` is **not** backfilled: it is new,
  so opt-in is correct for it.
- **The notification matrix OMITS a channel whose module is uninstalled** rather than rendering it
  disabled (`views_notification_rules._response_data` filters both `channels` and `preferences`).
  A tickable column would accept the tick, store the preference, and then SKIP every send — the
  same reasoning as pruning a tombstoned sidebar entry instead of permission-hiding it. **The write
  paths agree** (2026-10-09): the matrix PATCH refuses to switch such a channel ON (400; OFF stays
  allowed), and a `ReportSchedule` refuses a destination on an uninstalled channel and a report
  whose source module is off — the same 400s the destination API and the manual export give.
- **Discord is not Slack-shaped.** `webhooks.py` maps channel → body key because Discord names the
  field `content` and ignores `text` (400, nothing delivered), and trims to its hard 2000-character
  limit, which rejects rather than clips. `native_push` has **no** module key — it is governed by
  the standalone `mobile.push` feature.
- **Chat credentials are per-makerspace by nature, identity credentials are platform-wide.** The
  tenant owns the destination channel and pays for it; identity resolves before a tenant exists.
  Do not re-propose per-makerspace auth credentials — that was considered and cancelled.

**Notifications v2 — recipients, rooms, templates, scoping (phase 21).** The Phase-1a personal
contract in `docs/notification-contract.md` complements the existing tenant matrix and room delivery.
Personal delivery uses explicit-recipient transactional envelopes,
proven integration-generation-bound endpoints, multi-select preferences and live source authority.
Never infer a personal destination from an email/name, route requester/campaign bodies to a room,
or treat the new personal preference as the existing tenant matrix. Authentication mailbox proofs
stay synchronous/redacted email; the five mandatory-mail module exemptions, separate
closed-with-issue opt-out exception and bounce/complaint suppression remain independent.

**Notice copy is gettext, built for the recipient.** Every user-visible notice string uses gettext with named placeholders, and a body passed to `emit()` or a `fanout` helper may be a zero-argument builder that runs under `config.locale_resolution.override_for(user, makerspace)` (explicit user, makerspace default, system). `notification_delivery.send` also runs in `notification_locale.recipient_locale`. `tests/open_items_0120/test_notifications_followup_0120.py` scans every module importing `emit`, `fanout` or `NotificationSource`. Publishing guardian terms asks guardians again once per version (`notifications_guardian.notify_terms_changed`, gated on `membership.minors`); `guardian_consent_requested` has a space-name-only SMS/WhatsApp projection, `hours_bank_low` and `attendance_replied` have none.

**Personal delivery (2026-10-17).** Domain transactions reserve explicit-recipient
`NotificationEnvelope` intents; outbox enqueue waits for commit and a sweeper recovers broker loss.
`NotificationSource` predicates reload ownership/resource state before delivery. Scoped bodies and
endpoints are encrypted; an envelope snapshots installation identity/generation, so reconnecting
cannot acquire an old private message. Acceptance is not delivery; retries/callbacks use bounded,
monotonic delivery states. `notification-contract.md` owns the HTTP/provider details and current
integration gaps; `notification-coverage.md` distinguishes converted producers from legacy paths.

**Document email recovery (2026-11-14, decisions 508/510/515).** Explicit same-key re-emission
may recover a missing billing-document email after its switch returns, including when another
channel already succeeded; enabling the switch alone sends nothing. The reserved-then-disabled
email leg is an accepted, documented 1.0.0 limitation, model change next release: it stays skipped
on re-emission, nothing is sent and no replacement delivery or EmailLog is created. Historical
skips are never rewritten or deleted. The next release must introduce persistent attempt identity
with a model/migration change addressing both envelope/channel uniqueness constraints, correlate
workers and callbacks to that attempt, and retain the original history. Other notification
families keep their existing deduplication rules.

**Machine-service owner self-notices (decisions 44/45, 2026-10-18).** `next`, `started`,
`completed` and `cancelled` go to the request OWNER only and are authorized by the owner's current
ownership + live standing + an immutable marker, never by the initiating staff/member/device
(documented exception in `notification-contract.md`). `started`/`completed`/`cancelled` mark the
request's own row (`*_notice_at`, queryset update, no `updated_at` bump) in the milestone
transaction; `next` never locks or writes another member's row — its once-only marker is the stable
envelope key `machines.service:<id>:next:requester:<owner>`, reserved under the scope lock by
`service_queue_notices.reevaluate_head`. The envelope insert is fail-closed; template rendering
happens at delivery with the default copy as fallback, so a bad tenant template can never roll back
a completion or cancellation. Never re-reserve a suppressed milestone; reads never emit.

- Space Manager identity owns `ChannelConfiguration`: enabled/room/personal switches, write-only
  encrypted credentials, quotas, provider and identity. Credential/provider/identity PATCH advances
  generation; unrelated switch changes must not resend those fields. Module removal also invalidates
  endpoints/generation. Personal choices are multi-select by category, constrained by the tenant
  matrix, modules, available channels, verified endpoints and live consent. Manager defaults prefer
  verified Telegram, otherwise email; other accounts default email/in-app. Email fallback needs both
  tenant and recipient permission and retains suppression/module rules. Security mail stays email-only.
- Telegram proves a private `/start`; Slack workspace OIDC, Mattermost configured-server OAuth and
  Discord identify OAuth prove provider identities. The authenticated challenge verify endpoint
  binds signed state to both the signed-in account and URL challenge before provider I/O, then
  locks/consumes once. The frontend returns with code and state, resolves the challenge through
  authenticated endpoints GET with `oauth_state`, then posts to that verify route; anonymous
  personal completion is gone. Member JWTs full-match exactly the six
  frozen personal route shapes, never a broad integrations prefix; channel settings/tests/installations
  retain staff authority. No typed destination ID establishes identity.
- WhatsApp is a personal channel (`twilio|meta`), without rooms, behind the independent
  default-off `whatsapp` module. Signed
  matching inbound codes prove consent; SMS login proof is unrelated. STOP revokes, authenticated
  inbound opens the 24 h service window; outside it an approved event/audience/locale template is
  required. Both providers use `notification_opt_in` (code variable) / `notification_test` (no
  variables), member/en. Both are registered/mounted and share `in_session_window` across provider,
  resolver and delivery; exactly 24 h and future timestamps refuse free text. The combined registry
  includes `whatsapp`, resolving the former missing-module readiness blocker. Existing operational
  T installations require explicit per-tenant conversion preserving enabled state and opt-outs;
  new installations and platform senders remain default off.
  Neither provider promises exactly-once upstream send.
- Provider settings are deployment-wide: `TELEGRAM_WEBHOOK_SECRET` is environment-backed.
  OAuth reads `NOTIFICATION_SLACK_REDIRECT_URI`, `NOTIFICATION_MATTERMOST_REDIRECT_URI` and
  `NOTIFICATION_DISCORD_REDIRECT_URI` from Django settings: HTTPS frontend notification-settings
  URL used exactly as registered, including any fixed query. Dynamic placeholders and appended
  challenge IDs are forbidden; signed state carries the challenge. Blank refuses.
  Mattermost private hosts default refused unless
  `NOTIFICATION_MATTERMOST_ALLOW_PRIVATE_HOSTS is True`; Meta defaults
  `WHATSAPP_META_GRAPH_VERSION` to `v25.0`. All five are environment-backed in `config/settings_delivery.py`
  and forwarded through deployment manifests; backup treats them as nonblocking value comparisons.
  Authorization and token exchange use identical redirects. Slack installation uses PKCE and its
  callback requires an authenticated matching actor; personal completion uses only challenge verify.
- Hardware, machine, watch, certification, membership, ledger, API-access, device and operations
  adapters reserve personal source-backed intents. Equipment rooms re-check their source/scope
  before delivery. Maintenance/procurement barrels delegate to machine adapters; member broadcasts
  reserve per-account intents inside the audited transaction. Stocktake/first-email-failure legacy
  inbox mirrors share source intent and UUID/get-or-create identity with personal delivery. Catalog
  strings include the landed membership/document/problem-report/API/report/failure/stocktake events.
- Legacy email recipients retain narrow compatibility. `bookings.owner_mailbox` preserves an
  unverified owner's same booking contact address for lifecycle/reminders, rechecking ownership,
  decrypted address equality, revision and all live delivery gates. Its reserved email leg prevents
  parallel envelope mail; skipped legs release recoverable delivery. Operational unverified staff
  email requires the `legacy_staff_email_allowed` source whitelist plus active tenant membership/RBAC
  and current recipient scope; never campaigns or requester/member audiences. Hardware's separate
  same-owner verified-contact mail remains; equipment policy/render hooks now participate in
  the shared resolver/mail transport. Source-specific module overrides map machines.service to
  machine_service, operations.stocktake to stocktake, inventory.watch to request_workflow and
  core inventory.threshold to no optional module.

The original v2 additions below remain additive and dormant until configured. Their default selection
fails **OPEN** to the action-based default — a broken selection, scope, module or template lookup must
never mute a makerspace. Deliberately the opposite of the *access* rules, which fail closed.
- **`integrations/recipients.py` — per-event recipient selection, where NO ROWS MEANS TODAY'S BEHAVIOUR,
  not "nobody"** (`DEFAULT_CHANNEL_STATE` has bookings email+telegram ON, so default-nobody would have
  silently stopped booking mail that flows in production). Rows become authoritative only once one exists
  for a (feature, event); deleting them all restores the action-based default. Only
  `events`/`bookings`/`maintenance`/`members` are selectable — **`hardware_requests` and `printing` keep
  `EmailNotificationMute` untouched**, being the alerts a space cannot afford to lose to a wrong backfill.
  Kinds: `role` (a real FK, so a rename keeps its rules and a delete removes them), `requester` (a **flag
  the caller reads**, never an address this layer emits), `members`, `user`. **A named `user` must hold a
  membership of that makerspace**, enforced at the picker AND re-checked at send time — bodies carry
  requester names, machine detail and booking info, so an arbitrary platform account is a hand-operated
  cross-tenant leak. A member's `receives_notifications` opt-out **always wins**, filtered in the query so
  no branch can forget it. The module gate lives inside `selection_rows`, not in front of the resolver, so
  stale rows for an uninstalled module fall back rather than mute. Native push is filtered by the same
  selection, which is why `dispatch_channel` stores the scope on the log — push resolves recipients at
  DELIVERY time and would otherwise match nothing.
- **Canonical native push belongs to an envelope delivery.** A `NotificationDelivery(native_push)`
  owns `MemberPushDelivery` children unique per `(envelope_delivery, push_device)`. The optional
  `inbox_row` link uses SET_NULL; inbox insertion never triggers a push, and inbox/module removal
  cannot erase delivery history. Member/requester accounts with a current proved source tie need
  no membership or inbox installation in recipient policy. Native selection and new device
  registration still require active local membership. Staff use separate fixed-tenant grants. Platform
  grants are forbidden. Disabling the inbox module is supported; tombstoning the entire notifications
  app removes its registered push adapter and is a different deployment operation.
  Delivery rechecks current source/revision, account kind/generation, tenant, recipient selection,
  module/matrix including `mobile.push`, intersected personal preferences, approved registration,
  grant and current device identity before provider I/O.
  Claims use atomic UUID lease tokens. Explicit transport rejections may retry within the parent's
  four attempts; unknown outcomes and expired leases are held without email fallback or blind resend.
  A proved completion from the original fenced worker may settle only its own held attempt;
  token rotation cannot invalidate a replacement destination. The five-minute sweep re-enters the
  envelope dispatcher and respects parent backoff/history. Account cleanup cancels outstanding
  children, clears leases and redacts original mappings before clearing envelope ownership metadata.
  Inbox-only purge retains push history.
  Migrations notifications `0008` expand, `0009` map every old push row to an inert historical
  parent while preserving exact original snapshots, and `0010` verify mappings then enforce
  parent/device uniqueness. Untouched pending rows are canceled, attempted pending/sending/expired
  work is held, and terminal history stays inert; conversion never sends. Sending activation and
  destructive retirement remain separate operator checkpoints after replay and reconciliation.
- **Native push payload v3** (release 2, L19, #116) keeps every v2 key with its v2 meaning --
  string data `event_id`, `makerspace_id`, `feature`, `event`, optional `inbox_row_id` and an
  allowlisted local `link` -- with `v=3`, and only ADDS `channel` (always) and `category`
  (optional). A v2 app that ignores unknown keys must keep working: never rename, retype or drop a
  v2 key, never set FCM `click_action` (a v2 app without the intent filter would open nothing on
  tap), and keep the FCM `notification` block. Canonical event identity is
  `uuid5(NAMESPACE_URL, envelope.dedup_key)`. Content is rendered for the personal recipient,
  never copied from a room body. Titles are the personal notice's subject (staff room alerts keep
  the space name), at most 40 characters; bodies at most 120, cut at a word boundary. APNs
  `thread-id` is the makerspace id (`<id>.events` for the events subthread).
- **Push actions are never decisions (#116, #128 C-27).** `integrations/push_categories.py` owns
  the action sets: `open`, `mark_seen` (the person's own `POST .../inbox/{ms}/{id}/read`) and
  `snooze` (`.../snooze`, only while `notifications.inbox_snooze` is on). No push action may
  approve, reject, pay, refund, issue, return or hand over anything, and money and evidence
  events carry no `category` at all: every `payments` event, the declared loan/membership
  charge events, and the handover events whose records carry evidence. Only catalogued events
  are actionable, and an uncatalogued or money/evidence-sounding event name fails closed. Adding
  a notification event therefore needs no registry change unless it is money or evidence, which
  must be declared there. `mobile.watch_actions` (default on) only decides whether `category` is
  sent; it declares no `requires_features` so switching `mobile.push` off never fails validation. Local links
  must pass both the inbox sanitizer and native link contract. Retained legacy staff matrix legs
  keep their existing stable event/log identifiers and are deliberately pre-skipped in matching
  envelopes. Apps deduplicate and refetch source APIs on tap/foreground. Unsupported links fall
  back to inbox when available, otherwise the selected makerspace home.
- **`NotificationDestination` — one row per room, and `[None]` means the legacy column.**
  `destinations.resolve_destinations` returns rows **or the single sentinel `None`**, which every sender
  already handles. No rows for a channel ⇒ `[None]` ⇒ byte-for-byte the old behaviour, which is what makes
  migration `0021` (one space-wide destination per configured webhook **and per Telegram chat id**) safe;
  the `Makerspace.*_webhook_url` columns stay readable for a release. The query is deliberately **not**
  filtered on `is_active` — that would make a deactivated sole room read as "no rooms" and fall back to the
  credential underneath. **No scope links ⇒ space-wide**, the OPPOSITE default to membership machine-type scope (an
  unscoped *role* must reach nothing; an unscoped *room* is not a permission); an alert naming no subject
  reaches no *scoped* room. Credentials are typed per channel with a check constraint, never one overloaded
  column. One log row per destination (D13), quota charged per room, and `destination_label` is snapshotted
  so a queued row whose room was deleted goes terminal instead of falling through to the space-wide webhook.
- **Telegram has one sender identity across a tenant's rooms.** Destinations carry no bot token.
  `telegram.resolve_bot_token` selects the contract `ChannelConfiguration` token first, then the
  makerspace/deployment fallback. Personal delivery requires the explicit contract token and current
  integration generation. No accept/reject callback or keyboard is permitted. Secret-authenticated
  private `/start` proofs are the sole accepted inbound action; see the Telegram rule below.
  `notification_enums.MAX_MESSAGE_LENGTH` owns room limits (Telegram 4096, Slack 40000,
  Mattermost 16383, Discord 2000); oversized room text is trimmed before transport.
- **Templates extend `email_templates_registry`, never a second engine.** Four FabLab streams
  (`events`/`bookings`/`maintenance`/**`membership`**) × both audiences × 20 events = 40 entries with
  declared `fields`, `sample_context` and defaults reproducing what each adapter sent inline. The `members`
  feature maps to the **`membership`** stream — the one pair where feature key and stream name differ,
  because existing `EmailLog` rows carry `membership`. `ChatTemplate` is **one body per (makerspace,
  feature, event) shared by all four chat channels** (per-channel bodies quadruple the editing surface),
  falling back to `LifecyclePayload.text` when absent, inactive, unknown, empty or broken. **Chat is a
  STAFF surface, enforced in code**: `render_chat_text` raises on a requester audience and resolves only
  STAFF entries — a webhook is a room, so "your booking is confirmed" would expose that member's name to
  everyone with channel access. Retained legacy staff matrix push takes `payload.text`; canonical personal push
  takes the source-rendered recipient body independently of inbox creation.
- **Recipient object scoping composes as `object_scope AND (rule_scope OR all)` — narrowing only — for
  EVERY recipient kind (owner decision #75c, audit NM-71).** Rule links reuse the destination shape
  (`no links ⇒ everything`). For `kind=role` the floor is the role's machine reach
  (`machines/role_scope` via the batch `manage_scopes_for_memberships`, never a parallel resolver). People
  selected as `user` or `members` get `integrations/recipients_object_scope.person_object_filter`: a person
  receives an alert naming a machine or machine type only if they could see it in the console — role reach
  (EXEMPT or a linked type), a direct grant of the type's `managing_action`, or an operator row on that
  machine (for a type-only alert, on a machine of that type). A plain member therefore no longer receives a
  machine-scoped alert through a members-wide or named selection; that is the decision, not a regression.
  Alerts naming no machine/type (categories, events, payments) are unaffected. **Chat rooms** have no
  principal, so their object scope is their own destination links: a scoped room receives only subjects
  it names and nothing without a subject, and an unscoped room stays the space's general channel (D11).
  Personal owner deliveries (the requester/booker/registrant the alert is about) are the object's owner and
  are not filtered. A booking alert is ROOM-scoped (its scope is the room's machine type,
  `bookings/notifications.scope_for`), so for people the floor also admits whoever can see the room:
  `MANAGE_BOOKINGS` holders and live staff-grant holders on a room of that type. For booking alerts the
  `kind=role` rows follow that same people rule (#91); every other role keeps its machine-reach floor.
- **Staff API + console are mandatory, not optional** — `/control/` is not proxied on the public frontend
  port, so without `notification-recipient-rules` and `notification-destinations` a space manager could not
  configure any of this. Saves **replace** rather than merge (a merge makes unticking impossible), an
  unknown/foreign scope id is a **400, never a silent drop**, a room's channel cannot be changed after
  creation, and the credential is **write-only** (blank on update keeps the stored value).
  `admin_api/notification_scope.py` is the one scope writer shared by both surfaces. Email-template
  `STREAM_ACTIONS` gained the four streams (membership is `MANAGE_MAKERSPACE`-only: it carries applicant
  identity) plus a module gate.
- **G4/G5 fallout:** `integrations/health.py` gained a `chat_destinations` section reporting every room
  (configured / last delivery / last error, never the credential) plus the channels still on the legacy
  path. And `module_purge_plans` gained one plan per chat channel key: a destination holds an encrypted
  secret, so uninstall-then-purge of `discord` must destroy it. Delivery history survives (`SET_NULL` +
  label).

**Presence self check-in fails closed on geofence (2026-10-17).** `presence.geofence.require_inside`
requires an enabled, configured geofence and finite in-range browser coordinates; accuracy above
50 m refuses, and accuracy never widens the radius. Missing/denied location, an outside reading or
an unavailable geofence returns a typed refusal with staff guidance. **GPS remains spoofable**, a
convenience control rather than proof of identity. Authorized `MANAGE_MEMBERS` staff can check a
person in without location, including using a staffed kiosk principal; there is no client `staff`
bypass. Coordinates are validated and discarded, never stored in sessions, audits or notifications.

- **`presence` is an independent opt-in module.** `require_enabled` gates session, roster, privacy
  and TV APIs on module/runtime/servability. Uninstall retains rows; purge removes sessions,
  `PresencePreference` and `PresenceSettings`. Portable import drops all three, never reviving
  source attendance or display consent. `makerspaces/0096` installs it on every existing makerspace,
  including archived rows, preserving other module choices without duplicates; reverse is a no-op.
  New makerspaces still opt in through the module registry.
- **Identity is an account, with optional membership.** An existing membership must be active;
  an account-only guest cannot bypass a revoked membership. Staff use members or this space's
  walk-ins; account-only guests self check in through the geofence. `account` and legacy `member`
  reference the same user, enforced by a DB check. Presence-service defaults are 60/120/180/240
  minutes in both the service and bootstrap validator; configured presets win.
- **Statuses have provenance.** `working` requires an owned project here; private projects remain
  selectable without publishing their titles. Members may be `visiting`; account-only visitors and
  staff-recorded walk-ins are `guest`. Only the post-commit live event-ticket hook assigns
  `attending_event`: it reloads current published/running attendance and fresh server evidence,
  refuses historical/offline marks and binds once per registration. Hook failure cannot undo check-in.
- **Expiry and renewal are revision-bound.** Renew from now, retaining claim deadlines and the event
  end; an expired session can renew for ten minutes, otherwise start a new geofenced session. The
  minute sweeper in both schedulers closes at actual expiry and retries failed reminder creation.
  `presence.expiry` emits a personal renewal notice, default in-app/native push with no email fallback.
  Old revisions and notices older than ten minutes refuse delivery. No advance reminder is enabled.
  The notification feature enum still omits presence, so the shared category editor cannot offer it.
- **Names and opt-out are separate settings, both default on.** `show_names=false` anonymizes all
  rows and removes project/event titles. With names on and personal opt-out allowed, `hide_on_display`
  does the same for that person. With opt-out disabled, the name remains visible despite the flag.
  Labels are `A member`/`A guest`. Presence names do not depend on profile publication. Session
  responses expose display policy. Current-session returns top-level `personal_opt_out_allowed`
  and `names_displayed`, even without a session, respecting the person's hidden preference. Paginated
  staff rosters expose the tenant policy on empty/populated results; end responses retain policy too.
- **The TV names everyone checked in, minors included, by design** (owner decision 2028): `tv_payload` and
  `/m/<slug>/now` follow only the space's `show_names` setting and the personal opt-out above. Not a finding.
- **TV is an allow-list projection.** Anonymous `GET /api/v1/public/makerspaces/<slug>/presence/now/`
  and `/m/<slug>/now` expose display_name/status/since and optional public project/event titles,
  no IDs, contacts, coordinates or history. Servability/module/origin checks precede the shared
  30-second tenant/display-generation cache. Model saves invalidate by generation; bulk writes
  bypassing signals are bounded by TTL. Public responses prevent intermediary retention;
  authenticated previews bypass cache and return no-store. `PresencePrivacySettings` is mounted in
  the settings shell for Space Managers when the presence module is enabled.

**One colour vocabulary.** `frontend/src/index.css` holds the literal light and dark RGB triplets
of the brand token set (palette in `docs/brand/README.md`). Keep `:root {` and `:root.dark {` literal:
the backend contrast guard parses those blocks. Tailwind maps each colour token one-to-one.
- `accent` is Maker Teal for staff actions, active navigation and focus. `brand` defaults to accent
  and is tenant-overridable on public/member surfaces only. Staff uses no brand utilities except
  the tenant-theme preview. `emphasis` is Workshop Orange, never tenant-overridable: an orange
  pill with its fixed `on-emphasis` label carries attention. **Orange standalone text is banned.**
- Fills pair with fixed per-mode `on-*` labels through rest, hover and active. Standalone text uses
  `ink`, `muted`, `accent-ink`, `brand-ink`, `success-ink`, `warn-ink`, `info-ink` or `danger`.
  **No translucent text**, including opacity applied to a text element. Opaque `*-soft` tokens
  replace semantic alpha tints; nested cards cannot accumulate translucent fills.
- Status pills always include a word. Light success/warn/info use their fills with `on-*` labels;
  dark uses their soft fills and matching inks. Accent uses soft/ink in both modes; danger uses
  panel/danger-line/danger. Issued and checked-out are accent. Limited stock is emphasis;
  unavailable is neutral. Neutral statistic panels have ink numbers; emphasis is an orange pill
  with its ink label. Colour assignment follows meaning or stable identity, never randomness.
- **Three font families, only redistributable files** (owner decision 2026-11-09 — the repo is
  AGPL, so the commercial Gilroy Regular/Medium/SemiBold/Bold files were removed and must never be
  re-committed): Gilroy **ExtraBold 800** for `h1`–`h6`, titles and display numbers (Gilroy Light 300
  only for large light display text), **Outfit** (OFL, variable) for all body and UI text at 400–700,
  and Unbounded 500-600 for one accent phrase per layout. `font-synthesis: none` prevents fake
  weights; a Gilroy request at 400–500 snaps to Light and at 600+ to ExtraBold. Stacks fall back to
  Outfit, then system sans. `frontend/src/styles/typography.test.ts` guards the kit. Print output
  keeps the stored `"Gilroy"` design token but renders it in Outfit (ReportLab cannot embed the CFF
  ExtraBold; see `backend/apps/events/certificates/fonts/README.md`). The Gilroy free EULA's
  redistribution risk is recorded in `frontend/public/fonts/README.md`.
  Native `code`, `kbd`, `samp`, `pre` use Outfit with tabular/slashed-zero numerals, 0.02em tracking
  and 1em size; `pre` wraps. `.code-text` carries the same features for machine strings. Neither
  a monospace family nor `font-mono`/`font-code` utilities exist. The shared `.title-page`,
  `.title-panel`, `.title-section`, `.eyebrow` and `.col-header` classes own the spec type scale.
- **Buttons are a closed family:** `desk-button` (neutral outline), `-primary` (accent), `-brand`,
  `-emphasis`, `-success`, `-warn`, `-danger`, `-danger-outline` and `-ghost`. Each has a 44px target,
  10px radius, explicit rest/hover/active fills and `disabled:bg-surface text-muted border-line`.
  Controls use outline boundaries; cards use 16px radii and line borders; tags are fully round.
  Cards have no shadow; `shadow-overlay` is reserved for menus, popovers, drawers, modals and toasts.
  Hover changes colour over 120ms, with no translate/scale; reduced-motion preferences are honoured.
- **Tenant contract: degrade, never reject a well-formed colour.** Keep `brandColours.ts` and
  `makerspaces/theme_contrast.py` in lockstep. Labels try Deep Ink, Warm Cream, white, then black;
  black is permitted only as the tenant functional fallback. Emit exactly seven brand variables,
  including opaque brand-soft. Derive soft at at most 12% over panel, links toward the mode neutral,
  and hover/active away from the label. If a derived pair fails, soft falls back to panel, link ink
  to accent-ink, and interaction fills to the previous derivation. Only malformed colour values
  are rejected. The 4,096-colour backend sweep, frontend grid and frozen acceptance parity guard
  protect this contract. No tenant override changes staff, status, focus, neutrals or sidebar.

**Accessibility floor.** These rules protect every screen through the shared token system:
- The backend frontend-theme guard strips comments before parsing RGB blocks, checks every text ink
  at AA (4.5:1) on the universal neutral/soft grounds, every on-fill label at rest/hover/active,
  sidebar labels and selected states, focus at 3:1 and control outlines at 3:1. Source guards ban
  alpha text, semantic alpha fills, fill-as-text, obsolete fonts/colours and tenant classes in staff.
  Token provenance is checked against the authoritative spec. Browser axe remains the check for
  real composited/rendered pages; unit checks alone do not establish screen-level contrast.
- **`focus:outline-none` is banned.** Every control carries `focus-visible:outline-2
  focus-visible:outline-offset-2 focus-visible:outline-focus`; the dedicated focus token is opaque.
- A skip link needs `tabIndex={-1}` on a target that always renders, outside loading/module gates.
  Its target is the content region, so focus moves with scrolling. MemberArea currently has no
  skip link because its shell has no nav.
- Collapsed content is unmounted, never hidden-but-present, so invisible controls cannot receive
  focus. Counts use one text node (for example, `` `${n} items` ``) to preserve the accessible name.

**Console parity principle.** Every backend lifecycle capability reachable in the Django `/control/` admin
must have a React staff-console surface — a capability with no console surface is a latent dead/broken
feature for normal staff. New workflow actions ship their staff UI in the same batch.

**Who may submit a borrow request is DERIVED from the modules (owner decision #80, revising #75f).**
`apps/makerspaces/request_access.py` is the only answer, with three states and no stored switch
(`makerspaces/0105` dropped `anonymous_requests_enabled`): `member_accounts` on + `membership` on →
**members**; `member_accounts` on + `membership` off → **accounts** (any active signed-in account);
`member_accounts` off → **contact**. A space without member accounts has accounts for STAFF only, so EVERY
request there takes the contact path, signed in or not (owner decision #91: staff and organisation
sign-ins included; `request_access.uses_contact_path`). The one exception is a walk-in's claim session,
which is not an account but the staff-created person record itself, so it keeps acting as that person:
`contact_name`,
`contact_phone` and `contact_email` are all required, and the email must carry the one-time code mailed by
`POST public/<slug>/requests/email-code`. `hardware_requests/contact_verification.py` reuses the sign-up
OTP machinery (the `EmailVerificationChallenge` table, generator, HMAC digest, 10-minute expiry, 60-second
resend cooldown, 5-attempt cap, platform OTP quota and verification mail); a challenge is owned by the
space's inert `Makerspace.anonymous_requester` principal and its `email` column holds a per-makerspace
fingerprint, never the address. A wrong code burns an attempt in its own committed transaction and is
audited (`request.contact_code_failed`); sends are audited (`request.contact_code_sent`) and throttled per
IP and per address fingerprint: one address gets at most `CONTACT_CODES_PER_ADDRESS_PER_HOUR` codes an hour
across every space and code route, and these visitor codes never use the last
`ACCOUNT_CODE_MAIL_SHARE_PERCENT` of the platform's daily code mail, which stays free for account mail. The request is recorded against the principal with
`requester_contact_verified=True` and a non-empty `anonymous_idempotency_key_fingerprint` marker (one per
consumed code), which every owner/contact-mail path already keys on. Phone and email exist only in the
scoped-PII encrypted contact snapshot and are staff-only; the typed name is the borrower's public name
(`inventory.public_stats_hardware.public_display_name` prefers `requester_name`). Bootstrap publishes
`request_access: "contact"` only for such spaces. The email-code route answers 404 where the space has
member accounts. Rows from the retired unverified opt-in keep `requester_contact_verified=False` and its
mail suppression. **Self-checkout follows the same rule (#91), behind its own switch (#95):** without member accounts,
and with `inventory.contact_self_checkout` on (default off; returns never need it), the evidence-URL,
checkout and return routes take the same name/phone/email + code identity (`self_checkout_contact.py`);
the evidence rules are unchanged. Uploads belong to the principal, so each returns a signed
`evidence_grant` bound to the borrower's address, which the handover must send back; a return must come
from the address the checkout used (`anonymous_payload_fingerprint` holds the per-makerspace email
fingerprint, which also scopes borrow limits to the person). The kit contents preview works on this path too
(#104, `kit_contact_preview.py`): it CHECKS the email code without spending it (a wrong guess still burns
an attempt and is audited), the checkout or return then spends it, and a return preview only finds a loan
checked out under the same confirmed email. A photo upload checks the code without spending it, and one proven address
holds at most 6 open photos (429 `open_photo_limit`; the repair route shares the count, a new code does not reset it).
Open photos of people without an account are a debt of their own (`StorageQuotaReservation.proven_address`, cleared once
used or released): only their own next photo counts them, so they never take the room staff evidence needs (decision
2278). `membership` requires `member_accounts` (#91): installing it pulls member accounts in, and
`makerspaces/0108` turned member accounts on, audited, for spaces that had membership without them.
Staff handout is unchanged.

**PRD §4.4's self-accept rule is DROPPED (owner decision #75e).** The PRD line "an admin cannot accept
their own personal request unless also superadmin" is not a requirement: `request_workflow.accept_request`
and `AcceptRequestView` deliberately carry no requester-versus-actor check, and none is to be added. A
reviewer may accept a request they submitted; the accept is still audited with the actor, so the
self-acceptance is visible after the fact. (Recorded 2026-10-22; audit row RO-100.)

**Authority is re-checked under row lock in the service, not only in the view.** A view authorizes with
plain reads and the service then mutates, so a revocation committed in between would otherwise still
land. `makerspaces/authority_lock.require_under_lock(actor, makerspace_id, predicate)` takes the tenant row
(`FOR NO KEY UPDATE`), then the actor's membership, roles and organization rows (the `role_authority`
order), confirms the actor is still live, and re-runs the view's own predicate on fresh reads; the object
being mutated is locked AFTER it, and any object-level predicate (machine reach, collect partition,
operator rows) is re-evaluated after that lock. The six races deferred in `a4fa9084` use it:
domain-verification (`domain_verification.verify_domain(actor=...)`, re-checked inside every status
write), machine-service collect (`service_workflow_collect`, via `service_request_partitions.may_collect`),
the asset/machine warranty PUT and warranty-document presign, finalize and delete (`warranty/services.py`).
A new write path that authorizes in the view must do the same.

**A core module must work with every optional module uninstalled.** Two halves. The *declared* half is
checked at import time: `module_registry._validate_registry` refuses a registry where an `is_core` module
names a non-core key in `requires_modules`. The *undeclared* half — core code reaching for a row an optional
module owns — has no sound static check in this codebase, because an app label is not the unit of module
ownership (`hardware_requests` owns core `request_workflow` **and** optional `guest_handover`; `admin_api`
owns core `staff_admin` and many optional surfaces), so no per-file rule can tell a legitimate
optional-module gate from a genuine violation. It is covered behaviourally instead, by
`tests/makerspaces/test_core_module_independence.py`: the core loan spine (catalogue → submit → staff queue
→ accept → public status) is driven over HTTP on a core-only makerspace and on `core + every optional
module except M`, for every optional `M`, with the **test identity built to match each configuration** —
with `membership` installed the spine legitimately needs an active member and an open presence session, and
a test that always used a plain account would be refused before reaching the code under test and would
prove nothing. This is the regression `9e496997` shipped: core `request_workflow` called
`require_active_member_presence` unconditionally and the default `recommended` profile ships no
`membership`, so a fresh self-host install 403'd every public borrow request. Do not weaken the claim in
that file's docstring; it says what it proves and what it does not.

**Telegram is outbound for decisions; private account-link proof is the only accepted inbound action.**
`LifecyclePayload` has no `telegram_reply_markup`; `telegram.send_message` has no `reply_markup`.
`TelegramWebhookView` verifies `X-Telegram-Bot-Api-Secret-Token` against the nonempty deployment
`TELEGRAM_WEBHOOK_SECRET`, acknowledges every `callback_query` and takes no workflow action.
A private, original, human `/start <opaque-code>` with matching positive `chat.id`/`from.id` may
consume a live account/tenant/generation-bound challenge through `notification_proofs`. Group,
forwarded, edited, expired and replayed proofs never establish a link. Browser-supplied chat IDs
are never proof. No message carries a keyboard. Keep the route to avoid retry loops on existing
`setWebhook` installs; register `allowed_updates` including `message` with the same webhook secret.
Rooms post as the contract bot token when configured, otherwise the existing tenant/platform fallback.
Rotation through channel PATCH advances generation: old endpoints and challenges cannot follow it.

**Accepting and rejecting a borrow request are one-at-a-time acts.** The `/control/` bulk `accept_selected`
and `reject_selected` actions were removed; `admin_request_review.RequestReviewAdminMixin` serves a
per-request review page instead, showing requester identity, contact-verification state and per-item
accepted quantities. Accepting reserves stock and rejecting closes a person's ask, and neither is a
judgement made about twenty rows from a checkbox column. The mutations still go through
`request_workflow`, so the state machine, audit entry and notification fan-out are unchanged — only the
entry point moved. The review URL must keep `admin_site.admin_view`, must load through
`self.get_queryset(request)` (the same admin scoping as the changelist), must re-check
`has_change_permission`, and must parse quantities as ints before calling the workflow.

**The shared account-less requester principal is not a person, and no per-PERSON aggregate may rank it.**
Every account-less request in a makerspace (a space without member accounts, #80, and the retired
opt-in's history) points at one `Makerspace.anonymous_requester`, so grouping by
`requester_id` folds every unrelated stranger into a single fictional human. `_repeat_offenders`,
`_top_borrowers`, `globally_ranked_borrowers` and `_restricted_requesters` exclude
`anonymous_requesters.anonymous_requester_ids(...)` **before** any limit or slice, so the principal cannot
displace a real borrower from the top N. The excluded damage and loss is not dropped: `accountability_data`
reports it as an additive `anonymous_accountability` total, because an accountability panel that silently
lost every account-less incident would be worse than one naming a fake person. Per-request rows keep
showing, but route their `requester_username` through `display.requester_label` so an overdue account-less
loan shows the contact the borrower gave rather than the principal's internal `member_<uuid>`. Restricting
the principal is refused at the write side by
`accounts.principal_guards.refuse_anonymous_requester_access_mutation` — the principal must never become a
usable or restrictable account — and the read-side exclusion is the backstop for rows predating that guard.
**Observability (forward plan phase 0, 2026-09-03).** Every request carries an `X-Request-ID`: honoured
from the caller only when it matches `^[A-Za-z0-9_.:-]{1,64}$`, minted otherwise, bound in a
`contextvars.ContextVar` by `config.request_id.RequestIdMiddleware` (third in `MIDDLEWARE`, after the
recovery gate pinned first and the calendar-feed log redactor second) and echoed on the response. Log
records carry it through `config.log_setup.RequestIdFilter`; Celery messages carry it in a
`spaceworks_request_id` header (`config/celery_signals.py`). **The id never enters audit `meta`** — the
row MAC covers `meta`, and correlation is done from the `audit_recorded` log line that `record()` emits
with the row's `event_uuid`. `GET /api/v1/metrics/` (Prometheus text) fails closed: 404 when
`METRICS_TOKEN` is unset, 401 on a wrong bearer, and it exposes counts and ids only, never tenant
content. It is outside `HMAC_PROTECTED_PATH_PREFIXES`, so it must NOT be added to the API-client scope
registry (an entry there would be stale). Every new `env(...)` read in the Django settings sections must be listed in
`apps/backup/settings_policy.py::ENV_SURFACE`, or the env-surface drift guard fails.

**Search and live updates (forward plan phase 1, 2026-09-03).** `?q=` is one contract, implemented once in
`apps/inventory/search.py::apply_q`: a `websearch`-syntax full-text match on a trigger-maintained
`search_vector` column ORed with trigram similarity on the primary label, ordered by rank. The vectors on
`inventory.InventoryProduct`, `machines.Machine` and `events.Event` are **derived** columns: filled by a
Postgres trigger (never by `save()`), declared in all three registries (`data_export` classification +
`ALWAYS_OMITTED`, `tenant_migration.OMITTED_FIELD_RECONSTRUCTIONS` DERIVED) and rebuilt on the target
after a tenant move. **A trigger may only concatenate plain columns — scoped-PII fields are never
indexed**, which is why `HardwareRequest` has no vector and its queue keeps the blind-index search, and
why the member directory matches username/display name/headline/institution only. Live updates ride the
audit log: `audit.services.record` schedules `operations.live.publish_audit_event` on commit, and the
payload is `{kind, makerspace_id, target_type, target_id, actor_id, ts}` — never `meta`, never content.
`GET /api/v1/live/` subscribes a session to its own user channel plus every makerspace
`rbac.scope_by_makerspace` returns; it is served by the separate `live` compose service (thread workers,
no timeout, no `--max-requests`) behind an nginx `location /api/v1/live/` that sits above `/api/` with
buffering off; it answers 503 when the deployment has no Redis and browsers keep polling. Neither
`/api/v1/metrics/` nor `/api/v1/live/` belongs in the API-client scope registry.

**Browser and accessibility gates (forward plan phase 2, 2026-09-03).** The Hard Rules are pinned by
`frontend/e2e/` against a real stack (`./scripts/dev.sh e2e` locally before pushing): a request is accepted,
issued with a container code and a real presigned photo upload, and returned with container code, photo
and remark, and the API's 400s for a missing photo, box or remark are asserted directly. The public
catalogue spec asserts the seeded storage location, box label and box code never appear in the DOM. The
accessibility floor is enforced, not documented: `frontend/src/test/axe.ts` in panel tests (jsdom, no
colour contrast) and `e2e/a11y.spec.ts`, `e2e/a11y/pages.spec.ts` and `e2e/a11y/all-routes.spec.ts` in Chromium (WCAG 2.2 AA
including contrast and target size) — a violation is a
red build, and there is no allow-list. `text-ink/<alpha>` for body copy is therefore off-limits; use the
`muted` token, which is tuned to clear 4.5:1 on every surface it sits on.

**Signed webhooks (forward plan phase 3, 2026-09-03).** `webhook` is a notification channel, not a second
integration system: a `NotificationDestination` with `channel="webhook"` carries an encrypted endpoint URL
**and** an encrypted `signing_secret`, is routed by the same feature × channel matrix, and is written to the
same `NotificationDeliveryLog` with the same Celery retries. A destination without a signing secret is
*not-configured* (terminal FAILED), never sent unsigned. The body is `webhooks.webhook_event_body(log)` —
the notification's text, event, feature, ids and the matrix `payload` — i.e. exactly what a chat room
would receive; nothing from audit `meta` and no contact fields travel. The signature is
`t=<unix>,v1=<hex hmac-sha256(secret, "<t>." + body)>` over the exact bytes sent, mirroring the API-client
HMAC discipline. Endpoint URLs pass `webhook_validation.validate_webhook_url` (https, no private or
loopback ranges) at save time and are re-resolved and pinned at send time; a delivery error never stores
the URL. Both secrets are `ALWAYS_OMITTED` from export and DERIVED-omitted from tenant migration. The
superadmin "Re-queue failed deliveries" admin action is the dead-letter path and audits each row.

**Tenant-configured outbound calls share one pinned, bounded transport (SECFIX-A, 1.0.0).** Device adapter
webhook pushes, the image adapter (and any `mask_url` its provider returns) and Anthias players resolve through
`apps/outbound_policy.resolve` exactly once, every DNS answer is checked against ONE blocked-address policy
(loopback, link-local incl. 169.254.169.254, 100.100.100.200, the AWS IPv6 metadata range, multicast, reserved,
site-local and IPv6 forms embedding them; non-global incl. CGNAT only when the caller allows private), and
`apps/outbound_http.send` dials that exact address with the original Host header and TLS name, follows no
redirect, ignores proxy environment variables, reads at most a caller-set byte cap and stops the whole exchange
at one deadline (a watchdog closes the socket, so a dripping peer cannot hold a worker). Anthias alone may reach
private LAN addresses (`ANTHIAS_ALLOW_PRIVATE_HOSTS`, default on for self-host and off for managed), never the
deployment's own service networks (`presence/anthias_networks.py`). A new client for a tenant-configured URL
uses this pair; it does not call `requests`/`httpx` on the name. What the remote did is never shown to tenant
staff in detail (adapter delivery log: delivered or failed; Anthias Test: `failed`), so these surfaces are not
port scanners.

**Editions (forward plan phase 4, 2026-09-03).** `SPACEWORKS_EDITION` is a
**deployment**-level setting (`apps/makerspaces/editions.py`), never per makerspace, exactly like
`member_accounts` is read deployment-wide. An edition hides a fixed set of module keys:
`platform.available_modules()` (and therefore every bootstrap `modules` list and staff `enabled_modules`
payload) omits them, and the public loan/machine routes check `editions.public_surface_available(key)`
and answer 404 when hidden — **every** public route of a hidden module, not only its
catalogue: the public tool routes (`request_workflow`), public booking, machine-service
submit, every printer route including the token status lookup, and the per-member event
ICS feed all check it (2026-10-09; each had gated only on its module or feature, which an
edition deliberately leaves alone, so an events-only box still lent tools and took
bookings). Prefer `guards.require_module_for_servable`, which does the edition check and
the module check together. It does **not** change `core_module_keys()`, `module_enabled()` or any
`require_module` gate: staff endpoints, workflows, migrations, purge plans and backups behave identically in
every edition, so a hidden surface is recoverable and nothing that was recorded becomes unreachable to
staff. `Event.makerspace` remains the tenancy anchor in all editions.
The single-box shape and `spaceworks-allinone` image were removed on 2026-10-15;
`.spaceworks-layer=single` is refused by setup, update and the Compose wrapper with
[switch steps](update-recovery.md#moving-off-a-single-box-install).

**Member ID cards (forward plan phase 5, 2026-09-03).** `makerspaces.MemberCard` is `membership`-module
behaviour with no module key: its QR is a core `boxes.QrCode` with `target_type=member_card`, so
revocation, active-target uniqueness and the immutable `QrScanEvent` history are the ones every QR has.
**Identity never travels through the inventory scanner**: `qr_target_payload` and `QrResolveView` raise
404 for a member-card target; only `member_card_services.resolve` (action `scan_member_cards`) may resolve
one, it records a `member_lookup` scan even when refused, and it refuses uniformly (a foreign tenant's
card, a box QR and garbage all 404). **No inventory path may load a member-card QR at
all** (2026-10-09): `boxes.access.inventory_qr_codes()` excludes the target type and backs
`qr_for_action`/`locked_qr_for_action` (scan, print, revoke, rebind, stocktake scan) and the
self-checkout and direct-handout lookups, and `_checkout_target` has an explicit BOX branch.
Before that a card's `target_id` — a MemberCard pk — fell through to the box branch and
checked out whichever public box shared the number, and a `manage_qr` holder could revoke
or rebind a card without `manage_member_cards`. Authority is by action, never role name: `manage_member_cards`
implies `scan_member_cards`, is granted to the protected Space Manager default (migration 0069 backfills
existing rows); the fixed catalogue now owns the grants. `printed_name` is scoped source PII
(`encryption/registry.py`); `photo_object_key` is a PRIVATE object (`backup/object_ownership_registry.py`)
whose final key is never client-writable (staging presign → single promotion in
`member_card_storage.finalize_photo`) and whose bytes need recorded consent. **Revoke redacts
immediately** (photo bytes deleted, quota freed, name blanked); reissue rotates the QR and the old payload
resolves as `revoked` forever; reprint never rotates. No rendered PDF is written to storage. The
`membership` purge revokes the QRs and deletes the cards and photo bytes. **Revoking the MEMBERSHIP
revokes its card** (`member_card_services.revoke_for_membership`, reason `membership_revoked`, same
redaction), with no module gate and no card action — `revoke_membership` is core RBAC and the authority to
revoke the membership is the authority here; until 2026-10-09 a revoked member's card stayed a live
credential bearing their name and photo. The same revocation cancels every ACTIVE `MembershipTerm` and its
pending renewal charge (`membership_plan_services.cancel_terms_for_membership`), as it already cancelled
the dues charge. An invitation for someone who is already an active member is refused, as a referral was. **One LIVE
card per membership, not one card ever** (`makerspaces/0073`: `MemberCard.membership` became a
ForeignKey with the partial `uniq_live_member_card_per_membership`): a revoked card stays as the redacted
record behind its revoked QR and a fresh card (new number, new QR) can be issued — as a OneToOne the first
revocation stranded the member, since issue refused an existing row and reissue refused a revoked one. The
tenant-migration uniqueness policy moved from `field:membership` to that constraint name.

### Audit presentation and staff verification (phase 10)

- **One projector, fail closed.** Staff never see `AuditLog.meta` raw. `apps/audit/presentation.project` is
  the only path from a row to a reader, shared by `/admin/audit-logs`, the request timeline and the
  `audit-trail` CSV; it rebuilds only the catalogue's exact LEAF paths (scalars or flat scalar lists) and
  flags `meta_redacted` whenever anything was withheld. An action absent from the catalogue is labelled
  "Unrecognized audit action" with `{}`. Do not add a serializer or export helper that returns `row.meta`.
- **The catalogue is exact against the tree.** `presentation_guards.presentation_catalog_errors()` must be
  empty: every literal `audit.record` action has one entry; permitted paths are discovered literal leaves;
  `request_reference_paths` must be declared `HardwareRequest` REMAP references. A new emitter therefore
  fails the build until its metadata is reviewed — add the entry, never weaken the guard.
- **Dynamic emitters are denied, line-free.** Actions built at runtime (`a if x else b`, a parameter, an
  f-string) and literal actions whose `meta` is non-literal always project `{}`, even when another emitter
  writes the same string literally, because a row cannot say which site wrote it. The policy is held exact
  by `presentation_discovery` (exact constants, non-literal-meta actions, and reviewed namespace prefixes
  per wrapper FILE — never line numbers, which every unrelated edit would move).
- **Verification claims are orthogonal.** MAC (`mac_valid | unattested | invalid | unavailable`), batch
  membership, scope chain and external anchor are separate counts/statuses over SELECTED ROWS; they overlap
  and are never summed. "All entries fully verified" requires every dimension, including a configured
  anchor; anything weaker is "coverage is incomplete". A blank anchor backend is `not_configured`, not a
  failure.
- **Anchor failures are classified at the sink.** Sinks raise `AnchorTransportError` (timeout, 408/425/429,
  5xx, connection/S3 throttling), `AnchorConfigurationError` (settings, 401/403/other 4xx, credentials) or
  `AnchorInvalidEvidence` / `AnchorConflict` (malformed or disagreeing evidence, scope-head 404) — never a
  plain `AnchorError`. Only `AnchorTransportError` may produce the internal `anchor_transport` cause, and
  only that cause (or a database error) may append `RETRYING`. `AnchorReadBudgetExceeded` is deliberately
  not an `AnchorError`.
- **Runs are immutable and bounded.** `AuditVerificationRun` + append-only `AuditVerificationRunEvent`,
  guarded by ORM and Postgres triggers (state order `QUEUED -> RUNNING(n) -> {terminal | RETRYING(n) ->
  RUNNING(n+1)}`, at most 3 attempts). One active run per makerspace, fingerprint dedupe before snapshot,
  10,000 selected rows, 50,000 expanded leaves, 2,500 chain batches, 256 rotations and 2,760 counted sink
  reads per attempt — preflighted at admission and rechecked in the task. Runs are `OmittedModel`s (a target
  deployment must not inherit a source's verification), purged events-first, and only a superuser sees the
  closed `failure_code` and diagnostic coordinates.
- **Genesis membership is bounded too.** Staff verification uses the same 50,000-row cap for
  the activation manifest and its current membership set (manifest IDs plus every un-MAC'd row).
  Check manifest length before signature work; load at most cap + 1 current rows with a SQL limit.
  Exhaustion terminates `INCOMPLETE/verification_bounds_exceeded`, preserves calculated aggregates
  and never retries. MAC'd post-cutover rows are excluded from this membership load. Existing
  whole-log command callers retain their optional, unlimited path.
- **Anchor checks do not reload batch leaves.** Selected local membership is verified from one bulk
  leaf load. The scoped anchor phase verifies each fetched envelope's payload with the local stored
  signature/public key and compares its signed batch coordinates with local state, without rebuilding
  envelopes through per-batch leaf/key queries. Unselected batches receive chain/anchor checks without
  claiming local membership coverage for their rows.
- **Report reachability is per definition.** `allowed_formats`, `schedulable`, `previewable` and
  `deployment_aggregate` on `ReportDefinition` are enforced server-side (preview, export, schedule create/
  update, the runner's `_skip_reason`, every deployment-wide catalogue/analytics/export view). `audit-trail`
  is CSV-only, export-only, unschedulable, excluded from organization and deployment aggregation, and its
  builder refuses `makerspace_id=None`.
- **Audit rows are narrowed per area (owner decision 219(e), supersedes 217(e)).** Every audit action
  belongs to an area by its namespace (`apps/audit/areas.py`: lending, handover, machines, events,
  bookings, shop, repairs, finance, people, platform; a few exact overrides); an unplaced namespace is
  `platform` (fail closed), and `tests/test_audit_area_scope.py` refuses any catalogued action or dynamic
  prefix without an explicit entry. The superadmin and a holder of `manage_makerspace` read the whole
  space; any other audit reader reads, per space, only the areas their effective actions open
  (`AREA_ACTIONS`, twin `frontend/src/features/staff/panels/auditAreas.ts`). A bare `view_audit` grant opens no area.
  **An audit reader does not need `view_audit` (219(e-1), owner-delegated 2026-11-09).** A holder of
  any `areas.READER_ACTIONS` action (every area action except the handover desk's, plus the
  Technician's) is a reader too (`area_scope.audit_reader_spaces` / `can_read_audit`, twin
  `auditAreas.ts` `AUDIT_READER_ACTIONS` / `canReadAudit`), so the Machine, Event, Booking and Shop
  Managers and the Technician read their own area's rows with no grant change. That admission is
  confined to `/admin/audit-logs` (`scope_audit_tenants`), its `audit` saved views
  (`staff_list_scope.ENTITY_ACTIONS`), and the four audit reports through `alternate_actions` (run,
  preview, export, catalog). Scheduling, organization and dashboard paths key on `required_action`
  and still need `view_audit`, and so does every other `view_audit` gate: other reports, verification
  runs, the request timeline and chain of custody, accountability, and the event and booking answer and
  identity gates. Handover-only staff stay out.
  Repair rows split by subject: issue and work-order rows follow `report_scope.visible_issues` /
  `visible_work_orders` (machine-type scope and a Technician's own jobs included), other repair rows
  their `area` / `subject_type` metadata, and a row with neither is the Space Manager's.
  **Machine-area rows are narrowed per machine type too** (`apps/audit/area_scope_machines.py`, journey
  1.0.0): a scope-EXEMPT reader keeps them all; any other reader keeps a row only when its target is
  a machine they reach (or that machine's session, downtime, bound pool, schedule, log or document),
  a type they manage (its certification types and grants, policy, pricing), a job on those machines
  or types (the `scoped_service_requests` paths), or its meta names such a `machine_id` /
  `machine_type_id`. A per-machine operator reaches that machine, never its type. Anything else
  fails closed to the Space Manager, so an Inventory + laser-scoped Machine Manager never reads the
  printer team's jobs, sessions or certifications.
  `apps/audit/area_scope.scope_audit_rows` is applied AFTER the audit-reader tenant scope in
  `/admin/audit-logs` (plus its list-only `area` filter, never inherited by verification requests), the
  `audit-trail` CSV and the `audit-activity`/`-hours`/`audit-top-actors` reports (`viewer=` on every
  report, schedule and organization path); the request timeline and chain of custody need the inventory
  area (`makerspaces_for_area`). Verification runs still count the whole selection.

**Connected device monitoring (forward-plan phase 7d lane).** Both Celery beat and the beatless
scheduler register `apps.devices.tasks.scan_offline_devices_task` every minute and omit it when
`devices` is deployment-tombstoned. A beatless installation must invoke cron every minute to attain
that latency. The scan iterates canonically servable, module-enabled tenants, takes one
`fanout_tenant_write` boundary per tenant and uses Makerspace -> Device lock order. Offline/recovery
edges append `DeviceEvent` and `devices.*` audit rows with a null User actor, once per edge.
Never-seen active devices use their retained enrollment event as the activation time; pending and
revoked devices are excluded. Reactivation starts a fresh observation window. Bounded cleanup removes
only expired nonces and terminal expired enrollments; a one-second nonce grace protects the inclusive
integer-second signature window. No event or audit history is retention-pruned.

`devices` notification events `offline`/`recovered` are distinct from maintenance, selectable,
module-gated and default-off on every channel. Active `MANAGE_DEVICES` staff form the fallback;
explicit recipient rules retain existing opt-out, tenant and reach filters. Email and chat templates
use a staff-only `devices` stream and credential-free edge snapshots. Notifications run after commit
and cannot roll back a heartbeat or scan. `devices.offline_detected` counts as a failure in the existing
module-health report; recovery is activity only and singular `device.*` remains native mobile activity.

The identity-only Devices console requires `MANAGE_DEVICES` until 7b/7c adapter surfaces exist. Enrollment
bearers live only in local modal state: secret requests return void to TanStack mutations, and closing
the modal discards them. Shared query keys start with `["devices", makerspaceId]`; mutations invalidate
both list and detail. Machine/QR-only adapter controls must wait for scoped sibling APIs.

## Per-space security settings, platform locks and superadmin PII access

Owner decisions #110c/#110e and #111 Q9-Q13 (P1b, superadmin always on).

- **One registry.** `makerspaces/security_settings_registry.py` lists every per-space security setting
  (key, label, kind `bool|int|choice|list`, default, `stricter(a, b)`, storage `feature|policy`). Release 1
  registered `security.staff_mfa_required` (storage `feature`); release 2 retired it (makerspaces 0119,
  staff MFA is a platform rule, #62), so no `feature` row is left. Release 2 login-security adds its keys
  here with storage `policy` as each door honours them (S-A: `passkeys_allowed`,
  `staff_session_max_hours`, `staff_idle_timeout_minutes`; see **Login security** below); do not add a
  second registry or panel. The staff panel shows a fixed read-only "Staff MFA: required for every staff
  role" row above the registry rows, and each on/off row carries `strict_value` (what a lock forces).
- **One writer.** `makerspaces/security_settings.py` (`set_setting`, `set_settings`, `lock`, `unlock`,
  `effective`) is the only path that changes a security key. It holds the makerspace row lock, checks
  authority, checks the lock floor and records `makerspace.security_setting_changed` (key, from, to,
  `via=space|platform`), `_locked` (key, floor, note) or `_unlocked` (key, floor), all makerspace-scoped so
  the space's audit readers see them. No email.
- **Authority (Q10/Q11).** Only the space's OWN Space Manager (a person holding the Space Manager role
  on that space's staff track) or an active platform superadmin. Never delegable:
  no module manager, no organization grant, no resource grant. Precedence: platform lock > Space Manager >
  module manager. Every change needs recent re-authentication: the API uses `require_recent_reauth`,
  `/control/` its own step-up (`RecentReauthenticationAdminMixin`), and the host setup command
  (`apply_setup_areas`, a superadmin on the server shell) goes through the same service.
- **The lock is a floor (Q9).** `MakerspaceSecurityLock(makerspace, key, floor, note<=200, locked_by,
  locked_at)`, unique per (makerspace, key). The space may tighten but never go below the floor; a boolean
  lock means "forced on" (a false floor is refused) and locking raises a looser stored value to the floor,
  audited as a `via=platform` change. Only a superadmin unlocks; unlocking keeps the stored value. The
  space sees "Locked by platform: <note>".
- **The guard.** `makerspaces/security_lock_guard.py` is a `pre_save` receiver on `Makerspace` (registered
  in `makerspaces/apps.py`). A change to a security key that did not come from the service is NOT applied --
  the stored value is put back -- so the generic settings PATCH, the `/control/` capability matrix (which
  shows `security.*` read-only), module install/uninstall, space packs and setup can never change or loosen
  one. A service write below a lock's floor raises `SecuritySettingLocked` (`security_setting_locked`,
  a 400 on the API and a Django `ValidationError` elsewhere). A queryset `.update(enabled_features=...)`
  bypasses the receiver; a local AST test keeps that pattern out of `backend/apps`.
- **Readers.** Per-person rows resolve through `security_settings_person` (strictest across the person's
  staff spaces); the lock works by keeping the stored value at or above the floor.
- **Superadmin PII view (#110e, Q12).** Everything is visible to the superadmin, but personal data is
  MASKED until they open a window. PII means the scoped-encryption registry's fields plus an account's
  email, phone and name. `PlatformPiiAccessGrant(id, actor, makerspace | subject, reason 10-300, opened_at,
  expires_at, closed_at, close_reason)` is a 30-minute window on one space, or on one person across every
  space they belong to (the `/control/` per-person reveal). Rows are append-only except the one-way close.
  Opening needs a reason and recent re-authentication (password; MFA is not demanded) and is audited as
  `platform.pii_access_opened`; closing and expiry as `platform.pii_access_closed` (`close_reason`
  `closed|expired`, `closed_at` = the real expiry time). Each row is makerspace-scoped; a per-person reveal
  writes one row in EVERY space the person belongs to. Expiry is closed lazily on the next read of that
  superadmin's windows or of the space's status, and by `accounts.tasks.expire_pii_access_windows_task`
  (beat every 5 minutes, at most `PII_EXPIRY_BATCH` = 500 oldest lapsed windows per tick), so a window
  nobody reads again still gets its expiry row. Both paths set `closed_at = expires_at`. The space's
  Space Manager reads the open windows through `GET .../pii-access` and the audit log.
- **Masking is presentation only.** `accounts/pii_presentation.py` (`pii_visible`, `person_pii_visible`,
  `PiiMaskingSerializerMixin`, `require_pii_access`) and `accounts/admin_pii_masking.PiiMaskingAdminMixin`
  mask staff-console API responses, `/control/` list/change pages and PII exports (identity-bearing reports
  refuse with `pii_access_required`). NEVER mask at the decrypt seam
  (`encryption/mappers.ScopedPiiModelMixin`) or in a workflow: mail, receipts, notifications and every
  service read the real attributes. Non-superadmins are never masked; RBAC alone decides what they see.
  Platform accounts and platform mail (email logs with no makerspace, owner decision #114) are not
  tenant data and are not masked. A masked `/control/` change page leaves the PII
  fields out of the form, so saving it cannot overwrite them.
- **Platform routes adopt the mixins explicitly (P1b B2).** Lane D's response net masks tenant staff
  routes only. On platform routes: the tenant-migration disclosure closure masks each identity's email,
  phone and name (the closure digest is computed from the real values, so approving a masked closure
  still binds the exact identities); `StaffAccountSerializer` masks staff name and email by the space's
  window (#114: staff are masked too); `UserSerializer` masks by the PERSON (`person_pii_visible`) and
  defers to Lane D's net on a space route; the `/control/` membership and membership-request admins mask
  actor snapshots and invite emails. The hosting-request review is a decision surface for a prospective
  space with no tenant yet and stays unmasked (as the request review page, #114.4); event-organizer and
  organization-member admins show usernames only.
- **Portability.** Both models are `OmittedModel`s in `data_export/classification_security.py` and DROP in
  tenant dumps (`tenant_migration/catalog_security.py`); their user edges are excluded. The audit rows travel.

## Login security (release 2; lane S0 froze the contract, S-A/S-B/S-C build on it)

Owner decisions #62, #66, #74, #110c, #111 Q9-Q11, #128 C-1/C-2 and #135 Q-A1-Q-A4.

- **One contract.** `accounts/login_security_contract.py` names every error code, the `email_code` MFA
  source, the `mfa_method` claim (`totp|recovery|passkey`), `factors[]`, challenge purposes (`login`,
  `risk`, `reauth:<intent>`), ceremony purposes, alert kinds, IP actions, grace sources, the reserved
  `auth.*` audit actions and the retention table. Later lanes import these names; never spell a second one.
  The reserved audit actions get their presentation entry from the lane that emits them (the presentation
  guard refuses an entry nothing emits).
- **Per-space settings are `policy` rows (#128 C-2).** `accounts/login_security_settings.py` freezes seven
  `SecuritySetting` rows: `security.login_risk_check`, `remembered_device_days` (1-90),
  `staff_session_max_hours` (1-720), `staff_idle_timeout_minutes` (0-1440, 0 = off and loosest),
  `captcha_on_sign_in` (off < after_failures < always), `passkeys_allowed` (off is stricter; never
  forced, #74) and `staff_ip_allowlist` (CIDRs; empty = any; narrower is stricter). The enforcing lane
  appends a row to `security_settings_registry.REGISTRY` when its door honours it, never earlier, so the
  panel never offers a setting nothing enforces.
- **Storage.** `makerspaces.MakerspaceSecurityPolicy(makerspace O2O, values JSON, updated_at)`: a key that
  is absent means the row default. Only `security_settings` writes it (`security_policy_store.write`, under
  the space row lock, audited per change); `security_lock_guard.guard_security_policy` keeps the stored
  values on every other write and refuses a service write below a floor. It has no actor column: the audit
  row is the record. It TRAVELS with the space (exported, PROJECTED with values preserved); locks do not.
- **Resolution (`makerspaces/security_settings_person.py`).** Platform default (deployment env, e.g.
  `LOGIN_REMEMBERED_DEVICE_DAYS`) -> the space's value -> the superadmin floor, each only able to tighten.
  `scope=staff_strictest` rows resolve per person as the strictest across every space where they hold a
  staff role (`strictest_for_staff`); people with no staff role get the platform default (Q-A4).
  `scope=space` rows (CAPTCHA on the verified domain, the staff IP allow-list) apply to that space's own
  surfaces only (`space_value`). Platform IP deny rules and automatic blocks stay global in `/control/`.
- **Lock semantics for booleans.** A boolean lock forces the STRICTER value: on for `login_risk_check`,
  off for `passkeys_allowed`. For an allow-list, when neither list contains the other the floor wins.
- **Passkeys count as the staff factor in the DB.** Accounts 0051 re-creates
  `accounts_guard_device_context`: a staff device grant needs an enabled authenticator OR a passkey (the
  passkey only while `PlatformLoginMethods.passkeys_enabled`, which defaults on and never forces one).
- **Staff two-step grace schema (#128 C-1).** `accounts.StaffMfaGrace(user O2O, started_at, source
  grant|invite|merge|upgrade, ends_at)`: three days, one per person ever (Q-A2; the merge registry moves a
  shell's grace to a survivor without one). Existing unenrolled staff get theirs at first sign-in after the
  upgrade (Q-A1). S-A creates and enforces rows.
- **Credentials and telemetry never travel.** Passkeys, ceremonies, known devices and networks, alerts, the
  grace, IP rules and auto-blocks are `OmittedModel`s (`data_export/classification_login_security.py`) and
  DROP from tenant dumps (`tenant_migration/catalog_login_security.py`). Moving people's credentials with a
  space is #137 Q-B1's own work.
- **Codes.** `accounts/login_codes.py`: six CSPRNG digits; only `digest(code, purpose, subject)` is stored
  (HMAC-SHA256 under a key derived from `SECRET_KEY` and the purpose); `verify` is constant time; TTL is
  `LOGIN_CODE_TTL_SECONDS`, the attempt cap 5.

### Mandatory staff MFA, the 3-day grace and the reset rule (S-A)

- **Required, never switchable (#62).** `mfa_policy.required(user)` = not the superadmin AND
  `has_elevated_authority` (a staff role, organization authority or a resource grant), independent of the
  platform `mfa_enabled` switch and of enrolment; that switch governs member opt-in only
  (`available(user)` = switch OR required). `source_for` never returns `bypass` for a required person.
  A factor is an enabled authenticator OR at least one passkey (`is_enrolled`); for STAFF purposes a
  passkey counts only while `security.passkeys_allowed` lets this person use passkeys
  (`staff_factor_enrolled`). Removing the last factor of a required person is refused (`last_factor`);
  disabling TOTP keeps the recovery codes when a passkey remains.
- **Sign-in never forces enrolment; staff routes do.** An enrolled account proves its factor at every
  sign-in (`needs_challenge` = available AND enrolled). An elevated person with no factor still signs in
  with a member session: member features are never blocked (#128 C-1). Tokens carry `mfa_source`,
  `mfa_version` and, for VERIFIED proof, `mfa_method` (`totp|recovery|passkey`); `assert_verified`
  accepts provider proof only for people MFA is not mandatory for and treats `email_code` like none.
- **The staff gate** is `staff_identity.require_staff_mfa(user, claims, route=None)`, called by
  `surface_policy` for every membership-only and delegable staff route (delegated organization and
  resource-grant routes included) and by the native staff step-up. It passes on VERIFIED proof with a
  known `mfa_method` bound to the live `UserMFA.version`; provider, `email_code`, none and bypass proof
  never pass. Refusals are 403s (`mfa_required` when a factor exists, `mfa_enrollment_required` when not)
  so the member session keeps working.
- **The grace (`accounts/mfa_grace.py`; #135 Q-A1-Q-A3).** One `StaffMfaGrace` per person, ever: three
  days from when they gained elevated authority without a factor. A staff-track row becoming active opens
  it (`source=grant`, membership signal on commit); invitation and merge flows may call
  `open_grace(user, "invite"|"merge")`; anyone else elevated and unenrolled (existing staff after the
  release-2 upgrade) gets `source=upgrade` the first time the payload or a staff route looks. During the
  grace staff routes accept a session without a factor EXCEPT `mfa_grace.STRICT_ROUTES` (security
  settings, PII windows, data exports, credential resets, role changes), which always need real proof.
  Space Managers get the grace too. Enrolling (TOTP or a passkey) closes it; an MFA reset closes it, or
  records it as used, so the person enrols before staff screens open again. Audited
  `auth.staff_mfa_grace_started`. The payload carries `mfa_grace_ends_at` (past or future; null when no
  grace applies) and `mfa_enrolment_due` for the SPA banner.
- **Staff session length and idle timeout (`accounts/staff_session_policy.py`; #157).** Browser tokens
  stamp `auth_time` at sign-in; for a person with a staff role every mint and rotation stamps
  `staff_until` = `auth_time` + the strictest `security.staff_session_max_hours` (default 168), pulled to
  the refresh time when the gap since the previous refresh exceeds the strictest
  `security.staff_idle_timeout_minutes` (default 0 = off); it never moves later. Past it, staff routes
  refuse with `staff_session_expired` and the member session continues; signing in again starts a new
  clock. Idle time is measured between refreshes (about one access-token lifetime of precision). Native
  device grants carry no clock (attested, role-bound grants with their own lifecycle).
- **The MFA-reset rule (#66, #110; `accounts/mfa_reset.py`).** `reset(actor, person, reason, makerspace)`
  clears the authenticator, every passkey and the recovery codes, bumps `UserMFA.version`, consumes open
  challenges and ceremonies and revokes every session and device grant. Allowed for the platform
  superadmin always (the `/control/` user action "Reset two-step sign-in" behind the control step-up,
  Lane D's console surface, the host command `manage.py reset_mfa <user> --reason ...`), and for a Space
  Manager of the space ONLY when every elevated authority the person holds is in that space (no staff
  role elsewhere, no organization authority, no resource grant elsewhere) and the person is not a Space
  Manager. Otherwise `mfa_reset_not_allowed`. API: `POST admin/makerspaces/<id>/staff-roles/<membership>/
  mfa-reset {reason}` (route `admin-staff-roles-mfa-reset`, recent re-authentication, a strict route).
  Audited `auth.mfa_reset` (rule, reason, passkeys removed); `security_signals.mfa_changed(user, change)`
  fires after commit for every factor change (S-B connects the alert email).
  `manage.py staff_mfa_readiness` lists unenrolled elevated people per space with their grace end and
  reset path; nothing is revoked at deploy.

### Login risk and remembered devices (S-B)

- **Every door, one order.** Sign-in doors challenge a person whose factor proves the sign-in
  (`needs_challenge`) first; only a sign-in that would otherwise mint tokens at once is checked as unusual
  (`accounts/login_risk.py`). Google, Apple and GitHub challenge a person MFA is mandatory for (`required`
  AND enrolled) and complete at `auth/mfa/verify`, web and device alike; `issue_social_session` stamps
  PROVIDER proof only when the person is NOT required, so "an IdP sign-in skips local TOTP" is members-only
  (#62). The OIDC browser callback and the phone doors keep challenging every enrolled account. Staff
  device grants accept any primary method behind a verified factor (`authority_for_login`, the 0049
  trigger, and since accounts `0054` the `device_grant_account_context` constraint, which until then still
  demanded `login_method = 'password'` and turned a staff step-up from a Google, Apple, GitHub or phone
  device session into an IntegrityError).
- **Triggers (any one).** No valid remembered device for this person; the client's IPv4 /24 (IPv6 /64,
  #157) unseen for them in 90 days; `LOGIN_RISK_FAILURE_THRESHOLD` (3) failed steps naming the account in
  the last hour from any address (`login_risk_signals`: `user_login_failed` and `login_refused`, cache-only,
  fail open). S0 froze two network granularities, so the /16 and /48-/32 tiers of the lost plan are not
  built ([#165 auto]).
- **Step-up only for passwords.** Web and native PASSWORD sign-ins are stepped up; social, phone-code and
  passkey sign-ins only record the device (Q4). The step-up is the ordinary MFA challenge for an enrolled
  person, otherwise a `purpose: risk` challenge with `factors: ["email_code"]`: a 6-digit code mailed to the
  account email (`login_code_flow`: digest in the challenge `context` with `purpose`, `code_digest`,
  `sent_at`, `resends`; 10 minutes; `MFA_MAX_ATTEMPTS`; at most 2 resends via `POST auth/login-code/resend`,
  each replacing the code). It completes with `mfa_source=email_code`: never VERIFIED, never `mfa_method`,
  never staff proof, and it works with the platform two-step switch off. Wrong code: 400
  `login_code_invalid`. No email or no mail transport: the sign-in fails OPEN, audited
  `auth.risk_unverifiable`. The superadmin is never stepped up, only alerted (#66).
- **The switch only tightens.** `security.login_risk_check` and `security.remembered_device_days` are
  registry rows (strictest across the person's staff spaces; members get the platform defaults). The risk
  check's platform default is on, so a space cannot switch it off; the days only shorten.
- **Remembered devices (`accounts/device_memory.py`).** Web: the `sw_device` cookie, HttpOnly, with the refresh cookie's
  `AUTH_COOKIE_SAMESITE` (None by default, so split cross-site deployments keep it), `AUTH_COOKIE_SECURE`, `AUTH_COOKIE_PATH`, 400 days, value `signing.dumps({"d": <128-bit hex>},
  salt="accounts.device")`; native: the same value as `device_trust` on every device completion (password,
  social, phone, `mfa/verify`), sent back in `X-Device-Trust`. The table keeps only `KnownDevice.device_hmac`
  and a coarse label ("Firefox on Windows"). A row is created or slid forward only when a sign-in COMPLETES
  (`login_risk.record_success`); refresh and device grants never evaluate risk. S-C's auto-block bypass reads
  `device_memory.lookup` through `ip_guard.known_device_hmac`. A remembered device never skips a second
  factor (Q13).
- **Forgetting.** `GET auth/devices`, `DELETE auth/devices/<id>` (`auth.device_forgotten`). Every
  `revoke_authentication` (logout-all, password change and reset, not-me, account lifecycle) revokes all
  devices; a password change then restores the one device that made it.
- **Retention (`login_risk_retention`, inside the daily auth purge).** `KnownNetwork` 90 days after last
  seen, `KnownDevice` 180 days after its last sign-in, `WebAuthnCeremony` one day after expiry. Account
  deletion and purge delete every passkey, ceremony, grace, device, network and alert row of the person.
  The subject export carries the person's devices (label, dates), passkeys (name, dates) and networks
  (granularity and dates only), never a digest.

### Security alerts and "this wasn't me" (S-B)

- **Kinds.** `new_device` (a completed sign-in created a device row for a person who already had one; the
  first device is the baseline, [#165 auto]), `password_changed` (own change, reset confirm by code or
  link, the `/control/` reset action and password form, the admin reset service), `mfa_changed`
  (`security_signals.mfa_changed`), `lockout` (axes `user_locked_out`, at most one an hour). Platform mail:
  `makerspace=None`, stream `account`, events `security_*`, `persist_body=False`, in `EMAIL_MODULE_EXEMPT`
  (nobody opts out). The emailed sign-in code (`security_login_code`) is the same kind of mail with no row.
- **Delivery.** `security_alerts.create` writes the row with an unusable placeholder digest and queues
  delivery after commit; the Celery argument is the alert id only (inline on the free profile). Delivery
  mints the nonce, stores its SHA-256 and mails the link; the nonce never crosses the queue. Labels: the
  network (/24 or /64) and the device label are stored only until the mail is sent, then cleared; an unsent
  alert keeps them until its link expires (`SECURITY_ALERT_LINK_TTL_DAYS`, 14) and the row is deleted 30 days
  after that.
- **The link.** `/security/not-me#token=<signing.dumps({"a": id, "n": nonce})>`: a URL FRAGMENT, never a
  query. `POST auth/security-alerts/not-me {token}` has `authentication_classes=[]` (no cookie or bearer is
  read: CSRF-exempt by construction), throttle `security_alert_action`. In one transaction it runs
  `revoke_all_credentials(reason="account.not_me")`, forgets every device, `set_unusable_password()`, marks
  the alert used and expires every other outstanding alert, then requests a reset code through the ordinary
  recovery queue. No factor is removed; the answer lists who the MFA-reset rule lets reset two-step sign-in
  (`mfa_reset.superadmin`, `mfa_reset.space_managers_of`). Any refusal is 400 `security_alert_used`.
  Completing a password reset also expires every outstanding alert.
- **Changing one's own address (2263d; `accounts/email_change.py`, `docs/flows/change-email.md`).** `POST auth/email-change`
  needs recent re-authentication; `/confirm` needs the same person's own session (browser or approved app, never a personal
  token or connected app) and the link from the new mailbox, without a second proof. A taken address gets the SAME
  answer and audit row as a free one; only the mail differs. The link moves nothing until the same signed-in person
  confirms, then every session ends. A PROVEN old address gets an `email_changed` alert (`SecurityAlert.previous_email`)
  whose link brings it back BEFORE any reset code is requested. `expire_outstanding` never ends such a link for a
  reset or another alert, or an intruder could kill the owner's way back. Going back to an earlier address by any road
  counts as using its link: that link and every later alert end (`email_change_undo.returned_to`), and no new undo link is
  made. An address changed in `/control/` ends every open alert and session and mails both addresses without a link
  (`changed_in_control`). No other route changes someone else's address (decision 2307).
- **Audit.** `auth.security_alert_sent`, `auth.not_me_used`, `auth.login_risk_challenged`,
  `auth.login_code_sent|failed`, `auth.risk_unverifiable`, `auth.device_remembered|forgotten`; never an
  address, a code or a link. Every MFA, code and social refusal sends `security_signals.login_refused`
  (S-C's IP counter and the risk failure count listen).

### IP blocking, allow/deny rules and CAPTCHA (S-C)

- **Automatic blocks: one source, many accounts (#62, #157; `accounts/ip_guard.py`).** A failed sign-in
  counts once per (source, account) pair inside `LOGIN_IP_BLOCK_WINDOW_SECONDS` (900); when one source has
  failed against `LOGIN_IP_BLOCK_DISTINCT_ACCOUNTS` (10) different accounts it gets an `IPAutoBlock` for
  exactly `LOGIN_IP_BLOCK_SECONDS` (3600). The source is the IPv4 address (/32) or the IPv6 /64. One fixed
  length: an active block is never extended, no escalation, no decay. One person mistyping, however often,
  never blocks a space's shared NAT. Failures are Django's `user_login_failed` (every `authenticate`
  failure, the password door's unknown identifiers, the native door) and S-B's `security_signals.
  login_refused` once it exists (`ip_guard_signals.py` connects it automatically). A block reached inside a
  transaction is written by the middleware after the response, so a rolled-back sign-in cannot undo it.
- **Never counted:** an unparsable address, loopback, private (RFC 1918, carrier-grade NAT, IPv6
  unique-local; not `ipaddress.is_private`, which also swallows the public documentation ranges), link-local, a proxy hop (`REMOTE_ADDR` and the X-Forwarded-For entries the proxy count marks as proxies),
  and any request whose X-Forwarded-For chain is shorter than `TRUSTED_PROXY_COUNT`; the last logs
  `security.proxy_count_exceeds_hops` once per process. System check `accounts.W002` warns when
  `BEHIND_TRUSTED_PROXY` is on with `TRUSTED_PROXY_COUNT=0`. The client is resolved exactly as DRF
  throttles and axes resolve it (`config/client_ip.get_throttle_client_ip`).
- **Every per-IP limit counts an IPv6 client by its /64 (aud-security P2-F7).** `client_ip.install_network_idents`
  sets it once on DRF's `BaseThrottle.get_ident`, and axes keys on `get_axes_client_ip`. IP rules and a space's
  staff network keep matching the exact address (`get_throttle_client_ip`).
- **One wrong-guess budget (`accounts/secret_guess.py`, aud-security P2-F3 to P2-F5).** Every route that checks a
  password, or steps up with a code, carries `SecretGuessThrottle`: 20 wrong guesses an hour per signed-in account
  across all step-ups, 100 per account at the password doors from any network (the account's own remembered device
  still signs in), 5 per target account while linking accounts (then an ordinary `proof_failed`), and 300 per
  client network. The view's `guess_kind` picks the budget, never an access token sent along, and `sign_in_target.
  FIELD_BY_ROUTE` names the one body field each guarded route reads, so an extra field cannot point the
  remembered-device bypass at the caller's own account; a guarded route that is not listed gets no bypass. The
  network count slows down only unknown sign-ins and account linking (decision 2275): a signed-in person's step-up,
  the named account's own remembered device and a network under an ALLOW rule go on, and on a CAPTCHA route with
  Turnstile set up the CAPTCHA is asked first and lets a solver through. The per-account limits always stay. The
  doors' scoped rate limits (`DoorRateThrottle`) count the client network even when a token is sent. Failures arrive by `user_login_failed` and `login_refused`, so the IP guard and the unusual
  sign-in check see step-up and linking guesses too. `test_secret_guess_aud_security.py` lists the routes and
  refuses a new password comparison that is not on its list.
- **Privacy.** Counters, audit metadata and `IPAutoBlock.ip_key` are keyed HMACs; the raw network lives only
  on the block row (for the superadmin's list) and is deleted 7 days after the block ends with the row
  (`tasks_login_security`, daily; django-axes rows after 30 days). Auto-blocks never email anyone (Q14).
- **Rules (`accounts/ip_rules.py`).** Platform-global `IPAccessRule`s, edited only by the superadmin in
  `/control/` (*IP rules*, behind the control step-up; both models are in `GLOBAL_ADMIN_MODELS` and
  `CONTROL_AUTHORITY_MODELS`). ALLOW beats every DENY and every automatic block; DENY always applies, even
  to a remembered device. Rules are cached 60 s and the cache is dropped on every save and delete; a cache
  outage reads them from the database, so deny rules never fail open (the counters do). The form refuses a
  deny rule that covers the editor's own address unless an allow rule also covers it.
  `AXES_WHITELIST_CALLABLE` exempts only the platform superadmin's username from an ALLOW-listed address.
- **The guard (`LoginIPGuardMiddleware`, before `AxesMiddleware`).** It acts only on views with
  `login_ip_guard = True` (password, MFA verify/enrol, sign-up, reset, phone and social doors, OIDC and
  GitHub browser flows, the native device door, staff-invitation accept, account restore, merge start) plus
  `GUARDED_ROUTES` (the passkey sign-in routes and `admin:login`), never OPTIONS. Deny or auto-block →
  429 `ip_blocked` with `Retry-After` when the block ends; a new sign-in view must carry the flag.
- **Remembered devices (Q12).** A valid signed `sw_device` cookie matching a live, unrevoked `KnownDevice`
  bypasses AUTOMATIC blocks only, and only at the sign-in of the account it belongs to (`sign_in_target`
  reads the username, email, phone or challenge the request carries; a request that names no account is refused,
  aud-security P2-F6). Its own failures count per device and 10 in the window suspend the bypass.
- **Turnstile (`accounts/turnstile.py`; off until both keys).** For a request whose `Origin`
  is one the deployment verifiably serves (`passkeys.rp_id.is_trusted_origin`) the token must come from that
  page; when `TURNSTILE_HOSTNAMES` is set and does not list the page, it is asked all the same, for a token of a
  listed page, and the refusal names that page in `turnstile_page` (the sign-in screen links there). A forgotten
  page never switches the CAPTCHA off; `accounts.W011`/`W012` name it at start-up (aud-security r3 R3). **Leaving the `Origin` out, or naming one we do not
  serve, is no way around it (decision 2260):** the same rule applies, and the token must have been solved on
  a page of ours (`TURNSTILE_HOSTNAMES`, else the app and staff console hosts). One exception, because a
  phone app cannot show the widget: no `Origin` on a route the apps share (every CAPTCHA route but
  `WEB_ONLY_ROUTES`, the web password sign-in) is not asked; their password door is `auth/device/login`.
  On the CAPTCHA routes (password sign-in, sign-up, password reset, emailed-code requests) a token
  (`X-Turnstile-Token` header, or `cf-turnstile-response`)
  is required after `TURNSTILE_AFTER_FAILURES` failures from the source or for the account, always on a
  space's verified domain set to `always`, and, on a page of ours only,
  instead of the 429 for an auto-blocked source (a deny rule is never unlocked by a CAPTCHA). Server-side `siteverify` (3 s) checks `success`, `action` and `hostname`;
  refusals are 400 `captcha_required` / `captcha_failed` carrying `turnstile_site_key` and
  `turnstile_action`; `auth.captcha_failed` is audited once per source per window. Cloudflare unreachable:
  `TURNSTILE_FAIL_MODE=open` (default) lets it through. Native device doors are never asked (attestation is
  their proof). `/api/v1/config` publishes `turnstile_site_key` only when configured, and the SPA's CSP
  (`frontend/docker-entrypoint.d/40-web-analytics.sh`) adds `https://challenges.cloudflare.com` only when
  the frontend container has `TURNSTILE_SITE_KEY`.
- **Per-space rows (#128 C-2).** `security.captcha_on_sign_in` (off < after_failures < always) applies on
  the space's VERIFIED custom domain only and can only tighten the platform rule. `security.staff_ip_allowlist`
  applies at the staff surface check (`surface_policy._staff_admits` → `staff_network.assert_staff_network`),
  never at the shared sign-in door (one account per person; member features are never blocked): a route
  targeting spaces needs the client inside each targeted space's non-empty list, a space-less staff route
  inside every non-empty list across the person's staff spaces. Refusal is 403 `staff_network_refused`.
  The superadmin never reaches it (#110). Platform deny rules and auto-blocks stay global.
- **Breached passwords (#66; `accounts/password_breach.py`).** `BreachedPasswordValidator` is last in
  `AUTH_PASSWORD_VALIDATORS`, so every `validate_password` caller runs it (sign-up, change, reset and
  restore confirmation, invitation accept, admin-set passwords, the `/control/` reset form). Only the first
  five hex characters of the SHA-1 leave the server (`range/<prefix>`, `Add-Padding: true`, httpx,
  `PASSWORD_BREACH_CHECK_TIMEOUT_SECONDS`); padding rows (count 0) never match. Timeout, network error or a
  non-200 answer lets the password through. A refusal is the field's messages plus `code: password_breached`
  (`error_body`) and an `auth.password_breach_rejected` row naming the account, never an actor.
- **Host recovery.** `manage.py login_security --list | --allow <cidr> | --unblock <ip|all>` beside
  `axes_reset_ip` (an axes lockout) and `recover_superadmin`.
- **A superadmin without any second factor is helped only from the server (decision 2289;
  `accounts/superadmin_recovery.py`).** `recover_superadmin` is its only caller: no view, task or admin action. It
  refuses anyone but an active platform superadmin, clears every factor, ends every session and token, prints a
  30-minute one-time link and mails all superadmins. It never sets or shows a password, except in a restore's
  quarantine, where every password is gone. A platform account and a link without the `host` mark never go together.

### Passkeys and the relying-party ID (S-A)

- **Library.** py_webauthn (`webauthn==3.0.1`) with pinned `pyOpenSSL`, `pyasn1` and `pyasn1-modules`;
  `tldextract==5.4.0` reads only its bundled Public Suffix List snapshot (`suffix_list_urls=()`, no
  cache directory, never the network). Versions and licences are in `NOTICE`.
- **RP ID only from a verified origin (`accounts/passkeys/rp_id.py`).** A ceremony's origin is the
  request's `Origin` header and must equal `PUBLIC_APP_BASE_URL`, an entry of `PLATFORM_STAFF_ORIGINS`, or
  `https://<frontend_domain>` of a space whose custom domain is VERIFIED; anything else is
  `rp_id_unavailable`. The RP ID is that host, or `PLATFORM_DOMAIN_SUFFIX` without its dot for hosts under
  the suffix. An IP address or a public suffix (private PSL domains included) is never an RP ID: system
  check `accounts.E010` fails on a public-suffix configuration (`accounts.W010` warns for an IP).
- **Ceremonies (`passkeys/ceremonies.py`).** One `WebAuthnCeremony` per options call: 32 random bytes,
  the exact origin and RP ID, 5 minutes; consumed in its own transaction before verification, so a
  response is never replayed. Registration, sign-in and re-authentication require user verification; the
  second factor after a password prefers it. Attestation is `none`. Only credentials whose `rp_id` is the
  request's RP ID are offered or accepted; a sign-count regression fails like any other check. The user
  handle is opaque (no name, email or phone) and is not used for lookup (credential ids are unique).
- **Using them (`passkeys/services.py`, `assertion.py`; web, and native since decision 358 B).** Add, rename
  and remove need a person's own browser session or native device session (`native.assert_person_session`)
  with recent re-authentication (never a platform account or a verification-only session); at most 10.
  Adding or removing bumps `UserMFA.version` and ends every session; the calling browser gets a fresh one
  (a phone keeps its grant, `keep_grant`, and gets a new token pair; a new passkey proves itself), recovery codes are created
  when the account had none, and adding closes the staff grace. Passwordless sign-in (discoverable
  credentials, conditional UI) yields VERIFIED + `mfa_method=passkey`; staff are never locked out by the
  member-account switch. `begin_mfa`/`verify_mfa` serve the second factor of a password login (S-B's
  `mfa/verify factor=passkey` calls `verify_mfa`). `reauth/passkey` stamps the ten-minute window; a person
  with passkeys and no authenticator can no longer re-authenticate with a password alone
  (`passkey_required`). `begin_proof`/`verify_proof` let U-C's account-merge `credentials` method accept
  the source account's passkey (call them only after the source password matched).
- **Native ceremonies take no header (decision 358 B, `passkeys/native.py`).** On a device session (or the
  anonymous `auth/device/passkey/options|login` door) the RP ID is ALWAYS `PUBLIC_APP_BASE_URL`'s host (or
  `PLATFORM_DOMAIN_SUFFIX` under managed hosting) -- the domain the association files' `webcredentials` /
  `get_login_creds` bind the approved apps to -- and the expected origin comes from the ATTESTED app
  identity (grant or attestation challenge): iOS `https://<rp id>`, Android
  `android:apk-key-hash:<base64url SHA-256 of the signing certificate>` for EVERY active signer on the
  approved registration (an Android ceremony stores `android-registration:<id>` and
  `native.expected_origins` resolves the list at verification, so key rotation needs no app or grant
  change and a removed signer stops verifying; decision 361). Verification stays in `ceremonies.py`. Native passwordless sign-in consumes the attestation challenge first, then the ceremony
  against the origin recomputed from it, applies `assertion._may_sign_in`, and issues a MEMBER grant with
  `login_method=passkey` and a VERIFIED `mfa_method=passkey` session (`passkeys/native_login.py`); staff
  authority is the usual step-up. The second factor of a native password sign-in DOES offer a passkey
  (decision 361): `mfa_challenge_factors.offered` admits `passkey` for a device challenge whose attestation
  challenge or grant resolves a native scope (never a settings enrolment), and `begin_mfa`/`verify_mfa`
  scope the ceremony with `native.mfa_ceremony_scope` instead of the `Origin` header.
- **Association files on the suffix host (decision 361).** Under `PLATFORM_DOMAIN_SUFFIX` the RP ID is the
  suffix itself, so `mobile_associations.association_host_kind` serves both files on that host too (kind
  `suffix`: the shared links without the primary-host-only sign-in callbacks) and iOS `webcredentials` holds.
- **Who may use them.** `PlatformLoginMethods.passkeys_enabled` (fail-open read, default on) and the
  per-space `security.passkeys_allowed` (strictest across the person's staff spaces; off is stricter and a
  lock forces it off, #157) can only take passkeys away; a failed policy read refuses. Turning them off
  never deletes a passkey. `/api/v1/config` publishes `passkeys_enabled`.
- **Domain change.** Passkeys are bound to the RP ID they were created on. A credential on an RP ID the
  deployment no longer serves still counts for `is_enrolled` (no downgrade to "no factor") but is not
  offered. The makerspace admin payload carries `passkey_only_accounts` (people whose only factor is a
  passkey on the space's custom-domain RP ID) so the operator can warn them before changing the domain.
- **Audit.** `auth.passkey_registered|renamed|removed|login_succeeded|login_failed`; no key material,
  ids or labels in metadata.

## Row-level security backstop (release 2, lane L8; #75d, #120, #128 C-25, #163B)

**Postgres RLS is the backstop; Auth-module scoping stays mandatory.** Views keep scoping every query
through `rbac` (`scope_by_makerspace`, `scope_by_action`, ...). RLS exists for the query that forgets its
filter: inside a context bound to a makerspace, the database itself refuses to read or write another
makerspace's rows. Code lives in `apps/tenant_rls/`.

- **Which tables (generated, never a hand list).** Every model with an ownership predicate in
  `backup.slice_rows.SLICE_ROW_SPECS` (all data_export datasets plus the staff credentials a lossless slice
  carries), plus every other model with a concrete foreign key to `makerspaces.Makerspace`.
  `tenant_rls.scope_registry.EXEMPT` is the closed list of deliberate exceptions, each with a reason: the
  `Makerspace` root itself (directory, servability and lifecycle are read platform-wide) and the L25
  fixed-role map. **A lane that adds a classified model needs nothing else**: the next `migrate` polices it.
- **How.** `ENABLE` + `FORCE ROW LEVEL SECURITY` and one permissive policy `spaceworks_rls_tenant` per table
  (`FOR ALL TO PUBLIC`, same `USING` and `WITH CHECK`), compiled by `tenant_rls.policies` from the predicate:
  a one-hop path compares the column, a longer path is an `EXISTS` join to the makerspace column; a row whose
  every owner path is NULL is a platform row and stays visible. A longer path with a nullable link after the
  first (the last link, or an intermediate one, which is then LEFT JOINed) counts a chain ending at NULL as NULL too: the account ledgers reached through
  `accounts.User.staff_makerspace_id` (session markers, blacklisted tokens, MFA, re-authentication, device grants)
  of a person or the superadmin are platform rows, exactly as `accounts_user`'s own policy admits them. Without
  this an enforcing database answered every tenant route with "This session has been revoked." (#194 VPS boot).
  Applied by an idempotent `post_migrate` step
  (`tenant_rls.sync`, also `manage.py rls_sync`); each policy carries a fingerprint comment, so unchanged tables
  cost one catalog read. A table the migrating role cannot alter is reported, never fatal. Lane D scratch
  databases (`spaceworks_dump_*`, or holding `spaceworks_scratch_identity`) are not policed: their data-only
  restore COPYs as the owner, which FORCE would refuse.
- **The GUC contract** (`tenant_rls/sql.py`), set per statement and transaction-locally only:
  `app.rls_bound` (`on` when bound; anything else is OPEN and admits every row), `app.makerspace_id`
  (comma-separated bound ids), `app.rls_capability` (a registered capability name; admits every row),
  `app.rls_mode` (`enforce` | `report`). Every bound statement is sent as one string whose first statement is
  `SELECT set_config(..., true)` for the four names (`tenant_rls/wrapper.py`), so nothing is ever left on a
  pooled server connection: safe under `CONN_MAX_AGE > 0` and transaction-mode poolers. Leaving a binding inside
  an open transaction resets the four values; a failed reset closes the connection (or marks `atomic` for
  rollback). Transaction-control statements are never prefixed; server-side cursors get a separate statement
  (session-level under autocommit) that is reset when the binding ends.
- **Where bindings come from** (`tenant_rls/boundary.py`; the innermost wins). HTTP
  (`TenantRlsBoundaryMiddleware`, LAST in `MIDDLEWARE`, bound in `process_view`): `/control/` binds
  `platform_console`; a URL name in `ROUTE_CAPABILITIES` binds its capability; a route that
  `origin_scope_routes.authoritative_route_resolution` maps to its makerspace(s) binds that tenant scope;
  anything else stays open (rollout stage 1). Celery: `TASK_CAPABILITIES` by task name, else a `makerspace_id`
  argument binds that tenant, else open. Scheduled sweeps: every `tenant_migration.gate_runtime.fanout_tenant_write`
  tenant is bound to that tenant. Code may bind explicitly with `tenant_context(ids)` / `capability_context(name)`.
- **Capabilities are a closed registry** (`tenant_rls/capabilities.py`): `public_directory`, `platform_console`,
  `platform_reports` (Lane D platform-wide pages), `backup`, `per_space_restore` (B2 re-links other spaces'
  inbound rows, #113), `notification_fanout`, `tenant_migration`, `collaboration` (cross-space event and series
  co-hosting). Each is attached to exact route names or task names only; every use is audited as
  `rls.capability_used` (sampled: first per capability and path per process, then 1 in 500; path and actor kind
  only); `tests/tenant_rls/test_cross_tenant_paths.py` pins all three tables. Adding one is a reviewed act.
- **PostgreSQL client tools.** `backup.postgres_client.run_client` sends every data `pg_dump`
  `--enable-row-security` (pg_dump otherwise refuses policed tables); a tool session is never bound, so the dump
  is complete. No `PGOPTIONS` is sent (managed transports refuse inherited startup options).
- **A0 role contract and modes (C-25; the app always starts, #41/#42).** `tenant_rls/role_contract.py` reads the
  runtime role: superuser or BYPASSRLS gives `inactive` (Postgres never applies a policy); owning policed tables
  gives `report` (every row stays visible; the first out-of-scope row per transaction raises a NOTICE that becomes
  a sampled `rls.report_only_violation` audit row); otherwise `enforce`. `TENANT_RLS_MODE` = `auto` (default),
  `enforce`, `report` or `off`. `inactive` and `off` send nothing at all, so a superuser test run behaves exactly
  as before. `/control/` > Row-level security shows the mode, the contract, coverage and the registry; checks
  `tenant_rls.W001` (missing or stale policies) and `W002` (not enforced) are warnings, never errors.
- **Guards.** `tenant_rls.E001` (static, every run) fails when a scoped model's predicate cannot be compiled.
  `manage.py rls_status --strict` exits non-zero unless every scoped table is policed and the mode is `enforce`.
- **Forcing it on in tests and the release regression.** `TENANT_RLS_PROBE_ROLE=<role>` makes every bound
  statement `SET LOCAL ROLE` to that narrow role (created and granted by `rls_sync`), so a superuser test run
  enforces. Never set it in production. The full regression with it set runs once, in the release phase.
- **L25 seam (#163B, per-space read-only analytics login).** Never rely on GUCs for a login that runs its own
  SQL: it could `SET` them. Make the login a member of the NOLOGIN group role `spaceworks_rls_fixed`, add a
  `tenant_rls.FixedRoleScope(role_name, makerspace)` row and rerun `rls_sync`: every table then also gets the
  RESTRICTIVE policy `spaceworks_rls_fixed TO spaceworks_rls_fixed`, which limits members to their fixed space
  (platform rows excluded) whatever settings they send, read through the SECURITY DEFINER
  `spaceworks_rls_fixed_scope(current_user)`. Grant it EXECUTE on the `spaceworks_rls_*` functions (managed
  installs revoke function EXECUTE from PUBLIC). The login must own nothing and hold no BYPASSRLS.
- **Rollout.** Stage 1 (L8) binds tenant-addressed routes, per-tenant tasks and sweeps, and the registered
  paths. Narrowing the open remainder (actor-scope binding for non-addressed authenticated routes) is a later
  stage, and each step needs the forced-on regression first.

## Per-space key rotation (release 2, lane L8; #120, #128 C-26, #77)

- **From `/control/` only** (Makerspace > Keys): superadmin, recent re-auth, audited in the space so its managers
  see it; `GET admin/makerspaces/<id>/security/key-events` (MANAGE_MAKERSPACE, read-only) lists the jobs. There
  is no Space-Manager key API and no sovereign broker: the platform key always works.
- **The prefix `pii:gcm:v1:` proves nothing: anybody can type it.** `encryption/look_alikes.py` decides. Mapped writes
  refuse such text (`ReservedText`, 400 `reserved_text`); rows the system composes (`COMPOSED_LABELS`) get one leading
  space. A stored one is text only where no key of the space can have written it (`KeyHistory.never_sealed`); columns
  that are always sealed, and any value a key could have written, also a damaged one, still fail closed: read as
  text, the next save would seal the damage. Moving a space follows the same rule. Account names are copied into
  such columns, so forms refuse this text and older names load with an apostrophe in front
  (`accounts/account_names.py`). A new key skips a number that
  stored text names (`key_references.next_version`), and a one-space backup records the space's key versions.
  Read stored values with `open_value`, not with `is_envelope` plus `decrypt`.
- **Master key rotation (decision 2212):** `rewrap_pii_keys` re-wraps every space's DEKs, disabled ones included,
  and says when `PII_MASTER_KEY_PREVIOUS` can go; until then `LocalMasterKeyBroker.unwrap_dek` reads with either key.
  A DEK version is disabled only when `key_references.reference_to` finds no stored value or history that needs it;
  a new place that embeds envelopes outside a mapped column belongs in its `HISTORY_FIELDS`.
- **A retired DEK version is normal (decision 2245):** readiness, health and restore validation skip a disabled version
  unless a stored value names it. A kept one-space backup does not keep a version enabled: its row is never deleted and
  is re-wrapped. Before the preview answers and before a restore writes, every archived value that comes back
  (`key_references.envelopes_in`) is opened with the live key of its version (decision 2281): a version number is not
  proof, since an older full restore can reuse it. Retired versions then go back to rotated
  (`encryption.dek_reopened`); a wrapping that does not open is `archive_key_unavailable`, a missing or different key
  `archive_key_mismatch`.
- **Rotation and emergency re-key** (`encryption/rotation.py`): `rotate_dek` makes a NEW DEK version the write key
  at once (every process reads the ACTIVE row before encrypting), then a `KeyRotationJob` re-encrypts the space's
  envelopes to it in the background and disables each old version once nothing references it
  (`rekey_finish.version_referenced`). Immutable programme history (`IMMUTABLE_LABELS`), birth-date source
  evidence and any guarded column are never rewritten: that version is *retained* (still unwrappable), never
  disabled, and listed on the job. The emergency form also tells the space's Space Managers (console notice and
  `api_access` email: `emergency_rekey_started|completed|failed`). Archives stay readable: each carries its own
  wrapped copy of every DEK version under the platform key.
- **Background work** (`encryption/rekey_tasks.py`, beat `advance-key-jobs` every minute, heavy, X-7): bounded
  chunks inside `fanout_tenant_write` (source gate and RLS scope), idempotent (rows already on the target version
  are skipped), retried, failed after 5 attempts (`encryption.key_job_failed`), one running job per space
  (DB-enforced), progress on the job row.
- **Per-space search key** (`encryption/search_keys.py`): HMAC(`PII_SEARCH_HASH_KEY`, space, version, salt). A
  space without one keeps the deployment key (rows have `space_key_version = NULL`). Rotation makes a BUILDING
  key that writes use at once; search consults building and active (and the deployment key until the first
  activation); the job re-indexes the space, then activates it and retires the previous one
  (`encryption.search_reindexed`). Event registration email hashes and account email lookups stay on the
  deployment key.
- **`public_api_key` rotation** (`encryption/publishable_keys.py`): a new key at once; the previous one is accepted
  for `PUBLISHABLE_KEY_ROTATION_GRACE_HOURS` (72) through `RetiredPublishableKey`, then refused. Audited with key
  fingerprints only.
- **Audit actions:** `encryption.key_rotated`, `encryption.key_rotation_completed`,
  `encryption.emergency_rekey_started|completed`, `encryption.search_key_rotation_started`,
  `encryption.search_reindexed`, `encryption.key_job_failed`, `makerspace.public_api_key_rotated`,
  `rls.capability_used`, `rls.report_only_violation`. None of the new rows (jobs, salts, retired browser keys,
  fixed roles) travels in a dump or an export.

## Per-space analytics (release 2, lane L25; #163B)

Code: `apps/analytics/`. Module `analytics` (Reports group, off by default, owner-approved new key);
RBAC action `view_analytics`. The view list and its version are in [analytics-views.md](analytics-views.md).

- **A login reads curated views, never tables.** A space login is a NOLOGIN-group member that owns
  nothing, holds no `BYPASSRLS`, is read-only by default and has no grant on `public`. It is a
  member of exactly one reader role, which holds `USAGE` and `SELECT` on the views of
  `spaceworks_analytics` only. The platform login reads `spaceworks_analytics_platform` instead.
- **Row-level security on top of L8 (the seam).** A space login joins `spaceworks_rls_fixed` and is
  pinned by a `tenant_rls.FixedRoleScope` row. Its views are owned by a NOLOGIN owner role that is
  itself in `spaceworks_rls_fixed`, so L8's RESTRICTIVE fixed-role policy applies to every table a
  space view reads, with `current_user` = the login. Every space view also filters on
  `spaceworks_rls_fixed_scope(current_user)`, the `analytics` switch and servability. Lookup views
  (`members`, `machine_types`) read platform rows the fixed policy hides; they are owned by the
  platform view owner, so that explicit filter is their scoping. All views are `security_barrier`.
- **The migrating role never inherits a view owner.** On a non-superuser owner it holds the owner
  roles `WITH INHERIT FALSE, SET TRUE` (PostgreSQL 16+), so the fixed-role policy can never apply to
  the role that owns the tables. Views are dropped with their schema (the schema owner may drop it).
- **Roles are tagged per database.** Owner and reader roles end in a hash of the database name, so a
  login made for one database holds no grant in another on the same cluster.
- **No secrets, evidence or contacts in any view; PII masked unless allowed.** Only `members` carries
  a name and an email, NULL unless the space turns `show_member_details` on, and always NULL on the
  platform. Every other view names a person by `member_id`. Payments views are amounts only.
- **Derived objects.** `analytics.db_sync` (post_migrate, also `manage.py analytics_sync`) builds the
  roles, schemas, views and the SECURITY DEFINER `spaceworks_analytics_admin.ensure_login` /
  `drop_login`, fingerprinted and never failing a migrate; `pre_migrate` drops the views before a
  migrate that changes the schema. Hosts whose owner cannot create roles are skipped and the console
  reports "not available on this hosting". Scratch (Lane D) databases are skipped.
- **The runtime never makes roles itself.** It calls the two functions, granted only to the runtime
  role from `SPACEWORKS_RUNTIME_DATABASE_URL` and L8's probe role. They refuse any name that is not
  this database's login pattern for that exact space, and take a SCRAM-SHA-256 verifier computed in
  the app, so the clear password never reaches the server or its statement log.
- **Credentials.** The embed secret and the login password are Fernet ciphertext
  (`makerspaces.secrets`). The password is returned once (create, rotate) and never again; the
  secret is write-only. Nothing logs either. A deleted connection (module or space purge) drops its
  login after commit.
- **Embedding.** HS256 tokens signed server-side for one listed dashboard, no parameters, ten-minute
  expiry; the secret never reaches the browser.
- **Authority.** Viewing needs `view_analytics` (implied by `manage_makerspace`; organization-
  grantable). Login, secret, dashboards and the PII switch are the space's own Space Manager or the
  superadmin (`rbac.is_space_manager_identity`). The platform connection is superadmin-only. Module
  off: every per-space route is 404 and the space views return no rows; data and login are kept.
- **Audit.** `analytics.credentials_viewed`, `connection_updated`, `login_created`, `login_rotated`,
  `login_revoked`, `dashboard_viewed`; metadata never carries a URL, secret or password.
- **Grafana (decision 263) shares the row, the login and the views.** `provider` (metabase |
  grafana | both, default metabase) hides the other tool's viewer and embeds. The service-account
  token is Fernet ciphertext, write-only, and is decrypted only to call THIS scope's Grafana
  (`grafana_client.fetch`: no redirects, no proxy env, size and time caps, a space's host must
  resolve to public addresses unless `GRAFANA_ALLOW_PRIVATE_HOSTS`; the platform may be private).
  The provisioning bundle names only this scope's login and schema, reads curated views only (no
  payout view), carries one panel set per area whose module is on, and its password is always a
  placeholder; the browser may fill it only from the once-shown create/rotate response. Embeds are
  public-dashboard URLs or server-rendered PNGs, only for uids listed on this scope's row. Audit:
  `analytics.grafana_*` (credentials viewed, connection updated, token created/rotated/revoked,
  connection tested, bundle downloaded, dashboard viewed), never a URL or token.
- **Unowned lookup rows follow the login's own space (263 isolation pass).** Built-in machine
  types are listed only while the login's space has `analytics` and the area switch on, so a space
  with the module off sees no row in any view.
- **Neither connection travels.** Both models are omitted from exports and tenant dumps.

## Settings authority (release 2, lane L17; #101, #128 C-11)

- **One write gate.** Every module setting is written through
  `makerspaces.settings_authority.assert_setting_write(actor, makerspace, module, key)`, never a
  bare `manage_makerspace` check. It raises a typed 403: `setting_not_delegated` or
  `setting_locked`. `domain_settings.py` and `loan_policy_settings.update_loan_policy` are
  adapters on it: every key a request changes is authorized **before anything is written**, and
  the whole request is refused if any key is.
- **Order of the rules.** (1) The Space Manager (`manage_makerspace`, the superadmin included per
  #115) edits every setting; a lock never binds them. (2) Security settings stay outside the layer
  (only the space's Space Manager or the superadmin, through `security_settings`, #111 Q10/Q11);
  finance settings (`payments.*`, `charges.*`, `billing.*`, `finance.*`, `tax*`, and the modules
  `payments`/`charges`/`billing`/`finance`/`tax`) are Space-Manager-only and never delegable.
  (3) A delegated editor must hold the module's manager action
  (`settings_authority_registry.MODULE_MANAGER_ACTIONS`: events → `manage_events`, bookings →
  `manage_bookings`, machines → `manage_machines`, inventory → `edit_inventory`; the Event Manager
  gets the events grant like anyone, C-11c). (4) A live Space Manager lock on the key refuses with
  `setting_locked` — the fixed exception included. (5) **Fixed exception (C-11d):** the Inventory
  Manager always changes rental timing (`default_loan_days`, `loan_renewal_mode`,
  `loan_max_renewals`, `loan_renewal_days`, `loans.renewals`, `rental_timing`) without a grant.
  (6) Otherwise a live **per-person** grant (C-11a) for the module is required; for `machines` the
  holder's machine types must also cover every machine in the space (machine settings are
  tenant-wide).
  Precedence overall: platform security lock > Space Manager > module manager.
- **Grants and locks are append-only.** `ModuleSettingsGrant` / `ModuleSettingLock` rows are never
  edited or deleted (model guard); they end once (`revoked_at`/`released_at` with the actor) and
  the next period is a new row. One live row per (space, module, person) and per (space, key),
  enforced by partial unique constraints. Only the Space Manager writes them
  (`settings_authority_writes`), and a grant goes only to a person holding that module's manager
  action who is not already a Space Manager.
- **Upgrade, not policy.** `makerspaces/0111` granted every person who could edit a domain's
  settings before release 2 (an active membership or active organization grant holding the domain
  action, without `manage_makerspace`), audited `settings.grant_created` with `via=migration`.
  **New spaces start with no grants.**
- **Audit.** `settings.changed` per key (`module`, `key`, `from`, `to`, `via` =
  `space_manager|module_grant|fixed_exception`, `grant_id`), `settings.grant_created|revoked`,
  `settings.lock_created|released`. The grant/lock id meta paths are REMAP edges
  (`tenant_migration/audit_references_meta_r2_l17.py`).
- **Extending it.** A lane adding a delegable setting appends `(module, key)` to
  `EXTRA_SETTING_KEYS`; a role that edits some keys without a grant (the Shop Manager, L22) appends a
  `FixedException`. Both are rows-only hot registries.
- **API.** `GET/PUT admin/makerspace/<id>/settings-authority/grants` (Space Manager; GET also lists
  the eligible people per module, PII-masked for a superadmin without a window),
  `GET/PUT …/locks` (Space Manager), `GET …/effective` (what the caller may edit, per module and
  key; only modules the caller manages).

## Public stats page (release 2, lane L26; #170)

- **One builder, one projection.** `inventory/public_stats.build_public_stats` assembles the page
  from the Settings › Public stats group (`makerspaces/public_stats_settings.read_config`); the
  view serves it from a 60-second per-space cache (`inventory/public_stats_cache.py`) whose key
  fingerprints every switch the payload depends on, and saving the group also deletes the key.
  The legacy keys (`machines`, `printing`, `hardware`, `current_loans`) keep their shapes and
  are `null` while their section is hidden. The page 404s while `public_stats_enabled` or
  `public_site_enabled` is off, **or when no section is left to show** — so a space whose modules
  and editions hide every chosen section still has no page, exactly as before #170.
- **Every section follows its module and its edition surface** (`public_surface_available`):
  events → `events`; machines → `machines`; printing → `machine_service` (340b); lending
  → `public_inventory` + `public_inventory_enabled`; community → each of `membership`,
  `bookings`, `presence` gates its own count, and the section hides when all three are off. Off
  hides; data is kept.
- **Events come only through the listing gate.** `events.website_visibility.listed_q` (public,
  page live, LISTED) and never `registration_audience=invite`; drafts and cancelled events never
  count. The upcoming list carries the public card fields only (token, title, dates, cover URL).
  Attendees are checked-in (`ATTENDED`) registrations of those listed events, as a count.
- **Counts are suppressed below 3, zero included.** `public_stats_period.suppressed` returns
  `{"value": null, "suppressed": true}` for 0–2 so "fewer than 3" never tells 0 from 1 or 2.
  Every count in the events, community and period figures and in the headline goes through it;
  hours are not counts. The legacy section payloads are unchanged.
- **Names never appear,** except the pre-existing Space Manager opt-in for borrower names in
  `current_loans` (#80, "Publishing a borrower's NAME is opt-in" above), which #170 leaves as it
  was: every new section is counts only.
- **The period is fixed by the space** (no visitor parameter): month, year, all or fy, on the
  space's own wall clock; `fy` uses `makerspaces.financial_year.fy_bounds`. Counts of things that
  happened (events held, bookings, check-ins, loans, hours) stop at now.
- **Settings authority and granular visibility.** Page-wide controls
  (`public_stats.enabled|sections|period|headline|tv_mode_enabled|tv_refresh_seconds`) remain
  Space-Manager/superadmin-only `public_site` settings. The canonical 29-widget catalogue in
  `makerspaces/public_stats_catalogue.py` owns every existing metric, tile, list and detail.
  `public_stats.visibility.<id>` keys use inventory/events/machines/bookings ownership;
  other community/person counts remain SM-only. All edits go through L17: actual manager
  action, per-person grant and lock, including combined roles. Machine settings still require
  type coverage of every machine. Locks never bind the Space Manager/superadmin.
- **Retained JSON and server projection.** `Makerspace.public_stats_config` stores visibility
  overrides; omitted keys default visible. Widget/source off removes all its public data,
  metric and headline representations without deleting records, resetting intent or enabling
  another source. Scalars/details become null and lists empty; public `visibility` tells the
  client to hide their widgets. All-hidden sections disappear, and no visible sections is 404.
  Existing suppression and the independent borrower-name opt-in remain unchanged.
- **Atomic field contract.** GET returns `capabilities.settings|visibility` decisions including
  editable/locked/can_lock/code/via and source availability. Legacy `can_edit` remains page-wide.
  PATCH sends changed fields; compatible PUT retains omitted visibility. Every submitted key,
  even a no-op, is checked before mutation; one unauthorized/locked key refuses all changes.
  Writes merge under the makerspace row lock and audit `settings.changed` per key/owner/grant.
  Only L17-registered delegated keys have `can_lock=true`. Cache fingerprints include the JSON.
- **Deep lending gates.** Lending follows canonical public-catalogue publication, edition,
  module and `loans.enabled` checks. Workflow-backed current loans, popularity and loan period
  figures also require `request_workflow`; when only it is off, eligible product counts/lists
  remain available and request history is neither built nor published.
  Current loans and popular items include only public items with exact counts enabled.

## Pricing: paid and free everywhere (release 2, lane L15; #84, #85)

- **One resolver.** Every chargeable seam and every price preview calls
  `apps.payments.pricing.quote()`; no module computes a price on its own (L12, L6, L22 call it and
  add their component to `pricing/components.py`). Preview = charge: a submit that carries the digest
  it was shown is refused with 409 `price_changed` and the new quote when the price moved
  (`pricing.verify_digest`); never charge more than was shown.
- **The quote is frozen.** The charge stores it once in `Payment.pricing_snapshot` (net of tax; L5
  freezes tax on top). A booking awaiting approval freezes its quote at request
  (`Booking.pricing_snapshot`, insert-only) and approval charges exactly that (#159); only a
  pre-#159 request falls back to the approval-day quote, audited `booking.price_quoted_at_approval`. The model refuses a change and a Postgres trigger backs it. Ids inside the
  snapshot are source-local history, never live references.
- **Required money seams are atomic; only the provider rail is best-effort.** Dues, staff-term and every other debt seam writes its `Payment` (or `record_free` row) inside the caller's transaction, so the debt commits or rolls back with the action that raised it. Only the optional online rail (`create_checkout`, scheduled on commit) may fail, and it fails safe: it logs and leaves the pending debt payable offline. A public submit response reports what was recorded (`amount_due`, `currency`, `pay_online` on the booking response), never the client's own quote.
- **No second ledger.** The pricing tables (`PricingDefault`, `PricingDefaultLine`, `PriceOverride`,
  `PriceDiscount`, `LoanFeeWaiver`) hold configuration and waivers only; money owed is one `Payment`
  per charge through `create_payment`. A total of 0 raises NO `Payment`; a priced charge that came to
  0 is audited `charge.free_by_pricing`.
- **The free default.** With nothing configured every new component is free and the release-1
  price columns still apply, so `charges.pricing` on with an empty rate card charges exactly what
  release 1 charged; off, only those columns apply. 0 or empty on an item means inherit (A13).
- **Precedence per component:** the item's own price column above 0, then a `PriceOverride` (Free or
  Custom; inherit is no row), then the machine type's price row (machines), then the space rate card
  (a Free area resolves to 0). A custom deposit or room price is written to the item's own column, so
  the item form and its price card can never disagree. Overrides are four real FKs (CASCADE with the
  item), never a polymorphic id.
- **Discounts:** one best automatic rule (all members, a plan's members by their ACTIVE plan, or one
  member), then an event promo code; nothing else stacks, no line below 0, rounding half-up per line
  after the cap. Deposit, late, damage and lost are never discounted unless a rule names them. Rules
  are archived, never deleted (model + trigger); Space Manager only.
- **Waivers never move money.** A waiver is append-only (model + trigger) and undone only by a
  revocation row. Pending covered charges become `waived` through `reconciliation.waive`; a PAID one
  is never reversed -- it opens a `fee_waived` refund case for staff approval (#59). The deposit is
  never waivable. A switched-off `loans.fee_waivers` hides the tool; written waivers keep applying.
- **Damage/lost charges need the return photo:** an amount above 0 requires the `ReturnEvent` whose
  evidence recorded the accountability row (`return_photo_required`); one charge per row ever
  (`charge_exists`); `return_request` authority (handover roles included).
- **Rental timing sticks to the loan.** Read at issue; an `at_return` loan records
  `loan.rental_deferred` on its audit trail and is charged at close for the actual days. A timing
  change applies only to loans issued after it. Every issue path (reviewed, direct, kiosk,
  self-checkout) runs `loan_payments.on_request_issued` post-commit; a deposit never blocks a direct or
  kiosk handout.
- **Authority:** area rate cards through `assert_setting_write` (`pricing.<domain>` keys; the SM or the
  module manager with its grant); rental timing also the Inventory Manager's without a grant (C-11d,
  SM lock applies); discounts and the currency are finance settings (SM only); per-item prices
  belong to whoever edits the item (machine scope included). The public quote reads only publicly
  shown items and never returns hidden counts, storage, box, QR or requester data.

## Price-drop refunds and prepaid-job difference cases (release 2, lane L24; #163A, #171)

- **Nothing refunds automatically.** A price LOWERED after payment opens a `price_drop`
  `RefundCase` per paid, not-yet-used item; a prepaid machine job that costs less than its quote
  opens a `quote_difference` case; a member cancelling a prepaid job before it starts opens a
  `job_cancelled` case. Every one goes through `add_due_share` (one active case per charge, R1:
  an open case grows instead) and waits for a staff decision. Money moves only on approval.
- **Who decides.** A difference case (`price_drop`, `quote_difference`, or any case carrying an
  L24 share) is approved or declined by the Space Manager or a finance admin (`view_finance` AND
  `record_payment`) -- `payments/price_drop/approval.require_decider`, called from
  `services_refund_decisions._lock_case`; the area managers who decide cancellation cases cannot.
  `job_cancelled` is decided like a staff cancellation (subject authority, machine scope).
  Approving a difference case never ends a membership term.
- **The frozen quote decides; a rise charges nothing.** Items are re-priced under the price just
  saved with the inputs of their frozen quote (bookings: `booking_quote`; jobs: `quote_preview`
  with the quote's minutes, material and machine; tickets: L6's `paid_ticket_price` and the order
  line's `unit_amount`; terms: the term's frozen `price`). Only a LOWER price finds anything. The
  difference is rounded down, capped at the refundable balance, and scaled onto the charge (tax on
  top; a promo seat gets its promo share). An item's baseline is lowered by every earlier L24 share
  (declined ones included), so a repeat save offers nothing and a second drop only the rest.
- **One seam, preview = save.** Every price save calls `price_drop/triggers.py` inside its own
  transaction after writing the price. `?price_drop_preview=1` on those endpoints runs the same save
  and rolls it back (`price_drop/preview.previewable`), so the preview and the cases cannot
  disagree. One `pricing.price_drop_refunds_opened` audit row per save names the cases.
- **Switches.** `charges.price_drop_refunds` (default off) gates the price-drop cases, the preview
  (404 when off) and the one relaxation of the L6 ticket freeze: a SOLD fixed-price ticket may be
  LOWERED (never raised) while it is on. The #171 job cases are always on wherever machine charging
  (`charge_tracking_enabled(space, "machines")`) is on. A cancelled prepaid job's still-PENDING
  charge is voided instead (nothing will be made).

## Folded modules: maintenance, To-Buy, warranty and repairs per parent (#97, #128 C-9/C-8/C-10)

- **The `maintenance` and `procurement` module keys are retired.** Their surfaces, and warranty,
  are capabilities under each parent (`capability_definitions_r2_l17.py`): `machines.maintenance`,
  `machines.tobuy`, `machines.warranty`, `inventory.tobuy`, `inventory.warranty` (parentless
  inventory family), plus `machines.repairs|issue_reporting`,
  `inventory.maintenance|repairs|issue_reporting`, `bookings.room_maintenance|room_repairs|
  issue_reporting`, built by L16 (see [Repairs and technicians](#repairs-and-technicians)). Rooms have no To-Buy or
  warranty switch in release 2 (#137 Q-C3). Do not reintroduce the old keys; new features join
  their parent as capabilities (#97).
- **A switch-off is a 404, not a 400.** Folded routes gate through
  `makerspaces.folded_capabilities.require_capability*` (NotFound, `code=capability_disabled`);
  since #183B every module and capability guard does the same: `makerspaces.guards.SurfaceOff`
  (`code=module_disabled|feature_disabled`, plus the `module`/`feature` key). Never raise a 400 for
  an off switch, and catch `SurfaceOff` (not `ValidationError`) where a caller turns it into a form
  error or a skip. Off means no surface, no report entry, no notification, no scheduled task, no
  reminder, no alert, no low-stock draft; rows are kept. New scheduled tasks are mapped in
  `operations/cloud_jobs/task_sources.py` and new notification events in
  `integrations/notification_catalog_sources.py`; guard tests refuse an unmapped one.
- **One list, two switches.** A To-Buy row's `kind` is its domain (`printing` → `machines.tobuy`,
  `hardware` → `inventory.tobuy`); `procurement.access.scope_items` hides a switched-off stream and
  creation refuses it. A warranty follows its host (machine → `machines.warranty`, asset →
  `inventory.warranty`). A machines switch never hides inventory rows, and the reverse.
- **App availability is part of the switch.** `FeatureDefinition.app_label` names the separable app
  a capability gates; `configuration_feature_enabled` reads a tombstoned app as off.
- **Reports read the same switches.** `ReportDefinition.required_modules` entries may be module
  keys, capability keys or an any-of pair (`inventory.tobuy|machines.tobuy`); every enforcement
  site goes through `operations/report_sources.py`. `maintenance` and `procurement` remain report
  **coverage areas**, never module keys.
- **#87 completion.** Ticking a capability in the `/control/` matrix ticks its parent and every
  module and feature it `requires_*` (transitively); unticking a feature unticks the features built
  on it, reported, never silently re-ticked (`admin_capability_completion.complete_selection`).
- **Purge (C-8).** Switching off keeps the data; the separate superadmin `/control/` action
  (`capability_purge`, `capability_purge_plans`) needs the stored switch off, a recent
  re-authentication, the key typed back, shows a preview, deletes one parent's rows only and is
  audited `makerspace.capability_purge_started|capability_purged` in the space's own log.
- **Module switches (C-10).** The Space Manager installs and uninstalls modules from the console
  (`admin_api/views_modules.py`, data kept); on the managed platform a module whose dependency
  closure carries a fair-use limit (`module_switch_authority.LIMIT_GATED_MODULES` with a non-null
  `resource_limit`) is installed by the superadmin only. Every purge stays superadmin-only. The
  generic makerspace PATCH still refuses `enabled_modules`.

## Repairs and technicians

Release 2 lane L16 (#93, #94, #98, #100, #102, #103, #128 C-3/C-4/C-5/C-6b/C-9, #137 Q-T1–Q-T3). Code:
`apps/maintenance/repairs/` (an internal package of the `maintenance` app, #97).

- **One repair model.** A reported issue (`IssueReport`) is linked, when staff triage it with the
  area's `*.repairs` switch on, to L12's single `maintenance.WorkOrder` for its subject (machine,
  item, unit or room). Never add a second repair/job table: starting and fixing an issue move the
  work order through `work_orders.move`, so a fixed machine repair also writes the immutable
  `MaintenanceLog`. `*.repairs` requires the area's maintenance switch for that reason; reporting
  (`*.issue_reporting`) works alone as notify-only, and a manager then fixes, closes or rejects it.
- **Who reports.** Only the person who used the thing: the borrower of that loan, the booker of
  that booking, the owner of that machine job (`repairs/reporting.py`). An account-less borrower
  or guest booker proves their email with the borrow-request code first (`consume_code`, before
  any eligibility answer, so an unproven caller learns nothing). Everything else is
  `reporter_not_eligible` (403); claim sessions are refused. A booking of one machine's time
  (`BookableSpace.machine`) reports on THAT machine (area machines, its type-scoped manager) while
  `machines.issue_reporting` is on, else on the room as before (`reporting.booking_subject`).
- **Technician role (8th default).** `technician` holds exactly `work_repairs`,
  `run_maintenance`, `set_service_state`: never inventory editing, money, settings, staff or
  members, and none of the three is organization-grantable. Scope (Q-T1 a): the jobs assigned to
  them (`IssueAssignment` by person or by their in-house `TechnicianContact`), plus maintenance
  runs and service state for the machine types / inventory / rooms their in-house contact's
  coverage names. No coverage means nothing beyond assigned jobs (fails closed, like a Machine
  Manager without type links). Only the Space Manager sets an in-house contact's coverage.
- **Managers act themselves (#102).** The type-scoped Machine Manager, the Inventory Manager and
  the Booking Manager do every step in their own area with no grant; the Space Manager everywhere.
  Two small seams admit the Technician into L12's/maintenance's own services, each fail-closed:
  `work_orders.may_manage` (an existing order assigned to them or to their issue) and
  `services_shared.prepare_machine(..., technician=True)` (logging and completing — never editing —
  machine schedules in coverage).
- **Reporter privacy (Q-T2).** A Technician sees the issue, photos and the reporter's first name
  only; the area manager also sees the reporter's name and email (to relay). Reporter name and
  email, and a contractor's phone, email, Telegram handle and chat id, are scoped PII.
- **Dispatch is notify-only (#98, C-4).** Email always; Telegram, WhatsApp and SMS only after the
  contractor's one-time opt-in (a 7-day link; Telegram by `/start <code>` to the bot, WhatsApp/SMS on
  the web page), SMS only with the `sms` module, WhatsApp only through a bound approved template
  (`maintenance / repair_dispatched / staff`). Asking for a channel without consent refuses the whole
  send (`technician_no_consent`). Every send is an append-only `TechnicianDispatch` (delivered or
  failed with a code, provider message id); a provider failure is recorded, never raised. No message
  carries a button or link to act on; the Telegram webhook still accepts no decision.
- **Money only through the ledger (#93, #94, C-5).** Parts USED leave stock only through
  `inventory/availability.consume_available` (bulk-tracked items); parts NEEDED become To-Buy rows
  under `machines.tobuy` / `inventory.tobuy` when on (rooms record only). A quote is approved by the
  area manager or the Space Manager, no threshold. A payout needs an approved quote
  (`quote_not_approved`) and `finance_view(...).may_record(domain, machine_type)`, and is exactly one
  `ledger_api.record_expense(..., source_kind="repairs.payout", category="repair")` tagged with the
  area's domain and machine type (#100). Nothing is ever paid automatically; a Technician never
  records a payout.
- **Item and room maintenance reminders (GAP2 M2).** `maintenance/reminders_subjects.py` adds two
  sources to the shared reminder sweeper (`maintenance.items`, `maintenance.rooms`), each behind its
  own default-on switch (`inventory.maintenance_reminders`, `bookings.room_maintenance_reminders`,
  which need the parent maintenance key and Notifications). One "due soon" notice at the start of the
  local day before an occurrence (schedule id + due date) is due, one "overdue" the day after; a run
  moves the date on and starts a new occurrence. Notices go to the area's family
  (`hardware_requests` / `bookings`, events `maintenance_due_soon` / `maintenance_overdue`) with the
  subject's name and date only, and delivery re-checks the switch, the schedule and the occurrence.
- **Maintenance spend reaches the ledger (#100, #102; GAP2 M1).** A maintenance run with a cost above
  zero -- a machine log, a completed machine schedule, a closed work order, an item or room run
  (`SubjectMaintenanceLog.cost`) -- posts exactly one `record_expense(..., category="maintenance")` in
  the log's own transaction (`maintenance/ledger.py`; source `maintenance.log` or
  `maintenance.subject_log` + log id). Domain machines (with the machine type), inventory or bookings,
  so the Booking and Machine Managers see their maintenance spend and nobody else's. Whoever may log the
  run records its cost (spending is always recorded, C-15); `cost_method` defaults to `other`, the
  currency to the space's default payment currency.
- **Out of service (#93, C-6b).** A machine goes to `maintenance` (refused while running) through
  `status_tracking.change_status`; the queue/ETA kernel counts only machines with capacity, so it
  recomputes on its next read. Units and items move only through `availability`. A room outage
  (`RoomOutage`, one open per room) BLOCKS new overlapping bookings by default through
  `bookings/admission.validate_admission` (or WARNS); bookings already inside it are listed to staff
  with booking authority and their bookers are emailed; a staff cancel owes the full amount (#72).
  A machine under repair (`status == "maintenance"`) is treated the same way for its bookable time
  (`BookableSpace.machine`): `machines/booking_gate.refuse_if_under_repair`, called from the same
  admission seam, refuses a new booking overlapping the repair window (open downtime start to its
  `expected_back_at`; no end known = every later booking) with a 409 `machine_under_repair`
  (`MachineUnderRepair`, still a `BookingConflict`); taking it out lists the bookings already made
  until it is expected back to booking authority and emails their bookers once.
- **Records.** Every step writes an append-only `IssueEvent` and an audit row (`issue.*`,
  `repair.*`, `dispatch.sent`, `technician.*`, `service_state.changed`, `maintenance.subject_*`).
  Photos are private, presigned to the STAGING key and promoted once on attach, and charge managed
  storage. The fixed notice reaches the reporter by email.
- **Loan return → repair handoff (item 5).** A damaged return line (`RequesterAccountability`,
  `issue_type=damaged`) is handed to repairs only by the item-area manager (`EDIT_INVENTORY`, Space
  Manager) while `inventory.repairs` is on (`repairs/loan_handoff.py`, `POST|GET
  /api/v1/admin/makerspaces/{id}/requests/{request_id}/repairs`). It opens ONE triaged issue per line
  (`IssueReport.return_line`, unique; a replay answers the same issue), source `loan`, with L12's work
  order and a `repair.loan_handoff` step. The return photo is referenced through the line by id and is
  never copied into `IssuePhoto`. Off means no handoff and no context route (404); the return itself
  never depends on it, and damage charges stay with `loan_charges_damage`. The GET is a read-only view
  of the line's repair: work order, parts, the To-Buy rows the viewer may see
  (`procurement.access.scope_items`), quote and payout amount.
- **Per-parent switches and purge.** Off answers 404 and keeps every row. Purging `*.repairs` deletes
  that area's issues and their whole record; `*.issue_reporting` owns no rows; the technician
  directory is shared and goes only with a tenant purge.
- **Reports (RP-5).** `repairs-work-orders` (open and overdue, a snapshot), `repairs-technician-workload`
  (identity-bearing: contact names and staff first names only), `repairs-time-by-area` (average and median
  hours from report to fix) and `repairs-parts-used`. They admit the Technician (`work_repairs`) and the
  Machine, Inventory and Booking Managers (`alternate_actions`), and every builder narrows through this
  package's authority (`repairs/report_scope.py`): a Technician sees only their own jobs (and covered
  scheduled maintenance orders), a Machine Manager only their machine types. Tenant-local: unschedulable,
  no deployment aggregate, excluded from organization dashboards.

```mermaid
flowchart LR
  sm["Space Manager"] --> all["Every area in the space"]
  im["Inventory Manager"] --> inv["Inventory"]
  mm["Machine Manager"] --> mt["Their linked machine types"]
  bm["Booking Manager"] --> bk["Bookings and rooms"]
  tech["Technician"] --> jobs["Jobs assigned to them"]
  tech --> cov["Maintenance and service state for the types, items and rooms their coverage names"]
  ho["Handover"] --> ctr["Counter work: issue, collect, return, evidence"]
```

## Machines and loans depth (release 2, lane L12; #76, #77, #94, #140–#142)

### The uniform machine job flow (#140–#142)

- **One intake for every machine type.** `machines/job_intake.py` is the only member intake:
  the new `public/<slug>/machine-jobs` routes AND the two older routes (the 3D-printer form
  `machine-service/3d-printer/*` and the generic `machine-service-requests`, kept as aliases) all
  pass `require_member_job_gate`: `machines.job_requests` on (404 otherwise), the type's
  `accepts_job_requests` setting, and the presence gate (a member of THIS space, checked in now,
  waiver signed when waivers are on -- `require_public_machine_requester`). Members only; staff
  still create jobs for a member from the console. Per-type `max_open_jobs` is counted under the
  makerspace lock (409 `job_limit_reached`).
- Public intake additionally requires both `membership` and `presence` to be available: when either
  is off or presence is tombstoned, the job types and real upload/submit surfaces return typed 404
  `machine_intake_unavailable` and direct the person to staff. **`machines.job_requests` gates every
  member intake on the server, matching the UI (decision 221e):** `public_intake_access.require_job_requests`
  runs first inside `require_public_intake_available`, so the machine-jobs routes, the per-machine
  `machine-service-requests` submit and the 3D-printer queues, pools, upload and request all answer the
  typed `feature_off` 404 (`feature_disabled`, `feature: machines.job_requests`) before membership or
  presence is consulted. Status tracking by public token stays open. This does not gate borrowing, staff
  machine work, or retained owner job history. Submission rechecks the fresh makerspace at the
  existing lock; membership and check-in remain point-in-time checks, not a new locking guarantee.
- **A claim session never submits or acts on a job (#174).** Job requests come from checked-in
  members (#140); a walk-in goes through staff. `accounts/claim_routes_r2.py` refuses the job
  upload, submit and every member job route to a claim session.
- **Files are checked against `maker_formats`.** A job file is staged with the type's registry
  groups (`job_policy.file_groups`: printers fab-3dprint + hardware-cad, laser/vinyl fab-2d, CNC
  fab-cnc + fab-2d + hardware-cad, PCB hardware-pcb; images only as screenshots), presigned to
  the staging key, and validated with versioned range reads (`job_files.validate_job_object`)
  before it attaches. At least one non-screenshot file is required. No server-side slicing or
  geometry parsing (#142 OQ-12).
- **Browser preview of job files (OQ-12; GAP2 M5).** Staff open a job's files from its board card.
  STL, OBJ and 3MF render as a 3D mesh (three.js 0.186.1, MIT, lazy), G-code as its cutting or
  extruding moves seen from above, ASCII DXF as a drawing, and SVG as an image; nothing else is
  previewed. Bytes come only through `machine-service/files/<id>/url` (the private, short-lived
  signed URL; fetched without cookies or referrer), are parsed in a worker with the shared size,
  vertex and 20-second limits, and every generated SVG passes `safeSvg`; a member's own SVG is
  stripped of scripts, handlers and outside references and shown only as an `<img>`. A preview is
  loaded only when staff ask; any failure falls back to download.
- **The lifecycle is still one authority.** New statuses `changes_requested`, `quoted`,
  `uncollected` join `service_workflow_helpers._ALLOWED`; every edge is taken in `service_workflow*`
  (review, board, batch, failure, collect modules) with one `machine_service.<event>` audit row and
  one notice. `MachineServiceRequest.status` stays un-bulk-updatable.
  pending → accepted | rejected | cancelled | changes_requested | quoted;
  changes_requested → pending (resubmit) | rejected | cancelled;
  quoted → accepted (member approves, or a prepaid charge settles) | quoted (re-quote) |
  changes_requested | rejected | cancelled (declined or expired after 7 days);
  accepted → in_progress | cancelled | changes_requested; in_progress → completed | failed |
  cancelled (staff only); completed → collected | uncollected.
- **Members cancel only before In progress** (`OWNER_CANCELLABLE`); staff may cancel a running job.
- **Quotes are L15 prices, frozen.** Staff quote with `pricing.quote()` (never a local price); the
  snapshot and digest are frozen on the job, valid 7 days, reminded on day 5, cancelled unanswered
  by the sweep. Approval must carry the digest the member saw (409 `price_changed`). Whether a
  type needs a quote is `quote_mode` (auto = whenever the job is priced, off, above an amount,
  always) behind `machines.job_quotes`; `accept` answers 409 `quote_required` while one is needed.
- **Charge the actual, capped at the quote** (`job_charges.charge_completed`): when the actual
  costs more than the approved quote, the frozen quote is raised instead. Prepay types raise the
  quoted charge PENDING on approval and the job joins the queue only once it is settled (the
  sweep or staff "Queue now"); a prepaid job and its re-runs are never charged again. Money never
  moves automatically: a prepaid job the space does not run opens a staff-approved refund case.
- **Failure (#142 OQ-8).** `fail` takes a reason code and a fault. A space/machine fault re-runs
  the job FREE at the FRONT of its queue (the child keeps the original's queue anchor) after
  commit, at most twice automatically, then staff decide. A member/file fault applies the type's
  `member_fault_charge` (default none; material only or full) through L15's
  `create_for_failed_request`. A failure without a fault (a device report) is left to staff.
- **One queue order everywhere.** `job_order.ordering()`: accepted before pending, urgent first,
  then the anchor `Coalesce(queued_at, created_at)`, then id -- read by the position, the "You're
  next" head, the ETA simulator and the board. `queued_at` is empty until the place moves: a
  staff reorder (an anchor between the new neighbours), a late answer (more than 3 days on a
  change request or quote moves the anchor to the answer time, OQ-5) or a re-run (inherits).
  Staff reorder by dragging a queue card onto another (it lands before a target above, after a
  target below) or with the move buttons, which stay the keyboard way (#141; GAP2 M4); both call
  the one `reorder` endpoint, and a drag never crosses queues or urgency.
- **At-risk flag (OQ-6; GAP2 M3).** "Needed by" never reorders. The staff job row carries
  `at_risk_reasons` (`machines/job_risk.py`): `needed_by_passed`, `eta_after_needed_by` (the
  response's queue forecast ends after the needed-by day in the space's local time) or
  `needed_by_soon` (no forecast, not started, due today or tomorrow); open jobs only.
- **Batch runs (OQ-9, `machines.batch_start`).** Several queued jobs start on one machine; each
  keeps its own hold, estimate and audit. The machine frees and the batch closes when its LAST
  job ends; completing a batch splits time and material by estimate unless staff give the split.
- **Pickup (OQ-7/OQ-15).** Completion issues a 6-character pickup code and records the pickup
  place. Collect accepts the code (whoever shows it) or a hand-over to the member in person, and
  records the collector's name (encrypted, scoped PII). Reminders go on days 3 and 10; from day
  14 staff (never the sweep) mark Not collected; a third no-show in six months flags the member to
  staff, never bans. `machines.pay_before_pickup` refuses collect while the charge is pending.
- **ETA respects opening hours for attended types (OQ-11).** A type `runs_unattended` (default:
  printers yes, everything else no) or not; attended work is pushed into the space's open hours
  (`makerspaces/opening_hours.py`), inside the same four-query snapshot budget.

### requires_booking, opening hours and lockout (MI-43, machines D1/D6/D7)

- **Machine time is booked through bookings.** A bookable resource may be one machine's time
  (`BookableSpace.machine`, kind `machine`, `machines.time_booking`); setting it fixes the space's
  machine type so certification gating applies. One live resource per machine.
- **`machines/booking_gate.check(machine, person, purpose=...)` is the one gate** (L23 sessions
  call it): someone else's live booking refuses everyone (409 `machine_booked`); for
  `purpose="session"` a type with `requires_booking` needs the person's own live booking (409
  `booking_required`). Service `start` calls it with `purpose="service"`. Inert while the switch or
  the bookings app is off.
- **`makerspaces/opening_hours.py`** (`advance_open`, `next_opening`, `closing_time`) is the one
  open-hours calculator for ETAs and session auto-stop; a space with no hours is always open.
- **Lockout.** A maintenance schedule with `blocks_use`, overdue past the type's `grace_days`,
  refuses `start` with 409 `machine_locked_out` (`machines/lockout.py`; sessions use the same).
  `lockout.schedule_blocks` is the ONE rule (calendar due past grace, or a usage meter while
  `maintenance.meters` is on). `blocking_schedules` feeds it live rows; the queue-ETA snapshot feeds
  it schedules and meter readings that `lockout_batch.schedules_annotation` loads on the machine
  SELECT, so a locked-out machine contributes no ETA capacity and the four-query budget holds. Never
  restate the rule in a second place.
- **Downtime ledger.** `change_status` opens a `MachineDowntime` period when a machine goes to
  maintenance/offline and closes it when it returns (one open period per machine, DB-enforced);
  rows are never deleted and a closed row is final. Public machine detail shows only the expected-
  back DATE, never the reason. Behind `machines.maintenance`.
- **Work orders are the ONE repair/maintenance job model** (`maintenance.WorkOrder`; L16 builds
  repairs and room/item maintenance on it). Subject = machine | inventory product | inventory
  unit | bookable space, each behind its parent's maintenance switch and its manager's action;
  closing a machine work order writes the immutable `MaintenanceLog`; `takes_machine_down` opens
  and closes downtime through the machine status.

### Consumables, To-Buy and vendors (MI-40, #94)

- `InventoryProduct.is_consumable` (quantity-tracked only, DB check; `inventory.consumables`):
  logged as used through `availability.consume_available`, never lent (submit, self-checkout and
  handout refuse it) and never public. Crossing the reorder point raises ONE system To-Buy draft
  after commit (`procurement/auto_drafts.py`), fail-safe. Item origins are `hardware` rows
  (`inventory.tobuy`); every machine origin is a `printing` row (`machines.tobuy`).
- **Mark bought** (`procurement/services_bought.py`) records the purchase through L5
  `ledger_api.record_expense` (source `procurement.to_buy` + item id, idempotent; domain
  `inventory`, or `machines` with the machine type), with the receipt photo/PDF promoted from the
  staging key, then puts the stock up only through `availability` (an item origin) or the
  consumable ledger (a machine consumable). Authority: the procurement stream AND
  `finance_view.may_record(domain, machine_type)` (#94); no threshold; nothing is paid out.
- **Vendors** (`procurement.Vendor`, `inventory.vendors`) are the space's business records,
  archived never deleted, linked from To-Buy rows and warranties (SET_NULL).

### Loans depth (inventory D1/D3/D14/D16, #77)

- **Two new terminal request states, both through the workflow module** (`request_lifecycle.py`,
  re-exported by `workflow.py`): `cancelled` (the requester with `loans.withdrawals`, or staff
  holding the review action, from pending or accepted) and `expired` (an accepted request not
  collected by its pickup deadline, `loans.pickup_windows`). Both release the reservation through
  `availability.release_request_reservation`; nothing was charged before issue.
- **Pickup windows.** With `loans.reservations` the member picks a window (up to
  `reservation_max_days_ahead`); the reservation is held from accept as before (no time-ranged
  availability). The deadline is the window end, else accept + `pickup_window_hours` (0 = never).
- **Due instants respect opening hours (P1-4).** `hardware_requests/due_policy` is the ONE roll-forward:
  every COMPUTED return due -- issue default, direct handout, self-checkout, renewal -- that falls while
  the space is closed becomes the next opening instant PLUS a fixed one-hour grace via `effective_due`
  (decision 219b; capped at that session's close if it is shorter; no grace setting; the closing
  instant itself counts as open), while the computed accept-time pickup deadline rolls to the CLOSE of the
  next open session via `effective_pickup_deadline` so it stays collectable. Reminders and overdue read the
  stored instant, so they follow automatically. A STAFF-ENTERED due (and a member's own pickup window end)
  is never moved: `closed_notice` surfaces it as `return_due_notice` on `AdminRequestSerializer` and the
  Set-due dialog warns (its `next_open_at` is the bare opening, without the grace). No hours recorded = always open = unchanged; never restate the rule elsewhere.
- **Waitlist (`loans.waitlist`).** Strict FIFO per item; when stock rises the head entry is
  offered and the units are HELD through `availability.hold_for_waitlist` until claimed, left or
  lapsed (`waitlist_offer_hours`); accepting the claiming request converts the hold into its
  reservation in one transaction. Holds never drive a bucket below zero (row locks in pk order).
  Renewal refuses while someone waits.
- **Withdraw and the waitlist are borrower-scoped, not membership-scoped.** The member
  loan-depth routes (`loan_depth_views._member_space` / `_own`) admit any live, unrestricted
  owner through `rbac.scope_by_borrower`, so an account-only borrower (member accounts on,
  membership off) can withdraw their own request and join, list and leave a waitlist; joining
  still passes `waitlist.require_waitlist_member`. Member self-renewal still requires `membership`.
- **Expected-back date** (`inventory.expected_back` + the item's opt-in): only the local DATE of
  the earliest due-back of an unavailable, non-hidden item; never who holds it or how many are out.
- **#77 standing notes.** The offline (kiosk) queue keeps REFUSING new direct handouts (9c); a
  direct handout that failed is redone online with fresh evidence (9e). Inductions before a first
  loan are not built (#96, #128 C-19).

### External QR labels (owner request, inventory)

Labels printed outside SpaceWorks (a migrated system's unique IDs, a pre-printed UUID batch) are
registered against inventory instead of reprinting. **An external label is an ordinary
`boxes.QrCode` row** with `source=external`: revocation, active-target uniqueness
(`uniq_active_qr_per_target`), the immutable `QrScanEvent` history, `inventory_qr_codes()` and
the public "never expose QR" rule are the ones every QR has. Do not regress:

- **The printed value lives in `external_value`, never in `payload`.** `payload` stays a random,
  never-printed, deployment-unique token so the tenant-migration `field:payload`
  preserve-unless-collision policy can still regenerate it without breaking a physical label;
  `external_value` is unique **per makerspace across every status**
  (`uniq_external_qr_value_per_makerspace`) — a revoked label stays retired, like a revoked
  payload — and the same value in another makerspace is a different, invisible label. A check
  constraint ties the two fields to the source. Values are trimmed, case preserved, at most 64
  printable characters (the serializer cap of every scan route).
- **Every scan surface resolves both** through `boxes/qr_lookup.py` (`scanned_q`/`scanned_in_q`/
  `by_scanned_key`/`pick_scanned`): scanner resolve and scan, stocktake, public self-checkout,
  direct handout and return, reviewed-request unit issue, kiosk resolve and both kit previews. A
  lookup not already pinned to one makerspace (`qr-resolve`, `qr-scan`) matches external values
  **only when the body pins `makerspace_id`**, which also bounds the payload match and is the
  origin-scope target; unpinned it is the old payload-only lookup. Printing, the admin previews,
  the asset `qr_payload` field and print-batch ZIPs render `label_value(qr)` — an external label
  reprints its own value, never the internal payload.
- **Registration never reassigns.** `POST /admin/qr/external` (`qr-external-assign`,
  `boxes/external_qr.py`) needs `manage_qr` + active status (creating an item or unit also needs
  `edit_inventory` and `staff_admin`) and links a value to an existing product/unit or to a
  product/unit created in the same transaction. A value held by another item is 409
  `already_assigned` with that item; a revoked one is 409 `revoked`; an item that already has an
  active QR is 409 `target_has_qr` (revoke first); a SpaceWorks payload of another makerspace is
  refused (one sticker never names two items). Re-linking the same value to the same item is a
  200 no-op. Each link audits `qr.external_assigned` with `qr_id`/`target_type`/`source` — never
  the value. Quantity products and asset units only, as for SpaceWorks tool QRs; no
  `asset_units` gate (core unit QRs never had one).
- **Bulk import `qr_code` column** (`admin_api/bulk_import_qr.py`): every problem — a value
  repeated in the file, already linked elsewhere or revoked here, an update row whose item already
  has a different active QR, an individual-tracked row, a caller without `manage_qr` — is a
  preview row error, and **apply refuses while any exists, even for an async job that otherwise
  skips bad rows**. A conflict that appears between preview and apply raises out of the row
  savepoint and rolls the whole import back. The staff console disables Import on a QR error.
- **The staff scanner** offers an unrecognised code (404) to `manage_qr` holders only: create an
  item (code linked on save) or link an existing item/unit after an explicit confirm; a 409 shows
  the item the code already belongs to.

## Machine sessions (release 2, lane L23; #158)

- **One switch, one authority.** `machines.sessions` (parent `machines`, off by default, nothing
  else required). Off: every session route answers 404 (member, staff, settings), the sweep skips
  the space, the device hook is inert and the session reports refuse; sessions, amendments and
  charges are kept, and the manual-hours usage log is unchanged. `machines/sessions_service.py` is
  the only writer of `MachineSession` for every source (`member_qr`, `staff`, `device`).
- **Who may start** (`machines/sessions_rules.py`, typed codes, in this order): `member_restricted`
  (403), `membership_required` / `waiver_acceptance_required` (403), `presence_required` (409, the
  presence guard; it lapses only when presence is off or tombstoned), `certification_required` (RETIRED, decision 319: now `no_machine_access` / `machine_access_expired` from `access_grants.can_use`)
  (403: every active certification of the type flagged for service OR booking, under
  `machines.certifications`), `machine_unavailable` (inactive, maintenance or offline),
  `machine_locked_out` (L12 lockout), `machine_booked` / `booking_required` (L12 `booking_gate`
  with `purpose="session"`), `machine_in_use` / `session_already_live` (a live session or an
  in-progress job on the machine). Staff starting for a member run exactly these checks; there is
  no override.
- **One live session per machine** (and per member and machine), DB-enforced by partial unique
  constraints; the start holds the machine row lock.
- **Closed is final.** The `machines_session_guard` trigger lets a live row be closed once and
  refuses every UPDATE of a closed row, any change of id, space, machine, source or start, and every
  DELETE outside the `app.allow_immutable_delete` fence. Corrections, the assignment of an
  unattributed device session and the staff confirmation are append-only `MachineSessionAmendment`
  rows (trigger-guarded); the effective minutes and member are derived (`sessions_state.py`).
- **The price is frozen at START.** The machine's `time` component is quoted through
  `pricing.quote()` for one hour, the member's best automatic discount applied, and the snapshot and
  digest stored on the session; Start may carry the digest the member was shown (409
  `price_changed`). The charge is rebuilt from the snapshot alone (rate, increment, minimum,
  discount), so a later price change never touches a running session. Minutes round to the nearest
  minute, then bill up to the increment with the minimum as a floor; 0 minutes bill nothing.
- **Money.** Only while `charges.enabled` + `charges.machines` are on at start AND when the charge
  is raised. A member- or staff-stopped session is final at once: ONE `MachineUsageEntry` (source
  `session`) and a PENDING `Payment` (subject `machine_session`, `pricing_snapshot` with the start
  digest) that staff settle or waive through the L5 path. Money never moves here and no checkout
  is created automatically. A device session that runs an L12 job is billed through the job only.
- **Forgot to stop** (`sessions_sweep.py`, beat every 5 minutes, bounded, tenant-gated): a live
  member or staff session ends at the earliest of the type's `session_max_minutes` (default 240),
  the member's check-out (their presence session ended or expired) and the space's closing time
  (`opening_hours.closing_time` of the start), AT that moment. Auto-stopped sessions are FLAGGED,
  notified to the member and staff, and held: no usage entry and no charge until staff confirm,
  optionally after an audited correction with a reason. A final session cannot be amended (409
  `session_final`).
- **Device source.** The L10 agent-report seam (`devices/services_integration_reports.report_job`)
  calls `machines/sessions_device.on_agent_report` after a report is applied: `started` opens a
  session on the bound machine, `completed` / `failed` close it with the machine's `actual_minutes`.
  It attributes to the job's member when they are an active member of the space; otherwise the
  session is UNATTRIBUTED and held for staff to assign, never charged to a guess. The hook never
  raises into the report, and there is no new device route.
- **Scope.** Staff routes need `MANAGE_MACHINES` narrowed by machine scope (lists filter to covered
  machines; actions need `can_manage_machine`). Reconciling a session charge follows the session's
  machine (`reconciliation_authority._require_session_scope`); an orphaned charge only for
  scope-exempt actors. Members see only their own sessions, in spaces they belong to; a stranger
  scanning a machine id gets 404.
- **Purge** (`machines.sessions` capability purge): sessions and amendments only. Charges stay in the
  ledger and usage entries stay with the machine.

### Induction events, supervised workshop sessions and the incident register (decision 223 (k), release 1.0.0)

- **No grant without a staff click.** `machines/induction.py` links an event to certification types
  (`machines.induction_events`); only `grant_from_induction`, called by staff holding that type's
  authority (`access.can_create_machine`), certifies anyone, and only people with an `ATTENDED`
  registration. One audited `certification.granted` (member, with `source_event_id`) or
  `certification.guest_granted` row per person; a refusal for one person never undoes another's grant.
- **Guests are certified through a narrow path, never by loosening membership.** `CertificationGrant` stays
  keyed by membership. A guest-pass holder gets a `GuestCertificationGrant` (same append-only shape, stored
  expiry capped at the pass end), and only while `guest_pass_queries.active_pass_for` finds a live pass.
  `holds_certification(user, machine_type, makerspace, at, include_guest=True)` is the one predicate guest
  machine mode `after_induction_cert` reads; it never checks the pass itself.
- **Supervised sessions are exclusive and inert when off.** `machines/supervised.py`: a staff operator or a
  member certified on the type opens one `SupervisedSession` per machine; supervisees use the machine only
  while it is open (`may_use_supervised`, read by guest machine mode `supervised`), each use recorded under
  the instructor. It refuses over a live member session, and `sessions_rules._machine` refuses a member
  session while one is open. The maintenance lockout and down states apply to it too.
- **Incident register reach follows the audit areas (219 (e)).** `maintenance/incidents/scope.py`: the Space
  Manager reads every incident; an area manager reads only incidents whose `area` their effective actions
  open (a type-scoped Machine Manager only their machines); `other` is the Space Manager's alone. A member
  sees only their own reports and may link only what they own. Incident AUDIT rows sit in the platform area
  (the register, not the audit log, is what area managers read). Other modules record through
  `services.record_incident`, which is a no-op while `safety.incidents` is off.

## Account deletion

Self-deletion, archive/restore, the 90-day purge and Apple revocation are for persons; a person who
holds staff roles may delete their account too (one account per person, U-C). Platform accounts use
their separate recovery surface.

**One account per person (U-C).** The last-manager blocker reads STAFF-track rows (makerspace
authority lives there); the last-governor rule is unchanged. Obligation blockers count every alias
(`actor_ids_for`): a charge or loan left on a merged shell still blocks. Stage A revokes BOTH
membership tracks (staff rows included) through the same self-leave revocation, and restore never brings
a role back. Discovery and every generic read go through `backup.capture_managers.every_row` (the
default membership manager is community-only), pinned by `tests/backup/test_capture_manager_guard.py`,
which also scans `account_purge*`, `account_deletion*` and `lifecycle_purge*`. Stage B processes every
id in `actor_ids_for`: each tenant scrub also scrubs every merged shell's copies (B2's per-space restore
re-runs it the same way), the global step deletes what shells still hold (calendar feeds, notification
endpoints and challenges, messaging deliveries, push devices, inbox rows), scrubs every merge record's
PII snapshot under `app.account_purge_user_id`, and first erases the saved-details vault and destroys the
person's account keys (crypto-shred), retrying on a later sweep if that cannot finish. The retained set
below is unchanged. `account.deletion_requested` and `account.purged` carry an `aliases` count.

**Comeback restores identity only, inside the archive window.** Under the same User
row lock used by restore, Stage B commits `purge_started_at` before its first tenant
scrub. It cannot start before `now >= deletion_purge_after`. Restore refuses when
that fence is set, at the exact deadline, after global purge, or when deletion is no
longer requested. The fence survives tenant commits, gated tenants and object-storage
cleanup; extending the deadline cannot reopen an account whose scrub already started.
Every purge invocation locks User and skips an account restored since task discovery.

Password-reset **requests remain account-independent**: identical queue work for active,
archived and unknown addresses. Only the existing drain resolves identity; for an eligible
archived account it sends a single-use, 24-hour restore link instead of reset mail, with
five attempts and an identifier/credential fingerprint. Reset confirmation cannot redeem
a restore proof. Signup does not issue restore mail. Phone login start performs the same
one lookup and at most one send: an archived **phone-only** account gets a distinct
restore OTP, with the existing uniform 200, shared login/restore cooldown, attempt cap,
expiry and exact device-attestation binding. Restore OTPs never mint login sessions.

Accounts with neither email nor phone may use an already-linked provider. Recovery
intents are single-use, five-minute, nonce/state-bound, and browser-origin or exact
approved native-app-attestation bound. Apple, Google and OIDC require verified fresh
`auth_time` within five minutes; OIDC requests `prompt=login` and `max_age=0`, while Google
requests the authentication-time claim. An `iat` or silent provider response never
substitutes. This flow never creates or links an identity. Providers unable to prove
freshness have no second-factor fallback after Stage A deletes those factors. Deletion
preflight returns `restorable` and `restore_reason`, also shown before web confirmation;
unverified phones without email and disabled/unconfigured providers are not advertised
as usable recovery paths. Native-only configured Apple/Google identities can recover
with their approved app and audience.

Every confirmation rechecks the recovery-path exclusions against locked User: either
form of superadmin (including promotion after issuance), walk-ins, anonymous principals,
tenant-dump stubs and restricted accounts are refused. Identifier or linked-identity
changes invalidate the issuance fingerprint. Email/phone restore requires a new validated
password; social-only restore requires fresh provider authentication and keeps its password
unusable. Success clears deletion timestamps and pending, unrun tenant/object purge work,
sets `is_active=True`, and audits `account.restored`. Memberships, organization grants,
sessions, device grants and push destinations remain revoked; restore returns no session.
`account_restored_at` permanently refuses legacy browser JWTs without a revocable `sid`,
so reactivation cannot revive old access tokens. Recovery issuance and confirmation take
User before envelope locks, rechecking the proof/generation after locking, consistent
with Stage A and final purge. Invalid guesses resolve no User and commit their counters.

Stage A archives the member account immediately; Stage B removes mutable identity
copies after the retention window (90 days by default). The account deletion endpoint
is a member surface for browser and device sessions. Email enrollment confirmation
never proves deletion authority. Phone-only accounts use a separate `reauth` OTP
purpose with uniform start responses and committed failed-attempt accounting.

Deletion requires explicit `DELETE` confirmation and reauthentication within the existing
ten-minute window. The timestamp is compared again against the locked
`ReauthenticationSession` row inside the deletion transaction; proof consumption and
failed attempts commit independently before that transaction. A refusal rolls back all
domain mutations and records its audit outside the rollback.

Every blocker is global: pending charges/refunds, held deposits (count only effective
succeeded refunds with `amended_by IS NULL`), outstanding loans/requests, unresolved
problem reports, restricted access, uncollected service jobs, upcoming active bookings
and registrations, the last makerspace manager, any last organization governor, gated
tenants and either form of superadmin. Service-job ownership includes legacy rows with
`member IS NULL AND requester=user`. The leave-membership and existing
`assert_governor_remains` rules remain authoritative. Open membership applications are
cancelled through their applicant service, rather than becoming deletion blockers.

Tenant discovery covers every owned/copied subject-selector path, including account-only
participation and legacy service jobs. Locks follow source-gate shared locks, ascending
Makerspace rows, ascending Organization rows, then User. Recompute both tenant and
organization sets under the User lock and retry any growth, at most three attempts;
continued changes return `deletion_retry` without a partial deletion.
The account lock uses `no_key=True`, serializing obligation writers while allowing
unrelated foreign-key references. Browser and device refresh rotation lock the User
before token/family rows, so credential revocation cannot invert that lock order.
All session issuers take User before registration/credential rows too, including
password, first-device phone/social and MFA completion. Under that lock they recheck
active/deletion state and the authenticated password/restoration snapshot before
creating any grant, refresh family or browser session. Phone login discovers its
challenge without locking, then takes User before locking and revalidating that exact
challenge; failed attempts and consumption still commit before attestation/issuance.

Membership revocation reuses `_revoke_locked(self_leave=True)`. Organization self-departure
requires no governor authority, suspends only the subject's membership, preserves the
last governor and audits `organization.member_departed`. Stage A revokes device grants,
refresh families, browser sessions, outstanding/API tokens and reauthentication proofs;
revokes and audits EventStaffGrant and BookingSpaceStaffGrant rows, including accounts
whose only tenant participation is a resource grant (those tenants join discovery);
deactivates push destinations; deletes MFA secrets/recovery codes; sets an unusable
password and `is_active=False`; stamps `deletion_requested_at` and
`deletion_purge_after` using `ACCOUNT_DELETION_RETENTION_DAYS` (default 90); and audits
`account.deletion_requested`. Identity copies and immutable history remain at this stage.

Obligation writers lock the owner's User with `select_for_update(no_key=True)` after
their own tenant/domain locks and refuse a deletion-requested account: hardware request
submission, staff direct handout, self-checkout, booking/registration creation and
restoration, service submission/reprint, membership renewal/plan purchase and admission
approval/acceptance. A late return fee may arrive after deletion through its on-commit
hook; it still records the debt and audits `account.obligation_after_deletion`. Staff
refunds remain allowed because they return money.

Stage A records the current email in `User.deletion_email_ciphertext`, encrypted with the
platform secret key, so subsequent address edits cannot strand address-only EmailLog
copies. A random `deletion_username` coordinates tenant snapshots before the global
username changes. These snapshots are never portable and are cleared at final purge. Address-only
EmailLog ownership is resolved through decrypted model attributes, never SQL equality
against scoped ciphertext. Blockers carry the owning makerspace slug for web fix links.

**Stage B is resumable per tenant.** The daily `accounts.tasks.purge_deleted_accounts_task`
is registered in both beat and the beat-less scheduler (1440 minutes), and declared as a
tenant writer. `AccountPurgeProgress(user, makerspace, done_at)` tracks each tenant.
Each scrub uses its own transaction under the skip-and-count `boundary_tenant_write`
adapter. A gated tenant is retried later; completed tenants remain complete. Scoped PII
is always rewritten row by row through `save()`, including valid nonempty Booking
placeholders, cleared notes/custom answers, and unique EventRegistration email placeholders.
Machine-service ownership remains `member=user OR (member IS NULL AND requester=user)`;
staff authorship alone never erases somebody else's job. MemberCard stays exactly as
membership revocation already redacted it.

Mutable profile/project rows are deleted only after their public image keys, buckets and
sizes have been written to `AccountPurgeObject` in the same transaction. Object deletion
and its `deleted_at` stamp commit first. The ordinary `limits.free_storage` quota decrement
and `quota_released_at` stamp then commit together in a separate transaction. Missing
objects count as deleted. A storage failure or gate closure leaves durable pending work;
tenant progress cannot finish until every quota stamp exists. Purge never substitutes a
best-effort `release_public_image_on_commit` callback for this journal. Storage
reconciliation counts each journal's recorded size until `quota_released_at` is
stamped, even after byte deletion. It holds Makerspace through its snapshot and
total write, matching the scrub/quota-release lock order.

Only after all tenants finish and every AppleRevocation is terminal are global identity
fields cleared and `account_purged_at` set. The username becomes `deleted_<uuid hex>` and
the display name becomes `Deleted member`; social identities and Apple credentials,
email/phone/MFA challenges, password-reset envelopes, push devices and personal inbox
rows are removed. Hardware-request identity snapshots, booking contacts/notes/answers,
registration contacts/answers, owned service-job contacts, recipient/address-matched
EmailLog content, and MembershipRequest invite addresses/application answers are scrubbed.
EmailLog scrubbing also clears `provider_message_id`; bounce/complaint timestamps and
provider outcome fields remain. Member push deliveries are deleted through either the
user's inbox rows or push devices. Staff push attempts are deleted through their saved
recipient or the user's push devices, inside the delivery log's tenant boundary.
`WebSessionActivityDay` rows (browser-session activity, keyed by a salted digest of the session marker, never the
marker) are deleted through `user` in the same step and are exported to the subject as runtime rows; `ChannelUsageDay`
holds counts only (no person) and is omitted from every dump. `DeviceActivityDay` rows are deleted through `grant.user` in the final global step,
including NULL-makerspace activity, only after every tenant has finished. A gated
tenant keeps its push history and defers all activity cleanup until a later sweep.
Repeated sweeps do not repeat quota release or final-purge auditing.

**Apple authorization is revoked, not merely unlinked.** Verified Apple claims retain
their `aud`; optional sign-in authorization codes are exchanged using that client ID,
the original web redirect URI, and an ES256 client-secret JWT. The exchanged id_token
must verify for that client and match the authenticated subject. Refresh credentials are
encrypted per `(social_identity, client_id)` and replaced with a new credential version on re-sign-in. Exchange failure
never prevents verified sign-in. Stage A creates revocation work in its own transaction;
each work row holds its own encrypted token copy and captured credential ID/version.
The worker revokes only that snapshot, including after account restore, and deletes the
current credential row only if its captured ID/version still matches. New sign-ins and
repeat departures cannot replace old pending work. Terminal work clears its token copy;
an on-commit task and the daily sweep retry with backoff. No stored credential, or failure
through day 80, audits `account.apple_revocation_unavailable` and marks the work terminal.
The confirmation UI always discloses manual removal in Apple Account settings.

Portable and deployment backups preserve deletion timestamps. Portable identity creation
keeps deletion-requested users inactive with their timestamps and anonymises purged users;
linking a deleted source to an existing target account is refused rather than changing
that target's unrelated platform identity. The fixed `global/users.csv` identity projection
does not grow: PORTABLE carries deletion fences in `global/user_lifecycle.json`, only for
deleted identities in the approved user closure. The migration envelope hashes this sidecar;
the importer validates its literal timestamp fields and merges them into identity resolution.
Subject exports keep the same fixed identity projection. Source cleanup journals and Apple credentials
never travel in tenant artifacts; target cleanup resumes from the imported timestamps.

**Retained and disclosed:** `AuditLog`; `Payment`/`Refund`/`ManualSettlement`;
`PaymentDocument.payer_label` (historical username — walk-in usernames embed a name);
`RequesterAccountability`/`ReturnEvent`; `EvidencePhoto` rows (bytes follow evidence
retention); `MachineUsageEntry` (including `member` linked to the anonymized User stub
and unchanged `started_at`), `EventAttendanceCertificate`, `EventFeedbackResponse`
(immutable triggers); staff-addressed notification emails mentioning the member (kept
until EmailLog's existing retention); `NotificationDeliveryLog` text (deleted by
`notifications/retention.py` on its existing windows); staff actor snapshots on other
people's memberships; anonymous `ConsumableCostRecord`, `InventoryStockSnapshot`,
`MachineStatusEvent`, `SmsSendLog` and `AttestationVerificationLog` rows. Backups age out
under their own retention. The operator-facing
[privacy note](privacy-account-deletion.md) discloses the same list.

## Handover roles and the retired Guest Admin

**Handover is a fixed, combinable staff role** in `makerspaces/role_catalog.py`. Grant `handover`
through `POST /api/v1/admin/makerspaces/<id>/staff-roles/`, which assigns staff authority through the
person's staff-track membership. It combines with the other combinable roles in the catalogue.
Its grants are `view_inventory`, `assign_box`, `issue_request`, `issue_direct_loan`, `return_request`,
`upload_evidence` and `collect_service_request`. On its own it cannot accept or reject requests, edit
inventory or manage QR. It follows the shared evidence, scan, remark and audit rules. `rbac.HANDOUT_ACTIONS`
and `is_handout_only` select the narrow counter console. Combined roles retain the union of their grants.

Migrations `0052`–`0054` and `accounts/0009`–`0010` retired Guest Admin. The fixed-role migration
`makerspaces/0092_fixed_roles_data` mapped the old editable grants to the canonical catalogue using the
raw-grant rules and E2 above. Clients still use the `guest-admin/` URL paths in `hardware_requests/urls.py`
for the `guest_handover` module.

Print Manager remains retired (`makerspaces/0046` reassigned it to Machine Manager). Its string
survives only in `_MEMBERSHIP_ROLE_ACTIONS` as the frozen null-primary legacy fallback.

### Per-role access matrix (decision 217, release 1.0.0)

The fixed catalogue's stored grants are unchanged by #217 and pinned, with their effective
(implied-expanded) sets, by `tests/fixed_roles/test_role_access_matrix.py`; the console twin is
`frontend/src/features/staff/staffAccess.roleMatrix.test.ts`. The rules it records:

- **Only the Space Manager holds money, staff, member-roster, device or settings authority.** No
  area role gains `view_finance`, `record_payment`, `record_reimbursement_payout`,
  `manage_makerspace`, `manage_members` or `manage_devices`. Area money stays domain-scoped
  (`payments/finance_scope.py`, #100) and refund/settlement authority stays per charge subject
  (`reconciliation_authority.SUBJECT_ACTIONS`).
- **Inventory reads are implied by inventory mutations.** An effective grant of `edit_inventory`,
  `manage_qr` or `issue_direct_loan` includes `view_inventory`, including organization-derived grants.
- **Area roles do not cross.** Event, Booking, Machine, Technician and Shop roles hold no lending
  action (#214b); Handover holds no decision, catalogue or QR administration; the Inventory Manager
  never resolves a person from a member card. Combining roles is how a person gets both.
- **The console mirrors the server, and the server stays the authority.** A tab is shown when the
  server admits at least one of its reads: Reports for any action some report definition requires
  (including `manage_shop`, `work_repairs`, `edit_inventory`, `view_inventory`, `manage_members`,
  `scan_member_cards`); Finance for the Shop Manager's shop domain; Refunds (and deciding a case)
  for the loan-charge (`issue_request`, `return_request`) and shop (`manage_shop`) subject owners.
  Payments stays finance staff plus the Event Manager's event-filtered list; Settings, Security,
  Users and Members stay the Space Manager's, with module managers reaching their own module
  settings inside the module (`useDomainSettingsDialog`, #101).
- **Landing.** The dashboard when the server serves one; otherwise Shop, then Repairs, then the
  first permitted tab (`staffAccess.staffLandingTab`, applied again after module filtering).
  Handover keeps the narrow counter console (`rbac.is_handout_only`).
- **Fundraising (decision 242(m)).** A tenth fixed, combinable role holding only `manage_donations`
  (`makerspaces/0141`-`0142`); the Space Manager holds it through `manage_makerspace`. It admits the
  Donations area (`payments/donations/gates.py`), the ledger's `donations` domain
  (`finance_scope.DOMAIN_ACTIONS`), gift/sponsorship settlement and refund cases
  (`SUBJECT_ACTIONS`) and the donation reports -- never `view_finance`, any other area's money or
  a setting: the non-profit profile stays a Space Manager finance setting. It is not
  organization-grantable, and no area role holds it, so donation money never reaches an area
  manager's Finance, area-overview or own-area Payments queue (`area_queue.FINANCE_ONLY`).
- **Audit is per area (219(e) supersedes the 217(e) follow-up).** `view_audit` is no longer
  space-wide for area roles: the Inventory Manager reads lending, handover and inventory-repair
  audit rows only, and only the Space Manager and superadmin read the whole space. Stored grants are
  unchanged (no role gains or loses `view_audit`); see "Audit rows are narrowed per area".
  219(e-1) (clarified 2026-11-09, owner-delegated): the Machine, Event, Booking and Shop Managers and
  the Technician also open the Audit tab and the four audit reports, narrowed to their own area,
  WITHOUT `view_audit` (`staffAccess` `canReadAuditLog`). Accountability, timelines, verification
  and every other `view_audit` surface stay closed to them. Handover gets no Audit tab. Pinned by
  `tests/test_audit_area_admission.py` and the role-matrix twins.

### Each role sees only what it manages (decision 224, release 1.0.0)

Enforced at the API, not only in the console: a list, detail, report, search or feed narrows to the
actor's AREA through `rbac`, never to the makerspace alone. The console hides what the server
refuses (`staffAccess.ts`), but the server is the authority.

- **Reports are keyed to their own area (224a; supersedes 219(e-1)'s "unchanged" clause for
  reports).** Each `ReportDefinition` names its area action (`operations/report_types.py`
  `required_action` / `alternate_actions`): `fablab-health`, `printer-service` and
  `certification-coverage` need `manage_machines`; member-activity, membership growth/retention,
  community-engagement and join-funnel need `manage_members`; the Inventory Manager keeps the
  inventory/lending reports; the Space Manager reads all. **`view_audit` alone never opens another
  area's report.** The Accountability page (`operations` `accountability-dashboard`) is the people
  area's: `manage_members`, which the console mirrors. The Reports screen renders only the
  catalogue the server returns.
- **Linking an induction needs authority on the event too (224b).** `admin_api/views_machine_induction.py`
  POST requires `event_authority.can_manage_grants` (Event Manager, organizer or co-organizer) on top
  of type-narrowed `manage_machines`; attendees are listed only through a link the reader may grant.
  The console offers "Mark as induction" only when the event's `can_manage_staff` is true.
- **Payee/payout money is session-only everywhere (224c, extends 219d).** One predicate,
  `payments/payout_session.py`: API clients, personal access tokens and OAuth app connections get
  403 `full_session_required` on payout reports (`prizes-owed`, `event-finance`, any report with a
  payout field), event finance and reimbursement routes, and lose `payouts`/`money_out`/`net`/
  `budget_left` from finance summaries and the linked event-finance view. Never re-derive it per view.
- **Handout-only roles get a counter-only API (224d).** When `rbac.is_handout_only`, the report
  catalogue, every inventory-wide report and export are refused (`operations/views_report_helpers.py`);
  item lookup, availability and the role's own issue/return lists remain.
- **Feeds and streams narrow per area (224e).** The legacy staff feed and its inbox mirror filter rows
  by the reader's audit areas (`notifications/legacy_feed_scope.py`, `legacy_inbox.py`); read/read-all
  touch only visible rows. The live SSE stream keeps `kind`/`target_type` for cache invalidation but
  drops `actor_id`/`target_id` outside the reader's areas (`operations/live_scope.py`); the Space
  Manager, superadmin and the actor's own hints stay unredacted.
- **Report schedules are owned.** A schedule is listed, edited, run or deleted only by its creator or
  the Space Manager (`operations/report_schedule_reach.py`, else 404), and an actor-narrowed report
  reaches only recipients whose authority is at least the creator's (`recipient_reaches`).

- **Grouped area views (decision 241).** `GET admin/makerspace/<id>/area-overview/<section>`
  (`operations/views_area_overview.py`; section is `finance`, `tobuy`, `consumables`, `repairs` or `warranties`) is
  one read-only, unaudited endpoint behind every "what do I manage" screen. It adds **no authority**: each section
  reads the same scoped source the matching list already uses (`finance_scope`, the machine role scope, procurement
  and repairs authority), so an area manager sees only their own area's rows and the Space Manager sees all of them
  combined. Grouping is a presentation of those rows: by area, then for machines type then machine, for inventory
  item category, with per-group totals per currency (never summed across currencies). Donation money appears only to
  the Fundraising role and the Space Manager. Handout-only desks are refused (224d) and payout fields are
  session-only (224c). The console side is `frontend/src/features/staff/areaOverview/`; a new area must be added to
  `AREAS` in the view and to `areaLabel` in `areaGrouping.ts` together, or it renders under "General".

## Guest passes (decision 223, release 1.0.0)

A guest pass is a **dated permit on an existing account, never a membership**. It is not on the roster,
not counted as a member in any report, gets no member card and no member-only discount. Models live in
`apps.makerspaces` (`models_guest_passes.py`: `GuestPass`, `DayPassProduct`, `GuestPassPolicy`); core never imports
events, the events adapter calls the services.

- **Switches.** `membership.guest_passes` (master; needs `membership`), `membership.day_passes` and
  `events.guest_passes` (both need the master). Off means a live pass stops unlocking anything
  (`guest_pass_queries.active_pass_for` returns None); rows, loans and charges keep their normal return and
  settlement paths. A capability purge of `membership.guest_passes` deletes passes, products and the policy; the
  `Payment` rows of paid day passes stay (the ledger is core).
- **Frozen entitlements.** A pass copies `{presence, borrow, machines}` from the policy when it is issued; a later
  policy edit never rewrites a live pass. A product template may only narrow it.
- **Limits.** One live pass per holder per space per local day (DB partial unique on `pass_date`), the sponsor's
  tenure and guest limit, the sponsor must be on site (presence) when the policy says so, the day-pass daily caps and
  an optional hard visit cap. Issuance runs under the makerspace lock (`require_membership_feature_locked`).
- **Money.** A day pass is a `Payment.SubjectType.GUEST_PASS` charge (`subject_id` = the pass) recorded under
  `charges.membership` FIRST (`charge_tracking_enabled`), independent of the rail; the online checkout is
  best-effort and only when `online_payments_enabled`. A priced pass does not unlock until its charge is paid or
  waived (`payment_cleared`). With charges off a priced product cannot be sold or created. A paid day pass gives no
  joining credit. Revoking a paid pass opens a refund case through `cancel_or_hold`.
- **Desk code.** `HolderPassSerializer.code` (`wallet/guest.code_for`) is the wallet QR's own token, so the desk checks one
  kind of code whether or not wallets are set up. Only holder routes send it, `no-store`, and it is empty once the pass
  is revoked, over, converted or unpaid. Never add it to the sponsor or staff shapes.
- **Privacy.** The holder sees their own passes; a sponsor sees only guest display name, date, status and an
  items-outstanding flag; staff (`manage_members`) see the roster. The sponsor route answers the same 202 whether or
  not the e-mail has an account (no enumeration). Its side effects are equal too (decision 2278,
  `guest_pass_invites.py`): a guest is listed, and can be withdrawn, only after they accept or check in; the guest limit
  counts every address invited that day; a reused operation id is matched by a fingerprint of the address, and the pass
  never stores that id (any other route that looks it up would tell). The request looks no account up: it writes a
  `GuestPassInvite`, and `settle_guest_invite_task` creates the pass (decision 2290, `guest_pass_sponsoring.py`; without a
  resident worker it runs right after the commit). An invitation is taken back by address, with one answer for every
  address. The typed address is scoped PII and is deleted when its day ends.
- **Staff find only people tied to this space (decision 2292b, `guest_pass_staff_invites.py`).** Any other e-mail address
  gets the same 202, with or without an account; no account is looked up, no pass and no debt exist, until the person
  accepts from an account that confirmed the address. No message is sent, because the space's e-mail log would tell.
- Audit entries hold ids, kinds and the waiver VERSION, never the
  waiver body, a revocation reason or a price.
- **Waiver.** The acceptance triple (`accepted_waiver`, `waiver_version`, `waiver_accepted_at`) is all-or-none and
  stamped by the holder (explicit `accepted: true`) or by staff at the desk (`at_desk`). `require_waiver` re-asks
  whenever the space publishes a new version.
- **Conversion.** `mark_converted` (called from the one membership activation path) closes a joining guest's passes
  as `converted` and sets `converted_membership`.
- **Not built (owner 2026-11-10).** No door, keyfob or access-controller integration: on-site check-in is the
  existing location-based presence check-in plus staff desk check-in.

```mermaid
stateDiagram-v2
  [*] --> issued: issued by staff, a sponsor or a day-pass purchase
  issued --> active: waiver accepted, payment cleared, pass starts
  issued --> expired: pass date passes
  active --> expired: pass date passes
  issued --> revoked: staff revoke
  active --> revoked: staff revoke
  issued --> converted: guest joins as a member
  active --> converted: guest joins as a member
```

## Guest-pass integration (decision 223)

How a live pass (see **Guest passes** above) behaves in the paths that already exist. The rule for all of them:
a pass changes WHO may act and WHAT they may do; it never adds a new way in. Every rule below is inert while
`membership.guest_passes` is off.

- **Presence and waiver (non-members).** On-site check-in for a pass holder is the existing location presence
  session plus the staff desk, exactly as for members. No door, keyfob or access-controller call exists and none
  may be added. `presence/guest_guard.require_member_or_guest` is the one entry: a member runs the unchanged member
  guards, a non-member is admitted only by a live, payment-cleared pass (`active_pass_for`), and a minor passes
  `minors_guard` first. `require_guest_waiver` (decision 223(j), closes the account-only self check-in gap) demands
  the CURRENT waiver on the pass or on a live event registration (`host_waiver`) when
  `GuestPassPolicy.waiver_required_on_site` is true (default). Do not re-implement the check in a caller.
- **Planning needs no presence.** `require_member_or_guest(..., planning=True)` uses `planning_pass_for`: a pass that
  is issued but not yet started still counts, with no presence session and no waiver, because both belong to the
  moment of being on site. This is what lets a registrant be planned for (event equipment, a reviewed request)
  before the event. Planning never lets anyone issue or take an item.
- **Borrowing modes (c)**, frozen onto the pass as `entitlements.borrow` (`none | on_site | full_with_deposit`) and
  enforced only in `hardware_requests/guest_lending.py` (request submit, contextual intake, self-checkout, desk
  handout, reviewed issue) through `presence/guest_guard.require_borrowing`. `none` refuses; `on_site` clamps the due
  date to the pass end (`cap_due`) and refuses a staff-entered later one; `full_with_deposit` needs the item's own
  deposit settled before issue, and an item with no deposit cannot be taken away by a guest. The pass holder stays
  the requester of record, so per-person accountability is unchanged.
- **Machine modes (d)**, frozen as `entitlements.machines` (`none | supervised | after_induction_cert`) and enforced
  only in `machines/guest_access.py`. Supervised use is recorded by the instructor inside an open supervised session
  (`machines/supervised.py`); self-service and job requests are refused. `after_induction_cert` needs a
  certification for the machine's type that was granted from an induction event (`machines/induction.py`).
- **Sponsor liability and incident record (f).** Charges for a loan covered by a SPONSORED pass follow
  `hardware_requests/guest_liability.liable_member`: the guest by default, the sponsor when the space set
  `sponsored_liability=sponsor` (each redirect audited as `membership.guest_pass_charge_redirected`). The loan and
  the `RequesterAccountability` row never move off the guest. A new damage/loss row records an incident on the
  sponsor's and guest's record and notifies the sponsor; a sponsored pass that ends with items out gets the same,
  once per (pass, loan).
- **Sweeps.** No beat entry: `tasks_membership.run_membership_renewals_task` (hourly) calls
  `guest_pass_sweeps.run_guest_pass_sweeps` (expiry, "ends within the hour" notice, outstanding-items incident) and
  then `apps.events.join_followup.send_join_followups` (decision 223(k) post-event join notice). Each runs per space
  inside `fanout_tenant_write`, so a frozen tenant is skipped and counted; both are declared in
  `tenant_migration/gate_policy_r2_l12.FANOUT` and the cloud-job `task_sources` entry of the membership task. A
  failure in either is logged and never hides the renewal result. Reading never depends on a sweep: `active_pass_for`
  checks the window itself.
- **Registration-time issuing (a)(b).** `events/guest_pass_registration.py` listens to `EventRegistration.post_save`
  (the one place every admission path meets: public form, staff add, waitlist promotion, approval, a settled ticket
  order seating a person, team admission). When a registration with an account becomes `registered` it schedules
  `ensure_event_pass` through a `robust` `on_commit`; staff check-in and equipment planning still call the same
  function as fallbacks. The pass `operation_id` is `event-<event>-reg-<registration>`, so every repeat returns the
  same pass and a revoked one is never silently re-issued. Only non-members, only while `events.guest_passes` is on.
  Cancelling the registration revokes that pass unless the holder has already checked in (a presence session since the
  pass began) or has items out: then it is kept and audited as `membership.guest_pass_kept_on_cancel`. A failure never
  affects the registration or the cancellation.

- **Join order, automatic approval and Hold (decision 975, lane A).** `join_order` (`request_first | form_first | direct`,
  `makerspaces/join_contract.py`) is a setting independent of `join_mode`, on the space and as a nullable per-plan override
  (`plan_policy` merges it); `membership_join_order.effective_order` returns `form_first` whenever `membership.join_order`
  is off, so a stored choice is inert. **One `MembershipRequest` row serves every order.** Request-first adds states
  `accepted_awaiting_form` and `held` (both OPEN: they sit in `OPEN_REQUEST_STATES` and the two one-open-request
  constraints, in `admission.OPEN_STATES`, and in every literal open-state tuple -- revocation, activation, member area,
  hub, tenant-dump drop lists) and fields `form_due_at`, `form_completed_at`, `form_reminded_at`, `hold_note`,
  `hold_until`, `held_at`, `held_from_state`, `via_invite`. Flow: profile-only request (`_prepare(profile_only=True)`
  stores no answers and no `form_completed_at`) -> `approve_request` ACCEPTS it (`accept_for_form`: state
  `accepted_awaiting_form`, `expires_at = form_due_at`, so the existing expiry sweep closes an overdue form) -> the member
  completes it through `member-admission-form` (`complete_form`, validated against the schema snapshot) -> the request is
  back in the staff queue with `form_completed_at` set (or an automatic decision runs) -> `approve_request` approves and
  `advance` runs the unchanged chain. A request with no questions skips the form step. **DIRECT is not a pipeline**: it is
  an automatic approval whose conditions are `form_complete` (plus the configured ones) and whose payment gate is
  `advance` itself (`effective_order == direct` forces pay-first), reusing `charge_admission` / `activate_admission`.
  **Auto-approval conditions are a typed allow-list** (`membership_auto_approval.PREDICATES`), validated on save
  (unknown keys, duplicates and another space's smart group or unit are 400), evaluated by `evaluate` which never raises
  for an unmet condition and fails closed on an exception; every evaluation is audited as
  `membership.auto_approval_checked` with the passed and failed KEYS (never a value), and an unmet set leaves the request
  for staff. The system approval has `approved_by = None` and is audited as `membership.application_auto_approved`
  (`notifications_p2_members.activation_authorized` accepts exactly that audit row as the authority for the welcome notice).
  `payment_received` passes only when nothing is owed or the charge is already settled; use DIRECT to gate on payment.
  `smart_group` matches a person who is ALREADY a member (a rejoin). Invite-only stays a join mode: an invite link or
  invitation unlocks the applicant (preset plan, unit and `grouping_values`; `via_invite`) and the chosen order then
  applies; the public payload carries `invite_only` / `accepts_applications` and the page offers no apply action.
  **Hold** parks `requested | awaiting_vouches | accepted_awaiting_form` with a note the applicant reads and an optional
  `hold_until`; held requests are excluded from the admission expiry sweep, `sweep_join_order` releases an expired hold
  (`via: expiry`) and sends the single form-due reminder; every release restarts the expiry clock or form deadline; resuming
  and declining stay available when `membership.hold_requests` goes off. **Changes rounds are capped at 3**
  (`membership_admission_changes.MAX_ROUNDS`). Hooks (`on_request_accepted`, `on_form_completed`,
  `on_membership_activated`) run on commit and a failing subscriber is logged, never raised. The three switches
  (`membership.join_order`, `membership.auto_approval`, `membership.hold_requests`) refuse CHANGING a gated setting while
  off but never block re-sending the stored value. Hosting requests: at most 3 open requests per email (further
  submissions answer the same 202 and create nothing) and `HOSTING_APPLICATIONS_OPEN=false` closes the public submit route
  to new requests only. The superadmin console has the same switch (`PlatformHostingBillingSettings.applications_open`,
  default open, on the existing `hosting-switch` route; audited as `managed_hosting.applications_switch_changed`); the
  environment wins, so with `HOSTING_APPLICATIONS_OPEN=false` the console switch is read-only. Switch-matrix rule
  (decision 984b): a module-off bare `not_found` 404 counts as a gate ONLY for the reviewed routes frozen in
  `tests/modules/switch_matrix_not_found_gates.py` (presence, shelf checks, device adapters), each with a frozen
  on-response row; the crawler and `validate_snapshot` accept it for exactly those routes and the pairwise sample tests them.

## Separability and tombstoning

**Separability: two registries, and the gap that fails OPEN (Phase 7, `apps/separability/`).**
An app can be **tombstoned** — surfaces gone, rows and migrations retained (`apps/printing`,
`apps/roadmap` are the precedent) — and that forces two registries with opposite lifetimes.
**Retention** (PII field mappings, purge plans, storage collectors, historical payment subjects) is
registered **even when tombstoned**: deregistering it makes retained rows unpurgeable and
unencryptable and strands private S3 objects nothing can name. **Runtime** (URLs, reports, admin,
frontend surfaces, origin-scope routes) registers only while the app is active.
- **A missing PII registration fails OPEN, which is why B3 is a system check and not an assertion.**
  `ScopedPiiModelMixin` asks the registry for a model's fields and reads an empty answer as "holds no
  PII"; every protection then no-ops in the safe-looking direction — `__getattribute__` returns the raw
  column, the `bulk_create` guard passes, the save boundary writes no envelope, the write fence is
  skipped — and the row lands in the clear with nothing raised. `separability.E001` now **refuses
  startup** (verified: deleting `bookings.Booking` from the map makes `manage.py check` a
  `SystemCheckError`), and `UnmappedPiiModel` is the runtime backstop for a `--skip-checks` process.
  The check is deliberately **not** gated on `PII_ENCRYPTION_ENABLED` — the deployment that has not
  enabled encryption yet is exactly the one that will, and the gap must be caught before the flip.
- **Registration happens in `AppConfig.ready()`, so it must be query-free and idempotent** — `ready()`
  also runs for `migrate`, `makemigrations`, tests, Celery workers and management commands.
- **`apps.separability` must stay LAST in `INSTALLED_APPS`.** Django imports every models module, then
  calls every `ready()` in list order; being last is what guarantees all registration precedes
  `finalize()`, which freezes the maps. Registering after the freeze raises rather than mutating a map
  some consumers already read.
- **Duplicate keys are fatal, never last-write-wins** — two apps claiming one purge node or PII model
  means one is silently unprotected, and the loser is invisible.
- **Consumers call accessors (`fields_for_label`, `all_fields`, `registered_labels`, `runtime_active`),
  never `from ... import BY_MODEL`/`ALL_FIELDS`** — a module-level import binds an import-time snapshot
  that stops being true once registration is per-app.
- **`runtime_active(app_label)` replaces `apps.is_installed()`** at the two call sites that had it
  (`member_activity_service`, `reports_health`): a tombstoned app is still installed — it must be, or
  its migrations unapply — so `is_installed()` answers "are the tables there?" when the caller means
  "are the surfaces live?". Unregistered defaults to **active**, so no app must opt in to keep working.

**Tombstoning an app: `TOMBSTONED_APPS` + `SEPARABLE_APPS` (Phase 8+, `separability/tombstones.py`).**
A tombstone is a **deployment** decision, never per-tenant — URL routing, admin registration and the
OpenAPI schema are process-global, so an app's surfaces are present for everyone or absent for everyone.
It composes with, and does not replace, the per-makerspace `enabled_modules` switch: a module is usable
only when the tenant enabled it **and** the deployment ships the app. The env var names **app labels,
not module keys** (one app can own several keys — `printing`/`machines`/`machine_service` are all
`apps.machines`), and it never touches data: rows, migrations, purge plans and PII mappings all stay.
- **The payment rail joined `SEPARABLE_APPS` (phase 16).** A makerspace that takes no money
  online ships **no Stripe surfaces at all**. The import counts are a red herring — 26 modules import `apps.payments`
  and every one keeps working, because a tombstone removes *surfaces*, never models: the rows stay
  readable, purgeable and nameable by the retention registry. Three things this needed beyond the
  standard pattern:
  - **The Stripe webhook is spliced out, not left answering.** An endpoint that still verified and
    settled a charge for an app whose reconciliation console is gone would move real money nobody
    can see. `config.urls.separable_paths` is the shape of `separable()` for inline single-view
    routes rather than an app urlconf.
  - **Some routes live in another app's urlconf.** `admin_api` owns the staff surface for payments
    so those cannot be removed by dropping an `include()` — `admin_api/urls.py` has its
    own in-place `_separable()` gate. The tombstone tests assert a **neighbouring** route in the
    same list still resolves, because splicing in place is exactly where an off-by-one removes too
    much.
  - **`_managed_item` had to become None-safe.** It called `_item(...)` and then subscripted the
    result; `_item` returns `None` for a tombstoned app, so the Stripe Connect entry would have
    turned a supported tombstone into a boot crash.
  The payment rail owns the `payments` module key; tombstoning it removes that key from the
  available-module list while the core payment ledger survives. `TOMBSTONE_PROFILE_APPS` in
  `tests/tombstone/conftest.py` stays in step with the registry. `tenant_migration` is separable
  because its whole superadmin surface is deployment-local.
- **Still NOT separable, with reasons:** `integrations` (platform mail carries password reset and
  email verification — removing it locks users out of their own accounts), `encryption` (the
  `ScopedPiiModelMixin` substrate six models depend on), `operations` (owns six module keys and the
  report registry that `machines`/`bookings`/`events` builders extend), `apiclients` (its HMAC
  middleware authenticates the whole public API surface), plus the core apps. `machines` is
  removable in principle and is the remaining piece for an inventory-only install; it has the widest
  surface area of any candidate and is deliberately left to its own phase.
- **`SEPARABLE_APPS` is declared, not derived.** Nothing in the module registry encodes "can this app's
  surfaces be removed without leaving the rest incoherent" — `is_core` comes closest and is a different
  question (`apps.makerspaces` owns only non-core modules yet is the tenant root; `apps.inventory` owns
  a core module *and* two optional ones). Anything in `TOMBSTONED_APPS` but absent from `SEPARABLE_APPS`
  **refuses startup** (`separability.E007`), which is what turns a typo, a dotted path or a core app
  from a silently inert setting into a boot failure. The set grows one app per B6 phase.
- **`module_enabled()` is the chokepoint**, ANDing `module_registry.module_available(key)` in, so a
  guard written later inherits the check without knowing it exists. `platform.available_modules()` is
  the read side — used by the bootstrap payload and both staff makerspace serializers, because the
  console turns those keys straight into tabs and a stale key renders a tab whose every request 404s.
  `/control/` and `module_install` keep reading the **raw** field: a superadmin must see what is stored.
- **Admin registration cannot ask the manifest.** `django.contrib.admin` sits above every `apps.*` entry
  in `INSTALLED_APPS`, so autodiscovery imports every `admin.py` *before* the owning app's `ready()` has
  registered anything. An `admin.py` must therefore call `app_is_tombstoned()` (settings) rather than
  `runtime_active()` (manifest); both derive from `tombstoned_app_labels()`, so they cannot disagree.
- **A sidebar entry must be omitted, not permission-hidden.** Unfold calls `str(link)` on every item to
  compute `active` **before** consulting the permission callback, so a `reverse_lazy` to a route the
  tombstoned app no longer registers raises `NoReverseMatch` and 500s the whole console.
  `_item(..., app_label=...)` returns `None` and `_prune_navigation` drops it (and any group left
  empty). `config/unfold.py` reads the env directly because settings *imports* it.
- **URL includes are spliced in place, never appended** (`config.urls.separable`): resolution is
  order-sensitive. `include()` is evaluated only when the app is active, because a genuinely gutted app
  has no urlconf to import.
- **The tombstone suite is a separate pytest run** (`tests/tombstone/`), because import-time surfaces
  cannot be re-derived in-process and the all-active suite asserts the opposite for the same objects:
  `TOMBSTONED_APPS=bookings,devices,event_reimbursements,events,id_programmes,maintenance,notifications,payments,presence,procurement,shop,tenant_migration,warranty
  pytest tests/tombstone` — the conftest demands the **whole thirteen-app profile** (`devices` joined in
  phase 7a; `payments` is accepted for `payments_rail`) and names the exact
  string it wants, so a single app (this line said `procurement` alone until 2026-08-11) is a hard
  `UsageError`, not a partial run. A whole-tree run skips the directory; an
  explicit run without the profile is a hard `UsageError`, never a green no-op. `TOMBSTONE_PROFILE_APPS`
  in its conftest must stay in step with `SEPARABLE_APPS`.

**Device identity (forward plan phase 7a, `apps/devices/`, module `devices`).**
- **A device is NOT an actor.** `AuditLog.actor`, `EvidencePhoto.uploaded_by` and every scan actor stay
  `accounts.User` FKs. Device-originated audit rows carry `actor=None` plus typed metadata
  (`device_id`, `device_name`, `device_key_version`, `operation_id`, `outcome`, `enrollment_id`) and a
  matching append-only `DeviceEvent` (ORM guard + `devices_event_append_only` trigger honouring only the
  purge GUC). `DevicePrincipal` never reaches `accounts.rbac`.
- **Device mutations follow the shared lock hierarchy.** `services_locks.lock_tenant()` enters the
  source gate and any required mapped-write fence before `require_module_locked(..., "devices")`.
  Recheck servability under that makerspace lock, then lock Device and, when needed, DeviceEnrollment.
- **Replay authority is a DB INSERT, after signature verification.** `DeviceRequestNonce` is unique on
  `(device, key_version, nonce_digest)`; an invalid signature, a closed gate or a module-off tenant claims
  nothing. `DEVICE_NONCE_TTL_SECONDS` must be >= 2 x `DEVICE_SIGNATURE_MAX_SKEW_SECONDS` (`devices.E003`).
  The signed target is the exact raw request target (`RAW_URI`/`REQUEST_URI`/ASGI `raw_path`); with none
  available authentication fails closed — never a normalized fallback.
- **The `/api/v1/device/` surface is covered exactly by `devices/route_registry.py`**, keyed by (qualified
  URL name, method) with a closed auth mode (`ENROLLMENT_TOKEN` | `DEVICE_SIGNATURE`); `devices.E001`
  refuses missing/stale/method-drifted entries or a view whose authenticators disagree with its mode, and
  `DeviceRoutePermission` default-denies. It is NOT the API-client HMAC registry and must never be merged
  into it. `source_gate_http_guards` admits the singleton `DeviceAuthentication` only while its
  `authenticate` assigns `request.selected_makerspace_id` before `_assert_source_gate(request)`.
- **No device authority travels or survives a restore.** Exports omit DeviceEnrollment/DeviceRequestNonce
  and the device key/fingerprint; imports reserve fresh UUIDs, reset Device to pending (keeping the
  monotonic `key_version`) and keep the five `DeviceEvent.*_snapshot` columns byte-for-byte as
  source-local history (`tenant_migration/references_devices.py` guards them out of every remap path).
  `backup.recovery.enter_quarantine()` resets every Device to pending, clears key material, bumps
  `key_version`, revokes open enrollments and deletes nonces, so a pre-backup signature fails even after
  acknowledgement. A remapped UUID audit reference is written to JSONB as a string
  (`semantic_remap._json_pk`).
- `MANAGE_DEVICES` is a Space Manager default (`makerspaces/0073` backfill) and is **never
  organization-grantable**; Inventory/Machine Managers do not get it.

**Device signed-route contract (decisions 1945, 1959).**

- **R1 — unknown target.** For storable input, match HEAD (`4b226822e`) exactly on status, error code,
  response bytes and effects. Preserve each route's validation order, including diagnostics HEAD
  returned before target lookup.
- **R2 — hidden target.** Return the byte-equal unknown-target response for the same input, with
  the same effects. The adapter status batch preserves its caller-supplied binding ID echo,
  `200 unknown_binding` result and signing-device liveness update.
- **R3 — target addressed to the caller.** Preserve HEAD's response and effects, including
  route-specific gate, lease and replay outcomes.
- **R4 — HEAD existence disclosures.** Allow only the target-dependent differences documented in
  `tests/devices/head_parity/r4_allowlist.py`. A case needs HEAD source evidence, a HEAD recording
  that differs from its unknown control and a current recording that matches its unknown control.
- **Class S — storable text.** Refuse NULs, unpaired surrogates and text beyond its storage limit
  before persistence. Append storage diagnostics after native validation errors and preserve their
  order and response shape. The DB-free `test_diagnostics_differential.py` compares clean inputs
  and Class S cases against frozen HEAD validators for all signed routes.
- **Closing gate.** Record the same signed HTTP cases on HEAD and the worktree with
  `tests/devices/head_parity/test_record_parity.py`, then compare the complete JSONL recordings with
  `compare.py`. Require matching status, response bytes and recorded effects after fixture
  normalization, with only proven R4 exceptions. Missing cases and recorder errors fail the gate.

**Printer commands and terminal reports (forward plan phase 7b).**

- A binding requires `devices`, `machines` and `machine_service`, an active printer Device and
  active Machine in the same tenant. Creation and approval require `MANAGE_DEVICES` and current
  machine-specific management scope. A snapshot never supplies authority.
- Commands pin the exact owning Device and key version. Random delivery tokens travel once and
  their digest stays private. Bounded lazy expiry/backoff never grants simultaneous leases. After
  acknowledgement, the signed owner can report through a long print without extending the delivery
  lease. Revocation/key rotation refuses prior authority. Disabling/deleting a binding cancels
  unprocessed commands and jobs.
- Terminal measurements require a stable operation UUID, immutable external job ID, actual minutes
  and explicit typed `MachineConsumable` quantities. Reserved pools use existing grams or quantity
  reconciliation inputs. Failure additionally requires a reason and percentage. Unknown fields,
  device-supplied money and ambiguous measurements are rejected before claim.
- Claim and application are separate transactions. Identical operation plus canonical payload returns
  the stored result; different payload/operation conflicts. Application calls only existing
  `service_workflow_actions.complete/fail`, with `actor=None` for automatic effects or the approving
  User for staff effects. Workflow failure rolls back consumption, charge and transition, retains
  the claim and records review in a fresh transaction. Review never auto-retries.
- Automatic application defaults false. The existing payment service reads current authoritative
  pricing; the adapter accepts no pricing input. Failure retains the workflow's no-charge behavior.
  Telemetry updates advisory job fields and last-seen only. Authoritative maintenance/reserved/offline
  and running states take precedence; public machine output stays unchanged.
- Free-text failure notes use scoped PII encryption and a database write fence. Services take the
  source gate, then PII fence, then tenant/device/command/job/request/machine locks. Database guards
  freeze claimed identities, measurements and consumptions while permitting adapter FK `SET_NULL`,
  authorized purge and PII ciphertext maintenance. Application verifies the plaintext report hash.
- Exports classify all four models and creator/processor User edges, omit lease digests and preserve
  typed history. Portable import and raw dumps disable bindings, cancel commands, clear leases,
  preserve applied/cancelled history and turn unprocessed jobs into review. Imported work stays inert
  after re-enrollment. Device purge deletes printer rows first; adapter purge nulls live links and
  retains device history.

**Machine-integration foundations (release 2 L10; the integration itself is DEFERRED, #76).**

- **No second bearer-token agent API.** A future printer agent is an ordinary enrolled printer Device
  speaking signed protocol v1; the reference guide's shared `AGENT_API_TOKEN` is not adopted. The two
  integration device routes (`device/integrations/queue`, `device/integrations/jobs/<id>/report`) are
  in the device route registry (`route_registry_r2.py`) with an EMPTY module tuple on purpose: the
  view answers 404 for the whole `machines.integrations` chain, so a space with it off reveals nothing.
- **Off by default.** `machines.integrations` (parent `machines`, requires `devices` and
  `machine_service`, `frontend_exposed=False`, `app_label="devices"`) gates every integration route
  (404 when off, staff and device alike). A device additionally needs an enabled
  `MachineTypeIntegration(kind=printer_agent)` for its bound machine's type; the kind binds only the
  built-in printer type and is created disabled. Nothing is scheduled for it.
- **Reports go through the workflow.** `started` only attaches the device to a request staff already
  started on its bound machine (starting picks the material pool, a staff decision) and creates the
  acknowledged `PrinterJob`; `completed`/`failed` are the existing immutable terminal report
  (`claim_result` -> `apply_report` -> `service_workflow_actions.complete/fail` -> `record_service_cost`).
  A failure is ALWAYS held for staff review (`claim_result(hold=True)`); a completion follows the
  binding's `auto_apply_terminal` (off by default). Repeats are no-ops; changes conflict. Applied and
  refused reports are audited `machine_service.agent_report_applied|refused` with `actor=None`.
- **The status snapshot is advisory.** It rides the signed heartbeat (`{"status_snapshot": {...}}`,
  schema 1): finite numbers clamped to fixed ranges, at most 16 spools, unknown fields refused, a
  bounded `clear_token`; stored as ONE `PrinterStatusSnapshot` row per device (overwritten), ignored
  when not newer (`stale`), dropped within 5 s of the last (`throttled`), never changing
  `Machine.status`, a request, consumption or money. Both new models are omitted from exports and
  tenant dumps (a moved device re-enrolls and is re-bound).

**Device Adapter media and data (decision 321).** Spec: `docs/device-adapters/media-and-data.md`. Eight child switches under `machines.integrations` (`.audio .talk .audio_recording .artifacts .detections .telemetry_history .diagnostics .offline_cache`), all default off and `404` when off. Never regress: audio is receive-only by default, talk is staff-only push-to-talk with an audit row per press, audio recording needs the notice acknowledged and keeps 3 days; every artifact is a PRIVATE staging-promoted object with a per-kind size cap and retention, the `adapter_artifacts` limit (default none), owner-readable only for their own job (never audio or log bundles), deleted at expiry and on space purge; a detection NEVER makes core pause, power off or cancel (it notifies); the offline access cache holds NFC digests only, is HMAC-signed with the per-device key, expires in minutes and uses the single `access_grants.can_use` function; offline decisions reconcile into the append-only access log idempotently; remote config refuses secret-like keys; telemetry history is bounded by the rollup sweep (raw 24 h, 1 min 7 d, 15 min 90 d). All new models are omitted from exports and tenant dumps.

**Device Adapter API v1 (decisions 310-312, 1.0.0).** Contract and routes: `docs/device-adapters/`.

- **An adapter is a Device of kind `adapter`**, never a user and never an audit actor (`actor=None`, the device id in
  metadata). Routes are `/api/v1/device/adapter/v1/...` in the SAME default-deny registry (`route_registry_adapter.py`,
  `devices.E001`) with an empty module tuple. The views enforce `machines.integrations` and each applicable
  child switch (`.access`, `.usage_billing`, `.video`) in the order defined by the signed-route contract.
  Staff routes (`/api/v1/admin/adapters...`, `adapter-bindings...`) need `MANAGE_DEVICES` plus the actor's
  machine scope for a machine target. An id outside the actor's tenant is 404.
- **An adapter reaches only its OWN enabled bindings, and only the capabilities each binding serves.**
  Binding misses use the route's unknown-target response under the signed-route contract. Event types
  must belong to a declared capability. The schema dicts exported to `docs/device-adapters/schemas/`
  validate payloads and refuse unknown fields.
- **Access decisions are made by the existing rules and fail CLOSED.** `access.authorize` / `session.start` call
  `machines.sessions_rules.refusal` (machine) or active-membership (door/space), map codes to the published reasons,
  and treat any unexpected error as `internal_error_fail_closed`. A denial never touches a live session. Every decision
  is an append-only `AdapterAccessLog` row plus an audit row. A session an adapter starts is a normal `MachineSession`
  (source `device`) through `sessions_service.start/stop`, so certification, check-in, booking, lockout, the frozen rate,
  the monthly session limit and the charge-tracking ledger are the same ones members obey; only a session THIS adapter
  started can be stopped by it (`device_job_ref`).
- **NFC and PIN credentials are digests only** (`AdapterCredential`: HMAC-SHA256 keyed by `SECRET_KEY` and scoped to the
  tenant, and to the user for a PIN). The secret is never stored, logged, audited or echoed. A PIN needs the member
  number on the card; 5 wrong PINs lock the credential for 15 minutes. One live credential per kind and member.
- **Poses are staff-only and device-bound.** `AdapterPose` is never on a public or member surface, never in a command
  log or the adapter's binding list, never in an export or tenant dump (omitted; re-calibrate on the target), and never
  echoed into audit metadata. Locate targets are tenant-checked (a storage location must exist on a product; items and
  boxes by id); a cross-tenant target is 404. Public inventory still never exposes a location, box or QR (above).
- **Controls and commands are audited with the staff actor and never echo params.** Lease/ACK delivery
  is at least once, with bounded attempts, a ten-minute TTL and the key version fixed at enqueue.
  Close expired commands before requeuing lapsed leases. Cap the lease at the command's TTL. An
  addressed late ACK that closes or requeues a command records `devices.adapter_command_ack_refused`.
  ACKs outside the current key's reach use the unknown-target response. If a child switch goes off
  after enqueue, lease selection refuses the command with `capability_switched_off`
  (`services_adapter_commands._undeliverable`), including a queued door `unlock`.
- **Signed adapter routes recheck live device and capability authority** before acting on a target.
  Validation and refusal order follow the signed-route contract above. OpenAPI request bodies use the
  validator's schema dicts (`devices/openapi_adapter.py`). Every typed `AdapterError` code must
  appear in `docs/device-adapters/` (a test scans).
- **Camera watch is opt-in, short and audited.** Staff only, five minutes, concurrent watches and monthly snapshots are
  limit keys (`adapter_watch_streams`, `adapter_snapshots`, default none); `adapter_bridges` limits enrolled adapters.
  Snapshot frames live only in the cache (one minute). An opt-in watch RECORDING is stored: `video/webm` or `video/mp4`
  only, a 512 MB cap bound into the signed upload, on the staging key of `adapter-recordings/<space>/<watch>` (never
  promoted; no route serves it back), kept `RECORDING_DAYS` (7). Retention deletes every version of BOTH keys and stamps
  `recording_purged_at` only after storage confirmed it (`services_adapter_recording.purge_recordings`, retried by the
  next sweep on failure); the devices module purge collects both keys of every recording and artifact
  (`devices_private_keys`). Never mark a row purged over a delete that was not confirmed.
- **All ten adapter models are omitted from data_export and tenant dumps** (`classification_adapter.py`,
  `catalog_adapter.py`); every User FK has a decision (`merge_registry_rows_accounts`); purge deletes them first
  (`module_purge_collectors_devices.delete_adapter_rows`).

## Machine access (decision 319) -- the Space Manager grants machine use; certifications gate nothing

- **One function decides.** `apps/machines/access_grants.py::can_use(member, machine) -> (allowed, reason)` (and `can_use_type` for callers that hold only a machine type) is the only place that decides "may this member use this machine". Reasons are `no_machine_access` and `machine_access_expired`. Sessions (`sessions_rules.require_can_start`, which the adapter `access.authorize` and kiosk use through `refusal`), job requests (`service_workflow_actions.submit`, `service_workflow_review` resubmit), machine bookings (`bookings.services_bookings._require_certification`, now a machine-access check, also used by event machine links), and guest machine modes (`guest_access`, `include_open=False`) all call it. Do not add a second check, and never reintroduce a certification, training or induction refusal.
- **Authority is the existing machine authority.** The Space Manager and superadmin may grant anything; a Machine Manager only inside their machine scope (`access.is_machine_admin` for a machine, `access.can_create_machine`, the TYPE link, for a type-wide grant). No new RBAC action. Cross-tenant ids are a 404. Every grant, renewal, revoke and open-to-all change writes an audit row (`machine_access.*`, `machine.open_access_changed`).
- **A grant is never deleted.** `MachineAccessGrant` (member, one machine OR one machine type by a DB check constraint, granted_by, expires_at, note, revoked_at/revoked_by); revocation sets the revoked fields, a renewal updates the live row. `Machine.open_to_all_members` (default off) needs no grant and never admits a guest-pass holder.
- **A grant belongs to ONE makerspace (decision 336k).** Built-in machine types have `makerspace` NULL and are shared by every space, so the live-grant unique constraints are `(makerspace, member, machine)` and `(makerspace, member, machine_type)`, and every lookup (`grant_access` renewal, `can_use`, the member list, migration `0040`'s `_ensure`) filters on the space. Space B never renews, re-notes or reveals space A's grant for the same person. A type lookup that must admit built-ins uses `Q(makerspace=space) | Q(makerspace__isnull=True)` — `makerspace__in=[space, None]` silently drops the NULL. A grant outside the caller's machine scope answers revoke with 404, and bulk grant looks up only the space's active members, so neither confirms that a row or an account exists. The expiry notice sweep runs only for live spaces with `machines` on, under `fanout_tenant_write`, and claims each row before sending.
- **Supervision stays a separate machine setting**; a supervised participant needs no grant while inside the session.
- **Certifications are history.** The models and rows stay (export, /control/ read-only, migration `0040` converts qualifying members, ungated machines and live guest certifications into grants, idempotently). The switches `machines.certifications`, `machines.certification_reminders` and `machines.induction_events` are in `RETIRED_FEATURES` (always off, hidden from settings); every certification and induction route answers 410 `certifications_retired` (`machines/retired.py`). Event certificates (Card Studio) are a different feature and are untouched.
- **The certification reports are retired history (decision 329).** `certification-holders` and `certification-coverage` are titled "(retired)", listed (catalogue, schedules list) only for a space with certification records (`operations/report_retired.py`), and refused for any NEW schedule; an existing schedule keeps running and the manual export keeps working. The command palette no longer offers them.
- **Wallet passes with `*.wallet_passes` off (decision 329).** No new pass is issued (request and a queued issue job both refuse); an existing pass receives only its ending (voided, revoked or expired) through the push, the refresh sweep and the PassKit web service (`wallet/service.update_allowed`; the web service answers 304 for any other change), so a revoked card never looks valid.

## Machine scoping — `MANAGE_MACHINES` is per person by type, and fails CLOSED

- **A machine maintenance run outside the actor's reach answers 404 (decision 230(d), D07-R11).** `POST maintenance/schedules/<id>/run` for a schedule whose machine is outside the machine types or machines a scoped Machine Manager or an uncovered Technician may reach answers 404, not 403: that schedule does not exist for them. Staff standing in the space who hold neither `manage_machines` nor `run_maintenance` answer 403 `permission_denied` after the Machines switch (593(1)), and an actor with no standing keeps the uniform 404.
- **Device adapters honour machine scope too (security review M5, decision 336(i)).** `devices/adapter_access.py`
  narrows adapter-level staff reads (access decisions, usage, events, commands, the adapter summary) to bindings
  the actor can manage; config push, config history and the push webhook need EVERY machine binding of the adapter
  in scope (`scoped_adapter(..., whole=True)`); a machine type's adapter safety profile needs type authority.
- **1.0.0 supersedes the type-only wording below: reach is types UNION machines.**
  `MembershipMachineScope(membership, machine)` (machines migration 0038) sits beside the type table and
  `role_scope_resolution.link_reach` returns both as the `(type ids, machine ids)` pair every consumer already
  unpacked. A machine link reaches that machine only, never its type (`scope_covers_type` stays type-only, so a
  per-machine person cannot create machines). Nothing listed still means nothing. Both `machine_manager` and
  `technician` are scoped roles (`member_scope_services.SCOPED_ROLE_SLUGS`); the Technician reads its links
  through `maintenance/repairs/authority.membership_reach`, unioned with its in-house contact's coverage.
  Staff invitations snapshot both lists (`machine_scope_snapshot` types, `machine_ids_snapshot` machines).
- **Tier 1 is per-person, type-only scope.** `machines/role_scope.py` resolves
  `MembershipMachineTypeScope(membership, machine_type)`. A Machine Manager reaches machines whose
  types are linked to that membership, including machines added to those types later. **No links means
  no machines.** `RoleMachineTypeScope` and `RoleMachineScope` are gone; there is no membership-to-machine
  scope table. Space Manager remains exempt, including future types; null `assigned_role` keeps the
  frozen legacy exemption. Foreign-tenant roles or links never confer reach.
  - **Data migration `makerspaces/0092_fixed_roles_data` never widens machine reach.** It copies old
    role TYPE links per person. Old MACHINE links are dropped, never expanded to their types, and
    listed in preview/audit as `machine_scope.dropped_machine_ids`. A nonempty machine-only old scope also drops Machine Manager
    from the mapped set (`machine_manager_dropped: machine-only scope`), avoiding the empty-scope
    notification fallback that would otherwise widen lifecycle alerts. An already empty old scope
    retains its existing behavior. Old EXEMPT authority mapping to Machine Manager enumerates all
    currently global/tenant types; future types need explicit assignment (a narrowing). Space Manager
    needs no links. The E1/E2 action exceptions and stopped-writer preview requirements are above.
  - **New assignments are deliberately inert until types are picked.** There is no automatic default
    scope seeder. “All machine types” links the currently available set; it is not a grant to future
    types. The internal resolver contract stays `EXEMPT` or `(type_ids, machine_ids)`, with
    `machine_ids = frozenset()`; query/service consumers retain their signatures and type paths.
  - **Tier 2 now requires a DIRECTLY granted `managing_action`** (`role_scope.grants_directly`, and
    its query-level twin `makerspaces_granting_directly`). This is the hole that made the whole
    feature nearly worthless: `IMPLIED_ACTIONS[MANAGE_MACHINES]` contains `MANAGE_PRINTING`, and the
    built-in `3d_printer` type's `managing_action` **is** `manage_printing` — so a role scoped to
    lasers alone still satisfied the type-manager check for every 3D printer in the lab, straight
    through tier 1's links. A valid direct `manage_printing` grant can supply type authority
    (Space Manager holds it; Print Manager is retired). Machine Manager receives printing authority
    through implication, so its per-person type links still apply. `rbac.can` is untouched, so nothing
    outside `machines/` changes. The object
    check and the list filter **must stay in step** — disagreeing is how a row lists and then 403s
    on click, which is why `capabilities_for_machines`' `_type_mgr` carries the same check.
  - **Tier 3 (per-machine operators) is untouched** — an operator row already names one machine.
  - **Machines audit 1.0.0 (per type and per machine).** Per-type settings reads follow TYPE
    authority (`access.can_create_machine`): `machine-types/<id>/job-settings` and
    `.../session-settings` answer 404 for a type outside the reader's links (writes were already
    gated by `settings_authority`). Audit rows of a pool bound to a machine TYPE follow that type
    (only a pool bound to neither machine nor type is shared, as `scoped_pools`). The live stream
    gives a type-scoped Machine Manager and a coverage-scoped Technician no `actor_id`/`target_id`
    for machine or repair hints (hints carry no type). `service-state` accepts an `issue_id` only
    for an issue the actor may read and about the same subject. Per machine: lockout, another
    member's live booking, or a live member/supervised session blocks THAT machine only — the
    `FIRST_IDLE` queue falls through to the next idle sibling in id order, and a staff-chosen
    machine in a live session refuses the start. Supervised sessions refuse a machine running a
    job and recheck down/lockout on every use. A retired machine's time is not bookable, and booking
    a machine's time runs the minors rule and the guest pass machine mode (`bookings/admission.
    _require_machine_person`, lazy imports). Pinned by `tests/machines/test_machine_scope_audit_0120.py`.
  - **A MACHINE-TYPE SLUG IS NOT UNIQUE, and three surfaces assumed it was.** Uniqueness is
    *scoped* (`uniq_global_machinetype_slug` among globals, `uniq_lab_machinetype_slug` per
    makerspace), so a makerspace may legally create a local type carrying a built-in's slug — and
    a global type must be `is_builtin` (`machinetype_builtin_is_global`). Filtering service data
    by slug therefore returned **both** types' rows, so one type's jobs appeared under another and
    a manager could accept or reject from the wrong section. The staff queue and typed manual
    usage now accept **`machine_type_id`**, which takes precedence; the slug parameter stays for
    existing callers, and a malformed id is a **400 via `_query_int`, never a silent fall-through**
    to the printer default. The frontend `isBuiltinPrinterType` mirrors
    `printer_capabilities.is_printer_type` (`makerspace === null && slug === "3d_printer"`) —
    matching the bare slug mounted the printer console for a generic service.
  - **The machine-service REPORT still discriminates on the SLUG, and switching it to the id is a
    crash.** `MakerspaceMachineServiceReportView` branches on `machine_type` to decide whether to
    emit `printer_metrics`; sending an id returns the generic report, and `PrinterServiceConsole`
    dereferences `printer_metrics`, taking the **whole Machines panel** into its error boundary.
    Requests and manual usage use the id; the report keeps the slug. A test that stubs the
    transport cannot catch this — the existing report test answered regardless of query string, so
    the regression test asserts on the **request URL**.

**Staff Machines console is organised as machine type → everything of that type, on PER-TYPE
SUBPAGES.** `MachinesPanel` is the container: it owns the queries (machines, types, and ONE
canonical pool query), the status filter, the service drafts, the create form and the drawer, and
routes between an index of type cards (`MachineTypeCards`) and one type's page (`MachineTypePage`,
which replaced the collapsible `MachineTypeSection`); `SharedConsumablesSection` owns unbound pools.
- **The URL is `/admin/machines/<id>-<slug>` and THE ID IS AUTHORITATIVE.** Machine-type slug
  uniqueness is only *scoped* (`uniq_global_machinetype_slug` / `uniq_lab_machinetype_slug`), so a
  makerspace may legally own a local type carrying a global built-in's slug and both appear in one
  console — three shipped surfaces have already served one type's jobs under another by keying on
  the slug. `parseMachineTypeSegment` reads the leading integer; a malformed segment is "no
  selection" (the index), never a silent fall-through to a default type.
- **`StaffWorkspace` canonicalizes the URL to the active tab's path, so the subpath had to be
  threaded through it** (`keptStaffSubPath`) — otherwise the redirect fires on every load and strips
  the segment, and no per-type link can survive its first render. Subpaths are opt-in per tab
  (`TABS_WITH_SUBPATHS`): every other tab still normalises trailing junk away, and relaxing that
  globally would change how existing bookmarks resolve. The rule is extracted from the component
  precisely so a test can hold it — the panel's own tests mount a router at the deep link and stay
  green with it reverted.
- **A single reachable type renders its page INLINE at the index URL; it does NOT redirect.**
  Redirecting would make the index — and with it machine creation, machine-type configuration,
  shared pools and the delegated recipient picker — permanently unreachable for exactly the scoped
  maintainer those controls exist for. Rendering inline also removes the redirect loop, the
  flash-redirect and the one-versus-many decision during loading.
- **An unknown or unreachable id normalises to the index, and only once BOTH server-scoped sources
  have settled successfully.** Judging on the types query alone contradicts the navigable nested
  fallback; judging while loading bounces every direct link; judging after a failure turns a network
  blip into an apparent permission revocation.
- **The machines query walks EVERY page** (`?page=N`, never DRF's absolute `next`, which
  `staffRequest` would prefix with the API base into a malformed URL). The cards state a count and a
  status roll-up as fact, so a first-page-only read prints a wrong number rather than an obviously
  truncated list.
- **`useServiceDrafts` lives in the container, not the page.** Only one type is mounted at a time
  now, so a hook inside the page would discard a half-typed service form on every navigation.

Load-bearing details that carried over unchanged:
- **Three DISTINCT pool concepts.** *Type display* pools are bound to a machine of that type;
  *shared display* pools (`machine_id === null`) appear ONLY in the Shared section, ending the
  duplication where a shared pool rendered under every compatible type; *form-usable* pools are
  shared pools **plus pools bound to the machine selected in that form** — the UI previously
  offered every pool bound anywhere in the type while the backend rejected them. Pool **creation**
  lives in the Shared section only, because both former create forms omitted `machine_id` and
  could therefore only ever produce shared pools.
- **Pages derive from TYPES, never from status-filtered machine rows** — a status filter
  matching nothing must still render that type's queue, manual usage and bound pools. But the
  type list is **merged with the nested `machine.machine_type`** as a display-only fallback: the
  two requests are independent, so building the index from the types response alone makes machines
  **vanish** whenever it fails or goes stale. Those fallback types **are navigable** (the machines
  list is server-scoped too, so a machine the server returned implies a reachable type) but grant no
  creation authority, because nested copies carry no `can_create_machine`. The governing rule is
  "navigate from server-scoped responses only, never from inferred action strings".
- **Drafts must reset after a completed ACTION.** Drafts live in `useServiceDrafts` keyed by
  machine-type id;
  clearing only `action` on success left the previous job's machine, pool and grams in the form, so
  confirming a prefilled value could **reserve or reconcile the wrong consumable amount**.
  `clearedActionDraft` resets the values with it.
- **Service transitions must invalidate `machineKeys.list`**, not just service queries: they change
  the assigned machine's status and usage hours, and the integrated row would otherwise stay stale.
- **Two service implementations, never three** — `MachineServiceConsole` takes a fixed
  `machineType` prop; the printer console keeps its genuine differences (planned/actual grams,
  reprint, printer reports) and **lost its duplicate roster/create panel**, which meant restoring
  `type_payload.model` to the shared create form and the machine row: that roster was the only
  place a printer model was ever written *or* displayed, and `run_machine_model` reads it.
- Pool load failure renders at **panel level**, because pools feed every type's forms while the
  Shared section may be collapsed; and the empty-machine copy requires a **successful** load, or a
  failed request tells the operator no machines are registered.
  - **FIVE SERVICE SURFACES BYPASSED THE SCOPE ENTIRELY until Phase 5 (2026-08-12).** Each resolved
    a machine (or a service request) by **makerspace alone**, so a laser-scoped maintainer reached
    every printer: typed manual-usage **GET** and **POST** (`views_machine_service_printer`), the
    optional `service_request_id` on that POST (scoped machine, unscoped request — attach a laser
    job's usage to a printer), **pool creation**'s bound `machine_id`, and **staff service-request
    submission** (`views_machine_service`), where an out-of-scope maintainer created a request that
    fired notifications, audit and quota and which they then could not see.
  - **`service_workflow.start()` takes a REQUIRED resolved machine scope, and the scope constrains
    the CANDIDATE QUERYSET, not the winner.** `FIRST_IDLE` picks the first idle machine before any
    scope consideration, so checking the chosen machine afterwards **rejects an authorized start**
    whenever an unauthorized machine sorts earlier — the failure is a wrong outcome, not a 403,
    which is why the regression test asserts on `assigned_machine_id` rather than status. The
    argument is **required** so a future call site cannot silently revert to unscoped behaviour; the
    view resolves the actor's scope and passes it, keeping general RBAC out of the workflow kernel,
    and trusted kernel tests pass `role_scope.EXEMPT` explicitly.
  - **The machine-type list is scoped, and VISIBILITY IS NOT CREATION AUTHORITY.** It previously
    returned every global and tenant type once the actor could see any machine, so per-type sections
    would render headings a role cannot reach. "Reachable" is the union of linked types (**including
    types with zero machines**), types reached through direct type-manager authority and explicit
    operator machines; a **shared machine-less pool does NOT make a type reachable**.
    `can_create_machine` needs type authority; an operator-reachable type alone does not authorize
    another machine of that kind. The console must filter its
    creation selector by it, or it offers an action that can only 403. The field lives on a
    **dedicated** `serializers_machine_types.MachineTypeAccessSerializer`, never on the shared
    `MachineTypeSerializer`, which is nested inside machine responses and reused by create/update
    where the actor context is absent; for the same reason the frontend `MachineType.can_create_machine`
    is **optional** — nested copies genuinely lack it, and absent correctly reads as no authority.
  - **The makerspace-level surfaces AND it in too** (Phase 3), or the narrowing would have been
    cosmetic: the queue, the detail view, service files, consumable pools, machine payments,
    publicity and the machine-service report were each gated on `MANAGE_MACHINES` alone, so a
    laser-scoped role still read every printer job, its costs, its uploaded CAD and its requester's
    contact details. `role_scope.scoped_related_q` is the shared helper; **callers name the lookup
    paths explicitly** because the route from a row to a machine is genuinely per-model and often
    plural — a service request reaches one through `assigned_machine` (null until allocated),
    through its bucket, and through its queue's machine **type**. Naming them at the call site is
    what makes a missed path reviewable. Reports take a resolved scope
    (`build_machine_service_report(..., machine_scope=)`); `None` means "no actor to scope by" (the
    report registry, the superadmin aggregate) and matches everything, and an EXEMPT actor resolves
    to an empty `Q()` so their report is the query it always was.
    - **A collect-only role is added back untouched.** Machine scoping narrows the
      `MANAGE_MACHINES`-derived scope only; `COLLECT_SERVICE_REQUEST` is a different action and
      front-desk handover has nothing to do with which machines a team runs.
    - **Consumable pools with no machine stay visible to everyone** holding `MANAGE_MACHINES` in the
      space — shared stock belongs to no team, and hiding it would make shared filament unmanageable
      by everyone rather than by the wrong people.
    - **Deliberately NOT narrowed:** `views_notification_recipients` (`MANAGE_MACHINES` there
      selects who *receives* maintenance alerts — makerspace configuration, not machine data) and
      `reconciliation.list_payments` (already gated on `MANAGE_MAKERSPACE`, which is exempt anyway).
      The reconciliation **bulk** path is narrowed, via `_require_subject_authority`.
  - **The console owns per-person type links:**
    `GET/PUT /admin/makerspaces/<id>/memberships/<membership_id>/machine-scope`, backed by
    `MemberMachineScopeView` and `machines/member_scope_services.py`, accepts only
    `{machine_type_ids}`. `MemberMachineTypes.tsx` edits server-provided `available_machine_types`
    from the Users and Members rosters. First save Machine Manager, then pick types; an empty
    selection grants no machines. Space Manager/null-primary/non-machine memberships return
    `scoping_applies:false`; PUT refuses with 409, including “assign a role first” for null primary.
    The editor must show that refusal instead of reporting a successful no-op.
    Saves replace the full set, reject unknown/foreign IDs with 400 and audit
    `staff.machine_scope_changed` only on change. The service requires the existing makerspace-first,
    membership-second locks and revalidates authority; immutable roles need no new role locks.
    Role/scope saves invalidate roster, membership, member-scope and auth/me caches and refresh the
    session driving navigation. The service remains in `apps.machines` for tombstone separability.
  - `can_create_machine` needs a type link (or existing exempt/direct-type authority).
    `can_see_machines` uses assigned types, direct type authority or live operators. Type listings
    include assigned types with zero machines and operator-reachable types without creation rights.
    Machine-bound pools follow their machine's type; unbound shared pools keep existing visibility.
    Resolution always ANDs the makerspace, so a cross-tenant link stays inert.
- **`COLLECT_SERVICE_REQUEST` splits job handover out of `MANAGE_MACHINES`.** Collecting a finished machine job is a front-desk act; `MANAGE_MACHINES` is the whole machine lifecycle, so requiring it to hand someone their print forced a front-desk role to also be able to retire a printer. `IMPLIED_ACTIONS[MANAGE_MACHINES]` now includes it, which is why the split needed **no migration and caused no regression** — every Space Manager and Machine Manager already holds `MANAGE_MACHINES`. `_manageable_request(actor, pk, action)` in `views_machine_service` takes the required action per operation: **only** collect passes the narrow one; accept/reject/start/complete/fail/reprint/create keep `MANAGE_MACHINES`. A collect-only actor's queryset is narrowed to `COMPLETED` rows (`_collect_only`), so the queue, drafts and in-progress work stay invisible — the list and detail reads are allowed on the narrow action precisely so the narrowed view has something to show. The action was deliberately **not** granted to anyone by migration: widening real permissions on deployments that never asked is not a migration's job.
- **Collection is CUMULATIVE with machine scope, and the two partitions must stay separate
  (phase 6a).** A role holding scoped `MANAGE_MACHINES` **and** a **directly** granted
  `COLLECT_SERVICE_REQUEST` previously got neither the union nor front-desk breadth, because the
  code recognised only makerspaces that were collect-*only*. The contract is now
  `machine-scoped rows (all statuses) UNION makerspace-wide COMPLETED rows where collect is
  granted DIRECTLY`, split across **two** querysets in `views_machine_service_common.py`:
  `_read_or_collect_queryset` (list, detail, collect) and `_manage_queryset` (every lifecycle
  mutation, plus service files). Adding the union to one shared queryset would have let an
  out-of-scope completed job reach `reprint` and any future completed-state action. An
  **implied** collect grant must never activate the second arm.
  - **`role_grants_directly` exists because `grants_directly` short-circuits on superadmin.**
    That short-circuit is right for tier-2 type authority (it does not come from a role row) and
    wrong for "did this role grant this?". `actions_for_membership` **expands implied actions** —
    so `MANAGE_MACHINES` implying collect would make the union fire for a role that never stored
    it. The role-only variant reads `granted_actions` directly.
  - **Organization collection has its own direct-grant predicate and no machine arm.**
    `organization_grants_directly` uses the filtered organization vocabulary and the centralized
    servable organization-membership query, and is ORed only into the makerspace-wide
    `COMPLETED` collection partition. It never participates in `grants_directly`, type-manager
    authority, `_manage_queryset`, or service-file access. Thus a direct organization
    `collect_service_request` grant can list/detail/collect finished jobs, while pending and
    in-progress jobs and every lifecycle/file operation stay unavailable; organization
    `manage_printing` likewise grants no machine or machine-type manager authority.
  - **`_machine_partition_q` resolves exemption with `role_scope.manage_scope_for`, NOT with
    `makerspaces_for_action(...) is rbac.ALL`.** Those disagree for a global superadmin who also
    holds an explicit machine-scoped membership: `manage_scopes_for` narrows them to that role's
    links, yet they still answer `ALL` at the action level — so the `ALL` shortcut (inherited from
    the pre-6a `_narrow_to_machine_scope`) handed them every row and their machine links did
    nothing. `manage_scopes_for` already answers correctly for both shapes: EXEMPT when a
    superadmin has no membership there, the role's links when they do.
  - **AN EMPTY `Q()` IS THE IDENTITY FOR `filter` AND AN ANNIHILATOR FOR `|`.** Django's
    `Q._combine` short-circuits a falsy operand, so `Q() | Q(status=COMPLETED)` returns
    `Q(status=COMPLETED)` — not "everything OR completed". Representing "unrestricted" as `Q()`
    therefore **inverted** the union for unrestricted actors, narrowing them to COMPLETED rows and
    hiding the whole live queue (a superadmin's detail view 404'd on every pending job).
    Unrestricted is now `None` and callers branch on it. `scope_q_for` may still return `Q()`
    because every one of its callers only ever passes it to `.filter()`.
- **The dashboard narrows machine counters and OMITS non-machine ones — two INDEPENDENT
  decisions (phase 6a).** `build_dashboard` takes `machine_scope` (narrows machine-derived
  counters) and `machine_only` (whether the non-machine counters appear at all). Conflating them
  was wrong, because authority is **action-based and cumulative**: a combined membership can hold
  `VIEW_INVENTORY` *and* a scoped `MANAGE_MACHINES`, and treating "has a machine scope" as "is a
  maintainer" silently removed hardware and stock counts that role is independently authorized
  for. Machine scoping must narrow machine data without revoking another granted action.
  - **The response carries a server-derived `scope_mode: "machine" | "full"`.** `DashboardPanel`
    renders an absent field as `0`, so omission alone silently reads as "nothing to do". The
    frontend must **not** infer exemption from effective actions — that cannot express a
    null-`assigned_role` legacy membership, which is exempt.
  - **Printing is identified by the GLOBAL built-in printer type ID, never the slug.** Slug
    uniqueness is scoped (`uniq_global_machinetype_slug` / `uniq_lab_machinetype_slug`), so a
    makerspace may legally own a local type slugged `3d_printer`; filtering by slug counts its
    jobs as prints. Mirrors `printer_capabilities.is_printer_type`.
  - **`prints_awaiting_collection` follows COLLECTION authority, not machine scope**, or the tile
    disagrees with the Handover queue it links to — a job actionable there and invisible here. It
    is built as a **separate queryset** rather than by OR-ing the scope clause, precisely because
    of the empty-`Q` collapse above.
  - **Asset warranties are inventory data.** A machine-only maintainer sees only their own
    machines' warranty rows; a mixed role also keeps asset rows, which machine scoping has nothing
    to say about. Maintenance schedules are always scoped, since a schedule names a machine and
    there is no non-machine remainder.
  - **Organization-only authority deliberately does not open this dashboard or the notification
    inbox.** Both remain rooted in local membership visibility: their mixed, makerspace-wide
    projections have narrower parity than the action-specific surfaces converted for organization
    reach. This exclusion is intentional, not a missed `scope_by_visibility_or_action` conversion.
- **The hardware `requests` tab is hidden when `canSeeHardware` is false.** It previously also
  passed for `canSeePrinting`, so a machine-only role got a tab whose panel renders no hardware
  rows at all — only a pointer to Machines. Hardware API authorization is **untouched**; a
  deep-linked or stored route normalises to the actor's first allowed tab rather than rendering a
  dead-tab denial.
- **A NARROWED RECIPIENT RULE MUST NOT SUPPRESS THE DEFAULT FOR SUBJECTS IT DOES NOT COVER
  (phase 6c2).** This was a live bug, not a consequence of the delegation feature.
  `staff_emails_for_feature` and `staff_user_ids_for_feature` asked
  `has_selection(makerspace, feature, event)`, which **ignored `scope`** — so once any row existed
  for a (feature, event) the selection became authoritative, and if every row was scoped to the
  lasers while the alert was about a printer, `selected_*` matched nothing and **the printer
  warning reached nobody**. `has_selection` now takes `scope` and is True only when at least one
  row **covers** the subject (`recipient_scope_matching.rule_covers`), so an uncovered subject falls
  through to the action-based default. That restores the module's governing rule: everything here
  fails **OPEN** — over-notifying is recoverable, a missed maintenance warning is not.
- **PRECEDENCE APPLIES ONLY AMONG ROWS THAT COVER THE SUBJECT (phase 6c2).**
  `_selected_memberships` chose one responsible row per membership — members-wide first, then
  role, then user — and tested `rule_covers` **after**. So a members row scoped to the printers
  was picked for a laser alert, failed coverage, and skipped the membership, meaning the
  laser-scoped role row that *did* cover it was never consulted and **the alert reached nobody**.
  That is the same suppression `has_selection` was fixed for, one level further down, and 6c2 makes
  the pairing ordinary: a delegated laser rule sits beside a preserved space-wide members rule by
  design. Rows are filtered by coverage **before** precedence is applied.
- **THE ACTION-BASED FALLBACK IS SCOPED TOO, BUT NO LINKS MEANS UNCONFIGURED, NOT "REACHES
  NOTHING" (phase 6c2).** Once `has_selection` learned to fall through per subject, the fallback
  became reachable for an alert naming a machine — and it predates machine scoping, so it would
  mail every `MANAGE_MACHINES` holder the printer's maintenance detail, including a laser-only
  maintainer who cannot open that machine in the console. `recipients.reach_filter_for` narrows it.
  **The asymmetry with access is deliberate and must not be "fixed":** for access, a
  machine-managing role with no links reaches nothing (fail closed); here the same state means the
  role was never configured, and treating it as "reaches no machine" would mute a space's
  maintenance mail the instant an alert named a machine. The filter therefore removes a membership
  only when its role holds links that genuinely exclude the subject. Exempt actors always admit,
  so a machine nobody is scoped to still reaches whoever administers the space, and alerts naming
  no machine admit everyone — leaving every non-machine feature untouched.
- **Delegated recipient rules: a maintainer edits their own partition and nothing else
  (phase 6c2).** Behind the `notifications.delegated_recipients` feature (SM-writable,
  **default OFF**, and OFF means *invisible* — today's 403, not a greyed editor). Authority is
  `feature_enabled(...) AND role_scope.is_machine_only(...)`, and **maintenance only**;
  `MANAGE_MAKERSPACE` keeps full authority over every feature.
  - **`PUT` deletes by an explicit id list, and for a delegated actor that list is only the rows
    ENTIRELY within their reach.** A full replace would have destroyed space-wide and other-team
    rows the actor cannot even see. `row_fully_reachable` returns **False for a row with no scope
    links** — that is what preserves a space-wide policy — and False for any category link, since
    `manage_scope_for` grants no category reach (fail closed).
  - **A rule with no scope links means "everything", so a delegated actor may never write one**, or
    a narrow grant authors space-wide policy. A multi-type rule needs **full** coverage to edit, or
    one team silently narrows another's.
  - **Identities are validated, not merely offered.** The picker shows a delegated actor their own
    role and the teammates holding it; the API refuses anything else. Accepting identities the
    editor never presents is the inverse of a list that 403s on click — it would let a narrow grant
    point alerts at an arbitrary colleague or a role it does not hold.
  - **Hidden policies surface as an identity-free marker** (`{feature, event, count}`) — never full
    rows (which expose recipient identities and role configuration to a narrow grant) and never
    silence (which makes the operator reason wrongly about fallback).
  - **Chat destinations and `receives_notifications` stay Space-Manager-only** and were deliberately
    not widened.
  - **A `requester`/`members` row is SHARED, and is merged rather than replaced.**
    `uniq_notification_recipient_special` is `(makerspace, feature, event, kind)`, so exactly one
    such row can exist per event — two teams wanting "notify the requester for MY machines" are
    describing one row, and delete-then-insert cannot express that (the second team's insert tripped
    the constraint and surfaced as a misleading "a Space Manager-managed policy already uses one of
    these recipients"). `recipient_rule_merge` therefore strips only the links inside the delegate's
    reach and adds their submission back. Refusing the two kinds outright was tried and reverted: it
    removes a capability the design intends, and a pre-existing test asserts a delegate CAN write a
    scoped `requester` rule.
    - **`_manageable_identity` returns True for these two kinds**, reversing the original rule.
      They name no identity at all, so scope is the only question — and refusing them meant a
      delegate could not round-trip their own save. **The accepted consequence is that SCOPE IS
      OWNERSHIP here: `created_by` is never consulted, so a delegate may delete a Space Manager's
      special row lying entirely inside their reach.** That is already the contract for a `role`
      row naming their own role, and the schema carries no per-link contributor provenance to
      express anything finer. Pinned by a test rather than left implicit.
    - **A partially-overlapping row is PROJECTED, not hidden.** `payload` would otherwise omit it
      and the delegate's successful save would read back as absent — the same "looks dropped"
      defect the merge exists to remove. `project_special_row` emits their own links only, with
      **`id: None`** (PUT is not id-addressed, nothing reads it, and the real key would disclose a
      row they do not own), and the row is *still* counted in `managed_policy_markers`. The
      projection and the merge **share `owned_links`**, or an untouched form silently changes
      policy on save.
    - **A link-less row is refused with a 400, never narrowed or silently no-oped.** No links means
      EVERYTHING, so adding the delegate's links would shrink somebody else's space-wide policy.
      Omitting the kind leaves it untouched.
    - **Delete-on-last-link is UNREACHABLE by construction** (a preserved row always keeps an
      out-of-reach, cross-tenant or category link) and is kept only as a fail-safe, because a
      linkless leftover would silently promote a narrow rule to space-wide. It counts remaining
      links **through the link models, never `row.machine_type_scopes.count()`** — the service hands
      these rows over `prefetch_related`, and a populated related manager answers `.count()` from
      that stale cache, reporting one link for a row that has none. Driven by a direct unit test,
      since no API path reaches it.
    - The marker copy names **no author**: with a shared row the hidden remainder may be another
      maintainer's links, so "a Space Manager-managed policy" would often be false.
  - **`revalidate` refreshes the identity gate as well as the reach**, and the success response
    serializes with `keep.reach` — both were resolved before the makerspace lock, so a concurrent
    role reassignment or scope narrowing left the write and the reply using authority the actor no
    longer held.
- **`role_scope.is_machine_only` is the ONE answer to "is this actor a per-type maintainer and
  nothing else" (phase 6c1).** Shared by the dashboard's non-machine counters and the in-app
  notification inbox, because two copies would drift and the failure is silent — a surface that
  keeps appearing for the very role it was meant to hide from. Three conditions: holds
  `MANAGE_MACHINES`; resolves to a **non-EXEMPT** scope (so space managers, membership-less
  superadmins and null-`assigned_role` legacy Machine Managers are excluded); and holds neither
  `VIEW_INVENTORY` nor `MANAGE_MAKERSPACE`. `MANAGE_PRINTING` deliberately does not count —
  `MANAGE_MACHINES` implies it, so asking `rbac.can` would make the answer always False and the
  whole predicate inert. A role that **stores** `manage_printing` is exempt, read through
  `role_grants_directly` — same distinction, and the same reason, as
  `procurement.access.machine_type_scope`. The batched copy in `accounts/serializers.py` must read
  the stored grant too: its `actions` set is the *expanded* one, where the implication is always
  present.
  - **`AuthMembershipSerializer` in `accounts/views.py` is the documented contract for this
    payload, and it is easy to forget.** `user_payload` emits the dict; the inline serializer is
    what reaches `openapi-schema.json` and `api.ts`. Adding a key to the dict alone leaves a
    generated client unable to discover it — and a schema-sync check still passes, because nothing
    told spectacular the field exists. `can_configure_machine_types` had been undocumented that way
    since it shipped. **Two exact-payload tests pin this dict** (`tests/accounts/test_auth_payload_l4.py`
    and `tests/test_auth_profile_scope.py`); both must be updated, and they exist to catch exactly
    this drift.
  - **The inbox is withheld, not scoped.** A `Notification` carries no machine provenance and its
    `read_at` is makerspace-wide, so one team's acknowledgement silences the row for everyone.
    Accepted cost: a scoped maintainer gets no in-app alerts and relies on email/chat, where
    per-event recipient rules already narrow by machine. Adding provenance plus a per-recipient
    read state is the alternative and is its own phase. All four endpoints share
    `_makerspace_for_manager`, so the denial is one check rather than four.
  - **The console reads `is_machine_only` off the membership** (`/auth/me` + `/auth/login`, beside
    `can_configure_machine_types`) and passes it into `getStaffAccess`; it must not be re-derived
    from effective actions, for the same reason as `scope_mode` and `machine_type_required`. It is
    resolved with the **batch** `manage_scopes_for_memberships` — the per-actor call would put an
    N+1 behind both endpoints, which is the query budget that payload is written to protect. The
    tab is **omitted**, not permission-hidden, and the unread badge lives inside that link so it
    stops polling with it. The flag defaults permissive so a caller that has not loaded it yet does
    not flicker the tab away.
- **`ToBuyItem.machine_type` narrows procurement, and `NULL` means LEGACY — never "shared"
  (phase 6b).** `MANAGE_MACHINES` implies `MANAGE_PRINTING`, and `procurement/access.py` keys the
  PRINTING stream off that action, so a laser-scoped role read **every** printing To Buy row in the
  space: `vendor_name`, `actual_unit_cost`, `purchaser`, `link` and every attached receipt.
  - **A NULL row is visible only to scope-exempt actors**, under an explicit "Unassigned" heading.
    Reading NULL as "shared" would have exposed every pre-migration row to every maintainer — the
    exact leak the phase exists to close. Migration `procurement/0007` therefore infers a type
    **only from durable provenance**, in order: `resulting_machine`, then a **machine-bound**
    `source_pool`, then a machine-bound `resulting_pool`. Everything else stays NULL. Never guess
    from `name`, `kind` or the creator's role: a wrong stamp hides a row from the Space Manager who
    created it, which is worse than leaving it unassigned.
  - **`access.machine_type_scope` returns `None` for "not narrowed" and an EMPTY SET for "narrowed
    and reaches nothing".** Callers must test `is None`; conflating them makes a role with no links
    fail *open*. Three exits, in this order: no `MANAGE_MACHINES`; scope-EXEMPT; or the role
    **stores** `MANAGE_PRINTING`. The last one matters because only the *implied* grant is the leak
    — a role whose `granted_actions` really lists `manage_printing` was given that stream
    deliberately, and revoking it because the role also gained machine duties is the mixed-role
    mistake from the dashboard. EXEMPT is checked first, or a legacy null-role membership's frozen
    action set would answer that question instead. Read with `role_grants_directly`.
  - **Use the person's linked TYPE ids only.** There are no per-machine membership scope links.
    Type-assigned Machine Managers see those types' printing To Buy rows; Space Manager sees all.
    A tier-3 operator grant does not confer procurement authority for the machine's whole kind.
  - **`kind` stays server-derived and orthogonal**, and the narrowing applies to PRINTING rows only
    — hardware rows survive for a role that independently holds `EDIT_INVENTORY`.
  - **Scoping the list is not enough; `procurement/access.py` is stream-based, so the object
    endpoints were the real hole.** One `scope_items` helper feeds list, detail get/patch/delete,
    export, both move endpoints and `resolve_item` — and `resolve_receipt` delegates to
    `resolve_item`, so the receipt-pk paths (url, delete) are scoped transitively rather than by a
    second copy of the rule.
  - **`machine_type_required` is SERVER-derived** (`access.machine_type_is_required`, the same
    predicate `validate_machine_type` enforces) and shipped on the options endpoint. The console
    originally inferred it from effective actions plus `role_id !== null`, which is the mistake
    `scope_mode` exists to prevent: a null-`assigned_role` legacy membership is exempt and cannot be
    expressed client-side, and "holds `manage_machines`" is a different question from "is narrowed"
    (a `MANAGE_MAKERSPACE` role holds it and is exempt). It defaults to `false` while the query is
    in flight, so the form never demands a value before the options that satisfy it exist.
  - **`select_for_update()` cannot be combined with `select_related()` on a NULLABLE FK.** Postgres
    rejects it outright — *"FOR UPDATE cannot be applied to the nullable side of an outer join"* —
    so `move_to_printing` must not select-related `machine_type`; it lazy-loads in one extra query,
    free next to the writes that transaction already performs. `makerspace` is non-nullable, so its
    INNER JOIN is fine to lock against.
  - **The type cannot be retagged away from durable provenance.** Because `scope_items` treats the
    column as an authorization label, relabelling a row that came from a real machine (or clearing
    it to the exempt-only NULL bucket) hides it from the team owning that machine and shows it to
    another, while contradicting the asset it names. Only a scope-exempt actor can reach that PATCH,
    so this is an **integrity** rule, not an escalation one. `validate_machine_type_provenance`
    refuses a mismatch; re-asserting what provenance already implies is a no-op and rows with no
    provenance stay freely taggable, so nothing is trapped — a mislabelled row is fixed by
    correcting the provenance, not the label.
  - **A BARREL SPLIT MUST NOT MAKE SUBMODULES IMPORT EACH OTHER.** Extracting the export view into
    `views_items_export.py` while leaving the shared constants in `views_items.py` created a real
    cycle — `views_items_export` imported `views_items`, which imported `ToBuyExportView` back at
    the **bottom of the file** — so importing the export module *first* raised
    `ImportError: cannot import name ... from partially initialized module`. It stayed hidden
    because the urlconf always imported `views_items` first. Shared constants and query helpers
    live in a neutral `views_common.py`; submodules depend on it and never on each other, and
    `views.py` is the only thing that names the public surface. Verified by importing **each**
    submodule first in its own process, which is the check that fails when this regresses.
  - **A migration test must pin every app whose historical model it instantiates.**
    `MigrationExecutor.project_state(targets)` replays only the named targets and their
    dependencies, so `makerspaces` left unpinned yields a historical `Makerspace` behind the real
    table; Django applies field defaults in Python rather than DDL, so the INSERT omits newer
    columns and Postgres rejects the NOT NULL. Rewind the full graph forward in `finally`.

- **RETIRED by decision 319 (see "Machine access" above; `machines/certifications.py` no longer has `require_certification`) -- Certification gating (forward plan phase 5, 2026-09-04) was one function and failed CLOSED.**
  `machines/certifications.py::require_certification` is the only place that decides "is this member
  trained"; `service_workflow_actions.submit` and `services_bookings.create_booking` call it and let it
  raise. It is a no-op while the `machines.certifications` feature is off or the `machines` module is
  uninstalled (a bookings-only space is never gated by a module it lacks — `BookableSpace.machine_type`
  is nullable and the import is lazy), and once on, no resolvable membership or no live grant is a
  refusal, never a pass. Requirements live on the **machine type** (`CertificationType`, flags
  `is_required_for_service` / `is_required_for_booking`), so adding a machine cannot un-gate it; a grant's
  expiry is the **stored** `expires_at`, so tightening `validity_days` later cannot retroactively
  invalidate correctly-issued training. Authority to define types, grant, revoke or **override** is
  `access.can_create_machine` — machine-TYPE authority, never a per-machine link — and every honoured
  override writes `certification.override` naming the type it skipped. Types are deactivated, never
  deleted (grants are evidence); grants are revoked, never edited. Publication is consent, not
  configuration: certifications reach the maker profile only through `MemberProfile.show_certifications`,
  a separate opt-in from `is_visible`, and reach a printed card only when the template lists the
  `certifications` field.

- **Machine-service queue ETA and cancellation (decisions 44/45) cover EVERY machine type.**
  The forecast is derived, never stored: `service_queue_eta_core.Timeline` simulates one
  (makerspace, machine type) timeline across every bucket/queue sharing those machines, assigns
  only ACCEPTED rows in `created_at, id` order to the earliest-free compatible machine (a forecast
  tie-break, not a dispatch policy), honours `ServiceQueue.capacity` including slots held by running
  jobs on excluded or unassigned machines, and withholds (`unavailable`, both timestamps null) rather
  than guessing when a required duration or a machine's availability is unknown. Capacity is
  `is_active` and status IDLE/RUNNING, but a coherent in-progress row governs availability whatever
  the flag says (C8) — `start()` refuses a machine that still has an in-progress row. Counts stay
  scope-local and agree with the legacy `queue_position` fields. The ORM adapter makes at most four
  SELECTs per tenant snapshot, loads scalar columns only and is request-scoped; serializers read the
  snapshot from context, never the ORM. Staff `service_queue_summary` appears only where the actor
  may edit (manage) that machine and the tenant has `machine_service`.
  - **`cancelled` is terminal** (pending/accepted/in_progress → cancelled). Cancel releases any
    consumable hold with ZERO consumption through the kernel's reconcile (`actual_quantity=0`
    when `reserved_quantity` is set; the legacy gram branch only for pre-metering holds), never
    debits consumptions and never creates a payment; only a cancelled RUNNING job frees its
    machine. A cancelled RUNNING job still records its consumable cost through
    `consumable_costs.record_service_cost`, in the cancel transaction and the complete/fail lock
    order (decision 58) — a cost record only, never a charge. Staff (and, through the API, the
    owner) may confirm `consumed_quantity` for a RUNNING job (decision 61a): validated
    `0 ≤ amount ≤ hold` in the hold's own unit, it settles the hold with that consumed quantity
    (it stays taken from stock) and is what the cost record prices. Empty or 0 is the
    zero-consumption release; a waiting job refuses a non-zero amount. The staff form pre-fills
    elapsed ÷ estimated duration × planned quantity (capped at the hold); the member form hides
    the field and sends nothing. Staff reject releases holds the same way and keeps its pending-only meaning. Owner
    cancel is `member_id == caller` on the member surface
    (`/api/v1/member/machine-service/requests/<pk>/cancel`, plus the `by-token/<token>/owner`
    lookup), works with `membership` off, refuses claim/staff/platform sessions, and a bearer
    tracking token alone never authorizes a write. Staff cancel is manage-scoped only.
  - **Lock order is request-first everywhere (C1):** write fence → request → scope (pooled
    `ServiceQueue` row, or the bucket's own `Machine` row) → machine(s) → pool. The scope lock is
    taken only when the waiting head can change (accept, reject, reprint, cancelling a waiting
    row, start); complete/fail and cancelling a running row never take it. `start()` counts the
    queue's in-progress rows before locking the chosen machine and without a row lock (it can only
    over-count); a bucket start locks the bucket machine and the chosen machine in id order (C15).
    Linked typed manual usage follows request → machine → pool → attributed member `User`
    (`usage_attribution.validate_attribution`); submit and reprint lock the obligation owner
    (`lock_obligation_owner`) after their makerspace/target locks. `submit()` (pooled and bucket)
    takes the makerspace fence FIRST, then the queue / bucket machine — the device adapter's
    makerspace → … → request → machine order — so submit, the device adapter and the
    request → queue writers cannot form a three-way cycle. Staff cancel re-checks the actor's
    machine-type scope (`role_scope.covers_service_request`) under the row lock.
  - **Never join extra rows into a workflow FOR UPDATE, and lock the makerspace row FOR NO KEY
    UPDATE.** Django FKs are DEFERRABLE INITIALLY DEFERRED, so every commit takes FOR KEY SHARE on
    the makerspace (and other referenced rows) at COMMIT. A FOR UPDATE on those rows — directly
    (`require_module_locked`, `require_feature_locked`, `limits.check_quota`,
    `_require_module(locked=True)`, all now `no_key=True`, so a caller taking several of them
    never upgrades to FOR UPDATE) or via a
    `select_related` join without `of=("self",)` — deadlocked the device printer adapter and
    `start()` against a concurrent cancel's commit. NO KEY UPDATE still serializes against module
    install/uninstall. The machine-service workflow — including typed manual usage and the device
    adapter's `printer_access.live_target` — takes every request, queue and machine row lock FOR
    NO KEY UPDATE (`of=("self",)` wherever relations are joined) for the same reason: a row updated twice in
    one transaction re-runs its FK checks at COMMIT, taking KEY SHARE on its queue/machine. After a row lock that may have waited, re-read (`refresh_from_db`) before
    trusting joined relations: Postgres re-checks only the locked row, not its joined rows.

### Machine consumable profiles and type templates (decisions 341/343)

- A profile row (`machines.MachineTypeConsumable`) is per SPACE and type, built-in types included. Editing it uses
  the per-type settings rule (`access.can_create_machine`): the Space Manager, or a Machine Manager whose scope covers
  the WHOLE type. Adding a type (template or blank) stays Space-Manager-only. Templates: the built-in catalogue is the
  data file `machines/data/machine_type_templates.json`; space copies are `MachineTypeTemplate` rows; one service
  (`template_apply.apply_template`) writes only the type and its profile, never another step's settings.
- `ServiceRequestConsumableUsage` is append-only (ORM guards). ONE actual per job and consumable (DB constraint);
  an identical repeat is a no-op, a different one is refused. A used row is switched off, never deleted, and its
  unit is frozen. Snapshots (key, name, unit, kind, unit price) mean a later edit never rewrites a job.
- Recording an actual draws stock in the same transaction: a pool only through `service_metering._apply` (ledger,
  tracked cost, low-stock To-Buy), an inventory item only through `inventory.availability.consume_available`. The
  job's reserved pool is never drawn twice. A shortfall never refuses the record (the use already happened): the
  pool is drawn to zero and `machine_service.consumable_stock_short` is audited.
- Money only through the existing machine-service seam: profile prices become `consumable` quote lines in
  `payments/pricing/build_machines.py` (estimates when quoting, actual snapshots when charging); the charge is raised
  by `job_charges` under `charge_tracking_enabled`. A failed job charged "material used only" keeps `material` kind
  lines. Profile lines are not registry components: no space default, no override target, no automatic discount.
- Per-type setup (`MachineTypeSetup`, `MachineTypeDocument`, per space): booking defaults seed a NEW bookable space of
  the type in `bookings.services_spaces.create_space` (an explicit approval mode wins) and reach existing spaces only
  through `bookings.services_rules.update_booking_rules`, which re-checks booking authority. Type documents use the
  machine private-upload path (`machines/{space}/...` keys) and are charged with `limits.add_storage` on attach and
  freed on remove; they are in the object-ownership, storage-key and recompute registries. Members read notes and
  member-visible documents only with an active membership. Per-type notifications are NOT stored here: they are
  recipient rules narrowed by `RecipientMachineTypeScope`. The `printing` (machine-service) family is selectable for
  STAFF only (`integrations/recipients_staff_only.py`): its rules name roles or people, its events are the staff-leg
  list there, and `requester_selected` always answers yes for it, so a staff pick never silences the job owner; a
  notice no rule covers keeps the default action-based audience.
- Event machine use (decision 342) counts a job's profile actuals as consumables, except an actual that restates the
  reserved pool the legacy ledger already measured (`consumable_usage.event_consumables`).
- A required consumable gates `complete()` (not `fail()`); an adapter report missing one fails application and the
  job goes to staff review. Adapter `profile_consumptions` are recorded BEFORE the report applies, with the device as
  provenance (`device_ref`), never the audit actor.

## Account-owned activity history (owner #209, 2026-11-07)

The membership dashboard and its activity endpoint keep their existing Membership gate.
A separate `hardware_requests` own-read route lists the caller's reviewed requests, direct
handouts and self-checkout loans through their single backing HardwareRequest, with standard
pagination rather than a20row dashboard cap. Auth owns requester/makerspace scope, including
merged account IDs for this read only; workflow mutation ownership stays unchanged. A live,
unrestricted personal account with no membership qualifies, while a revoked personal membership,
claim session, platform/shell/stub/walk-in principal or API client does not. Lending/module off
hides the surface with typed404; unservable tenants stay closed. Only own public-status fields,
raw item outcomes and dates are added: no QR, assets, locations, boxes, contact/staff fields,
evidence/remark data or reusable public tokens. Return-event reads explicitly bind the same tenant.

Member Home and Account offer links to enabled borrowing/event/booking/Shop histories. Account's
membership lifecycle tab is labelled Membership history so it cannot be mistaken for all activity.
The booking shortcut opens the real Past list. Core Payments & receipts always remains reachable
when membership or online rail is off, through its existing own-ledger authority; this history work
adds no new gate to money, refund, receipt or archived-payment recovery. Guest Shop tracking tokens
never enter shared account navigation, and pickup fulfilment remains the existing default.

## Community workflow additions (2026-10-17)

- **Loan policy belongs to lending authority.** `ReturnPolicyView` and
  `loan_policy_settings.update_loan_policy` accept `EDIT_INVENTORY` or `MANAGE_MAKERSPACE`;
  audit action stays `makerspace.return_policy_updated`. General settings no longer owns a
  duplicate default-loan-days write. Inventory, Machine, Event and Booking Managers edit domain
  settings from their console; this grants no makerspace/staff/payment-credential authority.
- **Space Manager navigation is task-grouped, permission derivation unchanged.** Today, People,
  Inventory & loans, Machines, Events, Bookings, Money and Space settings; Platform for superadmins.
  Staff & roles leads People; less-used destinations live under More. The settings hub searches
  sections/consoles and shows the setup checklist. Other roles retain their scoped sidebar.
- **The public makerspace overview composes existing gates.** The owner's 2026-11-07 UX update
  makes every published tenant root an overview: featured activities, enabled-area links, then
  machines/bookable spaces/membership/contact. It never mounts inventory/category queries or a
  loan request panel. Inventory alone lives at `/inventory` or `/m/<slug>/inventory`; item and
  self-checkout deep links remain valid and return there. Shared public navigation owns Home,
  Inventory and the enabled destinations. `public_landing_page` retains a valid preferred shortcut
  rather than replacing the overview. Released custom hero/sections, handles and canonical URLs
  survive; their required functional section renders the same overview. Old `?space=`/`?confirmation=`
  booking links retain routing. Featured events cap at six and use the existing public events query;
  no room/QR/evidence/private inventory fields enter the page. A configured makerspace banner uses
  the existing cover-image pipeline on the home and listing card, preceding the home heading;
  without one the established brand/custom-cover fallback remains. Upload authority stays scoped
  MANAGE_MAKERSPACE, and public image URLs never come from private evidence storage. A supplied
  makerspace logo replaces the shared public tenant header name/default Space Works mark; without
  one the header shows the Space Works mark and makerspace name. Header home links keep the tenant
  route and an accessible name; directory cards keep their separately useful makerspace names.

### Event speakers, edits and envelopes

- **Speaker credit is explicit account linkage.** `EventSpeaker` links a scoped member/staff/
  registrant, or a signed-in claimant of a single-use 14-day HMAC-digested fragment link. Optional
  speaker check-in access requires event-manager authority, rechecked for the inviter at claim.
  Removal is soft/audited and does not revoke its separately created Team check-in grant.
- `speaker_history.contributions_for(user, makerspace)` returns account-linked, not-removed
  `SpeakerContribution(event, occurred_at, role="speaker", speaker_id)` rows for this live host,
  events module on, published/completed events and past milestones. Time is earliest linked website
  session start, otherwise event start. Callers separately enforce public title/consent rules.
- Ticket/category edits are audited. Referenced ticket delete refuses 409 `ticket_type_referenced`;
  referenced category delete refuses 409 `category_referenced`. Used ticket price/audience freeze;
  capacity cannot fall below live registrations. Deactivate a used type rather than rewriting sales.
- Private attendee history is exact-account-owned and does not require Membership; an existing
  membership must be active. Staff member-drawer history needs `MANAGE_EVENTS` or `MANAGE_MEMBERS`.
  Create shows essentials with More options; drawer uses Overview/Registrations/Check-in/More,
  retaining old eventTab links and explaining draft check-in availability.
- Event lifecycle/series/registration, reminders, certificates and campaigns have personal sources.
  Staff rooms retain the summary; legacy staff in-app/push remain, so staff envelopes pre-skip those
  legs. Delegates use audience `member` with live registration-grant checks. Event campaigns retain
  batch-worker email and pre-skip envelope email; the additional channel fan-out has no periodic
  lost-task resume. Staff email now requires a verified account mailbox. Invitations retain their
  existing email/share paths; no optional account-linked invitation notice was added.

### Booking queue, galleries and departure evidence

- Requests queue is resource-authorized through `booking_authority`; issues are scoped the same way.
  Reject requires a trimmed reason (max 1000); cancel accepts an optional reason. Reasons reach
  requester notices/history and clear on restore. No other decision fields are accepted.
- `BookingDepartureEvent` is append-only in model methods and Postgres; `remark` is scoped PII.
  Audit carries facts/has_remark, never remark text. One departure per confirmed/completed booking,
  from 30 minutes before start; exact-account owner has until 48 h after end. Staff need check_in
  or manage_reservations. Outcomes are all_good/issue/damaged/left_early; every non-all_good outcome
  requires a remark and opens one `BookingIssue`. Resolution is audited and never edits evidence.
- `BookableSpacePhoto` is public place imagery, max 12/resource, separately accounted from private
  evidence. Staging presign → size/sniff finalize → locked attach; writes need edit_details and
  audit, delete releases bytes/quota after commit. Shared Gallery supplies keyboard viewing.
  Hosted at matches event location text to a public space name/location, then host-cover fallback;
  no venue FK or private resource disclosure is implied.
- Booking lifecycle/reminders/campaigns reserve owner/staff/grant-holder personal envelopes;
  sources recheck calendar revision, owner, requester toggle, grant and campaign sender/audience.
  Rooms keep staff summaries; account-less guests retain contact email. Account envelopes need
  verified account email. Saved booking-category campaign choices use envelopes; other recipients
  keep batch email, never both. Requester notifications default on; migration makerspaces/0095
  flips only false rows without an audit-recorded write to that setting. Resource overrides win.

## Events program invariants (four phases, `f16896f`..`dab0354`)

### Authorize before the body is read (decision 1169, AZEVT)

- **Every events staff write refuses the caller before it validates the request body.** Staff standing without the
  action is 403 `permission_denied`, no standing is the identical 404 `not_found` for a real and a missing id, and only an
  authorized caller can get a 400. The shared places that do it: `staged_forms/http.authorized_body`,
  `judging/api_common.PrivateView.command_permission` (opt-in; `SKIP` is the default, `None` = Event Manager only,
  `MONEY` = `prize_access.event_for_money`; it runs before the Idempotency-Key check), the certificate, credential and
  website views (`get_event` first), `loan_context_services.authorize`, `library_views.designer_space`, and
  `authorized_event` / `authorized_workshop_event` in the booking-link views. A new judging write view must set `command_permission` to the permission its workflow's `mutation()` demands.

### Machine use logged with an event (decision 342)

- **Event-owned, no switch.** `events.MachineEventLink` (one per session or per service request, DB-checked) lives in
  the events app like `EventLoanContext`; machines reach it only through `machines/event_use.py`, which refuses a named
  event when events are off and ignores one on the adapter path. Eligibility is ONE function,
  `events/machine_use_eligibility.eligible_events` (participant, team member, approved crew, event authority; this
  space only; cancelled/completed never). A manager may link any open event of the space.
- **Manager writes are audited and locked by money.** Set/change/clear needs `events/machine_use_services.may_manage`
  (Space Manager or Machine Manager in machine scope) and audits `machine_event.*` with before/after event ids. A link
  with an approved cost cannot change until the approval is withdrawn.
- **The cost approval is a record, never a money path.** `MachineEventCostApproval` is append-only; it copies the
  charge's amount and never touches the `Payment`. The per-event budget is a measuring figure and reimbursement pools
  pay out, so nothing can absorb a member's charge; settlement stays the ordinary ledger (`ManualSettlement`).
- **Members see only their own link** (serializers read `event_link` of their own session/request); event staff need
  `manage_registrations`, cost decisions need `edit_details` and tracked event charges.


### Public event surface (release 2 L1): who can find, offline pages, join links, embeds

- **Two gates, never one boolean.** `website_visibility.public_q()` / `public_events()` is the
  ACCESS gate (is_public + `page_state=live` + published + not ended) for every token-addressed
  surface: detail, register, feedback, `.ics`, gallery, share card and image, `/e/<uuid>`, short
  links and the embed. `listed_q()` / `listed_events()` adds `listing=listed` and is the LISTING
  gate for every surface that lists: the events list, `discover_events` (and so the sitemap),
  `organizations/public_catalog.py`, `makerspaces/public_page_derived.py`, member-profile
  attended/hosted/spoke history and public series feeds. A new listing surface reads `listed_q`;
  reading `public_q` there leaks unlisted events.
- **Unlisted is reachable by link and never indexed.** Public JSON answers (`robots()` in
  `views_public_codes.py`), the share image and share HTML for an unlisted event send
  `X-Robots-Tag: noindex, nofollow`; the SPA sets the robots meta from the payload's `indexable`.
  A private event is never listed (the publishing command refuses `listing` while private).
- **Offline is not a lifecycle state.** `page_state=offline` 404s the event on every public
  surface (uniformly, like an unknown token) and leaves `status` alone, so lifecycle readers,
  registrations and money are untouched. A clone starts live.
- **Short codes.** One live `EventShortLink` per event (partial unique index); the only update
  is retiring a live row once (model guard + `events_short_link_guard` trigger); retired codes
  are kept forever and never reissued; a code resolves through exactly the `/e/<uuid>` gate plus
  `events.short_links`. Visit rows hold an integer per local day and nothing about the visitor;
  a counter failure never fails the response, and share cards never count.
- **The join link is released by `online_delivery.join_url_for(registration)` only**: confirmed
  registrants, published/completed online or hybrid events, `events.online_delivery` on. It is
  deployment-key ciphertext at rest, cleared on tenant import, omitted from exports, never in a
  public serializer, share card, embed or audit row (audit records only that it changed).
- **Embed framing** is `events.embed` AND an enabled `EventEmbedPolicy` with at least one exact
  lowercase https origin; the card sets `Content-Security-Policy: frame-ancestors <origins>`,
  `default-src 'none'`, no forms, and every action opens the SPA in a new tab. A stored origin
  that no longer validates fails closed. (The older shared `/embed/<slug>/events/<token>/`
  route still frames released event websites to `website_embed_origins`.)

### Communications, analytics and programme closures (release 2 L2)

- **Broadcast hold.** "Send now" is a schedule at confirmation + 5 s with `undo_hold=true`
  (`programme/broadcast_schedule.send_now`); a cancel before `available_at` is the undo,
  audited `event.broadcast_cancelled_in_hold`. After the hold the ordinary rule applies:
  cancel stops only unclaimed sends and provider-accepted mail is never recalled. The release
  is the DB deadline (`resume_scheduled_broadcasts`); the broker hint is only a hint.
- **Drafts change only as versioned composer commands** (`broadcast_draft.save_draft`):
  live `manage_registrations`, idempotency key, `expected_version` CAS, version-2 DRAFT only.
  The `events_programme_broadcast_guard` trigger (relaxed in `events/0060`) lets content
  change only while the row is an unconfirmed draft on the same event and space with the same
  sender; once a preview is confirmed (scheduled, held, sent) content and sender are
  immutable as before. Earlier previews of an edited draft go stale by their content digest.
- **Tallies are counts.** `broadcast_tallies` counts each recipient once by best outcome and
  never returns an identity; the email reservation marker is not an outcome.
- **Anonymous feedback stays anonymous.** A survey with `anonymous=true` (only while
  `certificate_enabled=false`, frozen after the first response) stores responses with no
  registration, no account and no IP; its audit row has no actor and no target id. With
  `events.anonymous_feedback` off such a form accepts nothing (`feedback_modes` -> 404); it
  never falls back to identified answers. Analytics chart choice questions only.
- **The integrity flag never disqualifies (#8).** `submissions/integrity_jobs` only writes
  `SubmissionIntegrityCheck` and the informational `SubmissionIntegrityFlag`; it never touches
  submission state, triage, eligibility or visibility. GitHub I/O is outside locks, pinned to
  `api.github.com` with no redirects and a byte cap; any failure leaves no flag.
- **Chat routing is outbound only.** Mentor help room alerts (`mentoring/chat_alerts`), the
  escalation re-ping and invitation chat copies are plain text with no buttons and no names;
  Telegram stays accept-and-ignore inbound. A room never receives an invitation link: the
  invite helper (`integrations/invite_chat`) writes a personal envelope for a verified account
  only, with the email channel pre-marked skipped (the invite email was sent directly).
  Organisation invitations (#145) may name an invitee email: only its HMAC digest is stored
  (`invitee_email_digest`), the address is used once after commit for the platform email
  and the chat copy (in the organisation's owner space, else its first linked space), and
  `organization.invitation_delivered` audits only whether each was sent.
- **Removal notices wait out the undo.** A staff removal emits a deferred owner envelope at
  `cancelled_at + RESTORE_WINDOW`; its source check compares `cancelled_at`, so an undone
  removal never sends the removal notice (the existing "restored" notice still goes).
- **Org sender changes display only.** `integrations/org_sender.apply` may change the From
  display name and Reply-To of event email when `events.organization_sender` is on; the From
  address, provider connection, email module gate and suppressions are the space's.
- **Browser notifications cannot be an SSRF.** Only HTTPS push-service hosts on the allow-list
  are stored or posted to; endpoint and auth secret are Fernet ciphertext; 404/410 retires.
- **Storage receipts are permanent and FK-free** (key hash + counts, never a locator), written
  only after absence of every version, marker and multipart upload is proven.

### Events programme integration contract (2026-10-18)

Checkpoint `f1ef7736` added the programme schema, mounts and generated API. `events.hackathons`,
`events.mentoring`, `events.mentor_rounds`, `events.volunteering` and `events.project_gallery` are
ordinary per-space switches, off for a new space, that a Space Manager may turn on (`events.mentoring`
no longer needs hackathons). Release 2's final flow audit records the runtime evidence in the
[closure ledger](events/integration-status.md) and the [AO evidence](events/acceptance.md).
The rules here are binding; a rule's presence does not claim every adapter is installed.

- **One admission writer and real hard capacity.** A application lifecycle calls the
  canonical registration/payment/ticket/waiver bridge, never a second status writer.
  Draft/context GET creates no registration, charge, QR, redeemed code or vault intent.
  Private staged decisions change no owner/public admission/count and send nothing.
  Explicit atomic release rechecks current versions/reviews/live nonconflicted authority.
  RSVP defaults to four days from release. Offer reservations/overbooking are separate
  from hard confirmed event/ticket seats. Cohorts count people, require each member's own
  RSVP and confirm all-or-none; decline/expiry releases the cohort. Zero/unlimited semantics
  remain owned by existing capacity helpers, not duplicated by clients.
- **Consent is specific evidence.** Each applicant accepts the current immutable CoC;
  host waiver follows existing audience/provenance policy and cannot be inferred from
  a draft ID/checkbox. MLH sharing, gallery metadata/items, sponsor recruiting résumé,
  print photo, public card and public certificate verification are independent choices.
  Role approval, upload, leader consent and publication never manufacture another choice.
  Only D's `ParticipantSponsorResumeConsent` workflow grants/revokes sponsor access,
  including contributor UI and B asset replacement/deletion. Own-track frozen project,
  exact current ready asset/hash and live grant are all required; no vault access.
- **Roles are scoped sources, not tenant roles.** Helpers/contributors use member accounts.
  Delegation cannot exceed the issuer's current permissions/scope/window; imported roles
  are inert. Manual and shift/contribution entitlement sources remain distinct. Expiring
  one source must not revoke an independent manual permission. Display roles alone grant
  nothing. Shift attendance is separate from event attendance; verified positive work
  minutes require a second person and gate volunteer thanks. Practice stays isolated.
- **Programme lock contract supersedes legacy order for migrated paths.** Prepare keys,
  KMS material and immutable resources outside event row transactions. Enter declared
  source boundary → global PII fence → sorted tenant fences → sorted affected-account
  fences → series/event → sorted makerspaces → live authority → parents → children.
  Declare every affected owner/reviewer/print subject before locking; never expand the
  scope afterward or lock User/key rows beneath Event. Recheck prepared epoch/hash/date/
  source revision inside fences. Never combine `select_for_update()` with nullable-FK
  `select_related()`. `programme_locks.py` alone does not migrate ordinary/legacy callers;
  GF4 routes canonical writers through the shared boundary; real PostgreSQL lock/race proof remains required.
- **Snapshots and scores freeze their inputs.** B's submit is the sole content-snapshot
  writer; roster, exact ready assets/links/tracks/prizes/form references and hashes freeze.
  Later drafts/uploads cannot alter judging or a published card. Amendment requires a
  reason/new snapshot and invalidates old judging; submitted scores/results remain history.
  Missing/recused work is not zero. Results finalize separately from publication and
  corrections append revisions. One initial gallery publish selects exact consented items;
  live teammate withdrawal stops bytes immediately, regrant requires a fresh amendment.
- **Pairwise judging is derived, never trusted, and never publishes itself** (`events.pairwise_judging`,
  release 2 lane L7). A round has exactly one mode; `pairwise` forbids criteria and z-score and keeps
  `min_reviews >= 3` (#128 C-33). Every project a judge is shown is a lazily created `JudgeAssignment`
  (batch `pairwise`), so conflicts, recusal, track/room scope, view counts and sponsor scoping apply
  unchanged; a judge never sees one project twice. `JudgePairwiseComparison` rows are append-only with a
  gapless per-round `sequence` taken under the event lock; invalidation is an append-only
  `JudgePairwiseInvalidation` (recusal, content or eligibility change), never an UPDATE or a reweight.
  Standings and results are a full CrowdBT replay of valid comparisons in `sequence` order
  (`pairwise_ranking.py`, pure Python from the paper); the cursor (`JudgePairwiseCursor`, CAS on its
  version) only orders what a judge sees next. Priors, gamma, kappa, exploration and the seed freeze into
  `JudgingRound.configuration` at open and into `EventResultRound.calculation` at finalize, with
  `algorithm_version = "spaceworks-pairwise-crowdbt-v1"`. Coverage needs `min_reviews` valid decisive
  comparisons per project or the existing full-manager coverage exception; equal `mu` to four decimals is
  a shared rank that routes into the explicit tie decision. Live standings are organiser-only
  (`manage_hackathon`), never shown to judges. Results reach the public only through
  `results_workflow.finalize` then `publish` (publish once). Off = pairwise routes 404 and pairwise
  definition/round commands 403; rows are kept.
- **KiCad files are download-only** (owner, 2026-10-29). No in-browser KiCad renderer is vendored
  or fetched; `.kicad_pcb`, `.kicad_sch` and every other KiCad type keep `preview="download"` in
  `maker_formats/registry.py` and offer only the original-file download. Do not add a KiCad viewer
  or a capability for one without a new owner decision.
- **Accepted bytes have immutable ownership.** Stage-only grants, server-side size/hash/
  signature checks, optional explicit scan policy, bounded non-root video probe and
  conditional final promotion precede ready state. A configured scanner outage never
  means clean. Live authorization runs before storage and between bounded chunks (at most
  1 MiB, policy interval at most two seconds); no positive policy cache/download presign
  bypass survives consent/role/source revocation. HEAD has the same gate. Public IDs reveal
  no private keys. No accepted source/firmware/toolpath is executed.
- **Quota and expiry are independent of permission switches.** Managed allowance is decimal
  25,000,000,000 bytes per event; self-host may use a bounded or unlimited event pool.
  Per-file/group/submission caps still apply. Used+reserved includes pending and failed
  cleanup; release follows confirmed deletion. First results/cancellation/fallback retention
  is 365 days and cannot extend an existing deadline. Logical expiry denies reads even
  while deletion retries; retained records/hashes are not removed. All final/staging/
  verification versions/multipart locators need durable cleanup, even after runtime-off,
  migration or purge. Permanent FK-free asset obligations and print receipts retain exact locators across purge; bounded byte-only recovery must survive Events tombstoning.
- **Backup is distinct from live file retention.** Typed capture reads direct asset state/
  expiry/size/hash. Missing ready unexpired bytes fail; terminal expired absence is valid;
  in-progress cleanup/promotion and overdue-ready rows require finalization before capture.
  Existing archives have their own retention and can retain prior bytes. Portable import
  preserves absolute expiry, typed hash provenance and evidence but resets live consent,
  public/claim/credential authority; no in-flight upload resumes abroad. Account vault/keys
  never enter tenant closure. GF4 installs typed encrypted answer remapping and verified target asset publication; real portable/raw-dump proof remains required.
- **Saved details is private account data.** F's single standard-key/form validator controls
  mappings/show-if/disclosure; P owns always-encrypted account values/intent preparation.
  Only explicit true per-field choices on visible validated submitted answers create intents;
  sensitive DOB/résumé/diet/accessibility/emergency choices default false. Conflicts never
  overwrite a newer saved value. Organizer sees actual submitted answers only. Vault delete
  does not delete independent submitted evidence. Account erasure permanently fences new
  vault writes and removes owner drafts through explicit lifecycle hooks. Event retained-history boundaries may lock erased owners without reviving vault/key writes; nested vault writes still recheck permanent erasure.
- **DOB is a source; age is a projection.** Registration, application and role-only assignment
  derive age as of the event-local start date from encrypted DOB/source history. No numeric
  age is persisted in a field, snapshot, audit or coordination cache. Prelock date changes
  require source review/recomputation; locked revisions keep the frozen as-of date; reopening
  archives the old source. Explicit DOB questions disclose that fact before submit; ordinary
  age questions expose age only. No age limit, guardian/minor gate, age bounds or age/DOB
  visibility dependencies may control admission, roles, shifts, CoC or another answer.
- **Selected photos never default to private identity.** Choose both own active profile and
  membership explicitly, or neither; print and public-card scopes require separate consent.
  Public handle/profile/module eligibility is live. Source deletion must clear both FKs and
  consent atomically, invalidating print/card readers without deleting independent evidence.
  Foreign profile bytes and the global vault are never collected by an Events-only purge.
- **Verification is not document access.** Explicit event policy plus per-certificate opt-in
  exposes only snapshotted event title/local event date and valid/revoked state. No recipient,
  reason, PDF URL, answers or bearer. Unknown/private/pending is uniform 404; no-store/throttle.
  Ended/private website does not defeat an independently enabled policy; host servability,
  Events module and withdrawal still gate. Historical opt-in defaults false. Private certificate
  PDFs may use authorized personal attachment delivery; bearer badge/QR PDFs never do.

UI acceptance includes Space Works tokens in both themes, approved Gilroy ExtraBold/Outfit/one Unbounded
accent, lucide controls, AppShell layouts, original artwork, keyboard/44px/reduced motion/
real contrast checks. Account and retention mechanisms survive optional Events removal;
runtime providers/pages/reports do not. Reimbursement (decision 34) and full staged forms
(35) are integrated on `lane/events-final`; their rules follow.

### Staged forms and travel support (integration, 2026-10-20)

- **Inline blocks prepare outside, bind inside, roll back together.** `events/inline_forms.py`
  validates `stage_forms` and `reimbursement_request` before the outer transaction and binds
  them after the canonical registration/application rows exist, before the outer receipt.
  Any bind, intent, notice or receipt failure rolls back the whole signup. The outer digest
  includes both blocks; replay resolves before preparation. No HTTP field is accepted as
  binding proof. Drafts and answer edits refuse inline blocks (`inline_forms_submit_only`).
  Only a self-signup carries them; staff on a member's behalf get `owner_consent_required`.
  Explicit Saved-details choices are cross-checked across the base form and every inline stage
  form; a conflicting value refuses the signup with `saved_detail_form_conflict`.
- **An omitted required application form refuses the signup.** When an event has a published
  required application-stage form, every self-signup binds, so a missing applicable form
  raises `stage_incomplete` and leaves no registration, application or assignment.
- **A present request block with the module off is refused, never dropped** (409
  `reimbursement_unavailable`). An omitted block is harmless with the module off.
- **Stage readiness is read under the lock, never inferred.** RSVP accept and every
  attendance source call `staged_forms.guards.require_complete_locked`; offline sync reports
  `stage_incomplete` for that item. An empty assignment list or a cached roster is not proof
  of completion. Claim submit uses the same guard.
- **One installed Saved-details binding.** `contracts/admission_registration.py` installs a
  single `IntentSubjectBinding` that routes `stage_response` subjects to
  `staged_forms/prefill_provider.py`; stage subjects never enter the DOB derivation resolver.
- **Attendance feeds payout eligibility in the attendance transaction.** Check-in bumps
  `attendance_revision`; a correction appends `EventAttendanceCorrection` with the latest
  check-in watermark; both republish claim eligibility while the add-on is live.
- **Archive pauses settlement.** `archive_impact` adds `unpaid_event_payouts`; both archive
  routes show every money count. Payout authority requires a servable space, so nothing settles
  while archived.
- **Purge preflight is always shown.** `purge_module_data` prints the read-only
  `preflight_report` before any prompt and refuses on a blocker; `--preflight` exits after
  printing; `--yes` skips only the confirmation prompt.
- **Payee purge timing is a deployment setting.** `EVENT_REIMBURSEMENT_PAYEE_PURGE_DAYS`
  feeds both the purge anchor and the member disclosure; the eight `EVENT_REIMBURSEMENT_*` /
  `EVENT_STAGE_*` settings are bounded and refuse to start when out of range.
- **Mandatory finance envelopes, and their one tenant-import exception.** Payee `details` and
  obligation-revision `decision_summary`/`cancellation_note` must always be `pii:gcm:v1:` envelopes
  whose key row (`active` or `rotated`) exists for the tenant (`finance_mandatory_envelope_guard`, even
  with optional PII encryption off). `encryption/0011` waives ONLY the key-row lookup, and only while
  that tenant's write fence is closed for `tenant_import` under the session's own
  `app.pii_fence_operation` (a Lane D build, whose DEKs travel sealed and install at activation). The
  envelope format check, the host check and the write-fence check stay on in every case; another
  tenant's fence never waives it. Owner decision #61b.
- **Stage forms, travel support and the payout ledger migrate custodially.** All domain and
  ledger rows are portable (`tenant_migration/catalog_reimbursements.py`); work rows and
  FK-free cleanup locators never travel. Mapped finance fields (payee details, decision
  summaries) stay ciphertext in the archive and are rebound to the target tenant key in
  memory (`pii_reimbursements.py`, which also remaps typed IDs inside encrypted
  documents). Domain `uuid` columns and every `operation_id` are preserved and a target
  collision refuses the import; UUID primary keys follow the PK map
  (`semantic_reimbursements.py`). Imported programmes are disabled and `imported_paused`
  with the request window closed; imported stage assignments are inert. Only
  `ready`/`attached` bytes travel; in-flight uploads become inert `failed` rows. The target
  creates its own cleanup locators (`reimbursement_assets_import.py`, also after a Lane D
  restore). Rows whose insert guards check a not-yet-inserted pointer are inserted NULL and
  updated once every row exists; self-pointer chains insert parents first
  (`import_pointers.py`, which also sets the transaction-local `app.tenant_import` flag so
  the attendance-correction guard admits historical revisions). Readable exports never
  carry these rows.

**Delight is on by default and per space (2026-10-20).** `ui.delight` and `ui.easter_eggs`
are standalone default-on features (also in `setup_areas.ALWAYS_FEATURES`); migration
`makerspaces/0098` added both to every existing space because no earlier per-space choice
existed. `UI_DELIGHT_ENABLED` / `UI_EASTER_EGGS_ENABLED` now default `True` and act only as a
deployment kill switch: the browser shows effects when the deployment flag AND the showing
space's feature are on. A reduced-motion preference always wins, and scanner, kiosk,
check-in and payment routes never show easter eggs.

### Event printable credentials (Lane E)

- **Event designs reuse the card engine (EVENT-DESIGNS, decisions 999/1002).** A ticket or pass (`event_ticket`) is front only: `card_designs/layout_domains.front_only` switches the back off on save, publish and preview AND at render time (`resolution.resolve`), so an older two-sided ticket prints one page with no re-save (its stored back is kept, never drawn). Badges (`event_card`) keep front and back. `checkin_qr` is a QR kind to every studio rule (`qrKinds.ts`). A badge starts in the studio with `engine: studio` (the structured `badge_v1` designer stays, default). Live fields `date, time, venue, ticket_type, seat, zone` come from `events/badge_live_fields.py`, only for printed tags, on ONE clock with the ticket: the event's timezone, else the space's. "Preview with a real attendee" for a ticket lists the event's registered or attended registrations (ticket-type design: that type), through `require_edit` and the design's event; never sensitive tags, never a live check-in code.

- Badge templates read as version 2 with top-left millimetre boxes, grid snapping,
  bundled font choices, 6-48 pt size, bold, alignment and colour. Version 1 converts
  on read without mutating the stored template; legacy contact selectors are removed
  from that safe projection (name is the fallback). New contact bindings refuse.
  ReportLab remains authoritative:
  text shrinks no lower than 6 pt, then overflow refuses with a typed validation error.
  Shared `operations/printable_*` geometry, serializers, fonts and PDF primitives
  never import events or bookings. Noto fonts ship in the backend image; CJK fonts are
  fetched at image build (pinned commit and SHA-256) by `scripts/bundle_cjk_fonts.py`. RTL wraps logical lines before bidi reordering.
- Legacy display badges never contain email, phone or a bearer check-in QR. The separate
  v2 desk-badge workflow permits only its typed opaque event-bound registration credential
  QR, resolved by an authorized authenticated online scanner. Confirmation rechecks live
  authority, payload and generation through the canonical attendance writer; resolve itself
  is read-only. Rotation/cancellation/adoption invalidate old credentials; legacy UUID,
  offline roster/sync and station paths must refuse v2/inert mode. This exception permits
  no contacts, arbitrary bearer URLs, public credential resolution or badge PDFs in chat.
  GF4 confirms v2 through the canonical already-locked attendance writer; real scanner/rotation/race proof remains required. Custom-answer
  bindings retain current-form validation and require live registration-management
  authority AND tenant `VIEW_AUDIT` before reading answers. Template-edit authority
  cannot widen printing authority. Check-in-only staff may print attended rows only;
  the existing check-in result offers a single attended badge through the same path.
- `events.certificate_designer` defaults off, is parented to Events and needs only
  Events. Live `edit_details` designs and previews; issue/revoke/reissue retains full
  event management. A preview accepts a fixed sample recipient, never staff-supplied
  recipient data. Render/download paths are private/no-store, throttled and audited.
- Every certificate-design save inserts an immutable `EventCertificateTemplateRevision`.
  Issuance locks the event and copies both its revision FK and complete layout/artwork
  parameters into the immutable certificate snapshot. Pending, failed and retried
  renders use that snapshot even after edits or feature disablement. Database triggers
  enforce revision/snapshot immutability and same-event artwork/template ownership.
  Recurrence edits cancel configured old drafts instead of deleting retained designs.
- Artwork is private PNG/JPEG input, at most 10 MiB and 16 million decoded pixels.
  Ten-minute PUTs bind MIME and length to staging keys only. Server validation strips
  metadata and re-encodes PNG; conditional final-key creation promotes once. Reads
  verify SHA-256, using the frozen S3 version when available; restored versions may
  fall back to canonical bytes only with the same checksum. Final keys are never
  client writable. Object I/O runs outside row-lock transactions.
- Presigning reserves 10 MiB of managed quota transactionally with the owned row and
  audit. Signer failure rolls all three back. Successful promotion replaces the
  reservation with canonical size; failed uploads/attachments keep their reserved
  budget and purgeable keys. Transient staging bytes follow existing storage-accounting
  conventions rather than being charged twice. Purge releases artwork quota only
  after both final and staging keys are confirmed deleted.
- Design rows have no User FK or textual PII; recipient names remain on the existing
  encrypted certificate model. Revisions/artwork remain retained until module/tenant
  purge, ordered certificates -> revisions -> artwork. Purges collect both key forms
  and preserve foreign tenants. Unpromoted reservations are omitted from portable
  data and object capture. Portable import remaps artwork keys in rows AND issuance
  JSON through the object manifest, clears source bucket VersionIds and preserves
  checksums. Deployment backups preserve the complete design/snapshot metadata.
- **Certificates beyond the reference set (r2-idcards-best, #199).** Issuance freezes the kind, award,
  role and place labels into `layout_snapshot["merge"]` (`certificates/merge.py`); rows issued
  before that keep printing `crewRole` as "" and the PDF title "Attendance certificate", so a
  retried render reproduces the stored bytes (`store_immutable_pdf` refuses different bytes).
  `{{kind}}`/`{{award}}`/`{{role}}`/`{{place}}` are certificate-only tags; badges refuse them.
- A template revision's `certificate_kind` ("" = default) is that kind's own design;
  `preparation.selected_template(event, kind)` picks it or falls back to the default, and
  `IssuancePreparation.variants` revalidates every prepared kind inside the event lock.
  Callers preparing issuance must pass each subject's `kind`.
- `organiser_thanks` goes only to an approved/completed, non-imported `co_organizer`
  role assignment; its proof is the role itself and goes stale when the role does.
- Signatories (`certificates/signatory_models.py`, at most one per slot 1-3) are frozen into
  `layout_snapshot["signatures"]` at issuance (name, title, version, checksum-pinned artwork).
  A design may print only an existing slot, and a slot printed by a current design cannot be
  removed. When the event's policy requires approval (default off), rendering (never issuance,
  never an active download) refuses until every printed signatory approved that exact revision
  with the frozen signatory version; approvals are append-only and audited, and the last one
  dispatches the waiting renders. A signatory must be an active member of the space.
- Signature images reuse `EventCertificateArtwork` (purpose `signature`: PNG/JPEG/WebP, at most
  2 MB, re-encoded to PNG, staging then one promotion), so quota, backup and purge follow artwork.
- Public verification shows issuer, event, date, kind, award, status with a plain note, the
  serial and the issued PDF's SHA-256; the holder's name only for a VALID certificate whose `holder_name_public` (set
  by the holder alone, audited, reset to off on tenant import). The page compares a dropped
  PDF in the browser; the hash is never printed inside the PDF it describes. Verify and
  share-image responses send `X-Robots-Tag: noindex` and `Referrer-Policy: no-referrer`, keep
  the 30/min throttle and one uniform 404. The PNG is the stored PDF rasterised by pdfium
  (`card_designs/raster.py`); the share image has no QR code. Downloads are audited.
- Bulk planning (`certificates/issue_plan.py`) writes nothing: it runs `require_subject` for
  every candidate inside the event lock and reports skip reasons; staff confirm through the
  existing batch command.
- **The certificate studio is the card engine in certificate mode (CERT-STUDIO, decision 998).** One shared engine, no forked
  copy: `CertificateStudio` mounts the same rail (Add, Fields, Layers, Background, Brand, Page, Checks, History), canvas tools,
  inspector sections, colour tools and brand kit as `CardDesigner`, with ONE page. Front-only is enforced at the write
  boundaries by `layout_certificate.require_front_only` (design save and save-as-space-template refuse `back_enabled` and
  any back layers, overlay, pattern or groups; a stored document is not re-checked on read and the renderer only ever drew
  the front, so existing certificates print byte-identically). A certificate reads the space's brand kit through the space
  route (`useBrandKit(0, true, makerspaceId)`), never a design route. "Preview with a real recipient" draws a recipient from
  the issue plan through `POST .../certificates/issue-plan/values/` (event authority, eligibility and name masking as the sample
  render; only the printed merge tags leave it, never the serial or contact details) and `preview.pdf` accepts `recipient`,
  `format=png`, `bleed_mm` and `crop_marks` (`certificates/print_output.py`, the card engine's own exporter on the same
  page; issued bytes are untouched). `GET certificate-template/` lists the last 20 revisions and `?revision=<id>` reads one;
  revisions stay immutable and "Use this version" loads it into the draft, so a save makes it a NEW revision. Bulk issue is
  unchanged (the same `values_for`/`draw_side` path), so issued output equals the preview.

### Event websites and shared public serving (Lane C)

`events/website_visibility.py` owns the existing public event predicate (public, published,
not expired), extracted without changing the core list/detail contract. Enhanced detail,
programme, session, speaker, image, embed and share reads also require `events.website`
and the effective page's release. Only `visibility=published` children are projected;
unknown, foreign, draft, unreleased, disabled and expired website data are uniform 404s.
Core event fields and existing public-bucket covers retain their original behavior.
Directory discovery and sitemaps add public-site publication, canonical servability
and central-directory consent; direct event access does not inherit directory
consent. Tenant custom-domain sitemaps name their own canonical URLs. Event discovery
uses tenant-local date filters through `local_time.local_date_expression`, pagination 24,
and honors `show_registration_count`; the older tenant list stays an array.

`EventPage` has exactly one typed event/series owner and a matching makerspace. A series
page supplies occurrence defaults until an occurrence copies its content on write. That
snapshot and every private asset have independent identities, start unreleased, and cannot
change their owner. Typed `EventPageSection` kinds share bounded editorial fields for
speakers, tracks, rooms, sponsors, FAQs, resources, introductions and logos. Concrete session
track/room/speaker/asset FKs must remain on that page and have the appropriate kind, enforced
by SQL triggers as well as service validation. Planned session windows fit their owner and
all inheriting occurrences; owner edits refuse with typed validation, with SQL backstops.
Series -> occurrence locks serialize programme/window writes. SQL wall-time conversion
matches recurrence's ZoneInfo fold=0 at DST overlaps/gaps; duration arithmetic is elapsed UTC.
A session delay of 0–1440 minutes leaves planned times intact and shifts that session and
later published sessions in its track by the running maximum delay. Other tracks do not
move. Occurrences with differing programmes must first create their own overrides.

Page-owned metadata includes a bounded tagline, optional hex accent colour, a complete
canonical group order and group toggles (HERO, ABOUT, HIGHLIGHTS, SCHEDULE, SPEAKERS,
SPONSORS, VENUE, FAQ, RESOURCES). Legacy logo/intro sections map to HERO/ABOUT.
Disabled groups are removed by the public projection, including direct speaker/session
reads and private-image reference checks; hiding a group never deletes its editorial rows.
Speaker sections carry headline, organization and HTTP(S)-only website/LinkedIn/X links;
the existing page asset is the photo. Sponsors use the same asset as their logo and one
of platinum/gold/silver/partner/community_partner. Highlights carry icon, title and text.
Venue is one typed, bounded page JSON value with public address, finite range-checked
coordinates, HTTP(S) map link, directions, parking, transit and accessibility notes;
rooms remain sections with a maximum of 30 per page. These JSON fields contain no model
or User IDs. Clone and series copy-on-write preserve all content/layout fields while
release still resets. Older payloads that omit new page metadata or same-slug section profile/tier/icon fields
preserve saved values; explicit blanks still clear optional text.

All mutations recheck live `event_authority` under locks: sections/assets require
`edit_details`, programme/delays/release require `publish_schedule`. A read-only grant cannot
create a copy-on-write page, even with an unchanged payload. Optimistic page revisions
refuse stale saves/releases. Release requires an own page and a published owner; the event
publish action can atomically release a saved own page only with the explicit checkbox and
current revision. Every write audits identifiers/revision/counts, not content. Clone uses
the reserve/work/finalize event asset transaction, copies the effective website before optional series
attachment, and never copies release or live-delay history. This preserves valid short
occurrence overrides when attaching their draft clones to a longer series template.

Always-present `makerspaces/website_assets.py` accepts multipart uploads, never client keys
or final-key presigns. It bounds input to 5 MB, one frame and 16 megapixels before decode,
reuses byte sniffing, strips metadata and re-encodes to WebP at most 2048 pixels per edge.
New keys use `<domain>/website/<tenant>/<page>/...` in the private bucket. Staging is removed
before commit; every new key is enlisted for rollback cleanup. Replacement redirects working
section references to a fresh asset; saved revisions pin their old assets until whole-owner
removal. Only an unpinned upload or an authorized owner deletion can schedule byte deletion,
which runs only after the owning transaction commits. Only confirmed deletion frees quota.
Copy/clone validates ownership and byte-size metadata, uses fresh keys and the
shared bounded-copy limits. Public images are streamed through a live-gated backend path,
with no-store/nosniff and no object URL in JSON. Public React reads use tenant-aware blob
transport (including client headers and external API origins); staff previews use staff
transport and separate private/no-store endpoints.

Event website upload/clone keys have a durable, FK-free cleanup intent committed before
byte I/O. Its `owner_kind=event` owner ID is the venue makerspace ID. `storage_accounted`
commits with the asset and tenant counter; rollback leaves unaccounted cleanup debt which
still counts against the tenant allowance. Cleanup claims a retry in a short transaction,
deletes both staging and final keys outside row locks, and releases accounted quota once.
The reservation pass builds and validates a tentative graph in a transaction which is
rolled back; only independently committed cleanup intents survive. Its event/page primary
keys are reserved for final replay, so no partial clone or occurrence override is visible.
HEAD, PUT, COPY and staging deletion run outside every domain transaction. Final replay
reacquires the existing source/series/tenant/authority/page locks, repeats live permission,
source-gate and current quota checks, and refuses changed owner/content/relational inputs
with the existing `revision` field error. The random final key is the write claim token;
only its exact ready, unexpired receipt with zero cleanup attempts can attach. Cleanup's
attempt increment fences late writers. Repeated object work reuses verified final bytes,
and repeated receipt finalization cannot charge twice. This costs two bounded graph builds
for operations with new objects; operations with no object work commit in one transaction.
Legacy event cover copies also run outside locks. Their event-prefix cleanup receipts use
the public bucket; after attachment, the existing public-image lifecycle owns quota release,
so the completed receipt only repairs late writes and never credits quota again. Live cover
receipts are excluded before the bounded cleanup batch is selected. Bookings retains its
separate existing transaction. The HTTP contract adds no retry/idempotency token: supplied
event revision preconditions still reject stale HTTP replays, and legacy unconditioned
uploads and explicit duplicate requests retain their existing semantics.
Scheduling captures a checked `ownership_proven` receipt for imported keys before owner
deletion can remove their original import-object journal.
Completed event intents periodically repair late provider writes without a second quota
credit. Owned-row ORM deletion queues cleanup in the deletion transaction; raw lifecycle
adapters must capture the same journal before deleting rows. Unattached collection waits
24 hours and refuses assets pinned by any revision or relational section.

Account-linked speaker sections retain their row identity across content saves. Removing
one from the draft sets `is_working=false`; it is absent from working projection, new
snapshots, clones and new speaker-link choices, while `EventSpeaker.section` remains intact.
Speaker history uses linked sessions in the selected released snapshot with its frozen
series anchor, retaining the event-start fallback and account-only credit rules.

Curated website text and image descriptions are intentional publication data, like event
titles/descriptions, not private contact/answer fields or new scoped-PII sources. Editorial,
asset and session rows have no User FKs or credentials; revision creators use nullable
`SET_NULL` attribution, never authority. The models have explicit export datasets, field/reference
and unique dispositions, retained object ownership, private-key collectors, quota
reconciliation and module/tenant purge coverage. Portable content travels with remapped
FKs and verified object-journal keys, but release and framing origins reset to false/empty.
An imported asset's typed page row plus its verified same-tenant object journal prove
ownership even after collision-driven key regeneration and a second migration. Deployment
backup retains the original content/release graph. Retention remains registered under
Events tombstoning; the runtime adapter and public surfaces disappear. Deleted page audit
targets remain inert source provenance.

`makerspaces/website_visibility.py`, `website_directory.py`, `website_serving.py` and
`website_views.py` are domain-neutral infrastructure. Typed adapters own public resolution,
query predicates, cards and effective-page release; bookings supplies its adapter without
importing events or inheriting event expiry. Restricted Markdown is rendered by React with
no HTML parser and only HTTP(S) links. Share HTML uses escaped core fields and the existing
public cover, is noindex, and caches content server-side for 600 seconds only after a live
gate on every request; HTTP revalidation prevents unrelease/module changes reviving stale
HTML. Cache identities include subject, tenant and release revision.

Every supported SPA serving config denies framing, including nginx's index fallback.
`/embed/` is proxied to Django, which alone emits the exact `frame-ancestors` policy and
exempts its response from X-Frame-Options. `website_embed_origins` is a separate framing
allow-list (at most 20 canonical exact HTTPS origins; no paths, credentials or wildcards),
never a CORS/staff-origin grant. Empty or invalid stored policy refuses embeds. Only tenant
`MANAGE_MAKERSPACE` may edit it. New proxy locations forward the real client chain so
public throttles do not collapse all visitors into the frontend container's address.

### Event communications and subject reports (Lane D)

`integrations/broadcasts_models.py`, `broadcasts_registry.py`, `broadcasts_worker.py`
and `broadcasts_delivery.py` are always-present shared infrastructure. Domain adapters
own typed campaign/recipient models, resource authority and selection. Events uses
`EventBroadcast` and `EventBroadcastDelivery`; bookings must not import events to reuse
the engine. Campaigns require the domain feature plus notifications and email. Queueing
is serialized by the tenant lock and limited to ten campaigns per hour per makerspace.
The worker batches at 200 accounts, deduplicates by account, and creates each delivery
and its unique outbox relation in one transaction. The existing reminder task recovers
unfinished batches and enqueue failures through per-tenant source-gate boundaries.
This guarantees durable enqueue identity, not exactly-once SMTP acceptance.

Campaign email passes through `integrations/delivery_sources.py` inside `dispatch_delivery`;
selected non-email legs use `events/broadcast_channels.py` personal envelopes, with email pre-skipped.
The durable campaign worker reserves these envelopes in the same transaction as its
recipient cursor, including accounts without verified email. A failed reservation rolls
back the batch; `resume_broadcasts` recovers initial enqueue loss and lost continuation
batches, while the personal outbox sweeper recovers envelope dispatch. On the email path:
immediate, quiet-hours release and retry all reload campaign state, the original sender's
current resource authority and live recipient eligibility. Unknown/tombstoned sources
fail closed. Event recipients need matching registration status/attendance, a verified,
valid account email, active account and any existing membership, notification consent,
matrix, suppression and module/feature gates. Cancellation stops unclaimed sends;
already accepted provider sends cannot be recalled. Templates render data-only bounded
placeholders at send time through the existing email renderer. Ticket URLs navigate to
the authenticated member ticket page; they contain no check-in/admission credential.
Audit records contain state/counts and identifiers, never message bodies or recipient lists.

Campaign sources are excluded when assigning digests AND while collecting digest inputs.
Digest summaries retain input outbox IDs; `delivery_digest.py` rebuilds them by rechecking
each registered source before delivery and every retry, dropping stale entries and skipping
empty summaries. Booking reminder adapters supply durable booking/window/revision/offset
identity via personal envelope source fields; retained legacy email rows use their registered
EmailDelivery/dispatch_email predicate. No generic worker imports a separable domain to implement
these checks.

Bulk event invitations accept at most 200 validated addresses per call and reuse
`create_invite`. Emails contain only an event navigation link. Verified-email resolution
and bound-code redemption use the existing locked resolver; invite-only registration
without a code now uses that resolver and explains missing verification. Organization
audience membership remains an additional admission requirement. No credential enters
an outbox body, template context, log or export.

`operations/report_subjects.py` validates paired `subject_kind`/`subject_id` through typed
domain adapters and resolves the subject inside the selected tenant. Event-scoped
attendance, registration/feedback preview, CSV/XLSX download and saved views require
manage_registrations authority AND tenant VIEW_AUDIT. PDFs require full event management
(tenant/organizer, no scoped grant) and an ended event. New detail/PDF definitions are
unschedulable, non-deployment-aggregate and explicitly excluded from organization reports.
Subject filters are refused on ALL schedules and aggregate paths, including legacy keys.
Unfiltered legacy report permissions and calculation semantics remain intact. Saved views
recheck reader and owner authority against their exact subject. PII previews/downloads
audit; export provenance includes subject identity and tenant-local date bounds. Report
registry PDF dispatch uses the same builder rows, provenance and render throttle as other
formats. Feedback text uses the scoped-PII model accessor; exports never carry ticket tokens.

Campaign subject/body use scoped secondary PII encryption and the DB write fence. Both
concrete history models are tenant export datasets with explicit User closure. Portable
import cancels nonterminal campaigns, clears delivery outbox links/cursors, and skips
pending deliveries; terminal history survives. The source outbox and digest references
are omitted telemetry. Events-only purge removes event campaigns and event-source outboxes,
preserving other domains; whole-tenant purge removes all. These models own no S3 objects;
manual PDF bytes are streamed, never stored. Retention/encryption/purge declarations survive
tombstoning while adapters, feature rows and report definitions disappear.

### Booking public resource websites (BK-F)

`bookings/website_visibility.py` owns the active/public resource predicate extracted
unchanged from `views_public`. New core detail keeps existing direct visibility without
adding central-directory consent. `bookings.website` and explicit page release additionally
gate enhanced detail, images, embeds and share HTML. Only published sections and their
referenced images are public. Private, inactive, foreign, disabled and unreleased enhanced
content returns indistinguishable 404s. Public detail returns core fields and null website
when the feature is off/unreleased; the legacy catalogue remains an array. Availability
and booker-name flags keep their existing separate behavior. Approved public flat price,
currency and duration/lead/horizon/cancellation summaries never expose internal buffers,
machine links, notes, answers, contacts or reservation identities.

`BookingResourcePage` belongs to one resource; its tenant is derived from that typed FK.
Bounded rules/amenity/FAQ/link/sponsor/gallery sections and assets have immutable page
ownership, with SQL guards for cross-page asset references and reparenting. Editorial
text is deliberate publication data, not a new private-contact source; there are no User
FKs or new scoped-PII/JSON fields. Restricted Markdown uses the shared React renderer with
escaped HTML and HTTP(S)-only links. New features default off and are Bookings-parented.

Content and private image changes require live `edit_details`; release/unrelease requires
`publish_page`. Services acquire the source gate, resource and tenant/authority locks,
then check revision and permission again. Publishing cannot make a resource public or
active. Private previews are authorized no-store endpoints; public image IDs never grant
draft access. Saves, release and image changes advance page revision and audit only that
revision. Asset upload accepts no object keys, uses shared bounded staging/sniff/WebP/quota
and rollback cleanup, and stores `bookings/website/<tenant>/<page>/...` privately.
Replacement remaps section references to fresh keys and releases quota only after confirmed
post-commit deletion. Cloning copies the page/sections/assets inside the existing durable
clone transaction with independent keys and reset release; no authority/history is copied.

The Bookings adapter consumes always-present makerspaces visibility, assets, directory,
embed/share and clone mechanisms; it imports no Events services and has no event expiry
rule. Discover/sitemap add public-site and directory consent. Custom-domain sitemaps use
verified canonical resource URLs. Shared embeds require feature/release and a nonempty
exact HTTPS framing policy, and use “Book a time”; nginx/Caddy retain default SPA framing
denial through index fallback. Crawler routes use the existing public cover and shared
escaped, noindex HTML. Live visibility checks precede cache reads; identity includes tenant,
resource update and page release revision, so unrelease/visibility/module changes cannot
revive cached content. Public analytics continues to use route templates, with private
and credential routes excluded.

All three concrete models have literal export fields, datasets, reference/unique policies,
object ownership and retention registrations independent of runtime tombstoning. Portable
import resets page release; typed imported asset metadata plus the same-tenant verified
object journal proves ownership when keys retain source IDs. Deleted page audit targets
remain inert source provenance. Module purge cascades page rows from `BookableSpace` and
collects private keys/sizes; whole-tenant purge, storage reconciliation and backup/migration
capture include gallery objects. The core payment ledger remains outside module purge.

### Booking clone, edits and cancellation undo (BK-B)

`bookings.clone` and `bookings.staff_tools` are opt-in Bookings features with no
Events dependency. Cloning requires tenant `MANAGE_BOOKINGS`, copies declared
configuration into an active private resource with a fresh UUID and owned cover key,
and never copies reservations, grants, feeds, payments or delivery/arrival history.
Rules use model defaults unless explicitly copied by a `MANAGE_MAKERSPACE` actor;
machine links revalidate installed modules and tenant ownership. The shared durable
clone transaction accounts storage and cleans failed copies. Query-free extensions
in always-present makerspaces infrastructure let website adapters copy their children
inside that transaction; a copied website must remain unreleased.

Reservation note/answer and time edits require live `manage_reservations` authority
and run under source/write fences and resource then booking locks. Inputs are strict
allow-lists; answer edits validate the current schema into the existing private
snapshot format, and audit only changed field names. Time edits permit only pending
or confirmed rows whose old start is strictly beyond the current cutoff; the proposed
start must also be strictly beyond it, using one server-clock snapshot. Shared
`bookings/admission.py` checks active resource/owner, optional-membership waiver,
certification, duration, lead/horizon, opening hours and buffers. Moves check conflicts,
retain status and identity and increment the calendar revision; an owner's move also runs
the "Who can use" eligibility check for the new time (977). A confirmed booking in an
approval-required room stays confirmed. Approval
intentionally retains its established narrower policy.

**A move re-prices the booking under the same lock when the quote changes** (decision 2186,
`booking_move_hours.py` / `booking_move_money.py`). Old and new windows are both quoted with today's
rules from the same hours balance; an equal total with no extra included hours changes nothing.
Otherwise the price confirmation digest is required (409 `price_changed` with the preview). A pending
booking freezes its quote again (only that locked path sets `app.allow_booking_reprice`); a confirmed
booking's unpaid charge is cancelled and replaced at the next `programme_generation`, because amount,
tax and pricing snapshot of a charge never change. A settled or waived charge, or one with a live
checkout, native intent, claim or second-person confirmation, is never edited: the member gets 409
`price_changed` without a preview and is told to ask staff; staff confirm and move. A STAFF move of an
unpaid charge whose only obstacle is a checkout link closes that link and replaces the charge, and keeps
the old one unless the provider confirms the closure (decision 2222). A kept charge is reported to the
screen (`price_left_standing`), and
`booking.rescheduled` records `old_price`, `new_price` and `money` so they can refund the difference in Money; to collect more, cancel this booking and book the new time. Active-arrival refusal runs in this same locked movement boundary; the model save
guard rotates the credential atomically with the calendar change using the captured
server clock. Detail edits also refuse arrived and terminal reservations.

Cancellation records nullable `cancelled_at` and `status_before_cancel` in the same
atomic transaction as calendar changes, audit and required pending-debt cancellation.
Legacy null provenance refuses undo. Undo requires current cancelled state, prior
pending/confirmed, and `cancelled_at <= now < cancelled_at + five minutes`. Any
historical payment row or newly required charge refuses it. Ordinary current admission
must yield exactly the prior state; previously approved confirmations cannot bypass
an approval policy. Pending restores occupy no window, matching creation. Restore
preserves creation time/identity, clears cancellation provenance, increments calendar
revision, audits `booking.restored` and schedules `restored` after commit through the
normal registered requester/staff templates and preference/module gates. Refusal or
rollback emits no restored event. These scalar provenance fields travel with the
existing booking dataset; they add no User edges, PII mapping or object ownership.
Existing booking module/tenant purge and owned-image collection cover clones, while
the core payment ledger remains retained. Target undo still needs live authority,
current admission and its server clock; portable provenance is never permission.

**Staff price confirmation** (decision 216, `bookings/staff_price_confirmation.py`). The staff
preview (`views_admin_booking_quote.py`, no write, no audit) authorizes `manage_reservations` on the
room and an active local member first, then returns the quote plus a SHA-256 digest over room,
member, UTC window, charge mode (`tracked`/`off`, so flipping charge tracking forces a fresh
confirmation) and the pricing quote digest. `create_booking` verifies it AFTER locked admission and
quota; a mismatch is 409 `price_changed` with the fresh preview and no booking or debt is written,
and the verified quote is the one frozen on a pending booking. Only the single staff create accepts
it (optional there; recurring creation keeps the unconfirmed contract); the event-linked replacement
requires it. No pricing lives in the module -- the amount is always `service_payments.booking_quote`.

**Booking readiness** (`bookings/admission_readiness.py`, the `.../bookings/readiness/` routes) shows
what a staff booking would meet before submit. Every blocking answer comes from CALLING the
admission seams (`_refuse_room_outage`, `_refuse_machine_under_repair`, `_require_certification`
with no override reason, so no override audit) and catching their refusal -- never restate a rule
here, and never write. A WARN-mode room outage and a maintenance lockout are warnings, not
refusals, because admission does not refuse on them. `maintenance_link` is offered only while
`machines.maintenance` is on and to an actor `machines.access.can_manage_machine` admits for that
exact machine.

### Booking resource analytics and exports (BK-E)

Booking reports extend the always-present report registry and subject/PDF infrastructure;
no booking code imports separable events. `subject_kind="bookable_space"` resolves the
resource inside the selected tenant before a builder runs. New analytics, reservations
and answer previews/downloads/saved views require live tenant `MANAGE_BOOKINGS` or that
resource's `manage_reservations` grant, AND tenant `VIEW_AUDIT`. PDFs require full tenant
booking management plus audit and a complete positive date period. Rules/price/payment
permissions, scanners and descriptive editors convey no report authority. Saved views
reauthorize their owner and reader on every replay; sharing never grants access.

`bookings.analytics`, `bookings.utilization_pdf` (also needs analytics) and
`bookings.exports` are opt-in Bookings children requiring Reports, discovered by the
installer without installing Reports implicitly. All four new definitions are
unschedulable, non-deployment-aggregate and explicit organization exclusions. Subject
filters are refused on every scheduling/deployment/organization path, including legacy
`booking-utilization`. The unfiltered legacy report retains its permissions and metrics.

Resource analytics applies the resource predicate BEFORE the existing utilisation
aggregation. Confirmed/completed/no-show reserved intervals clip to the requested window;
the denominator is the whole calendar window, never opening hours or measured use.
Utilisation is null without both bounds. Dates are inclusive tenant-local calendar labels
converted by `local_day_bounds` to UTC half-open bounds; exports stamp those instants,
subject and tenant timezone in provenance. Reservation/answer details select overlapping
booking windows (not creation dates), retain original booking timestamps and use explicit
column lists. PII reads use model attributes and eager tenant paths, never raw values or
ciphertext. Custom-answer snapshots preserve their stored labels. No notes, payment data,
public booking UUIDs, feed/check-in credentials or arbitrary model fields are exported.
Previews/downloads audit through the source write fence; subject responses are private,
no-store. CSV/XLSX keep the shared formula protection and export renders are throttled.

`reports_booking_resources.extend_with_booking_arrival_counts` is the named BK-C hook.
It now calls `bookings.arrival_projection.arrival_metrics` over the same tenant, resource
and half-open reservation-overlap predicate, sets `arrival_counts_available=True`, and
adds `arrived_reservations` and `confirmed_without_recorded_arrival` to resource rows and
CSV/XLSX/PDF columns (report version 2). Reversals clear the current arrival; completion
alone never implies one. The resource UI labels these counts separately from reservation
hours. Legacy tenant utilisation retains its existing fields and calculations. The shared PDF renderer embeds a Unicode
font (bundled Apache-licensed Roboto through the shared, domain-independent font
helper), rather than silently dropping Greek glyphs from bundled Vera. This keeps
Latin, Greek and Cyrillic coverage independent of the host's installed fonts.

This lane creates no persistent models/fields, stored report objects or new routes.
Existing SavedView import projection resets state/sharing, so source subject IDs cannot
replay in another tenant. Existing tenant/module purge, classification, User closure,
encryption and object ownership remain sufficient; the model catalog hash is unchanged.
Tombstoning Bookings removes its subject adapter, report definitions and feature keys;
tombstoning events does not affect booking reports.

### Booker communications and occurrence reminders (BK-D)

`bookings/broadcasts.py` is a thin typed adapter over the always-present
`integrations/broadcasts_*` engine. `BookingBroadcast` targets exactly one resource
and its tenant, a future start window ending within 366 days, and pending/confirmed
states (confirmed by default). Selection excludes started and contact-only bookings,
deduplicates by account and uses the current verified account email, never copied
`Booking.email`. Compose/queue/cancel and every send require live `manage_reservations`
through `booking_authority`, `bookings.broadcasts`, Notifications and Email, plus a
servable tenant. Ten queues/hour/tenant are serialized by its row lock;
API calls additionally have a per-user throttle. Sender revocation and matching booking
loss stop unclaimed sends on immediate, quiet-hours and retry paths. Render-time loss
also skips safely. The batch worker reserves saved bookings-category choices through
`broadcasts_personal.py` envelopes instead of the email leg, in the same transaction as
the recipient cursor. Reservation failures roll back that batch for recovery. No campaign body
enters a staff room. Personal envelopes use the shared timing policy.

`communication_recipients.py` preserves current account standing, optional membership
status/notification consent, requester selection, matrix, personal preferences and
suppression. Account-owned booking reminders do not require the Membership module.
Email-only eligibility gates do not suppress independently enabled requester inbox delivery.
`reminders.py` now emits `bookings.reminder` personal envelopes through `reminder_envelopes.py`;
`notification_sources.py` owns their live revision/owner/toggle check. The legacy email adapter
`reminder_delivery.py` retains source `bookings.booking`: tenant/resource/booking/
recipient IDs, exact UTC start/end, calendar sequence, reminder kind and offset are
stored on the outbox. The claim subject includes the occurrence window and revision;
an old revision's completed claim cannot suppress a moved or restored occurrence.
Legacy claims still prevent duplicate/uncertain sends for the same start on upgrade,
including bookings whose calendar sequence already advanced through approval. Delivery reloads
that exact source and requires confirmed status, a future start, current offset and
effective requester toggle. The shared digest retains input outbox IDs and rebuilds
at inclusion, delivery and every retry; stale entries are dropped, empty summaries
skip. Legacy source-less booking reminders fail closed even when Bookings is tombstoned.
No note, answer or credential belongs in source metadata or a template placeholder.

Campaign subject/body use scoped secondary PII encryption and the persistent DB write
fence. Concrete campaign/delivery datasets include both tenant and typed resource closure,
with explicit created_by/recipient User edges. Import cancels nonterminal campaigns,
zeros cursors, marks recipients complete, clears outbox links and skips pending delivery
history. Audit targets remap through the exported-model catalog; count-only metadata
has no new reference edges. Outbox/source/digest references are omitted telemetry.
Bookings-only purge removes booking campaigns and booking-source outboxes, retaining
other domains and letting shared summaries rebuild survivors; whole-tenant purge removes
all. No S3 objects are created, so object/storage/backup ownership registries need no
new keys. Retention declarations remain present under tombstoning; runtime adapters and
the opt-in capability disappear. Restored lifecycle notifications remain BK-B's concern.

### Booking resource staff grants (BK-A)

`bookings/booking_authority.py` owns every booking staff predicate, including locked
service mutations. Tenant `MANAGE_BOOKINGS` retains local fixed-role-set and organization
action authority. A resource grant adds only its typed `BookableSpace`: `edit_details`
allows name/kind/description/capacity/location/form and images; `manage_reservations`
allows roster, purpose-limited member selection, ordinary on-behalf creation/recurrence
and lifecycle transitions. `check_in` and `publish_page` reserve their separate scanner
and page-release boundaries for their owning lanes; neither admits roster or contact data.
No grant conveys rules (`MANAGE_MAKERSPACE`), pricing, machine links/certification
overrides, activation, public/name policy, payment controls, cloning or delegation.
Staff creation retains active local membership/current waiver and ordinary booking rules;
account-only self-booking remains independent of membership. Grant-only rosters have no
payment summary; finance actions retain existing tenant finance/payment permissions.

`bookings.staff_grants` is opt-in, parented on Bookings, with no events dependency. Live
queries recheck account standing, module/feature, canonical servability, target ownership
and revocation. Origin target registration applies to every new route.
The shared source registry projects `source="booking_grant"` with resource permissions,
never tenant actions; sign-in/refresh/MFA discover it without importing events. Mixed
assignments share the narrow workspace. Revocation is effective on the next request and
before a locked mutation. Always-present `resource_grant_locks.py` stabilizes delegation
against local roles, accounts and organization authority, shared by events and bookings.

Concrete `BookingSpaceStaffGrant` and `BookingSpaceStaffGrantInvite` use the shared
seven-day HMAC-only invitation lifecycle and typed resource FKs. Only tenant
`MANAGE_BOOKINGS` creates, updates or revokes; redemption revalidates the sender's live
authority, permission subset and matching verified email under resource/tenant/invite
locks. No grantee can delegate. State changes audit `booking.staff_grant_*` without
credentials or contacts. Raw invitation tokens appear once or in synchronous redacted
email fragment links; no persisted outbox body or query cache contains them.

Both entire models are omitted at both export fidelities and DROP on portable import.
They have no datasets or unique-value materialization. All five User edges are excluded
from archive closure; audit targets retain inert source provenance. These rows contain
only keyed email digests and account FKs, no new PII fields or S3 objects: no encryption,
write-fence mapping or object collector is needed. Module purge explicitly deletes both
credential tables in that tenant; whole-tenant purge cascades them. Retention registration
survives tombstoning; runtime discovery/routes/features do not. Source migration gates
apply before grant mutations. The catalog pin includes both concrete model graphs.

### Booking printable passes (BK-G)

`bookings.passes` defaults off, belongs to Bookings and requires
`bookings.confirmations`; it has no Events, Membership, Presence or payment-rail
dependency. Owners may download confirmed/completed passes through their existing
private account-owned confirmation scope. Claim sessions are explicitly refused.
Staff printing requires live resource `check_in`, the check-in feature, a
confirmed/completed booking and a current active arrival. Neither `edit_details`
nor reservation-management alone grants scanner printing. Resource -> booking locks
serialize the final arrival check and render/audit with arrival reversal and lifecycle
changes. A completed arrival may print until explicitly reversed.

Every save, template read, preview and actual render validates the same fixed field
bindings: display name, resource, tenant-local booking window and optional numeric
booking reference. Unknown/legacy custom-answer, note, contact, QR, public-token,
arbitrary-text and artwork bindings refuse; no sensitive binding is silently removed.
Only these four projected strings cross into the shared PDF renderer. Template editors
can preview only fixed fictional values, never select another person's booking.
All booking passes use this answer-free policy, regardless of additional roster/export
authority. Actual PDFs are regenerated after authorization, never cached or shared with
sample previews or confirmation PNGs. Public booking/check-in identities never print.

The existing always-present `operations/printable_*` utilities own grid geometry,
Unicode/RTL/fallback fonts and overflow refusal. Layout is bounded version-2 JSON on
`BookableSpace.pass_template`, copied independently on ordinary resource cloning.
It contains no PII, User FK, object key or live embedded reference: the existing tenant
resource dataset and purge paths cover it, both export fidelities emit it, and portable
import preserves configuration subject to target feature/authority gates and render
validation. No encryption registration or object collector is needed, and no PDF or
artwork is persisted. The schema graph pin includes the new field and the integrated
Lane E/BK-C models. Uninstall retains layouts; module/tenant purge deletes them with
their resource, preserving other tenants and the core ledger. Template writes, previews
and downloads audit identifiers only. All pass routes are private/no-store/no-referrer
including pre-dispatch failures; renders are limited to 30/hour/account.

### Booking confirmations and QR arrival (BK-C)

`bookings.confirmations` and `bookings.checkin` are opt-in Bookings-parented features;
check-in additionally requires confirmations. Owned detail, QR PNG, rotation and one-booking
ICS use the existing account-owned booking predicate without requiring membership, events,
presence or the payment rail. Existing revoked-member and account restrictions still apply.
Submission returns the noncredential booking UUID and confirmation availability; the
honeypot response remains status-only and creates nothing. Account-less claim sessions
are explicitly refused on these durable credential/download routes. Every private success/error is
no-store/no-referrer. PNG/ICS downloads and credential rotation audit without private content.
`calendar_render.booking_calendar` serializes both feed and single downloads with stable UID,
calendar revision, and CANCELLED/TENTATIVE/CONFIRMED state. Calendar links contain only public
resource title/location and selected times. PNGs contain resource/window/status and the QR,
never contacts, notes or custom answers. No PNG is persisted or reused as a printable pass.

Booking QR credentials are independent random UUIDs prefixed `spaceworks-booking:`; neither
public booking identity nor calendar tokens are accepted. Scanner requests carry credentials
only in POST bodies. `check_in` authority is checked on the selected resource for read-only
resolve and again under resource -> booking locks for arrival/reversal. Malformed, unknown and
foreign-resource credentials have uniform 404 responses. Scanner projections are answer-free:
display name, resource, window/status, current arrival and advisory waiver state. Scanner-only
users cannot open the roster, contacts, answers, notes or payment summary. Camera capture and
manual entry require explicit resolve and confirmation; no station/offline/door path exists.

Only confirmed reservations on active resources may arrive, inclusively from 30 minutes
before start through end. Duplicate arrival is idempotent only while still eligible. Arrival
never changes occupancy, completion, payment, presence or physical access. Cancellation,
member/staff time edits and no-show require an explicit reversal first; no-show additionally
requires confirmed and ended. Completion after end is valid with or without QR arrival and
retains an existing arrival. Authorized reversal after completion clears only arrival, never
reopens the booking. Pending and all terminal states refuse new/reinstated arrival.
`services_arrival_policy.prepare_booking_save` protects ordinary service saves, including
BK-B staff edits and exact undo, under their existing locks: terminal/started/old-cutoff and
new-cutoff time edits refuse; moving/cancelling/restoring atomically rotates the old QR.
Member rescheduling uses one clock snapshot for old/new cutoff checks and current account /
optional-membership waiver eligibility. BK-B retains ownership of full staff-edit admission,
cancellation provenance and restore notification policy; it can set `_arrival_clock` to its
already-captured server time before saving. Queryset updates are not workflow entry points.

`BookingCheckInEvent` is append-only at ORM and PostgreSQL boundaries; corrections append
`reversed` facts and change only `Booking.arrived_at`. Every mutation audits IDs/actions,
never credentials. Shared log redaction removes prefixed QR payloads. History is an explicitly
tenant-filtered portable dataset, its actor joins the reviewed User closure, and subject export
follows the booking owner. The credential is omitted at both fidelities and regenerated on
import; arrival/history remain historical facts. No new free-text PII, encrypted column or
stored object is introduced; the existing booking name accessor and encryption fence apply.
Bookings/module and whole-tenant purge explicitly remove immutable history before its
PROTECTed booking, using their existing authorized immutable-delete context. Retention
registries remain present when bookings is tombstoned. BK-E calls
`bookings.arrival_projection.arrival_metrics(queryset)` with its already-authorized tenant,
resource and date predicate. It returns `arrived_reservations` and
`confirmed_without_recorded_arrival`; these counts never imply measured-use duration or
replace calendar reservation utilisation.

### Unified busy overlay (P1-3, P3-1, P3-4, 2026-11-09)

- **One read-only overlay, three owners.** `bookings/busy_overlay.busy_blocks(space, lo, hi, staff=...)`
  projects room outages (`maintenance.repairs.room_outages.open_outage`, block or warn), the repair
  window of the machine a room books (`machines.booking_gate.repair_window`) and closures (the gaps in
  `published_open_intervals`, only when `opening_hours.has_hours`). It refuses nothing; admission still
  calls the same seams. Each layer disappears with its owner (maintenance tombstoned, machines
  tombstoned, no hours recorded).
- **Public sees only `unavailable` / `closed`.** Never a reason, never `room_outage`/`machine_repair`, and
  never a warn-mode outage (it refuses nothing). Decision 219c: the public availability read
  (`public_busy_blocks`) carries `unavailable` ONLY when the room has `show_public_availability`
  (`closed` is the published hours and always shows); the public event venue carries no blocks at all,
  only a neutral `space.venue_update_pending` boolean when the room is out of service during the event
  (no windows, times or reasons; no closures: events may run outside hours). Staff
  (`manage_reservations`, the staff availability read) see kind, severity and the outage reason.
- **Feeds stay personal.** The member booking feed and the combined feed add opaque (`TRANSP:OPAQUE`)
  `Unavailable` / `Space closed` VEVENTs only where a block overlaps one of the reader's OWN next 50 live
  bookings (`busy_overlay_ics`); no other room's state ever enters a personal feed.
- **Maintenance in the combined feed (P3-1)** reuses `maintenance.calendar_feed.schedule_components`: only
  with `machines.maintenance` on, both apps active, and only the machines in the reader's machine scope
  (fails closed: a member with no machine scope gets none). It does not require
  `maintenance.calendar_feed`, which governs the separate maintenance bearer feed.
- **Open now (P3-4).** The bootstrap's `makerspace.open_status` is emitted only when hours are recorded
  (byte-identical otherwise). A client past `closes_at` / `next_opens_at` holds a stale status and shows
  nothing rather than guess.

### Event-scoped staff grants

`events/event_authority.py` is the staff event authority API: tenant `MANAGE_EVENTS`,
unchanged organization organizer authority, relevant series authority and live scoped grants.
`edit_details`, `manage_registrations`, `manage_invitations`, `check_in` and
`publish_schedule` confer only their event operations. A grant never adds makerspace RBAC
actions or widens `scope_by_makerspace`; list predicates admit only its event or series
occurrences. Grant management, station PINs, collaboration, payments, deletion,
certificate issue/revoke and analytics PDFs remain tenant/organizer operations.
The one delegated exception is decision 15 helper invitations: an event (never series) grant
holding live event-wide `manage_team` reaches the event's `staff-invites`/`staff-grants` routes
and the grant detail/revoke routes (`views_staff_grants.py`); its lists contain only rows it
issued (`created_by`/`granted_by`), and every write is still decided by
`contributions.authority.subset_validator` (one helper role, held permissions, old+new scope).
The drawer's Team section renders only `EventHelperInvites` for such a holder.

Concrete `EventStaffGrant` and `EventStaffGrantInvite` rows belong to events and use typed
event/series FKs, exactly one target, and partial uniqueness for live grants. The abstract
fields and locked create/redeem/update/revoke mechanism live in always-present
`makerspaces/resource_grants_models.py` and `resource_grants_services.py`, parameterized
by a domain adapter. Bookings can supply its own concrete models without importing events.
Permission validation, HMAC-only token/contact digests and seven-day expiry are shared.
Redemption locks the resource and invite, rechecks single use, expiry, revocation, resource
servability, the creator's current management authority and non-escalation, and requires a
matching verified account email for bound invitations. Raw tokens are returned once and
may appear only in synchronous redacted invitation email links, never persisted outbox
bodies, list responses or audit metadata. Every mutation records `event.staff_grant_*`.

Account staff sign-in/refresh, workspace discovery and staff MFA consult the query-free
`makerspaces/resource_grant_sources.py` registry, never events directly. An active app
registers its source in `AppConfig.ready()`; a tombstoned app contributes no authority.
Queries recheck grants on every request, including tenant/module and staff-origin scope.
Granted events are projected with `source="event_grant"` and their permissions; no
makerspace actions are manufactured. Organizer authority is unchanged.

Both entire models are omitted at **both export fidelities** and `DROP` in tenant imports.
They have no export datasets or target uniqueness materialization: a target must reissue
all delegated authority and credentials. Their User FKs are explicitly excluded from user
closure, and retained audit targets become inert source provenance. Email is never stored
in these rows, only a deployment-local keyed digest, so they need no PII encryption mapping
or S3 collector. Events module purge and whole-tenant purge delete both concrete models;
retention registration survives tombstoning even though discovery and routes disappear.

### Participating-organizations audience (Lane G)

`participating_organizations` requires `events.organization_audience` (Events parent,
default off); it needs neither membership installation nor account-registration features.
The live candidate set is the event's selected audience organizations
(`EventAudienceOrganization`, single events only) plus its organizer organizations plus its
venue's OWNER organization. Manager/affiliate links and accepted collaborators add no organization.
Active direct organization members qualify regardless of action grants; active members
of the candidates' OWNER-linked spaces also qualify. Accounts must be persisted, active,
unrestricted and non-stub. Organizations must be active; public-profile consent is not
eligibility. Both venue and contributing spaces use canonical servability. No membership or RBAC
identity is created. The venue remains the PII, audit, money and routing anchor.

`organizations/audience.py` is the reusable, always-present batched membership predicate.
The events adapter `organization_audience.py` fences event -> all discovered makerspaces
(sorted PK) -> organizations -> accounts (NO KEY UPDATE) -> links -> memberships, then
rechecks the proof. Ownership changing during root discovery refuses with a retryable
409 rather than acquiring an out-of-order root. Organization console and standalone
admin owner-link mutations route through `services_console.change_link`; the inline
under Organization is read-only to avoid parent-first owner writes. Series organizer
projection/removal locks all affected occurrences before the makerspace root.

Registration, re-registration, approval, automatic/manual promotion and cancellation undo
all apply the live predicate under the event lock. Automatic FIFO skips ineligible rows
without changing their queue, quote or debt; explicit operations refuse atomically.
Optional code/email invites require the invite feature and cannot substitute for membership.
Bound codes and email resolution require verified email, and failed admission consumes
no invite/promo. Public/staff/partner registration share host-waiver checking/stamping:
current explicit self-consent or already-recorded current consent is required. Staff cannot
assert another person's acceptance. Partner membership, collaboration, waiver and module
requirements remain additional requirements, with no presence-session dependency.

Public projections expose only usable organization IDs/names and the audience label.
The separate authenticated eligibility advisory is private/no-store, varies on authorization
and cookie, and carries no membership/proof identity. The staff roster's batched live
`no_longer_eligible` flag is advisory; eligibility loss never cancels a ticket. Saved admission
provenance permits exact-owner QR, PNG, one-registration ICS and cancellation after loss,
subject to existing account/local-membership, tenant/module and recorded-waiver safeguards.
It never grants membership history. Audience writes recheck `edit_details` under locks and
audit old/new audiences and organization IDs, never membership lists.

Event/series `organization_admission_blocked` is exported data but RESET to true during
portable import. Global organizations, memberships and organizer bridges remain excluded;
an unrelated target venue owner cannot make an imported audience ready. Only explicit
staff audience reconfiguration clears the block; generated occurrences and clones inherit
it. Deployment backup preserves the original graph/marker. These booleans add no PII,
User edge or object ownership. Existing event datasets and local purge predicates retain
responsibility; local purges never delete shared global organizations or foreign organizers.

### Organizers, partners and audience organizations (int-events, 2026-10-16)

- **Audience is not authority.** `EventAudienceOrganization(event, organization, added_by,
  created_at)` admits an organization's members to a `participating_organizations` event and
  nothing else: no `event_authority`, `organizer_authority` or `staff_grant_locks` path reads
  it. An organization that should co-manage an event is an ORGANIZER (`EventOrganizer`),
  which grants its `MANAGE_EVENTS` members management of that one event.
- **Organizers stay limited to the actor's own organizations** (active membership in every
  newly assigned one; superadmin exempt) -- deliberately no consent/invitation flow for
  external organizers, because attaching an organization as an organizer hands its event
  managers authority over this event. Other organizations are added as AUDIENCE instead.
- **`candidate_ids` is a union for back-compat**: audience rows + organizers + venue owner.
  Events that chose this audience before audience rows existed keep exactly their audience;
  series and occurrences have no audience rows and keep the organizer/owner set. Audience
  writers hold the event lock first (`_locked_event`), the same order as organizer writers,
  so the admission fence sees the old or the new set, never half. Writes need `edit_details`
  (rechecked after `lock_authority`), refuse terminal events with 409, audit
  `event.audience_organizations_updated` with old/new IDs only, and are a no-op (no audit)
  when the set is unchanged.
- **Discoverability is opt-in.** `Organization.is_discoverable` defaults to False for new
  AND existing organizations; only `manage_organization_profile` governance toggles it
  (profile PATCH, audited as `organization.profile_updated`). The staff directory
  (`GET admin/organizations/directory/`) returns active organizations that are discoverable
  or that the actor actively belongs to (superadmin: all active). A NEWLY added audience
  organization must pass that same predicate server-side; an already-listed one may stay
  after it stops being discoverable. The route lives in the events app so a tombstoned
  `events` takes its only consumer's directory with it.
- **Partner makerspaces are picked, not typed.** `GET admin/event-partner-makerspaces/`
  returns servable spaces with the `events` module that are in the central public directory
  (`public_site_enabled` and not `hidden_from_central_directory`) plus spaces the actor holds
  `MANAGE_EVENTS` in -- nothing the public site does not already list. Invitation and
  accept/decline consent are unchanged.
- Both directories need an actor who runs events somewhere (tenant `MANAGE_EVENTS` or an
  organization membership granting it; superadmin), are paginated at 24 and throttled
  per user (`event_directory_search`, 120/min). They are global routes, so a custom staff
  origin refuses them like every other unscoped admin route.
- **Create applies everything in one transaction.** `create_event` takes optional
  `organization_ids`, `audience_organization_ids` and `collaborator_slugs` (create-only
  `EventCreateSerializer`; PATCH still refuses them) and calls `replace_organizers`,
  `replace_audience_organizations` and `invite_collaborators` inside its atomic block, so any
  refusal creates no event. It locks the host AND every partner space up front in PK order:
  the new event is invisible to everyone else, so taking spaces before it cannot deadlock,
  whereas acquiring a partner after the host could deadlock against a reciprocal create.
- Retention: `EventAudienceOrganization` is OMITTED from tenant exports (it references a
  deployment-global organization) and so `DROP` in tenant imports; its `added_by` is a
  declared User edge; whole-tenant purge deletes it with organizer rows; events module purge
  and event deletion cascade it.

### Check-in list and staff role labels (int-events, 2026-10-16)

- `GET admin/events/<pk>/check-ins/` needs only the `check_in` event permission, so a door
  volunteer or speaker grantee can see who arrived beside the scanner. It lists ATTENDED
  registrations (a corrected attendance leaves the list) with the latest
  `EventCheckInEvent` per registration (served by `event_checkin_history_idx`), newest first,
  paginated at 24. The projection is minimal on purpose: attendee name, ticket type name,
  `attended_at`, source (`qr`/`manual`/`offline`/`station`/`legacy`) and the checking
  actor's display name -- never email, phone, payment or custom answers.
- `EventStaffGrant.role_label` / `EventStaffGrantInvite.role_label` (`speaker`,
  `volunteer`, `check_in`, or blank) are DISPLAY ONLY. Permissions alone decide authority.
  The shared resource-grant lifecycle carries it through `GrantAdapter.label_field`
  (bookings passes none): invites store it, redemption copies it to a new grant and only
  fills a blank label on a merged one, PATCH changes it only when sent, and audit metadata
  includes it only when non-blank. The "Speaker" preset in the console is `check_in` only.

### Event access, ticketing and discovery (WP1, 2026-10-11)

- **Lane B staff tools (2026-10-15).** Duplication requires live `edit_details` authority,
  creates a fresh draft identity, defaults to standalone, and never copies registrations,
  credentials or grants. Optional series attachment requires management of that series.
  The explicit adapter copies only declared children and fresh owned asset keys; durable
  outer transactions roll back quota and clean failed copies. Shared helpers in makerspaces
  and operations never import events, so bookings can reuse the mechanisms.
- **Cancellation undo restores state, not money.** Cancellation records server-clock
  provenance; legacy null provenance refuses undo. Within five minutes, event and ticket
  locks serialize exact restore with registration and promotion. Any historical charge,
  invite/promo consumption or newly required charge refuses it. Confirmed/approval restore
  uses the registration admission helper; waitlist restore preserves its queue position,
  except a later-created waiter's intervening promotion moves it to the tail. Creation time
  remains intact. Refusals mutate nothing; restore audits and dispatches `registration_restored`.
- **Ticket PNGs are owner-only, registered/attended-only, no-store, throttled and audited.**
  Calendar formatting receives only authorized public fields. Public projections honor
  `show_registration_count`, including suppressing exact ticket spots when counts are hidden.

- **Events no longer requires membership.** `members` remains the default audience. `accounts`
  requires `events.account_registration` and `require_active_account`; `invite` requires
  `events.invites`, that same account guard, and a usable event-bound invite. Guest/no-account signup
  remains deferred. Collaborating-space registration still uses `require_active_member` there.
- **No membership is created by event registration.** Staff on-behalf registration names a real
  account or existing walk-in. QR reads and member cancellation may use the caller's own
  account/invite registration; that grants no other member history or tenant authority.
  The registration preserves its admission audience so event/series edits cannot revoke an existing ticket.
- **Codes are credentials, never audit content.** Invites and promo codes use deployment-keyed
  digests. Optional invite email is a keyed digest too. Expiry, revocation, email binding and limits
  are checked under the event lock; invalid/expired/foreign/exhausted codes return the same 404.
  The registration throttle bounds redemption. Duplicate retries spend no additional use.
  Codes are shown once to authorized staff, never in subsequent list responses or public payloads.
- **Ticket eligibility degrades to public types.** Membership off or no active membership hides and
  refuses member types. Event capacity and ticket capacity both apply, with 0 meaning unlimited.
  FIFO promotion skips a full type while considering eligible waiters for other types. Sales windows
  gate new sales, not an already accepted waitlisted quote.
- **The registration freezes its quote and discount.** New registrations reserve invite/promo uses
  only in the successful attachment transaction; this includes approval and waitlist rows. Cancellation
  does not restore a use. Per-redemption audit records IDs and discount amount, never code or email.
  Charges are raised at REGISTERED through the existing record-first seam; no online rail is required,
  and offline settlement still requires an append-only ManualSettlement. Local ledger creation failure
  rolls back admission and code use; optional provider failures preserve the recorded debt. Legacy null quotes retain
  the previous flat-price behavior. Paid cancellation re-registration stays refused.
- **Ticket templates are copied, not shared.** Series creation copies its template rows into each
  occurrence; per-type occupancy belongs to that occurrence. Editing one copy cannot change others.
- **Discovery is public-only.** Categories and tags are tenant-scoped. Detail reuses the public
  serializer; private, terminal and unknown events are indistinguishable 404s. Module-off is the typed
  `module_disabled` 404.
  Source code digests are omitted from exports; imported code rows are revoked and receive inert,
  fresh random digests. They cannot grant admission or discounts on a target deployment.


- **The event venue Station is a public bearer channel with a fixed compatibility contract.** Its public
  token stays in `/api/v1/event-checkin-stations/<public_token>/...`; the signed HttpOnly cookie is named
  `sw_event_station`, is scoped to that token's API prefix, uses salt
  `spaceworks.events.station-cookie.v1`, and contains exactly `public_token`, `version`, `session_id` and
  `expires_at`. PINs are eight digits and their HMAC input remains
  `spaceworks:event-station-pin:v1:<event_id>:<version>:<pin>` under `EVENT_STATION_PIN_PEPPER`; rotation
  increments the version and invalidates earlier cookies. Public failures are deliberately uniform, and every
  success response is no-store. PIN exchange requires the exact allowed Origin/Referer plus
  `X-Station-CSRF`; the existing token/IP/session/reveal throttle scopes, event window/status checks,
  `events.offline_checkin` feature gate and tenant source-migration gate are part of the protocol.
- **Shared Station metadata is inert; credentials are the complete live authority envelope.**
  `makerspaces.Station` holds only tenant, kind, name and provisioning provenance;
  `makerspaces.StationCredential` holds the public token, encrypted/revealable PIN, digest, rotation version,
  enabled state and timestamps. Portable export/import carries Station metadata without `created_by` and
  without any credential, so it arrives inert. Deployment `database.dump` recovery is different: it preserves
  Station, binding and every credential field byte-for-byte, so an enabled URL/PIN remains usable and a
  disabled credential remains disabled.
- **Event Station authority remains owned by events through `events.EventStationBinding`.** The binding is
  one-to-one on both event and Station, and services require the same makerspace plus kind `event_checkin`.
  Events purge locks and collects those Station IDs, then removes their credentials, bindings and Stations;
  scanner/handover Stations survive an events-only purge, while whole-tenant purge removes every kind. A
  tombstoned events app mounts no event Station URL. Disabling a credential blocks sessions, while PIN reveal
  requires a usable-password step-up and keeps the existing audit actions. Roster and synchronization stay
  event services, and station attendance remains anonymous (`actor=None`, source `venue_station`), distinct
  from authenticated staff offline check-in.
- **A kiosk Station PIN opens a channel; it never authorizes a handover (phase 9b, `inventory.kiosk`).**
  Scanner/handover Stations are managed under `MANAGE_MAKERSPACE` (`station_views_admin.py`; the event kind
  is refused). The PIN (`spaceworks:kiosk-station-pin:v1:<station_id>:<version>:<pin>` under the existing
  `EVENT_STATION_PIN_PEPPER`) buys only the `sw_kiosk_station` cookie, path
  `/api/v1/kiosk-stations/<token>/`, which is session-bound bearer material, never device-bound. Every
  cookie-accepting route runs the exact Origin/Referer + `X-Station-CSRF` check and the
  `StationSessionRevocation` lookup; session DELETE records the revocation before clearing the cookie, so a
  copied cookie is dead for the rest of its signed life. Rotation and disable revoke every lease.
- **Kiosk work is attributed to a real User through a `StationOperatorLease`.** A lease needs a normal login
  AND the Station cookie; it stores `station-kind allow-list ∩ rbac.effective_actions ∩ live capability
  conjunctions` (local membership or organization grant -- never a second membership-only gate), is clamped
  to the session expiry, and holds no bearer token. Every work/evidence/command call re-checks the signed
  token, row, Station/session/version, active user, live RBAC, source gate and the literal operation in
  `hardware_requests/kiosk_command_policy.py`; the stored snapshot only narrows. The Station is never an
  audit actor: existing services write their normal rows with the User, plus one companion
  `kiosk.online_command_executed` row carrying station/session/version/lease identity. Capability off
  answers the typed `feature_disabled` 404, missing authority 403, `inventory.kiosk` off refuses the session uniformly. Deployment
  quarantine revokes every lease; leases and revocations are omitted from tenant archives.
- **Handover replay is ordered, token-fenced coordination over the existing workflows (phase 9c).**
  `hardware_requests.ReplayCommand` stores only canonical SHA-256 identity, Station/session/human lease,
  aggregate sequence/predecessor, claim state, catalogued failure and stable domain/evidence references.
  It never stores payload/response JSON, raw QR or borrower PII. Prepare and execute require the same
  signed Station cookie, exact Origin/Referer and `X-Station-CSRF`, plus `X-Kiosk-Operator-Lease`.
  Replay reloads the lease's real User without requiring their normal browser login to remain live;
  current account, membership/organization RBAC, Station version/revocation and operation capabilities
  are checked before claim and again before the domain effect. Module/feature off is a 404
  (`module_disabled` / `feature_disabled`).
  Prepare establishes one immutable evidence identity and presigns staging only. Execute commits a
  short claim plus `kiosk.replay_claimed` audit before S3, then commits workflow effects, stable results and `kiosk.replay_succeeded`
  together in one outer transaction. Nested workflows reuse finalized evidence from database state,
  so their domain locks never span completed-evidence S3 cleanup. Stale claims are reclaimed after
  five minutes with a new token; an old executor cannot release or complete a newer claim.
  Duplicate success has no second physical effect; changed canonical identity conflicts. Expected
  domain refusals become terminal typed failures with `kiosk.replay_failed`; storage/unknown faults
  stay retryable. Failed evidence stays immutable and readable under existing evidence permissions
  and retention. Maximum command age (eight hours) cannot exceed coordination retention (seven days),
  and server timestamp validation prevents cleanup from reopening old ownership keys. Daily bounded
  cleanup expires prepared/stale-claimed work and deletes retained terminal leaves, preserving any
  predecessor still referenced by a descendant. Whole-tenant purge removes all replay links first.
  Coordination and its actor edge never travel in portable tenant exports. Direct return may resolve
  the loan from its succeeded predecessor chain; per-item resolutions keep the existing staff contract.
  Browser queue and recovery UI are separate slices.
- **Registering for an event does NOT require a `PresenceSession`; check-in does.**
  `require_active_member` (identity + membership + waiver) was split out of
  `require_active_member_presence`, and **only** `PublicEventRegistrationView` switched wholesale. The
  hardware and facility invocations — self-checkout ×3, direct handout, public booking, and the two
  machine-service surfaces — still require a session, because "is this member here right now" is the
  whole question (the two machine-service surfaces only while `membership` is installed: without it
  they take the identity-only guard, `machines/views_public_service.require_public_machine_requester`).
  "Check-in does" means the staff-scanned event QR check-in is the presence evidence, not that it
  looks up a `PresenceSession`. Request submission also keeps that guard while `membership` is enabled; with
  `membership` off it uses the separate identity-only guard because a request is only a proposal and
  staff acceptance is the control. There is no waiver check on that branch because waiver acceptance
  can only be recorded on a membership row. Signing up for an event is planning to attend; presence is
  proven later by the staff-scanned QR, which is stronger evidence than a self-declared session.
- **`events.member_history.registrations_for_space` is the ONE answer to "which registrations does
  this member hold in this space"**, shared by the profile counts, the profile's recent-attended list,
  member activity and the QR lookup. It filters on **durable provenance**
  (`EventRegistration.registered_via_makerspace`, `SET_NULL`), **not** current collaboration: accepted
  collaboration authorizes *discovery and creation*, provenance records *where participation
  happened*, so an administrator editing a collaborator list cannot retroactively delete a member's
  history or break a QR someone already holds. A **NULL provenance falls back to the host**, so the
  read fails OPEN to pre-provenance behaviour and the backfill is tidiness rather than load-bearing.
  History still stops at the **host's** archival or withdrawn `events` module.
- **Presentation and PAYMENT are gated differently, and conflating them loses money.**
  `payments.member_scope.member_payment_queryset` widens the three member payment surfaces (history,
  web checkout, native intent) to an `EVENT_REGISTRATION` charge raised by another host when the
  member's own registration names this space as provenance — otherwise a visitor's charge exists and
  is undiscoverable, since the host 403s them and their own space filters it out. It is gated by
  **neither** the host's module **nor** archival: a module toggle must never hide a receipt or block a
  pending charge, and the separability contract keeps historical payment subjects usable when
  tombstoned.
- **Cancelling an event (or its series) cancels its PENDING registration charges** (2026-10-09):
  `services_lifecycle.cancel` schedules `cancel_for_registration` after commit for every pending
  one, so provider-session expiry never runs under the event lock. Settled charges stay — a refund is
  a staff decision. **Known open hole (owner decision):** re-registering after a cancellation revives
  the same row and pk, so the terminal CANCELED charge is found again and `payment_one_per_subject`
  forbids a fresh one — a paid event becomes free for that member.
- **PAYMENT ROUTING LIVES ON `Payment.via_makerspace`, NOT ON THE REGISTRATION'S PROVENANCE.**
  One column cannot serve both: `module_purge_collectors.events_delete` must clear
  `registered_via_makerspace` (destroying activity history is what a purge is *for*), and keying
  payment visibility on that same column meant a collaborator's purge made a host-raised charge
  invisible in the member's area while the host still 403s them — a receipt gone and a **pending
  charge unpayable**. The routing therefore sits on the money record, which no purge touches:
  stamped at creation by `service_payments._get_or_create` as
  `registered_via_makerspace or event.makerspace`, read directly by `member_scope`'s second arm, and
  **never cleared by any collector**. The `subject_type=EVENT_REGISTRATION` clause stays on that arm
  so it can never widen to "every payment this user has anywhere". Two traps this hit: the backfill
  (`payments/0011`) stamps **only where the registration's member matches the payment's member** —
  `Payment.clean()` does not validate that, and the old subquery did, so stamping blindly would newly
  expose one member's charge through another space; and a payment whose registration was already
  deleted by an earlier purge is **unrecoverable and reported**, not silently skipped. The immutability
  trigger permits the backfill because it raises only when `status` or `amount` change.
- **A DELAYED charge needs routing preserved BEFORE the purge, which `Payment` cannot do.** A
  waitlisted registration has no `Payment` at all — one is raised only when `_promote()` lifts it to
  REGISTERED — so if the collaborator purges `events` in between, provenance is already NULL and the
  charge falls back to the **host**, where the visiting member holds no membership: refused there,
  filtered out at home, payable from neither. `EventRegistration.payment_via_makerspace` is the second
  durable copy, written beside `registered_via_makerspace` at registration and **deliberately not
  cleared** by `events_delete`; `_get_or_create` reads it first. Keeping it resurrects nothing —
  member history, the maker profile and the QR lookup all read `registered_via_makerspace`, never
  this column. **Both columns are scoped to the COLLABORATOR's purge, not the host's** — and what
  the HOST's purge does has since CHANGED, so the text that stood here is corrected rather than
  preserved. It read that a host purging `events` destroyed every host-owned event charge
  (visitors' included) through the plan's `payment_subjects=("event_registration",)`, deleting
  payments before their subject so none survived as a dangling generic reference, and it recorded
  that as an **open question**. That question is now **settled the other way, and the mechanism it
  described no longer exists**: `ModulePurgePlan` has no `payment_subjects` field at all (removed
  2026-08-11 — see "NO MODULE PURGE DELETES A `Payment`" under the per-module purge invariant),
  `module_purge_plans.py` carries a comment saying so deliberately, and
  `tests/payments/test_payment_survives_module_purge.py` asserts
  `not hasattr(ModulePurgePlan, "payment_subjects")` for every plan. **A host purge therefore leaves
  a visiting member's receipt readable and their pending charge payable.** The dangling generic
  subject the old design refused to accept is exactly what `Payment.subject_label`'s creation-time
  snapshot and the relaxed `Payment.clean()` were built to tolerate. This contradiction survived in
  this file because the two programs were written weeks apart and neither re-read the other —
  **verify against `module_purge_plans.py` before relying on any account of purge-versus-payment.**
- **`create_for_registered_registration` SWALLOWS EVERY EXCEPTION**, so a signature mismatch against
  `payments.services.create_payment` does not raise — it silently stops creating charges while
  registration still returns 201. Any test covering event charging must drive the real path; one that
  fabricates a `Payment` row proves nothing about the wiring. `create_payment`'s `via_makerspace`
  keyword defaults to `None`, so bookings/membership/machine-service call sites are unaffected (their
  charges are owned by the member's own space, which arm 1 already covers).
- **The collaborative registration route shares the CREATE budget and splits the RETRY budget.**
  `_collaborative_events()` deliberately includes the member's own space's events, so the same event
  is reachable through both `MemberCollaborativeEventRegistrationView` and
  `PublicEventRegistrationView`; throttling only one is a bypass. Both therefore use
  `ClientTierRateThrottle` + scope `event_register` — **not** `MemberPrincipalRateThrottle`, whose
  `member:<pk>` ident is a *different* DRF cache key and would hand out the limit twice, closing half
  the bypass. But DRF checks throttles in `initial()`, before `post()`, so a blanket throttle 429s the
  `DuplicateRegistration` retry that is a member's **only** way to repair a registration holding no
  waiver acceptance — and since the bucket is shared, the public route could exhaust it and strand
  them at the door. `check_throttles` therefore reassigns `self.throttle_scope` to
  `event_registration_retry` when a registration already exists (`self.kwargs` is set by `dispatch()`
  before `initial()`). Retries stay bounded; they are never blocked by the create budget.
- **`checkin_token` is surfaced only while the registration is REGISTERED AND the event is still
  checkable.** `services.cancel()` changes only `Event.status` and leaves registrations REGISTERED, so
  gating on the registration alone hands out an admission code nothing can ever confirm. The QR route
  and `member_activity_service` must agree, or a token is advertised whose route refuses it.
- **Resolve answers unknown, malformed and wrong-event tokens identically.** Distinguishing them makes
  it an oracle for "this code is real but belongs elsewhere". **UUID4 entropy** is what makes
  enumeration infeasible; authorization + event scoping + the uniform 404 stop a stolen token crossing
  tenants; the staff-keyed throttle only bounds abuse. Resolve is **read-only** and confirm reuses the
  existing pk-authorized `mark-attended`, so a scanned token never mutates anything.
- **A route kwarg feeding `MODEL_LOOKUPS` MUST be named `pk`** — `origin_scope_routes` reads
  `kwargs['pk']` and marks the request invalid when absent, so `<int:event_id>` is **denied on every
  tenant custom domain despite being registered**.
- **The collaboration API has TWO tenant scopes and needs four DISTINCT route names**, because
  `origin_scope_routes` is keyed by route name, not HTTP method: host invite/list → `events.Event`,
  host remove → `EventCollaborator.event__makerspace_id`, collaborator inbox → its `makerspace_id`
  kwarg, accept/decline → `EventCollaborator.makerspace_id`. Registering accept against the host would
  **403 it from the collaborator's own domain**, which is the entire feature.
- **Legacy Events paths use `event → makerspace(s)`**, matching shipped `publish()`,
  `update_event()` and image attach. `require_module_locked` goes **after** `_locked_event` in
  `register()` (before would deadlock against `publish`), two makerspaces lock in **sorted pk order**,
  and `remove_collaborator` reads the event id **unlocked** first — a `select_for_update()
  .select_related("event")` locks both rows in the wrong order. Programme paths require the
  source/global/tenant/account-first contract above. These legacy callers still need the
  coordinated conversion in GF1 items 2–4; this historical rule is not permission to mix
  incompatible orders or to claim conversion complete.
- **The host waiver lives on the `EventRegistration`, not a membership** (a visitor membership would
  corrupt the host's member reporting, roster, quota and dues — `reports_members` counts every row).
  Three fields under an all-or-none check constraint, `PROTECT`, with acceptance an **explicit API
  field** — inferring it from a submitted id lets any caller manufacture evidence about a real person.
  Re-read under the host lock so a superseded version is refused. Stamping is one helper shared by the
  create and idempotent-retry paths. Audited with id + version, **never the body**: the purge clears
  the columns, so the append-only log is the surviving evidence, and the body would be undeletable
  member data. A registration with **no** acceptance yields no QR — but **not** gated on the *current*
  version, or revising a waiver strands a legitimate member at the door.
- **Waiver evidence lives in TWO places, and reading one reports a falsehood about a real person.**
  A visitor's acceptance is stamped on the `EventRegistration`; a **host member's lives on their
  `MakerspaceMembership`**, because the registration path deliberately does not re-record an agreement
  the member already gave their own space. The check-in resolve payload shipped as
  `bool(registration.host_waiver_id)`, which is therefore **structurally false for every host member**
  — the scanner told correctly-accepted members to "take one at the desk", and said the same when the
  host had configured no waiver at all. `views_checkin.host_waiver_state()` is the one answer:
  `not_required` when the host has no active waiver, `on_file` when either location holds an
  acceptance, `missing` otherwise. Not compared against the *current* version, matching the QR gate.
  **"Not a visitor" is NOT "not required"** — `views_admin`'s staff registration only checks that a
  membership exists, never `require_active_member`, so a host member genuinely can hold a registration
  with an active waiver and no acceptance anywhere. That contract had **no test at all** before
  (nothing ever asserted on the field), which is how it shipped wrong.
- **`confirmable` mirrors `mark_attended`'s own precondition** (`status == REGISTERED` **and**
  `event.status in CHECKABLE_EVENT_STATUSES`) rather than inventing a second rule. Resolve accepts
  waitlisted/cancelled/attended rows and previously omitted event status, so a registered row on a
  **cancelled event** rendered a Confirm button whose request could only ever 409. Everything on this
  screen stays reported-never-enforced: it is the button that is withheld, never the door.
- **That `PROTECT` FK breaks BOTH purges if unhandled**: `membership_delete` must clear the
  registration's three fields alongside the membership's, and `lifecycle.purge` must clear them for
  registrations hosted **elsewhere** before its explicit
  `EventRegistration.objects.filter(event__makerspace=makerspace).delete()` (placed after the
  `ProcessedStripeEvent` delete, since Payment must precede its generic subject). Verified: removing
  either clearing step raises `ProtectedError`.
- **The member QR route lives in its own separable `events/urls_member.py`.** Declared alongside the
  rest of the `member/` surface it kept resolving, and stayed in the OpenAPI schema, on a deployment
  that ships no events app — caught by the tombstone suite.
- **Purging `events` at a collaborator must clear `registered_via_makerspace` on registrations hosted
  elsewhere**, or reinstalling resurrects supposedly purged activity and profile history.
- **`MemberProfile.show_attended_events` is consent, not configurability.** `is_visible` publishes the
  fields the member typed into the profile form; attendance is neither typed nor on that form. The
  `activity` payload is now a typed nested serializer that **omits** absent keys — a zero says
  "attended nothing", an absent key says "this space does not run events".

### Paid ticketing v2 and venue fees (release 2 L6; #69, #71, #94, #128 C-20, #169)

- **An order is money and seats, never admission.** One buyer, several lines, one `Payment` (subject
  `event_order`). Each seat becomes ONE registration for ONE attendee account, through the ordinary
  `register()` service inside `orders_context.filling_seat` (audience, forms, waivers, duplicates,
  credentials, calendar and notices all apply); that registration carries no charge of its own.
  **Nobody is registered without an account (#71):** a seat for someone else stays an unclaimed seat
  until that person signs in with the verified address it names and presents the single-use claim
  token (stored only as a SHA-256 digest). The buyer may fill in or change an unclaimed seat's email
  (any older link stops working) and chase once a day; unclaimed seats stay visible to buyer and
  organiser.
- **Orders run only on open, no-approval events** (`members` or `accounts` audience). Approval and
  invitation events keep the single-registration flow, whose charge is raised on approval.
- **Capacity math stays in `events/capacity.py`.** `held_seats` adds the unclaimed seats of PAID
  orders and the seats of PENDING orders under a live checkout hold (a series pass holds one seat per
  covered occurrence) to every spots-left computation; the seat being claimed is excluded. Holds last
  30 minutes (`HOLD_MINUTES`, the shortest hosted checkout session); the beat sweep
  (`reminders_payments.sweep_order_checkouts_task`) expires them, voids the pending charge and tells
  the buyer. With `events.seat_holds` off a paid order that finds no room becomes `unfulfilled` and a
  staff-approved refund case opens for the whole amount: capacity is never oversold.
- **A paid place is never silently empty (decision 2265).** A registration needs no phone number; only the
  organiser's own form may ask for one. What would leave the buyer's own place empty is refused before any money
  moves (`orders_attendees.require_seatable`). A place that is sold is always filled: a later change of approval,
  audience, listing, capacity or quota does not apply to it (`orders_context.filling`). Anything else that stops it
  is kept on the seat (`EventOrderSeat.seating_problem`), read by the buyer in My orders and by the desk in the
  event's orders, audited once per change, and tried again every 15 minutes by the order sweep (`orders_seating`).
- **Preview = charge.** The order quote (`orders_quote.build_quote`) is rebuilt under the promo and
  access-code row locks and checked against the digest the buyer was shown (409 `price_changed`).
  Order: access codes unlock hidden types; tier chains open the next tier only on sell-out or sales
  end; quantity rules (`min_quantity`, `per_order_limit`, the event's `max_tickets_per_order`);
  pay-what-you-want at or above its minimum; the member's ONE best automatic discount (L15), then the
  promo on top (fixed-price tickets only; per ticket = one use per discounted ticket, per order = one
  use); add-ons at their price; the booking fee (fixed + basis points of the discounted ticket total)
  last. The quote and `total` are frozen on the order (model + trigger); `EventOrderLine.unit_amount`
  is the frozen per-ticket price, read through `orders_pricing.paid_ticket_price` (the L24 contract).
- **Every refund goes through a staff-approved refund case (#59, #94).** Event cancelled: each paid
  order is owed its full balance (decision 60). One seat cancelled: that seat's share of its line under
  the event's policy (its override, else the space's), less the policy fee; the booking fee is kept.
  A series-pass occurrence cancelled: the pass type's `occurrence_refund_amount`. A cheaper ticket
  type: the difference. Each becomes an append-only `EventOrderDue` and a share on the order's case
  (`payments.services_refund_partial.add_due_share`: grows the active case, else opens one). Nothing
  here creates a `Refund`.
- **The refund override may only become more generous after the first sale** (any paid registration
  charge or paid order): equal or shorter windows, an equal or higher percentage, an equal or lower fee
  (409 `policy_less_generous`), and it cannot be removed. It is read through the one hook in
  `payments/refund_policy.area_policy`; the buyer sees the terms and the organiser's text first.
- **Add-ons never touch hardware inventory.** Their stock is event-local (sold = paid lines + lines
  under a live hold).
- **Transfers move a registration, not money.** Accept needs the recipient's verified email and token;
  the registration's contact fields and blind index are rewritten, the check-in credential rotated
  (v2 credential or legacy token), the old ID card revoked and re-issued, live certificates revoked.
- **Desk collection is a ledger settlement.** `services_checkin.collect_at_desk` calls
  `reconcile_payments` (ManualSettlement receipt, maker-checker honoured) or opens the live checkout;
  account charges never get an L5 bearer pay link -- the guest pay link is their own checkout or
  payments page.
- **Venue fees are one charge per event, to a person's account.** The outside organiser (a member or an
  organisation's contact) pays `pricing.quote("events", event, params={"venue_fee": row})`: the row's
  Free/Custom amount (flat or per hour), else the room's price override, else the space rate card
  (`venue_fee`, `venue_fee_per_hour`). Charged once on publish or by "Charge now"; then frozen. A 0 quote
  raises nothing. Refunds and waivers are staff decisions only. An event linked to a booking has no
  venue fee: the booking owns the room charge (see **Event–booking links** below).
- **Confirmation emails carry calendar invites (#169).** Registration (and booking) confirmations attach
  an `.ics` (METHOD:PUBLISH, UID `event-<uid>-r<registration>@spaceworks` / `booking-<token>@spaceworks`,
  SEQUENCE = the sources' calendar sequences), cancellations METHOD:CANCEL, an event change re-sends
  `registration_updated`; plus Google/Outlook links. Built at send time from public fields only -- the
  private join link never goes into an invite or a link. The ticket PDF is a typed email-only attachment
  (`events.ticket`, `id_cards_tickets.render_ticket`) when `events.ticket_designs` is on.
- **`orders:read`** is a signed server read (tenant-bound, `events.api_read` + `events.orders`),
  keyset-paginated, with totals, lines and seat counts and never buyer or attendee contacts.

### Event–booking links, linked facts and linked reports (decision 216, 2026-11-09)

- **Events and Bookings own their charges independently.** The event keeps its registration/order
  charges; a linked booking keeps its room charge. Free/paid event × free/paid room are all valid,
  and there is at most ONE room charge. Linking (`events/booking_decision_service.create_decision`)
  writes an `EventBookingDecision` (`billing_owner="booking"`, DB-checked) only for a draft/published
  event and a pending/confirmed booking of an active non-machine room; it refuses while an event
  venue fee is configured (409 `venue_fee_unresolved`) or the event has any venue-fee payment or
  history (`venue_debt_history_requires_review`). Once linked, `venue_fees.configure` and `charge`
  refuse (`venue_owned_by_booking`), so neither linking nor publishing collects a second venue fee.
  The decision is immutable (`save` on an existing row and `delete` raise; `revision=1` checked).
- **Replacement is a new booking, never an edit** (`bookings/services_replacement.replace_booking`,
  `events/booking_decision_replacement.py`). Only a rejected or cancelled booking is replaceable, at
  most once (`Booking.replaces` is one-to-one, set only on insert -- `save` restores it), and the
  replacement goes through ordinary `create_booking` admission with a staff price confirmation. The
  original's status, frozen price, `Payment`, receipts and audit are untouched; the decision keeps
  naming the original and the current reservation is the chain's tail (bounded walk). Event
  authority and `manage_reservations` on the current and the replacement room are checked
  independently; a booking that is itself a replacement cannot be newly linked.
- **Related facts are side-by-side, read-only** (`operations/related_facts*.py`, `admin-related-
  facts-event|booking`). Registration, attendance, booking arrival, presence and machine sessions
  are independent facts, each read from one source, labelled with its model, gated by that source's
  own module and authority and OMITTED (never empty) when hidden; nothing derives one from another
  or writes. Presence gives counts only (`MANAGE_MEMBERS`), and a named person's own presence reads
  `withheld` whenever the display privacy rules (names off, honoured opt-out) would hide them.
  Machine sessions need `machines.sessions`, `MANAGE_MACHINES` and per-type role reach.
- **Event linked finance** (`payments/event_linked_finance*.py`) is read-only, records nothing and
  builds each section from its own owner and authority (registration charges, venue fee, the
  Booking-owned room charge, reimbursements, payouts, budget), omitting hidden ones. Amounts are
  grouped per currency and never summed across currencies; the room charge is labelled
  Booking-owned and counted once, never folded into the event's registration or budget totals.
  **Payee money is session-only (decision 219d):** the `reimbursements` and `payouts` sections are
  omitted, and every reimbursement route (`event_reimbursements/http.check_read`,
  `transactions.authorize`) refuses `full_session_required`, for any bearer -- `api_client` OR
  `person_credential` (PAT / OAuth app connection); an account session still sees both.
- **Loan-context reports** (`operations/reports_loan_context*.py`, `reports_loan_timeline.py`,
  `loan_context_report_common.py`) count each canonical request ONCE, in exactly one mutually
  exclusive context (event-and-booking is its own bucket), with quantities summed per request so no
  join multiplies them; never-issued requests are excluded. The timeline reads only workflow-written
  history (request timestamps, `ReturnEvent`, the `request.rejected` audit row). Per-activity
  consumables (`reports_consumable_context.py`) read inventory-owned use receipts, each attributed
  through its single source; nothing reserves, consumes or adjusts stock.
- **Linked mutations are session-only.** A bearer (`api_client` or `person_credential`) is refused
  on shop move-pickup, the loan repair handoff POST and event/booking loan-context PUT/DELETE (their
  reads stay token-readable); the booking-link view is JWT-session-only for reads and writes.
- **An event's hall uses the Bookings calendar** (`bookings/staff_availability.py`,
  `admin-space-booking-availability`). The staff picker beside the booking form (create-then-link
  and replacement, prefilled with the event's window) is read-only and computes nothing new: opening
  hours from `published_open_intervals`, busy time from `confirmed_occupancy` + `occupied_window`
  (the reads the public availability view shares), the verdict from `enforce_booking_rules` and
  `confirmed_overlap`; submit still goes through ordinary admission. A pending booking holds nothing
  (listed separately, as admission treats it); only confirmed ones block. A booking holding a room
  for an event -- the decision booking or any replacement descending from it -- is labelled by
  `events/booking_calendar_labels.py` with the event's title only for a viewer with event `VIEW`;
  anyone else sees `reserved`. Bookings reaches it only through `bookings/event_labels.py`, which
  answers nothing while the events app is tombstoned or the space's `events` module is off.
- **Workshop machines are separate links, never a second room decision (P2-1).** An event may also
  hold any number (at most 50) of `EventMachineBookingLink` rows (`events/machine_booking_links.py`,
  `admin-event-workshop-machines`), each naming one pending/confirmed booking of ONE machine's time
  (`BookableSpace.machine`). A link records no money: the machine booking keeps the Booking-owned
  charge its own admission priced, the single room charge and venue-fee rules above are untouched,
  and a room booking can never be a machine link (or the reverse). Linking checks event authority
  (`authorized_event` + the `machines` module), `manage_reservations` on the booking and
  `machines.access.can_manage_machine` on its machine (per-type reach) independently; it re-runs the
  booker's certification (override only for type authority, audited) and the repair gate, while a
  lockout stays a warning (`admission_readiness`). Rows are immutable, a purged booking leaves the link
  naming nothing, replacement mirrors the room rules (`.../workshop-machines/<id>/replacement`), and
  `booking_calendar_labels` labels the chain for event viewers. A viewer lacking booking or machine
  authority sees only a `withheld` count.
- **Event drift and cancellation are flagged, never applied.** The booking-link GET reports
  `coverage` (`not_covered` once the event's start/end leave the current reservation's window) and
  `event_status`; the panel points staff at the booking in Bookings to reschedule (or replace it once
  rejected/cancelled). A cancelled event never cancels its booking or debt.
- **Linked changes are told, never applied** (P1-1/P2-4). An event time change or cancellation
  (`events/linked_change_notices.py`, called from `update_event` and `cancel`, series cancels too)
  sends `bookings.linked_event_changed` to the current reservation's booker and booking staff
  (copy never names the event) and `hardware_requests.linked_event_changed` to each open
  `EventLoanContext` borrower ("due date unchanged"); registrants keep the existing
  `registration_updated`/`cancelled` notices, none added. A move, cancellation or rejection of a
  linked booking (Bookings' seam `bookings/event_link_notices.py`, silent while Events is off or
  tombstoned) sends `events.linked_booking_changed` to event staff and `publish_schedule`
  delegates, never naming the booker. A room outage over bookings sends `bookings.room_outage`
  (`maintenance/repairs/room_outage_notices.py`): one envelope per account booker, one count-only
  staff summary; guests keep the direct email. All go through the outbox with a live source
  check and one intent per revision (event `version`, booking `calendar_sequence`, outage id).
- **Venue conflicts are flagged, never applied** (`events/venue_conflicts.py`). The booking-link GET
  and each workshop-machine row carry `conflicts` read from `bookings.busy_overlay` over the event's
  (room) or the booking's (machine) live window: `room_out_of_service`/`machine_under_repair` (block),
  `room_outage_warning` and `space_closed` (warning -- staff events may run after hours). Each layer
  vanishes with its switch (`room_outages_apply`, `machine_repairs_apply`, recorded hours); window and
  reason only for `manage_reservations` on the room or `set_service_state`. Linking a booking to an
  event re-runs the block-outage admission seam over the EVENT's window (409 `room_out_of_service`);
  a warn outage still links. A new outage over a linked booking tells the event's staff and
  `publish_schedule` delegates once per outage and event (`events/linked_outage_notices.py`, reusing
  the `events.linked_booking_changed` catalog event, re-checked live). The outage dialog previews
  impact first (`admin-room-outage-impact`: count for all, booking rows with `manage_bookings`, event
  titles only through `bookings.event_labels`). The equipment desk's `equipment_warnings` read stored
  counters and asset statuses only (under repair, reserved units off the shelf, awaiting-review
  shortfall by the acceptance check); nothing reserves, cancels or moves.
- **Eligibility copy is client presentation only.** `frontend/src/lib/eligibilityCopy.ts` maps the
  server's member-eligibility and delegated-authority refusal codes to "what is wrong + what to do";
  unknown codes return null so each surface keeps its fallback. Server behaviour is unchanged --
  never move a decision into this helper.

### Event sponsor management

Staff with authority for the event can create, edit, deactivate and delete its sponsor records in Event
Settings. Sponsor and track lookups stay inside the event and its makerspace. Writes recheck live event
authority inside the programme transaction and use an expected version, an idempotent command receipt
and an audit entry. Deleting a sponsor with a protected programme reference or a linked finance sponsor
returns HTTP 409 `sponsor_in_use`. Deactivate the sponsor to preserve those references.

### Donations, sponsors and calendar sync (release 2 L18; #94, #96, #128 C-14)

- **A gift is a charge on the core ledger, never a second ledger.** Each `Donation` (one-off or one
  pledge period) raises ONE `Payment` (subject `donation`, `ACCOUNTLESS_SUBJECT_TYPES` lets a
  guest's gift have no account, `UNTAXED_SUBJECT_TYPES` freezes no tax on it) and a sponsor's agreed
  payment one `sponsorship` Payment. Both are the `donations` finance domain; income reaches the
  ledger and reports through the charge's settlement only (no `record_receipt` on top). Settlement
  marks the gift received through the one seam `payments/admission_settlement.py`.
- **Money never moves back without staff (#59).** A gift or sponsor payment is returned only through
  a `RefundCase` in area `donations` (staff open it; the queue decides it); the direct staff refund
  routes refuse both subjects with `refund_via_case_only`. Online payment is optional on top
  (`payments.donations`); a provider failure never loses the recorded gift.
- **Anyone may give, but nobody in someone else's name.** A guest proves the email with the #80
  contact code; their contact details live only in the gift's scoped-PII columns and their status
  or pledge link is a Django-signed value binding the row's random secret (FRESH on a tenant move).
- **The 80G PAN is ALWAYS encrypted** (`encryption_required` in `encryption/registry_r2_l18.py`) on its
  own `DonorTaxDetail` row (a mandatory field needs the tenant key prepared outside any transaction on
  every save of its row, so it never sits on the gift or pledge), collected only with an 80G request, shown as its last four characters (masked entirely for a
  superadmin without a PII window), printed in full only on the receipt PDF for the giver and for
  staff who may read the space's PII, and never in an audit row, a frozen receipt snapshot or a
  report. The frozen 80G receipt is insert-once (model guard).
- **Pledges raise at most one charge per period** (unique `donation_one_per_pledge_period`), skip
  missed periods, and stop while `finance.recurring_donations` is off. No card is ever stored.
- **What repeats in a person's name ends with the account** (decision 2264, `accounts/repeating_ends.py`):
  deletion cancels pledges and switches off report schedules in its own transaction, whatever the switches say;
  the daily purge job catches up accounts deleted earlier and restored rows. A model with a repeating column must
  be listed there (`tests/accounts/test_repeating_ends.py`). A subscription held by a payment provider, which
  nothing uses today, would have to be cancelled after the commit, with a retry.
- **The sponsor wall is public fields only**: name, tier name, logo, website, blurb of sponsors shown
  on the wall, not archived and inside their window. Contacts, amounts, perks and charges never
  leave the staff console. Event-level sponsors stay `events.EventSponsor`; `SponsorEventLink` points
  at one (L18 never writes `events/contributions/*`).
- **Donations reports are finance-only and carry no person (RP-3).** `donations-campaign-progress`,
  `donations-pledges`, `donations-sponsor-perks` (`operations/report_definitions_donations.py`, builders in
  `payments/donations/reports*.py`) and the ledger area `finance-donations` need `view_finance`, run per
  space only (never deployment-wide or organization-combined), and sit behind their own switches
  (`finance.donations`, `finance.recurring_donations`, `finance.sponsors`, `finance.ledger`). Their builders
  read counts and money through `values_list`/`only`, so a donor's name, email or note, the
  `DonorTaxDetail` PAN/address, `access_secret`/`manage_secret` and a sponsor's `contact_*` are never
  loaded into a row; donor counts are distinct accounts plus one per guest gift.
- **Calendar feeds are bearer links with switches.** `bookings.calendar_feed` and
  `events.calendar_feed` gate the existing feeds (on by default, backfilled on); the shift feed
  (`calendar_feed_shifts.py`, reading L21a's shift models only) and the combined feed carry only the
  person's own approved shifts, bookings and registrations; `PersonalCalendarFeed` stores only a
  SHA-256 digest, rotation and revocation kill the old link, a lapsed account reads as an unknown
  token, and the token paths are redacted from request logs. The public events feed lists only
  `listed_q()` published events (unlisted, private, offline and draft never appear).
  In the member UI a private feed link is pinned to the session owner it was fetched for
  (`features/members/calendarFeeds/ownerScope.tsx`): an owner change remounts the subtree and a
  response landing after the change is dropped (`admitted()`), so one account's link never renders
  for another. This is cache privacy only; the API still authorizes every call.

### Applications, review stages, attendance, crew and check-in lists (release 2 L21a; #128 C-32..C-36, #173)

- **One admission engine.** `events.hackathons` OR `events.applications` opens
  `events/hackathons/admission_*` (form, review, offers, RSVP, waitlist). An applications-only event
  is forced to solo mode: no teams, finder or submissions. Neither switch is an authorization
  fallback, and an enabled config still refuses ordinary registration.
- **Paid places are charged AFTER confirming (C-34).** The offer and RSVP order is unchanged:
  `admission_bridge` -> `services_registration_admission.transition_locked("confirm")` ->
  `service_payments.create_for_registered_registration`. There is no pay-to-accept and no DB guard.
- **Review stages (C-33).** `AdmissionStage` (at most 20 per event) carries 1-20 reviews per
  application, at most ten criteria scored 1-5, a blind switch, guidance and a window. Judging rounds
  keep their floor of three: `assignment_planner.plan_assignments` defaults to `minimum_views=3`
  and only stages pass 1. Criteria, blind and the target FREEZE at the stage's first review
  (409 `stage_frozen`). An application's path is append-only `AdmissionStageEntry` rows; the newest
  `entered` row is the stage it stands in (no rows = the first stage).
- **A panel seat is the reviewer's only authority, and it widens nothing.** Panel members read only
  their own assignments in an OPEN stage (answers projected through `review_projection.reviewer_answers`,
  identity stripped when blind); a non-member reads 404. It grants no `event_authority` permission.
  Managing stages needs the full manager; panels, assignment and decisions need `review_applications`.
- **Seeded assignment is reproducible.** BALANCED reuses the judging planner; RANDOM orders each
  application's eligible reviewers by `sha256(seed:application:reviewer)`. The preview writes nothing;
  apply recomputes under the event lock and refuses (409 `plan_changed`) unless its fingerprint
  (stage, version, strategy, seed, pairs) matches; the seed and fingerprint are stored and audited.
- **`advance` and stale skips.** While stages are on, every staged decision records the stage its
  application stood in. At release a decision whose application moved (another stage, a new version,
  no longer undecided) is SKIPPED and audited (`event.application.decision_skipped`), never applied.
  Advance needs the stage's review coverage (or an audited override) and leaves state and registration
  untouched. The `stage_advanced` email is a per-event switch, off by default.
- **Application webhooks carry IDs only.** Status is the event name (`events.application_offered`,
  ..., `events.application_stage_advanced`); data is the event, application, registration and stage
  IDs. Answers, scores, notes and reviewer identities never ride it. `applications:read` returns
  counts per event, by status and stage, never applicants.
- **Reimbursements follow the unit rule and nobody acts on their own (decisions 2196, 2245).** Every staff read and
  command goes through `event_reimbursements/person_scope.narrow` (out-of-unit answers like missing). Both `command`
  boundaries (`event_reimbursements/transactions.py`, `payments/event_payouts/transactions.py`) and the payout export
  call `payments/event_payouts/authority.refuse_own` for every staff step (403 `self_decision`, superadmins and merged
  accounts included), and `allowed_actions` offers the payee none. Only filing (`OWN_STAFF_ACTIONS`) is open to the
  person. A new step names the person in `account_ids` and is listed in `tests/event_reimbursements/own_steps.py`.
- **A pause gives its time back** to started claims, open offers (`accept_by`, never past the event) and accepted
  awards without a claim (`GrantAward.claim_due_at`; the accepted snapshot is never rewritten).
- **Stage-aware reimbursement.** `ReimbursementProgramme.min_application_stage`: a request is allowed
  once the application stands (submitted, offered, waitlisted or confirmed) in that stage or later.
  Crew requests (`GrantRequest.kind="crew"`, from a crew place) need `events.crew_claims` and skip the
  participant rules; money out still goes through the L5 ledger via payouts.
- **Staff claims and refund-cancelled tickets (parity E-B6).** A staff claim is `GrantRequest.kind="staff"`
  (`events.staff_claims`): it binds to a LIVE registration (the beneficiary's, or the filer's own), is funded
  from the crew pool when there is one, and is refused with 409 `budget_exhausted` when the pool cannot cover
  it; the filer is only in the append-only audit row, never a column. A refund approved with
  `cancel_tickets` (`events.refund_cancels_tickets`) voids the order's seats BEFORE it cancels their
  registrations, so `orders_refunds.seat_cancelled` finds them void and opens no second share: the approved
  amount is the whole refund. It runs after the approval commits, outside the Payment lock; a failure is
  audited and never undoes the refund. `payments.test_mode` is derived from the PUBLIC key prefix only.
- **Attendance No never moves money (C-35, #59/#60).** Staff send "Are you still coming?" only by hand,
  and nobody is asked twice within 12 hours (429 when that leaves nobody); a sender limited to one unit reaches that
  unit only and does not block another unit's round (decision 2303). With "free the place on No" (off by default): a free place is cancelled
  through `cancel_registration` (which promotes the waitlist); a paid place is cancelled the same way,
  whose post-commit charge hook opens a refund DUE case under the policy (or none, if the policy owes
  nothing); a seat from a multi-ticket order is left to staff. A released place's reply is final.
- **Re-accept a declined registration (X42)** only from `rejected`, only through
  `registration_spots_left` under the event lock (409 when full), never for admission-backed rows; a
  paid one raises its charge again (payment-link path), exactly as a first approval.
- **Crew never counts (C-36).** A crew place is a registration with `is_crew=True`, written only by
  `contributions/crew_workflow`: excluded from `capacity.confirmed_occupancy` and every
  `confirmed_count` annotation, never charged (`create_for_registered_registration` returns early),
  never part of an order or a team. A person who already holds a participant registration keeps it.
  Crew membership grants NO event staff permission. Dietary needs are scoped PII and appear only as
  counts in the catering summary; the public crew section lists opted-in crew with a live public
  profile only (#25). The Pages `crew` section (event pages only, `makerspaces/public_page_crew.py`) is
  its own opt-in, so it skips the per-event `crew_public_section` switch but never the person's
  `show_publicly` choice or the live-profile check. Saved-details catering prefill is client-side and
  on request only: the vault is read when the member presses the button and only `dietary_needs` is
  copied into the form.
- **The crew chip reads one place.** `crew_reads.crew_labels(event, registration_ids)` is the only
  source for badges (`crew_role` field), credential badges (`{{crewRole}}`), the ticket's role line and
  the event card role (Mentor or Crew, set at issue); it is empty while `events.crew` is off.
- **Mentor Desk on any event (C-36, E2-f).** `events.mentoring` no longer requires hackathons. On an
  event that is not a team hackathon (`mentoring/policy.drop_in_allowed`: no enabled `HackathonConfig`
  while `events.hackathons` is on), a confirmed registrant raises a drop-in help request
  (`team=None`, `origin="attendee"`, audit `event.programme.help.raise_drop_in`) or books an office-hour
  slot for themself; only the asker reads or cancels it, mentors see a first name only and never claim
  their own. A hackathon keeps the team-only path unchanged; check-in rounds stay hackathon-only.
- **Application stages in the funnel (AN-c1).** `hackathons/admission_stage_funnel.stage_counts` adds
  one counts-only `application_stage` step per open or closed stage between responded and going: stage
  1 counts every submitted application, a later stage those with an entry at it or beyond.
- **Check-in lists never touch entry.** A list scan is its own append-only row; it never marks
  attendance, changes a registration or writes evidence. "After entry" admits `attended` only; an
  add-on list admits the BUYER of that add-on on a PAID order, once per unit bought. Archived lists
  are read-only. Online only (no offline sync in v1).
- **Event-role desks and the native event grant (#173).** `accounts/programme_route_catalog_l21a.NATIVE_DECISIONS`
  records a native decision per route. Since L21b the crew desk and the per-event review workspace are
  `native`: an `event` device grant reaches them for its own event. Only the cross-event "my application
  reviews" list stays `web_only`. Member grants still refuse delegated authority.

### Plan-included booking and machine hours (decision 221(d), 2026-11-10)

- **Usage is a ledger, never a counter.** `bookings.IncludedHoursUsage` holds insert-only `consume` rows
  (the included minutes one booking took from one `MembershipTerm`) and `reverse` rows pointing at the
  consume row they undo (rejection, or cancellation inside the refund policy). A restored booking takes
  a NEW consume row with the next `generation`, so one booking holds at most one live consumption.
  Remaining hours are always computed as the term's allowance minus the sum of the rows
  (`bookings/included_hours_ledger.py`); nothing else may keep a second tally.
- **The allowance lives on the plan** (`MembershipPlan.included_booking_hours` / `included_machine_hours`)
  and is read through the term's plan (`allowance_minutes`), so editing a plan changes the allowance of
  its live terms from then on; the ledger rows already written are never rewritten. Included minutes
  reduce the room or machine charge before it is recorded; the charge is still recorded first and the online rail added
  second, like every other charge seam.
- The ledger is tenant data: it is classified in `tenant_migration` (`catalog_p2_bookings.py`) and
  travels with the bookings; deleting a booking cascades its rows.

### Judging extras, hackathon money, staff lists and the gallery (release 2 L21b; X40, X50-X54, #128 C-37..C-39, #173)

- **Finalists come from a finalized round's live calculation.** Preview (top N, ties at the cutoff
  kept, or hand-picked) writes nothing; apply recomputes under the event lock and refuses
  (409 `plan_changed`) unless the fingerprint (rounds, versions, selection, projects) matches. Rows are
  append-only (`FinalistAdvance`, `JudgingFinalist`); the newest advance into a round is its list, and that
  round opens on the finalists alone. Disqualified and withdrawn projects never advance (they leave the
  calculation). A round that advanced finalists can never be finalized into results: results, awards and
  prizes come from the final round. Publishing is separate and once per advance (`FinalistAnnouncement`,
  revalidated at publish); the public block applies gallery consent like awards; finalist certificates
  follow the publication.
- **Round settings freeze at open** (`configuration.settings`): optional panel (`JudgingPanelSeat`), visibility
  (`assigned` or `all`, which lets a judge pull unassigned projects through Score next) and fresh eyes (a judge
  never meets a team they reviewed in an earlier round). The floor of three reviews stays (C-33). RANDOM is
  seeded and reproducible; Re-roll is a new seed.
- **Hackathon emails are per-event switches (C-37).** Results announcement and submission receipt are OFF for
  events created after L21b (no options row) and ON for every event that existed before (migration 0068 wrote
  their rows). "Send results email now" works once per announced result, even with the switch off.
- **Prize payouts are recorded, never paid (C-38).** Only RECORD_PAYMENT holders or the Event Manager
  (MANAGE_EVENTS) record them, only for awards of the announced result, at most one standing payout per award.
  Each payout writes one L5 ledger expense (domain `events`, category `prize`); a correction is an append-only
  reversal row that voids that expense. Postgres guards the rows append-only and same-event.
- **Entry fee and leader-pays team (X50, C-39, Q-E1).** One seam (`events/programme_charges.py`) raises both
  charges on the team leader (subjects `submission_fee`, `team_registration`) and closes them: a pending charge
  is voided, a paid one opens a full-amount refund DUE case for staff (#59). A project stays a draft (submit
  refuses `entry_fee_required` / `team_payment_required`) until paid or waived. The team charge is ONE fixed
  price, raised once after confirming (C-34: a team-together cohort confirmed, else roster lock); size changes
  never re-price it; a rejected/withdrawn/expired cohort or a disbanded team closes it. A disqualification
  voids a pending fee and opens a due case for a paid one only with "refund on disqualification". With charge
  tracking or the capability off, nothing is charged and nothing is held.
- **Staff lists never grant access (X40).** The five lists re-check the event permission on every read; a saved
  view (`operations.SavedView`, entities `event_*`) restores allow-listed filters only. The CSV export streams
  exactly the filtered rows in keyset chunks, neutralises formulas, refuses guest PII to a superadmin without a
  PII window and is audited (`event.export.csv`).
- **The gallery never reveals winners early (X54).** Search, sort and the winners filter run server-side over
  publishable entries; badges and "awards first" read only the currently announced result's public awards.
- **Native event grants (#173).** See "Sign-in, sessions and native grants".

### Submission stages, content rules and shortlist gates (release 2 r2-submit-content; #177-#180)

- **Every hackathon event has at least one submission stage; "Single submission" is today's behaviour.**
  Migration events/0073 turned each existing window into ONE stage (opens, deadline, grace, late policy copied, files
  and links both accepted) and recorded every existing snapshot and current pointer against it, so existing
  events behave exactly as before. An event that never wrote a plan gets that stage on its first write.
  The config's `submission_*` window and `late_policy` are a MIRROR of the plan (first opening, last deadline,
  grace, late policy); through the config they write through to a single stage and are refused with several
  (`submission_window_by_stage`).
- **Stage 1 opens at once (its `opens_at` is shown, never enforced, as the single window always was); later
  stages open at their `opens_at`.** Every stage closes at deadline + grace, or at the team's latest extension
  (S2, `StageExtension`, append-only) when later; its own late policy (S1) may accept flagged late work. A
  snapshot after the stage deadline is `late` even under an extension (`SnapshotStage.extension`). Once a
  shortlist is APPLIED to a stage, the stage takes no more submissions.
- **Drafts may be incomplete; a stage's rules bite at SUBMIT.** A draft edit is refused only for content the
  team's active stage takes no part of (`submission_files_disabled`, `submission_links_disabled`, a file family
  or size the stage refuses). Submit enforces the mode (files and links / files only / links only /
  presentation, which needs nothing), required link kinds, min/max files, max links (within the hard caps 100
  and 30), accepted families, per-file size, video hosts and required custom fields, each with a typed 400.
- **A snapshot freezes its stage.** The stage's rules, custom fields and answers are copied into the snapshot
  document (`project.stage`); editing or reordering a stage later never alters a snapshot and applies to the
  next submit or amendment. A stage with submissions, a shortlist, an extension or a round can be edited and
  moved but never removed (`stage_in_use`).
- **Each stage has its own current snapshot (`SubmissionStageEntry`).** Re-submitting a stage supersedes only
  that stage's previous snapshot (its scores are invalidated); other stages keep their judging. The project's
  `current_snapshot` is its furthest stage's. Withdrawal and an admission reopen clear every stage. Triage
  belongs to the stage entry (S5); the project's `triage` mirrors its furthest stage for older readers.
- **Gates.** A stage may require the previous one. A stage with `shortlist_after` opens the NEXT stage only to
  the teams in its PUBLISHED shortlist (`shortlist_pending` before, `not_shortlisted` 403 for the rest, who keep
  every earlier snapshot). The first stage is open only to eligible (accepted, confirmed) teams through the
  roster check, so with admission on the pipeline starts at L21a's application review.
- **Shortlists reuse the finalists engine (#179).** Top N from a FINALIZED round on that stage (ties at the
  cutoff all advance) or hand-picked from its eligible submissions; preview writes nothing, apply recomputes
  under the event lock with the fingerprint (`plan_changed`), publish happens once and needs the full event
  manager. A shortlist refuses while any of the stage's entries is untriaged (`triage_pending`). Results are
  emailed only with the event's `shortlist_email` switch (OFF by default, C-37); the publish dialog says how
  many teams will NOT be told (S11). Shortlist rows and announcements are append-only.
- **Judging follows the stage.** A round judges `submission_stage` (empty = the last stage, so every existing
  round judges what it did before); on a multi-stage event it refuses to open while the stage has untriaged
  entries. An award must point at the work of the stage its round judges (S17). Finalists advanced from a round
  on another stage carry over by team.
- **The gallery shows final-stage work only**, so a team eliminated at an earlier gate never appears there.
  Custom-field answers are read by staff (all), judges (`staff_and_judges` and `public`) and the gallery
  (`public` only); a public choice field of the final stage filters the gallery (S7).
- **Money.** The one entry fee is due from `entry_fee_stage` on (default the first stage; S17); earlier stages
  are free, and no stage ever has its own fee. The team fee still gates every stage. Travel grants read
  `required_submission` (none / any stage / stage N / final stage / shortlisted at N / finalist; G11), with
  `require_project_submission` kept as its yes/no mirror and frozen into each award.
- **Authority and audit.** The stage editor, shortlists, extensions and bulk triage need the hackathon manager
  (the authority that edits the submission window); participants read their stages in the project payload.
  Audited: `event.submission_stages.updated`, `event.submission_stage.shortlist_applied`, `..._published`,
  `..._extension_granted`, and stage ids on submit, amend and triage.
- **Reminders** (`stage_deadline_reminder`, 24 hours before a stage deadline, `stage_reminder_email`, OFF by
  default) ride the per-minute deadline sweep and the judging notice source; recipients are recomputed at
  delivery (teams that may enter the stage and have not submitted it). Stage deadlines appear on the public
  event page and in the event's and a registered member's calendar feeds.
- **Phase 2 (#180).** Judges' `team_feedback` (scoped PII, separate from private notes) reaches a team only
  from a round with `share_feedback` (off) once that round is finalized AND its stage shortlist or a result
  including it is published, never with a judge's name (S4). A shortlisted team that withdraws before the
  next stage opens may be replaced by staff only: the next rank of the shortlist's SOURCE ROUND (ties
  together) becomes a new, already-published shortlist that `amends` the old one (S12; a hand-picked list
  has no "next"). Judge reminders are per round (`judge_reminders`, off): open, midpoint, 24 hours before
  close (S15). After a stage closes, one more GitHub look records an informational
  `github_push_after_stage_deadline` flag, never a disqualification (S14). A stage with
  `public_after_publish` (off) lets the work of teams that PASSED it join the gallery once published;
  eliminated teams' work never does, and `stage_gallery.final_stage_entries` is the final-stage-only seam
  (people's choice, #181, reads it) (S18). Event analytics carry per-stage submitted / eligible /
  shortlisted / advanced counts (S16).

### Hackathon money beyond L21b (release 2 hack-money lane; #180, #181)

- **Nothing moves money on its own.** Prize payouts stay hand-recorded expenses; a split, a claim, a
  fulfilment, a forfeit and a recovery are records. No automated prize or reimbursement transfer (#34/#94),
  no deposit refund without staff approval (#59), no cash travel advance (#34), no per-member team fee
  (C-39), no charge before acceptance (C-34), and every new hackathon notice stays off by default (C-37).
- **Prize splits (G3).** With no shares the L21b rule stands: one standing payout per award, to the leader.
  With shares, each CONFIRMED share is paid by its own payout, at most once while a payout stands, and the
  standing payouts never exceed the prize amount. A split is fixed once a payout or an outcome exists.
- **Prize claims (G4, #181 G7) are scoped PII.** `HackathonPrizeClaim.details` and `.pan` are
  `encryption_required`, travel only as envelopes, never enter audit metadata, exports, reports or analytics,
  and are read back masked. Finance reveals them through one audited command per release (reason only,
  never the values). A paid share's routing details are cleared; a forfeited share's details and PAN are.
- **Prize tax is RECORD ONLY (#181).** `payments.EventMoneySettings` (Space Manager, never delegated, off by
  default; 30% above 10,000) PROPOSES tax deducted on a payout. Each payout stores gross (`amount`, the
  ledger expense), `tds_amount` and `net_amount`; staff deduct and file outside SpaceWorks. No certificates,
  no filing reports.
- **Non-cash and sponsor-paid prizes (G5/G8) are never expenses.** `kind` item/credit/perk and `funding`
  `sponsor_direct` are settled by an append-only `HackathonPrizeOutcome` (`fulfilled`, `sponsor_paid`);
  payouts refuse them. A sponsorship charge may name an event and `earmark=prize_pool` (DB-checked).
- **Forfeit and recovery (G4, G16).** A forfeit needs the claim window to have closed and has no ledger
  effect. A disqualification after a payout opens `recovery_opened` in the disqualifying transaction; it
  never charges the member. Only `recovery_repaid` writes a ledger receipt (category `prize_recovery`).
- **Payee templates (G13).** The deployment keeps the ceiling: the operator's per-host
  `EVENT_PAYOUT_TENANT_POLICIES`, else `EVENT_PAYOUT_TEMPLATE_CEILING` (unset = every supported pair). The
  Space Manager's selection only narrows it; an empty selection changes nothing.
- **Deposits (G10).** Subject `event_deposit` (per registration) is in every money touchpoint. Raised once
  at confirmation (the registration-charge seam; never on crew); closed like any programme charge when a
  place is cancelled or rejected or the event is cancelled. The settlement batch runs once, after the event,
  on staff approval: attendees (and submitters when required) get a `deposit_returned` DUE case, pending
  deposits of attendees are voided, no-shows keep the charge (`event.deposit.forfeited`).
- **Add-ons for confirmed places (G9).** `events.accepted_addons` lets a registered or attended member of an
  approval event order add-ons alone; no seat is sold, held or claimed, and seat orders stay refused there.
- **Crew budget and booked travel (G12, G14).** One optional crew pool per programme; crew awards reserve
  from it when it exists. Organiser-booked travel closes the award as `direct_booking` with a ledger expense
  in the same transaction; cancelling voids it. A cash advance is not offered.

### People's choice (release 2 r2-peoples-choice; #181 S3)

- **It is an extra award and never touches judging (#6).** Nothing in `events/judging/peoples_choice*.py`
  reads or writes rounds, scores, judged results or `EventAward`. It sits behind `events.peoples_choice`
  (needs `events.project_gallery`, off by default) AND a per-event config row (no row = off, so new events
  start off). Off answers 404 and keeps every row.
- **One ballot per person per event, enforced by the database** (`ev_pc_one_vote_per_person`). A ballot may
  be changed until voting closes; it is never deleted by the voter. A staff void needs a reason (a
  `JudgingReason`), keeps the row and blocks a new vote by that person. The vote route has its own per-account
  throttle (`peoples_choice_vote`, 20/hour). Only a live, consented, eligible public gallery project can be
  chosen, and never one of the voter's own team (snapshot members or an active team membership).
- **Audience** (`members` default | `attendees`): any active signed-in member account, or only one whose
  registration for the event is ATTENDED (checked in). A staff-only account cannot vote (`require_member_account`).
- **No count before publication, anywhere but the staff count.** The public block and the member ballot
  carry no per-project number; gallery badges read only the published result. The staff ballot list shows
  who voted, never which project each person chose, and is ordered by the opaque handle, not by time. Audit
  rows for a ballot name the event only (`event.peoples_choice.ballot_cast`, target the event).
- **Publish once, after voting closes.** Publishing needs the window closed (`closes_at` passed), freezes the
  count into the append-only `PeoplesChoiceResult` + `PeoplesChoiceStanding` rows (Postgres history guard),
  ends voting for good and makes the settings and ballots final. Only projects still live in the gallery at
  publication are counted; ranking is competition ranking and every project tied at the top wins.
- **A prize it carries is paid like any prize (C-38).** `HackathonPrizePayout` names a judged award OR a
  winning standing, exactly one (`ev_payout_one_award`, and the scope trigger checks the standing's result,
  event and prize). Same recorders, ledger expense, reversal route and winner notice as L21b, and the same
  hack-money rules: the space's prize-tax proposal (gross, TDS, net; record only), a recovery opened on
  the payout when the winning project is later disqualified (the recovery row names the payout, with no
  award: `ev_prize_outcome_subject`, events/0080), and unpaid cash winners in the prize pool's owed total
  and the "Prizes owed" report (`judging/peoples_choice_money.py`).
- **The voting-open email is off by default (C-37)** and is sent only when staff switch the award on with it
  ticked; recipients (registrants, or checked-in attendees for an attendees-only award) are rechecked at send.

## Backup, restore and tenant migration (Phase 5A/5B and Lane D D1-D4/D6 built)

- **A restored `DataExportJob` download bearer is never usable.** The download route is anonymous,
  and quarantine's credential reset does not cover it. `apps/data_export/restore_hooks.py` clears
  bearers at classic `rehydrate_control_record` (both kinds). Tenant dumps never carry this model
  (`OMITTED_MODELS`).
- **A restored `backup.BackupArchive` download bearer is never usable.**
  `apps/backup/services_access.invalidate_download_tokens_after_restore` clears bearers at classic
  `rehydrate_control_record`. Tenant dumps omit the model (`OMITTED_MODELS`).
- **`TenantDumpCapture` download bearers are cleared pre-emptively** by
  `apps/tenant_migration/restore_hooks.py` at classic `rehydrate_control_record`. Today `publish_tenant_dump`'s token has no caller and no redeemer.
  **RULE:** a future `TenantDumpCapture` download route must keep these hooks, and any new model carrying
  a `download_token_*` bearer needs a sweep at every seam that copies its rows.

### Offsite destinations and the `backup` module (lane backup, 2026-10-09)

- **An offsite copy is `bytes_verified`, never "restorable".** `offsite_push` streams the primary
  ciphertext to each active `BackupDestination`, re-hashes it on the way, then streams the remote
  object back and compares size + SHA-256 with the artifact ledger (or the archive row when no ledger
  exists). HEAD/ETag are not proofs. A verified copy is bytes, not a restore drill, so no surface may
  describe a verified copy as restorable.
- **A destination outage never fails a backup.** The push runs after the build has released
  `deployment_operation_lock`, holds no row lock during I/O, touches no `BackupRun`/`BackupArchive`
  state, and backs a journal row off `5 min × 2^attempts` capped at 6 h.
- **Pushed:** every deployment archive and every run-produced tenant archive. **Not pushed:** ad hoc
  makerspace archives. Destinations are platform-held only (a tenant cannot register its own).
- **Verified copies are re-read every 30 days** (`offsite_reverify`). A digest mismatch returns the
  row to `pending` for a fresh upload and is audited `backup.offsite_copy_corrupted`. A transport or
  access failure (`s3_403`, `s3_AccessDenied`, cold storage) says nothing about the bytes: it records its
  code and is retried after 6 h, never abandoned. A corrupt copy whose primary archive is gone becomes
  `suspect`: it is read again every 6 h, returns to `bytes_verified` if its bytes are intact, never counts
  as the newest verified copy, and is pruned only when a newer verified one exists. This is byte
  integrity, not a restore drill.
- **Retention never removes the newest verified copy** per destination (and per tenant), whatever its
  age. Retiring a destination wipes its credentials and keeps the journal.
- **Primary archive retention is 7 daily + 4 weekly for nightly runs** (BK-09, `backup/retention.py`).
  Every run-produced archive expires after 7 days; the first one per scope/makerspace to complete in an
  ISO week is the weekly copy and expires after 4 weeks. On-demand archives keep the flat
  `PlatformBackupSettings.retention_days`. Expiry is stamped once at completion (both completion paths),
  so `purge_expired_archives` stays the only thing that deletes archive bytes.
- **The newest good archive of the platform and of each space is never purged, whatever its expiry**
  (decision 2202, `retention.superseded_archives`). It stays downloadable, restorable and rehydratable:
  every such check goes through `retention.is_usable`, never through `expires_at` alone. A restore point
  extracted from a whole-platform backup never replaces a real backup. A deleted space keeps none.
- **A failed or unstarted nightly backup alerts the operator** through the platform incident mail
  (`operation_failure_hooks`). One-space backups are their own incident (`space_backups`), closed only when
  no servable space's last backup is a failure, so one good space backup cannot silence the platform's alert.
- **Credentials** are Fernet under `API_CLIENT_ENC_KEY` via `makerspaces.secrets`, write-only in API and
  `/control/`, never in audit meta or logs. `fetch_offsite_archive` reads them from a mode-0600 file,
  never argv/env, and its output still goes through `import-backup.sh`'s signature preflight.
- **Rehydration is create-only.** A verified copy is fetched and checked locally, then written to the
  archive's own locator with `If-None-Match: *`; it never overwrites a present primary object.
- **There is no `backup` module key (retired in P1b, owner decision #111 Q2).** Space Managers no longer
  request, list or download archives: makerspace archives and downloads are superadmin-only. A manager
  reads a read-only "Last backup" line (`GET /admin/makerspace/<id>/backup-status`, `MANAGE_MAKERSPACE`)
  and keeps their own copy through data export. `backup/0032` strips the key from `enabled_modules`.
- **Never hand a `StreamingBody` to `put_object`.** `create_final_from_staging` did, so against a real
  store (botocore 1.43, MinIO) promotion raised `io.UnsupportedOperation` — outside its caught
  exception types — because botocore seeks the body for checksums and, over http, reads it to sign
  the payload. Every promotion test mocked the primitive, so nothing noticed. It now spools staging to a
  private temporary file and puts that; `tests/backup/test_storage_promotion_real_store.py` runs it
  against the harness MinIO.

### Per-space backup and restore (P1b B2, owner decisions #110d, #111 Q1-Q6/Q15/Q16, #113)

**A one-space archive is the lossless raw tenant slice, never the PORTABLE tenant-migration envelope.**
`BackupArchive(scope="makerspace", format="tenant_slice_v2")` (both membership tracks; a
`tenant_slice_v1` archive converts on read, see the U-D section below) carries `archive_payload._tenant_payload`:
every `SLICE_ROW_SPECS` dataset row exactly as stored (real primary keys, PII still sealed under the
space's own DEKs, which never leave the database), the captured object bytes and the manifest. The
PORTABLE format resets authority, drops secrets and regenerates identities for a cross-deployment move;
restoring through it could never give identical ids. The raw slice can, and needs no re-encryption: the
AAD (makerspace, table, pk, field) is unchanged. Tenant migration to another deployment stays the
PORTABLE/Lane D path.

- **Recipients (Q3).** A one-space archive is encrypted to the platform key AND this server's restore key
  (`TENANT_MIGRATION_AGE_RECIPIENT`); a deployment archive stays platform-key-only. Without the server
  key the archive is still built (platform only), its manifest says `server_restorable: false`, and the
  in-app restore refuses it (`archive_not_restorable`). The manifest also records `payload_format`,
  `trigger` and `deployment_id`; a restore refuses another deployment's archive (`other_deployment`).
- **Schedule (Q4).** `scheduled_space_backups_task` (beat 01:00-07:50 every 10 minutes) builds at most
  `spaces_per_tick()` archives per tick (2, or more where a copy must wait first) for servable spaces with no live nightly archive in the last 20 h,
  oldest-covered first, off the same `automatic_backups_enabled` switch as the whole-platform nightly. A
  failed nightly waits out the same 20 h; one that never started (`pending`: another backup held the lock) is
  picked up again by the next tick. Nightly per-space archives (`trigger="nightly"`) rotate 7 daily +
  4 weekly like the nightly run; "Back up now" keeps `retention_days`; a restore's safety backup is
  `trigger="safety"`.
- **A copy stops only what it needs (aud-security r3 R2).** Versioned buckets: nothing. Unversioned, host mode: a
  one-space archive closes ONE space through the source gate with the purpose `backup` (`backup/space_pause.py`),
  never `DeploymentRecoveryState`; reads and other spaces go on, writes get 423 with `purpose: "backup"`. The spaces
  of one nightly tick close together and wait once. Only a deployment archive quiesces the server, and its 503 names
  the backup with a `Retry-After`. The owner of such a gate is the archive's id; every closed `backup` gate found
  while the deployment operation lock is free belongs to a killed worker and is reopened by the 5-minute sweep.
- **What a restore replaces.** Every `restorable_labels()` row of the space (dataset labels minus the
  skipped apps `accounts`/`token_blacklist`/`audit`, minus `KEPT_LIVE`, minus `NOT_RESTORED`) is deleted
  and the archive's rows are inserted with their own primary keys, in ONE transaction, under
  `SET LOCAL app.allow_immutable_delete = 'on'` (foreign keys stay on and deferred; never the replica
  role). The Makerspace row is UPDATEd from the archive except `MAKERSPACE_KEEP_LIVE` (lifecycle,
  storage accounting, verified routing, the anonymous principal). A column added after the archive takes
  its declared default; one without a default refuses (`schema_incompatible`).
- **Insert guards that judge the current state honour the restore, and only the restore (decision 2202).**
  A guard such as "the rubric is frozen" would refuse the archived rows of any closed round, so no restore of
  that space could ever complete. `space_restore_guards.restoring_space` sets the transaction-local
  `app.space_restore_makerspace_id`; a guard skips its state check only for a row of exactly that space and
  keeps every scope and tenancy check. Nothing else may set it. Pointers a guard requires to be NULL at insert
  (`DEFERRED_POINTERS`) are inserted empty and set afterwards; a table whose guard reads another table that no
  foreign key links to it goes in after that table (`SEMANTIC_DEPENDENCIES` in `tenant_migration/dependency_order.py`,
  shared with the import). A new `BEFORE INSERT` guard on a restorable table
  must be decided in `tests/backup/restore_insert_guards.py`, or the walk test fails.
- **A kept payment and what it was for stay together (decision 2239).** `SUBJECT_RECORDS` (ticket orders, prize
  payouts, membership terms and their pauses, volunteer credits) stay live with the money. Every other payment that loses its subject
  is named in the preview (`space_restore_subjects`). A new link from a restorable table to a money table must be decided in
  `tests/backup/test_space_restore_subjects.py`. A shop variant whose stock is newer than the backup is unlinked, and
  shop sales since the backup come off the restored count again (`space_restore_stock`); neither refuses the restore.
- **What rolls back must agree with what stays** (`space_restore_stale`). A ticket whose kept order seat is void comes
  back cancelled, a promo code keeps its live uses, and an event or booking broadcast that was waiting or being sent
  comes back cancelled unless its live row still waits unchanged. A shop item whose stock link changed since the backup is
  named and its sales are left out. Each case is listed in the preview and the report; those lists are stored in plain
  text, so they never hold a sealed value.
- **Nobody gets the money and the thing back** (`space_restore_refunds`). A registration, day pass, booking, membership,
  application, uncollected loan, project or event that was ended live comes back ended, with the live end, when its
  charge has a refund or an open or approved refund case; a refund alone is named as "comes back as paid". Every
  `Payment.SubjectType` has its row in `AFTER_REFUND`, and a new one without a decision fails the build.
- **A new SQL function goes into `managed/function_catalog*.py` in the same commit**, or a managed deployment cannot
  finish its grants. `test_every_function_the_migrations_leave_is_catalogued` replays the migrations without a database.
- **People merged since the backup are followed as a group.** Rows a guard compares with each other
  (`space_restore_ties.TIES`) go to the survivor together or stay on the merged account together.
- **An older backup goes only after the newer one was read back** (`archive_integrity.replacement_is_intact`).
- **The platform backup and the one-space backups never share a start minute** (`config/settings_beat.py`), and a
  platform run refused by the backup lock is tried again the same night.
- **A record type missing from an archive is not an empty one.** `SpaceArchive.replaced_labels()` leaves out every
  dataset whose file the archive does not carry: its live rows stay (references into removed rows still follow
  `on_delete`) and the preview lists it under `not_in_backup`.
- **What a restore keeps (Q5).** Accounts are never touched. The live audit history stays and archive
  audit rows are never re-imported. Every money record (`space_restore_money.MONEY_RECORDS`: payments,
  settlements, refunds, claims, disputes, ledger entries, donations, sponsorships, shop orders, cash sessions
  and the rest) and the rows it needs (`MONEY_PARENTS`) are kept exactly as live (an archived money row is
  inserted only if the live table lost it); a new `payments` or `shop` model must be classified there or a
  test fails. Those created after the restore point are listed in the preview and the report as "after the restore point".
  Evidence photos and their retention state are kept; newer ones become orphaned records when the rows
  that pointed at them roll back. A referenced account row that no longer exists is re-attributed to the
  space's anonymous principal; an account erased since the restore point is scrubbed again in this space
  (`account_purge_scrub.scrub_tenant`) so its personal data never comes back. An archived membership
  of an account since retired (or of a platform account) is skipped with everything that depends on it,
  by `on_delete` (`space_restore_skips.py`). An active staff-track row the archive does not carry
  (a staff role granted after the restore point, #144c) blocks the restore
  (`staff_after_restore_point`): the superadmin revokes it first. Staff-track rows are replaced inside
  the exact-tenant context (`app.account_retirement_makerspace_id`), the only context the account
  guards admit.
- **References into removed rows (#113).** `space_restore_graph.resolve` walks every concrete FK into a
  row the restore removes (a live row the archive does not carry). A row of this space or a global
  dependent follows Django's `on_delete` (CASCADE deletes it, SET_NULL clears the reference). A row of
  ANOTHER space (by canonical owner or by its own `makerspace` column), an append-only record, or a
  PROTECT/RESTRICT edge BLOCKS: the preview lists it, confirm refuses (`dangling_references`) and apply
  re-checks inside the transaction. Every live set is read and every reference resolved BEFORE any row
  is deleted, because ownership predicates join through parents. Rows of other spaces pointing at rows that come back are re-linked by
  identity and only counted. Cross-space participation rows the slice carries only as references
  (`EventCollaborator`) are not restored; the slice's nulled cross-space makerspace links are re-applied
  when that space still exists.
- **Lifecycle.** `MakerspaceRestoreOperation` moves requested -> staging -> preview_ready -> applying ->
  completed | failed | aborted; one unfinished restore per space (database constraint). Request and
  confirm are platform-superadmin only; confirm needs recent re-authentication and the typed slug. Apply
  (a) builds a fresh safety archive of the live space and refuses if it does not complete (Q16); (b)
  closes the space's source gate with its own owner id (`quiesced_snapshot`, MIGRATION purpose), refuses
  unless the deployment is NORMAL with no active whole-platform restore, re-checks the preview's live
  fingerprint (`live_drift`) and runs the whole replacement in that one transaction; (c) after commit
  restores object bytes under their ORIGINAL keys (a key whose live bytes match is left alone; others are
  re-uploaded through private staging and verified), then deletes bytes only removed rows referenced;
  (d) reopens ONLY the gate it closed. Every step is audited in the restored space
  (`backup.space_restore_*`), and completion or failure writes a console notice plus an email to the
  space's managers (Q15). Decrypted material lives in a per-step temporary directory and is deleted when
  the step ends (#50b). `resume_space_restores_task` picks up a lost dispatch and fails an interrupted step.
  A restore owns its source gate by its own operation id, so the same sweep also reopens a space whose restore
  worker was killed, once `recover_expired` proves the lease ran out and nobody holds the exclusive lock.
- **One flow, two places (Q1, SEAMLESS).** The React Backup & Restore panel and `/control/` share the same
  services: choose a scope (whole platform | one space), one timeline of restore points, "Back up now",
  preview, confirm with re-authentication, live progress, and one schedule view
  (`GET /admin/platform/backup-schedule`). Whole-platform restore points are listed in a space's timeline
  as "restore via host command".
- **One space from a whole-platform backup (#144).** `manage.py extract_space_restore_point`
  (`space_extract.py`) takes a directory the operator decrypted OFF the server with the platform key; the
  platform key is never given to, read by or stored on the server, and the command refuses a directory
  that still contains an age identity, any link or special file, an archive that does not cover the
  space, a `partial` archive, or one whose applied migrations this code does not know. It restores the
  archived `database.dump` into a scratch database, migrates it to this schema, reads the space's raw slice
  from it (`_tenant_payload(..., using=alias)`), copies only the objects that slice references (path
  traversal refused), encrypts to the platform AND server keys, and registers an AVAILABLE
  `trigger="extracted"` restore point, audited `backup.space_restore_point_extracted` in the space. The
  restore itself is the ordinary preview/confirm/apply.
- **Maintenance window.** The apply transaction holds row locks across the space's tables and the source
  gate refuses its writers until it ends; schedule large restores accordingly.

### Key rotation, self-host moves, restore drills and station credentials (release 2 L11)

- **Platform key rotation (BK-68).** The operator changes `BACKUP_AGE_RECIPIENT` (or the server's
  `TENANT_MIGRATION_AGE_RECIPIENT` + identity) on the host, then records it (`/control/` Backup keys
  page behind re-authentication, or `manage.py backup_keys rotate`). Recording retires every earlier
  fingerprint of that kind (`BackupKeyFingerprint`), and `age_recipients.selection_for` refuses a
  retired key for every later build, so a rotated-out key is never reused. Archives still encrypted to
  a retired key are listed. Only a ONE-SPACE archive can be re-encrypted on the server (it is also
  encrypted to the server key; the previous server identity may be handed to the host command for
  one run); a whole-platform archive is platform-key-only, whose private half never lives on the
  server (#144b): keep it until it expires or purge it. Re-encryption never changes an archive's id,
  expiry or restore point (the expiry trigger stays untouched); new bytes go to a new key, are read
  back and verified before the row switches, and the old object is deleted after commit.
- **No archive by email (C-24).** Spaces get no backup email. The optional "archive ready" notice (off
  by default) goes to the superadmins over platform mail with a SIGNED `/control/` link that opens the
  archive page for a signed-in superadmin only: never the file, an attachment or a download bearer.
- **Self-host move (BK-90, C-23).** A Space Manager only requests (note) and reads the status
  (`/admin/makerspace/<id>/selfhost-move-request`); no download surface (#111 Q2). The superadmin
  approves and runs the PORTABLE export (format 2) in `/control/` with a one-shot target recipient plus
  the platform key (#111 Q7), approving the space's full identity closure in the same act. The PORTABLE
  path carries U-D's credential block (#160), so on the target every created person keeps their
  password, authenticator and recovery codes, and staff keep their roles ACTIVE (C-18, #137 Q-B1).
  `manage.py import_portable_tenant_dump` runs the ordinary admission/staging/identity/materialization
  pipeline and then activates the space with the cutover's own verification gates (no pairing receipt:
  the file is handed over offline). An email the target already holds refuses the import (#160(3)).
  The **Self-host moves** screen is the only way to export a space for a move (decisions 2235, 2294). Starting
  an export there, or a tenant-migration export in the console, needs an open personal-data window on the
  space, and each worker checks the window again just before it pauses the space
  (`move_window.py`). The commands `export_tenant_migration_archive` and `export_portable_tenant_dump` do not
  check the window and are not for a move; a how-to guide never names them.
  `SelfHostMoveRequest` is platform coordination and travels with nothing, and so do its
  `selfhost_move.*` audit rows (like `tenant_migration.*`, `admission.export_row_policy`), so the
  approving superadmin never enters the space's identity closure.
- **Restore drills (BK-10/BK-91, C-22).** Hourly, one due space (default every 7 days per space,
  0 = off) is drilled: a throwaway age identity is generated; the live server identity is only READ by
  `age --decrypt` (never copied, written or re-wrapped) while the plaintext streams into a
  re-encryption to the throwaway key; B2's staging opens that copy with the throwaway identity; every
  archived row is rebuilt in an isolated scratch database (schema-only copy, never live rows) and every
  object's bytes are verified locally; nothing is uploaded. The scratch database and the temporary
  directory are destroyed either way; a `RestoreDrillReport` keeps counts and a typed outcome, and a
  failure notifies the superadmins. The scratch copy has no triggers or foreign keys, so a drill does NOT
  prove the insert guards accept the rows: its checks say `database_guards_checked: false` and so do both
  consoles.
- **Station credentials (#77 C#6).** Entering deployment quarantine revokes EVERY `StationCredential`,
  and a per-space restore revokes that space's inside its apply transaction: disabled, a fresh public
  token (the old station URL stops resolving) and operator leases revoked, audited
  `station_credentials.revoked_on_restore`. Staff re-issue station URLs and PINs afterwards.

### One account per person in backup, restore, tenant migration and export (U-D)

Full contract: [account-portability.md](account-portability.md). The rules that bite:

- **Whole-tenant code never reads a filtered default manager.** `MakerspaceMembership.objects`
  is community-only; generic `model.objects` loops dropped every staff-track row from per-space
  archives, tenant dumps and exports, and a restore then deleted the live staff. Code in
  `backup`, `tenant_migration`, `data_export` and `separability` reads a model it did not name
  through `backup/capture_managers.every_row` (all tracks for memberships, the default manager
  elsewhere so custom querysets keep their guards). A new filtered default manager must be
  declared in `FILTERED_DEFAULT_MANAGERS`; `tests/backup/test_capture_manager_guard.py` refuses
  an undeclared one, a generic `.objects`/`_default_manager` read and a reverse membership read.
- **Per-space archives are `tenant_slice_v2`;** `tenant_slice_v1` converts one version back (a
  pre-unification roster takes its track from its primary role); others are refused. Staff
  granted after the restore point block it. A pre-unification whole-platform backup is
  extracted only with `--account-unification-ack` set to its scratch copy's plan.
- **C-17:** archived rows of a person merged since the restore point follow `merged_into` to
  the survivor (listed in the preview); a UNIQUE_RESOLVE slot the survivor already holds in the
  archive keeps the merged row on the shell, a membership there coming back revoked.
- **PORTABLE format 2:** staff-track rows travel with their person; a linked person's staff rows
  arrive revoked unless `ImportIdentityDecision.grant_staff_roles` (tenant_migration 0014,
  audited `tenant_migration.staff_roles_granted`); shells travel PII-free and re-alias under
  `app.account_shell_import_job_id`; format 1 converts.
- **C-18 credential block:** `global/credentials.json` carries every closure person's password
  hash, authenticator secret and recovery digests, and passkeys, as AES-GCM ciphertext under
  the space's active DEK (never plaintext). Created people get them; linked people keep the
  target's; passkeys install only for a target host; sessions and devices never travel.
- **Lane D:** a person travels in full when every membership is in the space or they hold an
  active staff role there; shells and platform accounts become PII-free stubs.

### The SHAPE a projected model must have (catalog-driven, 2026-09-03)

Being classified is not the same as being importable. Two shapes break a tenant move
silently, and each was found only by running a full round-trip *after* the model had
already shipped, so both are now enumerated over the whole
`PROJECTED_MODEL_LABELS` catalog by
`tests/tenant_migration/test_projected_catalog_travel_guard.py` — a newly projected
model inherits the checks instead of waiting for a bespoke round-trip test:

- **The primary key must be an auto-integer or a UUID.** `pk_maps` can only reserve
  target values for those shapes and raises `UnsupportedPrimaryKey` otherwise, and a
  `OneToOneField(primary_key=True)` additionally exports no `id` column at all, so the
  materializer's read of the pk fails mid-move. **A `OneToOneField(primary_key=True)`
  on any model that travels is a latent break — prefer a normal auto pk plus a unique
  `OneToOne`.** Both evidence retention models shipped this way and had to be amended.
  `pk_maps.SUPPORTED_PK_FIELD_TYPES` is the single source of truth; the guard asserts
  against it rather than keeping a second copy.
- **Every deployment-global unique column needs a `DEPLOYMENT_GLOBAL_UNIQUE_RULES`
  entry** deciding REGENERATE versus PRESERVE-and-refuse. An unruled unique column
  violates its own constraint the first time a target already holds the value. The one
  deliberate exemption is `accounts.User.username`, resolved before insertion by
  `identity_resolution.allocate_username`; the guard holds that exemption as an exact
  set, so adding a rule for it fails the test until the exemption is removed.

Relational uniqueness is scoped by the row it points at, so a unique `OneToOne` is not
a deployment-global collision and is deliberately out of scope. Object pointers are a
separate, already-guarded axis: `tests/backup/test_object_field_coverage.py` requires
every `*_key` field to be either captured by name in `OBJECT_FIELD_NAMES` or exempted
with a reason in `NON_OBJECT_KEY_FIELDS`.

### Lane D tenant-exclusive identity and payment closure (D6, 2026-08-23)

Since one account per person (U-D, [account-portability.md](account-portability.md)), a full
user is a person whose staff roles are staff-track rows; platform actors and merged shells remain
inert provenance.

**Lane D does not use the older per-identity `DisclosureClosureApproval` policy.** That
path remains for the older PORTABLE data-export/API contract, but a sovereign tenant
dump classifies identities from its immutable captured database image: a referenced
user is full only when at least one `MakerspaceMembership` exists and every membership,
active or revoked, belongs to the exiting makerspace. Every other referenced person is
an artifact-scoped, PII-free `is_tenant_dump_stub` row. Missing users, unclassified
edges, dangling non-null edges, and semantic user references without a rewrite handler
refuse the build. The persisted stub marker is a permanent denial input to password,
JWT/refresh, device, phone, social, password-reset, member-claim, and RBAC paths; editing
the stub's password, active flag, access status, or role does not make it a principal.

The manifest's `user_closure` has exact sorted `included`, `stubbed`, and `refused`
lists and a canonical SHA-256 digest. Entries contain only the artifact-scoped user
reference, emitted source PK, reason, stub schema version, and sorted referencing-edge
tuples. Source derivation, the migrated scratch database, the restored target-shaped
verification database, and publication manifest validation reproduce or validate that
same digest independently. Source audit stores only its digest, counts, and
artifact/capture identifiers—never the identity lists.

**Cross-tenant and payment history is fail-closed.** Foreign EventCollaborator rows and
foreign-owned stock-transfer lines are dropped with PII-free lost-edge records;
StockTransfer foreign makerspace/container pairs are nulled atomically. Registration
routing is cleared. Pending tenant Payments travel (owner decision D5, see **A pending payment no
longer refuses a tenant dump**): the preflight refuses one with a live rail, and publication
revalidates the money fingerprint. Pending and the four terminal statuses keep readable
amount/currency/provider/status/subject history while clearing all routing,
merchant/account/order/payment/session/intent handles and checkout URLs.
The exact external-FK registry and independent scratch/target postconditions refuse
schema drift or a surviving live provider binding.

### Deployment archives: one platform-readable component (P1b, 2026-10-27)

**Superadmin is always on (owner decisions #110/#111), so every archive this deployment builds is
encrypted to the platform key `BACKUP_AGE_RECIPIENT` and nothing else** (`backup/age_recipients.py`).
There are no per-makerspace archive recipients, recipient challenges, custody states, custody alarms,
recipient reservations or activation states; their tables were dropped in `backup/0030`. A deployment
archive has exactly ONE component, the readable main. Sovereign slices, the readable-main exclusion of
sovereign rows, the W8 slice DEK rewrap, E7 restore reservations and fences, the E8 delayed slice merge,
the not-restored component state and the E9b compound restore coordinator were all deleted (`backup/0031`
drops their tables and every `backup_b1_*` function). An archive that still declares `partial: true` is
refused by the restore preflight before any effect: nothing can open its slices any more.

**The readable main is still projected and verified before packaging.** `main_projection` restores the
frozen dump into a scratch database, deletes `OMIT_OPERATIONAL` rows and emptied non-model tables (no
makerspace is ever excluded), dumps it, restores that dump into a second fresh database and checks it
against the expected row-identity ledger and the physical-catalog digest. The main-projection registry
(`main_projection_registry.table_rules`) remains the drift guard every physical table must be classified
in. Object capture still builds the typed `ObjectOwnershipPlan` (E4) and proves reference/manifest/byte
equality for the main component; an evidence-retention tombstone is still the only no-byte member.

**The signed outer manifest is protocol v2** (`compound_protocol.PROTOCOL_VERSION`). It is an allowlist:
capture/build identity, source PostgreSQL/client facts, `makerspace_ids`, the main component (path, size,
ciphertext SHA-256, schema-catalog digest, semantic digest, platform recipient fingerprints) and its object
and content ledgers, plus compatibility names (`covered_makerspace_ids`, `excluded_makerspace_ids: []`,
`partial: false`). Its Ed25519 signature binds canonical manifest bytes plus the one-entry component
ledger; the artifact carries only the signer fingerprint and signature. Verification trusts
`BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY` from the host channel, while the producer alone gets
`BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY`. A manifest-provided key can never authenticate itself. A v1 archive
(sovereign slices, reservation facts, source-partition proof) fails `format_version`; none without a slice
could ever be built, because the v1 source verifier refused a capture with no slice.

`BackupArtifactLedger` and `BackupArtifactComponent` outlive the optional `BackupArchive` row. Artifact and
component identity facts are immutable and transitions are database-guarded. Do not fold this state back
into `BackupArchive`: byte retention may delete that convenience row, but reconciliation must survive it.

**A deployment artifact is never uploaded directly to its advertised key.** The server uploads to the
artifact-unique staging locator, streams it back for size plus SHA-256, conditionally creates the immutable
final locator with `If-None-Match: *`, and streams the final object back too. HEAD and ETag are not integrity
proofs. No artifact row lock may be held during those remote steps. Only then may
`promotion.promote_verified_artifact()` run its one short no-I/O transaction, in this lock order: artifact
rows; components; `BackupArchive`; `PlatformBackupSettings`. That transaction revalidates the signed
manifest and its makerspace population against the frozen snapshot, the signed identities/digests, the
durable component row, final verification facts and predecessor success state. Availability, the success
audit and `last_success_at` commit or roll back together.

The initial runner and `reconcile_backup_artifacts_task` call the same promotion primitive. Pending with
staging resumes final creation; pending with final bytes stream-verifies and enters the same transaction;
available with leftover staging retries cleanup only. Staging is deleted after promotion commit, and a
cleanup failure never demotes a verified final. A failed newer run may set `last_error`, but must preserve
the prior artifact and `last_success_at`.

**Compound production is admitted only by the separate host-installed producer-capability marker (Lane E
P1, 2026-08-24).** This is not the H1 restore-state marker and is not an entrypoint launch grant. The root
installer writes `/var/lib/spaceworks/host/public/producer-capability.json` mode `0444` through file fsync,
same-directory atomic replacement and parent-directory fsync, after the archive verification public key is
installed. It records SHA-256 for the installed `host-capability.py`, `import-backup.sh`, `restore.sh`,
`spaceworks-compose.sh`, its sourced `compose-deployment.sh`, and `validate-compose-wrapper.py` host scripts, SHA-256 for the image's actual common
entrypoint, the closed supported deployment-archive protocol range, only the verification-key fingerprint, and a
length-framed digest of the installed Django migration files. It never records or receives the private
archive-signing key.

**A host whose marker was installed for protocol v1 refuses every v2 deployment build** with
`producer-capability-protocol-range` until the marker is reinstalled; `scripts/update.sh` reinstalls it
from the new image before any worker starts, so an ordinary update needs no manual step. The test
fixture (`tests/backup/conftest.py`) installs it from `SUPPORTED_PROTOCOL_*`, i.e. for v2.

`backup/archive_builder.py` checks this marker only for deployment/compound builds and does so before
platform-recipient resolution, temporary workspace creation, capture bytes, encryption, staging upload or artifact
ledger persistence. The marker and directory must be root-owned and non-writable by non-root principals,
and the marker must be exactly mode `0444`. The producer re-hashes every privileged script from the
read-only host scripts mount, the common entrypoint from the running image and the installed migration
files; recorded versions never substitute for those byte comparisons. It also proves the protocol to be
emitted is inside the marker range, derives the public identity of the configured private signing key,
requires it to equal the configured verification key, and compares its fingerprint with the marker. A
missing, unreadable, malformed, misowned, wrong-mode, locally modified or rolled-back input refuses with a
stable reason code. Ordinary makerspace/single archives do not read this marker and remain available on
hosts that do not have one.

**The PostgreSQL client major must equal the server major for anything that dumps or restores THIS
deployment**, and `apps/backup/postgres_client.py` is the only place that resolves those binaries. The
image ships two client majors on purpose: `pg_dump` must be at least as new as any *source* server tenant
migration reads (14-17), so the newest is on `PATH`, while the deployment's own dump and restore need the
server's own major. Getting this wrong does not degrade, it breaks silently in both directions: `pg_dump`
17 writes archive header version **1.16**, which `pg_restore` 16 refuses outright, and `pg_restore` 17+
emits an unconditional `SET transaction_timeout = 0;`, a GUC that does not exist before 17, so a PG16
server rejects it and `--exit-on-error` aborts. This was not hypothetical: until 2026-08-23 the backend
dumped with client 17 against `postgres:16` while `scripts/restore.sh` restored inside the `db` container
with client 16, so **every deployment archive produced was unrestorable through the shipped restore path**.
Never call a bare `pg_dump`/`pg_restore`/`createdb`/`dropdb` from application code, and keep the archive
build's readiness gate checking the *resolved* binaries rather than `PATH`.

**A host-supplied deployment archive is rejected before any deployment mutation.**
`apps.backup.import_preflight.validate_import_preflight` is the shared, side-effect-free admission path for both
the validate-only management command and `import_backup_archive`. It binds the optional caller digest to the
encrypted outer artifact; verifies the host-trusted signer, signature, compound format/version, declared
component paths/sizes/digests and member allowlist; validates the exact nine-name single-line continuity-key
shape; and requires source-build plus exact pg_dump/source-server/target-server major compatibility. The
host wrapper holds its existing `flock` while it decrypts into the operation-owned temporary directory and
runs that validator through `docker compose run --rm --no-deps`; only success permits the `.env` backup and
rewrite or recreation of backend, worker and beat. Refusal writes no restore intent or audit, calls no object
store, leaves `.env` byte-identical with no `.env.pre-restore-*`, does not restart a service, and cleans the
temporary directory. The compound coordinator calls this same validator while holding the host operation
lock, then independently validates the installed host capability record and topology before its first ledger
effect; `host_restore_gate_status()` remains descriptive only and never confers launch authority.

**Auto-created many-to-many through tables are physical tables, not fields embedded in their owning
model's row.** Each must therefore have its own literal physical-table disposition and its own count,
identity digest and concrete-column row digest. The owning model's digest covers only its concrete columns.
Never bypass `raw_projection.fixture_payload`'s refusal to synthesize missing auto-created M2M rows: a new
through table without an explicit disposition is registry drift and must fail the build.

> **Retracted (P1b, 2026-10-27).** This document used to carry a "guarantee" that the platform-readable
> portion of a deployment artifact excluded sovereign tenant content. With the superadmin always on there
> are no sovereign tenants and no sealed slices: **every byte of every archive is readable with the
> platform key.** No UI, API, audit event, manifest field, docstring or comment may claim that any
> makerspace is withheld from a backup or from the platform operator.


**Never combine a `RunPython` data migration and an `AddConstraint` on the same table in one
migration.** PostgreSQL raises *"cannot ALTER TABLE because it has pending trigger events"* as soon as
there are rows to update, so the migration passes on a fresh database and aborts on a real upgrade.
This cost a real bug here and is why the constraint lives in its own migration. `makemigrations --check`
cannot catch it — **a `MigrationExecutor` test that actually runs the migration over pre-seeded rows is
required** (pattern: `tests/test_procurement_machine_type_migration.py`).

**The deployment recovery gate reads live state on EVERY request, deliberately uncached.**
`apps/backup/middleware.py` is first in `MIDDLEWARE` and resolves `DeploymentRecoveryState.mode`
before anything else. A cache was written and **reverted**, and the reasoning is the invariant: a TTL
leaves a deployment that has *just* been quarantined still serving traffic, which is the one failure
a default-deny gate exists to prevent. It also made the per-request query count depend on cache
warmth, which broke three query-count tests that capture a count with N rows and assert **equality**
with N+1 — the first request paid for the lookup and later ones did not. The cost is one primary-key
lookup on a single-row table. **If it ever needs optimising, use an invalidation mechanism with no
staleness window (connection-level or `LISTEN`/`NOTIFY`), never a TTL.** A cache miss must still
query and still fail closed; treating a miss as `NORMAL` makes the gate fail open.

**Consequence for query-count tests:** the gate is a constant **+1 on every request**, not an N+1.
`tests/events/test_public_api.py`'s constant is 3 for that reason. The tests that capture-then-assert
equality (`test_perf_query_counts.py`, `test_machines.py`) stay correct **because** the count is
deterministic — which is the second reason not to reintroduce caching.

**A new app must classify its models in `apps/data_export`, or the drift guards refuse the build.**
Phase 5A added six `backup.*` models and four user edges and hit this, exactly as phases 7 and 8 did
at their integration. Deployment-scoped operational state is `OmittedModel` even when a row names a
makerspace: `BackupArchive.makerspace` records which tenant an archive covers, and exporting the row
would carry its single-use download token into a tenant archive. **Archives are outside the purge
guarantee, so they must not travel inside one either.**

**`select_for_update()` + `select_related()` across a NULLABLE FK is rejected by Postgres** — *"FOR
UPDATE cannot be applied to the nullable side of an outer join"*. Already documented under
procurement (`move_to_printing`); Phase 5A hit it again in three places. Drop the `select_related`
and lazy-load; the extra query is free next to the writes the transaction already performs. **This
is now a recurring trap, not a one-off.**

**Phase 5B (tenant migration) is BUILT on `dev`.** Conclusions that cost thirteen review rounds and must
not be re-derived:

**Lane D D1 adds a separate deny-by-default source catalog.** Its literal model and
concrete-or-M2M field snapshots are checked against `apps.get_models(include_auto_created=True)` and a
pinned graph digest before source projection reads a row. A new field, M2M, model, generated through table,
unmanaged model or model-bearing app fails closed until classified. The projection reuses
`backup.raw_projection` under its no-decrypt guard. Owner decision 22 deliberately reverses the older
portable-import rule: every `MachineOperator` assignment travels as live authority with `assigned_at` and
`assigned_by`, and a missing machine, operator or non-null assigner refuses the build.

**Lane D D2 derives its database dump only through a migrated, run-owned scratch database.** The loader
uses D1's row/field catalog and its reviewed concrete-column snapshot, deletes portable predicates in
reverse dependency order, and inserts raw rows in actual FK order while every database constraint remains
active. Migrations run in a child process whose Django `default` connection is the scratch database; this
is required because historical `RunPython` functions with unqualified managers would otherwise route their
data writes back to the live in-process `default` connection. It never sets `session_replication_role`;
only nullable edges inside an actual strongly connected component may use the two-pass NULL-then-update
path, and the component must become acyclic without them (a cycle of required edges still refuses; a
claim's required `revision`/`claim` edges with its nullable `current_*` pointers qualify). A stage form's
revision rows depend on the stage form row they name by `selector_id`. Global `MachineType` built-ins resolve by
`(makerspace IS NULL, slug)` only when the canonical `name`/`icon`/`is_builtin`/`managing_action`/
`capability_config` fingerprint equals the migrated target definition; tenant custom rows retain their PKs.
The tenant PII fence is explicitly closed under the matching `tenant_import` GUC for mapped raw insertion
and is dumped `open` with operation fields cleared. Immediately before `pg_dump`, `spaceworks_cache` must be
empty and every owned sequence is normalized to `max(pk), true` or `seqstart, false`. The server-matched
client from `backup/postgres_client.py` creates the custom `--no-owner --no-acl` dump; a second empty database
restores it and repeats catalog, FK-closure, open-fence, cache and raw mapped-value digest checks before the
candidate is atomically exposed. Object members are copied only from immutable capture staging and carry an
opaque member path plus original key, version ID, size, content type and SHA-256; ETag is never a digest.
Terminal evidence expiry instead carries a typed tombstone with no member path or bytes, an empty digest,
the terminal timestamp and the recorded expired size; import allocates/remaps a collision-safe final key
but creates no staged or promoted object journal row.
A photo deleted by abandoned-upload cleanup (phase 11) is simply absent: it contributes no row, no member
and no tombstone; a `cleaning` row refuses export like `expiring`, and import regenerates any private
key an `EvidenceAbandonedUploadReceipt` reserves even when storage reports it absent.

**Lane D D3 freezes one-shot recipients and source bytes as one immutable capture lineage (rewritten
P1b, #111 Q7).** `export_portable_tenant_dump --recipient <age key> [--recipient ...]` supplies the
tenant recipients for THIS export only. `tenant_dump_recipients.one_shot_tenant_recipients` canonicalizes
each key, refuses an invalid, duplicate or platform key and an empty set, and the request transaction locks
the makerspace row and stores the canonical `{public_recipient, fingerprint}` set on the capture
(`tenant_recipients`) with a `tenant_dump_requested` audit carrying only fingerprints. There is no
standing recipient state, no custody state, no alarm outbox and no recipient-change refusal: one-shot
keys cannot change after the request. If object deletion fails, the refused capture retains the private
unpublished key as a retry journal; `cleanup_refused_tenant_dump_artifacts_task` retries it hourly, and
only confirmed deletion clears the key.

Phase S uses a `copy_capture` source-gate purpose and exports one PostgreSQL `REPEATABLE READ` snapshot to a
full custom database image while copying the exact object closure under the same frozen source. Database and
object-ledger SHA-256 facts, gate owner/fencing token, source identity, PostgreSQL major, encryption mode,
catalog digest and completion time are committed before a live fenced release reopens the source. D2 then
works only from those staged bytes. Run-owned filesystem and scratch-database markers make crash cleanup
conservative: sweepers delete only marked Lane D resources, never an operator database or unmarked directory.
The final `spaceworks-tenant-dump-v1` manifest binds the parent database digest, parent object-ledger digest
and derivation-policy digest; companion slices are forbidden in this format. Publication also requires a
fail-closed negative proof that no external audit anchor exists for the tenant.
The attestation scheduler and final Lane D publication share the audit scope advisory lock, so anchor
activation/sealing/publication cannot race between the negative proof and the discoverability commit.

**Lane D D4 makes outer readability and tenant-DEK custody separate cryptographic facts.**
`outer_recipients` is the one-shot tenant set plus the platform recipient, always (superadmin is always
on). `tenant_dek_recipients` is always exactly the one-shot tenant set and never gains the platform
recipient. The age command builders consume those distinctly named sets directly; a missing or invalid
`BACKUP_AGE_RECIPIENT` refuses the build. `spaceworks-tenant-dump-v1` does not call the obsolete
`spaceworks-tenant-migration-v1` `archive_envelope.py` layout, whose platform-readable member contains
plaintext DEKs. `DERIVATION_POLICY_VERSION` is 6: the manifest's `source` block no longer records a
request-time superadmin decision.

A plaintext source is scanned across every registered mapped raw column and refuses if any non-empty value
has the PII-envelope prefix. Its manifest declares `source_pii_mode=plaintext`, an empty retained-key
inventory and a `present=false` content-ledger entry for `keys/tenant-deks.age`; that member must not exist.
An encrypted source refuses non-envelope mapped values, and the scratch plus restored-dump digest checks bind
the exact raw ciphertext. The source makerspace PK and every mapped-row PK are compared explicitly because
they form AES-GCM AAD and cannot be remapped. `MakerspaceEncryptionKey`, `PiiBlindIndex` and
`SearchKeyGeneration` remain DROP tables and are verified empty in `database.dump`.

For encrypted sources, D4 enumerates the source key rows from the restored immutable database image and
retains only exact active/rotated rows. Identity, makerspace, version, status, recorded broker coordinates,
wrapped bytes and wrapped-byte digest must equal that frozen enumeration; missing, duplicate, extra,
disabled-as-live and live-source-substituted rows refuse the build. The parent process handles only wrapped
bytes, non-secret inventory and resulting ciphertext. One short-lived helper receives wrapped rows over an
anonymous stdin pipe, disables the DEK cache, unwraps each row once through its recorded source broker and
streams a length-framed `(makerspace_id, version, status, DEK bytes)` payload to one age process addressed to
every `tenant_dek_recipient`; ciphertext returns through anonymous stdout. Failures terminate and reap child
processes, close pipes/caches, and remove partial ciphertext and staging before a generic secret-free error.
The bounded guarantee is only that no Lane-D-created persistent application output retains a plaintext DEK
after this operation. Python buffers, privileged host observation, process dumps, OS core dumps and swap
remain outside that application-level guarantee; cache clearing is best effort and is not secure zeroization.

Only `keys/tenant-deks.age`, its ciphertext size/digest and the non-secret retained-key inventory enter the
sanitized inner bundle. Its payload-member ledger is a positive allowlist: `database.dump`, the conditional
tenant-DEK envelope and opaque SHA-256-named private/public object members; `manifest.json` is admitted only as
the encrypted inner manifest at the sealing boundary. The inner bundle is streamed directly into `payload.age`
without a plaintext tar on disk. A canonical two-member outer tar then carries separately readable
`outer-manifest.json` plus that ciphertext. The outer manifest has an exact structural allowlist containing
only artifact/capture identities, recipient fingerprints, ciphertext size/digest, source-build/PostgreSQL
compatibility facts and content-ledger digest/count; its reader validates the canonical wrapper and re-hashes
`payload.age` before any caller may decrypt it. The plaintext derived directory is removed before derivation
commits. The derivation-policy version is bumped whenever this custody/layout contract changes, and publication
re-verifies the source mode, mapped findings, key inventory and content-ledger declaration against the immutable
capture.

**Lane D D5 reconstructs target cryptography only from tenant-held proof.** Before any target
state is changed, `tenant_dump_target_identities.py` accepts only absolute regular files that are mode `0600`
on a non-root read-only host mount. Raw identities in argv or environment are refused. Each file is streamed
to `age-keygen -y`, and the resulting canonical recipient/fingerprint set must equal the one-shot tenant-DEK
recipient set exactly; the platform-only outer identity therefore cannot pass. The path and identity bytes are
never copied into target operation storage or database state.

After restore, source broker rows, generic/event blind indexes and search generations must all be absent.
`tenant_dump_target_deks.py` binds the earlier identity preflight to the exact manifest and inner-ciphertext
digest, then starts one bounded process group. Only `tenant_dump_target_helper.py` opens the identity mounts,
streams the inner age plaintext, compares every `(makerspace_id, version, status)` record to the manifest and
feeds the iterator to `import_keys.install_streamed_deks`. That installer wraps under the configured target
broker while preserving the source makerspace PK and version and commits exactly one ACTIVE row. The parent
handles no plaintext DEK; helper failure kills its process group and the database transaction rolls back.
`dek_cache_disabled()` clears both sides of the sensitive scope. This is the same bounded application-level
retention guarantee as D4, not secure zeroization: the helper, target broker, Python buffers and privileged
target host can observe plaintext transiently, and process dumps or swap are not claimed to be protected.

The target creates a fresh generation bound to its own `PII_SEARCH_HASH_KEY`, rebuilds every generic and event
blind index, runs strict encryption readiness and performs authenticated deterministic sample decrypts while
the makerspace remains `IMPORTING`. The one-shot recipients prove possession at DEK install and are not
kept on the target: no recipient rows, reservations or custody states are created, and activation
(`target_cutover._require_lane_d_readiness`) re-runs encryption readiness only.

- **Phase 4's archive projection DECRYPTS mapped PII.** `archive.source_value` reads fields through
  `getattr`, and `ScopedPiiModelMixin.__getattribute__` decrypts — so a PORTABLE archive built on it
  contains **plaintext**, and the target then calls `parse_envelope()` on plaintext and aborts.
  PORTABLE needs a raw-column path (`row.__dict__[attname]` / `.values()`).
- **Do not reuse Phase 7's `PendingImportedMembership` / `ImportedUserReconciliation` for migration.**
  Both are makerspace-FK'd (so cannot hold a pre-tenant decision), the former rejects an empty email
  at the database level, and its adoption path discovers rows by `email__iexact` **on every social
  login**. The OIDC walk-in transition had the same shape until it was bound to a claim-code session. **Phase 7 built safe mechanisms
  whose safety depends on a target-authorized person having authored the input** — a foreign archive
  is not that person.
- **A Space Manager must never obtain a PORTABLE archive**, and authorizing the export *request* does
  not authorize the *closure*: a manager can plant unrelated global accounts into the user closure
  with an ordinary invitation or a membership for an existing username, and PORTABLE emits their
  email and phone. Phase 4 already forces `REDACTED` for Space Managers.
- **`REDACTED` is NOT a PII-free fidelity, and its name has already misled one review.** The line
  above is a narrow, true contrast — the **global-user closure** at `REDACTED` emits only `id` and
  `username` (`data_export/fields.py:9`), so platform account email/phone do not travel. But every
  field without an explicit disposition falls through to `Emitted()` (`fields.py:139`), so the
  scoped-PII mapped fields on makerspace-owned rows — requester/attendee names, emails and phones on
  `HardwareRequest`, `EventRegistration`, `Booking`, `MachineServiceRequest`, `MachineUsageEntry`,
  `EmailLog` — **are decrypted and emitted in plaintext**. That is deliberate, shipped and pinned by a
  byte-regression test (`tests/data_export/test_portable_external_refs.py:190` locks `requester_name`
  readable), so **do not "fix" it as a leak**. What it redacts is audit meta and custom-form answers.
  Owner decision 2026-08-22: behaviour unchanged, the label and disclosure copy now say so.
- **Verification must measure authority CONFERRED BY THE IMPORT**, not total effective authority —
  the latter is unsatisfiable for a legitimately linked target superadmin, since `rbac` grants
  superusers everything.

**The source gate uses transaction-scoped advisory locks, including through a transaction pooler;
it must NEVER wrap the application request or task connection in a transaction.** The drain guarantee
needs every tenant writer to hold a shared advisory lock that quiescence's exclusive acquisition must
wait on. Request/task boundaries therefore open a dedicated lock-only database connection, begin a
transaction there, acquire `pg_advisory_xact_lock_shared`, and keep that transaction open only for the
boundary lifetime. A direct PostgreSQL connection retains that transaction, and a transaction pooler pins
one backend until it ends, so no lock or unlock statement can land on a replacement backend. The normal
application connection remains outside `atomic()`: SMTP and other external calls still observe
`in_atomic_block == 0`, and an external failure cannot roll back an earlier attempts increment.
Before dispatch, the lock connection queries `pg_locks` on its own backend and refuses unless the exact
namespace/key lock is still granted; a runtime that cannot retain the transaction lock is never assumed safe.

Acquisition or transaction setup failure raises the typed `SourceMigrationGateUnavailable` before dispatch;
HTTP returns 503 and tasks fail, so an unknown or unsupported runtime refuses the write. Release is one
idempotent rollback/close per acquired reference, and nested boundaries retain independent shared references.
`assert_write_allowed` therefore supports three shapes: at a request/task boundary it reuses the
already-held dedicated lock transaction, INCLUDING inside nested application `atomic()` blocks (never
reacquiring on another connection behind a queued exclusive migration lock); without a boundary,
inside an existing `atomic()` it takes the shared lock in that transaction,
and a direct non-atomic call takes a temporary dedicated lock transaction. External I/O inside an
application lock-holding transaction stays banned; the separate lock-only transaction does not contain
application writes or external I/O.

**The gate may refuse a request; it may never CHANGE one.** `_makerspace_id()` resolved the tenant
with `get_public_makerspace()`, which raises `Http404` for an unknown, archived or non-public slug —
so a route that was going to answer 403 answered 404 instead, and the gate had silently rewritten an
authorization outcome (`test_every_refused_matrix_entry_returns_403[public-membership-request-POST]`
caught it). Every resolution helper the gate calls must be non-raising: unresolvable means "no tenant
known here", which falls through to the unscoped lock, never a rejection. Refusal requires a
*resolved* tenant — an unresolved one must not 423 either, or a single tenant's migration takes down
every unscoped POST on the deployment (login, refresh, password reset, the import control plane).
The shared lock still covers those requests, so the drain guarantee survives the fail-open refusal;
totality is then the AST coverage guard's job, not the middleware's.

**A new model needs BOTH a model classification and a user-edge decision, and the second is the one
that gets missed.** `SourceMigrationGate.actor` and then `TenantImportJob.actor` each failed
`test_complete_registry_is_valid` after being correctly registered as `OmittedModel` — the model
classification says nothing about the model's FKs to `accounts.User`, and a stray user edge would
pull that account into the PORTABLE global closure. Both are declared as excluded. This was missed
twice in consecutive parts; when adding a model, enumerate its user FKs as a separate step.

**Deployment-global uniqueness is now introspected, not hand-listed.** `projection_guards` scans
every model in `EXPORTED_MODELS` for uniqueness rules **not scoped by makerspace** — field-level
`unique=True` included, which is how `boxes.QrCode.payload` slipped through and blew up a same-
deployment round trip on `boxes_qrcode_payload_key`. All **39** discovered rules carry an explicit
disposition in `unique_values.py`. Eight are **preserve-unless-collision** (`QrCode.payload`,
`Box.code`, and the six private-bucket `object_key` columns): preservation is the default because a
regenerated QR payload silently invalidates a label physically stuck to a box, and regeneration is
per-colliding-value, never per-model, is added to `regenerated_fields` so the pre-commit uniqueness
check covers it, and is **counted in the operator report** so the regeneration is visible.

**A raw cursor returns `jsonb` as a STRING.** Django's psycopg2 backend decodes JSON at the *field*
layer, not the connection layer, so `ReferenceState`'s temp-table reads handed back `detail` as text.
Every consumer had only ever tested the record for existence, so it went unnoticed until the first
caller read into it. `get()` now parses it. Expect the same anywhere this codebase reads `jsonb`
through `connection.cursor()`.

**A same-deployment round trip can never observe key PRESERVATION, and that is the harness, not the
rule.** Source and target share one database and one bucket in tests, so every carried object key
and QR payload collides with its own source row. A preservation test must first remove the source
row and object *after* the archive is built — which is exactly what a target deployment that has
never seen the key looks like. The collision check itself consults the **object store** (`head_object`),
not the row table, because the constraint being protected is storage-key uniqueness in the target
bucket; that also catches an orphaned object squatting a key.

The same rule governs a **non-regenerable** identity, and there the harness cannot simply let the
collision happen: `unique_values` marks two policies whose "generator" only raises —
`events.EventCheckInEvent.operation_id` and `events.EventAttendanceCertificate.serial`, both PRESERVE,
both meant to STOP an import rather than remint an immutable value. A collision cannot occur between
two real deployments (`pairing` refuses a same-deployment move outright), so a test that meets one has
modelled the world wrong. `SimpleImportCase.release_non_regenerable_identities()` drops the local rows
carrying such an identity — through the `app.allow_immutable_delete` hatch, because
`EventCheckInEvent` is trigger-immutable and cannot be re-stamped — and it is driven off a
`_refuses_collision` marker so a future refuse-policy is covered without touching the harness. Call it
after the source objects are captured and before materialization.

**A DROP disposition is enforced at BOTH ends, and they are not redundant.** PORTABLE export omits a
drop-disposition row entirely (`admission.export_row_policy`) — `MembershipRequest.invite_email` is a
stranger's email address, and a row that can never become live has no business travelling to a
foreign deployment. The importer still refuses such a row, because the archive is not always one your
own export produced: a crafted or older archive is precisely what that guard exists for. Export-side
omission is PORTABLE-only, so the Space Manager's REDACTED export is unchanged.

**Closure admission, as built.** The export computes the exact global-user closure **after** the
retain/drop/stage dispositions are applied, canonicalizes it, and binds a source-superadmin approval
to its **digest** — if the closure changes, the approval is void and the export refuses rather than
disclosing someone new. An unapproved identity's PII is omitted and replaced with an opaque inert
reference; if a retained non-null relationship cannot be reconstructed without it, the export aborts.
Two adversarial tests plant an invitation and an active Member membership for an unrelated global
account and assert on the **archive bytes** that a blanket approval discloses neither.

**Do not discover a field by guessing its vocabulary.** `target_state._state_field_name()` scanned
every concrete field for one whose `choices` contained `IMPORTING`/`ACTIVE`/`ABORTED`. That existed
only while the lifecycle column was hypothetical; it crashed the moment a field with `choices=None`
appeared (`getattr(field, "choices", ())` returns `None`, not the default, when the attribute exists
and is None) and it would have bound to the wrong column the first time another field shared those
values. `Makerspace.lifecycle_state` is real — name it.

**One genuinely pre-existing flake was fixed, not papered over.** The encryption tests corrupt
ciphertext by flipping a base64url character, but non-canonical endings can decode to identical
bytes because the difference lives only in discarded padding bits — so roughly 1 in 16 corruptions
decoded cleanly and no rollback happened. The decoder now requires canonical base64url. Our own
encoder always emits canonical output, so stored envelopes are unaffected.

**Import staging is asynchronous; the request only receives bytes (2026-10-16).** `POST .../imports`
streams the `archive` part through `import_upload.ImportArchiveUploadHandler` straight into
`BACKUP_OPS_DIR/tenant-imports/` (one write, size-capped while streaming), creates a `PENDING` job with
`tenant_migration.import_upload_received`, and answers 202. The handler is installed in
`initialize_request()` because the superadmin permission can read `request.data` before `post()`, and
`dispatch()` deletes every file the handler wrote that no committed job owns. Decryption, the digest check
and manifest validation run in `stage_import_job_task`, which alone moves a job
`PENDING → AWAITING_IDENTITY | READY | FAILED` and records `import_created` or `import_staging_failed`.
Rules that must hold:

- **One owner per staging run.** The task claims a 6-hour `PeriodicTaskRun` lease named
  `tenant-import-staging:<job id>`; its `last_run_at` is the attempt token.
- **Paths are fenced, content is not.** Every create, rename or unlink of the archive, its sidecar or the
  fixed `.rows.age.part` happens inside one short transaction that locks the lease row, then the job row,
  and re-checks token, existence, `PENDING` and expiry. Bytes go through an already-open descriptor. Expiry
  cleanup keeps the same lease-then-job order, so a stale or out-raced attempt can never write, publish or
  delete another attempt's file, and no file outlives its job.
- **The identity endpoints read a rows-only sidecar.** Staging seals every decrypted member except
  `objects/**` (carried DEKs are never on disk) to the target's own age recipient as
  `<archive>.rows.age`. Identity GET/POST refuse a `PENDING` job before any archive I/O (409
  `import_staging`). Only a job staged before this change, which has no sidecar, still reads the full archive.
  `schedule_import_archive_unlink` removes the archive, the sidecar and the part together.
- **Brokerless deployments never stage in a request.** With `CELERY_TASK_ALWAYS_EAGER` the view does not
  dispatch; `resume_stale_pending_import_jobs` (run by the existing finalization-recovery task) stages
  `PENDING` jobs older than two minutes with no live lease, so the cron service does the work. A failed
  enqueue also leaves the job `PENDING` for that sweep. It never fails the job, because the error does not
  prove the message was lost.
- **Brokerless runs are scheduled and fenced.** Claiming `READY -> MATERIALIZING` stores the
  requester's `actor_id` and `target_identity` in `run_request`; `actor` remains the uploader.
  Eager-mode views return 202 without dispatch. `resume_stalled_materializations` (every
  deployment, two-minute grace) re-dispatches persisted requests whose run lock is free: without a
  broker it is the only executor, and with one it recovers a run that lost its lock connection
  before commit. It probes the lock first and skips live runs. A missing,
  deleted or demoted requester fails with `forbidden` and `tenant_migration.import_run_refused`
  before archive I/O. Every materializing execution, with or without a broker, holds an advisory
  transaction lock in namespace `734311` on a dedicated psycopg2 connection for its lifetime;
  `SET LOCAL idle_in_transaction_session_timeout = 0` protects that idle lock transaction.
  While holding the job row lock, it rechecks lock retention through `pg_locks` before claiming
  a fresh `run_attempt` UUID. The commit transaction checks that token and rechecks lock retention
  before committing. No claimed token means no failure transition or cleanup; superseded attempts
  cannot commit or clean shared objects, and failure transitions match their token. A concurrent
  object-journal insert uses a savepoint and adopts the matching winner's `target_key` and
  regeneration flag. Finalization keeps its existing promotion leases; cleanup deletes nothing
  new, and terminal scrubbing clears both run fields.
- **The staff console uploads resumable chunks.** `POST .../imports/uploads` starts an `UPLOADING`
  job with a declared `upload_total_bytes` (1 byte through 20 GiB), an empty private 0600 archive
  in the 0700 imports directory, and `import_upload_started`. The single multipart `POST .../imports`
  remains available; its whole body must still fit the request timeout.
- **One bounded parse before locking.** `PATCH .../imports/<id>/archive` accepts only
  `application/offset+octet-stream`. `OffsetChunkParser` requires an integer `Content-Length` in
  `1..8388608` and reads exactly that many bytes, refusing short reads. The view consumes
  `request.data` before locking, including when a permission causes an earlier parse. No network
  I/O runs in the transaction. Wrong media types return 415; invalid lengths/offsets and size
  overflow return 400. CORS permits `Upload-Offset`, and the chunk route uses its own
  `tenant_migration_upload` throttle (`THROTTLE_TENANT_MIGRATION_UPLOAD`, default `1200/min`).
- **The database offset owns progress.** Under the job row lock, the job must be `UPLOADING` and
  unexpired, and `Upload-Offset` must equal `upload_received_bytes`; mismatch is 409
  `offset_mismatch` carrying that authoritative byte count. A chunk cannot exceed the declared
  total. Its bounded local write, flush and fsync precede the received-count update and
  `import_upload_chunk_received` audit (`import_id`, `offset`, `chunk_bytes`, `format_version: 1`)
  in the same transaction. A rolled-back write may leave unacknowledged bytes, which a retry
  overwrites at the database offset; staging verifies the complete archive digest.
- **Expiry is sliding and rechecked while locked.** Start and each successful chunk grant 24 hours
  of idle time. Cleanup locks staging lease rows before job rows, then rechecks expiry and
  `target_makerspace IS NULL`; only still-expired pre-tenant jobs and their leases are deleted.
  A chunk that refreshed expiry while cleanup waited survives with its file. Object rollback
  stays outside the deletion transaction; uploading/pending jobs have no imported objects.
- **Completion is idempotent.** `POST .../imports/<id>/archive/complete` requires received equals
  total (otherwise 409 `upload_incomplete`), switches `UPLOADING` to `PENDING`, resets expiry to
  export retention, and records `import_upload_received`. Dispatch happens after commit and follows
  the same brokerless/recovery rule as multipart uploads. A fully received job already past
  `UPLOADING` returns 202 without another audit or dispatch. Staging, run and recovery claims never
  accept `UPLOADING`; identity GET/POST refuse it before archive I/O with 409 `import_staging`
  and "The encrypted archive is still being uploaded."
- **Client recovery uses server state.** Start immediately updates detail/list caches, even if the
  first chunk fails. The console sends 8 MiB slices, reconciles failed chunks through job GET and
  retries up to three times with backoff. A lost completion response is reconciled through GET;
  a non-uploading job has completed the upload. Interrupted cards require a file of the original
  size to resume; staging's digest check still refuses a different file of equal size. Uploading
  jobs are not polled. Detail and list caches refresh on success or failure.

Deployment prerequisite: nginx's `/api/` limit must be at least 10m (`c422fb1a`); ship that
change with chunked upload. It accommodates an 8 MiB chunk, not the legacy whole-archive POST.

### Self-locking HTTP routes (decision 1178)

- **A source retires only under the exact freeze its archive was made in (decision 2195).** Inside its locks,
  `cutover.retire_source` requires the gate to be QUIESCED for MIGRATION and its `owner_id` + `fencing_token` to
  equal a record for `pairing.archive_digest` (`cutover_authority.require_archive_authority`): the export job's
  `manifest.source.gate`, or `SourceMigrationGate.archive_records` for `export_tenant_migration_archive`. Every
  claim and reopen changes the token, so a stale archive is refused with "export again and pair again". Never
  compare the gate with itself, and never accept a digest without a record. The replay of a finished cutover
  returns its stored receipt before this check. A hand-carried self-host archive has no pairing and so no such
  proof; the docs say that later changes are not in it.
- **Renewing a freeze never closes a gate.** `claim_completed_export` only heartbeats the recorded lease; it must
  not call `claim`, which would freeze a reopened space for an out-of-date archive. The move screen renews while
  open and shows `source_freeze` (`held | expired | stale | migrated_out`).
- **A failed run ends its own freeze in the transaction that records the failure (decision 2214).** The console
  export, self-host move and dump capture close the gate under their own run id and keep the lease from `on_claim`;
  `source_gate_release.release_failed_run` reopens only that exact owner and fencing token (an expired lease still
  counts), inside the caller's transaction and exclusive lock. A finished export keeps its freeze for cutover, and a
  resumed command-line freeze belongs to the earlier run. A killed worker is found by
  `source_gate_sweep.release_interrupted_freezes`: a held advisory lock means it is alive, an owner that is no
  known run is left for `recover_source_migration_gate`. A new kind of export must do the same.
- **A move that ended badly can always be undone (decision 2269).** The target signs `target_abort` for any import that
  is not running and cannot become active, also one that never created a space (`target_abort.py`: ABANDONED is written
  under the row lock before the receipt exists, and run, staging, upload and `--retry` refuse that status). An expired
  import that a pairing names loses its archive and identity decisions but keeps its row until that receipt is signed
  (`import_expiry.py`). If the target is gone for good, `cutover.reopen_source_without_receipt` needs a recent sign-in,
  the typed name and its own audit action; no other path may reopen a MIGRATED_OUT source without a receipt. A reopened
  move never hands out its switch-over receipt again (409 `receipt_withdrawn`).
- **An abort receipt speaks for the archive, not for one import (decision 2269).** `archive_abort.py`: signing, claiming
  a run, `activate_target` and the hand-carried `_activate` take one transaction lock on the archive's digest before any
  row lock. Signing refuses while another copy of the archive runs offline or is active or suspended; once a receipt
  exists, no copy goes live on this server (`archive_aborted`). A new way to activate an import must do the same.
- **Files of a dead import are deleted only under its run lock (decision 2269).** `import_rollback.rollback_dead_import`
  takes `import_run_lock`, reads the status again and then deletes; `--retry`, `activate_target` and
  the hand-carried `_activate` hold the same lock.
  A caller that already holds it calls `rollback_import_objects` itself.
- **Only an unused pause can be ended by hand (decision 2269).** `source_gate_reopen.end_pause` needs the exact fencing
  token and the free exclusive lock, and refuses while an export, restore or cutover runs or an unknown owner's lease
  lives. It is never automatic: a finished export keeps its pause for the switch-over. Both routes lock for themselves
  (see below) and keep the `recent_reauth_required` code that the console acts on.
- **A payment whose subject was purged always travels (decision 2214).** It keeps its receipts, refunds and documents;
  its subject becomes an id reserved from that model's sequence, so no live or future row can match it, and an
  `ExternalTenantReference` (`payments.Payment`, `subject_id`, state `purged`) marks it
  (`purged_payment_subjects.py`). Never drop or refuse a payment for a missing subject.
- **Every id in audit metadata is declared, whichever helper writes it.** The source scan follows helper functions
  (`audit_reference_wrappers.py`) and looks at values, not only at names (`audit_reference_values.py`).
- **A row that names a deleted record by a plain number never stops a move.** A number in an ordinary column or in
  JSON goes through `tenant_migration/soft_references.py`: when the archive does not hold that record, the row gets
  a number no record will ever have (a link is left empty), and the import report counts it in
  `deleted_record_references`. A record the archive does hold and the import did not map still stops the move.
  `test_soft_references.py` refuses a new exported number column without an answer.
- **Every id in audit metadata is declared, whichever helper writes it.** The source scan follows helper functions
  (`audit_reference_wrappers.py`) and looks at values, not only at names (`audit_reference_values.py`).
- **Audit ids are declared before a release.** `manage.py check --deploy --tag tenant_export` compares every
  `audit.record` call with the reference registry; CI runs it, and start-up runs the cheap registry half.
- **After the tenant rows commit, a transient error keeps the import FINALIZING.** `finalization_retry.is_transient`
  is a whitelist (timeouts, connection loss, throttling, 5xx, database away) and at most
  `MAX_FINALIZATION_ATTEMPTS` are spent; the failed copy keeps its promotion claim, whose 15-minute expiry spaces
  the attempts. Checksum, missing-object, permission and quota errors fail at once. A requester who lost authority
  fails the job (`forbidden`) instead of looping. `import_portable_tenant_dump --retry` (`import_retry.py`) is the
  way out of FAILED: same archive digest, journal rows re-staged, ordinary finalization, source never touched;
  only an import marked `run_request.offline` with no pairing activates itself.
- **A cutover route that takes its own exclusive source-gate lock must be listed in `gate_policy_http.SELF_LOCKING_HTTP_ROUTES`.**
  `tenant-migration-source-quiesce`, `-archive` and `-recover` are `HTTP_EXEMPTIONS`, so the middleware used to hold
  `shared_boundary(makerspace_id)` for the whole request while the view's own exclusive `source_gate.claim` /
  `mark_migrated_out` waited on it forever: every source cutover over HTTP would have hung, and the service tests
  (which bypass the middleware) never saw it. Listed routes skip only the request-scoped shared boundary; they keep
  `mark_dispatched`, `http_context`, the superadmin bypass scope and the outer notification-cutover boundary. A new
  exempt route whose view locks the gate itself goes in that set, and gets an HTTP test with committed rows and a
  faulthandler guard, not a service-level test (`tests/tenant_migration/test_cutover_http_gate_locks.py`).

## Organization accounts and organization-derived authority

### Organization review, directory and derived membership (O-B5, decision 293)

`Organization.review_status` (default `approved`; existing rows unchanged) is the standing,
`OrganizationReview` the append-only history. With `ORGANIZATION_REVIEW_REQUIRED`, self-created
organizations are `pending_review` and **inert**: every public projection (detail, builder page,
share sitemap, linked spaces, events), the audience predicate, new links and invitations check
`review_status == "approved"`. Only a superadmin decides, behind recent re-authentication; decline
sets `is_active=False` and the declined row holds the slug 30 days (released lazily by
`services_review.assert_slug_available`). `suspended` is NOT `is_active=False`: members keep their
data rights. **Staff rights held through an organization exist only while it is `approved`**
(decision 2250): suspending pauses them and reactivating brings them back. Staff given directly by a
space keep theirs, and the organization's governance pages stay open. The public directory needs the deployment switch AND `is_discoverable` AND
`public_profile_enabled` AND approved AND active. Review rows are global platform data, never in a
tenant dump.

`organizations/derived_membership.py` is the one resolver for "is this person in the organization":
an explicit active `OrganizationMembership` OR an active community membership in a servable space
the organization OWNS (owner link only), computed live over `audience.eligible_accounts`, one person
counted once. It grants no governor seat and no action (`rbac`/`governance` never import it) and
exposes counts only; the governor roll-up returns no per-person field. There is no organization card:
the home space's member card serves.

### Organization self-service and governance (Lane F)

Self-creation is a global platform switch, default OFF, never a makerspace module.
Active verified unrestricted accounts create bounded private organizations under
an account-row lock. Immutable creation audits enforce the rolling daily limit
even after deletion. Initial membership grants global governance only, never
tenant actions, identity, links or ownership. Link governance remains superadmin-only.
Governance mutations require recent reauthentication, preserve the last active
member governor and recheck non-escalation on suspended-member reactivation.
Deletion refuses tenant links, retained domain references and artwork; disposable
memberships/invitations are removed only with an otherwise deletable organization.
Tenant/module purge never deletes shared organizations or foreign organizers.
Existing global retention and portability exclusions remain; this adds no org model,
tenant-owned field or object key.


- **Admission membership is not authority.** The always-present `organizations/audience.py`
  checks active direct memberships and active memberships in OWNER-linked servable
  makerspaces against explicit organization IDs. It ignores action grants and profile-publication
  consent and never widens RBAC. Events supplies its own live organizer/venue candidate set;
  bookings imports no events policy. Owner-link admin writes use the console mutation service,
  and the Organization inline is read-only to preserve makerspace-before-organization locks.

- **New makerspaces require an owner organization through installer, API, staff console and `/control/`.**
  These entry points share `organizations/services_owner.assign_owner_organization`: exactly one active
  existing organization ID or a new name, with organization creation, the owner link and their audit
  entries in the same transaction as makerspace creation. Lock order matches `change_link`: check
  `visible_spaces`, call `assert_write_allowed` (the shared migration gate), lock the makerspace with
  `select_for_update`, then lock the organization. New names always create a new organization with a
  unique slug. Installer setup asks for the organization name as its own required question and preserves an
  existing owner on reruns, rechecking under the makerspace lock. Existing ownerless makerspaces are
  untouched by migrations and remain usable; explicitly rerunning `setup_instance` can assign an owner (a migration-frozen
  space is skipped with a warning; only a brand-new space fails the whole setup).
  Tenant import and `seed_e2e` are the exceptions to the creation requirement: a tenant dump carries no
  organization rows, so an imported target is created ownerless, and the development seeder may create
  ownerless spaces. In `/control/` an owner failure after form validation (a concurrent deactivation, a
  migration gate) rolls the whole add back and returns to the add page with an error message, never a 500.
  An answers file saved before the organization question reaches `setup_instance` with an empty
  `--organization-name`, which defaults to the makerspace name.
- **An `Organization` is a platform entity, not a module.** It is creatable before any makerspace
  exists, spans makerspaces through `OrganizationMakerspace` (`owner | manager | affiliate`, at most
  one owner per space), and is therefore **not** a `module_registry` key: registry keys are
  capabilities stored in each makerspace's `enabled_modules`, and per-space enablement of a
  cross-space entity is incoherent. Always present, inert when unused.
- **Org grants confer ACTIONS, never IDENTITY.** This is the distinction that makes the whole
  feature safe, and every part of it is load-bearing:
  - `OrganizationMembership.granted_actions` is resolved into
    `rbac.makerspaces_for_action`, `effective_actions` and `can`; those are the canonical
    effective-action paths. The auth payload and locked role-service revalidation mirror that
    same filtered resolver, while completed-job collection alone inspects a direct organization
    grant for its deliberately narrower partition. None of these turns the grant into identity.
  - `_membership_for`, `membership_role`, `is_space_manager_identity` and `_membership_is_space_manager`
    stay membership-only, so an org admin holding `manage_inventory` across the org's spaces becomes a
    Space Manager nowhere.
  - `resolve_scope` / `scope_by_makerspace` stay membership-only too. They are **action-agnostic**, so
    unioning org scope there would let a single org action open every scoped list query in that space.
    Action-gated surfaces must prefilter with `scope_by_action` instead — that is what the events and
    bookings helpers now do, and what any other surface must do before org authority can reach it.
  - Staff-list endpoints keep listing `MakerspaceMembership` only: an org grant must never appear as a
    local staff row.
- **Mirroring memberships is impossible — do not try again.** `UniqueConstraint(makerspace, user)`
  (`uniq_makerspace_user`) allows exactly one membership row per user per space, so a mirrored org row
  cannot coexist with a local one, two orgs cannot both grant one user access to one space, and
  deleting one org's grant could strip locally-granted authority.
- **Org grants reach every servable linked makerspace, and both superadmin branches ignore them.**
  The superadmin is always on (#110), so there is no hidden space for a grant to proxy into. The
  servability filter lives in SQL inside `_organization_authority_memberships` (`servable_q`), so every
  present and future consumer inherits it.
- **`manage_machines` cannot be granted through an organization, at the RBAC layer.**
  `ORGANIZATION_GRANTABLE_ACTIONS` is `ROLE_GRANTABLE_ACTIONS - {MANAGE_MACHINES}` and every
  organization consumer filters through it **before** `expand_implied_actions`: `can`,
  `effective_actions`, action query scopes, staff-authority discovery and auth-payload projection.
  Therefore even a raw stored `["manage_machines"]` confers neither that action nor its implied
  `manage_printing` / `collect_service_request`. The organization admin form still rejects it as a
  second validation layer with an operator-facing error. `machines.role_scope.manage_scope_for`
  remains local-membership-derived; direct organization `manage_printing` is not type-manager
  authority.
- **Action-specific organization reach preserves 404 vs 403.** Role-set assignment, machine-service
  list/detail resolution, integration health, domain verification, asset warranty host/document
  resolution, the mixed warranty report, and procurement machine-type options resolve the union of
  local visibility and their explicitly accepted action scope. An unlinked or hidden/unservable
  tenant remains 404 through `_organization_authority_memberships`; a visible local actor lacking
  the action reaches the row and receives 403. The warranty report separately checks its accepted
  union (`EDIT_INVENTORY` or machine-derived authority), so visible actors with neither do not get a
  misleading 200/empty response. Dashboard and notification inbox remain deliberately
  membership-only.
- **Role mutations revalidate organization authority under locks.** After the makerspace and local
  membership/role are locked, `role_services` locks the relevant organization link, organization,
  and organization-membership rows and recomputes the filtered effective action set. Create,
  grant validation, rename/update and delete therefore cannot pass the org-aware view and then fail
  a local-only service check, nor race a concurrent organization authority change.
- **Native device payloads stay membership-only.** `X-Makerspace-Id` selection requires
  `validate_native_makerspace_scope()` to find an active local membership, so an organization-only
  space in a device payload would be advertised to the app and rejected on every selected request.
  One narrow exception (decision 354, `origin_scope_own_charges.py`): a MEMBER grant with no active
  membership may select the space on the eight own-charge payment routes (`OWN_CHARGE_ROUTES`) when
  `member_may_see_own_charges` admits it, so a borrower can pay on the phone as on the web. The
  selection then carries no membership, so `require_native_selected_makerspace` still refuses it
  everywhere else; never add a route to that set that does not re-check ownership itself. The same set
  (plus the receipt download, `member-my-usage` and sign-out) is what a restricted or suspended account's
  member grant still reaches (decision 358 C; see the decision 260 paragraph under the member dashboard).
- **Auth payload contract:** every entry carries `source=membership|organization`. An org-derived entry
  has `role`, `role_id` and `role_slug` null with `role_name` naming the organization; a makerspace
  reached both ways appears **once**, as the membership entry, with the actions unioned. `user_payload`
  is deliberately O(1) in queries — resolve org spaces in one batched query, never per makerspace.
- **Purge scoping is the cross-tenant footgun.** Purging makerspace C deletes only
  `OrganizationMakerspace(makerspace=C)` and only `EventOrganizer` rows whose **event is hosted by C**.
  Never delete organizers via `organization__makerspaces=C`, and never delete the shared `Organization`
  or its memberships during a makerspace purge, however few links remain.
- **`Event.makerspace` remains BOTH venue and tenancy anchor.** Payments, PII key custody
  (`encryption/registry.py` scopes `events.EventRegistration` to `event.makerspace_id`), `host_waiver`,
  audit scope, storage quota and public venue routing all key on it. An organizer is attribution plus a
  narrow permission, never tenancy, and no organizer feature may move a number, a key, a quota or a
  route away from the venue.
- **Organization presentation is a global projection, not another tenant surface.** A public organization
  profile is opt-in (`public_profile_enabled`) and exposes only the explicit public serializer fields.
  Its event catalogue projects already-public, published, not-ended events and keeps each event's host
  makerspace visible; the host must remain servable, visible in the central directory and have the events
  module enabled. Switching either public-profile or host-module gate off hides the projection without
  deleting the organization, event or organizer bridge.
- **Organization governance is separate from makerspace RBAC.** `governance_actions` may authorize profile
  or membership administration, but never becomes a makerspace action and never changes a user's local
  role identity. Invitations store only a SHA-256 digest of a high-entropy, single-use bearer token; the raw
  token is returned once and must never enter list responses or audit metadata. Invitation creation and
  redemption both enforce non-escalation against the creator's current active authority under row locks;
  suspended memberships are never silently reactivated, and revoke/redeem races have one transactional
  winner.
- **Event organizer mutation has one service path.** `services_organizers.replace_organizers()` locks in
  `event -> makerspace` order, rechecks the events module and action-scoped event authority, requires an
  active membership in each newly assigned organization (superadmin excepted), replaces the bridge set
  atomically and emits one makerspace-scoped audit entry. It changes attribution only: the event's
  `makerspace_id`, routing, PII custody and quotas remain untouched.

## API client scopes and the protected-route registry

### Signed booking integration reads (BK-H)

`bookings.api_read` is an opt-in Bookings child without Events, Membership,
Reports or rail dependencies. `/api/v1/booking-integration/` always requires verified
HMAC, including when operator prefixes are overridden or public auth is optional.
Only tenant-bound active server clients qualify. `booking_resources:read` and
`bookings:read` independently authorize resource and reservation reads;
`bookings:attendance:read` requires reservation scope and adds only current
unreversed `arrived_at`, including retained completed arrivals. Read grant policy
is operator-only, outside browser and frozen legacy vocabulary. Resource grants
and user authority never authorize integration reads.

Core `apiclients/scope_registry_booking_reads.py` holds metadata without importing
Bookings. Live Bookings startup registers typed resource and reservation targets
in the existing read contract; cross-tenant/unresolved/hidden/unservable targets
deny. Tombstoning either domain removes only its own scopes, routes, prefixes and
features. All ten concrete GET/HEAD entries exclude legacy-v1. Explicit serializer
allow-lists omit contacts, answers, notes, credentials, forms and reservation money.
Only a released public page may add approved public price/currency, rule summaries,
published sections and backend image references through its nested allow-list; signed
resource authority never bypasses the canonical public visibility/release gates.
Names use scoped PII attributes with tenant relations loaded. Private resources
are readable by signed resource authority without making them publicly visible.

Reservation reads audit opaque principal/count/projection under the source fence;
failed audit cannot disclose data. Shared signed cursors bind client, tenant,
subject and attendance projection; responses are private/no-store. Booking grant
mutations retain the existing session-bound recent-reauth mixin; no second proof
system or user scope is introduced. Booking analytics routes are explicitly
allow-listed in `bookingAnalyticsRoutes.ts`, send route templates and empty
referrers, and exclude confirmation queries, private routes and credentials.

No model, field, User edge, object key, stored export or new PII storage is added.
Existing audit retention, target references and tenant purge apply; classification,
encryption, portability and the model-graph catalog pin remain unchanged by the read
projection. BK-F website data uses its canonical public release/visibility adapter.
Public detail/image/discovery routes remain public-scoped and never inherit server
booking or reservation scopes.

### Signed integration reads (Lane F)

`apiclients/read_contract.py` owns signature-marker permissions, typed tenant target
resolution, per-client throttling and signed keyset cursors. Live domain startup
registers adapters without queries; core imports no separable Events policy.
`read_prefixes.py` is safe during settings construction and makes signed reads
mandatory independently of optional public-client rollout. Only verified HMAC
receives the marker; user sessions, publishable keys and browser clients cannot.
Read scopes are operator-only, absent from browser and legacy-v1 authority. Targets
require exactly one live tenant and a subject belonging to it.
Participant scope requires event scope; attendance additionally requires participant
scope. Serializers use allow-lists and the scoped-PII model accessor for names,
never raw encrypted values, contacts, answers, credentials or money. Attendance
uses current status and immutable check-in history. Participant-read audit contains
opaque principal/count/projection only. Responses are private/no-store and cursors
bind client, tenant, subject and projection with 24h expiry. No new tenant model,
object key or purge ownership is introduced by these adapters.


- **`apps/apiclients/scope_registry*.py` is the single source of truth for what an `ApiClient` may
  reach**, and it is keyed on the **fully qualified versioned `view_name`** — never the bare name.
  Five inventory endpoints are exposed under both `/api/public/` and `/api/v1/public/`, so bare names
  collide.
- **Unknown-route denial is evaluated BEFORE any wildcard.** So neither `legacy:v1` nor `public:*` nor
  `admin:*` can ever authorize a route that is not registered. A protected route with no entry denies.
- **`legacy:v1` is frozen.** It authorizes exactly the entries marked `legacy_v1=True` at cutover. A
  route added later defaults to `False`: **legacy authority never auto-extends.** It exists because an
  empty `scopes` list used to authorize everything; migration `0004` preserved those clients without
  pretending their original read/write intent could be inferred. Tenant staff now explicitly grant only
  `public:read` and `public:write`; wildcards, every `admin:*`, `reports:read`, and `legacy:v1` remain
  global-superadmin-only. `ApiClient.issue()` requires a non-empty scope list, while `ApiClient.save()`
  keeps the compatibility fallback for `/control/` model forms and `seed_demo` direct construction.
- **Target resolution is independent of scopes, and an unresolved target denies.** The old
  `_path_makerspace()` returned the same `None` for "this path names no tenant" and "the tenant lookup
  failed" — a fail-open. `resolve_target` returns `(target, resolved)` so those are distinguishable.
- **The drift guard is measured per concrete `(view_name, method)` key of the protected routes.**
  Comparing view names alone would leave an obsolete authorization key behind when a handler drops a
  method or a route moves out from behind a protected prefix; a protected route whose methods cannot be
  derived at all is reported as its own drift class rather than silently skipped.
- **A widened `HMAC_PROTECTED_PATH_PREFIXES` must fail as a misconfiguration, not as blanket 401s.**
  A Django system check reports unregistered protected routes. Register checks with the
  **`app_configs` keyword** — Django calls them by keyword, and a mismatched parameter name makes
  `manage.py check`, `migrate` and `runserver` raise `TypeError` before startup. **pytest does not run
  system checks**, so a test must call the check the way Django does.
- **The HMAC signed message must stay unambiguous about the nonce.** The message is
  `METHOD \n PATH \n TIMESTAMP [\n NONCE] \n BODY`, so the nonce part exists only when `X-Nonce` is
  sent — which made a nonced request and a nonce-less request whose body is `NONCE + "\n" + body`
  encode to **identical bytes**, letting a captured signature be replayed without ever claiming the
  nonce. A nonce-less request whose first line is itself a well-formed nonce followed by a newline is
  therefore refused. The real fix is a fixed part count (always sign an empty nonce slot); it is
  specified as **protocol v2** because it changes the message for every existing nonce-less client,
  i.e. the default deployment.
- **The nonce namespace is `(client_id, nonce)` and is claimed exactly once per request**, shared
  across secrets. Never clear nonces on rotation.
- **Every route is deliberately in or out of API-client reach (#193).** In: under a protected prefix
  and registered (E001). Out: listed by prefix in `apiclients/scope_registry_coverage.py` with the
  credential that serves it; `apiclients.E003` refuses startup otherwise. Every public entry has exactly
  one area in `scope_registry_areas.py` (the registry build raises for an unlisted public route) and
  accepts `public:<area>:read|write` in addition to the broad public scopes.
- **A peer client reaches only its own space's public catalogue, events and stats, by GET/HEAD.** The
  grant policy limits its scopes and `scope_registry_verdicts.peer_may_reach` re-checks every request,
  so a widened row still reaches nothing else. Nothing private crosses tenants.
- **Credentials that act as a person never exceed the person (#196).** Personal access tokens (`swpat_`,
  stored as a SHA-256 digest) and OAuth app tokens (`swoa_`, django-oauth-toolkit) authenticate the
  person and then replay `surface_policy.enforce_request`, `mfa_policy.assert_verified` (against the MFA
  proof captured at creation/consent, so a factor reset ends them), the recovery and source gates, and
  the view's own RBAC; `apiclients/person_scopes.admit` then narrows by scope. They are refused on every
  `/api/v1/auth/` route (so a token can never mint, list or revoke credentials), on platform and
  `/control/` routes and on credential/security console routes. Staff scopes bind to exactly one space
  and reach only routes whose resolved targets are that space. Creating a token or consenting to an
  app needs a recent re-authentication; PKCE is mandatory and refresh tokens rotate with reuse
  protection. What a token may never create or change is listed in
  `apiclients/person_credential_routes.py` (staff credentials and the person's own bearer links), and
  `tests/apiclients/test_token_secret_schema_b23.py` reads the whole schema to keep it complete.
  Platform (superadmin) accounts cannot hold either. They end with the person:
  `revoke_authentication` (logout-all, password change/reset, not-me, account lifecycle) calls
  `credential_revocation_helpers.revoke_person_credentials`, which revokes live PATs and deletes the
  person's `OAuthConsent` and library-owned OAuth rows (refresh, access, ID tokens, grants, device
  grants); account purge then deletes every remaining PAT, consent and OAuth row of the user.
- **The OpenAPI contract is a guard, not a convention (#193).** `manage.py openapi_contract_check` (CI
  `contracts` job) fails on an operation without an area tag, security requirement, error response,
  typed success body or (for a write) a request body, on an untyped body outside
  `openapi_contract/registry_payloads.py`, on a stale exception entry, and on two serializers sharing a
  component name (`openapi_contract/component_names.py` names them apart by exact class).

## Container / deployment invariants

**Forward migration repairs earlier 1.0 source builds.** The PostgreSQL `pre_migrate` hook uses the
recorded application of `makerspaces.0152`, `machines.0039` and `machines.0040` to select eligible
repairs, then checks the actual database. Under one advisory lock and transaction it restores missing
account-profile schema and legacy-compatible handle ownership constraints, corrects the active grant
indexes to include makerspace, and reconciles provable earlier certification conversions. Existing
legacy handle references, correct schema objects and subsequent staff grant decisions are preserved.
Repair audits commit with the changes, and the updater prints the committed `SpaceWorks pre-1.0 repair:`
summaries before removing the migration service container. A reverse migration plan skips this hook.

**Explicit release rollback requires a clean database.** The updater takes the pre-update
watermarks and dump from the same PostgreSQL snapshot. With local writers fenced, it verifies the
watermarks before migrating and records a checkpoint after installer-owned changes and before reopening
writes. The live audit watermark, table census, row marks and committed write guard must agree with
the checkpoint. Unknown or unclassified tables block rollback. The known scheduler bookkeeping table
stays in the census, with its diagnostic writes ignored. The updater checks before and after
stopping writers. If it finds late activity, it restarts the current release and records the abort.
A clean rollback saves a separate pre-rollback dump, restores the pre-update database and host
configuration, rotates session authority and starts the prior pinned images under the host operation
lock. The automatic failed-update fallback can restart older images while retaining forward migrations.
See [database recovery](update-recovery.md) for operator steps.

**`ffprobe` in the backend image is source-built, pinned and bumped with releases (#222b).** `backend/Dockerfile` compiles a static, minimal `ffprobe` in the `ffprobe-build` stage from an FFmpeg release tarball pinned by `FFMPEG_VERSION` and verified by `FFMPEG_SHA256`, and copies only that binary to `/usr/local/bin/ffprobe`. The image must never `apt-get install ffmpeg` (or any `libav*`/`libxml2` consumer of it) again: that returned ~150 packages and the libxml2 critical finding. The configure line is `--disable-everything --disable-autodetect --disable-network` plus only the mov and matroska demuxers, the file and pipe protocols and the codec parsers; widening it needs the probe's `-format_whitelist`/`-protocol_whitelist` in `events/submissions/probing.py` and `probe_sandbox.py` to still match. Bump the version and checksum together on every release and record it in `docs/security/backend-image-cve-notes-0.12.0.md`; `tests/test_ffprobe_dockerfile_guard.py` pins these rules. There is no `ffmpeg` binary in the image, so nothing may probe for one.

**Django enforces the server-only default itself (#189 as revised by #191).** `config.control_plane_access.ControlPlaneReachMiddleware` runs before sessions and logins and answers a plain 404 for `/control`, `/control/*`, `/mfa/control/*` and `/mfa/reauth/*` unless `CONTROL_PLANE_PROXY` is true, the peer is loopback with no `X-Forwarded-For`/`X-Real-IP`/`Forwarded` header, or the request carries `X-SpaceWorks-Control-Tunnel: 1` from a private peer while `CONTROL_PLANE_TUNNEL=on` (set only by `docker/compose.control-tunnel.yml`). Only `control-tunnel-on.caddy` may stamp that header; the opt-in website route strips a client's copy. With the route off, `control-plane-false.caddy` and the website nginx answer 404 for the same paths instead of serving the SPA. `CONTROL_PLANE_PROXY=true` keeps the website route exactly as before (no forced migration). The superadmin, MFA, re-authentication and axes checks behind it never change.

**Every `/control/` write has a web console path or a host-only reason (#190).** `config/control_parity.py` is the list; host-only is limited to platform/server backup key rotation (and the platform-wide re-encryption after it), whole-platform restore, recovery commands (RLS sync, axes resets), and raw repair of plumbing rows no workflow owns. Console parity paths call the SAME services as the admin actions (`ip_rule_edits`, `staff_account_lifecycle`, `mfa_reset`, `key_request_decisions`, `subdomain_decisions`, `archive_requests`, `selfhost_move`), so the audit rows are the same; `via=console` tells them apart where the action records `via`.

**The parity follow-ups keep the same contract (r2-parity-followups, #190).** Platform SMS, push, WhatsApp and app-attestation credentials are edited through the SAME `/control/` ModelForms (`integrations/platform_credentials.py`), so validation, encryption at rest and the sender-reservation sync cannot drift; secrets are write-only (only `set` plus last-changed time and actor, read from the audit rows), and the audit row names changed FIELDS only. Provider tests (`platform.provider_test`) record the outcome, never the number or a provider body, and fail as typed `provider_not_configured` (409) / `provider_test_failed` (503). A space's key operations (`platform/spaces/<id>/keys*`) and capability purge (`.../capability-purge`) require the superadmin, recent re-authentication and a typed-back confirmation (the slug for keys, the capability key for a purge), name `makerspace_id` so the space's source gate applies, and call `rotation` / `publishable_keys` / `capability_purge` / `archive_reencrypt` unchanged. Archive re-encrypt and purge run as `backup.tasks_space_keys.space_archive_key_task`, tenant-resolved through `BackupArchive.makerspace_id` in `gate_policy`, with a short-lived cache entry for progress; the archive itself (no longer stale, or gone) is the durable outcome. Capability purge is deliberately not capability-gated: it acts only on a switch that is off. The Space Manager chat-template editor (`makerspace/<id>/chat-templates`) needs `MANAGE_MAKERSPACE` in that space through rbac, the same action as the chat rooms themselves, and writes the same `chat_template.saved`/`.deleted` rows.

**The control plane reaches the bundled proxy only by operator opt-in.** `CONTROL_PLANE_PROXY` (default
`false`) is the only switch that routes `/control`, `/control/*` and `/mfa/control/*` through Caddy or the
website nginx; `CONTROL_PLANE_TUNNEL_PORT` (default empty, TLS layer only) is the only
way to publish the `127.0.0.1` HTTPS tunnel listener. Rules that must not regress:
- Values fail closed. Caddy imports `control-plane-{$CONTROL_PLANE_PROXY}.caddy`, so anything but
  `true`/`false` is a missing file and Caddy will not start; the nginx generator
  (`frontend/docker-entrypoint.d/40-control-plane.sh`) exits non-zero and so does the container. Compose must
  always pass a non-empty value: a Caddy placeholder default applies only to an UNSET variable.
- The browser's authority is never rewritten: Caddy keeps the incoming `Host` (no `header_up Host` /
  `X-Forwarded-Host` on these routes) and nginx sends `$http_host`. The MFA challenge binds its origin to
  `scheme://Host`, and Django's CSRF origin check compares the same, so dropping the port breaks the tunnel.
- `CONTROL_PLANE_ALLOW_CIDRS` matches the socket peer only (Caddy `remote_ip`, nginx `$remote_addr`, no
  `trusted_proxies`/realip), so a forged `X-Forwarded-For` cannot pass it. Both proxies answer 403.
- The tunnel listener terminates real TLS (Caddy internal CA) so Secure cookies, `SECURE_SSL_REDIRECT` and
  CSRF behave as on the public domain, strips `Strict-Transport-Security`, and serves nothing but the control
  plane and `/static/`. Its overlay is selected only for TLS layers, and the wrapper refuses it on Docker
  Engine < 28 (older engines expose `127.0.0.1`-published ports to neighbouring hosts); enumerating the
  alternative topology records never consults the engine.
- `.env` changes to these keys are applied with `scripts/apply-settings.sh`, which holds the update lock and
  `operation.lock`, pins every running application container's image ID before refreshing records, never
  pulls, and refuses build/SaaS layers and API-only behind an own proxy (`api-edge` has no route).
- `apply-settings.sh --control-plane on|off` (driven by installer option 6 /
  `scripts/control-plane-settings.sh`) rewrites those keys only AFTER taking both locks, and its rollback runs
  before releasing them: restore `.env`, then (once applying started) `refresh_compose_config` and Compose up,
  so the topology records never keep the failed `.env`'s digest. `refresh_compose_config` must therefore
  fail on the first failed record write, not report only the last one.

**The H1 host marker is a process boundary, and PostgreSQL grants are a separate authority
boundary.** Every application-image start must enter through
`backend/scripts/spaceworks_entrypoint.py` with one explicit role: `backend`, `worker`, `beat`, `cron`,
`migrate`, or `management`. The root-owned, fsynced marker is mounted from the separate host-state
directory read-only; it must never live at another writable alias under `BACKUP_OPS_DIR`. Missing,
unreadable, malformed, unknown-version/state, or database-identity-mismatched markers refuse startup.
Candidate preparation/health markers must classify that identity as a non-routable sibling; all other
states require the active classification. Candidate capability decisions use the live topology proof below,
not the pointer string or marker database name by themselves.
Sibling allocation is a two-stage durable transition: the supervisor first invalidates every armed nonce
and fsyncs a `candidate-preparation` **intent** marker carrying operation identity but no database name or
OID; only then may it create and independently query the sibling. It invalidates every armed nonce again
before atomically replacing intent with the **bound** marker through file fsync, same-directory rename and
parent-directory fsync. An interrupted allocation always rewrites intent and requires a new proven-empty
sibling. A pre-existing database is never adopted because its name matches, including after a crash between
the bound rename and parent-directory fsync; a supervisor-owned sibling may be destroyed and recreated only
after its durable run-owner marker matches. Intent never waits, retries or upgrades at the consume seam.
The state matrix is exact: `normal` and `acknowledged-normal` admit all roles;
`candidate-preparation` admits only `migrate`; `candidate-health` lets only `backend` proceed to the
single-use capability seam; and `quarantined-after-cutover` admits only `backend`. Role refusal happens
before the capability socket is contacted.

**The consume-only Unix socket is the sole writable launch-capability channel.** The root supervisor derives
the complete record from the fsynced candidate-health marker and appends/fsyncs it in the private host
journal: restore ID, sibling name/OID, endpoint plus queried database UUID (and
`pg_control_system().system_identifier` when permitted), outer artifact digest, capture ID, a random nonce,
the allowed role and expiry. Neither that record nor its facts enter Compose environment or command
arguments, and the private journal/signing key are never mounted in an application container. The entrypoint
denies the role first, queries the live database identity, then submits exactly one `consume` request through
the root-owned socket. The server authenticates the local uid, re-reads marker and pointer generation, matches
every fact, appends/fsyncs `consumed`, and only then signs a short Ed25519 launch grant. The entrypoint verifies
that grant with the read-only public key and immediately `exec`s. A crash anywhere after consumption spends
the nonce; replacement requires explicit `rearm` under the host operation lock. Expiry, every marker or
pointer transition/rollback, and terminal operation invalidate all armed nonces before their effect. The
host may issue a launch grant only against a BOUND marker whose database identity is verified against the
container's live query; an intent or half-bound marker is an immediate refusal and cannot consume a nonce.
The identity is never inferred from the pointer, Compose environment or any container assertion. The
socket exposes no read/list/write-filesystem operation. This replaces—do not implement alongside it—Lane D's
superseded `capability.pending → capability.consumed` file-rename protocol.

**Host effects resume from one fsynced append-only run ledger under one host lock.** The supervisor acquires
`/var/lib/spaceworks/ops/operation.lock` before preflight on every new run and resume and retains the `flock`
until exit. The descriptor is close-on-exec and is never inherited by a Docker-launched process. Every effect
has an exact `{run_id, artifact_sha256, phase, state, attempt, started_at, finished_at, detail}` `begun` record
fsynced before it runs and a `done` record fsynced after it completes; resume selects the first phase without
`done`. An interrupted `database-restore` attempt can resume only against a different, proven-empty sibling.

**Lane D target restore is one ordered, fail-closed H1-supervised operation.** Static preflight is read-only
and independently proves artifact/build/schema/PostgreSQL/encryption/tenant facts, object capacity, approval
input, exact current/source/scratch/sibling identities, privilege probes, provider isolation, the complete
writer set and pointer CAS before allocation. It then persists the offline state, excludes every image
writer, obtains and re-reads any external scheduler's zero-active fence receipt, and only then allocates a
distinct empty non-routable sibling. Restore is exactly `pg_restore --exit-on-error --no-owner --no-acl`;
the child receives a scrubbed environment and a temporary mode-`0600` pgpass file, never a password in
argv, `PGPASSWORD`, the run ledger or the raised error;
the maintenance owner and narrow runtime grants are re-established before any Django target command.
Target state uses the distinct `target_import` recovery mode—never `enter_quarantine()`, because quarantine
invalidates imported passwords. Object writes are pre-ledgered as `created_by_this_run` or
`accepted_existing`; only the former may be rolled back. Activation order is immutable: verify, pointer CAS,
set NORMAL against the explicitly queried new identity and fsync away the host gate, start every writer and
prove its marker, then fsync the final ledger record while the supervisor still owns the lock. A completed
cutover on re-entry requires both the pointer tuple and target database marker to match its ledger record.
Missing recovery singleton rows and unknown recovery modes are routing-denied, never treated as NORMAL.

**The Lane E compound cutover coordinator was deleted in P1b (2026-10-27).** It only ever restored a
partial archive (one carrying sovereign slices); with the superadmin always on no such archive exists, and
`backup_control_preflight` refuses one before any effect. Whole-server restore uses the
[protected recovery launcher](backup-and-restore.md#disaster-restore-bundled-database).

**Every legacy `scripts/restore.sh` `pg_restore --no-owner --no-acl` is followed immediately by shared
role/grant reprovisioning before the next Django command.** This includes failure rollback, interrupted-run
rollback, the temporary diff database and final replacement. The grant-only bootstrap derives the target
database path inside the privileged container, carries no password in argv or `PGPASSWORD`, and suppresses
driver exception detail so a credential-bearing DSN cannot reach host logs. The existing mode-`0600` pgpass
contract remains mandatory for the Lane D subprocess adapter.

**External schedulers participate through durable provider control-plane state.** The D7 adapter invokes
idempotent `stop`, `fence`, `status`, `restart` and `readiness` operations with exact run/database/generation
tuples. Fence must prove all catalogued jobs disabled and zero active work, and resume must re-read the same
receipt. Restart/readiness must prove the new generation and database marker, exact job set/cadence, and no
old-generation dispatch. Local container state, the host marker and assumed credential propagation are not
scheduler receipts; a timeout or tuple conflict leaves the restore resumable behind its gates.

**Cloud interpolation state is initialized once, not borrowed from later shells.**
`scripts/init-cloud-environment.py init-from-current-environment` captures every variable referenced by the
Cloud Compose file from that one invocation, refuses missing required values, atomically fsyncs the private
static file plus H1 pointer, records only names/value digests, and requires `docker compose config` under a
scrubbed environment to reproduce the committed database URL. Later production Compose calls remain behind
the committed wrapper and its static/topology digest checks.

**The database pointer and generation are one authority record.** Bundled and Cloud Compose use the single
root-owned `/var/lib/spaceworks/ops/database-pointer.env`, written by file fsync, atomic same-directory rename,
then parent-directory fsync. Cloud layers it after `/etc/spaceworks/cloud.env`; bundled layers it after the
installer's static `.env`. `scripts/spaceworks-compose.sh` is the only supported production Compose launcher:
it validates owner/mode, scheduler declaration and recorded configuration digests; refuses unregistered file
or env overlays; unsets inherited `DATABASE_URL` and `SPACEWORKS_DB_POINTER_GENERATION`; and supplies static
environment first and the pointer last. External orchestrators must instead keep URL plus monotonic generation
in one versioned secret/config object and use store-native compare-and-swap on the expected version. A stale
version, non-monotonic generation, missing durability, incomplete writer rollout or unsafe sibling lifecycle
is refused.

**Database identity is queried deployment state, never inferred from the pointer.** Migration 0021 seeds the
immutable singleton in the active database. The readable-main artifact projection deliberately deletes that
row under the immutable-delete GUC, so a restored sibling must receive one new
`{database_uuid, run_id, artifact_sha256, capture_id, created_at}` row after restore and before admission.
Connection host/port/database/TLS trust identity plus the queried UUID is authoritative. PostgreSQL's system
identifier is corroboration only; inability to call `pg_control_system()` falls back to the UUID rather than
dropping server identity. A pointer comparison without the singleton is always refused.

Bundled databases use distinct maintenance and runtime identities. The application runtime role is a
non-owner without superuser, role/database creation, replication, or row-security bypass authority.
Entering candidate preparation writes the restrictive marker first, then makes that role `NOLOGIN`,
terminates its sessions, and revokes table/sequence writes; the maintenance owner remains the only writer.
Candidate health establishes read-only grants before marker admission; quarantine changes the marker first
because it does not widen the admitted role set, then restores runtime writes; worker readmission happens
only after writable grants. This ordering and the grant
boundary cover raw SQL and `docker exec` paths that never execute the image entrypoint. A topology whose
provider cannot establish and probe this split is unsupported, not degraded to an advisory process check.

That same split is the row-level security contract (lane L8): the runtime role must own no table, hold no BYPASSRLS and not be a superuser, or RLS runs report-only or inactive with a `/control/` warning and the app still starts (#128 C-25). `scripts/bundled-database-url.py` refuses a static env whose runtime user equals the maintenance owner. See "Row-level security backstop".

**Readiness remains reachable in quarantine and is bound to the host marker.** The readiness route is in
the recovery allowlist and verifies the live database name/OID and that no Django migration is pending.
The `candidate-backend` recovery profile has no normal `migrate` dependency. **The host marker is version 3
(P1b B2):** the E7/E9 reservation, database-fence and not-restored readiness declarations went with Lane E
and are no longer part of the marker. A version-2 marker is still read when all three of its lists are
empty (the only shape a v2 producer could write after P1b) and refused when any carries a fact;
`transition_host_orchestration` no longer takes `--readiness-json`.
An external scheduler is outside the image/marker boundary, so its topology must declare either the same
host gate or durable provider-control-plane disablement unless the marker is `normal` or
`acknowledged-normal`. The topology
validator refuses an external scheduler declaring neither; Lane D additionally refuses to run external
mode without the provider callback adapter and its durable fence/status contract.

**Ordinary image processes run unprivileged.** `backend/Dockerfile` creates uid 10001 `app`, uses `COPY --chown`
(a later `chown -R /app` would duplicate the whole tree into a second layer) and drops `USER app`
before ENTRYPOINT/CMD. The only bundled overrides are the short-lived root
`orchestration-init`/`orchestration-ready` services: they run the fixed bootstrap entrypoint to provision
database grants and the root-owned marker, expose no network service, and carry no arbitrary application
command. Do not put migrations, Django management commands, or a shell into those privileged services.
Two paths must stay writable and owned by `app`: `STATIC_ROOT`
(`/app/staticfiles`, written by the boot-time `collectstatic`) and `/var/lib/celery`. In **dev** the
`./backend` bind mount is owned by the host user, and `makemigrations` has to write into it, so
`docker-compose.dev.yml` sets `user: "${DEV_UID:-1000}:${DEV_GID:-1000}"` on `backend` only —
worker/beat stay on the image uid because they only ever write to `/var/lib/celery`.

**Celery beat must be given an explicit `--schedule`.** It otherwise drops its shelve in the CWD:
under the dev bind mount that wrote a **root-owned `celerybeat-schedule` into the repo working tree**,
and post-hardening `/app` is not writable at all. Both the base and prod compose point it at the
`celerybeat_data` named volume so last-run timestamps survive a restart (otherwise every periodic task
re-fires on boot).

**Never split a shell command across lines in a YAML folded scalar (`>`).** A more-indented line keeps
its newline instead of folding to a space, and a newline inside `sh -c` terminates the command. Splitting
gunicorn's flags one-per-line made it run bare — silently falling back to its **127.0.0.1** default while
each flag became a failing command. The killer detail: the healthcheck probes `localhost`, so the
container reported **healthy** while nginx got connection-refused and every request 502'd. Keep the whole
invocation on one line. A healthcheck that probes localhost cannot detect a localhost-only bind.

**`mc cors set` is unusable — CORS lives on the MinIO server.** Modern `mc` sends S3 XML and rejects the
JSON the compose file used to write ("decoding xml: EOF", exit 1). Because `backend` has
`depends_on: createbuckets: service_completed_successfully`, that exit-1 left backend and frontend stuck
in `Created` — **`setup.sh` could never bring the app up**. Origins are now set with
`MINIO_API_CORS_ALLOW_ORIGIN` (comma-separated) on the `minio` service, fed by `MINIO_CORS_ALLOWED_ORIGINS`;
`createbuckets` provisions buckets/policies only and runs under `set -e`. The old
`MINIO_CORS_ALLOWED_ORIGINS_JSON` is gone from compose, both installers and the docs.

**Browser-facing storage URLs must name the real host, never `localhost`.**
`AWS_S3_PUBLIC_ENDPOINT_URL` / `PUBLIC_IMAGE_BASE_URL` are baked into presigned evidence upload/view URLs
and every public image `src`. The compose default (`http://localhost:9000`) makes a deployment work only
from the server console and show broken images to everyone else, so `setup.sh` writes both
from the answered web address. The compose default is kept (not made `:?` required) so existing
deployments don't hard-break on upgrade.

**The bundled Redis is pinned, persistent and never evicts the broker (decision 339).** `redis` runs
`redis:${REDIS_IMAGE_TAG:-7.4.11-alpine}` with AOF (`--appendonly yes --appendfsync everysec`) on the
`redis_data` volume and `--maxmemory-policy volatile-lru` under `REDIS_MAXMEMORY`: cache keys all carry a TTL
and are evictable, the Celery queues carry none and are not. Never switch it to an `allkeys-*` policy while the
broker shares the instance, and never publish its port. `config/settings_redis.py` sets the broker's 6-hour
visibility timeout (with `acks_late`, Celery's 1-hour default re-runs a long backup on a second worker) and
verifies `rediss://` certificates unless the URL says otherwise.

**`.dockerignore` patterns are root-anchored.** A bare `__pycache__`/`*.pyc` does not match nested
directories — every `apps/*/__pycache__` was shipping inside the image. Nested patterns need `**/`.

**Production compose defaults that are not optional:** ordinary long-running services carry
`restart: unless-stopped` (via the `x-restart` anchor) or the stack does not survive a host reboot, and a
capped `json-file` `logging` block (via `x-logging`) or container logs fill the host disk. Third-party
images are pinned to a verified release tag — **verify a tag actually resolves before pinning it**
(the old `minio/mc` release tags did not match the epoch in the image's `release` label).
**Object storage is Silo (`pgsty/silo`), the maintained fork of the archived MinIO server.** One
pinned image (`SILO_IMAGE_TAG`) serves both the `minio` service and the `createbuckets` job, because
it bundles `mc`. Keep the `minio` service and `minio_data` volume names: renaming the volume orphans
every existing install's objects, and `http://minio:9000` is baked into endpoint settings. Verified
2026-10-13: Silo reads a MinIO `RELEASE.2025-09-07` volume as-is — buckets, object versions,
versioning and the public-read policy survive with no migration step.

**GHCR retention must protect the whole OCI graph, and must fail closed.** `docker/build-push-action`
leaves provenance attestations on by default, so every published tag is an OCI **index** whose
platform manifest and attestation manifest are separate, **untagged** GHCR package versions. A
retention rule that keeps versions by tag alone therefore deletes exactly those children and leaves
every tag dangling — `docker pull` then fails with `manifest unknown` for every tag while the tag
list still looks healthy, so the registry appears fine until someone installs. This happened: it is
why `scripts/ghcr-retention.py` exists and why the decision is digest-based. Two rules follow.
**First, a kept root protects its children**: discover them with
`docker buildx imagetools inspect --raw <image>@<digest>` and retain every digest in
`.manifests[]`. **Second, discovery failure vetoes deletion for that entire package** — treating an
inspection error as "this index has no children" reproduces the outage precisely, so the veto is not
caution, it is the invariant. The cleanup step is `continue-on-error: true`, which means a broken
implementation that silently stops deleting is invisible in CI; the fixture-driven tests in
`backend/tests/test_ghcr_retention.py` are the only thing that can catch it, and they cover both
directions — children survive, and genuinely stale versions are still deleted. `release.yml` runs
`scripts/verify-release-images.sh` after cleanup so a release that orphaned its own images fails at
the release rather than at the next person's install.

**GitHub Release history is PERMANENT, and so are the images of every published release** (owner decision
2026-09-03; images added by decision 2323, 2026-12-25). A whole-server backup restores only on the exact release that
made it, so deleting that release's image makes the backup useless. `promote-release/action.yml` passes every published
release to `ghcr-retention.py` as `--keep-version`, and deletes nothing when the release list is unreadable, empty or
cut off. Only images of builds that were never released are pruned.
`release.yml` used to keep only the current and immediately previous release, deleting every older
release *and its Git tag*. It no longer deletes either, and must not be changed back: a release row
and a tag cost nothing, while the history is the only record of what a given deployment was told to
install. The digest-based rules above still govern which unreleased images go. The one thing the release loop still computes is `previous_version`, taken from the first
listed tag that is not the current one: `ghcr-retention.py` needs it to keep the previous version's
images so the installer's rollback-to-previous-release path has something to fall back to. Deleting
releases would therefore not just lose history, it would eventually strand that rollback.

**Cloud-completeness rules (lane `cloud`, 2026-10-09).**

- **Internal plain-HTTP probes are exempt from the HTTPS redirect.** `SECURE_REDIRECT_EXEMPT`
  covers `/api/v1/health/`, `/api/v1/internal/` and `/api/v1/metrics/`. The TLS, SaaS and cloud
  stacks set `ENABLE_HTTPS=true`, and the compose healthchecks, Caddy's on-demand TLS ask and
  Prometheus all reach the backend port over plain HTTP. A 301 to `https://` there is a failure,
  not an upgrade: the backend never reports healthy and no custom-domain certificate is ever
  issued. Proxied browser traffic is already marked secure, so it is unaffected.
- **A secret read from a request header is compared with `constant_time_compare`, or as bytes.**
  `hmac.compare_digest(str, str)` raises `TypeError` on any non-ASCII character, so a stranger
  could turn the cron, Telegram-webhook or Razorpay 403/400 into a 500 at will.
- **Under Compose, a variable reaches Django only through an explicit `environment:` entry.**
  No service uses `env_file`. That is why `METRICS_TOKEN` and `SENTRY_*` were documented but
  inert until they were passed through.
- **`docs/environment-reference.md` lists every `ENV_SURFACE` name.**
  `tests/test_environment_reference_drift.py` holds it complete in both directions.
- **`/control/` edits to platform integration settings write an audit row.**
  `config/admin_audit.AuditedControlChangeMixin` covers the platform email, SMS, push, social,
  login-method and OIDC settings. The row's metadata names the changed fields and never
  their values.
- **The social-settings API and the `/control/` form share one lockout predicate.** It is
  `social_lockout.disabling_lockout_message`, so the API cannot clear a provider that the form
  would refuse to clear.
- **Production release deployment stays on the host.** The release workflow optionally runs the installed
  updater on `[self-hosted, spaceworks-prod]`, after image/release publication, only on main with
  `SPACEWORKS_DEPLOY=true`. The job has no checkout or action steps and passes the exact release through
  `--version`; manual updates may select the newest published main release. Both validate releases in
  `SPACEWORKS_REPOSITORY` and hold the portable update lock before backup/pull/deployment.
  `.spaceworks-version` advances only after readiness. Failed deployment attempts image rollback;
  forward database migrations remain applied and SQL backup restoration is an operator decision.
  Runner installation defaults to No, supports Linux/systemd only, and requires all external-contributor
  workflow approvals plus repository/workflow restrictions: Docker access is effectively root.
  See `docs/self-hosting.md#security` for the required operator settings.


- **One installer, one signed release (decision 232).** The curl installer is `scripts/installer/standalone-install.sh`,
  published as the release asset `install.sh`; `scripts/release-assets.sh` builds the four files a release carries
  (`install.sh`, the deploy bundle `spaceworks-<version>.tar.gz`, `release.json`, `SHA256SUMS`) and the release
  workflow adds a keyless cosign signature of `SHA256SUMS` (`SHA256SUMS.sig`, `SHA256SUMS.pem`). The installer always
  checks the bundle against `SHA256SUMS`; when `cosign` is present it also verifies the signature against this
  repository's release workflow identity and refuses a release whose signature assets are missing. The whole script body
  runs inside `main()`, so a download cut short never executes half a script. Installs live in `SPACEWORKS_DIR`
  (default `/opt/spaceworks`); a re-run over an existing install is an update and only moves forward. Operator view:
  [install-and-update.md](install-and-update.md).
- **Hybrid hosting: every component is a separate, local-by-default choice (decision 239).** The database, Redis, file
  storage and email can each be bundled or outside, independently, and the website can be on this server, elsewhere or
  absent (API-only). The choice is recorded as `SPACEWORKS_DATABASE`, `SPACEWORKS_REDIS` and `SPACEWORKS_STORAGE`
  (`bundled` or `external`) and applied with the matching Compose overlay in `docker/` (`compose.external-db.yml`,
  `compose.external-redis.yml`, `compose.external-storage.yml`, `compose.api-only.yml`). Every outside service is
  probed before anything starts (`scripts/installer/outside-checks.sh`, `probe-external.py`). An outside database must
  be empty on first install, is reached through a direct or session connection (a transaction pooler is refused because
  of advisory locks, migrations and `pg_dump`), and the running services never receive the owner login. Storage carries
  a capability profile (`limited` or `full`) and the application never treats a limited store as the stronger kind.
  Backup, restore and tenant migration must keep working against an outside database with a client whose major version
  matches the server. Operator view: **Hybrid setup** in [install-and-update.md](install-and-update.md).
- **The backend image base is a build choice, Ubuntu 24.04 by default (decision 262).** `backend/Dockerfile` takes
  `BASE_OS=ubuntu-noble|debian-trixie|debian-forky`; the published image uses `ubuntu-noble`. Changing the default or
  adding a base needs the same Trivy scan and smoke checks recorded in
  [backend-image-cve-notes-0.12.0.md](security/backend-image-cve-notes-0.12.0.md). The PostgreSQL client apt source is
  derived from the base's codename, so a new base must have a PGDG suite.

## Addressed messaging channels

Canonical `NotificationEnvelope`/`NotificationDelivery` and `ChannelConfiguration`
own addressed sending. Old addressed enqueue/worker APIs are inert shims;
`MakerspaceMessagingSettings`, `WhatsAppTemplateBinding` and `MessagingDelivery` remain
for historical conversion/import compatibility until separately approved retirement.
Duplicate settings/template writes return 503 before routing reconciliation, then 410
with canonical API guidance. Retain historical migrations, including `0035_messaging_tenant_tie`.

SMS and WhatsApp address a verified person, never a room destination. Their independent
`sms` and `whatsapp` modules and matrix cells default off and never fall through to
`mobile.push`. Consent settings and recipient extraction live in core integrations,
including when `notifications` is off or tombstoned; disabling the optional inbox must
not disable consented SMS/WhatsApp. Inbox imports shared identity/owner selection without
changing its own feature/in_app gates, recipient behavior or member-wording precedence.
Member consent and delivery require `integrations.messaging.ties.has_tenant_tie`: a
non-revoked local membership or ownership of an existing tenant hardware request/direct
loan, booking, event registration, machine-service request or payment. Account-only owners
qualify. Ties are derived from current authenticated ownership, never consent history or
free-text contact fields. Inactive, restricted, suspended, deletion-pending, retired/stub
and platform accounts (including global superadmins) are excluded from the member audience.
A revoked local membership wins over old owned rows. Membership `receives_notifications`
opt-out still wins at delivery; account-only owners use the consent ledger, STOP suppression
and optional personal preferences. Staff recipients require their separate active local
staff identity, membership and role/source authority. Preferences never grant recipient authority.

Own sender configuration takes precedence, including partial, broken or unreadable credentials
(which make the channel unavailable rather than falling back). Platform notification sending
requires both the platform operator's channel switch and the tenant's `use_platform_sender`,
initially off. Provider ownership is reserved by a unique non-secret sender key. Configuration
generation, sender identity and credential version are snapshotted; rotation invalidates queued
authority. Ownership and callback credential versions are separate; rotation retires the previous
version, callbacks accept retired secrets for fourteen days, and the scheduler then wipes secrets
while retaining identity/version history. Conflicting imported senders remain under `activation_hold`
until explicitly reviewed. Tenant secrets are write-only in the API and absent from `/control/`.
Writing or clearing them (a channel-settings PATCH carrying `credentials`, including `{}`, and every
Mattermost/Discord installation POST) requires `require_recent_reauth` (ten-minute, session-bound
step-up, 403 `recent_reauth_required`), exactly as payment credential writes do; non-secret toggles
(`enabled`, `personal_enabled`, quotas, templates, `use_platform_sender`, ...) need no step-up.
The superadmin's global authority applies in every servable space; explicit local role authority
still applies to everyone else. Control-plane tenant display contains only configuration/effective-source state.

Consent is an append-only per-tenant/account/channel ledger. Live SMS consent requires the latest
row by id to be opted_in, with its encrypted phone snapshot AND verification timestamp matching
User, and its sender/configuration generation matching current configuration. Phone A -> B -> A
never resurrects consent after reverification; verification/login is not subscription. SMS opt-in
requires verification; opt-out does not require new phone proof. WhatsApp uses a separate signed
matching inbound endpoint proof; an SMS toggle cannot establish it. A delayed proof cannot lift a
newer STOP. Writes lock User, serializing identity changes and account departure. Database triggers
allow only mapped phone maintenance under the existing registered `app.pii_fence_operation`, and
DELETE under `app.allow_immutable_delete`; the purge flag never authorizes history UPDATEs.
Archive appends account_archive opted_out rows; purge deletes consent and addressed deliveries.
Account cleanup matches User IDs, never shared contacts, preserving other accounts' history and
global physical protection. Portable consent is inert (opted_out); imported configuration conveys
no authority and imported template bindings are inactive/reviewable pending provider review.

Suppressions are deployment-keyed phone/provider-alias HMACs, scoped to channel + physical sender,
never User ids. Suppressions explicitly record phone/alias kind so unmapped alias STOPs can be
queried without guessing from a digest. Each delivery snapshots the addressed phone HMAC for late
callbacks, even after User changes phone. STOP and provider opt-out commit durably with authenticated,
encrypted, deduplicated `NotificationIngress` before acknowledgement, including disabled/frozen
tenants; storage/protection failure returns an error for provider retry. Uncorrelated opt-out creates
a sender-wide hold. Inbound START never grants consent or lifts suppression. Explicit in-app
re-consent lifts only the resolved sender's current phone protection and mapped alias suppressions,
recording all lifted IDs. Shared sender protection survives tenant/channel purge; the other channel
and OTP remain independent.

WhatsApp's BSUID correlation barrier uses probing/confirmed/blocked and alias_known. A sender/phone
may submit only one logical probe before verified identity correlation, across tenants sharing a
platform sender. Other deliveries defer without spending attempts and expire after 72 hours without
confirmation. A new unmapped alias STOP blocks correlations whose alias is unknown; in-app re-consent
resets only blocked rows. Every operation affecting whether an alias STOP is matchable takes
`lock_whatsapp_sender(sender_key)` before row locks: unmapped STOP, probe claim, verified
confirmation and blocked-row re-consent reset. This transaction-scoped PostgreSQL advisory lock
bounds exposure to one logical probe even with concurrent deliveries or missing callbacks.
Definitive provider non-acceptance releases a probing reservation so repaired credentials or a later
delivery can probe again; ambiguous outcomes and confirmed/blocked rows never do. An ambiguous
probe is never resubmitted, including after a worker crashes with an expired probe lease. Ambiguous
ordinary sends also remain held until evidence resolves the outcome.

Source adapters supply reviewed scalar feature/event/audience projections plus source ID and
revision. Contacts, free text, notes, remarks, private bodies and public/bearer tokens or links are
excluded from that projection; deliveries store no recipient phone or message body. Templates are
provider-approved and validated against the reviewed schema. Lifecycle Meta BODY variables use
positional text parameters constrained to approved keys and the current WABA; changing WABA requires
binding review. Browser writes cannot approve a template. Canonical payment-document media bindings
retain their private, short-lived provider-fetch grants. Authenticated inbound opens the WhatsApp
24-hour session window; exactly 24 hours and future timestamps are outside it. Replayed ingress uses
its original inbound time. Provider errors store closed-vocabulary codes only, never response text.

OTP remains platform-only on its original bool transport. Notification SMS requires a distinct
platform notification number; tenants may use neither the OTP AccountSid nor its number. The two
numbers must not share a Twilio Messaging Service. SMS estimates count GSM-7 extension septets and
UCS-2 UTF-16 units, use conservative 152/66 multipart limits, and cap at three segments using ASCII
'...' followed by a recount. Provider-billed segments remain separate from estimates.

Eligibility is read-only and runs both at enqueue and just before submission: servability,
channel module, feature/matrix, account/tenant tie, current domain source and scope, recipient
authority/reach, optional personal preference, verified phone or channel-specific endpoint proof,
live consent, resolved sender, suppression and approved audience binding. Deleted/moved sources
skip as source_changed; absent or revoked tenant ties skip as no_tenant_tie. Historical
no_membership outcomes remain readable in analytics. Diagnostic tests require settings authority
and target only the caller's own verified/consented phone; settings authority authorizes that test
recipient, while the selected event must still pass feature/matrix gates, consent and sender
protections. Staff SMS consent uses the same core own-account endpoints and the person's own verified
phone; a staff role adds no separate account to verify. Platform accounts cannot grant tenant consent. Explicit canonical channel
enables lift the same account/category/channel's legacy false preference in the same transaction;
conversion never clears an opt-out.

A source-backed envelope deduplication key and one channel leg per intent prevent duplicate
lifecycle fan-out. Quota reservation records quota_reserved_at exactly once; retries, duplicate
enqueue, replay and crash recovery never spend again. Managed sms/whatsapp limits count logical
messages, including eligible caller-only diagnostics. Canonical claims use short locking transactions
and a four-attempt budget; only explicit provider rejections may retry. Expired addressed leases and
ambiguous outcomes become held. Per-device push additionally fences completion by its UUID token.
Accepted means provider acceptance, not delivery. Progress rank is monotonic: acceptance never
lowers observed webhook progress, delivered/read evidence wins over failure in either arrival order,
and failed_at records every observed failure. Provider timestamps are never invented.

Tenant mutations acquire the shared cutover boundary and tenant source gate, reusing any existing
same-tenant boundary. Follow the shared lock hierarchy, including PII fencing before the sender
lock where required. Callback event rows precede delivery rows. Dedicated boundary connections
span provider I/O outside the application SQL transaction. Sender-only inbound protection commits
before optional gated tenant updates. Signed Meta references bind
configuration/generation/delivery/attempt. Exact sender/provider/tenant/generation/attempt mappings
and fingerprints constrain replay. Callback correlation uses the submitted phone hash and provider
message ID or echoed delivery ID and immutable mappings, never the user's later phone. Alias
confirmation is atomic with its mapping; phone-only confirmation requires no unmapped alias suppression.

Twilio callbacks admit form bodies only and validate every repeated parameter using the official
validator ordering and URL-port variants, plus AccountSid/sender-number binding. StatusCallback
includes #rc=5&rp=5xx,ct,rt; its fragment is excluded from verification. Meta validates the raw-body
HMAC and ignores foreign phone_number_id entries. Verification tries active credentials before
versions retired within 14 days; old secrets are then wiped. Ingress commits a minimal durable event
before processing; DB failures return 500. Early callbacks retry. Status writes hold the tenant
source gate but ignore module switches; sender-level STOP/alias protection is never abandoned.
21610 suppresses provider_opt_out; invalid-number errors suppress permanent_failure. Template
failures record template_rejected, never provider text. Twilio error protection and its server-owned
inbox payload marker commit together BEFORE the gated status transaction. The hashed status recipient
also protects early callbacks before delivery correlation. Status retries never replay that protection
after re-consent.

Beat and `run_scheduled_tasks` recover the canonical outbox, per-device push and durable ingress;
`messaging-recovery` recovers receipts, never the retired send loop. Replay uses original
receipt/provider time, never recovery time. Unresolved receipts back off and remain held; recovery
never retries a held send to discover its outcome.

Canonical retention is `integrations/notification_retention.py`, run hourly as
`canonical-messaging-retention` by both beat and `run_scheduled_tasks`; it is core, so it
runs with `notifications` tombstoned. Under the shared cutover lock it deletes, per tenant
inside the skip-and-count source-gate fan-out, sms/whatsapp/native_push
`NotificationDelivery` legs by derived status from `created_at`: 365 days when failed
without delivered/read evidence (or a push leg with a failed device child), otherwise 90 days
for accepted/sent/delivered/read/skipped. A leg is kept while retrying, held, retryable or
leased, while its envelope is unprocessed, while any push child is pending/sending/held,
while it is the probe of a `probing` correlation, while a media grant references it, while
any unprocessed receipt exists for its channel/sender, and while an sms/whatsapp leg with a
provider ID lacks its exact non-ambiguous `NotificationProviderReference` (the permanent
reference settles late callbacks for deleted legs). Push legs are skipped entirely when the
inbox app is not installed. `NotificationIngress` receipts are deleted deployment-wide only
when processed, protection-applied and processed more than 30 days ago; pending/held
receipts are never deleted. Until `NotificationCutover.reconciled_at` is set, no delivery or
receipt that is the canonical target of a `NotificationLegacyMapping` is deleted. Envelopes,
mappings, provider references, suppressions, aliases, correlations, consent, credential
versions and every frozen legacy table (`MessagingDelivery`, `MessagingWebhookEvent`, ...)
are never pruned by it. Communications reporting is read-only over canonical delivery facts
and immutable legacy mappings; email and push are counted once from physical/device ledgers.
Held sends, held ingress and original abandoned-receipt cohorts remain distinct. Reporting never
replays, activates or dispatches work.

Destructive integrations `0043` remains unsupplied until original mappings, push dispositions,
suppression/STOP replay and cross-lane sign-offs are verified; sending activation is an independent
explicit operator checkpoint on every upgraded deployment. Only integrations
`0046_fresh_install_sending` may activate without it, and only on a fresh install: no
`Makerspace`, at most one account and that one a superuser, no integrations notification history,
and an untouched receipt-only gate. It records `_install_branch` (`fresh_install_active` or
`upgrade_held`) in the cutover snapshot and logs it; a gate already reconciled or activated is never
touched. Do not widen that freshness test, and never let a populated database take the fresh branch. Old signed webhook URLs remain compatibility ingress throughout that
period. Follow [the rollout guide](notification-reconciliation-rollout.md) and
[operator setup and versioned routes](messaging-channels.md), rather than running
expand/convert/retire unattended.

## Public pages, shared handles and owner builders

Member, makerspace and global organization names share `PublicHandle` and its lowercase namespace,
owner checks, name locks and 30-day cooldown/reservation rules. Existing member detail, activity and
share APIs remain member-only. The universal resolver returns a live typed target; an unpublished
page or withdrawn consent is the same 404 as an unknown handle. Retired names recheck the current
owner and return temporary no-store redirects. No migration automatically claims a slug or publishes.

Makerspaces require `public_site_enabled`, canonical servability and a published revision.
Directory/sitemap inclusion keeps its existing separate visibility rule (`hidden_from_central_directory`). Organizations require active status and explicit profile consent,
independently of discoverability. Their pages, history, quota, assets and creator attribution are
deployment-global. A tenant link cannot export, purge or assign ownership of that global content.

The owner edits: active local staff with the fixed Space Manager identity for a makerspace; an
active organization profile governor for an organization; the existing exact event editorial/schedule
permissions for an event or series. Platform accounts are excluded from page editing, except the
platform superadmin on a makerspace's own page and its events' websites (owner decision #115). Delegated
account admission is not an authority grant. Pre-auth claim sessions never edit pages. All tenant
writers repeat the source fence and owner authority under locks; global organization writers select
no tenant and do not inherit a linked tenant's source freeze. Organization editors use platform
staff origins. GET of an empty editor creates no page; versioned save appends a draft, and explicit
publication selects the saved complete revision. Preview cannot publish.

Event `/e/<public_token>` resolves the venue, never an organizer's linked tenant. Basic public-event
gates apply even without an enhanced website. Existing event routes remain authoritative. EventPage
working content, selected draft and released snapshot are separate. Public programme reads and
images use the released snapshot with its frozen UTC anchor. Effective inherited occurrences must
fit that snapshot as well as working sessions; editing/removing a draft cannot evade a retained
publication's window. Page-owned session UUIDs and permanent slug aliases prevent reuse from
retargeting operational delays. Delay can update publication without publishing pending editorial
content; supplied identity/revision preconditions retain the frozen HTTP compatibility contract.

Both Host and browser Origin (or Referer) constrain public reads. Unknown or ambiguous hosts fail
closed. A verified tenant host can resolve only its tenant's maker/member handles and venue events.
New global organization pages, collections and gated assets require a platform Host; recognized
tenant browser origins remain allowed on the platform read host. Legacy organization read APIs
keep explicit global compatibility admission. New API-client page reads require `public:read` or
`public:*`, with no implicit `legacy:v1` admission. A tagged global handle success is distinct from
an unresolved tenant. Editor identity and public visibility are still checked after client admission.

Organization collections query live organizer attribution across venues, not only organization-linked
spaces. Linked-space cards retain directory gates. Upcoming events remain published/public/not ended;
the past archive is a minimal separate card projection with no registration CTA, website image or
expired website link. Public team entries use typed profile slots and current consent, never stored
member-name fallbacks. Inventory stats expose only the already-public exact-count subset. Member
counts and location require their own explicit opt-ins; presence geofences never become public maps.

Builder documents use bounded, validated sections and restricted Markdown; new links require HTTPS.
Legacy event prose can retain only the versioned escaped-literal mode. Current-reference private
asset streams repeat live visibility and origin checks with no-store; retained history alone grants
no public image access. All saved revisions pin their images. Makerspace/event bytes use tenant
quota; organizations have an independent 100,000,000-byte/50-asset allowance, including pending
deletions. Purge enlists exact owned keys before deleting rows. Retryable cleanup deletes staging
and final versions, then releases quota once; the module purge's legacy accounting skips those keys.
Organization content and foreign-hosted organizers survive tenant or Events purge.

Portable import omits exactly four nullable pointer edges from insertion ordering: draft/published
on MakerspacePublicPage and EventPage. Shell insertion uses NULL pointers; checked post-insert fixups
restore only the mapped draft. Other cycles still fail. Publication, EventPage release and member
count/location disclosure reset; namespace conflicts drop the incoming claim, never overwrite a
target. Global organization models and retired reservations remain deployment-only. Deployment
backup preserves IDs and publication; organization member-reference slots survive tenant exclusion
with a nullable profile link. Creator User references remain in the deployment component.

Database restore cannot rely on deferred triggers retroactively validating copied rows.
`backup/public_page_verification.py` independently checks pointer ownership, exact reference slots,
private-byte ownership, working/draft agreement, released/inherited windows and quota accounting
before normal restore validation, compound catalog verification or a slice's verified checkpoint.
Invalid state refuses the checkpoint. Semantic checks also run on readable-main/reconstruction
databases, use the candidate alias throughout and remain available with Events tombstoned.

All state changes emit summary-only audit records; no revision body or secret URL belongs in audit
metadata. The closed page `finish` wrapper action vocabulary is scanned; staff projection redacts its
dynamic metadata. Deleted revision/page identifiers are inert provenance. Crawler rewrites dispatch
handles to `/share/pages/` and short events to `/share/e/`, preserving legacy event/booking routes.
`e` is reserved in every route snapshot. Sharing uses ordinary canonical-URL QR codes, never inventory
QR rows. Public responses are no-store and draft previews are private/noindex.

Everything uses the Space Works theme, CSS-variable light/dark tokens, existing layouts/AppShell,
Gilroy ExtraBold headings, Outfit text, one Unbounded accent and lucide icons. Published cover/palette overrides precede
legacy owner artwork/theme; inherit preserves legacy values and explicit none removes a cover.
Brand seed choices go through accessible token derivation and never recolor fixed focus/status/staff
tokens. No new makerspace-page, organization or hackathon module key is introduced.

## Explicit managed and free deployment boundaries (cloud integration)

Missing selectors remain host/full. Managed privilege mode and product classification are separate inputs.
Free requires managed and never applies its resource restrictions under full. Full has no tick route/schema.
A managed binding is immutable and omitted from restored/portable tenant state; source identity cannot admit
another deployment as normal. Recovery admission is uncached. An active boundary retains its original
generation/physical session; only a new boundary acknowledges a successfully resumed generation.
Direct/session transport retains advisory locks; transaction pooling is unsupported. Maintenance secrets belong
only to finite qualified jobs. Shared libpq subprocesses use private temporary passfiles, never PGPASSWORD.

Managed deployment/compound backup, restore/cutover/slice-merge controls refuse before effects. Ordinary tenant
archives remain archive-and-purge custody records with no restore reader. Provider PITR/object durability,
portable recovery and H1 recovery are separate guarantees. Unversioned managed capture needs complete durable
writer/presign drain and reconciliation. Unknown writers/lost lock connections abort; age is not proof.

Storage identity/history floors survive credential rotation and cannot be reset/deleted to bypass migration.
POST can enforce upload-time byte ranges; PUT validates at finalization. New public-image staging is private;
legacy locators remain until drained. Promotion is create-only; accepted evidence rows remain immutable.
Provider configuration uses API_CLIENT_ENC_KEY and is write-only in API/admin. Free account-wide mail receipts
survive log/tenant deletion; uncertain acceptance remains charged until independent reconciliation proves otherwise.

Forwarded host requires independent ingress restriction, exact upstream Host and proxy-chain validation.
Tenant projections omit infrastructure identities and global/provider totals. Unknown usage is never zero.
Current implementation/acceptance limitations are explicit in the cloud guides and integration report.

Managed staging identity/owner/attempt/digest/expiry fields and selected slots are SQL-guarded; late-delete
receipts remain permanent and continue reconciling old storage identities after an audited empty-bucket
handoff. A writer holds its physical session lock before its boundary commits. Capture recovery proves
the global owner is gone, every writer lock is free and the provider-qualified transfer horizon has
drained; age alone proves none of those facts. Presigns are journalled before signature generation.
Unknown provider acceptance remains charged across new mail attempt keys. Only evidence-backed supervised
reconciliation may release it. Full never consults free accounting caps or free input limits.

## Member cards, ID programmes and event cards (release 2 L3)

- **One card engine.** `apps/card_designs` owns every card and ticket layout (CardDesignDocument v2:
  front/back sides, ≤ 40 layers each, ≤ 256 KB), rendering (`rendering.py` PDF, `raster.py` PNG),
  bulk jobs and the public check. Holder kinds plug in through `holders.register` (`member_card`,
  `programme_card`, `event_card`); no domain renders a card any other way. The old
  `makerspaces/member_card_printing.py` is gone.
- **Design resolution is most-specific-first and reads only published documents**: member cards use
  title → plan → space default; programmes their own design; event cards the event's; tickets ticket
  type → event → organisation library. An unpublished design never prints — cards fall back to the
  built-in template until a publish. Saves are compare-and-swap on `revision` (409 on a stale save).
- **Approval at four levels** (space, organisation, programme, event; most specific wins). Member-card
  designs default to approval required, event designs to none. `APPROVE_CARD_DESIGNS` is implied by
  `MANAGE_MAKERSPACE`; approvers are always host-space approvers. A draft saves with unreadable text
  (the designer warns); **publish and submit refuse any text under 4.5:1 contrast** unless the design is
  black-and-white.
- **QR layers are never decorative**: ≥ 18 mm on CR stocks (20 mm otherwise), opacity 100, right-angle
  rotation only. The desk QR (member cards) is a bare random code; **it never appears on the public check
  page**. Tickets carry exactly one QR, the registration's check-in payload.
- **Public check `/verify/c/<token>`**: 43-character random tokens, one live per card, retired on
  reissue, revoke, rotation or expiry. Every hidden case answers the same 404; responses carry
  `no-store`, `noindex`, `no-referrer`, `nosniff`; throttle `card_verify`. It shows valid / expired /
  revoked, issuer, label, number and valid-until; **the holder's name and photo only with their
  opt-in**, never extras. `/verify/` is reserved as a handle and disallowed in robots.
- **A scan only identifies (Q-I10).** The door scan (`admin-event-card-scan`, needs events + check-in)
  and the desk presence check-in record the staff member as the actor; a card never signs anyone in.
- **Extras (blood group, emergency contact) are holder-only**: encrypted in `CardHolderExtras`, printed
  on the holder's own card and shown to them; organisers see them only behind
  `EventCardSettings.extras_visible_to_organizers` plus `require_pii_access`. Deleted on revoke.
- **Card files stay private.** Uploaded artwork (`CardDesignAsset`), photos and job results go through
  the staging → final presign; final keys are never client-writable. Bulk results are kept 7 days
  (Q-I1) then purged; a result link is the requester's only (superadmin needs `require_pii_access`).
  **Decision 314(c), the eraser adapter and bulk photo upload:** `cards.photo_cutout` off = 404 on every cut-out route
  and no UI; the provider contract (`card_designs/image_adapter/`, v1, HMAC-signed) is the ONLY outbound path for a
  photo, a space-level provider must be public https, secrets are write-only and encrypted, and no provider address or
  secret is ever audited. A cut-out (`CardPhotoCutout`) is a derived private object under `card-cutouts/`, valid only
  while `source_key` equals the card's current photo, never replaces the original, and is released by `post_delete`
  (so a card, account or tenant purge removes the object). `photo_cutout_jobs_monthly` refuses only a NEW job. A bulk
  batch needs the staff confirmation that the holders agreed, re-checks the creator's authority at every apply chunk,
  attaches only through `replace_photo_bytes` / `attach_bytes`, keeps its files 7 days at most, and never travels in a
  dump. Photo clean-up runs on this server (u2netp via onnxruntime) and deletes the original only when the
  holder accepts the result (Q-I3).
- **Fonts never load from Google in the browser.** The catalogue manifest lists the Google Fonts
  families; the server fetches a family into private storage (`CARD_FONT_DOWNLOADS_ENABLED`) and the
  designer loads the bytes through the authenticated design route. The `"Gilroy"` token (bundled as
  Outfit static files), Unbounded and Noto are bundled.
- **No fee on any ID card (C-20).** No card route raises a charge.
- **Barcodes follow the two-codes rule (r2-idcards-best).** A `barcode` layer is Code128 of either the
  printed number or the DESK code (the same staff-only payload as the desk QR, for USB scanners at the
  desk). It never encodes the public check token, needs ≥ 30 mm (number) / ≥ 75 mm (desk) × 6 mm, full
  opacity and right-angle rotation, and prints nothing when the card has no such code.
- **Version history is append-only; restore makes a new draft.** `CardDesignRevision` rows are never
  rewritten; `history.restore` saves the old document as a new revision through the normal
  compare-and-swap save (audited `card_design.restored`) and never publishes.
- **Previews with real people are bounded and audited.** "Preview as" offers only live cards the design
  itself prints (`holder_samples`), withholds the opt-in extras and needs a PII window for a superadmin
  (`card_design.previewed_as_holder`). The sheet preview renders at most one sheet in the request
  (throttle `card_render`), stores nothing and audits counts only (`card_job.previewed`); every real
  bulk output is still a `CardJob`.
- **The calibration sheet carries no person's data** (fixed test string in both codes).
- **Templates ship light and dark and are two-sided.** Dark recolours only text sitting on the card
  background (contrast re-checked on save); names wrap to two lines before shrinking, values shrink to
  60 % on one line and then end with an ellipsis, so one long name never fails a bulk job.
- **Approval levels are written only by the host space's settings authority** (gap lane, #136):
  `admin-card-approval-levels` sets the space and organisation levels for both groups; programme and
  event levels live on the programme and the event. `null` clears a level so it inherits again. An
  organisation governor never writes the organisation level (it overrides the space).
- **Photos are cropped in the browser before upload** and staff may set a holder's photo only after
  confirming the holder agreed (`holder_consented`, audited `card.photo_set_by_staff`); the staging →
  final rule is unchanged. The holder's printed-card view (`member-card-face`) and font route serve only
  the holder's own live card; extras appear there only when the holder opted in.
- **Card email format is the holder's choice** (`email_format` pdf | png on each card kind). PNG
  attachments are allowed only for the email-only `card_designs.card` source; chat media stay PDF-only.
- **Programme join prefill is opt-in** (`public-id-programme-prefill`): it reads only the signed-in
  owner's non-sensitive Saved details for mapped questions, returns `no-store`, and stores nothing.
- **Lifecycle**: event cards are issued automatically by reconcile (on publish, on "issue now", every
  15 minutes) and expire the day after the event ends (Q-I6); programme holders need no host-space
  membership (Q-I7); a "new photo" request keeps the card valid with one reminder after 7 days (Q-I4).
- **Tokens, wallet passes, extras, jobs and fonts are omitted from exports and tenant moves**; tokens
  re-mint after a move. Designs, cards and programmes travel.
- **Wallet-pass signing credentials (decision 223(l)) are write-only and never travel.** A space's own
  (`MakerspaceWalletCredentials`) wins over the platform's (`PlatformWalletCredentials`, superadmin), which
  wins over the deployment `WALLET_*` files; none = the feature is off and nothing is shown. Secrets are Fernet-
  encrypted, never returned (only configured/fingerprint/expiry), never exported or carried by a tenant move,
  and every save, rotation and removal is audited with the public fingerprint only. A guest-pass wallet pass is
  static (expiry, no update service); its QR is an HMAC token resolved against the live `GuestPass`, so
  revoking the pass stops it scanning.

### Google Sheets import source (release 2 L13)

- **Read-only, public-only outbound fetch.** `admin_api/import_sources_sheets.py` is the only code that
  contacts Google Sheets. It accepts `https://docs.google.com/spreadsheets/...` links only, rewrites them
  to the CSV export, and follows a redirect only to `docs.google.com` or `*.googleusercontent.com` over
  HTTPS on 443; a redirect to `accounts.google.com` is `sheet_not_public`, any other host is refused.
  No OAuth, no Google credential, no cookies (cleared every hop), no proxy or netrc (`trust_env=False`).
- **SSRF guard with a pinned connection.** Every hop's host is resolved and refused unless every answer
  is a global address (loopback, private, link-local, reserved and IPv4-mapped private all refuse); the
  request then goes to the checked IP with the real `Host` and SNI, so TLS still verifies the name.
- **Bounded.** Connect 5 s, read 15 s, 30 s overall, at most 5 redirects; the byte cap is the
  importer's upload cap (members 5 MB, ID programmes 2 MB) and the row cap its row cap (5000 / 2000).
  Every failure is a typed error (`sheet_url_invalid`, `sheet_not_public`, `sheet_too_large`,
  `sheet_changed` as 400; `sheet_unreachable` as 502) and a structured log line WITHOUT the link — a
  sheet id is a capability.
- **Same pipeline, same rules.** The fetched bytes go through the importer's own parser, mapping,
  preview, de-dup and apply unchanged, so sheet rows follow #128 C-13 exactly like CSV rows. Nothing is
  stored: the bytes live for the request. The apply re-fetches and, given the preview's
  `sheet_sha256`, refuses a sheet edited since (`sheet_changed`). Audit entries carry
  `source=google_sheet|file`, never the URL; a member batch is named "Google Sheet".
- **Switches.** `membership.import_sheets` (needs `membership.import`) and
  `membership.id_programmes_import_sheets` (needs `membership.id_programmes`), both off by default; off
  answers 404 to a sheet request and leaves file uploads unchanged.
- **O-B4 card parity (1.0.0): ONE member card, a richer card.** A member of an organisation's home space
  holds a single card (one number, one QR, one verify page) that serves as both the space and the
  organisation membership card; the design may show the organisation's name next to the space's. There is no
  separate organisation card type. Printed numbers come from `CardNumberScheme` (live pair + draft pair that
  only goes live when its design is published, `numbering_publish`), are allocated under a `select_for_update`
  counter (`CardNumberCounter`, no advisory lock) and frozen on `MemberCard.number_text`; reissue and renewal
  keep them, and an exhausted scheme or a card limit makes auto-issue log `member_card.auto_issue_skipped`
  rather than undo an activation. An organisation default design (`CardDesign.organization` on `member_cards`,
  anchored on the first owned space) resolves title -> plan -> organisation -> space default, and editing it
  needs `MANAGE_MEMBER_CARDS` in EVERY owned space. A primary-title change reissues the live card under
  `membership.title_card_reissue`. Only questions marked `printable` in a v2 join form (never sensitive or
  compound ones) can print, as `{{field:<key>}}`. The staff panel behind a scanned verify link
  (`admin/card-verifications/<token>/staff`) answers a uniform 404 outside `SCAN_MEMBER_CARDS` scope and only
  links to the existing renew, record-payment and revoke routes. `MemberCardSettings.verify_show_name`
  defaults True for new spaces and False for existing ones; a new card copies it and its holder may hide it.
  Wave 3 hooks: `numbering.unit_codes`, `holders_member.unit_values`, `views_verify_staff.in_member_scope`.

## Shop (release 2 L22; #128 C-7, #129, #135-#137)

- **Per space, its own module.** `shop` is a top-level module (owner exception to #97), off by default,
  with every feature behind its own `shop.*` switch. Off means 404 `module_disabled` on every shop route
  (a `shop.*` feature off: 404 `feature_disabled`; both the shared `SurfaceOff` answer every module gives), no
  sweep work, and no data lost. `shop_closed` survives only as the public-site refusal of a direct `ShopRefused`. Event pickup offers also
  need Events: with it off they answer 404 `module_disabled` naming `events` (448), not a shop code.
- **Stock only through the availability module.** Every shop count changes in
  `inventory/availability_shop.py` (re-exported by `inventory/availability.py`): holds, sales (spending
  the order's holds first), returns, write-offs, restocks and adjustments. Never below zero, never below
  live holds; the variant rows are locked in primary-key order before any inventory row. Each change
  writes an append-only `ShopStockMovement` (a DB trigger refuses updates). A variant may draw on ONE
  inventory item consumable (`shop.consumable_link`) -- the inventory's own `adjust_quantities` then
  moves that count, so workshop use and sales stay one number; lendable tools are never sold. A bundle
  kit (`shop.bundles`) takes its parts' stock.
- **A linked sale records its consumable cost once** (decision 216 item 11, `shop/consumable_costs.py`).
  Right after the sale (`settle_locked`, `pos_sale`) each linked SALE `ShopStockMovement` gets one
  `ConsumableCostRecord` `shop_sale` (source_id = that movement, so the existing unique key makes a
  replayed settlement a no-op), priced through `machines.consumable_costs.record_cost` at the item's
  price at sale time -- only with `shop` AND `inventory.consumables` on, never blocking the sale. A
  restock (recorded return or uncollected cancellation) writes one `shop_return` per RETURNED movement
  at the SALE's frozen unit price, the last one taking the exact remainder; it follows the sale record,
  not the switches. A write-off keeps the cost. Records are non-negative, so readers NET `shop_return`
  (`SHOP_COST_REVERSAL_KINDS`; `operations/reports_shop_consumable_costs.py`, shown with `shop` on to
  `manage_shop` or an upstream boundary). Shop purge deletes them; tenant moves remap them to the movement.
- **Every sale is in the ledger.** One `Payment` per order (subject `shop_order`, domain `shop`), raised
  through `create_payment` with the L15 quote frozen on it (`pricing.quote(..., "shop")`; preview =
  charge, 409 `price_changed`). A desk sale records its `ManualSettlement` (cash, UPI or card on an
  external terminal) in the SAME transaction through `apply_reconciliation`; it never waits for the
  maker-checker, which applies to the cash-up instead (Q-S19). A free basket raises no charge and is
  audited `charge.free_by_pricing`. With `charges.shop` off the shop refuses to sell (`charges_off`).
- **Tax classes freeze one snapshot.** With `shop.tax` on, each line is split at its product's rate
  (tax-inclusive, place of supply = the space's state) and the lines sum to the charge's frozen
  `tax_snapshot` (`create_payment(frozen_tax=...)`, figures = exact sum), so L5 documents and credit notes
  apportion it like any charge. With it off the space's own policy applies.
- **Refunds only through a case.** Returns, uncollected orders (after the space's window, 30 days) and
  orders the stock could not fill open (or grow) the charge's refund case (`add_due_share`, area `shop`);
  the direct refund routes refuse `shop_order` (`refund_via_case_only`). The Shop Manager decides shop
  cases and records shop cash refunds (`reconciliation_authority.CASH_RECORD_ACTIONS`) -- nothing else.
  Cancelling an uncollected order after a partial return (`services_orders.cancel_uncollected`)
  restocks only the units no return took back (`settlement.order_pairs(remaining=True)`) and opens the
  case for the charge LESS the amounts already returned (`_due_full(less=...)`, none when nothing is
  left): a returned unit is never restocked, written off or refunded twice.
- **Pickup only.** At the space or at one of its events (`shop.event_pickup`); no shipping. Collection is
  by the order's pickup code, audited with who handed it over; no evidence photo.
- **Event merch is a link, not a bundle** (#135 Q-S18 follow-up, `shop/event_offers.py`). A Shop-owned
  `ShopEventOffer` (space, event, variant; CASCADE from each) lists which live variants an upcoming event
  shows. `manage_shop` replaces the list (`PUT .../shop/event-offers/<event_id>/`, audited
  `shop.event_offers_set` once per real change); it needs the `shop` module, `shop.event_pickup` and the
  `events` module, else 404 with the rows kept. The public list (`public-shop-event-offers`, by the event's
  public token, published + public + not ended) links into the normal shop with that event preselected as
  pickup. A purchase is an ordinary shop order and `shop_order` charge; the registration, its ticket
  order and its charge are never touched, and event add-ons (`events.addons`) stay a separate Events thing.
- **Shop money is the Shop Manager's.** Finance domain `shop` is seen by the Space Manager, the Shop
  Manager (`manage_shop`) and `view_finance`; the `finance-shop` and `shop-sales` reports need only
  `manage_shop`. The shop actions are never organization-grantable.
- **Guests.** With `shop.guest_checkout` a buyer confirms their email with the #80 code; the charge belongs
  to no account (`Payment.ACCOUNTLESS_SUBJECT_TYPES`) and the inert space principal records it. The
  guest's name and email are scoped PII (encrypted); their status link is signed over a per-order secret
  that never leaves the space (a move mints a fresh one).
- **Public stock follows the public availability rule.** Labels by default, exact counts only for a
  product that opts in (`show_exact_stock` with `shop.public_stock`); never storage, costs, linked items
  or other buyers.

## Internationalisation (release 2, lane L9; phase 8, #75g, #76)

English is the source language and German (`de`) ships beside it: server and web catalogues, and help
articles. A text with no German translation shows in English. The contributor how-to is `docs/i18n.md`.

- **One locale registry.** `backend/config/supported_locales.json` is the only authored list. It
  feeds `LANGUAGES`, the field validator and the committed `frontend/src/generated/locales.ts`
  (`npm run generate:locales`). The list is code-defined, never read from the environment, so
  `ENV_SURFACE` is unchanged. Neither locale field has DB choices, so adding a language needs no
  migration. `LANGUAGE_CODE` is `en`.
- **Precedence, with the source kept beside the code.** A valid `X-SpaceWorks-Locale` comes first
  (`explicit`), then `User.preferred_locale` (`user`), then a makerspace the endpoint has ALREADY
  scoped (`makerspace`), then `Accept-Language` (`accept_language`), then `en` (`system`).
  `Accept-Language` can never become explicit. A malformed, multiple or unsupported value falls
  through. A later makerspace resolution (`activate_resolved_makerspace_locale`, used by
  bootstrap) replaces only an ambient or system result. Never resolve a default from an unchecked
  id, slug or body.
- **Middleware order is pinned.** `config.locale_context.LocaleContextResetMiddleware` sits right
  after the request-id and metrics layers. That puts it OUTSIDE the control-plane reach check, the
  source gate, host validation, the IP guard, the PII net and the RLS boundary, so no early
  refusal inherits another request's locale, and every answer gets `Content-Language` and
  `Vary: Accept-Language, X-SpaceWorks-Locale`. Django's `LocaleMiddleware` and
  `ExplicitLocaleMiddleware` follow `SessionMiddleware`. The recovery gate must stay first, so it
  renders its refusal inside `early_response_locale`. Anything added above the reset must be
  pass-through or use that helper.
- **Authentication re-resolves.** `SpaceWorksJWTAuthentication` activates the account's locale as
  soon as the principal is valid, before any refusal and before every `_assert_source_gate()`.
  The native path adds the selected makerspace and the claim path adds the claim's makerspace. A
  one-locale deployment never pays a query for this.
- **The preference is self-only.** `PATCH /api/v1/auth/me` takes exactly
  `{"preferred_locale": "<code>"|null}`. It writes one `account.locale_changed` audit row (meta:
  `before`/`after` codes, `default` for null) per real change and nothing when the value is
  unchanged. Claim sessions are refused, the source gate exempts it as platform-global, and
  recovery quarantine refuses it. `Makerspace.default_locale` changes only through the scoped
  admin PATCH (`MANAGE_MAKERSPACE`) and records `makerspace.default_locale_changed`. Both fields
  are non-PII settings: data_export emits them (both user fidelities), the tenant dump carries
  them (stubs get null), and a created person keeps a supported source preference.
- **Who renders in which language.** Request errors use the request locale. Shared output uses the
  makerspace default: a chat message, a makerspace-wide notification row, batch PDFs and
  address-only email. Output addressed to one account uses its preference, then the makerspace,
  then `en`. `config.locale_resolution.override_for` is the only helper; it restores the previous
  locale. Coerce lazy text to `str` inside it before it reaches SMTP, a chat API, ReportLab, a
  model field, Celery or `on_commit`.
- **Email defaults translate; edited templates never do.** Registry defaults are `gettext_noop`
  strings, translated in `email_templates.render()` inside the recipient's override. Requester
  hardware and booking mail pass their recipient lazily. Staff fan-out mail renders once, in the
  makerspace default. A stored `EmailTemplate` or `MachineTypeEmailTemplate` row renders
  byte-for-byte and never goes through gettext.
- **Never translated:** audit `action`/`meta`, API error `code`s, module, feature, report and
  notification-event keys, QR target types, object keys, enum values, routes and query keys.
  Tenant- and user-authored text (names, descriptions, remarks, form questions and
  answers, chat-template bodies, edited templates) is never translated either. Only display labels
  are marked. The parity route map (`config/control_parity_entries*.py`) and the /control/ Django
  templates are not marked: the first is a technical route map, the second keeps Django's and
  Unfold's own catalogues. The /control/ catalogue titles and help are marked.
- **No lazy proxy in data structures.** Choice labels and the display catalogues (module registry,
  capabilities, report definitions, audit presentation labels, claim refusal reasons) are
  `gettext_noop` strings, translated where they are shown (`config.locale_resolution.display`), so
  joins, sorting, hashing and JSON snapshots keep plain `str`. Only Django-owned declarations
  (`verbose_name`, `help_text`, serializer `error_messages`) and the /control/ catalogue rendered
  by templates are `gettext_lazy`.
- **Every user-facing literal is marked, and two guards enforce it.**
  `backend/scripts/check_i18n_literals.py` covers exceptions, `detail` responses, field and choice
  labels, notification and email fields, email defaults, ReportLab text and the display
  catalogues. `frontend/scripts/check-i18n-literals.mjs` covers JSX text, display attributes and
  properties, copy maps, toasts, errors and label functions, and it renders each generator to a
  temp file and scans the output. Both must report 0. A technical exception carries
  `i18n-ignore: <reason>`. The source catalogues are `backend/locale/en/LC_MESSAGES/django.po`
  (`makemessages ... --no-location`) and `frontend/src/locales/en/messages.po` (`lingui extract`,
  no origins); both change only when wording does. Each has a German twin under `de`.
- **Frontend runtime.** `src/lib/i18n.ts` activates Lingui when `main.tsx` first imports it, before
  anything renders. English ships no catalogue: the macros keep each message beside its id
  (`descriptorFields: "message"`), compiled once per message. A change of effective locale
  reloads the page once, because copy evaluated at module load would otherwise keep the old
  language. The last effective locale is remembered, so this cannot loop.
  `src/lib/localeFetch.ts` adds `Accept-Language` (and `X-SpaceWorks-Locale` for an explicit
  choice only) to SpaceWorks API URLs, and never to signed object-storage URLs. Modules bundled
  into a worker carry no macro.
- **Formatting goes through `src/lib/format.ts`.** `formatLocale()` keeps the browser's regional
  variant of the active language (an en-GB browser keeps day-first dates). No call passes
  `undefined` to Intl. CSV and API timestamps are never formatted.

## Minors, volunteer credit, the join funnel and organization bookings (decision 223 (k), lane L3b)

- **One question, one guard.** Every path that admits a minor asks `makerspaces/minors_guard.require_minor_clearance(user, space, purpose)`
  with a purpose of `membership`, `event`, `guest_pass`, `presence`, `borrow` or `machine`; it returns silently while
  `membership.minors` is off or the account is not a minor, so no caller keeps its own switch check. Call sites: membership activation,
  `events/registration_access`, `guest_pass_issue.check_holder`, `presence/services._start`, `presence/guest_guard.require_member_or_guest`
  (borrow), `machines/sessions_rules._person` and `machines/public_intake_access`. Do not add a second copy of the rule.
- **Minimum stored.** A `MinorProfile` holds a birth date OR an "under age" declaration plus the guardian (an account, or name and contact).
  Birth date, guardian contact and the typed signature are scoped PII (`encryption/registry_l3b.py`); audit meta carries ids, versions and
  field names only. Consent text is versioned like `MakerspaceWaiver` and a consent counts only for the CURRENT version. A guardian consent
  row is never deleted by a request path; only a purge removes it.
- **An edit never drops the guardian** (decision 2206). A blank or unsent guardian field keeps the stored guardian and the live consent;
  removing one takes the explicit `remove_guardian` (audited as `membership.minor_guardian_removed`), and naming a different guardian
  revokes the consents the previous one signed. Every replaced name, e-mail or phone needs the answer `guardian_change` (decision 2324): `correction` is
  the same person, keeps the consents and the connected account and is audited as `membership.minor_guardian_corrected` (which details, never their
  values); `another_person`, or no answer from an API caller, ends every consent. Filling in an empty detail, the connected account's own name or
  address, and a number with the same digits replace nothing. Without a recorded name the e-mail, else the phone, says who the guardian is; a family
  shares a phone, so next to only a phone a new name is asked about too. `tests/makerspaces/test_minor_change_table_unit.py` is the full table.
- **A guardian known only by e-mail signs through a single-use link** (`makerspaces/guardian_link.py`). Saving the record mails it; the
  answer to staff says only that a link went out, never whether an account exists. The link names the audited sending and the address it went to, so a
  newer sending, using it, a disconnected or removed guardian, another address or clearing the record ends it, and it connects only an account whose VERIFIED e-mail is the recorded one and which is not a minor here. It
  never signs: the guardian signs in their own account like any other. Staff send it again (`guardian_link.resend`) only while the guardian has an
  e-mail, no connected account and no current consent; the earlier link ends. A save mails it only when the address is new
  or changed, and the mail after a save and the resend share one limit of five a day, per record and per address in the space (decision 2313). An
  address whose owner said "I'm not the guardian" is never mailed for that record again (`refused_addresses`). The audit entries for sending, connecting
  and disconnecting hold a keyed digest of the address, never the address: "not me" blocks the account's own and every one it, or an account
  merged into it, was connected through, whatever becomes of the account or the record, and the daily limit counts by digest. Where a digest cannot match
  (older entries, a move to another installation, a changed secret key) the present addresses decide, followed through account merges (409 `guardian_link_refused`, `guardian_refused` in the row). Staff enter another address or take a desk signature.
- **A wrongly connected guardian account can always leave** (decision 2291, `makerspaces/guardian_change.py`). Staff see whose account is
  connected (`guardian_account_name`, `guardian_account_email`; the address only as far as they may read that person's member data). A new
  address over a connected account needs `guardian_change`: a `correction` to an address that is not the account's disconnects it and ends the
  consents signed in an account, also one merged into it since (a desk signature stays), `another_person` replaces the guardian and ends every consent. The connected person can press
  "I'm not the guardian": disconnected at once, audited as `membership.minor_guardian_disconnected`, and the staff who may manage that minor
  get `guardian_declined`, which names no one and says so when a desk signature still counts.
- **A change to a minor's record names the state it was decided on.** Staff rows carry `record_version` (`guardian_change.record_version`);
  a save, a guardian removal, a desk signature, a resend and "No longer a minor" send it back, `require_current` compares it under the row lock, and an older one is
  refused with 409 `stale_minor_version` plus the `current` record, changing nothing. A save without a version may only create (decision 2324): a
  person who has a record, cleared or not, gets 409 `minor_already_recorded` with `current`, checked under the lock, and the dialog goes on as
  "Edit record". That is also the way back for somebody marked "No longer a minor". The guardian's own "I'm not the guardian" needs no version: it counts only while that account is connected.
- **Nobody signs a consent text they were not shown.** The guardian's page and the desk dialog send `terms_version`; when a newer text is
  published, `sign_consent` signs nothing and answers 409 `guardian_terms_changed`, and the box is only ever ticked for the version it stands under.
- **Self check-in.** When `guardian_must_be_present` is set a minor never checks themselves in: the staff desk check-in is the attestation.
- **Volunteer credit is a recorded reduction.** `volunteer_credit.reduce_charge` runs inside the two
  membership charge seams (`membership_term_charges`, `membership_renewal_charges`) before the debt is
  recorded. Each used credit is stamped and audited. If credits cover the whole renewal, the term's
  `renewal_covered_at` marker tells the sweep the renewal is already covered, and the used credits
  carry the renewal term and currency. A partial reduction leaves a payment for the remainder.
  Free days apply as a prorated reduction in the charge.
- **Join funnel.** The converted link (`GuestPass.converted_membership`) is written only by `guest_pass_lifecycle.mark_converted`, called from
  membership activation. The funnel report counts distinct people, so it is excluded from the organization aggregate.
- **Organization bookings.** Organizations have no ledger account: the booking is made for the organization's contact member and linked by
  `BookingOrganizationLink`, which draws none of the contact's plan hours. The link references a deployment-global organization, so it is omitted
  from tenant exports (like `EventOrganizer`).
- **The organization hours bank (open item B13).** An organization booking draws its included hours from the ORGANIZATION's pool at that space,
  never from the contact's plan, then charges only the remainder. `OrganizationHoursAllowance` (one per organization and space: minutes, period
  `none|monthly|yearly`) is the staff-set base; `OrganizationHoursLedger` is append-only (`consume` negative, `release` positive and pointing at
  the consume row it undoes, staff `grant` positive, staff `adjust` signed; no deletes, no edits). **The balance is never stored**: it is the
  allowance plus grants and adjustments minus net consumption over the rows of ONE `period_key` (`all`, `YYYY-MM`, `YYYY`, UTC), and a booking
  draws from the period its start falls in, so unused hours never roll over. `bookings/organization_hours.py` is the only writer of
  consume/release rows and the only place the pool is read by the price path: `included_hours.quote_allowance` delegates to it whenever
  `params["organization"]` is set, `included_hours_ledger.consume/release` and `booking_move_hours.retake_hours_for_move` dispatch to it for a
  booking with a `BookingOrganizationLink`, and `booking_quote` resolves the organization from that link for saved bookings. Every writer locks the
  allowance row first (`lock_bank`). A time edit releases and re-takes; a different period, or more hours than were held, needs the same staff price
  confirmation as any other move (409 `price_changed`). Cancel and reject release; restore consumes again as the next generation. Staff routes
  (`admin-org-hours-bank`, `admin-org-hours-bank-ledger`) need `manage_bookings` or `manage_members` in the space and answer 404 across tenants or
  for an organization not linked to the space; organization admins (governance action) READ their own balance and ledger through
  `admin-organization-hours-bank` / `admin-organization-hours-ledger` and never see staff names. The rows reference the deployment-global
  organization, so both models are omitted from tenant exports (`classification_l3b`), listed for the field snapshot only, and removed by the
  bookings module purge and the `bookings.organization_bookings` capability purge.
  How a booking moves hours in and out of the bank (every arrow is one append-only row):

  ```mermaid
  flowchart LR
    quote["Quote: balance for the booking's period"] --> consume["consume (negative row)"]
    consume --> charge["Charge only the remainder, if any"]
    consume -- "cancel or reject" --> release["release (positive row pointing at the consume)"]
    consume -- "time edit" --> retake["release, then consume again"]
    release -- "restore" --> consume2["consume again (next generation)"]
    staff["Staff grant or adjust"] --> balance[("Balance = allowance + grants - net consumption, per period")]
    consume --> balance
    release --> balance
  ```


**One mode: "Hosting other makerspaces" is a console switch (#234).** `managed_hosting.availability.hosting_enabled()`
is the only gate for plans, fair-use limits (`limits.is_self_host()` is now `domain_verification.is_self_host() and
not hosting_enabled()`), hosting requests and NEW Stripe Connect charges (`domain_verification.hosts_other_spaces()`). Decision 240: the platform
credential fallbacks (SMS, push, WhatsApp, app attestation, wallet, analytics telemetry) apply on EVERY install and never
consult the switch; a per-space credential always wins. Decision 260: a configured Connect platform keeps settling, refunding
and expiring EXISTING charges with the switch off (`source_for_payment` has no switch clause); only
`resolve_payment_source` (new charges), Connect onboarding and the platform Connect settings page are gated.
Owner 2026-11-11: `managed_hosting/platform_limits.py` caps monthly use of the PLATFORM credentials per space (keys
`platform_*_monthly`, `platform_payments_monthly_count|amount` in `resource_limit_overrides`, in `KNOWN_LIMIT_KEYS` but NOT
`NUMERIC_LIMIT_KEYS`, so own spaces are covered). Null/absent = unlimited (the default); own-credential sends are never
counted; enforced at `reserve_notification_quota` (sms/whatsapp/native_push), `dispatch_email`, wallet `request_pass`
and `PlatformRailLimitReached` (409 `platform_rail_limit_reached`) in checkout and the mobile intent.
`PlatformHostingBillingSettings.hosting_enabled` (default off) is the switch; `MANAGED_PLANS_ENABLED`, when set, forces it
and is `None` when unset. Domain/CORS TRUST still keys on `PLATFORM_DOMAIN_SUFFIX` (`is_self_host`), never on the switch,
and the built-in `MANAGED_RESOURCE_LIMITS` values are never enforced (#236 addendum): they are only `suggested_limit()`
hints in the console. Off hides everything and deletes nothing. DRF throttle rates are overridable per scope in
`PlatformThrottleRate` (bounded to 10x either side of the env default, cached, cache cleared on save/delete);
`throttle_rates.install()` wraps `SimpleRateThrottle.get_rate` once. Wallet passes do NOT follow the gate (decision 240): a space with no
credentials of its own falls back to `PlatformWalletCredentials` on every install.

**Own vs hosted space (#236).** `managed_hosting.hosting_type.is_hosted(space)` is asked FIRST by `resource_limit`,
`plan_limit`, `disallowed_modules`, `custom_domain_allowed`, plan assignment, hosting invoices, trial sweeps and overdue
enforcement. An OWN space (the default; no `SpaceHostingType` row means own) is unlimited and has no plan, trial or hosting
bill; a HOSTED space follows override > plan > unlimited. Hosting off (`hosts_other_spaces()` false) makes every space own
without touching the stored type. A host-your-makerspace request's space is marked hosted in `link_created_makerspace`.
Storage bytes are counted for every space while hosting is on, so a later switch to hosted starts from the real figure.
Upload caps (`limits_uploads`): `check_upload_headroom` at presign, `charge_upload` (per-file `upload_bytes` cap, then
`add_storage`) at finalize, for person uploads only -- server-made objects keep calling `add_storage`. Remaining
allowance per role is `limits_role.allowance_rows` (Space Manager: all limited rows; area managers: their `AREAS` only).
The test suite treats a row-less space as hosted (`tests/conftest.py`); tests of the real default use `own_by_default`.

## Open-items batch 1 (release 1.0.0, decisions 261 and 264)

- **Event report access for grantees (EB1, 248).** An event's `report_features` list is built per viewer. A grantee holding
  `manage_registrations` on that event gets `analytics` and, with `reports.event_exports` on, `exports`; the PDF stays with the
  event manager (its authority is the manager's alone). A tenant-wide reader keeps the full list. The report routes re-check the
  grant per event, so the list is a hint for the UI, never the authority. Everything is empty while `reports` is off.
- **Role-completeness reports (decision 248, 11 keys).** `inventory-valuation`, `inventory-utilisation-by-category`,
  `overdue-by-borrower`, `incidents-register`, `machine-jobs`, `certification-holders`, `roster-export`, `guest-passes-export`,
  `volunteer-hours-export`, `minors-consent-export`, `staff-roster-export` (`report_definitions_completeness.py`). Each is keyed to
  its own area action, per space (`deployment_aggregate=False`), never scheduled and excluded from organization totals; the five
  people exports are identity-bearing (a superadmin reads them only inside an open PII window). Titles go through `gettext_noop`
  so the catalogue extracts them. `ReportDefinition.required_action` now defaults to `MANAGE_MAKERSPACE`: a definition that forgets
  its action is Space-Manager-only (fail closed), and a registry test pins that every definition names one.
- **Shop and Safety are display families.** Shop notices are stored and routed under `payments` (one matrix cell, one set of
  destinations, the existing template keys) and the incident register's under `maintenance`; the inbox carves "Shop" and "Safety"
  out at read time (`notifications/inbox_families.py`). Muting the Payments cell therefore mutes shop alerts; to silence only the
  shop, mute the `shop_*` events in the per-event matrix.
- **Scoped reads that must not reveal existence.** Related facts answer 404 for an event or booking the actor has no
  authority over unless they hold STAFF standing in that space (593(1)/733: then 403; members, grant-only holders and strangers keep 404). A workshop machine link whose booking is gone can be unlinked only with tenant-wide machine authority. The request
  timeline narrows its audit rows with `scope_audit_rows`. The legacy staff feed narrows `machine_service.*` rows by the request
  named in `url_path` for a machine-type-scoped reader (a row naming no request fails closed for them; a reader who also holds
  `manage_printing` keeps all). A scheduled report's local recipient of a technician-created file must cover the creator's coverage.
- **Incident alerts** go to the maintenance family and, for an incident placed in lending, events or bookings, also to that
  area's staff (resolved through the area's own staff-feature action, so mutes and `receives_notifications` still apply).
- **Guest-pass waiver gate without passes (B12).** `GuestPassPolicy.waiver_gate_without_passes` (default off) keeps the non-member
  on-site waiver requirement in force after guest passes are switched off. It is edited while passes are on; with passes off and no
  accepted waiver or event-registration consent, an on-site non-member is refused.
- **Event-linked loan notices** carry `notice_kind="event_loan"`, the event title, window and desk link in their context and text.
  The default `event_reminder_lead_hours` stays `[24]` (a 1-hour reminder is a per-space choice).
- **Organizer attendance.** `GET /api/v1/admin/organized-events/attendance/` returns per-event registered and attended counts for the
  events the actor's organizations run, across venues, using exactly the organized-events list's authority; counts only.
- **Included hours, staff view.** `GET /api/v1/admin/makerspace/<id>/members/<user_id>/included-hours` (manage_members or
  manage_bookings) returns the member's current pools from the same ledger the quote reads. Organization/house bookings still draw
  no plan hours from the member's plan; an organization's own hours come from its hours bank (see **The organization hours bank** above).

## Quotas never block settling or recording money

Per-space limits (`resource_limit_overrides`, set only by the superadmin, default none, applied to own and hosted spaces alike) refuse only the START of something new, with a typed 409 (`event_quota_reached`, `booking_quota_reached`, `payment_quota_reached`, `platform_rail_limit_reached`). They must never block reading or exporting data, paying or settling an existing charge (online on any rail, offline, claimed or awaiting maker-checker), refunds, returning issued items, recording a debt in the ledger (`payments.services.create_payment` is never gated) or member privacy requests. The platform rail refuses only a charge raised after its quota was reached. Every key in `makerspaces/limit_registry.py` names its enforcement point, and a guard test checks it.

## Unit scope reaches money and reports (parity O-B3 over O-B1)

A staff member narrowed by `StaffUnitScope` (`makerspaces/member_unit_scope.py`) is narrowed in money too, through ONE helper, `payments/unit_payer_scope.py`: `reconcile_payments` (so single records, waives, maker-checker proposals and every collection-sheet row) answers "Payment not found." for a charge whose member is outside the scope or has no member at all, and `list_payments` hides those charges. The maker-checker confirm/reject step and the settlement-confirmations list are unit-narrowed the same way: a scoped actor confirming or rejecting a proposal on an out-of-scope charge gets "Payment not found.", and the list omits those rows. Cash in hand shows a scoped actor only their own receipts on in-scope charges; a scoped actor may record a cash hand-over only for themselves. The renewal forecast, approval times, collected revenue by plan and the unit/level leagues take the same narrowing (`manage_members` / `view_finance` as the action). The leagues are counts only -- never a name or an amount. Per-unit payment instructions reach only the charge's OWN member (`payments/unit_instructions.py`, resolved with `viewer=`); pay links, donations and staff views keep the space-wide text, and a unit's own instructions replace the space's UPI QR.

**What a unit limit closes in the shop, cards and settings (decision 2304).** Shop orders follow the shop role (963), but a
limited actor cancels, returns or mails to a typed address only the orders of their own unit's buyers; an order without an
account belongs to no unit, except the cashier's own counter sale of the last 30 minutes (`shop/unit_scope.py`). The shop
report, past drawers, confirming a count, prices and tax rates are whole-space; opening and closing one's own drawer is not.
Changing a member, staff or ID-programme design goes through `card_designs/whole_space.py`, called by the services and never
by `authority.require_edit`, which reading and previewing use; an organization default asks in every space it prints in.
Wallet credentials, number patterns, the brand kit, the old card template, website origins, a self-host move, the public page
(preview stays open) and the shared read mark of the old staff feed are whole-space too. A history keeps the entries of
colleagues outside the unit and calls them "A colleague" (`makerspaces/colleague_names.py`).

## Card engine: one document, one renderer, certificates included (decisions 314, 315, 317)

Read this section
before touching `apps/card_designs/` layout, rendering, templates or fonts, or `apps/events/certificates/` rendering.

- **One engine.** Member cards, staff cards, event badges, tickets and event certificates are the same version 3 document
  (`card_designs/layout.py`, `layout_layers.py`, `layout_studio.py`, `layout_certificate.py`) drawn by the same
  `draw_side` (`rendering.py`). A new layer kind or property is added there once, never in a second renderer. The
  document is closed (unknown keys are refused), sparse (a default is omitted so an old document normalises to the same
  layers) and carries no URL, no bytes and no person's data: images are owned asset ids, photos/logos/QR are typed slots.
- **Render parity is mandatory.** Every property is drawn identically for the PDF, the PNG, print sheets, wallet images
  and the verify-page image, and the designer preview must match the print. Golden fixtures
  (`card_designs/fixtures/*.json`, written by `scripts/export_studio_fixtures.py`, guarded by
  `tests/parity_0120/card_engine/test_fixtures.py` and `tests/parity_0120/cert_engine/`) are checked by the TS twin
  (`frontend/src/components/card-designer/`). Change a renderer, regenerate the fixtures in the same commit; never edit a
  fixture by hand.
- **Fonts are an allow-list.** Faces come from `fonts.STUDIO_FONTS` (Gilroy Light/ExtraBold, Outfit, Unbounded, Bebas Neue,
  Pacifico, DM Serif Display, plus the catalogue fetched server-side). Each vendored face ships its licence beside it;
  Gilroy's two free weights are drawn as vector outlines because ReportLab cannot embed CFF and the EULA forbids converting
  the file. The renderer never downloads a font at render time and falls back to the bundled Noto chain for missing
  glyphs; a card or certificate never fails because of text it can clip, except a certificate on the v2 metrics (below).
- **The cut-out resolver is the only way a photo layer picks its bytes** (`rendering_photo.photo_source`): `original`,
  `cutout` (falls back to the original while no cut-out exists) or `auto` (the cut-out only when the holder chose it). A
  cut-out is a private derived image linked to its original and purged with it; it is never public. A replaced photo's
  stale cut-out is purged on commit (`cutout_staleness.purge_if_stale`), and the monthly cut-out quota counts the append-only
  `card.photo_cutout_requested` audit rows, never live rows (a re-run or discard must not refund a job). The TS twin is
  `photoVariant.pickPhoto`; "Preview as" fetches a holder's cut-out whenever one is ready, whatever they chose.
- **Barcodes have ONE encoder** (decision 345(c), `barcode_symbols.py`: Code 128 via ReportLab so existing cards keep
  their bars, the rest via `pystrich`). Print, sheets, the holder face SVG and the designer (`POST card-designs/{pk}/barcode`)
  all draw `encode()` through `rects()`; the TS twin `barcodes.barcodeRects` only lays out the server's encoding and is
  fixture-checked. EAN-13/UPC-A take digits only and an unfit payload prints nothing (never a wrong code).
- **The eraser notice and opt-out** (decision 345(b), `eraser_notice.py`): every cut-out request stores
  `notice_version`; an owner's opt-out is its own row (`CardPhotoEraserOptOut`, one per holder card, deleted on opt-in)
  that travels in tenant dumps and is in the member's own data export (`CardHolderExtras` stays omitted). It makes
  `cutouts.request` refuse for EVERYONE (staff, bulk, holder) with `eraser_opted_out` and deletes the cut-out. The
  public privacy page appends the notice while the eraser can run. Member-card photos are presigned at 8 MB (the
  re-encoder's limit) and re-encoded on finalize (EXIF and GPS stripped, orientation applied).
- **Icons are keys, never paths** (decision 344). An `icon` layer stores a key of the vendored library
  `card_designs/studio_icons.json` (absolute `M L C Z` paths in a 24 mm box, each string filled even-odd); the frontend
  ships a byte-identical copy (`studioIcons.json`, guarded by `studio2Logic.test.ts`). Add an icon to both files in one
  commit. Polygon shapes (`triangle`, `diamond`, `hexagon`, `star`) come from `studio_geometry.polygon_points` and its
  twin `studioMath.polygonPoints`.
- **Print-ready output never re-lays out the card** (`print_export.py`). The trim is the ordinary `draw_side`; the bleed
  (0-5 mm) mirrors the outer edge strips and corners; crop marks sit outside the bleed; TrimBox/BleedBox are set. Card
  downloads take `bleed_mm`/`crop_marks`; designer proofs keep the PREVIEW mark.
- **The artwork library deletes only what nothing references** (`asset_library.py`): an asset id found in any draft,
  published document, saved revision or template of the space blocks the delete; a delete frees its storage and is
  audited. CSV merge (`csv_merge.py`) prints only the PUBLISHED design, never fills sensitive tags, and its cards carry
  no QR payloads (they have no record).
- **Certificates.** `kind: "certificate"` documents take the certificate layers (`signature`, `signature_row`, `seal`,
  `certificate_id`, plus `verify_qr`) and the certificate tags, and refuse the person-bound card kinds (photo, desk and
  check-in QR, barcode, perforation). A certificate is one page, A4/Letter/A5 either way up or a custom 100-420 mm size.
  The verification QR (20 mm minimum) and the certificate number cannot be hidden.
- **Signatories keep their consent rule inside the renderer too.** A signature layer is bound to a signatory SLOT, never to
  bytes; the image, name and title come from the frozen issuance snapshot and print only when that signatory approved the
  design revision. Otherwise the layer draws a placeholder rule and nothing else. Approvals, publication, bulk batches,
  verification and print custody keep their code paths; `signatories.printed_slots` reads v2 `signature` layers and v3
  `signature` / `signature_row` layers alike.
- **Stored certificates are never rewritten.** `EventCertificateTemplateRevision.parameters` and
  `EventAttendanceCertificate.layout_snapshot` keep their form; `parameters["version"]` is 2 (the closed legacy layout) or 3
  (a Studio document). A v2 snapshot renders through the shared engine only when `certificate_compile.compile_v2` is used
  (`source: {"kind": "certificate_v2"}` selects the v2 text metrics, so line breaks, baselines and overflow errors are
  identical) AND issuance pinned `renderer: "shared"` into that snapshot (switch `CERTIFICATE_SHARED_RENDERER`, default
  OFF). The renderer is frozen per certificate so a retried render reproduces the original bytes. A v1 design with a
  page-sized legacy background image is not compilable and stays on the old renderer.
- **Templates.** Built-in looks live in code (`default_templates/`, cards and `certificates.py`), each in a light and a dark
  theme, all in the brand palette (orange is never text; teal text turns Citron on ink) and passing the 4.5:1 check. A
  space's saved templates are `CardTemplate` rows (limit key `card_templates`, default none). Templates belong to the space,
  not to a module: a space purge removes them through the makerspace cascade, and a module purge deliberately leaves them.
- **Output hygiene.** Certificate PDFs embed their fonts (or draw outlines), use sRGB, carry title/author/subject/creator,
  contain no JavaScript, encryption or external reference, and are byte-stable for one snapshot (`invariant=1`). Full PDF/A
  conformance is not claimed.

## Refusals, admission fences, notifications and control-plane coverage (1.0.0 census/defect wave, decisions 571-623)

Rules settled by the 2026-11-15..17 census and defect wave. Each is enforced code with a test; read this section before
touching an events entry point, a refusal status code, a Retry button, a notification producer or the `/control/` admin.

### Events runtime admission fence (583, 584, 591, 614)

- Every events-reachable PII decryption and tenant/credential preparation **fails closed** with the typed internal
  error `500 events_admission_required` when no events admission grant is in scope, or the grant names another tenant,
  event or subject (583). The shared events admission sets the grant; the AST inventory guard stays as a second layer.
- The **strict scope is entered automatically** for every events route, native view and events task from the events
  registry (584). Behaviour **outside** the events strict scope is unchanged; non-events decryption keeps its own
  admission. The fence may edit the shared encryption/PII files because PII decrypts on attribute access through
  descriptors, which an events-only wrapper cannot intercept (584).
- Capability is decided **once, at admission** (authority before preparation); the grant binds tenant + event + subject,
  and there is no per-field capability check inside the fence (591a). A passing `event_authority.require` inside one
  HTTP/native request publishes a **READ grant for that request only**; commands, tasks and threads never inherit it,
  and it resets at request end, also on exceptions (591b).
- Member reads of the member's **own** orders stay gated on the events module only; every order **write** (place,
  cancel, type change, pass purchase, chase) requires the `events.orders` capability and refuses with the typed
  `feature_disabled` 404 before any write (591c). Tenant-key creation happens **after** the switch/lock check, so a
  refused attendee request writes nothing (591d). Every member-facing events view that reads PII takes an owner-bound
  read admission, enumerated from the registry, never a hand list (591g).
- **Refusal shapes on events staff routes (614):** event-id-addressed staff routes answer the uniform
  `403 permission_denied`; makerspace-id-addressed routes keep the concealing `404 not_found` (481/494). Staff
  application routes seen by a browser outsider answer the canonical `404 not_found` (591e). `_conceal_outsider` in
  `accounts/surface_policy.py` must not replace the event-id 403.

- **Standing read (691).** `runtime_admission.standing_read` is the same live-authority and events-module check
  `get_event` runs, with no preparation and no writes. It wraps `event_command`'s `write_boundary` and `_prepared`,
  and its grant is cleared by `write_boundary`'s first `admit_capabilities`, which runs before `prepare_tenants`, so
  an off switch still refuses first and nothing is minted for a refused caller. It does not widen admission:
  commands still need their own capability. A missing grant at a cold-key boundary was the cause of two
  `events_admission_required` 500s (certificate copy, inheritance preview).

### Refusal status codes (571, 589, 593, 607, 622)

- **Local staff with standing in the space but without the action get exactly `403 permission_denied`**; `404` is for
  actors with no standing (593). Exceptions are only where this file decides 404 (e.g. report-schedule reach, machine
  scans), and the census cites each. Asset QR generate/view without `MANAGE_QR` is 403 after the module gate (622).
- **Order of refusals (673, 675):** the local-standing `403` is decided AFTER the module/feature gate. A switched-off
  module or feature answers its `SurfaceOff` 404 (`module_disabled` / `feature_disabled`) first; only then does a
  caller with standing but without the action get `403`. `apps.admin_api.permissions.gate_local_action(...,
  before=callable(space_id))` runs `before` on the 403 path only, so every call site passes its surface's guard
  there. Owner-first routes (520/525/534) are the reviewed exception, below.
- **Area-scoped lists** (machine scoping, procurement/dashboard narrowing): a role holding the list's base action but
  not the area narrows to an exactly empty `200` page; a role without the base action gets `403` (593).
- **A refused STATE transition answers exactly `409 invalid_transition`** with its detail/code body and no write
  (stocktakes, QR batches, hosting requests; 607). **Invalid INPUT keeps its exact `400`** validation body.
- **Strict-empty refusal (589):** a bodyless/strict decoder that receives unexpected keys answers exactly `400` with
  every leaf code exactly `invalid`; where the refusal is filed (per key, `non_field_errors`, nested) is not a rule.
- **Superadmin parity (622):** on an unresolvable makerspace-addressed tenant route a superadmin gets the same
  `404 not_found` a Space Manager gets; nothing is admitted.
- **Object-storage outages answer `503` with code `storage_unavailable`** on every machine-document route (ordinary and
  type documents, upload and DELETE) through the shared `storage_unavailable_response`; the OpenAPI entry documents the
  503. A provider failure on a type-document DELETE never frees counted bytes (571).

- **Owner-first switch registry (677, 679).** Nineteen owner-object routes resolve the owner's own standing before
  the module switch (events, membership, notifications answer a concealed `404 not_found`; bookings
  `403 membership_required`). They are listed, with their module and concealed answer, in
  `tests/modules/switch_matrix_owner_first.py` (count pinned). For exactly those routes `validate_snapshot`
  requires the base, cold and concealed answers to be equal and the untyped module gate to remain, instead of
  `contracts.off`; every other gated route must still refuse when off, and a listed route that leaks a switch code
  or succeeds is refused. `regen_switch_matrix` carries their reviewed gate forward. Adding a route to the
  registry is a reviewed owner decision, never a way to silence a failing route.

### The Retry rule (588, 592, 598)

- **Retry is offered only when a retry can succeed: a 5xx, a 429, or no response at all.** One shared `isRetryable`
  helper (`isRetryable(undefined) === true`) gates every Retry; it is applied centrally in `ErrorBlock`,
  `publicErrorState`, `DataState` and `adminQueryState` (598).
- **Refusals (403 permission, module off, 404 not found, 409 conflict) show their decided copy and a way out** (Home,
  back, contact) and never a Retry; the census asserts Retry **absent** in those phases. A contextless order page shows
  an "unavailable here" notice. "Refresh usage" is hidden on a refusal; JoinPage shows a 403 as a ready card with Home
  (592, 598).
- Deliberately not gated (accepted): mutation-row retries, autosave retries, docs reloads, `window.location.reload`.

### Notifications (602, 605, 606, 608, 612, 620, 623)

The catalogue, defaults and customisation surfaces are in `docs/architecture/notifications.md`; the rules:

- **Mandatory security mail has no opt-out** and goes to every medium the person has VERIFIED: new-device and
  passkey sign-in, password, MFA and recovery changes, losing a staff/admin/money authority, `access_status` restricted
  or restored (605a). It uses one narrowly scoped security-purpose transport policy that bypasses optional preferences
  and quiet hours **only for that list**, and **never** bypasses suppression of a hard-bounced or lawfully-unsubscribed
  address or a revoked consent (606). Gaining a role is an optional operational notice, default on.
- **Quiet hours** are per member and apply to non-security, non-time-critical notices only: the inbox still records
  immediately; push/SMS/WhatsApp defer to the end of the window (605e).
- **Failure alerts:** the first integration/delivery failure alerts the space managers (inbox + email) at once, then a
  per-integration-and-kind cooldown (default 6 h, editable 1-24 h) applies, and continuous failure escalates to platform
  superadmins (default 24 h, editable 24-168 h). The cadence is **operator-owned (deployment)**; space managers cannot
  change it (605f, 608).
- **Quota warnings** at 80 % and 100 %: out-of-band email to space managers, once per period per key. Per-recipient
  quota pressure aggregates under one recipient-limit key per integration and period, and warning content never lists
  people's identifiers (608). Optional limit-summary recipient lists are operator-owned, can only **narrow** the current
  Space Managers (foreign/stale ids inert; absent = all; empty = tenant summaries suppressed); the mandatory quota email
  still reaches every authorised manager (612). Obsolete queued control/review mail is skipped by the latest-transition
  validity fence (612).
- **Hosting invoices** go to the space's managers (billing contacts): issued, due in 7 days, due tomorrow, overdue on
  days 1, 8, 15, 22 and 29, receipt on payment (605b, 606). Delivery reuses append-only audit receipts and redacted
  `EmailLog`s; no new receipt model (606).
- **Manual reminder** `payments area_reminder.send_reminder` has its own catalogue key (242(b), 620). **Event-payout
  eligibility hold and publish** notify the payee (money defaults: inbox on, email per preference). Any payments-ledger
  or machine-session-charge writer that creates or changes a debt a member owes must reach the member's charge notice
  or cite the existing producer (620).
- **No self-notification of one's own maker-checker action:** `settlement_awaiting_confirmation` does not notify the
  proposer; the confirmer(s) are notified (623).
- **`refund_request_approved` is sent only after the provider accepts the refund;** on provider refusal the payer gets no
  "approved" (staff get `approval_failed`); a retried approval of the same refund never re-notifies (623).
- **Staff-issued member cards send `card_issued` exactly like auto-issue.** A card job the requester cancelled sends no
  `card_job_finished` (623).
- Booking arrival/departure stay audit-only; booking reversal and issue resolution notify the member; gallery
  publication/withdrawal notify the author in the inbox; report triage `no_issue` is audit-only while the three
  liability-producing dispositions send an optional private notice to the borrower (605c/d, 608).
- Notifications are side effects of a workflow that already ran and respect module gates; Telegram stays outbound only.
  A drift-guarded notifications census (D15) classifies every writer; an event key is tested once on the transition and
  never on refusal (602, 620).

### Control-plane admin family coverage (621)

Django admin write views under `/control/` are proven by **one generated contract per ModelAdmin and URL kind**, derived
from the live admin registry with a drift guard in both directions, not per field. The contract asserts: only an active
superadmin (two-gate control plane) reaches it; CSRF is enforced; the ModelAdmin's own form validation refuses invalid
input with no write; a valid save writes exactly the model row plus its audit entry where the superadmin action routes
through a service (never direct status mutation); read-only/immutable models (audit, evidence rows, ledgers) refuse
change and delete. The D09/D11 guards credit a mount only when its generated contract ran green.

### Coverage-programme contracts (1.0.0, decisions 1139-1240)

- **Events encrypted reads and writes need a live admission tied to a caller (1206, 1232).** A web request wraps the
  encrypted-row work in `runtime_admission.standing_read(user, event, permission)`, `event_authority.require` or
  `admit_finance_read`; each is a live check that grants nothing without standing. A view that serializes
  tenant-encrypted rows (`AdminRequestSerializer`, payouts) with none of them fails with
  `EventsAdmissionRequired`, which surfaced as a 500 on the equipment-desk GET and the people's-choice payouts GET.
- **A caller-less worker admits through `notice_admission.run_admitted` (583, 1237).** The attendance round, invite
  update, legacy broadcast and order-reminder tasks have no actor, so each runs its notice writes under that one
  registered seam, which gives a single system admission for exactly that event; a gone event or switched-off module
  sends nothing and claims nothing. **Never swallow `EventsAdmissionRequired`**: swallowing it made rounds and
  reminders silently never send (a reminder was lost permanently after `reminded_at` was stamped). A new worker is
  not a new `COMMAND_CAPABILITIES` entry.
- **The refusal contract (733, 1204).** Staff standing without the action gets 403 `permission_denied`. No standing
  (a plain member, a member of another space, a foreign manager, a missing id) gets the SAME 404, byte for byte:
  status, code and body. `accounts/surface_policy` keeps the uniform 403 on event-ID staff routes (506, 625), and
  makerspace-id routes keep the concealing 404; each route's exact answer is pinned in `sweep_events_expected.json`.
- **The module gate answers first only to callers with standing (673, 1239).** Home staff get the typed
  `module_disabled`; a foreign, missing or plain-member id gets the bare 404, because the typed answer would reveal
  that the id exists. `except NotFound` around a space lookup must not swallow `SurfaceOff` (a `NotFound` subclass).
- **Every Django lookup miss answers the bare 404 body (1236).** `get_object_or_404` words a miss "No X matches
  the given query", which differs from a bare `NotFound` ("Not found.") and so tells a caller which ids exist
  elsewhere. Any route that mixes the two uses `accounts.bare_lookup.get_or_bare_404`; the API exception handler
  also maps a stray `Http404` to the bare body. Pk-only, query-string and body ids, and in-space reach checks (machine scope,
  stream scope, event permission) are where the mismatch hid. Home-control tests plus a stubbed twin live in `tests/oracle_body/`.
- **Sweep discovery mode must never run under `FLOW_GUARD_RELEASE` (1235).** `.sweep_discover` and
  `.sweep_sub_discover` flag files make the events sweeps record-only; both sweeps raise at collection when one is
  on under `FLOW_GUARD_RELEASE=1`. Remove both flag files after a discovery run: a stale flag once turned every later
  sweep run into one that asserted nothing.
- **The citation-relevance gate and its ratchet (1217).** `tests/flows/test_citation_relevance.py` statically checks
  that each test cited for an edit-flow cell references the route (URL name, path, view, called service, command or
  admin action, or a pins file) and its verb; the allowlist stays empty. `citation_ratchet.json` holds per-module
  ceilings of remaining suspects and **must stay at 0 for every module**, enforced under `FLOW_GUARD_RELEASE=1` by
  `test_edit_flow_coverage`. `citation_fixes.json` is an overlay applied by `guard_core.load_registry()`; matrix
  files are not edited, and `raw=True` returns the unfixed registry.

### README, landing page and docs hosting (577, 578, 601, 603, 604)

- Each product serves its own docs at `<domain>/docs` (for SpaceWorks the in-app DocsPage); there is no `docs.<domain>`
  site or docs repo. The design system lives at `system.<domain>` (577, 578).
- The README states **every module with its gates, money behaviour and off-behaviour**, verified against the module
  registry (design rule 12.4 item 3; 630, 631). It and `docs/FEATURES.md` share one Mermaid `flowchart` of module
  connections drawn only from real `requires`/parent links and cross-module code links, with prose per edge in
  `docs/FEATURES-INTERCONNECTIONS.md`. Screenshots are light/dark pairs with light as the default `<img>` (632). The
  landing page and `/features` carry the marketing catalogue; `docs/MODULES.md` stays the developer reference (601, 603).
- README links must work on GitHub: link the in-repo docs (`docs/FEATURES.md`, `docs/MODULES.md`,
  `docs/choose-your-hosting.md`), no root-relative app routes and no invented hostname (604).

### Tenant days, report windows, input bounds and concurrency (1.0.0 defect wave, decisions 684-701)

- **Tenant-day rule (627, 684).** A counter, limit, notice or report that speaks of a "day" or "month" uses the
  space's own timezone, never `.date()` of a UTC instant. Calendar report filters are `CalendarDateRange` values
  (`operations/report_date_ranges.py`) that remember the dates they were built from; every reader that needs the
  covered days calls `range_days()`, which returns the first day and the EXCLUSIVE end day. A rolling window (scheduler
  `now - timedelta`) is aware instants whose day is the UTC accounting day, and a window ending mid-day counts that
  day (a reviewed behaviour change). Ten report builders and the volunteer-hours, certificate share card,
  achievements, loan throughput, device report, join funnel, card printing and filament-trend sites follow it.
- **Evidence rollups use the space's local day from a recorded cut-over (685, superseded by 2082).** Finalised
  revisions are never rewritten. `ReportRollupCursor.bucket_zones` records the zone of each run of buckets
  (`operations/report_rollup_zones.py`); a cursor with none used the deployment zone. The first finalisation after
  the change records that zone, and the space's zone starts at its first local midnight at or after the watermark;
  a later zone change does the same, so the bucket before the cut-over is shorter than a day and there is no gap or
  overlap. Both halves of `evidence/reports.py` read each bucket in its recorded zone. Do not bucket by the current
  zone directly, or old buckets move to other dates.
- **Input bounds (696, 700, 701).** Every writable serializer field has a declared bound derived from its model column
  or DB constraint, never tighter than the frontend payload or stored data needs. `apps/core/input_bounds.py`
  `MaxItemsValidator` bounds `DictField`/`ListField`/JSON bodies by item count (a string counts characters). Noteworthy
  caps: JSON child values 50,000; member-import strings 100,000; editable description 20,000; maintenance summary
  10,000; `asset_qr_payloads` 2,000; re-auth passwords 4,096; the recovery `acknowledgement` 1,000 (the required text
  is 224 characters; a cap of 200 made quarantine impossible to acknowledge). A new serializer field without a bound
  fails the schema census; raise a bound rather than remove it.
- **Concurrency (698, 699).** The lock certificate requires `select_for_update` and the write in the SAME still-open
  atomic in the writer's frame. Three real races were fixed: `staff_card_services.record_print`, `trials.remind` (mail
  via `on_commit`) and `browser_alerts._deliver` (push before the transaction). Never do mail or push I/O inside a
  locked transaction (613).


## Member groupings and grouping-scoped staff (decision 960)

- `apps/groupings` is a CORE app (never tombstoned): a `StaffGroupingScope` row narrows authority, so removing the app would silently widen what a scoped lead sees. It has no module key; `membership.groupings` and `membership.grouping_scoped_staff` switch it.
- **The seam is `makerspaces/member_unit_scope.py`, not a second filter.** `narrow_by_unit_lookup` ANDs the grouping scope (`groupings/scope.py`) onto the unit scope for every consumer (register, roster, requests, renewals, reports, card scan, collection sheet payers). Values of one dimension are ORed, dimensions ANDed; a tree value covers its subtree; a member with no value in a scoped dimension is hidden. A unit-path lookup the grouping scope cannot translate FAILS CLOSED (empty). Organization grants and superadmin are never narrowed. Never filter by grouping in a view.
- A scoped actor cannot hand out a value outside their scope, clear a scoped dimension, or change space-wide settings or any staff scope (`grouping_scope_forbids` / `unit_scope_forbids`).
- Smart groups: `groupings/smart.py` -- `evaluate(group, membership)` and `smart_group_queryset(group, space, actor=, base=)` share the leaf matchers in `smart_facts.py` and must agree; the compiled queryset starts from the viewer-narrowed community members of ONE space. Answer and age facts live in encrypted columns, so they are matched in Python and compiled to `pk__in`; sensitive answers never match. Leaves are NULL-safe so `NOT` of a member with no term/plan is true.
- The activity feed (`audit/views_activity.py`) reuses the audit reader tenant and area scope and, for a scoped viewer, shows only entries about in-scope members (via `membership_id` meta or the membership target) plus their own actions; anything with no resolvable member subject is hidden (fail closed).
- Every audit action is a literal string at its call site (no ternary action names: `DYNAMIC_EXACT_ACTIONS` guard).
- **One rule for every surface that names a PERSON (decision 963).** Any staff endpoint that returns or acts on a member goes through `member_unit_scope`: `narrow_memberships` / `narrow_user_queryset(qs, actor, space_id, user_lookup, action)` for lists and pickers, `require_member_in_scope` / `require_user_in_scope(actor, space_id, user_id, action)` for one person (a 404, identical to not-found: no existence oracle). A person with no membership (guest, account-only borrower) belongs to no scope, so a scoped actor never reaches them. Pass the surface's own concrete action (an organization grant of THAT action lifts the scope). Aggregates take `actor` and compute over the scoped members only, labelled with `meta.scope = in_scope_members` (`operations/report_member_scope.py`; the runner passes the actor for `SCOPED_MEMBER_REPORT_KEYS` and `COMPLETENESS_ACTOR_REPORT_KEYS`). Area workflow lists (loans, bookings, shop orders, repairs, incidents) stay area-scoped by their area role: the member scope applies to the member register, person pickers, person-naming exports, aggregates and acts on a member. Adding a new member-returning staff route means calling this rule; a route that skips it leaks a scoped lead's out-of-scope members.
- **What belongs to no unit belongs to whole-space staff (decision 2242).** Discounts, prices, rental timing, tax, refund rules, currency, gateway settings, the public card check, donor lists and receipts, sponsor payments, ID programmes, staff cards and event budgets answer 403 `unit_scope_forbids` to a role limited to one unit. Decision 2252 widened it to EVERY whole-space setting: modules and features, borrowing rules, security settings, message destinations and wording, the public page's images, the domain, archive requests. The gate is shared: `settings_authority.decide` refuses every setting key, `switch_off_guards.require_switch_authority` every module or feature change (called BEFORE the write, because the unit limit is itself a switch), `require_space_wide` / `require_space_wide_any` the rest; reading stays open, without secrets. A person such staff add (new account, invitation, walk-in) lands in their own unit (`membership_join_units.unit_for_added_member`); someone who is or was a member outside it answers like a stranger, and only whole-space staff bring them back. A password reset outside the unit is a 404. A limited role still reads discounts for everyone and for its own members. Waiving a loan fee or raising a damage charge needs the borrower in the unit (checked in the service, under the lock); reading a loan stays with the area role (963).
- **What a unit-limited role may not touch on screens, tests, budgets and devices (decision 2296).** Presence privacy, the now page, screens and Anthias players are read by everyone who may open settings and changed by whole-space staff only (`presence.policy.require_staff(settings=True)` and `staff_space(write=True)`). An event's travel budget is whole-space to read and to change (`event_reimbursements.person_scope.require_budget`, `transactions.WHOLE_SPACE_ACTIONS`), and a limited reviewer's request rows leave out `available_minor` (`sees_pool`); the staff claim form reads `staff_claims.claim_settings`, which has no amount. A To-Buy item belongs to the unit of the person who added it: limited staff mark only those bought or received, and an item the system raised is whole-space (`procurement.access.require_own_unit`). A test every unit takes is changed by whole-space staff (`forms_quiz.services_quiz._locked_space`). Limited staff get no `value` of `scan.reported`. A new key for an adapter that is or was in use, or is already bound, is whole-space only, checked when the enrollment is opened and again, against the person who opened it, when it is completed (`devices.services_enrollment.serves_every_unit`). Revoking such an adapter, unbinding, and a binding's safety config are whole-space too; a limited role binds only a machine added by a person of its unit that no active adapter serves (decision 2311, `services_adapter_admin.require_bind_in_unit`, `require_binding_change`).
- **Access, records and shared set-up follow the same limit (decision 2301).** Room, event and series access goes through one lifecycle (`makerspaces/resource_grants_services.py`): a role limited to one unit sees and takes away the access of its own people, never adds any, and a waiting invitation is refused when its sender has been limited since; the same holds for the door access of a speaker. One direct loan's photo and timeline answer 404 outside the unit (`hardware_requests/loan_scope.py`), reviewed loans stay area work (963), and an item's chain of custody names borrowers of the unit only, like the lending history (2204). A booking broadcast reaches the bookers of its author's unit. Evidence retention, every API client write, the mail server test, machine type forms, materials, templates, set-up and consumable prices, and a room's price (its form AND its price card) are whole-space only; the other fields of a room stay area work.
- **Event tools stay in the unit, and only a person's own code crosses it (decision 2303).** Staff limited to one unit get badges of their unit; for anyone else the badge desk answers one badge, to a POST of that person's check-in code, holding only what its design prints (`badge_desk.only_printed`), never by id and never as a list. An assignment does not widen a unit limit (2219): stage reviewers neither read nor score outside applications and `admission_stage_assign.outside_pairs` keeps the planner from giving them any. A price save that would refund people who paid needs whole-space staff (`price_drop/hook.require_refunds_for_everyone`), in the preview too; other price edits stay open.
- **A notice is for the whole space or for one unit (decision 2242).** `SpaceNotice.unit` null means everyone; staff limited to one unit post only to it, never publicly, and see whole-space notices read-only (`can_edit`). Members see their unit's notices and those of the units above it (`notifications/notice_units.py`). A unit's notices are purged with its unit data, so they never turn into whole-space ones.
- **Nobody hands out more access than they hold (decision 2240).** `makerspaces/staff_limits.py` is the one place: a manager limited to a unit or grouping sees and changes only staff rows limited inside it, and every staff row or invitation they create carries their own limits (`StaffInvitation.limits_snapshot`, frozen at sending). They set nobody's limits and reset nobody's MFA.
- **A machine's records follow the person, the machine does not (decision 2240).** Cards, PINs, access logs, printer jobs and their files go through `devices/member_scope.py` or `require_user_in_scope`; a job whose request is gone is hidden. Live watch and machine state stay open and carry no name, title or file name. A space export and the 3D-printer money report need a whole-space role (403 `unit_scope_forbids`), an export again in the worker and at download.

## Who can use (eligibility policy, decision 977)

- `apps/groupings/eligibility.py` is the ONE place audience is decided: `evaluate / check / require`. Rule rows live in
  `groupings.EligibilityPolicy` (area + `item_key`; "" = the space default, "room:12" an item override); rule shape and
  validation in `eligibility_schema.py`. Audiences: public, signed_in, members, plans, units, smart_group, organisation,
  certified_for, staff, invite; modifiers: min_age, guardian_consent, good_standing, member_priority_days.
- **No row means the area's built-in behaviour.** An upgrade never opens or closes anything; hooks are no-ops until a
  Space Manager saves a rule. A hook ADDS a refusal on top of the existing gate, it never replaces one.
- Refusal is 403 `eligibility_refused` with a `code`/`reason_code` (e.g. `members_only`, `plan_required`); a deleted or
  archived smart group fails closed (`group_required`). Staff acting for a member bypass the hook.
- Hooked entry points: booking create, event registration, public loan request, machine session start, shop checkout,
  guest-pass issue (sponsor), public inventory list/detail. Settings: `GET/PUT admin/makerspaces/<id>/eligibility[/<area>]`
  (manage_makerspace), audited as `eligibility.policy_updated`. It has no module key: it is core, like groupings.


## Account profile photo and member card photo review (JOIN-D, decisions 11-13)

- **The profile photo is account-level and private.** `accounts.AccountProfilePhoto` (one row per person) holds a face in the
  private bucket under `account/<user_id>/profile/<uuid>` -- the account namespace the storage reservations exempt from every
  tenant budget. It is NOT the public avatar (`makerspaces.AccountProfile.avatar_key`). Upload is a staging-only presign and ONE
  server finalize (`accounts/profile_photo_storage.py`): consent required, EXIF/GPS stripped by the re-encode, long edge
  capped, stored type is what the server wrote. The crop box is four 0..1 fractions kept for re-editing; the server never cuts
  by it. It is omitted from every tenant export and dump, travels with the account (`UNIQUE_RESOLVE` merge row, purge via
  `account_purge`, subject export section `account_profile/profile_photo.json` with no key), and the object is
  coordination-only in the backup ownership registry.
- **A card holds its OWN copy.** "Use my profile photo for my card" (`cards.profile_photo`, default on, route
  `member/makerspaces/<id>/member-card/photo/from-profile`) stages the bytes under the card's own `member-cards/<space>/` key and
  promotes them through `member_card_storage.finalize_photo`, stamping THIS space's consent. Cards stay immutable in shape:
  removing or replacing the profile photo never touches a card, and revoking a card never touches the profile photo.
- **Approval is opt-in per space** (`cards.photo_approval`, default OFF). With it on, a photo the HOLDER supplies (their upload,
  a profile copy, the join form's photo -- `actor` is the holder or None) is `pending`: `member_card_storage.photo_bytes` returns
  None, so it is in no print, preview or eraser job. Staff-supplied photos are never pending. Withholding follows the ROW's state,
  not the switch: turning the switch off never prints an unreviewed photo. Reject deletes the bytes and keeps the staff note
  (scoped PII, never audit meta). Decision route `admin/member-cards/<pk>/photo-review` needs MANAGE_MEMBER_CARDS and the actor's
  member-unit scope; the Requests-hub `card_photo` source (`operations/requests_hub/sources_card_photo.py`) lists pending rows.
- **A photo change flags `photo_reprint_needed`; the QR is never rotated.** Set when a card that was printed (or already had a
  photo) changes photo; cleared by `record_print` unless the photo is still withheld. The background-eraser staleness behaviour
  (`_purge_stale_cutout` on commit) is unchanged because every path still goes through `finalize_photo`/`replace_photo_bytes`.
- A join photo that arrives after the card exists is applied by `card_designs/join_photo.py`, subscribed to the join contract
  (`on_form_completed`, `on_membership_activated`); it never copies the profile photo behind the applicant's back.

## Durable member answers and "complete your details" (join package, decisions 7 and 10)

- `apps/member_answers` is a CORE app (never tombstoned): it holds encrypted personal data that must stay readable, exportable and erasable. It has no module key; `membership.member_answers` and `membership.details_gate_access` (default off, needs the first) switch it, and everything is inert while they are off (nobody is incomplete, nothing is asked, no reminder is sent, stored answers are kept).
- `MemberAnswer` is one row per (membership, question key); `value` is scoped-PII text (registry `encryption/registry_member_answers.py`). The per-request snapshot (`MembershipRequest.application_answers`) stays the audit record and version; a form change never rewrites or deletes a stored answer.
- **Completeness is a comparison, never a flag.** `member_answers/completeness.py` compares the stored answers (durable rows, with the admitting application's snapshot filling any question that has no durable row yet) with the required, currently visible, member-typeable questions of the form the member's plan uses (`requirements.py`: the space form, or the plan's own). Adding a required question makes members incomplete; relaxing or removing one clears them. Files and derived ages are never required of a member.
- **Every write goes through `store.record_answers`** (row read FOR UPDATE, one transaction) and writes `membership.answers_changed` with the changed question KEYS only (`membership_answer_audit.record_keys`) -- never a value. The member's own path is `services.save_details` (`PUT /member/makerspaces/<id>/details`, own membership only, validated by the join form's own validator); the join flow feeds it through the `join_contract` hooks (`on_form_completed`, `on_membership_activated`) and the renewal re-ask (`confirm_renewal`). The copy is best effort: a failure is logged and never undoes an activation or renewal.
- Staff surfaces never loosen scope: the register `details=incomplete|complete` filter (`member_register_filters._apply_details`) and the smart-group condition `{"field": "details", "op": "incomplete"|"complete"}` (registered into `groupings/smart_extra.py`) only shrink an already viewer-narrowed set, decrypt at most `completeness.MAX_CANDIDATES` members, and the evaluator and compiler share `completeness`.
- A held renewal: `membership_renewal_conditions.hold_reason` returns `details` while the member is incomplete (the renewal opens on the next sweep once they complete). Current access is never blocked unless the space turns on `membership.details_gate_access`, which only makes the details endpoint report `blocking: true` and the member area open the task at once.
- Reminders: `reminders.send_details_reminders` (rides the hourly membership sweep, one tenant at a time) sends the catalogue event `("members", "details_needed")` at most `MAX_ROUNDS` times a week apart; the envelope is re-checked at delivery and a member who completes has the bookkeeping cleared.
- Erasure: the per-space erasure (`membership_erasure.anonymise`) and the account-deletion scrub (`account_purge_scrub.scrub_tenant`) call `purge.erase_for_membership`; the capability purge plan for `membership.member_answers` deletes both tables for the space. Tenant dumps carry the rows with the membership; a stub-linked person's answers never travel.

## Membership pause, space notice board and lost and found (COMP-4, decisions 976-980)

- **Pause (`membership.freeze`, `membership.freeze_self_service`)** is a `MembershipFreeze` row per pause (one ACTIVE per membership, DB-enforced). While it is active and the switch is on (`membership_freeze.is_frozen`, inert with the module or switch off): `raise_renewal`, `raise_term_start` and `create_for_active_membership` raise nothing, `membership_renewals._process` skips the membership (the term neither expires nor renews), `create_term` refuses, `request_access.require_current_term` refuses borrowing whatever `lapsed_members_cannot_borrow` says, and `membership_plan_payment_mode.rail_blocked` refuses an online rail for its renewal. A new charge seam on a membership term MUST ask `is_frozen` first.
- **Resume** (`membership_freeze_services.end_freeze`, by staff, the member, or the hourly sweep `membership_freeze_sweeps.run_freeze_resumes` piggybacking `run_membership_renewals_task`) moves the paused term's `ends_at` (and `grace_until`/`renewal_retry_at`) and every LATER active term's start and end by the span actually paused, and writes a `TermStanding.EXTENDED` history row. A pause is never deleted. Pause and resume notices on the member dashboard are derived from the member's own freeze rows (`membership_freeze.freeze_notices`), so the "member notices come only from the member's own rows" rule holds. No outbound mail is sent at pause or resume.
- **Notice board (`notifications.notice_board`)**: `notifications.SpaceNotice` / `SpaceNoticeDismissal`. It is the SPACE speaking, served by its own member endpoint labelled `space_notice`; it is never merged into the dashboard's derived notices feed. A notice is never deleted (remove stamps `removed_at`/`removed_by`); every post, edit, remove, dismissal and announcement is audited with ids and flags only, never text. Audience `members` is read by active members only; `public` is also served by `GET /api/v1/public/<slug>/notices/` (live ones, no author or audit fields). A newly pinned, already-live notice is announced ONCE (`announced_at`) through the existing member-broadcast envelope, in its own savepoint, only while `membership.broadcasts` is on; a notification failure never undoes the post. The hourly go-live sweep (`notice_sweeps.py`) sends a scheduled one with the poster's live authority, or, when the poster is gone or no longer manages members, as the space itself (decision 2075): the `MemberBroadcast` has no creator, the envelope context carries `authority: space` and the `notice.announced` audit row has no actor. Delivery admits a creator-less broadcast ONLY with that marker and the whole-space segment, so a person's broadcast whose account was purged never becomes deliverable.
- **Lost and found (`membership.lost_found`)**: `makerspaces.LostFoundItem`, status `found` then `claimed` (handed over) or `disposed`, forward only (also a check constraint). A member's "this is mine" is a claim request that changes no status; one open request per item. Items are never deleted.

## Tests / quizzes on the form engine (`apps/forms_quiz`, decisions 975 and 978)

- A test is a v2 form validated with `context="quiz"`; only that context may carry the answer key. Members only ever receive `strip_for_member(schema)` (points and `manual` survive; `correct` and feedback never do) and, per `show_results`, `member_view` of their own attempt.
- Every save that changes the schema writes one immutable `FormVersion`; an attempt is graded and reviewed against the revision the member received, never the live schema.
- `submit_attempt` locks the membership row, so the attempts limit cannot be beaten by two simultaneous submits. `QuizAttempt.answers` is scoped-PII encrypted text; the verdict in `result` carries no answers.
- Staff routes need `manage_members` + `membership.quizzes` (404 when off or across spaces, 403 without the action) and narrow people by the member-unit scope (`allowed_member_ids`). A pass grants nothing (decision 978: no certification or induction link).

## Member skills and projects (decisions 978-982)

- **Skills are self-declared, projects are open.** The data is the member's own `AccountProfile.skills` (level 1 learning, 2
  proficient, 3 can teach) and `AccountProject` rows; there is no taxonomy, certification link, verified badge or
  endorsement, and no per-project audience. `AccountProject.public_visible` means *published* (false = draft: only the owner and
  teammates see it).
- **One visibility rule** lives in `makerspaces/showcase_projects.py` (`visible_projects`, `project_payload`): a project lists on its
  owner's profile and on every teammate's, on the public `/@handle` card and in the space gallery. Whether a person's projects show
  at all is still their profile's `show_projects` switch; skills still obey `is_visible` and `show_skills`.
- **Teammates are auto-accepted** (no confirm step) and may edit the project, but only the owner deletes it or manages the team;
  anyone may remove themselves. A teammate must share an active space with the owner and be a listable, visible account; every
  refusal is one 400. Minors are never shown on someone else's project to non-editors; the open web shows only teammates with a
  public handle (decision 549).
- **Staff hide is per space.** `ShowcaseHide` (the only tenant-scoped model) hides one member's skill or one project from THIS space's
  directory and gallery. It never edits the account row, and a scoped actor (`member_unit_scope`) can only hide members in scope.
  Both staff and member routes need the default-on capability `membership.showcase` (404 when off, hides kept).
- **Images use the existing member public-image pipeline** (presign, finalize, content sniff, key-collision refusal, storage charge
  to the space whose namespace minted the key). The banner is `AccountProject.image_key`; gallery images are `ProjectImage` rows
  (max 12) and count as holders in `public_image_key_in_use`, the ownership registry, `recompute_storage` and the account purge.
- `ProjectImage` and `ProjectTeammate` are account-level (omitted from tenant exports and dumps like the rest of the profile);
  `project_id` on `ShowcaseHide` is a bare integer and is not remapped by a tenant dump.


### Project teammate safeguards (decision 987, SECFIX-JOIN F-4, TEAMMATE-UI)

Owner decision 981 keeps teammates **auto-added** (no confirm step for an adult), so the safeguards sit around it:

- **Notice.** `ProjectTeammate.seen_at` is null until the person sees the add. `GET member/project-notices` returns `invites`,
  `added` (unseen only) and `blocks`, each with the other person's **display name only** (never handle or contact detail);
  `POST` marks them seen. The member Projects tab ("Project notices", `features/showcase/ProjectNotices.tsx`) renders it, and
  renders nothing when all three lists are empty.
- **Leave = block.** A teammate who removes themselves, or a person who declines an invitation, writes a `TeammateBlock`
  (per owner and person, across all of that owner's projects). The owner cannot re-add them and gets the same generic 400
  ("That person cannot be added.") as for "no such person" or "not in your spaces", so a block is never an oracle. Only the
  person lifts it (`DELETE member/project-notices/blocks/<owner_id>`, "Unblock"). The leave dialog says this before it acts.
- **Rate limit.** An owner adds (teammates plus invitations) at most 20 people an hour; the 21st is a 429.
- **Minors are invited, never added.** An account a space recorded as under 18 becomes a `ProjectInvite`. Accepting needs
  the minors rules' guardian consent (400 `guardian_consent_required` otherwise); declining writes the block. A pending
  invite is not a teammate, so no profile, `/@handle` or gallery read lists the project for them. The add response is the
  project without the new person, which is how the owner UI knows to say "Invitation sent".
- **Frontend.** All routes are member-only (`memberRequest`); query keys carry the account id
  (`["member","project-notices",selfId]`); every notice write also invalidates `["member","projects"]`.

### Member page and staff 360 stay one set (decision 977, INTERCONNECT-FINAL)

- The staff member 360 (`admin_api/member_activity.py`) has a `membership` area (`member_activity_membership.py`) that mirrors what
  the member sees under "You in this space": plan, live pause, live card, groupings, certifications, tests passed, pending
  lost-and-found claims and published projects. Each fact is read only while its capability is on (an off feature adds no key, never
  a zero); counts go to every staff viewer the 360 admits, linked rows (a pause, a claim, a test awaiting grading) only to
  `manage_members`; the unit/grouping narrowing is the view's `require_user_in_scope`. A new member-page section must add its fact
  here in the same change.
- Unseen project notices (invitations plus "you were added") badge the member nav's Account tab (`useProjectNoticeCount`); blocks do not count.
- `GET member/makerspaces/<id>/machine-access` also returns `tagged_out_machines` (empty while `safety.tagout` is off) so the locked-out
  notice shows under the machine a member holds access to.
- Requests hub sources `lost_found_claim` and `quiz_grading` (people area, `manage_members`, unit-narrowed) open their desks; staff search
  entities `lost_found` and `quizzes` follow the same gates.
