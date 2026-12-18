---
title: Memberships
group: Areas & modules
order: 70
summary: Plans and terms, renewals, the join funnel, the member dashboard, member accounts and presence check-in by location.
---

# Memberships

Memberships is the community layer: who belongs to the space, on what plan, for how long, and who is in the building right now. It sits on top of **member accounts**, the sign-in system for people.

## What it does and who uses it

| Who | What they do |
| --- | --- |
| Visitor | Asks to join, picks a listed plan, follows a join link from an event ticket or guest pass. |
| Member | Pays dues, renews, sees their own history, cards and notices, checks in. |
| Space Manager | Approves joins, manages plans, terms, renewals, the member register and member cards. |
| Staff at the desk | Check members and walk-ins in and scan member cards (card scanning only identifies a person). |

Three modules: `member_accounts` (self sign-up, password, social and phone login, the member area), `membership` (join requests, plans, referrals, profiles, directory, cards) and `presence` (time-limited check-in). Staff sign-in is core and is never switched off by any of them.

## Switching it on and off

- `member_accounts` is **on by default** for new spaces. A space can deliberately turn it off to become account-less; then accounts exist for staff only and borrowers use a name, phone and email-code form.
- `membership` is off by default and **requires member accounts**: installing it adds them automatically.
- `presence` is independent and off by default.
- With Membership off, people can still borrow and book (any signed-in account), staff can create walk-in records, and waivers stay. What goes is enrolment, plans, referrals, profiles, the directory and member cards. Charges for membership become inert.
- Feature switches include plan rules, public plans, the renewal desk, member import (CSV or Excel, and a shared Google Sheet), admission tools, member numbers, titles, consent ledger, erasure requests, history, register tools, insights, monthly summary, auto-renew, lifecycle mail, self-service, self-export, ID programmes, wallet passes, guest passes, day passes, minors, volunteer credit and the join funnel. All start off.

## Key settings

- **Plans:** rolling, financial-year, fixed end date or lifetime; new and renewal prices; per-plan joining fee, rejoin rule, payment timing and join mode; included booking and machine hours per term; per-plan borrowing limits.
- **Terms** freeze their price, joining fee, currency and type, and every standing change is written to an append-only history.
- **Renewals:** local-day opening, bounded checkout retries, a promised grace period (grace delays borrowing lapse and never auto-revokes), an optional rule that lapsed members cannot borrow.
- **Refund policy per plan:** full refund within a number of days of term start, then pro rata or a percentage, then none, with an optional fee.
- **Presence:** privacy of names, expiry presets (1 to 4 hours), and `presence.geofence` (on), a location check that requires an in-range device reading for self check-in. Staff can check people in without it. GPS can be spoofed, so treat it as a courtesy check.

## Main flows

```mermaid
flowchart TD
  visit["Visitor opens Join"] --> source{"From where?"}
  source -- "Plan page" --> plan["Choose a listed plan"]
  source -- "Event ticket or guest pass" --> funnel["Join form pre-filled"]
  plan --> req["Join request"]
  funnel --> req
  req --> review{"Staff review"}
  review -- approve --> pay{"Joining fee or dues?"}
  review -- decline --> end1["Declined with reason"]
  pay -- yes --> charge["Charge raised"]
  pay -- no --> active
  charge --> active["Membership active, member number and card"]
  active --> renew["Renewal charge opened before term end"]
  renew --> lapse{"Paid?"}
  lapse -- yes --> active
  lapse -- no --> grace["Grace, then lapsed"]
```

```mermaid
sequenceDiagram
  participant P as Person
  participant D as Presence service
  participant S as Staff desk
  P->>D: Check in (location verified)
  D-->>P: Session with expiry and status
  S->>D: Check in a walk-in without location
  D->>D: Expiry, then renewal notice
  Note over D: The public now page shows current rows only
```

**The member dashboard** is gated on the Membership module: request history, returned items, membership fee and outstanding amounts per currency, and a notices feed derived from the member's own records. Payment visibility is separate: any active, unrestricted account that owns a charge can see and pay it, even without a membership.

**Guest passes, day passes and minors** hang off Membership: a guest pass is a dated permit, a day pass is a paid one-day pass with no automatic credit toward joining, and minors need a guardian's e-signed consent according to the space's settings.

