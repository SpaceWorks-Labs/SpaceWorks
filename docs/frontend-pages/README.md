# SpaceWorks 1.0.0 frontend pages

These guides describe what people can do on each web page, who can open it, which backend it uses, and what changed since 0.9.3. For the broader picture, see the [1.0.0 release notes](../release-1.0.0.md), [task manuals](../USER-MANUALS.md), [client source map](../SOURCE-MAP-CLIENT.md), [modules reference](../MODULES.md) and [UX rules](../ux-rules.md).

Edit the page’s guide in the same commit as a user-visible change. Update this index when a path, page name or audience changes. Cite the short hash and the reason from the commit subject or recorded decision.

## Public site

The central router normally uses `/m/:slug` for tenant pages. The single-tenant router serves the unprefixed versions. Some routes explicitly support both. Paused spaces can show a refusal before the page loads.

| Route path | Page | Audience | Guide |
| --- | --- | --- | --- |
| `/` | Home | Anonymous | [Guide](home.md) |
| `/m/:slug` | Space home | Anonymous | [Guide](home.md) |
| `/about` | About SpaceWorks | Anonymous | [Guide](features.md) |
| `/features` | Features | Anonymous | [Guide](features.md) |
| `/features/:module` | Module details | Anonymous | [Guide](features.md) |
| `/spaces` | Spaces directory | Anonymous | [Guide](spaces.md) |
| `/organizations` | Organization directory | Anonymous | [Guide](organizations.md) |
| `/o/:organizationSlug` | Public organization page | Anonymous / authorized preview editor | [Guide](organizations.md) |
| `/:handle` | Public handle | Anonymous | [Guide](public-profile.md) |
| `/profiles/by-account/:accountId` | Profile by account | Signed-in person | [Guide](public-profile.md) |
| `/inventory`, `/m/:slug/inventory` | Inventory catalogue | Anonymous | [Guide](public-inventory.md) |
| `/items/:itemId`, `/m/:slug/items/:itemId` | Item detail | Anonymous / eligible borrower | [Guide](public-inventory.md) |
| `/checkout`, `/m/:slug/checkout` | Self-checkout and return | Anonymous entry / eligible borrower | [Guide](self-checkout.md) |
| `/discover` | Discover events | Anonymous | [Guide](event-discovery.md) |
| `/events`, `/m/:slug/events` | Public events | Anonymous / eligible attendee | [Guide](public-events.md) |
| `/events/:publicToken`, `/m/:slug/events/:publicToken` | Public event | Anonymous / eligible attendee | [Guide](public-events.md) |
| `/e/:publicToken` | Events calendar, event page and short link | Anonymous / eligible attendee | [Guide](public-events.md) |
| `/events/:publicToken/schedule`, `/m/:slug/events/:publicToken/schedule` | Event schedule | Anonymous | [Guide](event-website.md) |
| `/events/:publicToken/sessions/:sessionSlug`, `/m/:slug/events/:publicToken/sessions/:sessionSlug` | Event session | Anonymous | [Guide](event-website.md) |
| `/events/:publicToken/speakers/:speakerSlug`, `/m/:slug/events/:publicToken/speakers/:speakerSlug` | Event speaker | Anonymous | [Guide](event-website.md) |
| `/events/:publicToken/feedback`, `/m/:slug/events/:publicToken/feedback` | Event feedback | Visitor with event link | [Guide](event-feedback.md) |
| `/events/:publicToken/gallery`, `/m/:slug/events/:publicToken/gallery` | Project gallery | Anonymous / eligible voter | [Guide](event-gallery.md) |
| `/events/:publicToken/gallery/:entryPublicId`, `/m/:slug/events/:publicToken/gallery/:entryPublicId` | Project gallery entry | Anonymous / eligible voter | [Guide](event-gallery.md) |
| `/events/:publicToken/results`, `/m/:slug/events/:publicToken/results` | Event results | Anonymous / eligible voter | [Guide](event-gallery.md) |
| `/certificates/verify/:verificationId` | Verify a certificate | Anonymous with verification link | [Guide](certificate.md) |
| `/bookings`, `/m/:slug/bookings` | Book a resource | Anonymous / eligible booker | [Guide](public-bookings.md) |
| `/bookings/:resourceToken`, `/m/:slug/bookings/:resourceToken` | Resource website | Anonymous / eligible booker | [Guide](public-bookings.md) |
| `/discover/bookings` | Discover bookings | Anonymous | [Guide](booking-discovery.md) |
| `/machines`, `/m/:slug/machines` | Public machines list | Anonymous | [Guide](public-machines.md) |
| `/shop`, `/m/:slug/shop` | Public shop | Anonymous / buyer with order link | [Guide](public-shop.md) |
| `/shop/:productSlug`, `/m/:slug/shop/:productSlug` | Product detail | Anonymous / buyer with order link | [Guide](public-shop.md) |
| `/shop/order/:token`, `/m/:slug/shop/order/:token` | Shop order status | Anonymous / buyer with order link | [Guide](public-shop.md) |
| `/donate`, `/m/:slug/donate` | Donate | Anonymous / signed-in giver | [Guide](donate.md) |
| `/donate/campaign/:campaign`, `/m/:slug/donate/campaign/:campaign` | Donation campaign | Anonymous / signed-in giver | [Guide](donate.md) |
| `/donate/gift/:token`, `/m/:slug/donate/gift/:token` | Gift status | Anonymous / signed-in giver | [Guide](donate.md) |
| `/donate/pledge/:token`, `/m/:slug/donate/pledge/:token` | Pledge | Anonymous / signed-in giver | [Guide](donate.md) |
| `/pay/:token` | Pay a charge from a link | Payer with link | [Guide](pay-link.md) |
| `/verify/c/:token` | Public card check | Anonymous / authorized staff | [Guide](verify-card.md) |
| `/privacy`, `/m/:slug/privacy` | Privacy | Anonymous | [Guide](legal.md) |
| `/terms`, `/m/:slug/terms` | Terms | Anonymous | [Guide](legal.md) |
| `/help`, `/m/:slug/help` | Help centre | Anonymous / signed-in reader | [Guide](help.md) |
| `/help/:sectionId`, `/m/:slug/help/:sectionId` | Help section | Anonymous / signed-in reader | [Guide](help.md) |
| `/help/:sectionId/:articleSlug`, `/m/:slug/help/:sectionId/:articleSlug` | Help article | Anonymous / signed-in reader | [Guide](help.md) |
| `/docs/*` | Documentation browser | Anonymous | [Guide](docs.md) |
| `*` | Page not found | Anonymous | [Guide](not-found.md) |
| `/machine-jobs/new`, `/m/:slug/machine-jobs/new` | Request a machine job | Anonymous entry / eligible job requester | [Guide](machine-request.md) |
| `/print`, `/m/:slug/print` | Legacy print entry | Anonymous entry / eligible job requester | [Guide](machine-request.md) |
| `/machine-service/requests/:publicToken`, `/m/:slug/machine-service/requests/:publicToken` | Public machine job status | Anonymous entry / eligible job requester | [Guide](machine-request.md) |
| `/hosting` | Hosting application | Anonymous / applicant with link | [Guide](hosting-request.md) |
| `/hosting/invite` | Hosting invitation | Anonymous / applicant with link | [Guide](hosting-request.md) |
| `/hosting/request` | Hosting request status | Anonymous / applicant with link | [Guide](hosting-request.md) |

