# SpaceWorks 1.0.0

SpaceWorks 1.0.0 connects inventory, events, bookings, repairs, reports and the Shop, and includes everything prepared for the unpublished 0.11.0 candidate. The 0.11.0 candidate was never published; its [notes](release-0.11.0.md) remain as history and their changes are part of this release.

> **Updating a 0.9.x server?** Use the one-line installer and choose **1) Update to this release**. Automatic deploys skip a
> 0.9.x server. Pause them anyway while you work: set the GitHub repository variable `SPACEWORKS_DEPLOY` to `false`. Read
> [Upgrade to 1.0.0](upgrade-to-1.0.0.md) first.

## Included from the 0.11.0 candidate

A separate Inventory page and makerspace overview, light mode by default, delegated public-stat settings, account-owned histories, the Technician and Shop Manager roles, configurable events and hackathons, member cards and certificates, the Shop, the language switcher and help centre, platform administration and the standard backend/frontend images. See the [0.11.0 candidate notes](release-0.11.0.md) and the [changelog](../CHANGELOG.md) for detail.

## What's new in 1.0.0, by area

### The website and the front page

- **A scrolling product page** opens every site's front page: a pinned opening scene, a sample loan told step by step, then areas, how it works, self-hosting, the licence, the apps, the docs and common questions. The earlier "Find a space near you" section is gone from the page; the **Spaces** link in the header and the `/spaces` page stay. It becomes a plain static page for visitors who prefer reduced motion and on narrow screens, and has a calm dark theme. See [the front page guide](how-to/front-page-and-features.md).
- **A Features page** (`/features`) lists every area, module and feature switch, with its default and a link to the docs, and each module has its own page under `/features/<module>` with its features, reports, analytics, limits and integrations. It is built from the app's own catalogue, so it cannot drift from the software. A section shows the ID card and badge designer.
- **Official links.** The page links to the main repository and to the public Android and iOS app repositories; the Android and iOS apps are still in development and have no release to download yet. They will be distributed through GitHub Releases only, so there are no store buttons.
- **A front-page switch.** `HUB_LANDING_ENABLED` is on by default on every install. Setup asks "Show the SpaceWorks product page at your site's front page?", and `bash scripts/apply-settings.sh --landing on|off` changes it later. With it off, `/` opens the space (or the spaces directory when there are several); docs, spaces, about and features keep working.
- **A sample ID card on the sign-in screens** (wide screens only, decorative) shows what the card designer produces.

### Members and profiles

- **One global profile per account**, visible to signed-in members of every space by default, with a separate, consent-based switch for the open web. It carries a status, about, experience, education, volunteering, skills, links, projects (including a hackathon submission imported as a project), spaces and organizations, "vouched by", verified and self-reported achievements, and an optional activity graph with GitHub. Private events, unpublished results and contact details are never shown. Earlier per-space profiles are merged into it and kept read-only. See [the profile guide](how-to/member-profile.md).
- **A username for everyone.** Sign-up asks for one with a live availability check and a suggestion, social sign-in gets a "change it?" step, and older accounts see a blocking "Choose your username" step. Reserved names are refused. See [Usernames](how-to/usernames.md).
- **A one-time notice** tells members whose profile was never hidden that it is now visible on the platform, with a link to their settings.
- **Member groupings.** A space defines dimensions (a flat list or a tree, for example Region or Skill level) and values, asks members on the join form, lets staff change them, and can limit a staff member to chosen groupings on top of any unit limit. Saved **smart groups** combine AND, OR and NOT over status, plan, unit, grouping, application answers, dates and age, and filter the register, bulk actions and exports. Both are switches under Membership (`membership.groupings`, `membership.grouping_scoped_staff`), off by default. A **per-space activity page** lists staff and member actions with filters, narrowed for scoped staff, and a member can see their own grouping values when the space asks them on the join form. Reports and exports a scoped viewer opens cover only their own members and say so.
- **Plan payment modes and renewal conditions.** A plan is **free**, **paid online or in hand**, or **paid in hand only** (with instructions the member reads). A renewal can wait for staff approval (**Approve renewal** in the renewal desk), ask the member to re-confirm their answers or send a current photo, move them into another plan by age or after some years, and add extra grace days. Every change to a member's application answers is audited by field name, never by value.

### Cards, badges and certificates