**Member units (districts, chapters, branches)** are a switch (`membership.units`, off by default) for clubs and associations that run several groups inside one space. A space names up to four levels (for example State, District, Chapter) and builds a tree of units, each with a short code (1 to 6 capital letters or digits). Members belong to one unit; the join link `?unit=CODE` (or an invite link that preselects a unit) puts a joiner in the right one, and a plan can be limited to some units and everything beneath them. Each unit can carry its own offline payment instructions; a unit without any shows its nearest parent's. A member sees their own unit's instructions (and which unit they came from) on their charge instead of the space-wide ones, and the space's UPI QR is hidden then, because it points at the space's account; a member with no unit, or whose units have none, sees the space-wide instructions. A unit-scoped staff member can list, record and settle only the charges of members in their unit (an out-of-scope charge answers not found, also on a collection sheet), and their cash-in-hand figure covers only their own receipts. Units are archived, never deleted. A second switch, `membership.unit_scoped_staff`, lets a Space Manager confine a staff member to one unit: their member list, join requests, renewals and register then show only that unit and the ones under it, and they cannot change space-wide settings. Superadmin and organization governors are never narrowed. Importing members can land them in a unit, and in "verify" mode each row waits for the unit lead to approve it before any invitation is sent. The number of units can be capped per space (`member_units`).

**Asking an applicant for changes** (`membership.ask_changes`, off by default): a manager can send a pending join request back with a note. The applicant gets a notice, edits their answers and resubmits; the request returns to the review queue (or to vouching, keeping the vouches already given). A request can be sent back up to three times, so the loop always ends; the applicant can still cancel it and staff can still decline it, and its expiry clock restarts when it is sent back.

**Join order, automatic approval and Hold** (`membership.join_order`, `membership.auto_approval`, `membership.hold_requests`, all off by default): who may join (open, approval, invite only, vouch, closed) and when the form is asked are separate choices. Form first is the shipped behaviour. Request first lets a person send a short profile-only request; when staff accept it the person has a due date (the space's "days to complete the form", 7 by default) to fill the form, gets one reminder two days before it is due, and then the request returns to staff to approve. Direct asks for the form up front and activates the member automatically once it is complete and, for a paid plan, payment has been received (online or recorded in hand, per the plan's payment mode). A plan can override the space's order. Automatic approval checks a short list of conditions you choose (verified email, verified phone, age range, an existing smart group, payment received, joined through an invite link, unit); if any is unmet the request waits for staff, and the audit log records which conditions passed and failed. An invitation or invite link only unlocks the applicant (it can preset the plan, unit and grouping values); the chosen order then applies, and the public page shows "Invite only" with no apply button. Staff can put a pending application on hold with a note and an optional expiry; a held application does not expire.

**What the join form collects** (`membership.join_photo`, `membership.join_contact_fields`, both off by default): each plan chooses whether the form asks for a member-card photo (off, optional or required) and for a phone number and a state (hidden, optional or required). On approval the phone fills the account only when it has none, the state becomes the member's state code for GST place of supply only when none is recorded, and the photo goes to the member card with the consent the applicant gave and never replaces a photo the card already has. Join forms can also carry section headings (a heading above a question, no answer) to break a long form into parts; a heading only shows while a question below it is shown. In the staff console the three switches and the register's bulk switch sit under Settings › Joining and the register, the plan form gains a "Join form extras" block, and the join-form builder gains "Add section heading" and "Can print on the member card" once the space's form is switched to the new builder.

**Register, roster and bulk actions** (`membership.register_bulk`, off by default): the member register, the roster and the "print cards for everyone matching" job all use one filter (search by name, email or member number, a standing chip such as expiring or lapsed, plan, title, unit). From the register, up to 200 members at a time can be given a title, moved to a unit, sent a renewal reminder, issued a card or emailed their card. Each member is handled on their own and gets a result, so one refusal never stops the rest; members outside a unit-scoped manager's unit are never touched.

## Money it can raise

`charges.membership` records joining fees, dues, renewal charges and day passes. Online payment is `payments.membership`. An approved membership refund ends the term it paid for unless staff choose to keep the membership. See [Payments](payments.md).