## Member area

| Route path | Page | Audience | Guide |
| --- | --- | --- | --- |
| `/member`, `/m/:slug/member`, `/member/overview`, `/m/:slug/member/overview` | Member home | Anonymous entry / signed-in member | [Guide](member-home.md) |
| `/member/:memberTab`, `/m/:slug/member/:memberTab` | Member tab routing | Anonymous entry / signed-in member | [Guide](member-home.md) |
| `/member/loans`, `/m/:slug/member/loans` | Loans and borrowing history | Signed-in member / borrower | [Guide](member-loans.md) |
| `/member/loans/history`, `/m/:slug/member/loans/history` | Borrowing history | Signed-in borrower | [Guide](member-loans.md) |
| `/member/bookings`, `/m/:slug/member/bookings` | My bookings | Signed-in account | [Guide](member-bookings.md) |
| `/member/events`, `/m/:slug/member/events` | My events, event history and ticket | Signed-in attendee | [Guide](member-events.md) |
| `/member/events/history`, `/m/:slug/member/events/history` | Event history | Signed-in attendee | [Guide](member-events.md) |
| `/member/events/:registrationId/ticket`, `/m/:slug/member/events/:registrationId/ticket` | Event ticket | Signed-in attendee | [Guide](member-events.md) |
| `/member/payments`, `/m/:slug/member/payments`, `/member/archived` | My payments and archived balances | Signed-in charge owner | [Guide](member-payments.md) |
| `/member/inbox`, `/m/:slug/member/inbox` | Member inbox | Signed-in member | [Guide](member-inbox.md) |
| `/member/account`, `/m/:slug/member/account` | Account settings | Signed-in person | [Guide](member-account.md) |
| `/member/account-portal`, `/m/:slug/member/account-portal` | Account portal | Signed-in person | [Guide](member-account.md) |
| `/member/profile` | Edit your profile | Signed-in person | [Guide](member-profile.md) |
| `/member/account/saved-details`, `/m/:slug/member/account/saved-details` | Saved details vault | Signed-in person | [Guide](saved-details.md) |
| `/member/account/security-activity`, `/m/:slug/member/account/security-activity` | Account security activity | Signed-in person | [Guide](security-activity.md) |
| `/member/cards`, `/m/:slug/member/cards` | My cards | Signed-in person / invited recipient | [Guide](wallet.md) |
| `/member/cards/accept`, `/m/:slug/member/cards/accept` | Accept card invitation | Signed-in person / invited recipient | [Guide](wallet.md) |
| `/member/shop-orders`, `/m/:slug/member/shop-orders` | My shop orders | Signed-in buyer | [Guide](member-shop.md) |
| `/member/shop-orders/:orderId`, `/m/:slug/member/shop-orders/:orderId` | Shop order detail | Signed-in buyer | [Guide](member-shop.md) |
| `/member/orders`, `/m/:slug/member/orders` | My event orders | Signed-in buyer / invited attendee | [Guide](member-ticketing.md) |
| `/member/orders/:orderId`, `/m/:slug/member/orders/:orderId` | Event order detail | Signed-in buyer / invited attendee | [Guide](member-ticketing.md) |
| `/member/ticket-claims/:token`, `/m/:slug/member/ticket-claims/:token` | Ticket claim | Signed-in buyer / invited attendee | [Guide](member-ticketing.md) |
| `/member/ticket-transfers/:token`, `/m/:slug/member/ticket-transfers/:token` | Ticket transfer | Signed-in buyer / invited attendee | [Guide](member-ticketing.md) |
| `/member/series/:seriesId/passes`, `/m/:slug/member/series/:seriesId/passes` | Series passes | Signed-in buyer / invited attendee | [Guide](member-ticketing.md) |
| `/member/events/:eventId/attendance`, `/m/:slug/member/events/:eventId/attendance` | Attendance reply | Signed-in participant / assigned reviewer | [Guide](member-event-participation.md) |
| `/member/events/:eventId/crew`, `/m/:slug/member/events/:eventId/crew` | Crew sign-up | Signed-in participant / assigned reviewer | [Guide](member-event-participation.md) |
| `/member/application-reviews`, `/m/:slug/member/application-reviews` | Application reviews | Signed-in participant / assigned reviewer | [Guide](member-event-participation.md) |
| `/member/speaker-claim`, `/m/:slug/member/speaker-claim` | Claim a speaker profile | Invited signed-in speaker | [Guide](speaker-claim.md) |
| `/events/:publicToken/programme/*`, `/m/:slug/events/:publicToken/programme/*` | Event programme workspace | Signed-in event participant | [Guide](member-programme.md) |
| `/member/events/:eventId/stage-forms`, `/m/:slug/member/events/:eventId/stage-forms` | Event stage forms | Signed-in event participant | [Guide](member-event-forms.md) |
| `/member/events/:eventId/stage-forms/:stageFormId`, `/m/:slug/member/events/:eventId/stage-forms/:stageFormId` | Event stage form | Signed-in event participant | [Guide](member-event-forms.md) |
| `/member/events/:eventId/stage-responses/:responseId`, `/m/:slug/member/events/:eventId/stage-responses/:responseId` | Event stage response | Signed-in event participant | [Guide](member-event-forms.md) |
| `/member/events/:eventId/reimbursement`, `/m/:slug/member/events/:eventId/reimbursement` | Travel support | Signed-in event participant | [Guide](member-travel.md) |
| `/member/events/:eventId/reimbursement/:view`, `/m/:slug/member/events/:eventId/reimbursement/:view` | Travel support form | Signed-in event participant | [Guide](member-travel.md) |
| `/member/event-payouts`, `/m/:slug/member/event-payouts` | Event payout history | Signed-in payee | [Guide](member-event-payouts.md) |
| `/member/event-payouts/:obligationId`, `/m/:slug/member/event-payouts/:obligationId` | Event payout detail | Signed-in payee | [Guide](member-event-payouts.md) |
| `/member/prizes`, `/m/:slug/member/prizes` | My prizes | Signed-in person | [Guide](member-prizes.md) |
| `/member/machine-jobs`, `/m/:slug/member/machine-jobs` | My machine jobs | Signed-in job owner | [Guide](member-machine-jobs.md) |
| `/member/machine-jobs/:jobId`, `/m/:slug/member/machine-jobs/:jobId` | Machine job detail | Signed-in job owner | [Guide](member-machine-jobs.md) |
| `/machines/:machineId/use`, `/m/:slug/machines/:machineId/use` | Start machine use | Signed-in machine user | [Guide](member-machine-sessions.md) |
| `/member/machine-sessions`, `/m/:slug/member/machine-sessions` | My machine sessions | Signed-in machine user | [Guide](member-machine-sessions.md) |
| `/machines/:machineId/supervise`, `/member/supervised-sessions`, `/m/:slug/machines/:machineId/supervise`, `/m/:slug/member/supervised-sessions` | Supervised machine use | Signed-in participant | [Guide](supervised-sessions.md) |