- **Card Studio.** One designer and one print engine for member cards, staff ID cards, event badges, tickets and event certificates. Quick mode for a fast start, Advanced for the full canvas: rich text, colour, gradient or uploaded picture backgrounds, canvas placement with guides and snapping, a layers panel, and sample people to check long names. Built-in looks come in light and dark, and a space can save, rename, duplicate, export and import its own templates (limit `card_templates`, none by default). See [Design cards and certificates](how-to/design-cards-and-certificates.md).
- **More designer tools.** Millimetre rulers with guide lines, side-by-side **compare** of two saved versions (front and back, with the list of changed layers), a **print-ready PDF** with bleed and crop marks (and a 300 dpi PNG with bleed), and barcodes in Code 128, Code 39, EAN-13, UPC-A, PDF417, Data Matrix and Aztec, drawn identically in the browser and on the server. A CSV merge previews the published design, the same as the PDF.
- **Staff cards** are designed and printed like member cards.
- **Bulk photo upload.** Choose photos or a zip and they are matched to cards by file name (card number, then the part of the email before the `@`, then the full name), reviewed in a table and applied. A zip can be at most 10 MiB; for a larger one, unpack it and choose the photos themselves. See [Remove card photo backgrounds](how-to/background-eraser.md).
- **Background eraser.** An optional cut-out of the holder's photo, done by a service the space runs itself: any HTTPS service that implements the signed [Image Adapter API](image-adapters/README.md) (`POST /v1/remove-background`). SpaceWorks bundles no eraser and sends nothing to a third party. The switch `cards.photo_cutout` is off by default. Where it is on, members see a notice that card photos may be sent to the space's removal service and can opt out; their original photo is then used, and staff and bulk runs skip them. Member-card photos are limited to 8 MB, and an uploaded photo is re-encoded with its location data removed.
- **Certificates on the same engine.** Event certificates can use the signature, signature row, seal, number and verification QR layers and three built-in looks. `CERTIFICATE_SHARED_RENDERER` is off by default and is pinned per certificate, so issued certificates never change. Designs that saved before still print as before.
- **Card Studio, canvas tools.** Smart guides with distance labels while you move or resize, millimetre rulers and guides you drag out (and delete by dropping them off the card), flip left-right and top-bottom, a format painter that copies a layer's style onto others, exact position and size fields, zoom toward the pointer with pan (Space-drag or the hand tool), and turning a card between landscape and portrait with the layout re-flowed rather than stretched.
- **Card Studio, elements.** Shapes, lines and arrows (dashed or dotted), top and bottom bands, side strips, frames and double frames, corner accents (bracket and ring), badges and seals, and fill patterns (dots, lines, grid, crosshatch, chevron, waves, hex) on shapes, bands and the whole side. Each preset is one undo step.
- **Card Studio, text and pictures.** Upper, lower and title case; curved text (Latin text only, otherwise it draws straight); outline, hollow and shadow; auto-fit; ready-made text styles in your brand fonts. Pictures get brightness, contrast, saturation and blur, crop, replace in place and alt text, with a warning when alt text is missing.
- **Card Studio, colour and brand.** An eyedropper, the colours the design already uses, replace a colour everywhere on both sides in one step, and gradients with transparency. A **brand kit** per space holds heading and body fonts and saved colours, suggests colours from the logo and can apply the brand to both sides; a small **logo maker** produces a PNG logo.
- **Card Studio, front and back.** A Front/Back switcher, both sides on screen at once, copy the layout to the other side or mirror the decoration, add a back as blank, a copy or the mirrored decoration, and live fields previewed with a real member on both sides. The print PDF is duplex (front page, then back, each with bleed and crop marks), and PNG export gives one image per side or a combined sheet. Built-in looks use inset panels and short accents instead of full-width edge bands; designs saved earlier keep rendering as before.

### The public space page and display screens

- A space's public page can show **Here now**, **Machines now** and an **events calendar**, each only while its area is on. Names appear only for people whose profile and presence settings allow it; everyone else is counted. Machines now never says who is using a machine.
- **Public page builder.** New sections for a space's public page: a hero with one button, live counts (members, items available, events this month; values under five show as "Fewer than 5"), a card showcase from the designer's sample preview, a timeline, a picture with text, downloads and video. Start from a template, and preview the page in light or dark and on a phone or desktop before publishing. Video embeds accept only YouTube and Vimeo links, play from the privacy-enhanced hosts, and the page's content security policy allows exactly those two frame sources. Existing pages render unchanged.

- **Display screens** run those panels and an announcement full-screen on a TV. A screen shows a pairing code, staff pair it under **Settings, Display screens**, and changes reach it within about ten seconds. It keeps its last data if the network drops. A Space Manager chooses which panels each screen and the public page show, in what order and layout: Here now, Machines now, events calendar, announcement, public stats, opening hours, inventory highlights and a sponsors or logo wall. Paired screens have a limit that has no cap unless the platform operator sets one. See [the display guide](how-to/display-screens.md).

- **Anthias and screens without a code.** A player that cannot type a pairing code (for example [Anthias](how-to/anthias.md) on a Raspberry Pi) uses a screen link instead. The secret travels in an `Authorization` header, not in the address, so it stays out of access logs; link screens need no sign-in, set no cookies and are kept out of analytics. SpaceWorks can also add the pages as assets to a player's Anthias server. A player on a private network address is allowed by default on a self-hosted install and refused by default on a hosted edition.

### Staff

- **Staff management is explained end to end**: one account with roles per space, several roles at once, machine reach by type or by machine, email invitations, what revoking does and staff ID cards. See [Give someone a role](how-to/roles-and-handover.md).

### Machines