## Notifications it sends

Join request updates, renewal reminders, lifecycle mail (owner-only), card ready, presence expiry, broadcasts, and a monthly staff summary. Members can mute optional families.

## Reports and analytics

Join-month cohorts, retention at 3, 6 and 12 months, MRR and ARR per currency (MRR needs finance access and is a projection, separate from collected revenue), the member register export, renewal, collection, expiry-calendar, win-back and funnel reports. Also: collected revenue by plan (cash collected net of refunds, unlike the MRR projection), a 30, 60 and 90 day renewal forecast, and the median and 90th-percentile wait for a membership application decision. With member units on there are two more count-only reports, a **unit league** (active members per unit including the units beneath it, members who joined in the period, requests waiting) and a **level league** (units and members per level); they never show a name or an amount. A unit-scoped staff member sees their own unit's figures only in these reports, the renewal forecast, the approval times and the collected-revenue report.

## The global member profile

Each person has ONE profile for the whole platform, addressed by their username (handle). It is visible to every signed-in user by default and the person can hide the whole profile or any section (status, about, experience, education, achievements, projects, skills, links, interests, events attended, spaces and organisations, certifications). Showing it to the open web (logged-out visitors, search, share cards) is a separate switch that is off until the person turns it on with fresh consent. It lists the spaces and organisations the person is an active member of, their attended events and verified achievements (published hackathon results from any space; attendance and roles only from spaces they belong to, never private or unlisted events) and the achievements they typed themselves, clearly labelled "self-reported". A person can import one of their own hackathon submissions as a project. Everyone must have a username: sign-up asks for one (pre-filled with a suggestion) and existing accounts without one see a blocking "Choose your username" step. A space's member directory shows only that space's members, with name, headline and avatar. Members whose profile was open before get a one-time notice.

More detail for operators: [The global member profile](../how-to/member-profile.md) and [Usernames](../how-to/usernames.md); for staff access and staff ID cards see [Give someone a role](../how-to/roles-and-handover.md).

## Member cards: numbering, titles, organisation design and desk printing

Every member holds one card, even when the space belongs to an organisation: the same number, QR and check page serve as both the space and organisation membership card, and the design may show the organisation's name too.

- **Numbering** (`membership.card_numbering`, off by default): a prefix and pattern such as `{PREFIX}-{YYYY}-{SEQ:4}` per space and per title. Tokens: PREFIX, SEQ, MEMBER, YYYY, YY (the SEQ counter restarts each year when the pattern has one). A new pattern is a draft that goes live when its card design is published. The number is frozen on the card when it is issued and survives reissue and renewal.
- **Title cards**: each title shows whether it inherits, has a draft, is published or has unpublished changes, plus how many live cards carry it. With `membership.title_card_reissue` on, changing someone's main title reissues their card (same number, new QR; the old printed card says "A newer card was issued").
- **Organisation default design**: an organisation can set one default card design for every space it owns. It needs card management in all of them and is used after a title or plan design and before the space's own default.
- **Join answers on the card**: mark a question "printable" in the join form and a design can place it. Sensitive questions never print.
- **Bulk jobs from the register**: choose cards by the same filter as the member register (search, plan, role, title, standing) instead of ticking each one.
- **Scanning a check link as staff** shows who the member is and offers renew, record payment or revoke, only to staff who may scan cards in that space. Anyone else sees "not found".
- **Staff ID cards** (`membership.staff_cards`, off by default): one card per active staff member showing their name,
  photo (their member-card photo, if they have one), every role they hold and, for Machine Managers and Technicians,
  the machine types and machines they look after. It has its own number scheme (`STF-0001` by default), its own
  design (the member looks with a STAFF band) and a public check page that shows name, "Staff", roles and
  valid/revoked, never contact details. The card ends by itself when the staff access ends (role row revoked, account
  disabled or restricted) and is reissued, same number and new QR, when the roles change; a card problem never blocks
  the staff change. `membership.staff_cards_auto_issue` issues one as soon as a role is granted. Limit key
  `staff_cards_issued_monthly` (none by default). Staff see their own card under My cards.