## Staff console

The console uses `/admin` on a single-space host, `/m/:slug/admin` for a selected space in the central console, and `/admin` with a space hint for superadmin. Cross-space tabs keep `/admin`. The handover console uses `/guest-admin` where admitted. Listed paths can normalize to the selected workspace. The shell applies the session, action and module checks before rendering each tab. [Staff workspace](../../frontend/src/features/staff/StaffWorkspace.tsx), [staff access](../../frontend/src/features/staff/staffAccess.ts), [staff tab paths and switches](../../frontend/src/features/staff/staffTabs.ts)

| Route path | Page | Audience | Guide |
| --- | --- | --- | --- |
| `/admin/*`, `/m/:slug/admin/*`, `/guest-admin/*` | Staff and handover console entry | Staff / assigned actor / superadmin | [Guide](staff-entry.md) |
| `/admin/dashboard`, `/m/:slug/admin/dashboard`, `/guest-admin/dashboard` | Dashboard | Staff | [Guide](staff-dashboard.md) |
| `/admin/decisions`, `/m/:slug/admin/decisions`, `/guest-admin/decisions` | Requests | Staff | [Guide](staff-requests-hub.md) |
| `/admin/requests`, `/m/:slug/admin/requests`, `/guest-admin/requests` | Borrow requests | Staff | [Guide](staff-loans.md) |
| `/admin/direct-handout`, `/m/:slug/admin/direct-handout`, `/guest-admin/direct-handout` | Direct handout | Staff | [Guide](staff-handover.md) |
| `/admin/handover`, `/m/:slug/admin/handover`, `/guest-admin/handover` | Pickups | Staff | [Guide](staff-handover.md) |
| `/admin/inventory`, `/m/:slug/admin/inventory` | Inventory | Staff | [Guide](staff-inventory.md) |
| `/admin/categories`, `/m/:slug/admin/categories` | Categories | Staff | [Guide](staff-inventory-organization.md) |
| `/admin/to-be-fixed`, `/m/:slug/admin/to-be-fixed` | Repair shelf | Staff | [Guide](staff-inventory-organization.md) |
| `/admin/stocktake`, `/m/:slug/admin/stocktake` | Stocktake | Staff | [Guide](staff-stock.md) |
| `/admin/transfers`, `/m/:slug/admin/transfers` | Transfers | Staff | [Guide](staff-stock.md) |
| `/admin/containers`, `/m/:slug/admin/containers` | Containers | Staff | [Guide](staff-containers.md) |
| `/admin/qr-tools`, `/m/:slug/admin/qr-tools` | QR tools | Staff | [Guide](staff-containers.md) |
| `/admin/scanner`, `/m/:slug/admin/scanner` | Scanner | Staff | [Guide](staff-scanner.md) |
| `/admin/bulk-import`, `/m/:slug/admin/bulk-import` | Bulk import | Staff | [Guide](staff-bulk.md) |
| `/admin/ledger`, `/m/:slug/admin/ledger`, `/guest-admin/ledger` | Ledger | Staff | [Guide](staff-ledger.md) |
| `/admin/to-buy`, `/m/:slug/admin/to-buy` | To buy | Staff | [Guide](staff-procurement.md) |
| `/admin/consumables`, `/m/:slug/admin/consumables` | Consumables | Staff | [Guide](staff-procurement.md) |
| `/admin/warranty`, `/m/:slug/admin/warranty` | Warranties | Staff | [Guide](staff-warranties.md) |
| `/admin/machines`, `/m/:slug/admin/machines` | Machines | Staff | [Guide](staff-machines.md) |
| `/admin/machines/:typeSegment`, `/m/:slug/admin/machines/:typeSegment`, `/admin/machines/:typeSegment/:view`, `/m/:slug/admin/machines/:typeSegment/:view`, `/admin/printing`, `/m/:slug/admin/printing`, `/admin/machine-service/requests/:id`, `/m/:slug/admin/machine-service/requests/:id` | Machines and machine-type views | Staff | [Guide](staff-machines.md) |
| `/admin/devices`, `/m/:slug/admin/devices` | Devices | Staff | [Guide](staff-devices.md) |
| `/admin/events`, `/m/:slug/admin/events` | Events | Staff | [Guide](staff-event-operations.md) |
| `/admin/bookings`, `/m/:slug/admin/bookings` | Bookings | Staff | [Guide](staff-bookings.md) |
| `/admin/members`, `/m/:slug/admin/members` | Members | Staff | [Guide](staff-members.md) |
| `/admin/member-cards`, `/m/:slug/admin/member-cards` | Member cards | Staff | [Guide](staff-cards.md) |
| `/admin/organizations` | Organizations | Organization participant / superadmin for governance | [Guide](staff-organizations.md) |
| `/admin/organized-events` | Organized events | Organization participant / superadmin for governance | [Guide](staff-organizations.md) |
| `/admin/organization-analytics` | Organization analytics | Organization participant / superadmin for governance | [Guide](staff-organizations.md) |
| `/admin/assigned-events`, `/guest-admin/assigned-events` | Assigned resources | Staff / grant holder | [Guide](staff-assigned.md) |
| `/admin/notifications`, `/m/:slug/admin/notifications`, `/guest-admin/notifications` | Inbox | Staff / superadmin where admitted | [Guide](staff-notifications.md) |
| `/admin/channels`, `/m/:slug/admin/channels`, `/guest-admin/channels` | My notification channels | Staff / superadmin where admitted | [Guide](staff-notifications.md) |
| `/admin/schedule`, `/m/:slug/admin/schedule` | Schedule | Staff | [Guide](staff-schedule.md) |
| `/admin/repairs`, `/m/:slug/admin/repairs` | Repairs | Staff | [Guide](staff-repairs.md) |
| `/admin/incidents`, `/m/:slug/admin/incidents` | Incidents | Staff | [Guide](staff-incidents.md) |
| `/admin/reports`, `/m/:slug/admin/reports` | Reports | Staff | [Guide](staff-reports.md) |
| `/admin/accountability`, `/m/:slug/admin/accountability` | Accountability | Staff | [Guide](staff-reports.md) |
| `/admin/audit`, `/m/:slug/admin/audit` | Audit log | Staff | [Guide](staff-audit.md) |
| `/admin/payments`, `/m/:slug/admin/payments`, `/guest-admin/payments` | Payments | Staff | [Guide](staff-money.md) |
| `/admin/refunds`, `/m/:slug/admin/refunds` | Refunds | Staff | [Guide](staff-money.md) |
| `/admin/finance`, `/m/:slug/admin/finance`, `/admin/finance/:view`, `/m/:slug/admin/finance/:view` | Finance | Staff | [Guide](staff-finance.md) |
| `/admin/shop`, `/m/:slug/admin/shop` | Shop | Staff | [Guide](staff-shop.md) |
| `/admin/shop/:view`, `/m/:slug/admin/shop/:view` | Staff shop and till | Staff | [Guide](staff-shop.md) |
| `/admin/donations`, `/m/:slug/admin/donations`, `/admin/donations/:view`, `/m/:slug/admin/donations/:view` | Fundraising | Staff | [Guide](staff-fundraising.md) |
| `/admin/settings`, `/m/:slug/admin/settings` | Settings | Staff | [Guide](staff-settings.md) |
| `/admin/settings/:section`, `/m/:slug/admin/settings/:section` | Space settings | Staff | [Guide](staff-settings.md) |
| `/admin/security`, `/m/:slug/admin/security` | Security | Staff | [Guide](staff-security.md) |
| `/admin/security/:section`, `/m/:slug/admin/security/:section` | Space security | Staff | [Guide](staff-security.md) |
| `/admin/users`, `/m/:slug/admin/users` | Staff & roles | Space manager / superadmin | [Guide](staff-people.md) |
| `/admin/email-templates`, `/m/:slug/admin/email-templates` | Email templates | Staff | [Guide](staff-comms.md) |
| `/admin/email-log`, `/m/:slug/admin/email-log` | Delivery log | Staff | [Guide](staff-comms.md) |
| `/admin/api-access`, `/m/:slug/admin/api-access` | API access | Staff | [Guide](staff-api.md) |
| `/admin/modules`, `/m/:slug/admin/modules` | Areas & add-ons | Space manager / superadmin | [Guide](staff-modules.md) |
| `/admin/data-export`, `/m/:slug/admin/data-export` | Data export | Space manager / superadmin | [Guide](staff-export.md) |
| `/admin/backup-restore`, `/m/:slug/admin/backup-restore` | Backup & restore | Space manager / superadmin | [Guide](staff-backup.md) |
| `/admin/analytics`, `/m/:slug/admin/analytics` | Analytics | Staff | [Guide](staff-analytics.md) |
| `/admin/usage`, `/m/:slug/admin/usage` | Usage & limits | Space manager / superadmin | [Guide](staff-usage.md) |