- **Machine access replaces certifications.** There are no certifications or inductions. The Space Manager (or a Machine Manager for their machines) grants machine access to whichever members they choose, per machine or per machine type, with an optional end date, or marks a machine open to all members. A refusal says `no_machine_access` or `machine_access_expired`. On upgrade, members who held the required certifications keep access as grants, ungated machines become open to all members, and nothing is deleted. See [Give members machine access](how-to/machine-access.md).
- **Device Adapter API.** A signed, vendor-neutral contract for bridges that run next to hardware: status, controls, job dispatch, access decisions for doors and machines, NFC and PIN credentials, shelf-pointer calibration and kiosk self-checkout. Everything is off until `machines.integrations` and the child switches are on. Media and data: camera watch with listen-only audio by default and staff push-to-talk, saved timelapses, thumbnails and previews, detection alerts, telemetry charts, diagnostics, a signed offline access list for doors, configuration push and signed time. **Automation is not in SpaceWorks**: it stores, shows and notifies, and the adapter decides what to do. Staff use the **Device adapters** screen. See [Manage device adapters](how-to/adapter-console.md) and the [API](device-adapters/README.md).
- **One Machine service for every machine type.** The separate Printing module is retired: the 3D print queue is a machine type inside Machine service, next to lasers, CNC and cutters. Spaces that had printing on keep Machine service on; see the [upgrade note](upgrade-to-1.0.0.md#review-changed-behavior-and-settings).
- **Consumables per machine type, and one "Add a machine type" setup.** Each machine type lists what it uses up, in its own units: filament in grams, resin in millilitres, sheets or area for a laser, boards and bits for a PCB mill, metres of vinyl, thousands of stitches. Each consumable says whether a job needs it, who estimates it, who records the actual (staff, the member or a machine adapter), an optional price per unit and the stock it draws from, with the existing low-stock alerts. Each type also carries booking defaults for its bookable spaces, its notification routing, and training notes and files members see before using it. A step-by-step setup prefilled from templates (FDM, resin, laser, PCB mill, CNC, vinyl, embroidery, sewing, soldering, kiln, generic time-based, or blank) creates any machine type. On upgrade, existing per-machine consumables and material catalogues become profile rows with no price of their own, so no job is charged differently. See [Machine consumables](how-to/machine-consumables.md).
- **Shelf pointer.** Staff can calibrate a laser or LED pointer, press **Show on shelf** on an item, box or issue line, be guided through a stocktake shelf by shelf, and record **shelf checks**. Staff-only; positions never reach the public. SpaceWorks ships no hardware: a [Raspberry Pi or ESP32 adapter guide](device-adapters/hardware/shelf-pointer.md) says what such an adapter must do over the Device Adapter API. Laser power and on-time are capped by the server. See [Use a shelf pointer](how-to/shelf-pointer.md).
- **Printing foundation.** Print requests and the machine job workflow, label printers for QR batches and enrolled printers that pull jobs and report back. See [Machine printing](how-to/machine-printing.md).
- **Machine use logged with an event.** "This is for an event" on machine sessions and service requests (no switch), set or cleared by the area manager, shown on the event page and in two reports, with an organiser's record of approval to charge a cost to the event. See [Log machine use for an event](how-to/machine-use-for-events.md).

### Organizations, events and notifications

- **Organization workspaces** let a club or society run Events, Memberships and Bookings without a makerspace, with member **units** for chapters and districts, and one card for space and organization. See [Organizations](modules/organizations.md).
- **Event badges** have a designer, role variants and desk printing; the **hackathon flow** covers staged review, judging, prizes and People's choice. **Prize money is recorded by a person, never sent automatically**, and prize tax is a record only. See [Events](modules/events.md).
- **Notifications** are delivered by the background worker (every outbound email, SMS, WhatsApp, push, chat and Telegram message goes through it), and a new in-app notice marks the profile change.
- **Limits default to none, per module.** Every module that creates something countable has its own limits (requests, transfers, stocktakes, claims, public-page images, scheduled reports, adapter media and telemetry, display players, cards, and the rest); four modules have none and say why. The platform operator can set a **platform default** for any limit and override it per space; a space's own value wins, then a hosted plan, then the default, then unlimited. Staff see a warning from **80%**, and at **100%** only *new* items are refused, with a clear message; existing data is never touched. Space Managers and the superadmin get one notice per crossing. Space Managers see **Limits and usage** by module, read-only. See [Plans and limits](self-hosting.md#plans-and-limits).

### Reports, module screens and colours

- **A Reports hub** groups every report by the same module groups as the module screens, with search and pins, and shows each role only the reports for actions it holds. A module that is switched off hides its reports. Each module also links to its hub group, and the platform operator sees roll-ups across spaces. Reports reach Metabase and Grafana through the curated views.
- **Module and feature screens** (Space Manager settings and the platform screen) are grouped by area and role, with search, a clear on, off, locked-by-platform or needs-parent state with the reason, what each switch affects and bulk area switches with a confirmation. Every switch is audited.
- **Colour settings** per space with live previews per surface (staff console, member app, public pages, cards and certificates, display screens), light and solid-black dark, contrast checks with suggested fixes, presets and reset.

### Languages

- **German (Deutsch) joins English.** Screens, API messages, email defaults and the in-app help can be read in German. Each person picks their language in the page header or account menu, and it is saved to their account. A Space Manager sets the space's **Default language** in **Settings**. Text that has no German yet, and help articles without a translation, show in English. See [Languages and translations](i18n.md).

### Look and feel

- **One loading animation.** The Space Works box opening replaces spinners and placeholders in pages, panels, dialogs and buttons, and the first load shows the box unfolding into the header logo. With reduced motion you get the still logo.
- **Motion.** Moving between pages cross-fades while the side bar and top bar stay still, the active side bar item slides, and menus, dialogs, drawers and toasts share one set of short durations. Reduced motion turns all of it off.
- **Dark mode** is one solid black family everywhere, and the front page scrolls as one product page (see above).

## For members and makerspaces

- An equipment request can name its purpose: your own event registration, your own exact booking, both or neither. The purpose explains the request; it does not approve it or issue equipment. See [equipment kits and contextual requests](equipment-kits.md).
- You can request a published **kit** instead of picking items one by one. Returnable items follow the usual loan, evidence and return workflow; kit consumables become a plan and use no stock until staff record actual use.
- Refusals for membership eligibility and delegated access now say what is wrong and what to do next. The server still makes every decision.
- A private booking calendar link stays tied to the account that fetched it, so switching accounts cannot show another person's link.

## For staff and event organisers

- Staff can add, change or remove an event or booking **context** on an existing loan or direct handout. Each change rechecks authority on the old and new records and grants no new access. See [equipment loan context](equipment-contexts.md).
- Inventory staff create, version, publish and archive kits. Event and booking staff can propose equipment for a person on their authorized registration or booking; inventory staff keep the review and handover actions.
- An event can be linked to a room **booking** that owns the single room charge. Event registration charges and the room charge stay independent, free or paid in any combination. Linking is refused while an event venue fee is configured or has history. A rejected or cancelled booking can be replaced once by a new booking; the original keeps its price, payment, receipts and audit.
- Staff booking creation shows a **price confirmation** bound to the room, member, window and charge mode. If the price changed since the preview, the create is refused with `price_changed` before anything is written.
- **Booking readiness** shows, before submit, what admission would refuse (room outage, machine under repair, machine access) using the same admission checks, plus advisory warnings.
- Queue estimates apply the maintenance lockout rule, including usage meters and per-type grace, so a machine blocked by overdue maintenance no longer looks available.
- With repairs enabled, an area manager can open one repair issue from a **damaged return** line and see a loan's repair context.
- **Related facts** show registration, attendance, booking arrival, presence counts and machine sessions side by side, each from its own source and only where the viewer's module and authority allow. **Event linked finance** shows registration charges, venue fee, the Booking-owned room charge, reimbursements, payouts and budget per currency without summing across currencies.
- Loan-context reports, loan timelines and per-activity consumable reports count each request once in exactly one context. See [equipment reports](equipment-reports.md).
- Shop staff can move an order to makerspace pickup through an audited action. Sales of variants linked to an inventory consumable record their consumable cost exactly once. An order cancellation defect is fixed.
- Event co-organizers can invite volunteers, mentors, judges and sponsor representatives with that helper role's permissions.

## Also new in 1.0.0

- **Guest passes.** A dated permit for someone who is not a member: sponsored by a member, issued by staff, linked to an event registration, or bought as a paid day pass. A pass is never a membership. The Space Manager chooses what it unlocks (nothing, on-site only, or borrowing with a deposit). See `membership.guest_passes` in [the module reference](MODULES.md).
- **Organization hours bank.** Organizations get an hours allowance per space; their bookings use those hours before any charge, and a cancelled booking returns them.
- **Donations and sponsors for non-profits**, with a new **Fundraising** role that sees only donation money. See [donations and sponsors](MODULES.md#donations-and-sponsors-finance).
- **Each role sees what it manages.** Area managers get grouped views of their own finance, To-Buy, consumables, repairs and warranties; the Space Manager sees all areas together, grouped by area.
- **One self-hosted mode.** Hosting other makerspaces is an optional switch for the platform owner. Spaces are unlimited by default; a hosted space can have a plan, limits and rates.
- **Hybrid setup.** Keep the database, Redis, file storage, email and website on this server or move any of them elsewhere (for example Supabase for the database, Cloudflare R2 for files). See [hybrid setup](install-and-update.md#hybrid-setup-outside-database-redis-storage-and-email).
- **A standard installer.** `curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh`. Releases carry checksums and a keyless signature. See [install and update](install-and-update.md).
- **Grafana beside Metabase** for per-space and platform analytics, each reading only its own curated, read-only data. See [Grafana setup](grafana-setup.md) and [Metabase setup](metabase-setup.md).
- **Money at full precision**, including three-decimal currencies (KWD, BHD, OMR, JOD, TND). A member who is restricted over an unpaid charge can still pay it. See [payments and billing](payment-billing.md).
- **A safer base image.** The backend image is built on Ubuntu 24.04 LTS by default, with Debian options for source builds. See [self-hosting](self-hosting.md).
- **Inventory, not Lending.** The area is called Inventory everywhere you read it, and it can be switched off per space like any other area.
- **One Requests page.** Staff open **Requests** (under Today) to see every decision waiting on them, oldest first, filtered by type, status, assignee and date, with an overdue switch. Each role sees only the types its actions cover; borrow requests, event registrations, bookings and refund cases can be decided on the row, and the rest open the screen that owns them.
- **Reminders as one message.** A reminder is sent on one channel: the member's saved order, then the space's fallback order, then email. The next channel is tried only when the first has failed or been refused. New reminder kinds cover grace ending, payment pending and application waiting beside renewal due, grace started and lapsed, and each space can word its reminders with `{first_name}`, `{space_name}`, `{plan}`, `{due_date}`, `{amount}` and `{link}`, with a text-message length counter.
- **Free hosting behind Cloudflare.** The installer's HTTPS option 4 runs the bundled stack behind a Cloudflare Tunnel with no open ports, Cloudflare R2 for files and an outside email service. See [free hosting behind Cloudflare](hosting/cloudflare-free.md).

## Woku, assigned work and clearer messages

- **Woku**, the workshop goblin, is the new mascot and replaces Patch. He appears on empty screens, the 404 page, sign-up
  and slow starts, never more than once on a screen. The delight switches turn him off.
- **My jobs.** A work order assigned to you is always under **Repairs**, **My jobs**, where you start, hold and close it,
  also when your areas would not show that tab.
- **E-mail that is off.** The join follow-up, renewal reminders, event programme mails, judge reminders, shortlist
  results, feedback surveys and certificates say on their screen when e-mail for members or events is switched off in the
  space. Nothing is sent that was not sent before.
- **Moved spaces.** Activity entries that a move brought without a person's name say so.

## At the desk, for members and for operators

- **Handouts** can carry a due time, and there is a receipt to print. The walk-in form names a person who is already
  known and says what is stored. A walk-in can confirm an e-mail address by a link, so that loan mail reaches them.
- **Waiver.** One button reminds the active members who have not accepted the current waiver.
- **Events.** A buyer reads what happened to the money of a place that ended. Staff can see and cancel a ticket offer,
  and can open, correct and close mentor rounds.
- **Members** can change their own e-mail address, switch on browser notifications and report a problem from an item's
  or machine's public page.
- **Staff** can renew every approved card of a programme with one button, filter the audit list by a person's name and
  take back a guest invitation. Space managers are warned by e-mail and in the app when the account or details that
  payments go to change; this warning cannot be switched off. Whole-space staff are told when a platform or organization
  mail or message sender changes.
- **Switching an area off** shows first what members still have open there. A member keeps the way to an item that is
  still out while lending is off.
- **Offline handovers.** A handover of an accepted request that already happened at an offline station is recorded when
  the station syncs, the audit log names every rule it did not meet and staff get a notice. An online issue always gets
  the full check. A queued handover is not recorded over one that staff entered in the meantime.
- **Returns are counted once.** A return form that still shows old numbers is refused and asks you to check them again.
- **Machine operators.** A staff account that is not also a member can be a machine operator.
- **Exact personal reasons.** When somebody acts for another person, only people who manage members read the exact
  reason for a refusal (age, eligibility, restriction, membership). Others read that they should ask one of them.
- **Operators.** The console names the version the server runs, a superadmin can send a test e-mail to their own address,
  platform problems are mailed to superadmins once a day, and a server error shows a reference to search the logs for.
  The installer checks DNS before you confirm and names the key files to copy off the server. Host commands:
  `scripts/backup-now.sh`, `scripts/change-web-address.sh`, `scripts/move-space.sh` (receive a space that moves here)
  and `scripts/recover-superadmin.sh`. On a server with systemd, a daily task removes finished recovery copies older
  than 14 days and always keeps the newest of each kind.

## Security, resilience and sign-in

- **Security fixes.** This release fixes security issues found in reviews of the code. Everybody on an earlier version should
  update. Details follow after servers have had time to update. Report a suspected problem privately, as
  [SECURITY.md](../.github/SECURITY.md) describes.
- **Rate limits.** A deployment-wide ceiling (`THROTTLE_DEPLOYMENT_*`) and the other rates can each be set with an
  environment variable; check them against your integrations. See the [environment
  reference](environment-reference-delivery.md).
- **Redis.** Installs use Redis by default, bundled (pinned to a patch release, with a persistent append-only volume and a memory cap that never evicts the job queue) or external; a small install can still choose "no Redis" (scheduled jobs run from cron) as an explicit opt-in. If Redis goes down the API stays up: rate-limit counters fall back to per-process memory, and single-use security checks refuse with a retry instead of passing. TLS (`rediss://`) is verified. See [Redis](architecture/redis.md).
- **Sign-in methods.** One guide lists every method with its switch, throttle and lockout rules: [Sign-in
  methods](guide/sign-in-methods.md).

## Notifications, refusals and money tracking

- **Notifications reach the right people everywhere.** Hosting invoices go to the space's managers (issued, due in seven days, due tomorrow, overdue on days 1, 8, 15, 22 and 29, receipt on payment). Staff-issued member cards send the same `card_issued` notice as automatic issue. A refund is announced as approved only after the payment provider accepts it. Nobody is notified of their own maker-checker action: the person who proposes a settlement is not told it awaits confirmation, the confirmers are. Event-payout holds and publication notify the payee.
- **You hear about your own money, claim and card.** E-mail about a refund, travel support, a lost-property claim, a
  guardian consent and an ID card is sent while the space has chosen nothing for that kind of notice; the space can switch
  it off. Somebody who has left the space is still told about their own money or claim, and whom to ask.
- **Security mail cannot be switched off.** New-device and passkey sign-ins, password, two-step and recovery changes, losing a staff, admin or money role, and a restricted or restored account are always sent to every verified address or phone. They ignore quiet hours, but never override a hard-bounced or unsubscribed address or a withdrawn consent. Gaining a role is an ordinary notice that members can turn off.
- **Quiet hours and choices.** Each member can set quiet hours and per-event choices inside each notification category. Quiet hours hold back push, SMS and WhatsApp until the window ends; the inbox still records the notice at once, and security and time-critical notices ignore them.
- **Failure alerts and quota warnings.** The first integration or delivery failure tells the space managers at once, a cooldown (default 6 hours, editable 1 to 24) stops repeats, and a failure that continues for 24 hours (editable 24 to 168) escalates to platform superadmins. Only the platform operator sets these times. Quota warnings at 80% and 100% go to space managers by email once per period per limit.
- **Customisable wording.** The platform operator can edit the subject and text of operational notices within a fixed set of placeholders; security wording cannot be edited. See [notification coverage](notification-coverage.md) and the [defaults table](architecture/notifications.md).
- **Refusals look the same everywhere.** Local staff without the needed action get `403 permission_denied`; people with no standing in the space get `404`. A state change the workflow does not allow answers `409 invalid_transition` and writes nothing. Unexpected input to a strict endpoint answers `400`. A storage outage on a machine document answers `503 storage_unavailable`.
- **Retry appears only when it can help.** A Retry button shows after a server error, a rate limit or no response. Refusals (no permission, module off, not found, conflict) show the reason and a way back instead.
- **Events cannot read personal data outside their own scope.** Every events route, native view and task now has to be admitted for the tenant, event and subject it touches; anything else is refused with an internal `500 events_admission_required` rather than decrypting. Members' own order reads need only the Events module, and every order write needs the `events.orders` feature.
- **Money owed is recorded whether or not Online payments is on.** Tracking has its own `charges.*` switches (a master and one per area: loans, machines, bookings, events, membership, shop, donations) and does not need the Payments module or provider keys. A debt raised with no gateway is marked unclaimed and is claimed by the first checkout that reaches a provider. Marking a charge paid offline needs a settlement receipt (method, reference, date) that is never edited, only amended by a new row. Online payments now only adds card checkout. See [payments and billing](payment-billing.md).
- **Daily limits follow the space's own day.** Guest-pass and machine-service-submission daily counters now reset at local midnight in the space's timezone, not at UTC midnight. Platform-wide counters (one-time email and SMS codes) stay platform-wide.
- **A switched-off module answers first.** Asking for something a space has switched off now says so (`404`, `module_disabled` or `feature_disabled`) even for staff who lack the permission; "no permission" (`403`) only appears when the feature is on. The Shop uses the same answers.
- **Dates follow the space's own day.** Report filters and windows, volunteer hours, certificate share cards, achievements, loan throughput, device reports, the join funnel, card printing and the filament trend count calendar days and months in the space's timezone. A rolling window that ends mid-day now counts that day, so some totals shift by a day at the edges. Evidence reports keep a single UTC accounting day.
- **Size limits on every field.** Forms and the API refuse over-long input with a `400` naming the field: JSON values up to 50,000 characters, member-import fields 100,000, descriptions 20,000, maintenance summaries 10,000, asset QR payloads 2,000, re-authentication passwords 4,096.
- **Fixed late.** The backup quarantine acknowledgement can be submitted again, printer binding pages no longer return a server error, imported volunteer shifts keep their description, and staff card print counts, trial reminders and browser alerts no longer race.

## Sign-in, setup and access for operators

- **Two-step sign-in for superadmins is optional.** A superadmin signs in with a password until they enrol an authenticator, and the Django `/control/` console asks for the code only once they have. A lost authenticator is reset on the host with `scripts/recover-superadmin.sh`, which prints a one-time sign-in link. Two-step stays mandatory for every staff member in every space, whatever the platform switch says. The platform switch `mfa_enabled` (on by default) governs only whether members (and superadmins) can enrol.
- **Sign-in choices at install time.** The guided installer asks whether to offer two-step sign-in and which built-in providers to offer (Google by default). `/control/` shows both read-only; change them later with `manage.py set_login_methods --mfa on|off --providers google,apple,github,clerk`. The command refuses a change that would leave a superadmin or a social-only member with no way in.
- **Sign in with GitHub** for members, by browser OAuth with a verified primary email. The platform operator enters the client ID and secret in the console (the secret is stored encrypted and never shown again). GitHub never signs staff in.
- **Sign in with Supabase or Firebase.** The platform operator can add a Supabase or Firebase project as a sign-in provider (in the console, or with `manage.py add_identity_provider`); the server verifies the project's signed token before it signs the member in. Staff still finish the usual second-factor step.
- **Sign in with Clerk.** A deployment that uses Clerk can add its Clerk instance as a member sign-in provider (**Single sign-on providers → Clerk**: frontend API URL, OAuth client ID and secret; the secret is stored encrypted). It is one more normal provider: authorization code with PKCE, state and nonce, the ID token checked against Clerk's published keys, and the same verified-email linking, two-step, restricted/suspended and audit rules as every other provider. It is off by default (choose it at install or `set_login_methods --providers clerk`), loads no Clerk script and changes no security header.
- **Installer option 6: control-plane web access.** Rerun the installer and choose **6) Turn web access to the control panel (/control/) on or off**, or run `bash scripts/control-plane-settings.sh`. It shows the current values, asks the questions, then applies them under the update lock. Before changing anything it saves a private copy of the current `.env` in `backups/` (`env-before-<time>-...`, the five newest settings copies are kept). If applying fails it restores that copy and restarts the services; if the rollback itself fails, the message names the copy and the command to restore it. See [self-hosting](self-hosting.md).
- **Setup asks about areas, not modules.** The installer offers eight areas: Inventory, Machines and Reports (default yes), and Events, Bookings, Membership, Online payments and Chat (default no). Each yes asks its own follow-up questions, and personal accounts are always on. Switching an area off keeps its data. See [setup for makerspaces](setup-for-makerspaces.md#area-follow-up-questions).
- **Help articles.** The in-app guide has 160 articles, in English and German. New or rewritten this release: guest passes, day passes, guardian consent for minors, incident reporting and the incident register, supervised sessions, member units and vouching, why a screen refuses and when Retry appears, charge tracking and online payments, notification timing and notices, travel support (for members and event managers), and areas and sign-in choices for operators.

## For operators


- Direct-room notification delivery fails closed when its lookup errors: nothing is sent and no quota is spent, while independent email delivery remains eligible.
- The web telemetry settings endpoint requires a signed-in active account with no pending password change. Revoking a person's authentication now also ends their personal access tokens and disconnects their OAuth app connections.
- Linked mutations (event/booking loan context, the loan repair handoff and the Shop pickup move) are session-only; their reads remain available to API bearer clients. The event booking link is session-only for reads and writes.
- New settings are listed in the [upgrade guide](upgrade-to-1.0.0.md#new-environment-variables). The Django settings that govern device adapters (offline-list key rotation, artifact retention, telemetry rollups, TURN) are listed in the [environment reference](environment-reference-delivery.md#device-adapters), next to `CERTIFICATE_SHARED_RENDERER`. None is required.
- **API change:** `GET /api/v1/public/{slug}/spaces/` (a space's public list of bookable spaces) now returns the standard paginated shape `{count, next, previous, results}`, 24 per page, instead of a bare array. Clients that read it directly must follow `next`; the bundled web client already does.
- The API schema advertises version 1.0.0 with more than 2,300 paths. See the [upgrade guide](upgrade-to-1.0.0.md) for the new migrations, including one non-atomic concurrent index build, and the [security verification summary](security-summary-0.12.0.md) for completed and pending checks.

## Short list for administrators

### Needs your action

- **Read the [upgrade guide](upgrade-to-1.0.0.md) first.** It has the steps, the settings to check and what cannot be undone.
- **Check your machine operators.** Assignments of staff who are not members were ignored until now and count again.
- **Keys in `.env`.** Setup and updates stop when a key-broker or backup-recipient setting is only in the shell or in the
  running app. Write it into `.env`; see [a setting that only the app has](update-recovery.md#a-setting-that-only-the-app-has).
- **Reload open console pages** after the update, before you start or stop machines from them.
- **Make a new backup right after the update.** A whole-server backup from 0.9.x cannot be restored on 1.0.0 or newer.
- **Look at the refund queue after the update.** If one person held two paid places at one event, the update keeps one and
  opens a refund case for the other. It writes no audit entry and sends nobody a notice; the updater only prints a line.
- **Give the database step room.** The `migrate` container may now use 2048 MB (`SPACEWORKS_MIGRATION_MEM_LIMIT`; remove
  a lower value from `.env`). A first install builds the database and can take up to 45 minutes on a small server.
- **Reload open check-in pages.** A check-in page that was left open during the update must be reloaded before the next event.
- **Open a personal data window before you look for a person in `/control/`.** Without one, the search leaves out names,
  addresses and phone numbers and says so, and notes about one person are hidden. The help article "Work inside a space" shows how.
- **An update that was interrupted** asks before it keeps settings or server files that somebody changed in between. If nobody
  can answer, it stops and names the changes. See [update and recovery](update-recovery.md#an-update-that-was-interrupted).
- **Your own reverse proxy.** No request to the app is larger than 10 MiB. Let your proxy pass that much; larger exceptions
  for the app can go. See [run behind a reverse proxy](how-to/reverse-proxy-and-control-plane.md).
- **API clients that send large requests.** Outside the upload routes a request is at most 1 MiB, and larger is answered
  `413 request_too_large`. Split large imports and posts.

### How it works now

- **Staff limited to one unit.** They read "A colleague" for staff they do not know. Whole-space staff keep the settings that
  every unit shares: machine types, the public print queue, the free hours of organizations, and scheduled reports that post
  to a shared room. Limited staff may open a machine to all members, or change its required test, only when their own unit
  added that machine.
- **Personal data requests.** Messages about a person's own data (a copy that is ready, an erasure request that was recorded,
  approved or rejected) are mailed to a confirmed address whatever channels the space chose. The person's own opt-out still
  counts.
- **Erasure for a walk-in.** The desk can record an erasure request for somebody who only had a guest pass. Approving it erases
  what your space holds about the person. Payments and the audit log stay.
- **A copy of one's data from a paused space.** The platform operator prepares it, and the person downloads it with a link.
- **Restoring one space.** People who left after the backup stay out, and renewals they stopped stay stopped. For hackathon
  projects, event feedback and quizzes the answers from the backup come back. The preview says so before you start.
- **Refunds** after cancelled events, places and bookings are followed up automatically. Staff are told when one needs their
  attention. Without a refund policy, a paid event place that staff reject or cancel opens a case for the full remaining
  amount; decisions from before 1.0.0 open none.
- **Missed refund decisions** for cancelled or rejected places, passes and prepaid machine jobs are found within about an
  hour and added to the refund queue. No money is sent back by itself. A refund the provider has not confirmed after 30
  days is asked about once a week, and staff are told to check it.
- **Ages** can only be collected with protected-data encryption on, which is off by default on your own server. Without
  it, older events take registrations without the age question.
- **Archived spaces.** Their evidence photos do not expire, and they do not stop the photo clean-up of other spaces.
- **Former members** can see and pay their own old charges online. Nothing else opens for them, and paying does not bring
  the membership back. For a refund they ask your staff; they cannot request one online.
- **A new waiver counts at the handover.** A member who asked for an item before you published a new waiver accepts it, in
  the app or on paper at the desk, before staff can issue the item.
- **Issuing checks what a direct handout checks.** An accepted request is not issued while the borrower or an item would be
  refused at a direct handout, such as a paused membership or an archived item. Staff are told what is missing.
- **Reminders after a pause or an update.** A loan, a charge, a membership that ends or a finished machine job gets one
  reminder, the latest that is due, not every one that was missed. Overdue loans and unpaid charges are still reminded.
- **Tagging a machine out** refuses every new start from the app, cancels the starts and jobs still waiting and asks
  the adapter to stop what it had already fetched. Nothing after the tag-out is charged. The screen warns while the machine
  may still be running. A tag-out does not prove that a machine is off: go and look.
- **A start pressed before a stop** is refused when it arrives after it. Your own scripts get this only if they send
  [`after_stop`](device-adapters/api.md#a-start-behind-a-stop-after_stop).
- **Money that nobody can pay** any more, for example for a cancelled booking or an ended membership, is no longer
  counted as owed. Staff can waive it or record money already received.
- **Deleting a hosted space.** On a server that bills spaces for hosting, a space is not finally deleted while an extra
  hosting payment has not been returned for certain. The space card says why it waits and what to do.
- **Mail on port 465.** `EMAIL_USE_SSL` is now honoured for a mail server on port 465 (or 2465): set `EMAIL_USE_SSL=True` and
`EMAIL_USE_TLS=False`. On any other port, or with `EMAIL_USE_TLS=True`, the setting stays without effect, mail goes out
as before and a warning says what to set.
- **A machine that could not be switched off.** When an automatic power off fails or gets no answer, staff get one notice
  that the machine may still be running. Go and check it.
- **Walk-ins.** The desk can send a walk-in a link to make their own account. Their loans stay with them.
- **Mail after an interruption.** Receipts, invoices, refund decisions and some confirmations may go up to seven days late
  if they are still true then. Other mail is closed after six hours, codes and links are not sent late, and staff get a
  summary of what was not sent.
- **Profile pictures.** Changing or removing one is refused for as long as one of the person's spaces is being copied for a
  backup or a move. Try again when the copy is done.

### Fixed

- **Dates and numbers.** A date that cannot be read is refused; before, it could be saved as "no end date". Number boxes refuse
  unclear text such as `1e3`, or `1.000` where it could mean a thousand.
- **Typed text.** More forms ask before you leave them with unsaved text.
- **Saved once.** Pressing Save again after a lost connection no longer books maintenance or machine use twice.
- **Machines.** Offline, starting a job at a machine fails at once and does not happen later.
- **Settings file.** Lists in `.env` may have spaces after the commas.

### Known limits

- **Moving a space needs encryption of personal data on both servers.** It is off by default, and a move file never holds
  readable personal data. A server without it refuses the move before anything is paused. [Turn it
  on](scoped-pii-encryption.md#turn-it-on-for-a-server-that-already-runs) first.
- **While the platform operator has paused a space,** it sends no mail and no staff notices. Mail that was already waiting
  goes out when the pause ends.
- **Some account notices are not sent again after an outage when personal data is encrypted.**
- **A whole-server backup from 0.9.x cannot be restored on 1.0.0.** Make a new backup right after the update.
- **Card mails for a large event take time.** At most 50 go out every 15 minutes, shared by all events.
- **Some clean-ups handle a fixed number per run.** Entries that fail every time can hold up later ones:
  clean-up of kiosk replay commands and station sign-ins takes the first 500 spaces; per space, one run takes up to 500
  guest passes or invitations and 200 paused memberships; server-wide lists have fixed sizes too (10 space pauses to
  lift, 100 imports, 200 backups without an off-site copy).
- **Webhook deliveries of all spaces share one limit per run.** A space that sends very many can delay the others.
- **More than about 1,200 refund steps of one space failing at the same time are not reported to staff.** They are still
  tried again, and only the server log shows the failures.
- **A refund that is still not confirmed after 30 days is checked once a week.** If the payment provider cannot be read at
  that moment, the next check is a week later. Nothing is lost, and the provider's own message still settles the refund.
- **A photo that was uploaded and never attached stays in storage.** It is removed only if you turn on evidence expiry,
  or the clean-up of abandoned uploads, which must be on for the server and for the space. Both are off by default.
- **While a space is being moved,** people can look but not change anything. Most downloads that are written to the audit
  log (reports, accounting, cards, tickets, quiz results, donations) are refused too, so download what you need before.
  Members who try to change something mostly read "Not found" instead of the reason. Tell them beforehand.
- **A slow payment provider can hold up other online payments.** While a payment page is being opened, other people who open
  one in the same space wait, and with Stripe Connect so do those in the other spaces of the server. The server gives the
  provider about 8 seconds in all, then says that online payment is not available. Trying again never charges twice.
- The notice about a machine that could not be switched off is dropped when sending it fails six times. Do not rely on it
  alone for a machine that must not run unattended.
- If opening the refund case for a prepaid machine job that finished below its quote fails, it is not tried again.
- A payment sheet already open in the phone app stays payable after a rejection, and money that arrives more than seven
  days after the rejection is recorded without a refund case. The [upgrade
  guide](upgrade-to-1.0.0.md#review-changed-behavior-and-settings) has the details.

## Verification status

This is release documentation for a build that has not passed its release gates. Nothing below may be read as tested,
verified or released. Earlier passing results for the 0.11.0 candidate do not show that this release is green. The sample
limits and physical-printer limits recorded in the [0.11.0 candidate notes](release-0.11.0.md#verification-and-accepted-sample-limits)
still apply.

| Release gate | State |
| --- | --- |
| Full backend and frontend test suites on the release commit | Not run |
| PostgreSQL scenarios | Not run |
| Linux installer: fresh install and API-only | Not run |
| Upgrade from 0.9.x, failed update and rollback | Not run |
| Browser journeys (role, module and money paths) | Not run |
| Published images, checksums and signature | Not run; no 1.0.0 release exists yet |

Before the release, each row needs its result, the commit it ran on and a link to the run or log. The
[security verification summary](security-summary-0.12.0.md) needs the same.

Thanks to GitHub user TinkeringDao for pull requests
[40](https://github.com/SpaceWorks-Labs/SpaceWorks/pull/40),
[41](https://github.com/SpaceWorks-Labs/SpaceWorks/pull/41) and
[42](https://github.com/SpaceWorks-Labs/SpaceWorks/pull/42).