- **Card photo background eraser** (`cards.photo_cutout`, off by default): staff, and members on their own card, can ask
  your own eraser service (any HTTPS service implementing the [Image Adapter API](../image-adapters/README.md)) to cut the
  holder out of a card photo; the original is kept, the cut-out is a private derived copy deleted with it. The same
  switch adds the bulk **Upload many photos** follow-up. Limit key `photo_cutout_jobs_monthly` (none by default). See
  [Remove card photo backgrounds](../how-to/background-eraser.md).
- **Upload many photos** (member, staff and event cards): photos or a zip matched to holders by file name (card number,
  then email local part, then full name), reviewed in a table, then attached through the normal card-photo path. It needs
  no switch beyond the card kind's own.
- **Card Studio** (all card kinds, no switch): the designer is a full canvas with uploaded backgrounds and images, shapes,
  rich text (mixed weights, colours and fonts in one line, strokes, shadows, highlight bars, translations), photo
  frames (circle, rounded, arch, sticker outline, drop shadow, cut-out variant), groups, guides and a punch slot, all drawn
  identically for print, sheets, wallet images and the check page. Fonts are an allow-list of open faces plus the Gilroy
  free weights. **Templates**: save any design as a space template (limit key `card_templates`, default none), start from
  the built-in looks (Studio lanyard, spotlight, arch, and the existing ones, light or dark), duplicate, export and import
  a template file, and apply one while keeping your data-field bindings (fields the template does not place are added as
  small lines and listed). Event certificates use the same engine: see [Events](events.md#certificates-on-card-studio).
  How-to: [Design cards and certificates](../how-to/design-cards-and-certificates.md).
- **Where it is in the console** (Member cards screen): the **Bulk** tab makes print sheets, per-person PDFs or a ZIP for everyone a register filter selects. **Card design** lists role cards (status, live cards, number pattern) and, with numbering on, edits the draft pattern with token chips and a live sample. **Staff cards** (when switched on) has Staff (search, filter, issue, bulk issue with a skipped-reasons summary, reissue, revoke with a reason, a "Roles changed since issue" badge with one-click reissue), Numbering, Design (the same designer) and Print jobs. With desk printing on, "Print at desk" opens a stock and orientation picker and prints at true size; printed cards stay in memory so they can be printed again offline, and nothing is stored on the device.
- **Unit tags on member cards**: designs can place `unit`, `unit_code`, `units` and `level1` to `level4`, and
  numbering patterns can use `{UNIT}` and `{U1}` to `{U4}` (needs `membership.units`).
- **Desk printing** (`membership.card_desk_print`): print a card face at 300 dpi on A6, 4x6, 3x4 or CR80.
- **Public check page**: the holder's name shows by default for spaces created from 1.0.0; existing spaces keep it hidden until the holder opts in, and any holder can hide it. Contact details, units and answers never show.
- **Limits**: a space can be capped on member cards issued per month and on wallet passes (platform operator setting, default none). A card limit never blocks a membership activation.

### Card Studio designer (screen)

Member, staff and programme card designs open in **Quick** mode (style, colours, paper and orientation, what is shown,
logo and background) or **Advanced** (full canvas: layers panel with drag and keyboard reorder, marquee select, snapping
guides, rich text, cut-out photo with sticker outline, guides for bleed, margin and punch slot). Templates (built-in,
this space's own, import and export) apply while keeping your data-field bindings. See
[Design cards and certificates](../how-to/design-cards-and-certificates.md).

## Data kept and purged

Switching off keeps everything. A purge removes join requests, the older per-space profiles with their projects and imagery (the global profile belongs to the person and goes only with their account), and member cards with photos (QR codes are revoked, never deleted). Memberships, waivers and acceptance evidence stay, since they are core authorization and liability records. A Presence purge removes sessions, settings and preferences.

## Decisions

- **Membership requires member accounts**, so members-only rules always work.
- **One account per person across spaces.** Staff roles are granted to an existing account; the platform superadmin account stays separate.
- **Waivers stay even without Membership** because they are liability evidence.
- **Cards identify, they do not authorize.** Scanning a card needs its own permission and the Inventory Manager never gets it.
- **Self-service renewal for account-only borrowers** is off by default and a Space Manager setting.

See [Presence](presence.md) for check-in, the public "Here now" section and display screens.
