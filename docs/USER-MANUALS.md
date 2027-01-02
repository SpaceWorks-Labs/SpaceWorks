# User manuals

Every role has a manual in the in-app **Help** guide (`/help`). The guide shows the sections that match your role and hides articles for modules and features your space has switched off. The **Help** link beside a staff screen opens the article for that screen. A person can hold several staff roles; read the section for each one. Help is in English and German; the articles below are the English source files the app renders.

Built-in roles: Space Manager, Inventory Manager, Machine Manager, Event Manager, Booking Manager, Handover, Technician, Shop Manager, Fundraising and Member. Finance, organisation, platform superadmin and host-operator sections cover work done through actions, organisation seats or platform access rather than one built-in role.

## What changed for users in 1.0.0

These changes were first prepared for the unpublished 0.11.0 candidate and ship in 1.0.0. For the 1.0.0 additions (event and booking context on loans, equipment kits, clearer refusal messages) see the [1.0.0 release notes](release-1.0.0.md).

- **Inventory has its own page.** A makerspace home is an overview of its enabled areas; tools to borrow live on **Inventory** (`/m/<space>/inventory`, or `/inventory` on a single-space site). See [Getting started](../frontend/src/help-content/en/member/getting-started.md) and [Borrow tools](../frontend/src/help-content/en/member/borrow-tools.md).
- **Light mode by default.** A visitor's saved light or dark choice is kept. See [Public site and branding](../frontend/src/help-content/en/space-manager/public-site-and-branding.md).
- **Configurable public stats.** The Space Manager controls the page; Inventory, Event, Machine and Booking Managers can be granted control of their own area's figures. See [Public site and branding](../frontend/src/help-content/en/space-manager/public-site-and-branding.md#public-stats-and-responsible-managers) and [Lending rules](../frontend/src/help-content/en/inventory-manager/lending-settings.md#choose-what-visitors-see-in-public-stats).
- **One banner and logo.** The listing banner also heads the makerspace home, and an uploaded logo replaces the default mark in the public header. See [Public site and branding](../frontend/src/help-content/en/space-manager/public-site-and-branding.md#name-logo-and-colours).
- **Shop pickup.** Orders are collected at the space or an event; nothing ships. See [Set up the shop](../frontend/src/help-content/en/shop-manager/set-up-the-shop.md), [Orders, pickups and returns](../frontend/src/help-content/en/shop-manager/orders-and-returns.md) and [Buy from the shop](../frontend/src/help-content/en/member/shop.md).
- **Listing photos.** Items, events, booking resources, machines and shop products each have a photo control, shown on their public pages where the record is published. See [Items](../frontend/src/help-content/en/inventory-manager/inventory-and-categories.md), [Create an event](../frontend/src/help-content/en/event-manager/create-an-event.md), [Resources](../frontend/src/help-content/en/booking-manager/resources.md), [Machines](../frontend/src/help-content/en/machine-manager/machines-and-types.md) and [Products](../frontend/src/help-content/en/shop-manager/products-and-stock.md).
- **Your own history.** Members and account-only borrowers open **Your history** for borrowing, events, bookings, shop orders and payments. See [Your member area](../frontend/src/help-content/en/member/member-area.md#find-something-you-did).
- **Notices you can tune.** Members set quiet hours (the inbox still records at once; push, SMS and WhatsApp wait) and choose which optional notices they get. Security mail (a new device, a password or two-step change, a recovery change, an account being restricted or restored) always arrives and cannot be switched off. See [Security emails and "This wasn't me"](../frontend/src/help-content/en/member/security-alerts.md).
- **Clearer refusals.** When something is not allowed, a module is off or a page does not exist, the screen says so and offers Home or a way back. A Retry button appears only for a server error, a busy server or a lost connection, where trying again can work.
- **Money notices for staff and members.** A member is told when a charge is raised or changed and when a refund is approved; hosting invoices and quota warnings go to the space managers. See [Pay what you owe](../frontend/src/help-content/en/member/pay-what-you-owe.md).
- **How the modules connect.** [Features interconnections](FEATURES-INTERCONNECTIONS.md) explains what each module does with the others and what happens when one is switched off.

## Manuals by role

### Members and visitors

- [Getting started with Space Works](../frontend/src/help-content/en/member/getting-started.md)
- [Sign in, create an account and manage it](../frontend/src/help-content/en/member/sign-in-and-account.md)
- [Two-step sign-in and passkeys](../frontend/src/help-content/en/member/two-step-sign-in.md)
- [Security emails and "This wasn't me"](../frontend/src/help-content/en/member/security-alerts.md)
- [Join a makerspace](../frontend/src/help-content/en/member/join-the-space.md)
- [Vouch for an applicant](../frontend/src/help-content/en/member/vouch-for-an-applicant.md)
- [Renew, cancel or leave your membership](../frontend/src/help-content/en/member/renewals-and-leaving.md)
- [Your member area](../frontend/src/help-content/en/member/member-area.md)
- [Your member card and My cards](../frontend/src/help-content/en/member/member-card.md)
- [Join an ID programme](../frontend/src/help-content/en/member/id-programmes.md)
- [Borrow tools from Inventory](../frontend/src/help-content/en/member/borrow-tools.md)
- [Borrow or return a tool yourself](../frontend/src/help-content/en/member/self-checkout.md)
- [Book a room or resource](../frontend/src/help-content/en/member/book-a-room.md)
- [Find and register for events](../frontend/src/help-content/en/member/events.md)
- [Buy tickets and manage your orders](../frontend/src/help-content/en/member/event-orders.md)
- [Confirm your place, join the crew, or review applications](../frontend/src/help-content/en/member/event-participation.md)
- [Take part in a hackathon](../frontend/src/help-content/en/member/hackathons.md)
- [Request a machine job](../frontend/src/help-content/en/member/machine-jobs.md)
- [Use a machine yourself](../frontend/src/help-content/en/member/machine-sessions.md)
- [My machine access](../frontend/src/help-content/en/member/machine-access.md)
- [Tell the space something is broken](../frontend/src/help-content/en/member/something-broken.md)
- [Pay what you owe](../frontend/src/help-content/en/member/pay-what-you-owe.md)
- [Support a space with a gift or a pledge](../frontend/src/help-content/en/member/donate.md)
- [Calendar links](../frontend/src/help-content/en/member/calendar-links.md)
- [Personal API tokens and connected apps](../frontend/src/help-content/en/member/api-access-and-apps.md)
- [Buy from the space's shop](../frontend/src/help-content/en/member/shop.md)
- [Check in when you arrive](../frontend/src/help-content/en/member/check-in.md)
- [Bring a guest, or visit as one](../frontend/src/help-content/en/member/guest-passes.md)
- [Get a day pass](../frontend/src/help-content/en/member/day-passes.md)
- [Guardian consent for under-age members](../frontend/src/help-content/en/member/minors-and-guardians.md)
- [Tell the space about an incident or near miss](../frontend/src/help-content/en/member/incident-or-near-miss.md)
- [Lead or join a supervised session](../frontend/src/help-content/en/member/supervised-sessions.md)
- [Inbox and notifications](../frontend/src/help-content/en/member/inbox-and-notifications.md)
- [Your public profile](../frontend/src/help-content/en/member/public-profile.md)
- [Your data and privacy](../frontend/src/help-content/en/member/your-data.md)

### Organisations (owners and governors)

- [What an organisation is](../frontend/src/help-content/en/organisation/what-is-an-organisation.md)
- [Create an organisation, invite people and leave one](../frontend/src/help-content/en/organisation/create-and-invite.md)
- [Organised events and organisation analytics](../frontend/src/help-content/en/organisation/organised-events.md)

### Space Manager

- [First steps for a new space](../frontend/src/help-content/en/space-manager/first-steps.md)
- [Choose modules and features](../frontend/src/help-content/en/space-manager/modules-and-features.md)
- [The Requests page](../frontend/src/help-content/en/space-manager/requests-page.md)
- [Settings, and who can change them](../frontend/src/help-content/en/space-manager/settings-and-grants.md)
- [Add staff and give them roles](../frontend/src/help-content/en/space-manager/staff-and-roles.md)
- [Two-step sign-in for staff](../frontend/src/help-content/en/space-manager/staff-two-step.md)
- [Security settings for your space](../frontend/src/help-content/en/space-manager/security-settings.md)
- [Public site, branding, hours and your domain](../frontend/src/help-content/en/space-manager/public-site-and-branding.md)
- [Notifications, chat rooms and email](../frontend/src/help-content/en/space-manager/notifications-and-channels.md)
- [Membership plans and admissions](../frontend/src/help-content/en/space-manager/membership-plans-and-admissions.md)
- [Member groupings and smart groups](../frontend/src/help-content/en/space-manager/groupings-and-smart-groups.md)
- [Guest passes and day passes](../frontend/src/help-content/en/space-manager/guest-and-day-passes.md)
- [Minors and guardian consent](../frontend/src/help-content/en/space-manager/minors-and-guardian-consent.md)
- [Member units](../frontend/src/help-content/en/space-manager/member-units.md)
- [The incident register](../frontend/src/help-content/en/space-manager/incident-register.md)
- [Import members from a file or a Google Sheet](../frontend/src/help-content/en/space-manager/member-import.md)
- [Member cards and card designs](../frontend/src/help-content/en/space-manager/member-cards.md)
- [Run an ID programme for an organisation](../frontend/src/help-content/en/space-manager/id-programmes.md)
- [Reports, saved views and the audit log](../frontend/src/help-content/en/space-manager/insights-and-audit.md)
- [API access and signed webhooks](../frontend/src/help-content/en/space-manager/api-and-webhooks.md)
- [Back up, restore and export your space](../frontend/src/help-content/en/space-manager/backups-and-exports.md)
- [The help centre and its switch](../frontend/src/help-content/en/space-manager/help-centre.md)

### Inventory Manager

- [Review borrow requests](../frontend/src/help-content/en/inventory-manager/requests-queue.md)
- [Hand over a request](../frontend/src/help-content/en/inventory-manager/issue-a-request.md)
- [Take a return](../frontend/src/help-content/en/inventory-manager/process-a-return.md)
- [Items, quantities and categories](../frontend/src/help-content/en/inventory-manager/inventory-and-categories.md)
- [QR labels and the scanner](../frontend/src/help-content/en/inventory-manager/qr-tools.md)
- [Stocktakes and stock transfers](../frontend/src/help-content/en/inventory-manager/stocktake-and-transfers.md)
- [Containers and kits](../frontend/src/help-content/en/inventory-manager/containers-and-kits.md)
- [Bulk-import items](../frontend/src/help-content/en/inventory-manager/bulk-import.md)
- [To-Buy, warranties and vendors](../frontend/src/help-content/en/inventory-manager/to-buy-warranty-vendors.md)
- [Consumables](../frontend/src/help-content/en/inventory-manager/consumables.md)
- [The To-be-fixed shelf](../frontend/src/help-content/en/inventory-manager/to-be-fixed.md)
- [The ledger and accountability](../frontend/src/help-content/en/inventory-manager/ledger-and-accountability.md)
- [Inventory loan rules](../frontend/src/help-content/en/inventory-manager/lending-settings.md)

### Front desk, handover and kiosk Stations

- [The front-desk console](../frontend/src/help-content/en/handover/front-desk-console.md)
- [Direct handout](../frontend/src/help-content/en/handover/direct-handout.md)
- [Job pickups](../frontend/src/help-content/en/handover/job-handover.md)
- [Kiosk stations](../frontend/src/help-content/en/handover/kiosk-stations.md)

### Machine Manager

- [Machine types and machines](../frontend/src/help-content/en/machine-manager/machines-and-types.md)
- [Run the job queue](../frontend/src/help-content/en/machine-manager/job-requests-and-quotes.md)
- [Machine sessions](../frontend/src/help-content/en/machine-manager/machine-sessions.md)
- [Supervised sessions](../frontend/src/help-content/en/machine-manager/supervised-sessions.md)
- [Machine access](../frontend/src/help-content/en/machine-manager/machine-access.md)
- [Machine maintenance](../frontend/src/help-content/en/machine-manager/maintenance.md)
- [Connected devices](../frontend/src/help-content/en/machine-manager/devices-and-integrations.md)

### Technician

- [Your repair jobs](../frontend/src/help-content/en/technician/your-jobs.md)
- [Run scheduled maintenance](../frontend/src/help-content/en/technician/run-maintenance.md)
- [Take something out of service](../frontend/src/help-content/en/technician/service-state.md)
- [Manage repairs and technicians](../frontend/src/help-content/en/technician/managing-repairs.md)

### Booking Manager (and booking resource staff)

- [Rooms and resources](../frontend/src/help-content/en/booking-manager/resources.md)
- [Booking requests and changes](../frontend/src/help-content/en/booking-manager/booking-requests.md)
- [Arrivals, passes and confirmations](../frontend/src/help-content/en/booking-manager/arrivals-and-passes.md)
- [Resource staff, websites and broadcasts](../frontend/src/help-content/en/booking-manager/resource-staff-and-websites.md)
- [Resource analytics and room upkeep](../frontend/src/help-content/en/booking-manager/analytics-and-upkeep.md)

### Event Manager (and event resource staff)

- [Assigned resources](../frontend/src/help-content/en/event-manager/assigned-resources.md)
- [Create and publish an event](../frontend/src/help-content/en/event-manager/create-an-event.md)
- [Ticket types, promo codes and invitations](../frontend/src/help-content/en/event-manager/tickets-and-invites.md)
- [Ticket orders, add-ons and series passes](../frontend/src/help-content/en/event-manager/paid-ticketing.md)
- [Check people in](../frontend/src/help-content/en/event-manager/check-in.md)
- [Applications and review stages](../frontend/src/help-content/en/event-manager/applications-and-review.md)
- [Attendance confirmation, re-accepting and crew](../frontend/src/help-content/en/event-manager/attendance-and-crew.md)
- [Hackathons and judging](../frontend/src/help-content/en/event-manager/hackathons-and-judging.md)
- [Finalists, prizes, entry fees and saved views](../frontend/src/help-content/en/event-manager/judging-extras.md)
- [Certificates, event cards, tickets and feedback](../frontend/src/help-content/en/event-manager/cards-certificates-feedback.md)
- [Broadcasts, websites, short links and partners](../frontend/src/help-content/en/event-manager/broadcasts-and-websites.md)
- [Venue fees for outside organisers](../frontend/src/help-content/en/event-manager/venue-fees.md)

### Finance

- [Payments and offline receipts](../frontend/src/help-content/en/finance/payments-and-settlements.md)
- [Refunds](../frontend/src/help-content/en/finance/refunds.md)
- [When you lower a price](../frontend/src/help-content/en/finance/price-drop-refunds.md)
- [The finance ledger](../frontend/src/help-content/en/finance/finance-ledger.md)
- [Tax, receipts and disputes](../frontend/src/help-content/en/finance/tax-and-receipts.md)
- [Price lists and member discounts](../frontend/src/help-content/en/finance/price-lists.md)
- [Donations and sponsors](../frontend/src/help-content/en/finance/donations-and-sponsors.md)

### Shop Manager

- [Set up the shop](../frontend/src/help-content/en/shop-manager/set-up-the-shop.md)
- [Products, prices and stock](../frontend/src/help-content/en/shop-manager/products-and-stock.md)
- [Sell at the front desk and cash up](../frontend/src/help-content/en/shop-manager/front-desk-sales.md)
- [Orders, pickups and returns](../frontend/src/help-content/en/shop-manager/orders-and-returns.md)

### Fundraising

- [Donations and sponsors](../frontend/src/help-content/en/finance/donations-and-sponsors.md)
- [Fundraising guide](user-guides/fundraising.md)

### Platform superadmin

- [Sign in to the platform console](../frontend/src/help-content/en/superadmin/platform-console.md)
- [Work inside a space, and personal data windows](../frontend/src/help-content/en/superadmin/working-in-a-space.md)
- [The platform dashboard](../frontend/src/help-content/en/superadmin/platform-dashboard.md)
- [Space health, service pauses and closure](../frontend/src/help-content/en/superadmin/space-lifecycle.md)
- [Users, Space Managers and new spaces](../frontend/src/help-content/en/superadmin/users-and-space-managers.md)
- [Lock a space's security settings](../frontend/src/help-content/en/superadmin/security-locks.md)
- [Organisations across the platform](../frontend/src/help-content/en/superadmin/organisations.md)
- [Modules, limits and purging data](../frontend/src/help-content/en/superadmin/modules-and-purges.md)
- [Platform backups and restores](../frontend/src/help-content/en/superadmin/backups-and-restore.md)
- [Move a space to another server](../frontend/src/help-content/en/superadmin/tenant-migration.md)
- [Platform settings, sign-in providers (including Clerk) and hosting requests](../frontend/src/help-content/en/superadmin/platform-settings.md)
- [The /control/ admin](../frontend/src/help-content/en/superadmin/control-admin.md)

### Host operator

- [Install Space Works](../frontend/src/help-content/en/host-operator/install.md)
- [Update and re-run the installer](../frontend/src/help-content/en/host-operator/upgrade.md)
- [Back up and restore the server](../frontend/src/help-content/en/host-operator/backups.md)
- [Free hosting behind Cloudflare](../frontend/src/help-content/en/host-operator/cloudflare-free-hosting.md)
- [Environment keys and rotating them](../frontend/src/help-content/en/host-operator/environment-keys.md)
- [Encryption keys and row-level security](../frontend/src/help-content/en/host-operator/keys-and-row-level-security.md)
- [Reach /control/ safely](../frontend/src/help-content/en/host-operator/control-plane-access.md)
- [Health checks and logs](../frontend/src/help-content/en/host-operator/health-and-logs.md)

### Event programme roles

Hackathons and programmes have their own runbooks: [organizer](events/organizer.md), [participant](events/participant.md), [mentor](events/mentor.md), [volunteer](events/volunteer.md), [judge and sponsor](events/judge.md) and [events operator setup](events/operations.md). Start at the [events programme guide](events/README.md).

### Kiosk Stations

A Station is a shared desk device unlocked with a station PIN. The person working it signs in, so every handover is recorded under their own account and role. See [Kiosk Stations](../frontend/src/help-content/en/handover/kiosk-stations.md), [offline continuity](KIOSK-OFFLINE.md) and [failed replay recovery](KIOSK-RECOVERY.md).

### Operators

The person who runs the deployment uses the [operator manual](operator-manual.md) with the host-operator articles above.

## Space state and switched-off areas

Suspension pauses ordinary service. Read-only mode keeps permitted reads available while blocking changes. Archive keeps the space's records and pauses its ordinary workflows. The platform superadmin manages these states through **Spaces**. When an action is missing or refused, check both your current role and the space's state.

Use the [switch-off reference](MODULES-OFF.md) to check what a disabled module or feature hides and what it keeps, and [logging and audit](logging-and-audit.md) to investigate a recorded action or a failed request.