## Kiosk / space display

| Route path | Page | Audience | Guide |
| --- | --- | --- | --- |
| `/kiosk/:stationToken`, `/m/:slug/kiosk/:stationToken` | Loan kiosk station | Paired station operator | [Guide](station.md) |
| `/kiosk/:kioskId` | Public desk kiosk or loan station | Anonymous / eligible borrower | [Guide](desk-kiosk.md) |
| `/scanner`, `/m/:slug/scanner` | Standalone QR scanner | Anonymous shell / authorized staff lookup | [Guide](scanner.md) |
| `/event-check-in/:stationToken`, `/m/:slug/event-check-in/:stationToken` | Event check-in station | Event desk operator with station link | [Guide](event-check-in.md) |
| `/display` | Paired space display | Unpaired or paired screen / staff pairs it | [Guide](space-display.md) |
| `/now`, `/m/:slug/now` | Who is here now | Anonymous where published | [Guide](presence-now.md) |
| `/stats`, `/m/:slug/stats` | Public statistics | Anonymous where published | [Guide](public-stats.md) |
| `/stats/tv`, `/m/:slug/stats/tv` | Statistics TV board | Anonymous where published | [Guide](public-stats.md) |

## Platform (superadmin)

| Route path | Page | Audience | Guide |
| --- | --- | --- | --- |
| `/superadmin` | Superadmin console entry | Platform superadmin | [Guide](platform-entry.md) |
| `/admin/platform-dashboard` | Platform dashboard | Platform superadmin | [Guide](platform-dashboard.md) |
| `/admin/platform-spaces` | Spaces | Platform superadmin | [Guide](platform-spaces.md) |
| `/admin/platform-inbox` | Inbox across spaces | Platform superadmin | [Guide](platform-inbox.md) |
| `/admin/platform-access` | People & roles | Platform superadmin | [Guide](platform-access.md) |
| `/admin/platform-security` | Security & audit | Platform superadmin | [Guide](platform-security.md) |
| `/admin/platform-data` | Data & recovery | Platform superadmin | [Guide](platform-data.md) |
| `/admin/platform-limits` | Limits & hosting | Platform superadmin | [Guide](platform-limits.md) |
| `/admin/platform-limits/:id`, `/admin/platform/spaces/:id/limits` | Limits and hosting | Platform superadmin | [Guide](platform-limits.md) |
| `/admin/platform`, `/admin/platform/:section` | Platform settings | Platform superadmin | [Guide](platform-settings.md) |
| `/admin/platform-analytics` | Platform analytics | Platform superadmin | [Guide](platform-analytics.md) |
| `/admin/tenant-migration`, `/m/:slug/admin/tenant-migration` | Move a space | Platform superadmin | [Guide](platform-migration.md) |

## Auth/onboarding

| Route path | Page | Audience | Guide |
| --- | --- | --- | --- |
| `/member`, `/member/account`, `/admin/*`, `/guest-admin/*` | Person sign-in and onboarding | Anonymous / person account | [Guide](sign-in.md) |
| `/reset-password` | Password recovery | Anonymous / recipient with reset proof | [Guide](password-reset.md) |
| `/admin/reset-password`, `/m/:slug/admin/reset-password` | Console password recovery | Anonymous / recipient with reset proof | [Guide](password-reset.md) |
| `/account/restore` | Restore an archived account | Former account holder | [Guide](account-restore.md) |
| `/mfa` | Two-step sign-in settings | Signed-in person / platform account | [Guide](mfa.md) |
| `/security/email` | Confirm a new e-mail address | Signed-in person who asked for the change | [Guide](security-email.md) |
| `/security/not-me` | Report an unrecognized sign-in | Security alert recipient | [Guide](security-not-me.md) |
| `/reauth/callback` | Verification callback | Signed-in person / platform account in a verification flow | [Guide](reauthentication.md) |
| `/reauth/confirm` | Verification confirmation | Signed-in person / platform account in a verification flow | [Guide](reauthentication.md) |
| `/auth/supabase/callback` | Hosted sign-in callback | Visitor returning from provider | [Guide](sign-in-callbacks.md) |
| `/app/auth/github/callback` | Native GitHub sign-in return | Visitor returning from provider | [Guide](sign-in-callbacks.md) |
| `/staff-invitations/accept` | Accept a staff invitation | Invited person | [Guide](staff-invitations.md) |
| `/staff/event-invite` | Accept an event staff invitation | Invited person | [Guide](staff-invitations.md) |
| `/staff/booking-invite` | Accept a booking staff invitation | Invited person | [Guide](staff-invitations.md) |
| `/organization-invitations/redeem/:token` | Accept an organization invitation | Invited person | [Guide](organization-invite.md) |
| `/o/:organizationSlug/ids/:programmeSlug` | Join an ID programme | Anonymous entry / eligible applicant | [Guide](id-programme-join.md) |
| `/technician-opt-in/:token`, `/m/:slug/technician-opt-in/:token` | Technician invitation | Invited recipient | [Guide](technician-opt-in.md) |
| `/account/api-access` | Personal API access | Signed-in person / app authorization requester | [Guide](personal-api.md) |
| `/oauth/authorize` | Connected-app consent | Signed-in person / app authorization requester | [Guide](personal-api.md) |
| `/unsubscribe/:token` | Unsubscribe from notifications | Notification recipient | [Guide](unsubscribe.md) |
| `/firebase-alerts/setup` | Browser notification setup | Signed-in person opting in | [Guide](browser-alerts.md) |
